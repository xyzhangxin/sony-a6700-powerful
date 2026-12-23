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

// Exact released fingerprints. Never infer a writable version from a stale boot log.
const state111SHA = "30f71eac5856d1318bf55ff92e5850f393e3bf3916e232bd017b04c5694c1cf7"
const state1024SHA = "1c1d00e9a40153560526251335729c01dd5356af6db56ba5e47a8c858dcaa78e"
const state1023SHA = "e1a2ffc5cac39f0e2f74e8711609fae502fabc29d6d51871cfc378cb09d094c4"
const carrier112SHA = "d9dc9c6eb9089d17ca84512c048c93c5b01e3f879e8499e33c614da50d1dc14b"
const carrier110SHA = "eaf1c975d0bdc6686badabe85aba73fabf10d3fdf82e333f9ed7cd0a0b23532b"
const carrier1024SHA = "4b681cf0a0fc1d1e83dc137bb65e4cc39f1b2e6ab9ec393a8a2c41c3293f4d2f"
const carrier1023SHA = "fa7ee0a5236d19eed857fbca0c28bb6e01056d8f87a8c554680624311f8c58ca"
const carrier1022SHA = "c97ed33f593c52f2ea37b1dce68f0dd182bb4f4d744f5625843c1fe31ce95588"

// mockCamera emulates an ILCE-6700 FW 2.00 camera across all native ELFs, Backup keys, and CP units.
type mockCamera struct {
	eng                        *Engine
	mainSectors                [][]byte
	fl23Sectors                [][]byte
	menuSectors                [][][]byte
	cpUnits                    [][]byte
	cpReads, cpWrites, cpSaves int
	cpReadHook                 func(int, []byte) ([]byte, error)
	settingFL23                []byte
	settingFL23Tmp             []byte
	simulate1022               bool
	simulate1023               bool
	simulate1024, simulate110  bool
	valid111Slot               bool
	audioShadowZero            bool
	audioChanges               bool
	audioResetCount            int
	slotMask                   uint64
	valid1023Slot              bool
	valid1024Slot, swapSlot    bool
	archiveFails               bool
	archived                   int
	corruptTemp                bool
	pbCoreSlotsMask            int64
	pbMenuMounted              bool
	pbBootLog                  bool
	pbWifiSession              string
	pbL1Record                 []byte
	pbBootLogRaw               []byte
	pbPendingRaw               []byte
	l1CorruptAfter             bool
	l1WriteCalls               int
	identityOverride           string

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
			s.cam.cpReads++
			if s.cam.cpReadHook != nil {
				return s.cam.cpReadHook(s.cam.cpReads, cp)
			}
			return cp, nil
		}
	}
	return nil, errors.New("unknown CP unit")
}

func (s *mockSession) WriteCPUnit(key uint32, value []byte) error {
	s.cam.cpWrites++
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

func (s *mockSession) SaveCP() error { s.cam.cpSaves++; return nil }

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
			if cam.swapSlot {
				cam.valid1024Slot, cam.valid1023Slot = true, false
			}
			cam.settingFL23 = append([]byte(nil), cam.settingFL23Tmp...)
			cam.settingFL23Tmp = nil
		case 6:
			binary.LittleEndian.PutUint64(rep[24:32], 6)
			binary.LittleEndian.PutUint64(rep[16:24], cam.slotMask)
		case 8, 9:
			binary.LittleEndian.PutUint64(rep[24:32], op)
			code, proof := uint64(10023), state1023SHA
			if cam.valid1024Slot {
				code, proof = 10024, state1024SHA
			}
			if cam.valid111Slot {
				code, proof = 10101, state111SHA
			}
			if !(cam.valid1023Slot || cam.valid1024Slot || cam.valid111Slot) || (op == 9 && (off != code || cam.archiveFails || cam.slotMask != 3)) {
				binary.LittleEndian.PutUint64(rep[8:16], ^uint64(0))
				break
			}
			if op == 9 {
				cam.archived++
				cam.slotMask = 2
			}
			binary.LittleEndian.PutUint64(rep[16:24], cam.slotMask)
			digest, _ := hex.DecodeString(proof)
			copy(rep[32:], digest)
		case 7:
			h := sha256.Sum256(cam.settingFL23Tmp)
			if cam.corruptTemp {
				h[0] ^= 1
			}
			binary.LittleEndian.PutUint64(rep[16:24], uint64(len(cam.settingFL23Tmp)))
			copy(rep[32:64], h[:])
		case 3: // probe
			if cam.simulate110 && string(cam.settingFL23) == "fixture110" {
				binary.LittleEndian.PutUint64(rep[16:24], 289832)
				digest, _ := hex.DecodeString(carrier110SHA)
				copy(rep[32:64], digest)
				break
			}
			if cam.simulate1024 && string(cam.settingFL23) == "fixture1024" {
				binary.LittleEndian.PutUint64(rep[16:24], 289944)
				digest, _ := hex.DecodeString(carrier1024SHA)
				copy(rep[32:64], digest)
				break
			}
			if cam.simulate1023 && bytes.Equal(cam.settingFL23, []byte("fixture1023")) {
				binary.LittleEndian.PutUint64(rep[16:24], 281320)
				digest, _ := hex.DecodeString(carrier1023SHA)
				copy(rep[32:64], digest)
				break
			}
			if cam.simulate1022 && bytes.Equal(cam.settingFL23, []byte("fixture1022")) {
				binary.LittleEndian.PutUint64(rep[16:24], 270568)
				digest, _ := hex.DecodeString(carrier1022SHA)
				copy(rep[32:64], digest)
				break
			}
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
		if len(cam.pbL1Record) == 32 {
			binary.LittleEndian.PutUint64(rep[40:48], 32)
			copy(rep[128:160], cam.pbL1Record)
		}
		if cam.pbWifiSession != "" {
			binary.LittleEndian.PutUint64(rep[48:56], uint64(len(cam.pbWifiSession)))
			copy(rep[160:], cam.pbWifiSession)
		}
		if len(cam.pbBootLogRaw) > 0 {
			n := len(cam.pbBootLogRaw)
			if n > 192 {
				n = 192
			}
			binary.LittleEndian.PutUint64(rep[56:64], uint64(n))
			copy(rep[320:320+n], cam.pbBootLogRaw[:n])
		} else if cam.pbBootLog {
			binary.LittleEndian.PutUint64(rep[56:64], 64)
			copy(rep[320:], "PBLOG01\x00")
		}
		if len(cam.pbPendingRaw) == 128 {
			copy(rep[512:640], cam.pbPendingRaw)
		}
		return rep, nil
	}

	// 3b. pb_l1_tool (PBL1TX01)
	if len(cfg) == powerbox.L1RequestBytes && string(cfg[0:8]) == "PBL1TX01" {
		op := binary.LittleEndian.Uint32(cfg[12:16])
		nonce := cfg[16:32]
		rep := make([]byte, powerbox.L1ReplyBytes)
		copy(rep[0:8], "PBL1RX01")
		binary.LittleEndian.PutUint32(rep[8:12], 1)
		copy(rep[16:32], nonce)
		if len(cam.pbL1Record) != 32 {
			neg := int32(-2)
			binary.LittleEndian.PutUint32(rep[12:16], uint32(neg))
			return rep, nil
		}
		copy(rep[40:72], cam.pbL1Record)
		copy(rep[104:136], cam.pbL1Record)
		switch op {
		case 0:
			copy(rep[72:104], cam.pbL1Record)
		case 1:
			cam.l1WriteCalls++
			beforeReq := cfg[32:64]
			if !bytes.Equal(beforeReq, cam.pbL1Record) {
				neg := int32(-116)
				binary.LittleEndian.PutUint32(rep[12:16], uint32(neg))
				return rep, nil
			}
			st, err := powerbox.ParseL1Record(cam.pbL1Record)
			if err != nil {
				neg := int32(-74)
				binary.LittleEndian.PutUint32(rep[12:16], uint32(neg))
				return rep, nil
			}
			if st.Streak == 0 {
				binary.LittleEndian.PutUint32(rep[32:36], 8) // already
				copy(rep[72:104], cam.pbL1Record)
				return rep, nil
			}
			if st.Streak < 2 {
				neg := int32(-16)
				binary.LittleEndian.PutUint32(rep[12:16], uint32(neg))
				return rep, nil
			}
			desired, err := powerbox.ResetL1Record(cam.pbL1Record)
			if err != nil {
				neg := int32(-22)
				binary.LittleEndian.PutUint32(rep[12:16], uint32(neg))
				return rep, nil
			}
			binary.LittleEndian.PutUint32(rep[32:36], 1) // write_attempted
			copy(rep[72:104], desired)
			copy(rep[104:136], desired)
			if cam.l1CorruptAfter {
				// Simulate silent corruption seen on subsequent independent op=0 readback.
				corrupt := append([]byte(nil), desired...)
				binary.LittleEndian.PutUint32(corrupt[8:12], 2)
				binary.LittleEndian.PutUint32(corrupt[24:28], crc32.ChecksumIEEE(corrupt[:24]))
				cam.pbL1Record = corrupt
			} else {
				cam.pbL1Record = append([]byte(nil), desired...)
			}
		default:
			neg := int32(-22)
			binary.LittleEndian.PutUint32(rep[12:16], uint32(neg))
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
					if fld.ID != 0x69a || !cam.audioShadowZero {
						binary.LittleEndian.PutUint32(rep[off+12:off+16], v)
					}
				}
			}
			if cam.audioChanges {
				cam.audioShadowZero = false
			}
			return rep, nil
		case 76:
			order := binary.LittleEndian.Uint32(cfg[28:32])
			switch order {
			case 1: // ftp -> off (1)
				cam.runtimeParams[0x5a5] = 1
				cam.backupValues[0x02cf03e0] = []byte{1}
			case 2: // sound -> on (0)
				cam.audioResetCount++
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

func TestReleased1023RepairUpgrade(t *testing.T) {
	t.Setenv("A6700_STATE_DIR", t.TempDir())
	eng, err := NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam
	if _, err = eng.Execute("install", ExecuteOptions{}, nil); err != nil {
		t.Fatal(err)
	}
	cam.pbMenuMounted = false
	cam.simulate1023 = true
	cam.settingFL23 = []byte("fixture1023")
	ins, err := eng.Inspect(nil)
	if err != nil || ins.RecommendedAction != "repair_upgrade" || ins.CarrierMatchesTarget ||
		ins.TargetCoreVersion != "1.1.2" {
		t.Fatalf("released 1.0.23 incorrectly classified: %+v %v", ins, err)
	}
	r, err := eng.Execute("upgrade_1022", ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}, nil)
	if err == nil || r.Status != "BLOCKED" || r.WriteAttempted || r.ColdRebootTriggered || string(cam.settingFL23) != "fixture1023" {
		t.Fatalf("unexpected carrier replacement: %+v %v", r, err)
	}

	opts := ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}
	cam.pbL1Record = makeL1Record(2, 0, 5)
	cam.pbWifiSession = "active=1\nboot_gen=3\n"
	cam.pbBootLogRaw = makeBootLogHeader(3, 0, 1<<4, 4, 1, 1, -104, 0x42)
	cam.pbPendingRaw = makePendingLog(2, 5, 1, 0x77, "com.powerbox.demo", "main")
	before := append([]byte(nil), cam.pbPendingRaw...)
	block := func(o ExecuteOptions) {
		t.Helper()
		r, err := eng.Execute("repair_upgrade", o, nil)
		if err == nil || r.WriteAttempted || r.ColdRebootTriggered || r.Verified || cam.l1WriteCalls != 0 || string(cam.settingFL23) != "fixture1023" {
			t.Fatalf("unsafe repair %+v %v", r, err)
		}
	}
	block(ExecuteOptions{})
	block(ExecuteOptions{ExpectedIdentity: "wrong"})
	cam.pbL1Record[24] ^= 1
	block(opts)
	cam.pbL1Record[24] ^= 1
	for _, mask := range []uint64{1, 2, 3, 4, 5, 6, 7} {
		cam.slotMask = mask
		block(opts)
	}
	cam.slotMask = 0
	r, err = eng.Execute("repair_upgrade", opts, nil)
	if err != nil || !r.Verified || !r.ColdRebootTriggered || r.SettingFileAfter == nil || r.L1Recovery == nil || r.L1Recovery.After.Streak != 0 || r.L1Recovery.After.LastBootGen != 5 || cam.l1WriteCalls != 1 || !bytes.Equal(cam.settingFL23, eng.PB.Carrier) || !bytes.Equal(cam.pbPendingRaw, before) {
		t.Fatalf("combined repair %+v %v", r, err)
	}
	r, err = eng.Execute("repair_upgrade", opts, nil)
	if err == nil || r.WriteAttempted || cam.l1WriteCalls != 1 {
		t.Fatalf("duplicate %+v", r)
	}
}

func TestRepairCheckpoints(t *testing.T) {
	for _, scenario := range []string{"temp", "archive", "readback", "archived", "committed", "ordinary", "confirmed", "confirmed1024", "swap"} {
		t.Run(scenario, func(t *testing.T) {
			t.Setenv("A6700_STATE_DIR", t.TempDir())
			eng, err := NewEngine(nil, t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			cam := newPureStockMockCamera(t, eng)
			eng.Driver = cam
			if _, err := eng.Execute("install", ExecuteOptions{}, nil); err != nil {
				t.Fatal(err)
			}
			cam.simulate1023 = true
			cam.pbL1Record = makeL1Record(2, 0, 5)
			cam.valid1023Slot = true
			cam.slotMask = 3
			action := "repair_upgrade"
			switch scenario {
			case "archived": // Already verified carrier and preserved slot.
				cam.slotMask = 2
				cam.corruptTemp = true
				action = "recover_l1"
			case "committed": // Carrier already correct. Must not re-upload.
				cam.corruptTemp = true
			default:
				cam.settingFL23 = []byte("fixture1023")
				cam.archiveFails = scenario == "archive"
				cam.swapSlot = scenario == "swap"
				if scenario == "confirmed1024" {
					cam.valid1023Slot, cam.valid1024Slot = false, true
				}
				cam.corruptTemp = scenario == "temp"
				cam.l1CorruptAfter = scenario == "readback"
				if scenario == "ordinary" {
					cam.pbL1Record = makeL1Record(0, 0, 5)
					cam.slotMask = 0
				}
			}
			ins, err := eng.Inspect(nil)
			if err != nil || ins.RecommendedAction != action {
				t.Fatalf("inspect %+v %v", ins, err)
			}
			opts := ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}
			r, err := eng.Execute(action, opts, nil)
			if r == nil {
				t.Fatal(err)
			}
			switch scenario {
			case "temp", "archive", "readback", "swap":
				if err == nil || r.Verified || r.ColdRebootTriggered || r.Status != "UNCERTAIN" {
					t.Fatalf("unsafe failure %+v", r)
				}
				if scenario == "temp" && string(cam.settingFL23) != "fixture1023" {
					t.Fatal("committed invalid temporary file")
				}
				if (scenario == "archive" || scenario == "swap") && (r.SettingFileAfter == nil || cam.archived != 0) {
					t.Fatal("missing partial result")
				}
				if scenario != "readback" && cam.l1WriteCalls != 0 {
					t.Fatal("premature L1 reset")
				}
				if scenario == "readback" && (!r.CoreSlotArchived || cam.l1WriteCalls != 1) {
					t.Fatal("missing readback failure")
				}
				if second, err := eng.Execute(action, opts, nil); err == nil || second != nil {
					t.Fatal("unconfirmed journal allowed replay")
				}
			default:
				if err != nil || !r.Verified || !r.ColdRebootTriggered || !bytes.Equal(cam.settingFL23, eng.PB.Carrier) {
					t.Fatalf("repair %+v %v", r, err)
				}
				if (cam.archived == 1) != (scenario == "committed" || scenario == "confirmed" || scenario == "confirmed1024") || (cam.l1WriteCalls == 1) != (scenario != "ordinary") {
					t.Fatal("unexpected write set")
				}
			}
		})
	}
}

func TestUpgrade1022(t *testing.T) {
	t.Setenv("A6700_STATE_DIR", t.TempDir())
	eng, err := NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam
	if _, err = eng.Execute("install", ExecuteOptions{}, nil); err != nil {
		t.Fatal(err)
	}
	cam.pbMenuMounted = true
	old := []byte("fixture1022")
	if path := os.Getenv("PB_TEST_1022"); path != "" {
		old, err = os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
	} else {
		cam.simulate1022 = true
	}
	cam.settingFL23 = old
	ins, err := eng.Inspect(nil)
	if err != nil || ins.RecommendedAction != "upgrade_1022" {
		t.Fatalf("old carrier %+v %v", ins, err)
	}
	opts := ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}
	checkBlocked := func(o ExecuteOptions) {
		t.Helper()
		r, err := eng.Execute("upgrade_1022", o, nil)
		if err == nil || r == nil || r.Status != "BLOCKED" || r.WriteAttempted || r.ColdRebootTriggered || r.Verified || !bytes.Equal(cam.settingFL23, old) {
			t.Fatalf("unguarded upgrade %+v %v", r, err)
		}
	}
	checkBlocked(ExecuteOptions{ExpectedIdentity: "different"})
	checkBlocked(ExecuteOptions{})
	for _, mask := range []uint64{1, 2, 4} {
		cam.slotMask = mask
		checkBlocked(opts)
	}
	cam.slotMask = 0
	released := old
	cam.corruptTemp = false
	r, err := eng.Execute("upgrade_1022", opts, nil)
	if err != nil || !r.Verified || !r.ColdRebootTriggered || r.MarketURL != WelcomeInstallURL || !bytes.Equal(cam.settingFL23, eng.PB.Carrier) {
		t.Fatalf("upgrade %+v %v", r, err)
	}
	ins, err = eng.Inspect(nil)
	if err != nil || ins.RecommendedAction != "open_market" {
		t.Fatalf("new carrier %+v %v", ins, err)
	}
	old = eng.PB.Carrier
	checkBlocked(opts)
	old = []byte("unknown-or-newer")
	cam.settingFL23 = old
	checkBlocked(opts)
	old = released
	cam.settingFL23 = old
	cam.corruptTemp = true
	r, err = eng.Execute("upgrade_1022", opts, nil)
	if err == nil || r == nil || r.Status != "UNCERTAIN" || r.Verified || r.ColdRebootTriggered || !bytes.Equal(cam.settingFL23, old) {
		t.Fatalf("bad temp committed %+v", r)
	}

	if _, err = eng.Execute("upgrade_1022", opts, nil); err == nil || !strings.Contains(err.Error(), "UNCERTAIN") {
		t.Fatal("unresolved transaction was retried")
	}
}

func TestMigrateWithExt2FreeBlockResidue(t *testing.T) {
	t.Setenv("A6700_STATE_DIR", t.TempDir())
	eng, err := NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// Restore real stock bytes & stock hashes on ext2 free-block bitmap/data entries 193..206.
	bmp34 := bytes.Repeat([]byte{0xff}, legacy.SectorSize)
	bmp34[63] = 0x0f
	bmp42 := bytes.Repeat([]byte{0xff}, legacy.SectorSize)
	bmp42[116] = 0x7f
	bmp43 := bytes.Repeat([]byte{0xff}, legacy.SectorSize)
	bmp43[63] = 0x0f
	cam.mainSectors[193] = bmp34
	eng.MainProf.Profile.Entries[193].SHA256 = legacy.Ext2BitmapGroup34RawSHA256
	for idx := 194; idx <= 201; idx++ {
		cam.mainSectors[idx] = make([]byte, legacy.SectorSize)
		eng.MainProf.Profile.Entries[idx].SHA256 = legacy.AllZeroSectorSHA256
	}
	cam.mainSectors[202] = bmp42
	eng.MainProf.Profile.Entries[202].SHA256 = legacy.Ext2BitmapGroup42RawSHA256
	cam.mainSectors[203] = make([]byte, legacy.SectorSize)
	eng.MainProf.Profile.Entries[203].SHA256 = legacy.AllZeroSectorSHA256
	cam.mainSectors[204] = make([]byte, legacy.SectorSize)
	eng.MainProf.Profile.Entries[204].SHA256 = legacy.AllZeroSectorSHA256
	cam.mainSectors[205] = bmp43
	eng.MainProf.Profile.Entries[205].SHA256 = legacy.Ext2BitmapGroup34RawSHA256
	cam.mainSectors[206] = make([]byte, legacy.SectorSize)
	eng.MainProf.Profile.Entries[206].SHA256 = legacy.AllZeroSectorSHA256

	// Enable legacy Powerful6700 FTP + FL23 and apply exact Pilot-uninstall ext2 free-block residue (193..204).
	cam.enableLegacyMainFeatures("ftp")
	cam.enableLegacyFL23Full(false)
	cam.mainSectors[193] = bytes.Repeat([]byte{0xff}, legacy.SectorSize)
	cam.mainSectors[202] = bytes.Repeat([]byte{0xff}, legacy.SectorSize)
	for _, idx := range []int{194, 195, 196, 197, 198, 199, 200, 201, 203, 204} {
		cam.mainSectors[idx] = bytes.Repeat([]byte{byte(idx)}, legacy.SectorSize)
	}

	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModeLegacyPowerful || ins.RecommendedAction != "migrate" {
		t.Fatalf("expected legacy_powerful6700/migrate with ext2 free-block residue, got %s/%s (%s)", ins.Mode, ins.RecommendedAction, ins.BlockReason)
	}
	foundNote := false
	for _, n := range ins.CompatNotes {
		if strings.Contains(n, "ext2 空闲块") {
			foundNote = true
		}
	}
	if !foundNote {
		t.Fatalf("expected ext2 free-block compat note in InspectResult, got %v", ins.CompatNotes)
	}

	// Execute full migration (including cleanLegacyMainProfileToStock + PowerBox base install).
	res, err := eng.Execute("migrate", ExecuteOptions{}, nil)
	if err != nil || res.Status != "MIGRATED" || !res.Verified {
		t.Fatalf("expected MIGRATED/verified, got %+v err=%v", res, err)
	}

	// Negative check: corrupt an allocated bit in Group 34 bitmap -> must BLOCK.
	cam2 := newPureStockMockCamera(t, eng)
	eng.Driver = cam2
	cam2.mainSectors[193] = bytes.Repeat([]byte{0xff}, legacy.SectorSize)
	cam2.mainSectors[193][63] = 0xfe // tampered allocated bit
	eng.MainProf.Profile.Entries[193].SHA256 = legacy.Ext2BitmapGroup34RawSHA256
	insBad, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if insBad.Mode != ModeBlocked {
		t.Fatalf("expected ModeBlocked when allocated bitmap bit is corrupted, got %s", insBad.Mode)
	}
}

func makeL1Record(streak, activeCoreTries uint32, bootGen uint64) []byte {
	rec := make([]byte, 32)
	copy(rec[0:8], "PBL1WD01")
	binary.LittleEndian.PutUint32(rec[8:12], streak)
	binary.LittleEndian.PutUint32(rec[12:16], activeCoreTries)
	binary.LittleEndian.PutUint64(rec[16:24], bootGen)
	binary.LittleEndian.PutUint32(rec[24:28], crc32.ChecksumIEEE(rec[:24]))
	return rec
}

func makeBootLogHeader(bootGen uint64, safeMode, cfgFlags, appsDisc, appsQuar, phasesFailed uint32, lastErr int64, chk uint64) []byte {
	bl := make([]byte, 192)
	copy(bl[0:8], "PBLOG01\x00")
	binary.LittleEndian.PutUint32(bl[8:12], 1)
	binary.LittleEndian.PutUint32(bl[12:16], safeMode)
	binary.LittleEndian.PutUint64(bl[16:24], bootGen)
	binary.LittleEndian.PutUint32(bl[36:40], cfgFlags)
	binary.LittleEndian.PutUint32(bl[40:44], appsDisc)
	binary.LittleEndian.PutUint32(bl[48:52], appsQuar)
	binary.LittleEndian.PutUint32(bl[64:68], phasesFailed)
	binary.LittleEndian.PutUint64(bl[104:112], uint64(lastErr))
	binary.LittleEndian.PutUint64(bl[120:128], chk)
	return bl
}

func makePendingLog(state uint32, bootGen uint64, crashStreak, chk uint32, appID, phaseID string) []byte {
	p := make([]byte, 128)
	copy(p[0:8], "PBPND01\x00")
	binary.LittleEndian.PutUint32(p[8:12], 1)
	binary.LittleEndian.PutUint32(p[12:16], state)
	binary.LittleEndian.PutUint64(p[16:24], bootGen)
	binary.LittleEndian.PutUint32(p[24:28], crashStreak)
	binary.LittleEndian.PutUint32(p[28:32], chk)
	copy(p[32:64], appID)
	copy(p[64:88], phaseID)
	binary.LittleEndian.PutUint32(p[120:124], crc32.ChecksumIEEE(p[:120]))
	return p
}

func TestL1WatchdogBypassDetectionRecoveryAndDiagnostics(t *testing.T) {
	stateDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", stateDir)
	eng, err := NewEngine(nil, stateDir)
	if err != nil {
		t.Fatal(err)
	}
	cam := newPureStockMockCamera(t, eng)
	eng.Driver = cam

	// 1. Install PowerBox base first.
	ins0, err := eng.Inspect(nil)
	if err != nil || ins0.RecommendedAction != "install" {
		t.Fatalf("expected stock install, got %+v err=%v", ins0, err)
	}
	if res0, err := eng.Execute("install", ExecuteOptions{}, nil); err != nil || !res0.Verified {
		t.Fatalf("install failed: %+v err=%v", res0, err)
	}

	// 2. Simulate exact field report: L1 streak == 2, menu unmounted (16), stale boot_gen=3 wifi,
	//    plus boot.log & pending.log diagnostic records.
	cam.pbMenuMounted = false
	cam.pbL1Record = makeL1Record(2, 0, 5)
	cam.pbWifiSession = "active=1\nip=0.0.0.0\nport=6700\nboot_gen=3\n"
	cam.pbBootLogRaw = makeBootLogHeader(3, 0, 1<<4, 4, 1, 1, -104, 0x42)
	cam.pbPendingRaw = makePendingLog(2, 5, 1, 0x77, "com.powerbox.looks", "phase_init")

	ins, err := eng.Inspect(nil)
	if err != nil {
		t.Fatal(err)
	}
	if ins.Mode != ModePowerBoxInstalled || ins.RecommendedAction != "recover_l1" {
		t.Fatalf("expected powerbox_installed/recover_l1 for streak=2, got %s/%s (%s)", ins.Mode, ins.RecommendedAction, ins.BlockReason)
	}
	if ins.PowerBoxObs == nil || ins.PowerBoxObs.BootLog == nil || !ins.PowerBoxObs.BootLog.MenuQuarantined {
		t.Fatalf("expected parsed boot.log summary with menu_quarantined=true, got %+v", ins.PowerBoxObs)
	}
	if ins.PowerBoxObs.PendingBoot == nil || !ins.PowerBoxObs.PendingBoot.CRCValid ||
		ins.PowerBoxObs.PendingBoot.StateName != "phase_running" ||
		ins.PowerBoxObs.PendingBoot.AppID != "com.powerbox.looks" ||
		ins.PowerBoxObs.PendingBoot.Checkpoint != 0x77 {
		t.Fatalf("unexpected pending.log diagnostic summary: %+v", ins.PowerBoxObs.PendingBoot)
	}

	// 3. Wrong identity must be rejected before any write.
	if badRes, err := eng.Execute("recover_l1", ExecuteOptions{ExpectedIdentity: "wrong-camera"}, nil); err == nil || badRes.Status != "BLOCKED" || cam.l1WriteCalls != 0 {
		t.Fatalf("expected identity mismatch BLOCKED with 0 writes, got %+v err=%v writes=%d", badRes, err, cam.l1WriteCalls)
	}

	// 4. Execute recover_l1 with bound identity -> clears streak 2 -> 0, preserves boot_gen=5, arms cold reboot.
	recRes, err := eng.Execute("recover_l1", ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}, nil)
	if err != nil || recRes.Status != "L1_RECOVERED" || !recRes.Verified || !recRes.RestartRequired || !recRes.ColdRebootTriggered {
		t.Fatalf("recover_l1 failed: %+v err=%v", recRes, err)
	}
	if recRes.L1Recovery == nil || recRes.L1Recovery.Before.Streak != 2 || recRes.L1Recovery.After.Streak != 0 || recRes.L1Recovery.After.LastBootGen != 5 {
		t.Fatalf("unexpected L1 recovery payload: %+v", recRes.L1Recovery)
	}
	if _, err := os.Stat(filepath.Join(recRes.RunDirectory, "l1-recovery.json")); err != nil {
		t.Fatalf("expected l1-recovery.json artifact in runDir: %v", err)
	}

	// 5. Subsequent inspect sees streak == 0 -> back to normal open_market!
	insAfter, err := eng.Inspect(nil)
	if err != nil || insAfter.Mode != ModePowerBoxInstalled || insAfter.RecommendedAction != "open_market" {
		t.Fatalf("expected normal open_market after L1 recovery, got %+v err=%v", insAfter, err)
	}

	// 6. Calling recover_l1 when streak == 0 is a no-op (L1_ALREADY_CLEAR, no write).
	prevWrites := cam.l1WriteCalls
	noopRes, err := eng.Execute("recover_l1", ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}, nil)
	if err != nil || noopRes.Status != "L1_ALREADY_CLEAR" || noopRes.WriteAttempted || cam.l1WriteCalls != prevWrites {
		t.Fatalf("expected L1_ALREADY_CLEAR no-op, got %+v err=%v writes=%d/%d", noopRes, err, cam.l1WriteCalls, prevWrites)
	}

	// 7. Streak == 1 (unconfirmed) must NOT recommend recover_l1 and must BLOCK explicit recover_l1.
	cam.pbL1Record = makeL1Record(1, 0, 6)
	insOne, err := eng.Inspect(nil)
	if err != nil || insOne.RecommendedAction != "open_market" {
		t.Fatalf("streak=1 must not trigger recover_l1, got %+v err=%v", insOne, err)
	}
	if blkRes, err := eng.Execute("recover_l1", ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}, nil); err == nil || blkRes.Status != "BLOCKED" || cam.l1WriteCalls != prevWrites {
		t.Fatalf("streak=1 must be BLOCKED without write, got %+v err=%v writes=%d/%d", blkRes, err, cam.l1WriteCalls, prevWrites)
	}

	// 8. Independent post-write readback mismatch must mark UNCERTAIN and never arm cold reboot.
	cam.pbL1Record = makeL1Record(2, 0, 7)
	cam.l1CorruptAfter = true
	uncRes, err := eng.Execute("recover_l1", ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256}, nil)
	if err == nil || uncRes.Status != "UNCERTAIN" || uncRes.Verified || uncRes.ColdRebootTriggered {
		t.Fatalf("expected UNCERTAIN without cold reboot on readback mismatch, got %+v err=%v", uncRes, err)
	}
}

func TestSilentModeMigration(t *testing.T) {
	for _, tc := range []struct {
		name, feature, want string
		value, saved        byte
		shadowZero          bool
	}{
		{"unrelated", "shutter", "migrate", 3, 0, true},
		{"sound", "sound", "migrate", 3, 0, true},
		{"full", "all", "migrate", 3, 0, true},
		{"saved-off", "sound", "migrate", 3, 3, true},
		{"extended", "sound", "prepare_required", 3, 1, true},
		{"unstable", "sound", "blocked", 3, 0, true},
		{"invalid", "sound", "blocked", 3, 4, true},
		{"original-off", "sound", "migrate", 3, 3, false},
		{"saved-mismatch", "sound", "prepare_required", 3, 0, false},
		{"not-silent", "shutter", "blocked", 1, 0, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := t.TempDir()
			t.Setenv("A6700_STATE_DIR", dir)
			eng, err := NewEngine(nil, dir)
			if err != nil {
				t.Fatal(err)
			}
			cam := newPureStockMockCamera(t, eng)
			eng.Driver = cam
			if tc.feature == "all" {
				cam.enableLegacyMainFeatures("ftp", "shutter", "exposure", "native_english", "sound")
				cam.enableLegacyFL23Full(true)
				cam.runtimeParams[0x6b2] = 0
				cam.backupValues[0x02cf04a0] = []byte{0}
			} else {
				cam.enableLegacyMainFeatures(tc.feature)
			}
			cam.runtimeParams[0x69a] = uint32(tc.value)
			cam.backupValues[0x02cf048b] = []byte{tc.saved}
			cam.audioShadowZero = tc.shadowZero
			cam.audioChanges = tc.name == "unstable"
			r, err := eng.Inspect(nil)
			if err != nil || r.RecommendedAction != tc.want {
				t.Fatal(r, err)
			}
			if tc.want != "migrate" {
				if tc.name == "extended" && r.CloseChecks.Rows[0].ReasonCode != "silent_audio_extended" {
					t.Fatal(r)
				}
				if tc.name == "unstable" {
					cam.audioShadowZero = true
				}
				b, err := eng.Execute("migrate", ExecuteOptions{}, nil)
				if err == nil || b.WriteAttempted || b.ColdRebootTriggered || cam.audioResetCount != 0 {
					t.Fatal(b, err)
				}
				if _, err := os.Stat(filepath.Join(b.RunDirectory, "write-intent.json")); !os.IsNotExist(err) {
					t.Fatal(err)
				}
				return
			}
			if tc.shadowZero && tc.feature == "sound" {
				if r.CloseChecks.Rows[0].ReasonCode != "preserve_silent_audio" || r.CloseChecks.Rows[0].Target != r.CloseChecks.Rows[0].Saved || len(r.CloseChecks.NeedsReset) != 0 {
					t.Fatal(r)
				}
				cam.backupValues[0x02cf048b] = []byte{2}
				blocked, err := eng.Execute("migrate", ExecuteOptions{}, nil)
				if err == nil || blocked.WriteAttempted {
					t.Fatal("stale inspection accepted")
				}
				cam.backupValues[0x02cf048b] = []byte{tc.saved}
			}
			res, err := eng.Execute("migrate", ExecuteOptions{}, nil)
			if err != nil || !res.Verified || cam.audioResetCount != 0 || cam.backupValues[0x02cf048b][0] != tc.saved {
				t.Fatal(res, err)
			}
		})
	}
}

func TestReleased1024Upgrade(t *testing.T) {
	for _, mask := range []uint64{0, 2, 4} {
		dir := t.TempDir()
		t.Setenv("A6700_STATE_DIR", dir)
		e, err := NewEngine(nil, dir)
		if err != nil {
			t.Fatal(err)
		}
		c := newPureStockMockCamera(t, e)
		e.Driver = c
		if _, err = e.Execute("install", ExecuteOptions{}, nil); err != nil {
			t.Fatal(err)
		}
		c.settingFL23 = []byte("fixture1024")
		c.simulate1024 = true
		c.slotMask = mask
		c.valid1023Slot = mask == 2
		i, err := e.Inspect(nil)
		if err != nil {
			t.Fatal(err)
		}
		r, err := e.Execute("repair_upgrade", ExecuteOptions{ExpectedIdentity: i.IdentitySHA256}, nil)
		if mask == 4 {
			if err == nil || r.WriteAttempted {
				t.Fatal(r, err)
			}
		} else if err != nil || !r.Verified || c.archived != 0 || !bytes.Equal(c.settingFL23, e.PB.Carrier) {
			t.Fatal(r, err)
		}
	}
}

func TestDesktopOfflinePreference(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", dir)
	eng, err := NewDesktopEngine(nil, dir, true)
	if err != nil || eng.ComponentStatus != "内置" || !eng.AutoCheckEnabled() || eng.PB.CarrierInfo.CarrierSHA256 != carrier112SHA {
		t.Fatal("offline startup", err)
	}
	if err = eng.SetAutoCheck(false); err != nil {
		t.Fatal(err)
	}
	next, err := NewDesktopEngine(nil, dir, false)
	if err != nil || next.ComponentStatus != "内置" || next.AutoCheckEnabled() || next.Store.BundleSHA256 != eng.Store.BundleSHA256 {
		t.Fatal("offline setting not preserved", err)
	}
	if err = next.SetAutoCheck(true); err != nil || !next.AutoCheckEnabled() {
		t.Fatal("failed to enable updates", err)
	}
}

func TestSilentStockStaysInstall(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", dir)
	e, err := NewEngine(nil, dir)
	if err != nil {
		t.Fatal(err)
	}
	c := newPureStockMockCamera(t, e)
	e.Driver = c
	c.runtimeParams[0x69a] = 3
	c.backupValues[0x02cf048b] = []byte{0}
	c.audioShadowZero = true
	r, err := e.Inspect(nil)
	if err != nil || r.Mode != ModeStock || r.RecommendedAction != "install" || r.CloseChecks != nil {
		t.Fatal(r, err)
	}
}

func TestUpgradeTo112(t *testing.T) {
	for _, wireless := range []bool{false, true} {
		dir := t.TempDir()
		t.Setenv("A6700_STATE_DIR", dir)
		e, err := NewEngine(nil, dir)
		if err != nil {
			t.Fatal(err)
		}
		c := newPureStockMockCamera(t, e)
		e.Driver = c
		if _, err = e.Execute("install", ExecuteOptions{}, nil); err != nil {
			t.Fatal(err)
		}
		if wireless {
			c.settingFL23, c.simulate1024 = []byte("fixture1024"), true
			c.slotMask, c.valid111Slot = 3, true
		} else {
			c.settingFL23, c.simulate110 = []byte("fixture110"), true
		}
		i, err := e.Inspect(nil)
		if err != nil || i.RecommendedAction != "repair_upgrade" || i.TargetCoreVersion != "1.1.2" || (i.slot.Code == 10101) != wireless {
			t.Fatal(i, err)
		}
		r, err := e.Execute("repair_upgrade", ExecuteOptions{ExpectedIdentity: i.IdentitySHA256}, nil)
		if err != nil || !r.Verified || (c.archived == 1) != wireless || !bytes.Equal(c.settingFL23, e.PB.Carrier) {
			t.Fatal(r, err)
		}
		after, err := e.Inspect(nil)
		if err != nil || after.RecommendedAction != "open_market" {
			t.Fatal(after, err)
		}
	}
}
