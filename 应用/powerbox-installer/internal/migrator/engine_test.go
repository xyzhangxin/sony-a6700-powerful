package migrator

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"hash/crc32"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/powerbox"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

// mockCamera emulates an ILCE-6700 FW 2.00 camera across all native ELFs, Backup keys, and CP units.
type mockCamera struct {
	eng             *Engine
	mainSectors     [][]byte
	fl23Sectors     [][]byte
	menuSectors     [][][]byte
	cpUnits         [][]byte
	settingFL23     []byte
	settingFL23Tmp  []byte
	pbCoreSlotsMask int64
	pbMenuMounted   bool
	pbBootLog       bool
	pbWifiSession   string

	// Close-state / choice-state simulated registers
	backupValues  map[uint32][]byte
	runtimeParams map[uint32]uint32
	choiceModel   map[uint32]uint32
	choiceBackup  map[uint32]uint32
	soundSlots    map[uint32][]byte
	csndWiped     bool
	fl23GuardFail bool
	baseGuardFail bool

	closeStateMan struct {
		Fields []struct {
			ID    uint32 `json:"id"`
			Name  string `json:"name"`
			Width uint32 `json:"width"`
		} `json:"fields"`
		Guards []json.RawMessage `json:"guards"`
	}
	choiceStateMan struct {
		Fields []struct {
			ID          uint32 `json:"id"`
			Name        string `json:"name"`
			BackupKey   uint32 `json:"backup_key"`
			BackupWidth int    `json:"backup_width"`
		} `json:"fields"`
		Guards         []json.RawMessage `json:"guards"`
		EnumConversion struct {
			BackupByModel []uint32 `json:"backup_by_model"`
		} `json:"enum_conversion"`
	}
}

func newPureStockMockCamera(t *testing.T, eng *Engine) *mockCamera {
	t.Helper()
	m := &mockCamera{
		eng:           eng,
		backupValues:  make(map[uint32][]byte),
		runtimeParams: make(map[uint32]uint32),
		choiceModel:   make(map[uint32]uint32),
		choiceBackup:  make(map[uint32]uint32),
		soundSlots:    make(map[uint32][]byte),
	}

	raw, err := eng.Store.Read("legacy/native/close-state.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(raw, &m.closeStateMan); err != nil {
		t.Fatal(err)
	}
	raw, err = eng.Store.Read("legacy/native/choice-state.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(raw, &m.choiceStateMan); err != nil {
		t.Fatal(err)
	}

	// Build synthetic stock sectors that pass unmanaged_sha256 / guard sha256 by directly
	// adjusting the Engine's profile hashes for synthetic zero-unmanaged tests?
	// No — even better: compute real sector bytes matching unmanaged_sha256 is impossible without firmware,
	// so for our mock test engine we synthesize deterministic stock sectors and bind the test engine's
	// unmanaged/guard hashes to those stock sectors while keeping ALL real edit offsets, masks, and logic!
	m.initSyntheticStockSectors(t)
	m.initSafeSettings()
	return m
}

func (m *mockCamera) initSyntheticStockSectors(t *testing.T) {
	t.Helper()
	eng := m.eng

	// 1. Main profile stock sectors
	masks := eng.MainProf.Masks(false)
	m.mainSectors = make([][]byte, len(eng.MainProf.Profile.Entries))
	for i := range eng.MainProf.Profile.Entries {
		sec := make([]byte, legacy.SectorSize)
		for k := 0; k < legacy.SectorSize; k++ {
			sec[k] = byte((i*31 + k*7) & 0xff)
		}
		m.mainSectors[i] = sec
	}
	// Apply disabled bytes for every catalog edit
	type fk struct {
		img string
		off int
	}
	idxByFile := make(map[fk]int)
	for _, row := range eng.MainProf.Profile.Entries {
		if row.Role == "target" {
			idxByFile[fk{row.Image, row.FileOffset}] = row.Index
		}
	}
	for i := range eng.MainProf.Catalog.Edits {
		e := &eng.MainProf.Catalog.Edits[i]
		for k, b := range e.Disabled {
			at := e.Offset + k
			secIdx := idxByFile[fk{e.Image, (at / legacy.SectorSize) * legacy.SectorSize}]
			m.mainSectors[secIdx][at%legacy.SectorSize] = b
		}
	}
	// Bind unmanaged/guard SHA-256 on the test copy of MainProf
	eng.MainProf.Volatile = nil
	for i := range eng.MainProf.Profile.Entries {
		row := &eng.MainProf.Profile.Entries[i]
		if row.Role == "target" {
			norm := make([]byte, legacy.SectorSize)
			copy(norm, m.mainSectors[i])
			for at := 0; at < legacy.SectorSize; at++ {
				if masks[i][at/8]&(1<<(at%8)) != 0 {
					norm[at] = 0
				}
			}
			for _, vo := range row.VolatileOffsets {
				norm[vo] = 0
			}
			s := sha256.Sum256(norm)
			row.UnmanagedSHA256 = hex.EncodeToString(s[:])
		} else {
			s := sha256.Sum256(m.mainSectors[i])
			row.SHA256 = hex.EncodeToString(s[:])
		}
	}

	// 2. FL23 68 stock sectors
	flMasks := eng.FL23.Masks()
	m.fl23Sectors = make([][]byte, len(eng.FL23.Recipe.Entries))
	for i := range eng.FL23.Recipe.Entries {
		row := &eng.FL23.Recipe.Entries[i]
		sec := make([]byte, legacy.SectorSize)
		for k := 0; k < legacy.SectorSize; k++ {
			sec[k] = byte((i*17 + k*13 + 3) & 0xff)
		}
		for _, ed := range row.Edits {
			copy(sec[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
		}
		m.fl23Sectors[i] = sec

		norm := make([]byte, legacy.SectorSize)
		for k := 0; k < legacy.SectorSize; k++ {
			if flMasks[i][k/8]&(1<<(k%8)) == 0 {
				norm[k] = sec[k]
			}
		}
		s := sha256.Sum256(norm)
		row.UnmanagedSHA256 = hex.EncodeToString(s[:])
		if len(row.SectorStates) > 0 {
			enSec := make([]byte, legacy.SectorSize)
			copy(enSec, sec)
			for _, ed := range row.Edits {
				copy(enSec[ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled)
			}
			sDis := sha256.Sum256(sec)
			sEn := sha256.Sum256(enSec)
			row.SectorStates = map[string]string{
				hex.EncodeToString(sDis[:]): "disabled",
				hex.EncodeToString(sEn[:]):  "enabled",
			}
		}
	}
	resIdx := 0
	for i := range eng.FL23.Recipe.Entries {
		if eng.FL23.EntryScope(eng.FL23.Recipe.Entries[i]) == "resident" {
			eng.PB.BaseRecipe.Entries[resIdx].UnmanagedSHA256 = eng.FL23.Recipe.Entries[i].UnmanagedSHA256
			resIdx++
		}
	}

	// 3. CP units (2 units)
	m.cpUnits = make([][]byte, len(eng.FL23.Recipe.CPUnits))
	for i := range eng.FL23.Recipe.CPUnits {
		spec := &eng.FL23.Recipe.CPUnits[i]
		buf := make([]byte, spec.Bytes)
		for _, ed := range spec.Edits {
			copy(buf[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
		}
		enBuf := make([]byte, spec.Bytes)
		copy(enBuf, buf)
		for _, ed := range spec.Edits {
			copy(enBuf[ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled)
		}
		sDis := sha256.Sum256(buf)
		sEn := sha256.Sum256(enBuf)
		spec.BeforeSHA256 = hex.EncodeToString(sDis[:])
		spec.AfterSHA256 = hex.EncodeToString(sEn[:])
		m.cpUnits[i] = buf
	}

	// 4. Custom sound menu-UI parts
	m.menuSectors = make([][][]byte, len(eng.FL23.MenuUIParts))
	for pi := range eng.FL23.MenuUIParts {
		part := &eng.FL23.MenuUIParts[pi]
		part.Manifest.InodeSize = 0
		part.Manifest.Volatile = nil
		secs := make([][]byte, len(part.Manifest.Entries))
		for ei := range part.Manifest.Entries {
			entry := &part.Manifest.Entries[ei]
			sec := make([]byte, legacy.SectorSize)
			for _, ed := range entry.Edits {
				copy(sec[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
			}
			secs[ei] = sec
			norm := make([]byte, legacy.SectorSize)
			for k := 0; k < legacy.SectorSize; k++ {
				if entry.Mask[k/8]&(1<<(k%8)) == 0 {
					norm[k] = sec[k]
				}
			}
			s := sha256.Sum256(norm)
			entry.UnmanagedSHA256 = hex.EncodeToString(s[:])
		}
		m.menuSectors[pi] = secs
	}
}

func (m *mockCamera) initSafeSettings() {
	// Safe defaults for all close-state & choice-state fields
	m.runtimeParams[0x17] = 0
	m.runtimeParams[0x18] = 0
	m.runtimeParams[0x66] = 0
	m.runtimeParams[0x376] = 0
	m.runtimeParams[0x377] = 0
	m.runtimeParams[0x1171] = 0
	m.runtimeParams[0x5a5] = 1  // ftp off
	m.runtimeParams[0x69a] = 0  // sound on
	m.runtimeParams[0x6b2] = 1  // shutter off
	m.runtimeParams[0x497] = 0  // exposure pasm
	m.runtimeParams[0x467] = 0  // cine_ei off
	m.runtimeParams[0x265] = 1  // ftp_transfer_canceling
	m.runtimeParams[0x93e] = 10 // ftp_transfer_state
	m.runtimeParams[0xe1a] = 1  // ftp_stopping
	m.runtimeParams[0xe13] = 0  // ftp_function_internal_state

	m.backupValues[0x02cf03e0] = []byte{1} // ftp off
	m.backupValues[0x02cf048b] = []byte{0} // sound on
	m.backupValues[0x02cf04a0] = []byte{1} // shutter off
	m.backupValues[0x02cf02ae] = []byte{0} // exposure pasm
	m.backupValues[0x02cf1018] = []byte{0} // cine_ei off

	// AP creative looks (stock ST = 0)
	for _, base := range []uint32{0x02cf0ccc, 0x02cf0fa9, 0x02cf0fc9} {
		for i := uint32(0); i < 6; i++ {
			m.backupValues[base+2*i] = []byte{0}
			m.backupValues[base+2*i+1] = make([]byte, 13)
		}
	}
	m.backupValues[0x02cf036f] = []byte{0}
	m.backupValues[0x02cf0370] = make([]byte, 13)

	// Choice fields (Simplified Chinese = 25, all custom keys = 0)
	bkZero := uint32(0)
	if len(m.choiceStateMan.EnumConversion.BackupByModel) > 0 {
		bkZero = m.choiceStateMan.EnumConversion.BackupByModel[0]
	}
	for _, fld := range m.choiceStateMan.Fields {
		if fld.ID == 0x5ea {
			m.choiceModel[fld.ID] = 25
			m.choiceBackup[fld.BackupKey] = 25
		} else {
			m.choiceModel[fld.ID] = 0
			m.choiceBackup[fld.BackupKey] = bkZero
		}
		if fld.BackupKey != 0 {
			buf := make([]byte, fld.BackupWidth)
			for i := 0; i < fld.BackupWidth && i < 4; i++ {
				buf[i] = byte(m.choiceBackup[fld.BackupKey] >> (8 * i))
			}
			m.backupValues[fld.BackupKey] = buf
		}
	}
}

func (m *mockCamera) enableLegacyMainFeatures(ids ...string) {
	want := make(map[string]bool)
	for _, id := range ids {
		want[id] = true
	}
	type fk struct {
		img string
		off int
	}
	idxByFile := make(map[fk]int)
	for _, row := range m.eng.MainProf.Profile.Entries {
		if row.Role == "target" {
			idxByFile[fk{row.Image, row.FileOffset}] = row.Index
		}
	}
	for i := range m.eng.MainProf.Catalog.Edits {
		e := &m.eng.MainProf.Catalog.Edits[i]
		if !want[e.Feature] {
			continue
		}
		for k, b := range e.Enabled {
			at := e.Offset + k
			secIdx := idxByFile[fk{e.Image, (at / legacy.SectorSize) * legacy.SectorSize}]
			m.mainSectors[secIdx][at%legacy.SectorSize] = b
		}
	}
}

func (m *mockCamera) enableLegacyFL23Full(withCustomSound bool) {
	for i, row := range m.eng.FL23.Recipe.Entries {
		for _, ed := range row.Edits {
			copy(m.fl23Sectors[i][ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled)
		}
	}
	for i, spec := range m.eng.FL23.Recipe.CPUnits {
		for _, ed := range spec.Edits {
			copy(m.cpUnits[i][ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled)
		}
	}
	// Mark /setting/fl23 with rev-13 flags=15 (FL23 + Names + Sound + Cine EI) SHA-256
	// by setting synthetic bytes whose digest matches a known variant if we override KnownCarrierBySHA.
	fakeCarrier := []byte("MOCK-LEGACY-P67-REV13-CARRIER")
	sum := sha256.Sum256(fakeCarrier)
	m.settingFL23 = fakeCarrier
	m.eng.FL23.KnownCarrierBySHA[hex.EncodeToString(sum[:])] = legacy.CarrierSpec{
		Flags: 15, Revision: 13, Bytes: len(fakeCarrier), SHA256: hex.EncodeToString(sum[:]),
	}
	if withCustomSound {
		for pi, part := range m.eng.FL23.MenuUIParts {
			for ei, entry := range part.Manifest.Entries {
				for _, ed := range entry.Edits {
					copy(m.menuSectors[pi][ei][ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled)
				}
			}
		}
		m.soundSlots[1] = buildTestSlotRecord(1, "leica_m11.wav", []byte("RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\xc0\x5d\x00\x00\x80\xbb\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"))
		m.soundSlots[2] = buildTestSlotRecord(2, "film_click.wav", []byte("RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\xc0\x5d\x00\x00\x80\xbb\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"))
	}
}

func buildTestSlotRecord(slot uint32, name string, wav []byte) []byte {
	nameBytes := []byte(name)
	total := 128 + len(nameBytes) + len(wav)
	rec := make([]byte, total)
	copy(rec[0:4], "CSND")
	binary.LittleEndian.PutUint32(rec[4:8], 2)
	binary.LittleEndian.PutUint32(rec[8:12], slot)
	binary.LittleEndian.PutUint32(rec[12:16], (slot<<28)|1)
	binary.LittleEndian.PutUint32(rec[16:20], uint32(len(wav)))
	binary.LittleEndian.PutUint32(rec[20:24], uint32(len(nameBytes)))
	binary.LittleEndian.PutUint32(rec[24:28], uint32(total))
	binary.LittleEndian.PutUint32(rec[28:32], 2)
	wSum := sha256.Sum256(wav)
	copy(rec[32:64], wSum[:])
	copy(rec[128:128+len(nameBytes)], nameBytes)
	copy(rec[128+len(nameBytes):], wav)
	crc := crc32.Update(crc32.ChecksumIEEE(rec[:64]), crc32.IEEETable, rec[68:])
	binary.LittleEndian.PutUint32(rec[64:68], crc)
	return rec
}

// HostDriver implementation
func (m *mockCamera) CheckAccess() (usb.AccessCheck, error) {
	return usb.AccessCheck{Platform: "mock", CameraDetected: true, DriverReady: true, ReadyToConnect: true}, nil
}
func (m *mockCamera) PrepareAccess(func(string)) error { return nil }
func (m *mockCamera) OpenSession(string, func(string)) (usb.CameraSession, error) {
	return &mockSession{cam: m}, nil
}
func (m *mockCamera) RestoreStorageDriver(progress func(string)) (usb.DriverRestoreResult, error) {
	return usb.DriverRestoreResult{Platform: "mock", AlreadyStock: true, Restored: true}, nil
}
func (m *mockCamera) Shutdown() {}

type mockSession struct {
	cam         *mockCamera
	uncertain   bool
	restored    bool
	rebootArmed bool
}

func (s *mockSession) IdentitySHA256() string    { return "mock-a6700-body-sha256" }
func (s *mockSession) ProductName() string       { return "ILCE-6700" }
func (s *mockSession) Restore() error            { s.restored = true; return nil }
func (s *mockSession) MarkUncertain(string)      { s.uncertain = true }
func (s *mockSession) MarkRebootArmed()          { s.rebootArmed = true }
func (s *mockSession) IsUncertain() bool         { return s.uncertain }
func (s *mockSession) IsServiceRestored() bool   { return s.restored }
func (s *mockSession) GetCleanupWarning() string { return "" }
func (s *mockSession) Close(func(string)) (bool, bool, error) {
	s.restored = true
	return true, true, nil
}

func (s *mockSession) ReadBackup(key uint32) ([]byte, error) {
	v, ok := s.cam.backupValues[key]
	if !ok {
		return nil, errors.New("missing mock backup key")
	}
	cp := make([]byte, len(v))
	copy(cp, v)
	return cp, nil
}

func (s *mockSession) ReadCPUnit(key uint32, expectedBytes int) ([]byte, error) {
	for i, spec := range s.cam.eng.FL23.Recipe.CPUnits {
		if spec.Key == key && spec.Bytes == expectedBytes {
			cp := make([]byte, len(s.cam.cpUnits[i]))
			copy(cp, s.cam.cpUnits[i])
			return cp, nil
		}
	}
	return nil, errors.New("unknown CP unit")
}

func (s *mockSession) WriteCPUnit(key uint32, value []byte) error {
	for i, spec := range s.cam.eng.FL23.Recipe.CPUnits {
		if spec.Key == key {
			cp := make([]byte, len(value))
			copy(cp, value)
			s.cam.cpUnits[i] = cp
			return nil
		}
	}
	return errors.New("unknown CP unit")
}

func (s *mockSession) SaveCP() error { return nil }

func (s *mockSession) Invoke(elf, cfg []byte) ([]byte, error) {
	cam := s.cam
	// 0. Guarded cold-reboot helper
	if len(cfg) >= 16 && binary.LittleEndian.Uint64(cfg[0:8]) == powerbox.ColdRebootReqMagic {
		rep := make([]byte, 136)
		binary.LittleEndian.PutUint64(rep[0:8], powerbox.ColdRebootReplyMagic)
		binary.LittleEndian.PutUint64(rep[8:16], 0)
		binary.LittleEndian.PutUint32(rep[32:36], powerbox.ColdRebootAllGuards)
		if binary.LittleEndian.Uint32(cfg[8:12]) == 1 {
			binary.LittleEndian.PutUint32(rep[56:60], 1)
		}
		binary.LittleEndian.PutUint32(rep[60:64], 124)
		return rep, nil
	}
	// 1. Main reader/writer & FL23 reader/writer & PB Stage-0 base reader/writer & Menu-UI reader/writer
	if len(cfg) >= 56 && (string(cfg[0:4]) == "A67Q" || string(cfg[0:4]) == "A67W") {
		nonce := cfg[8:24]
		digHex := hex.EncodeToString(cfg[24:56])
		var secs [][]byte
		switch digHex {
		case cam.eng.MainProf.ProfileSHA256:
			secs = cam.mainSectors
		case cam.eng.FL23.Recipe.ProfileSHA256:
			if cam.fl23GuardFail {
				return packA67R(nonce, 1, nil), nil
			}
			secs = cam.fl23Sectors
		case cam.eng.PB.BaseRecipe.ProfileSHA256:
			if cam.baseGuardFail {
				return packA67R(nonce, 1, nil), nil
			}
			secs = cam.fl23Sectors[len(cam.fl23Sectors)-13:]
		default:
			for pi, part := range cam.eng.FL23.MenuUIParts {
				if part.Manifest.ProfileSHA256 == digHex {
					secs = cam.menuSectors[pi]
					break
				}
			}
		}
		if secs == nil {
			return nil, errors.New("unknown profile digest in mock Invoke")
		}
		if string(cfg[0:4]) == "A67W" {
			for i := range secs {
				base := 56 + i*1024
				before := cfg[base : base+512]
				after := cfg[base+512 : base+1024]
				if !bytes.Equal(secs[i], before) {
					return packA67R(nonce, 1, nil), nil
				}
				copy(secs[i], after)
			}
			return packA67R(nonce, 0, nil), nil
		}
		return packA67R(nonce, 0, secs), nil
	}

	// 2. pb_setting_tool (F3FILE01)
	if len(cfg) >= 32 && binary.LittleEndian.Uint64(cfg[0:8]) == powerbox.SettingToolMagic {
		op := binary.LittleEndian.Uint64(cfg[8:16])
		off := binary.LittleEndian.Uint64(cfg[16:24])
		length := binary.LittleEndian.Uint64(cfg[24:32])
		rep := make([]byte, 64)
		binary.LittleEndian.PutUint64(rep[0:8], powerbox.SettingToolMagic)
		switch op {
		case 0: // begin
			cam.settingFL23Tmp = nil
		case 1: // chunk
			need := int(off + length)
			if len(cam.settingFL23Tmp) < need {
				ext := make([]byte, need)
				copy(ext, cam.settingFL23Tmp)
				cam.settingFL23Tmp = ext
			}
			copy(cam.settingFL23Tmp[off:off+length], cfg[32:32+length])
			binary.LittleEndian.PutUint64(rep[16:24], length)
		case 2: // commit
			cam.settingFL23 = append([]byte(nil), cam.settingFL23Tmp...)
			cam.settingFL23Tmp = nil
		case 3: // probe
			if cam.settingFL23 == nil {
				errNeg := int64(-2)
				binary.LittleEndian.PutUint64(rep[8:16], uint64(errNeg))
			} else {
				binary.LittleEndian.PutUint64(rep[16:24], uint64(len(cam.settingFL23)))
				h := sha256.Sum256(cam.settingFL23)
				copy(rep[32:64], h[:])
			}
		case 4: // unlink
			cam.settingFL23 = nil
		case 5: // reset-core-slots
			binary.LittleEndian.PutUint64(rep[16:24], uint64(cam.pbCoreSlotsMask))
			cam.pbCoreSlotsMask = 0
		}
		return rep, nil
	}

	// 3. pb_observer (PBOBS)
	if string(cfg) == "PBOBS" {
		rep := make([]byte, 1024)
		binary.LittleEndian.PutUint64(rep[0:8], powerbox.ObserverMagic)
		binary.LittleEndian.PutUint64(rep[16:24], 1234)
		menuCnt := uint64(16)
		if cam.pbMenuMounted {
			menuCnt = 17
		}
		binary.LittleEndian.PutUint64(rep[32:40], menuCnt)
		copy(rep[64:], "mock-boot-id")
		if cam.pbWifiSession != "" {
			binary.LittleEndian.PutUint64(rep[48:56], uint64(len(cam.pbWifiSession)))
			copy(rep[160:], cam.pbWifiSession)
		}
		if cam.pbBootLog {
			binary.LittleEndian.PutUint64(rep[56:64], 64)
			copy(rep[320:], "PBLOG01\x00")
		}
		return rep, nil
	}

	// 4. FL23 files.elf (A67F)
	if len(cfg) >= 72 && string(cfg[0:4]) == "A67F" {
		nonce := cfg[8:24]
		op := binary.LittleEndian.Uint32(cfg[56:60])
		if op == 6 {
			cam.settingFL23 = nil
		}
		rep := make([]byte, 44)
		copy(rep[0:4], "A67F")
		binary.LittleEndian.PutUint32(rep[4:8], 1)
		copy(rep[8:24], nonce)
		return rep, nil
	}

	// 5. close-state (kind 75), close-setting (kind 76), choice-state (kind 77)
	if len(cfg) == 40 && string(cfg[0:4]) == "A67P" {
		nonce := cfg[8:24]
		kind := binary.LittleEndian.Uint32(cfg[24:28])
		switch kind {
		case 75:
			rep := make([]byte, 1068)
			copy(rep[0:4], "A67B")
			binary.LittleEndian.PutUint32(rep[4:8], 1)
			copy(rep[8:24], nonce)
			binary.LittleEndian.PutUint32(rep[28:32], 75)
			binary.LittleEndian.PutUint32(rep[40:44], 1024)
			binary.LittleEndian.PutUint64(rep[44+0*8:], 1)
			binary.LittleEndian.PutUint64(rep[44+1*8:], 100)
			binary.LittleEndian.PutUint64(rep[44+2*8:], 101)
			binary.LittleEndian.PutUint64(rep[44+3*8:], 0x100000)
			binary.LittleEndian.PutUint64(rep[44+4*8:], 2)
			binary.LittleEndian.PutUint64(rep[44+5*8:], uint64(len(cam.closeStateMan.Fields)))
			binary.LittleEndian.PutUint64(rep[44+6*8:], uint64(len(cam.closeStateMan.Guards)))
			binary.LittleEndian.PutUint64(rep[44+8*8:], 0x200000)
			for i, fld := range cam.closeStateMan.Fields {
				off := 300 + i*16
				binary.LittleEndian.PutUint32(rep[off:off+4], fld.ID)
				binary.LittleEndian.PutUint32(rep[off+4:off+8], fld.Width)
				v := cam.runtimeParams[fld.ID]
				if fld.Width == 1 {
					rep[off+8] = byte(v)
					rep[off+9] = byte(v)
				} else {
					binary.LittleEndian.PutUint32(rep[off+8:off+12], v)
					binary.LittleEndian.PutUint32(rep[off+12:off+16], v)
				}
			}
			return rep, nil
		case 76:
			order := binary.LittleEndian.Uint32(cfg[28:32])
			switch order {
			case 1: // ftp -> off (1)
				cam.runtimeParams[0x5a5] = 1
				cam.backupValues[0x02cf03e0] = []byte{1}
			case 2: // sound -> on (0)
				cam.runtimeParams[0x69a] = 0
				cam.backupValues[0x02cf048b] = []byte{0}
			case 3: // shutter -> off (1)
				cam.runtimeParams[0x6b2] = 1
				cam.backupValues[0x02cf04a0] = []byte{1}
			case 4: // exposure -> pasm (0)
				cam.runtimeParams[0x497] = 0
				cam.backupValues[0x02cf02ae] = []byte{0}
			case 5: // cine_ei -> off (0)
				cam.runtimeParams[0x467] = 0
				cam.backupValues[0x02cf1018] = []byte{0}
			}
			rep := make([]byte, 1068)
			copy(rep[0:4], "A67B")
			binary.LittleEndian.PutUint32(rep[4:8], 1)
			copy(rep[8:24], nonce)
			binary.LittleEndian.PutUint32(rep[28:32], 76)
			copy(rep[32:40], cfg[28:36])
			binary.LittleEndian.PutUint32(rep[40:44], 1024)
			binary.LittleEndian.PutUint64(rep[44+20*8:], 1)
			binary.LittleEndian.PutUint64(rep[44+21*8:], 1)
			return rep, nil
		case 77:
			rep := make([]byte, 44+1280)
			copy(rep[0:4], "A67B")
			binary.LittleEndian.PutUint32(rep[4:8], 1)
			copy(rep[8:24], nonce)
			binary.LittleEndian.PutUint32(rep[28:32], 77)
			binary.LittleEndian.PutUint32(rep[40:44], 1280)
			binary.LittleEndian.PutUint64(rep[44+0*8:], 1)
			binary.LittleEndian.PutUint64(rep[44+1*8:], 100)
			binary.LittleEndian.PutUint64(rep[44+2*8:], 101)
			binary.LittleEndian.PutUint64(rep[44+3*8:], 0x100000)
			binary.LittleEndian.PutUint64(rep[44+4*8:], 2)
			binary.LittleEndian.PutUint64(rep[44+5*8:], uint64(len(cam.choiceStateMan.Fields)))
			binary.LittleEndian.PutUint64(rep[44+6*8:], uint64(len(cam.choiceStateMan.Guards)))
			for i, fld := range cam.choiceStateMan.Fields {
				off := 300 + i*16
				binary.LittleEndian.PutUint32(rep[off:off+4], fld.ID)
				binary.LittleEndian.PutUint32(rep[off+4:off+8], 4)
				binary.LittleEndian.PutUint32(rep[off+8:off+12], cam.choiceModel[fld.ID])
				binary.LittleEndian.PutUint32(rep[off+12:off+16], cam.choiceModel[fld.ID])
			}
			return rep, nil
		}
	}

	// 6. custom-sound reader (CSNI) and wipe (CSND v4)
	if len(cfg) == 72 && string(cfg[0:4]) == "CSNI" {
		nonce := cfg[8:24]
		slot := binary.LittleEndian.Uint32(cfg[56:60])
		rec := cam.soundSlots[slot]
		rep := make([]byte, 44+len(rec))
		copy(rep[0:4], "CSNR")
		binary.LittleEndian.PutUint32(rep[4:8], 1)
		copy(rep[8:24], nonce)
		binary.LittleEndian.PutUint32(rep[28:32], slot)
		binary.LittleEndian.PutUint32(rep[32:36], uint32(len(rec)))
		if len(rec) > 0 {
			binary.LittleEndian.PutUint32(rep[40:44], 1)
			copy(rep[44:], rec)
		}
		return rep, nil
	}
	if len(cfg) == 72 && string(cfg[0:4]) == "CSND" {
		nonce := cfg[8:24]
		cam.csndWiped = true
		cam.soundSlots = map[uint32][]byte{}
		return packA67R(nonce, 0, nil), nil
	}

	return nil, errors.New("unhandled ELF call in mockCamera")
}

func packA67R(nonce []byte, status int32, sectors [][]byte) []byte {
	rep := make([]byte, 44+len(sectors)*512)
	copy(rep[0:4], "A67R")
	binary.LittleEndian.PutUint32(rep[4:8], 1)
	copy(rep[8:24], nonce)
	binary.LittleEndian.PutUint32(rep[24:28], uint32(status))
	binary.LittleEndian.PutUint32(rep[28:32], uint32(len(sectors)))
	binary.LittleEndian.PutUint32(rep[32:36], 0xffffffff)
	for i, s := range sectors {
		copy(rep[44+i*512:44+(i+1)*512], s)
	}
	return rep
}

func TestNewUserDirectInstallAndMaintenance(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// 1. Inspect pure stock
	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModeStock || ins.RecommendedAction != "install" {
		t.Fatalf("expected ModeStock/install, got %s/%s", ins.Mode, ins.RecommendedAction)
	}

	// 2. Direct install
	execRes, err := eng.Execute("install", ExecuteOptions{}, nil)
	if err != nil || execRes.Status != "INSTALLED" || !execRes.Verified {
		t.Fatalf("install failed: res=%+v err=%v", execRes, err)
	}
	if execRes.MarketURL != WelcomeInstallURL {
		t.Fatalf("expected WelcomeInstallURL %s, got %s", WelcomeInstallURL, execRes.MarketURL)
	}
	if !execRes.ColdRebootTriggered {
		t.Fatalf("expected ColdRebootTriggered=true after verified install")
	}
	if !bytes.Equal(cam.settingFL23, eng.PB.Carrier) {
		t.Fatal("settingFL23 does not match verified PB carrier")
	}

	// 3. Re-inspect recognizes PowerBox installed & idempotent install returns ALREADY_INSTALLED
	cam.pbMenuMounted = true
	ins2, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins2.Mode != ModePowerBoxInstalled || !ins2.CarrierMatchesTarget {
		t.Fatalf("expected ModePowerBoxInstalled, got %s (match=%v)", ins2.Mode, ins2.CarrierMatchesTarget)
	}
	exec2, err := eng.Execute("install", ExecuteOptions{}, nil)
	if err != nil || exec2.Status != "ALREADY_INSTALLED" {
		t.Fatalf("expected ALREADY_INSTALLED, got %+v err=%v", exec2, err)
	}
	if exec2.ColdRebootTriggered {
		t.Fatalf("expected ColdRebootTriggered=false on ALREADY_INSTALLED no-op")
	}

	// 4. Reset core slots & Uninstall back to 100% pure stock
	cam.pbCoreSlotsMask = 0b111
	resetRes, err := eng.Execute("reset_core_slots", ExecuteOptions{}, nil)
	if err != nil || resetRes.Status != "CORE_SLOTS_RESET" || len(resetRes.CoreSlotsRemoved) != 3 {
		t.Fatalf("reset_core_slots failed: %+v err=%v", resetRes, err)
	}
	unRes, err := eng.Execute("uninstall", ExecuteOptions{}, nil)
	if err != nil || unRes.Status != "UNINSTALLED" || cam.settingFL23 != nil {
		t.Fatalf("uninstall failed: %+v err=%v", unRes, err)
	}
	cam.pbMenuMounted = false
	ins3, err := eng.Inspect(nil)
	if err != nil || ins3.Mode != ModeStock {
		t.Fatalf("expected return to ModeStock after uninstall, got %+v err=%v", ins3, err)
	}
}

func TestLegacyPowerful6700FullMigrationAndBackup(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// Enable ALL Powerful6700 features!
	cam.enableLegacyMainFeatures("ftp", "shutter", "exposure", "native_english", "sound")
	cam.enableLegacyFL23Full(true)

	// 1. Even while camera language is English (0), migration now preserves native_english seamlessly instead of blocking!
	cam.choiceModel[0x5ea] = 0
	for _, fld := range cam.choiceStateMan.Fields {
		if fld.ID == 0x5ea {
			buf := make([]byte, fld.BackupWidth)
			cam.backupValues[fld.BackupKey] = buf // 0 = English
		}
	}
	cam.runtimeParams[0x6b2] = 0 // shutter on (auto-resettable)
	cam.backupValues[0x02cf04a0] = []byte{0}
	cam.runtimeParams[0x497] = 1 // exposure flexible (auto-resettable)
	cam.backupValues[0x02cf02ae] = []byte{1}

	insReady, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if insReady.Mode != ModeLegacyPowerful || insReady.RecommendedAction != "migrate" || !insReady.PreserveNativeEnglish {
		t.Fatalf("expected migrate ready with PreserveNativeEnglish=true, got mode=%s action=%s preserve=%v err=%s",
			insReady.Mode, insReady.RecommendedAction, insReady.PreserveNativeEnglish, insReady.APCreativeLookError)
	}

	// Execute one-click migration (restore other legacy features + preserve English + write PowerBox core)!
	migRes, err := eng.Execute("migrate", ExecuteOptions{}, nil)
	if err != nil || migRes.Status != "MIGRATED" || !migRes.Verified {
		t.Fatalf("migrate failed: %+v err=%v", migRes, err)
	}
	if !cam.csndWiped {
		t.Fatal("expected /setting/csnd to be wiped during migration")
	}
	if !bytes.Equal(cam.settingFL23, eng.PB.Carrier) {
		t.Fatal("expected PowerBox 1.0.18 carrier installed after migration")
	}
	if migRes.MarketURL != WelcomeMigrateURL {
		t.Fatalf("expected WelcomeMigrateURL %s, got %s", WelcomeMigrateURL, migRes.MarketURL)
	}
}

func TestWildcardResidueAndRegionalLanguageCompatibleDirectInstall(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// Simulate Wildcard post-uninstall residues:
	//  - CP Backup units (0x02a40001 / 0x02a4000d) differ from stock hash
	//  - /dev/nflasha8 CP guard sectors differ
	//  - old 68-sector fl23/reader.elf fails on superblock runtime drift / CP guard
	//  - non-CN language set in Backup
	cam.cpUnits[0][0] ^= 0xff
	cam.cpUnits[1][0] ^= 0xaa
	cam.fl23GuardFail = true
	for i, row := range eng.MainProf.Profile.Entries {
		if row.Device == 2 { // /dev/nflasha8
			cam.mainSectors[i][0] ^= 0x55
		}
	}
	for _, fld := range cam.choiceStateMan.Fields {
		if fld.ID == 0x5ea {
			cam.choiceModel[0x5ea] = 0
			cam.backupValues[fld.BackupKey] = make([]byte, fld.BackupWidth)
		}
	}

	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModeStock || ins.RecommendedAction != "install" {
		t.Fatalf("expected Wildcard residue + regional language to allow direct install, got %s/%s (reason=%s)",
			ins.Mode, ins.RecommendedAction, ins.BlockReason)
	}
	if len(ins.CompatNotes) == 0 {
		t.Fatal("expected compat_notes to be recorded for Wildcard/CP residue")
	}

	execRes, err := eng.Execute("install", ExecuteOptions{}, nil)
	if err != nil || execRes.Status != "INSTALLED" || !execRes.Verified {
		t.Fatalf("direct install on Wildcard-residue camera failed: %+v err=%v", execRes, err)
	}
	if !bytes.Equal(cam.settingFL23, eng.PB.Carrier) {
		t.Fatal("expected PowerBox carrier installed")
	}
}

func TestExternalAppLanguagePatchCompatibleWhilePilotRemainsBlocked(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// 1. External appFw.so language byte change on non-guard target sector -> compatible for direct PB base install!
	for i, row := range eng.MainProf.Profile.Entries {
		if row.Role == "target" && row.Image == "app" {
			cam.mainSectors[i][0] ^= 0x33
			break
		}
	}
	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModeStock || ins.RecommendedAction != "install" {
		t.Fatalf("expected external app language patch to be compatible for direct install, got %s/%s (reason=%s)",
			ins.Mode, ins.RecommendedAction, ins.BlockReason)
	}

	// 2. Pilot / WBI2 header cleared (pb_base_reader.elf fails) -> MUST stay strictly blocked!
	cam.baseGuardFail = true
	insPilot, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if insPilot.Mode != ModeBlocked || insPilot.RecommendedAction != "blocked" {
		t.Fatalf("expected Pilot / WBI2 mismatch to remain blocked, got %s/%s", insPilot.Mode, insPilot.RecommendedAction)
	}
}

func TestBlocksWhenFL23SelectedOrPendingIntentExists(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam
	cam.enableLegacyFL23Full(false)
	// Select FL2 (17) in main creative look!
	cam.backupValues[0x02cf036f] = []byte{17}

	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.RecommendedAction != "prepare_required" || ins.APCreativeLookError == "" {
		t.Fatalf("expected AP creative look blocker, got %+v", ins)
	}

	// Simulate an unclosed prior Powerful6700 write-intent -> must refuse ALL operations!
	unclosedDir := filepath.Join(stateDir, "runs", "unclosed-test")
	if err := os.MkdirAll(unclosedDir, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(unclosedDir, "write-intent.json"), []byte(`{"action":"unlock"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := eng.Inspect(nil); err == nil {
		t.Fatal("expected pending unclosed write-intent to block new inspection/writes")
	}
}

func TestPowerBoxObserverNeverLeaksPIN(t *testing.T) {
	rep := make([]byte, 1024)
	binary.LittleEndian.PutUint64(rep[0:8], powerbox.ObserverMagic)
	wifi := "active=1\nip=192.168.1.42\nport=6700\npin=9876\nboot_gen=250\n"
	binary.LittleEndian.PutUint64(rep[48:56], uint64(len(wifi)))
	copy(rep[160:], wifi)

	obs, err := powerbox.ParseObserverReply(rep)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(obs.WifiSession, "9876") || strings.Contains(obs.WifiSession, "pin") {
		t.Fatalf("PIN leaked into WifiSession: %q", obs.WifiSession)
	}
	if !strings.Contains(obs.WifiSession, "ip=192.168.1.42") || !strings.Contains(obs.WifiSession, "boot_gen=250") {
		t.Fatalf("expected typed public fields, got %q", obs.WifiSession)
	}
}

func TestLockContentionRefusesConcurrentWriter(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	h1, err := lock.Acquire(stateDir, false)
	if err != nil {
		t.Fatal(err)
	}
	defer h1.Release()

	if _, err := lock.Acquire(stateDir, false); !errors.Is(err, lock.ErrDeviceBusy) {
		t.Fatalf("expected ErrDeviceBusy, got %v", err)
	}
}

func TestAlreadyPowerBoxWithPersistentNativeFeaturesStaysPowerBox(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// First install PowerBox base
	if res, err := eng.Execute("install", ExecuteOptions{}, nil); err != nil || res.Status != "INSTALLED" {
		t.Fatalf("install failed: %+v %v", res, err)
	}
	cam.pbMenuMounted = true
	// Now simulate PB-installed persistent FTP & shutter-off in main sectors
	cam.enableLegacyMainFeatures("ftp", "shutter")

	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModePowerBoxInstalled || ins.RecommendedAction != "open_market" {
		t.Fatalf("PB camera with persistent features misclassified as %s/%s", ins.Mode, ins.RecommendedAction)
	}
}

func TestCustomKeyBoundBlocksMigration(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam
	cam.enableLegacyMainFeatures("exposure")

	// Bind video C1 (0x614) to exposure toggle choice 0x171
	for _, fld := range cam.choiceStateMan.Fields {
		if fld.ID == 0x614 {
			cam.choiceModel[fld.ID] = 0x171
			bkVal := cam.choiceStateMan.EnumConversion.BackupByModel[0x171]
			buf := make([]byte, fld.BackupWidth)
			for i := 0; i < fld.BackupWidth && i < 4; i++ {
				buf[i] = byte(bkVal >> (8 * i))
			}
			cam.backupValues[fld.BackupKey] = buf
		}
	}

	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModeLegacyPowerful || ins.RecommendedAction != "prepare_required" {
		t.Fatalf("expected exposure key binding to block migration, got %s/%s", ins.Mode, ins.RecommendedAction)
	}
	if _, err := eng.Execute("migrate", ExecuteOptions{}, nil); err == nil {
		t.Fatal("expected Execute(migrate) to fail closed when custom key is bound")
	}
}

func TestHostStatusSeparatesUSBFromLockAndRecovers(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", dir)
	eng := &Engine{StateDir: dir, Driver: &mockCamera{}}
	h, err := lock.Acquire(dir, false)
	if err != nil {
		t.Fatal(err)
	}
	st, err := eng.CheckHost()
	h.Release()
	if err != nil || !st.CameraDetected || st.ReadyToConnect || !st.LockBusy || strings.Contains(st.Message, dir) {
		t.Fatalf("busy status: %+v %v", st, err)
	}
	st, err = eng.CheckHost()
	if err != nil || st.LockBusy || !st.ReadyToConnect {
		t.Fatalf("stale file should not block: %+v %v", st, err)
	}
}
