package legacy

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash/crc32"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

type FL23Edit struct {
	Offset      int      `json:"offset"`
	DisabledHex string   `json:"disabled"`
	EnabledHex  string   `json:"enabled"`
	LegacyHex   []string `json:"legacy,omitempty"`
	NativeOnly  bool     `json:"native_only,omitempty"`

	Disabled []byte   `json:"-"`
	Enabled  []byte   `json:"-"`
	Legacy   [][]byte `json:"-"`
}

type FL23Entry struct {
	Index           int               `json:"index"`
	Device          int               `json:"device"`
	DeviceOffset    uint64            `json:"device_offset"`
	Scope           string            `json:"scope"`
	BootEntry       bool              `json:"boot_entry,omitempty"`
	NativeOnly      bool              `json:"native_only,omitempty"`
	UnmanagedSHA256 string            `json:"unmanaged_sha256"`
	SectorStates    map[string]string `json:"sector_states,omitempty"`
	Edits           []FL23Edit        `json:"edits"`
}

type CPUnitEdit struct {
	Offset      int    `json:"offset"`
	DisabledHex string `json:"disabled"`
	EnabledHex  string `json:"enabled"`

	Disabled []byte `json:"-"`
	Enabled  []byte `json:"-"`
}

type CPUnitSpec struct {
	Key          uint32       `json:"key"`
	Bytes        int          `json:"bytes"`
	BeforeSHA256 string       `json:"before_sha256"`
	AfterSHA256  string       `json:"after_sha256"`
	Edits        []CPUnitEdit `json:"edits"`
}

type FL23Guard struct {
	Device         int    `json:"device"`
	DeviceOffset   uint64 `json:"device_offset"`
	SHA256         string `json:"sha256"`
	IgnoredOffsets []int  `json:"ignored_offsets"`
}

type FL23Recipe struct {
	Guards        []FL23Guard  `json:"guards"`
	Model         string       `json:"model"`
	Firmware      string       `json:"firmware"`
	ProfileSHA256 string       `json:"profile_sha256"`
	Devices       []string     `json:"devices"`
	Entries       []FL23Entry  `json:"entries"`
	CPUnits       []CPUnitSpec `json:"cp_units"`
}

type CarrierSpec struct {
	Flags    int    `json:"flags"`
	Revision int    `json:"revision"`
	Bytes    int    `json:"bytes"`
	SHA256   string `json:"sha256"`
}

type FL23Manifest struct {
	ProfileSHA256   string `json:"profile_sha256"`
	CarrierRevision int    `json:"carrier_revision"`
	CarrierBytes    int    `json:"carrier_bytes"`
	CarrierSHA256   string `json:"carrier_sha256"`
	Payloads        map[string]struct {
		Bytes  int    `json:"bytes"`
		SHA256 string `json:"sha256"`
	} `json:"payloads"`
	Variants map[string]struct {
		Bytes  int    `json:"bytes"`
		SHA256 string `json:"sha256"`
	} `json:"variants"`
	LegacyCarriers map[string]CarrierSpec `json:"legacy_carriers"`
}

type MenuUIPartManifest struct {
	Part          string            `json:"part"`
	ProfileSHA256 string            `json:"profile_sha256"`
	SectorCount   int               `json:"sector_count"`
	Devices       []string          `json:"devices"`
	InodeSize     int               `json:"inode_size,omitempty"`
	Volatile      [][]int           `json:"volatile_fields,omitempty"`
	Entries       []MenuUIEntry     `json:"entries"`
	Files         map[string]string `json:"files"`
}

type MenuUIEntry struct {
	Device          int        `json:"device"`
	DeviceOffset    uint64     `json:"device_offset"`
	MaskHex         string     `json:"mask_hex"`
	UnmanagedSHA256 string     `json:"unmanaged_sha256"`
	Edits           []FL23Edit `json:"edits"`
	Mask            [64]byte   `json:"-"`
}

type MenuUIPart struct {
	Name      string
	Manifest  MenuUIPartManifest
	ReaderELF []byte
	WriterELF []byte
}

type FL23Bundle struct {
	LookActive, LookSlots []int
	Diagnostics           *Diagnostics `json:"-"`
	Recipe                FL23Recipe
	Manifest              FL23Manifest
	FileSpecs             map[int]CarrierSpec
	KnownCarrierBySHA     map[string]CarrierSpec
	ReaderELF             []byte
	WriterELF             []byte
	FilesELF              []byte
	CustomSoundReader     []byte
	CustomSoundWriter     []byte
	MenuUIParts           []MenuUIPart
}

func LoadFL23Bundle(store *assets.Store) (*FL23Bundle, error) {
	raw, err := store.Read("legacy/fl23/recipe.json")
	if err != nil {
		return nil, err
	}
	var recipe FL23Recipe
	if err := json.Unmarshal(raw, &recipe); err != nil {
		return nil, fmt.Errorf("parse fl23/recipe.json: %w", err)
	}
	for i := range recipe.Entries {
		for j := range recipe.Entries[i].Edits {
			ed := &recipe.Entries[i].Edits[j]
			ed.Disabled, err = hex.DecodeString(ed.DisabledHex)
			if err != nil {
				return nil, err
			}
			ed.Enabled, err = hex.DecodeString(ed.EnabledHex)
			if err != nil {
				return nil, err
			}
			ed.Legacy = make([][]byte, len(ed.LegacyHex))
			for k, lh := range ed.LegacyHex {
				ed.Legacy[k], err = hex.DecodeString(lh)
				if err != nil {
					return nil, err
				}
			}
		}
	}
	for i := range recipe.CPUnits {
		for j := range recipe.CPUnits[i].Edits {
			ed := &recipe.CPUnits[i].Edits[j]
			ed.Disabled, err = hex.DecodeString(ed.DisabledHex)
			if err != nil {
				return nil, err
			}
			ed.Enabled, err = hex.DecodeString(ed.EnabledHex)
			if err != nil {
				return nil, err
			}
		}
	}

	if err := validateCPUnits(recipe.CPUnits); err != nil {
		return nil, err
	}
	mRaw, err := store.Read("legacy/fl23/manifest.json")
	if err != nil {
		return nil, err
	}
	var man FL23Manifest
	if err := json.Unmarshal(mRaw, &man); err != nil {
		return nil, fmt.Errorf("parse fl23/manifest.json: %w", err)
	}
	if man.ProfileSHA256 != recipe.ProfileSHA256 {
		return nil, errors.New("fl23 manifest/recipe profile_sha256 mismatch")
	}

	fileSpecs := make(map[int]CarrierSpec)
	bySHA := make(map[string]CarrierSpec)
	if man.CarrierSHA256 != "" {
		spec := CarrierSpec{Flags: 1, Revision: man.CarrierRevision, Bytes: man.CarrierBytes, SHA256: man.CarrierSHA256}
		fileSpecs[1] = spec
		bySHA[spec.SHA256] = spec
	}
	for k, v := range man.Variants {
		var flags int
		if _, err := fmt.Sscanf(k, "%d", &flags); err == nil {
			spec := CarrierSpec{Flags: flags, Revision: man.CarrierRevision, Bytes: v.Bytes, SHA256: v.SHA256}
			fileSpecs[flags] = spec
			bySHA[spec.SHA256] = spec
		}
	}
	for k, spec := range man.LegacyCarriers {
		var id int
		if _, err := fmt.Sscanf(k, "%d", &id); err == nil {
			fileSpecs[id] = spec
			bySHA[spec.SHA256] = spec
		}
	}

	readerELF, err := store.Read("legacy/fl23/reader.elf")
	if err != nil {
		return nil, err
	}
	writerELF, err := store.Read("legacy/fl23/writer.elf")
	if err != nil {
		return nil, err
	}
	filesELF, err := store.Read("legacy/fl23/files.elf")
	if err != nil {
		return nil, err
	}
	if sha256Hex(readerELF) != man.Payloads["reader"].SHA256 ||
		sha256Hex(writerELF) != man.Payloads["writer"].SHA256 ||
		sha256Hex(filesELF) != man.Payloads["files"].SHA256 {
		return nil, errors.New("fl23 ELF SHA-256 mismatch")
	}

	csReader, err := store.Read("legacy/native/custom-sound-reader.elf")
	if err != nil {
		return nil, err
	}
	csWriter, err := store.Read("legacy/custom-sound/custom-sound-writer.elf")
	if err != nil {
		return nil, err
	}

	menuRaw, err := store.Read("legacy/custom-sound/menu-ui/manifest.json")
	if err != nil {
		return nil, err
	}
	var menuRoot struct {
		Parts []struct {
			Name string `json:"name"`
		} `json:"parts"`
	}
	if err := json.Unmarshal(menuRaw, &menuRoot); err != nil {
		return nil, err
	}
	var parts []MenuUIPart
	for _, p := range menuRoot.Parts {
		pmRaw, err := store.Read("legacy/custom-sound/menu-ui/" + p.Name + "/manifest.json")
		if err != nil {
			return nil, err
		}
		var pm MenuUIPartManifest
		if err := json.Unmarshal(pmRaw, &pm); err != nil {
			return nil, err
		}
		for ei := range pm.Entries {
			mBytes, err := hex.DecodeString(pm.Entries[ei].MaskHex)
			if err != nil || len(mBytes) != 64 {
				return nil, fmt.Errorf("invalid menu-ui mask in %s", p.Name)
			}
			copy(pm.Entries[ei].Mask[:], mBytes)
			for ej := range pm.Entries[ei].Edits {
				ed := &pm.Entries[ei].Edits[ej]
				ed.Disabled, err = hex.DecodeString(ed.DisabledHex)
				if err != nil {
					return nil, err
				}
				ed.Enabled, err = hex.DecodeString(ed.EnabledHex)
				if err != nil {
					return nil, err
				}
			}
		}
		rELF, err := store.Read("legacy/custom-sound/menu-ui/" + p.Name + "/reader.elf")
		if err != nil {
			return nil, err
		}
		wELF, err := store.Read("legacy/custom-sound/menu-ui/" + p.Name + "/writer.elf")
		if err != nil {
			return nil, err
		}
		if sha256Hex(rELF) != pm.Files["reader.elf"] || sha256Hex(wELF) != pm.Files["writer.elf"] {
			return nil, fmt.Errorf("menu-ui ELF SHA-256 mismatch in %s", p.Name)
		}
		parts = append(parts, MenuUIPart{Name: p.Name, Manifest: pm, ReaderELF: rELF, WriterELF: wELF})
	}

	return &FL23Bundle{
		Recipe:            recipe,
		Manifest:          man,
		FileSpecs:         fileSpecs,
		KnownCarrierBySHA: bySHA,
		ReaderELF:         readerELF,
		WriterELF:         writerELF,
		FilesELF:          filesELF,
		CustomSoundReader: csReader,
		CustomSoundWriter: csWriter,
		MenuUIParts:       parts,
	}, nil
}

func (f *FL23Bundle) EntryScope(e FL23Entry) string {
	if e.Scope != "" {
		return e.Scope
	}
	if e.Device == 2 {
		return "cp_fl23"
	}
	return "resident"
}

func (f *FL23Bundle) Masks() [][64]byte {
	out := make([][64]byte, len(f.Recipe.Entries))
	for i, row := range f.Recipe.Entries {
		for _, ed := range row.Edits {
			for at := ed.Offset; at < ed.Offset+len(ed.Disabled); at++ {
				out[i][at/8] |= 1 << (at % 8)
			}
		}
	}
	return out
}

type FL23BlockPlan struct {
	Startup      string `json:"startup"`
	CP           string `json:"cp"`
	NativeFL23   string `json:"native_fl23"`
	ChangedBytes int    `json:"changed_bytes"`
}

func (f *FL23Bundle) PlanBlocks(sectors [][]byte, action string) (*FL23BlockPlan, [][]byte, error) {
	if action != "inspect" && action != "unlock" && action != "close" {
		return nil, nil, fmt.Errorf("unknown fl23 action: %s", action)
	}
	if len(sectors) != len(f.Recipe.Entries) {
		return nil, nil, fmt.Errorf("fl23 sector count mismatch: %d != %d", len(sectors), len(f.Recipe.Entries))
	}
	masks := f.Masks()
	var resStates, cpStates, nativeStates []string
	after := make([][]byte, len(sectors))
	changedBytes := 0

	for i, row := range f.Recipe.Entries {
		raw := sectors[i]
		if len(raw) != SectorSize {
			return nil, nil, fmt.Errorf("fl23 sector %d length != 512", i)
		}
		norm := make([]byte, SectorSize)
		for k := 0; k < SectorSize; k++ {
			if masks[i][k/8]&(1<<(k%8)) == 0 {
				norm[k] = raw[k]
			}
		}
		if sha256Hex(norm) != row.UnmanagedSHA256 {
			return nil, nil, fmt.Errorf("FL23 非目标内容发生变化（扇区 %d）", i)
		}
		target := make([]byte, SectorSize)
		copy(target, raw)

		sectorState := ""
		if len(row.SectorStates) > 0 {
			st, ok := row.SectorStates[sha256Hex(raw)]
			if !ok || (st != "disabled" && st != "enabled" && st != "previous") {
				return nil, nil, fmt.Errorf("FL23 扇区 %d 与已验证的完整版本不匹配", i)
			}
			sectorState = st
		}

		scope := f.EntryScope(row)
		for _, ed := range row.Edits {
			actual := raw[ed.Offset : ed.Offset+len(ed.Disabled)]
			st := ""
			if bytes.Equal(actual, ed.Enabled) {
				st = "enabled"
			} else if bytes.Equal(actual, ed.Disabled) {
				st = "disabled"
			} else {
				for _, leg := range ed.Legacy {
					if bytes.Equal(actual, leg) {
						st = "legacy"
						break
					}
				}
			}
			if sectorState != "previous" && st == "" {
				return nil, nil, fmt.Errorf("FL23 扇区 %d 偏移 %d 代码不是已知状态", i, ed.Offset)
			}
			if sectorState != "" {
				if sectorState == "disabled" {
					st = "disabled"
				} else {
					st = "enabled"
				}
			}
			switch scope {
			case "native_fl23":
				nativeStates = append(nativeStates, st)
			case "cp_fl23":
				cpStates = append(cpStates, st)
			default:
				resStates = append(resStates, st)
			}
			var desired []byte
			switch action {
			case "unlock":
				desired = ed.Enabled
			case "close":
				desired = ed.Disabled
			default:
				desired = actual
			}
			copy(target[ed.Offset:ed.Offset+len(desired)], desired)
		}
		if sectorState != "" && action != "inspect" {
			want := "disabled"
			if action == "unlock" {
				want = "enabled"
			}
			if row.SectorStates[sha256Hex(target)] != want {
				return nil, nil, fmt.Errorf("FL23 扇区 %d 目标摘要与预期不符", i)
			}
		}
		for k := 0; k < SectorSize; k++ {
			if raw[k] != target[k] {
				changedBytes++
			}
		}
		after[i] = target
	}

	combine := func(items []string) string {
		if len(items) == 0 {
			return "disabled"
		}
		allEn, allDis := true, true
		for _, s := range items {
			if s != "enabled" {
				allEn = false
			}
			if s != "disabled" {
				allDis = false
			}
		}
		if allEn {
			return "enabled"
		}
		if allDis {
			return "disabled"
		}
		return "partial"
	}

	return &FL23BlockPlan{
		Startup:      combine(resStates),
		CP:           combine(cpStates),
		NativeFL23:   combine(nativeStates),
		ChangedBytes: changedBytes,
	}, after, nil
}

// PauseStartupBranches disables only the 2 boot_entry branch instructions (dev 0 & dev 1).
func (f *FL23Bundle) PauseStartupBranches(before [][]byte) ([][]byte, error) {
	after := make([][]byte, len(before))
	for i, s := range before {
		cp := make([]byte, SectorSize)
		copy(cp, s)
		after[i] = cp
	}
	seenDev := make(map[int]bool)
	for i, row := range f.Recipe.Entries {
		if !row.BootEntry {
			continue
		}
		if (row.Device != 0 && row.Device != 1) || len(row.Edits) != 1 {
			return nil, errors.New("FL23 启动入口结构不匹配")
		}
		ed := row.Edits[0]
		if len(ed.Disabled) != 4 || len(ed.Enabled) != 4 || !bytes.Equal(before[i][ed.Offset:ed.Offset+4], ed.Enabled) {
			return nil, errors.New("FL23 启动入口前态不完整")
		}
		copy(after[i][ed.Offset:ed.Offset+4], ed.Disabled)
		seenDev[row.Device] = true
	}
	if !seenDev[0] || !seenDev[1] {
		return nil, errors.New("缺少已知的双启动入口扇区")
	}
	return after, nil
}

func (f *FL23Bundle) ReadBlocks(sess usb.CameraSession) ([][]byte, error) {
	nonce := randomNonce16()
	req, err := BuildTransactionRequest(f.Recipe.ProfileSHA256, nonce, nil, nil, nil)
	if err != nil {
		f.Diagnostics.Native("fl23.read", "request", nil, err)
		return nil, err
	}
	raw, err := sess.Invoke(f.ReaderELF, req)
	if err != nil {
		f.Diagnostics.Native("fl23.read", "invoke", nil, err)
		return nil, err
	}
	res, err := f.Recipe.ParseResponse(f.Diagnostics, "fl23", raw, nonce, nil)
	if err != nil {
		return nil, err
	}
	if res.Status != 0 {
		return nil, fmt.Errorf("读取 68 个 FL23/基座扇区失败：%s", res.ErrorText)
	}
	if f.Diagnostics != nil {
		f.Diagnostics.Recipe("fl23", f.Recipe, f.Masks(), res.Sectors)
	}
	return res.Sectors, nil
}

func (f *FL23Bundle) WriteBlocks(sess usb.CameraSession, before, after [][]byte) error {
	nonce := randomNonce16()
	req, err := BuildTransactionRequest(f.Recipe.ProfileSHA256, nonce, before, after, f.Masks())
	if err != nil {
		f.Diagnostics.Native("fl23.write", "request", nil, err)
		return err
	}
	raw, err := sess.Invoke(f.WriterELF, req)
	if err != nil {
		f.Diagnostics.Native("fl23.write", "invoke", nil, err)
		return err
	}
	res, err := f.Recipe.ParseResponse(f.Diagnostics, "fl23", raw, nonce, before)
	if err != nil {
		return err
	}
	if res.Status != 0 {
		return fmt.Errorf("写入 68 个 FL23/基座扇区失败：%s（rolled_back=%v）", res.ErrorText, res.RolledBack)
	}
	return nil
}

type FL23FileOpResult struct {
	Present  bool
	Mask     uint32
	FileID   int
	Flags    int
	Revision int
	Data     []byte
}

func (f *FL23Bundle) FileOp(sess usb.CameraSession, op uint32, offset, length uint32) (*FL23FileOpResult, error) {
	nonce := randomNonce16()
	dig, _ := hex.DecodeString(f.Recipe.ProfileSHA256)
	req := make([]byte, 72) // <4sI16s32s4I
	copy(req[0:4], "A67F")
	binary.LittleEndian.PutUint32(req[4:8], 1)
	copy(req[8:24], nonce)
	copy(req[24:56], dig)
	binary.LittleEndian.PutUint32(req[56:60], op)
	binary.LittleEndian.PutUint32(req[60:64], offset)
	binary.LittleEndian.PutUint32(req[64:68], length)
	binary.LittleEndian.PutUint32(req[68:72], 0)

	raw, err := sess.Invoke(f.FilesELF, req)
	if err != nil {
		return nil, err
	}
	if len(raw) < 44 || string(raw[0:4]) != "A67F" || binary.LittleEndian.Uint32(raw[4:8]) != 1 || !bytes.Equal(raw[8:24], nonce) {
		return nil, errors.New("FL23 文件事务回包标识不匹配")
	}
	status := binary.LittleEndian.Uint32(raw[24:28])
	n := binary.LittleEndian.Uint32(raw[28:32])
	detail := binary.LittleEndian.Uint32(raw[32:36])
	if len(raw) != 44+int(n) {
		return nil, errors.New("FL23 文件事务回包长度不符")
	}
	if status != 0 {
		return nil, fmt.Errorf("FL23 文件事务拒绝 (status=%d)", status)
	}
	present := detail&1 != 0
	fileID := 0
	flags := 0
	rev := 0
	if present && op != 7 && op != 8 {
		fileID = int(detail >> 8)
		if fileID == 0 {
			fileID = 1
		}
		if spec, ok := f.FileSpecs[fileID]; ok {
			flags = spec.Flags
			rev = spec.Revision
		}
	}
	return &FL23FileOpResult{
		Present:  present,
		Mask:     detail & 255,
		FileID:   fileID,
		Flags:    flags,
		Revision: rev,
		Data:     raw[44:],
	}, nil
}

// ReadCPUnits is the legacy migration path. Install-only exceptions never
// change the list of valid preimages or the bytes eligible for restoration.
func (f *FL23Bundle) ReadCPUnits(sess usb.CameraSession) ([][]byte, bool, bool, error) {
	units, pair, err := f.ReadStableCP(sess, "inspect")
	if err != nil {
		return nil, false, false, err
	}
	original, enabled := true, true
	for i, spec := range f.Recipe.CPUnits {
		if pair[i] != spec.BeforeSHA256 && pair[i] != spec.AfterSHA256 {
			return nil, false, false, fmt.Errorf("FL23 CP 参数组 %d 摘要不属于已验证版本 (%s)", i, pair[i][:16])
		}
		original = original && pair[i] == spec.BeforeSHA256
		enabled = enabled && pair[i] == spec.AfterSHA256
	}
	return units, original, enabled, nil
}

// CheckAPStockCreativeLooks verifies neither the active look nor any custom/MR slot selects FL2/FL3.
func (f *FL23Bundle) CheckAPStockCreativeLooks(sess usb.CameraSession) (map[uint32][]byte, error) {
	type spec struct {
		key   uint32
		width int
	}
	var specs []spec
	for _, base := range []uint32{0x02cf0ccc, 0x02cf0fa9, 0x02cf0fc9} {
		for i := uint32(0); i < 6; i++ {
			specs = append(specs, spec{base + 2*i, 1}, spec{base + 2*i + 1, 13})
		}
	}
	specs = append(specs, spec{0x02cf036f, 1}, spec{0x02cf0370, 13})

	vals := make(map[uint32][]byte, len(specs))
	for _, sp := range specs {
		v, err := sess.ReadBackup(sp.key)
		if err != nil || len(v) != sp.width {
			return nil, fmt.Errorf("无法确认原有创意外观 / MR 设置 (key=0x%08x)", sp.key)
		}
		vals[sp.key] = v
		if sp.width == 1 {
			allowed := f.LookSlots
			if sp.key == 0x02cf036f {
				allowed = f.LookActive
			}
			if !slices.Contains(allowed, int(v[0])) {
				f.Diagnostics.Add(Check{Scope: "setting", Kind: "look", State: "out_of_range", Values: map[string]int64{"key": int64(sp.key), "value": int64(v[0]), "approved_count": int64(len(allowed))}})
				return nil, errors.New("当前创意外观或自定义外观/MR 槽仍选用了 FL2/FL3；请先在相机中切回原厂外观（如 ST），再迁移。")
			}
		}
	}
	return vals, nil
}

// RestoreCPUnitsToStock reverts modified FL23 CP parameter groups back to pure stock with full readback.
func (f *FL23Bundle) RestoreCPUnitsToStock(sess usb.CameraSession, units [][]byte) error {
	needWrite := false
	for i, spec := range f.Recipe.CPUnits {
		if sha256Hex(units[i]) != spec.BeforeSHA256 {
			needWrite = true
			break
		}
	}
	if !needWrite {
		return nil
	}
	apBefore, err := f.CheckAPStockCreativeLooks(sess)
	if err != nil {
		return err
	}
	for i, spec := range f.Recipe.CPUnits {
		cur := units[i]
		if sha256Hex(cur) == spec.BeforeSHA256 {
			continue
		}
		fresh, err := sess.ReadCPUnit(spec.Key, spec.Bytes)
		f.Diagnostics.cp(spec, "prewrite", fresh, err)
		if err != nil || !bytes.Equal(fresh, cur) {
			return fmt.Errorf("FL23 CP 参数组 %d 写前发生变化", i)
		}
		target := make([]byte, len(cur))
		copy(target, cur)
		for _, ed := range spec.Edits {
			if !bytes.Equal(target[ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled) {
				return fmt.Errorf("FL23 CP 参数组 %d 字段前态变化", i)
			}
			copy(target[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
		}
		if sha256Hex(target) != spec.BeforeSHA256 {
			return fmt.Errorf("FL23 CP 参数组 %d 目标回退摘要不匹配", i)
		}
		if err := sess.WriteCPUnit(spec.Key, target); err != nil {
			return err
		}
		check, err := sess.ReadCPUnit(spec.Key, spec.Bytes)
		f.Diagnostics.cp(spec, "readback", check, err)
		if err != nil || !bytes.Equal(check, target) {
			return fmt.Errorf("FL23 CP 参数组 %d 写后独立回读失败", i)
		}
	}
	if err := sess.SaveCP(); err != nil {
		return err
	}
	_, allOrig, _, err := f.ReadCPUnits(sess)
	if err != nil || !allOrig {
		return errors.New("FL23 CP 保存后独立回读未恢复原厂状态")
	}
	apAfter, err := f.CheckAPStockCreativeLooks(sess)
	if err != nil {
		return err
	}
	var changed bool
	for k, v := range apBefore {
		if !bytes.Equal(apAfter[k], v) {
			f.Diagnostics.Add(Check{Scope: "setting", Kind: "look", Field: fmt.Sprintf("key_%08x", k), State: "changed", Length: len(v)})
			changed = true
		}
	}
	if changed {
		return errors.New("FL23 CP 恢复改变了原有外观/MR 设置")
	}
	return nil
}

// InspectMenuUI checks whether legacy custom-shutter-sound menu-UI patches are disabled/enabled/partial.
func (f *FL23Bundle) InspectMenuUI(sess usb.CameraSession) (string, [][][]byte, error) {
	allEn, allDis := true, true
	snapshots := make([][][]byte, len(f.MenuUIParts))
	for pi, part := range f.MenuUIParts {
		nonce := randomNonce16()
		req, err := BuildTransactionRequest(part.Manifest.ProfileSHA256, nonce, nil, nil, nil)
		if err != nil {
			f.Diagnostics.Native(fmt.Sprintf("menu.%d.read", pi), "request", nil, err)
			return "", nil, err
		}
		raw, err := sess.Invoke(part.ReaderELF, req)
		if err != nil {
			f.Diagnostics.Native(fmt.Sprintf("menu.%d.read", pi), "invoke", nil, err)
			return "", nil, err
		}
		res, err := ParseTransactionResponse(raw, nonce, part.Manifest.SectorCount)
		f.Diagnostics.Native(fmt.Sprintf("menu.%d.read", pi), "response", res, err)
		if err != nil || res.Status != 0 {
			return "", nil, fmt.Errorf("读取自定义快门声菜单 UI 分片 %s 失败", part.Name)
		}
		snapshots[pi] = res.Sectors
		var firstErr error
		for ei, entry := range part.Manifest.Entries {
			sec := res.Sectors[ei]
			norm := make([]byte, SectorSize)
			for k := 0; k < SectorSize; k++ {
				if entry.Mask[k/8]&(1<<(k%8)) == 0 {
					norm[k] = sec[k]
				}
			}
			if part.Manifest.InodeSize > 0 && len(part.Manifest.Volatile) > 0 {
				var fields [][2]int
				for _, sp := range part.Manifest.Volatile {
					fields = append(fields, [2]int{sp[0], sp[1]})
				}
				norm = zeroInodeTimes(norm, part.Manifest.InodeSize, fields)
			}
			if f.Diagnostics != nil {
				c := position(fmt.Sprintf("menu.%d", pi), "unmanaged", "mismatch", part.Manifest.Devices, entry.Device, ei, entry.DeviceOffset)
				f.Diagnostics.unmanaged(c, norm, entry.UnmanagedSHA256)
				f.Diagnostics.edits(c, sec, entry.Edits, false)
			}
			if firstErr != nil {
				continue
			}
			if sha256Hex(norm) != entry.UnmanagedSHA256 {
				firstErr = fmt.Errorf("自定义快门声菜单 UI 分片 %s 扇区 %d 非目标字节不符", part.Name, ei)
				continue
			}
			for _, ed := range entry.Edits {
				actual := sec[ed.Offset : ed.Offset+len(ed.Disabled)]
				if bytes.Equal(actual, ed.Enabled) {
					allDis = false
				} else if bytes.Equal(actual, ed.Disabled) {
					allEn = false
				} else {
					firstErr = fmt.Errorf("自定义快门声菜单 UI 分片 %s 扇区 %d 出现未知状态", part.Name, ei)
					break
				}
			}
		}
		if firstErr != nil {
			return "", nil, firstErr
		}
	}
	if allDis {
		return "disabled", snapshots, nil
	}
	if allEn {
		return "enabled", snapshots, nil
	}
	return "partial", snapshots, nil
}

// CloseMenuUIToStock reverts all legacy custom-shutter-sound menu-UI parts back to stock with independent readback.
func (f *FL23Bundle) CloseMenuUIToStock(sess usb.CameraSession) error {
	state, snapshots, err := f.InspectMenuUI(sess)
	if err != nil {
		return err
	}
	if state == "disabled" {
		return nil
	}
	for pi, part := range f.MenuUIParts {
		before := snapshots[pi]
		after := make([][]byte, len(before))
		masks := make([][64]byte, len(before))
		changed := false
		for ei, entry := range part.Manifest.Entries {
			masks[ei] = entry.Mask
			cp := make([]byte, SectorSize)
			copy(cp, before[ei])
			for _, ed := range entry.Edits {
				copy(cp[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
			}
			if !bytes.Equal(cp, before[ei]) {
				changed = true
			}
			after[ei] = cp
		}
		if !changed {
			continue
		}
		nonce := randomNonce16()
		req, err := BuildTransactionRequest(part.Manifest.ProfileSHA256, nonce, before, after, masks)
		if err != nil {
			f.Diagnostics.Native(fmt.Sprintf("menu.%d.write", pi), "request", nil, err)
			return err
		}
		raw, err := sess.Invoke(part.WriterELF, req)
		if err != nil {
			f.Diagnostics.Native(fmt.Sprintf("menu.%d.write", pi), "invoke", nil, err)
			return err
		}
		res, err := ParseTransactionResponse(raw, nonce, 0)
		f.Diagnostics.Native(fmt.Sprintf("menu.%d.write", pi), "response", res, err)
		if err != nil || res.Status != 0 {
			return fmt.Errorf("恢复自定义快门声菜单 UI 分片 %s 失败", part.Name)
		}
	}
	afterState, _, err := f.InspectMenuUI(sess)
	if err != nil || afterState != "disabled" {
		return errors.New("自定义快门声菜单 UI 恢复后独立回读未归位")
	}
	return nil
}

type ExportedSound struct {
	Slot     int    `json:"slot"`
	Filename string `json:"filename"`
	SavedAs  string `json:"saved_as"`
	Bytes    int    `json:"bytes"`
	SHA256   string `json:"sha256"`
}

// ExportCustomSoundSlots reads legacy slots 1..10 via custom-sound-reader.elf and saves valid WAV files locally.
func (f *FL23Bundle) ExportCustomSoundSlots(sess usb.CameraSession, destDir string) ([]ExportedSound, error) {
	var exported []ExportedSound
	for slot := 1; slot <= 10; slot++ {
		nonce := randomNonce16()
		req := make([]byte, 72) // <4sI16s32sIIII
		copy(req[0:4], "CSNI")
		binary.LittleEndian.PutUint32(req[4:8], 1)
		copy(req[8:24], nonce)
		binary.LittleEndian.PutUint32(req[56:60], uint32(slot))
		raw, err := sess.Invoke(f.CustomSoundReader, req)
		if err != nil {
			return exported, err
		}
		if len(raw) < 44 || string(raw[0:4]) != "CSNR" || !bytes.Equal(raw[8:24], nonce) {
			return exported, fmt.Errorf("槽位 %d 读取回包无效", slot)
		}
		status := binary.LittleEndian.Uint32(raw[24:28])
		size := binary.LittleEndian.Uint32(raw[32:36])
		present := binary.LittleEndian.Uint32(raw[40:44])
		if status != 0 {
			return exported, fmt.Errorf("读取音频槽 %d 失败 (status=%d)", slot, status)
		}
		if present == 0 || size == 0 {
			continue
		}
		rec := raw[44 : 44+size]
		name, wav, err := decodeCustomSoundRecord(rec, uint32(slot))
		if err != nil {
			continue
		}
		if err := lock.MakeDirectory(destDir); err != nil {
			return exported, err
		}
		safeName := sanitizeFilename(fmt.Sprintf("slot%02d_%s", slot, name))
		if !strings.HasSuffix(strings.ToLower(safeName), ".wav") {
			safeName += ".wav"
		}
		target := filepath.Join(destDir, safeName)
		if err := os.WriteFile(target, wav, 0o600); err != nil {
			return exported, err
		}
		exported = append(exported, ExportedSound{
			Slot:     slot,
			Filename: name,
			SavedAs:  target,
			Bytes:    len(wav),
			SHA256:   sha256Hex(wav),
		})
	}
	return exported, nil
}

func decodeCustomSoundRecord(rec []byte, expectedSlot uint32) (string, []byte, error) {
	if len(rec) < 128 || string(rec[0:4]) != "CSND" {
		return "", nil, errors.New("bad csnd header")
	}
	schema := binary.LittleEndian.Uint32(rec[4:8])
	slot := binary.LittleEndian.Uint32(rec[8:12])
	wavBytes := binary.LittleEndian.Uint32(rec[16:20])
	nameBytes := binary.LittleEndian.Uint32(rec[20:24])
	total := binary.LittleEndian.Uint32(rec[24:28])
	kind := binary.LittleEndian.Uint32(rec[28:32])
	if schema != 2 || kind != 2 || slot != expectedSlot || int(total) != len(rec) || 128+int(nameBytes)+int(wavBytes) != len(rec) {
		return "", nil, errors.New("bad csnd metadata")
	}
	crc := binary.LittleEndian.Uint32(rec[64:68])
	calc := crc32.Update(crc32.ChecksumIEEE(rec[:64]), crc32.IEEETable, rec[68:])
	if crc != calc {
		return "", nil, errors.New("bad csnd crc")
	}
	name := string(rec[128 : 128+nameBytes])
	wav := rec[128+nameBytes:]
	if len(wav) < 12 || string(wav[0:4]) != "RIFF" || string(wav[8:12]) != "WAVE" {
		return "", nil, errors.New("not RIFF WAVE")
	}
	if sha256Hex(wav) != hex.EncodeToString(rec[32:64]) {
		return "", nil, errors.New("wav sha256 mismatch")
	}
	return name, wav, nil
}

func sanitizeFilename(name string) string {
	var b strings.Builder
	for _, r := range name {
		if r == '/' || r == '\\' || r == ':' || r == '*' || r == '?' || r == '"' || r == '<' || r == '>' || r == '|' || r < 0x20 {
			b.WriteRune('_')
		} else {
			b.WriteRune(r)
		}
	}
	return b.String()
}

// WipeCSND removes /setting/csnd via custom-sound-writer.elf (CSND version 4).
func (f *FL23Bundle) WipeCSND(sess usb.CameraSession) error {
	nonce := randomNonce16()
	req := make([]byte, 72)
	copy(req[0:4], "CSND")
	binary.LittleEndian.PutUint32(req[4:8], 4)
	copy(req[8:24], nonce)
	raw, err := sess.Invoke(f.CustomSoundWriter, req)
	if err != nil {
		f.Diagnostics.Native("sound.wipe", "invoke", nil, err)
		return err
	}
	res, err := ParseTransactionResponse(raw, nonce, 0)
	f.Diagnostics.Native("sound.wipe", "response", res, err)
	if err != nil || res.Status != 0 {
		return fmt.Errorf("清理 /setting/csnd 失败：%v", err)
	}
	return nil
}

// ClearPendingAutoload removes autoload lock markers via custom-sound-writer.elf (CSND version 5).
func (f *FL23Bundle) ClearPendingAutoload(sess usb.CameraSession) error {
	nonce := randomNonce16()
	req := make([]byte, 72)
	copy(req[0:4], "CSND")
	binary.LittleEndian.PutUint32(req[4:8], 5)
	copy(req[8:24], nonce)
	raw, err := sess.Invoke(f.CustomSoundWriter, req)
	if err != nil {
		f.Diagnostics.Native("sound.clear", "invoke", nil, err)
		return err
	}
	res, err := ParseTransactionResponse(raw, nonce, 0)
	f.Diagnostics.Native("sound.clear", "response", res, err)
	if err != nil || res.Status != 0 {
		return fmt.Errorf("清理自定义快门声开机锁残留失败：%v", err)
	}
	return nil
}
