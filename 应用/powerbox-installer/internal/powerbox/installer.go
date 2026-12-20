package powerbox

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash/crc32"
	"net/netip"
	"strconv"
	"strings"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

const (
	CarrierCapacity       = 0x200200
	SettingToolMagic      = 0x3130454c49463346 // "F3FILE01"
	ObserverMagic         = 0x31303053424f4250 // "PBOBS001"
	ColdRebootReqMagic    = 0x3152434d42500001
	ColdRebootReplyMagic  = 0x3152434d42500002
	ColdRebootAllGuards   = 0x1ff
	ChunkSize             = 49152
)

type CarrierInfo struct {
	CoreVersion     string `json:"core_version"`
	CoreVersionCode uint64 `json:"core_version_code"`
	Channel         string `json:"channel"`
	CarrierBytes    int    `json:"carrier_bytes"`
	CarrierSHA256   string `json:"carrier_sha256"`
	StageBytes      int    `json:"stage_bytes"`
	StageSHA256     string `json:"stage_sha256"`
}

type L1Watchdog struct {
	Streak          uint32 `json:"streak"`
	ActiveCoreTries uint32 `json:"active_core_tries"`
	LastBootGen     uint64 `json:"last_boot_gen"`
	CRCValid        bool   `json:"crc_valid"`
}

type LiveObservation struct {
	Err                  int64       `json:"err"`
	BootID               string      `json:"boot_id"`
	AppFwPID             uint64      `json:"appfw_pid"`
	SetupOptionMenuCount uint64      `json:"setup_option_menu_count"`
	PowerBoxMenuMounted  bool        `json:"powerbox_menu_mounted"`
	L1Watchdog           *L1Watchdog `json:"l1_watchdog,omitempty"`
	WifiSession          string      `json:"wifi_session,omitempty"`
	BootLogPresent       bool        `json:"boot_log_present"`
}

type SettingFileState struct {
	Err    int64  `json:"err"`
	Bytes  int64  `json:"bytes"`
	SHA256 string `json:"sha256"`
}

type MinimalBasePlan struct {
	StartupBefore        string `json:"startup_before"`
	CPBefore             string `json:"cp_before"`
	NativeFL23Before     string `json:"native_fl23_before"`
	ResidentSectorCount  int    `json:"resident_sector_count"`
	ChangedBytesResident int    `json:"changed_bytes_resident"`
	ChangedBytesCP       int    `json:"changed_bytes_cp"`
	ChangedBytesNative   int    `json:"changed_bytes_native_fl23"`
}

type Installer struct {
	Meta          assets.PowerBoxMeta
	Carrier       []byte
	CarrierInfo   CarrierInfo
	SettingToolELF []byte
	ObserverELF   []byte
	ColdRebootELF []byte
	BaseRecipe    legacy.FL23Recipe
	BaseReaderELF []byte
	BaseWriterELF []byte
	FL23          *legacy.FL23Bundle
}

func LoadInstaller(store *assets.Store, fl23 *legacy.FL23Bundle) (*Installer, error) {
	carrier, err := store.Read("powerbox/pb_carrier.bin")
	if err != nil {
		return nil, err
	}
	info, err := VerifyFL23A1R2Carrier(carrier)
	if err != nil {
		return nil, err
	}
	meta := store.Manifest.PowerBox
	if info.CarrierSHA256 != meta.CarrierSHA256 {
		return nil, errors.New("embedded pb_carrier.bin SHA-256 differs from manifest")
	}
	info.CoreVersion = meta.CoreVersion
	info.CoreVersionCode = meta.CoreVersionCode
	info.Channel = meta.Channel

	settingELF, err := store.Read("powerbox/pb_setting_tool.elf")
	if err != nil {
		return nil, err
	}
	observerELF, err := store.Read("powerbox/pb_observer.elf")
	if err != nil {
		return nil, err
	}
	coldRebootELF, err := store.Read("powerbox/pb_cold_reboot.elf")
	if err != nil {
		return nil, err
	}
	if sha256Hex(settingELF) != meta.SettingToolSHA256 ||
		sha256Hex(observerELF) != meta.ObserverELFSHA256 ||
		sha256Hex(coldRebootELF) != meta.ColdRebootELFSHA256 {
		return nil, errors.New("embedded PowerBox helper ELF SHA-256 mismatch")
	}

	baseRecipeRaw, err := store.Read("powerbox/base-recipe.json")
	if err != nil {
		return nil, err
	}
	if sha256Hex(baseRecipeRaw) != meta.BaseRecipeSHA256 {
		return nil, errors.New("embedded PowerBox base-recipe.json SHA-256 mismatch")
	}
	var baseRecipe legacy.FL23Recipe
	if err := json.Unmarshal(baseRecipeRaw, &baseRecipe); err != nil {
		return nil, fmt.Errorf("parse powerbox/base-recipe.json: %w", err)
	}
	if len(baseRecipe.Entries) != 13 || baseRecipe.ProfileSHA256 != meta.BaseProfileSHA256 {
		return nil, errors.New("embedded PowerBox base-recipe.json invariant mismatch")
	}
	for i := range baseRecipe.Entries {
		for j := range baseRecipe.Entries[i].Edits {
			ed := &baseRecipe.Entries[i].Edits[j]
			if ed.Disabled, err = hex.DecodeString(ed.DisabledHex); err != nil {
				return nil, err
			}
			if ed.Enabled, err = hex.DecodeString(ed.EnabledHex); err != nil {
				return nil, err
			}
			ed.Legacy = make([][]byte, len(ed.LegacyHex))
			for k, lh := range ed.LegacyHex {
				if ed.Legacy[k], err = hex.DecodeString(lh); err != nil {
					return nil, err
				}
			}
		}
	}
	baseReaderELF, err := store.Read("powerbox/pb_base_reader.elf")
	if err != nil {
		return nil, err
	}
	baseWriterELF, err := store.Read("powerbox/pb_base_writer.elf")
	if err != nil {
		return nil, err
	}
	if sha256Hex(baseReaderELF) != meta.BaseReaderSHA256 || sha256Hex(baseWriterELF) != meta.BaseWriterSHA256 {
		return nil, errors.New("embedded PowerBox Stage-0 base ELF SHA-256 mismatch")
	}

	return &Installer{
		Meta:           meta,
		Carrier:        carrier,
		CarrierInfo:    info,
		SettingToolELF: settingELF,
		ObserverELF:    observerELF,
		ColdRebootELF:  coldRebootELF,
		BaseRecipe:     baseRecipe,
		BaseReaderELF:  baseReaderELF,
		BaseWriterELF:  baseWriterELF,
		FL23:           fl23,
	}, nil
}

// VerifyFL23A1R2Carrier validates the exact 512B zero slot + 512B FL23A1R2 receipt + stage payload.
func VerifyFL23A1R2Carrier(raw []byte) (CarrierInfo, error) {
	if len(raw) <= 1024 || len(raw) > CarrierCapacity {
		return CarrierInfo{}, fmt.Errorf("invalid carrier length: %d", len(raw))
	}
	for i := 0; i < 512; i++ {
		if raw[i] != 0 {
			return CarrierInfo{}, errors.New("carrier slot-0 padding is not 512 zero bytes")
		}
	}
	rcpt := raw[512:1024]
	stage := raw[1024:]
	if string(rcpt[0:8]) != "FL23A1R2" || string(rcpt[16:24]) != "A1READY1" {
		return CarrierInfo{}, errors.New("carrier receipt magic mismatch")
	}
	stageLen := binary.LittleEndian.Uint64(rcpt[40:48])
	if stageLen != uint64(len(stage)) {
		return CarrierInfo{}, fmt.Errorf("carrier stage length mismatch: %d != %d", stageLen, len(stage))
	}
	stageDig := sha256.Sum256(stage)
	if !bytes.Equal(rcpt[160:192], stageDig[:]) ||
		!bytes.Equal(rcpt[192:224], stageDig[:]) ||
		!bytes.Equal(rcpt[224:240], stageDig[:16]) {
		return CarrierInfo{}, errors.New("carrier receipt stage SHA-256 mismatch")
	}
	crc := binary.LittleEndian.Uint32(rcpt[508:512])
	if crc != crc32.ChecksumIEEE(rcpt[:508]) {
		return CarrierInfo{}, errors.New("carrier receipt CRC32 mismatch")
	}
	return CarrierInfo{
		CarrierBytes:  len(raw),
		CarrierSHA256: sha256Hex(raw),
		StageBytes:    len(stage),
		StageSHA256:   hex.EncodeToString(stageDig[:]),
	}, nil
}

// SettingFileOp executes one fixed operation on /setting/fl23 (0=begin, 1=write, 2=commit, 3=probe, 4=unlink, 5=reset-core-slots).
func (ins *Installer) SettingFileOp(sess usb.CameraSession, op uint64, offset uint64, data []byte) (SettingFileState, error) {
	cfg := make([]byte, 32+len(data))
	binary.LittleEndian.PutUint64(cfg[0:8], SettingToolMagic)
	binary.LittleEndian.PutUint64(cfg[8:16], op)
	binary.LittleEndian.PutUint64(cfg[16:24], offset)
	binary.LittleEndian.PutUint64(cfg[24:32], uint64(len(data)))
	copy(cfg[32:], data)

	raw, err := sess.Invoke(ins.SettingToolELF, cfg)
	if err != nil {
		return SettingFileState{}, err
	}
	if len(raw) < 64 {
		return SettingFileState{}, fmt.Errorf("short pb_setting_tool reply: %d", len(raw))
	}
	magic := binary.LittleEndian.Uint64(raw[0:8])
	if magic != SettingToolMagic {
		return SettingFileState{}, fmt.Errorf("bad pb_setting_tool magic: 0x%x", magic)
	}
	errVal := int64(binary.LittleEndian.Uint64(raw[8:16]))
	sizeVal := int64(binary.LittleEndian.Uint64(raw[16:24]))
	return SettingFileState{
		Err:    errVal,
		Bytes:  sizeVal,
		SHA256: hex.EncodeToString(raw[32:64]),
	}, nil
}

// Observe runs the read-only pb_observer.elf without exposing any Wi-Fi PIN or credentials.
func (ins *Installer) Observe(sess usb.CameraSession) (*LiveObservation, error) {
	raw, err := sess.Invoke(ins.ObserverELF, []byte("PBOBS"))
	if err != nil {
		return nil, err
	}
	return ParseObserverReply(raw)
}

func ParseObserverReply(raw []byte) (*LiveObservation, error) {
	if len(raw) < 1024 {
		return nil, fmt.Errorf("short PB observer reply: %d", len(raw))
	}
	var hdr [8]uint64
	for i := 0; i < 8; i++ {
		hdr[i] = binary.LittleEndian.Uint64(raw[i*8 : (i+1)*8])
	}
	if hdr[0] != ObserverMagic {
		return nil, fmt.Errorf("bad PB observer magic: 0x%x", hdr[0])
	}
	bootID := strings.TrimSpace(strings.SplitN(string(raw[64:128]), "\x00", 2)[0])
	var l1 *L1Watchdog
	if hdr[5] == 32 && string(raw[128:136]) == "PBL1WD01" {
		crc := binary.LittleEndian.Uint32(raw[152:156])
		l1 = &L1Watchdog{
			Streak:          binary.LittleEndian.Uint32(raw[136:140]),
			ActiveCoreTries: binary.LittleEndian.Uint32(raw[140:144]),
			LastBootGen:     binary.LittleEndian.Uint64(raw[144:152]),
			CRCValid:        crc == crc32.ChecksumIEEE(raw[128:152]),
		}
	}
	wifiTxt := ""
	if hdr[6] > 0 {
		limit := int(hdr[6])
		if limit > 159 {
			limit = 159
		}
		wifiTxt = sanitizeWifiSession(raw[160 : 160+limit])
	}
	bootLogPresent := hdr[7] >= 64 && bytes.Equal(raw[320:328], []byte("PBLOG01\x00"))
	return &LiveObservation{
		Err:                  int64(hdr[1]),
		BootID:               bootID,
		AppFwPID:             hdr[2],
		SetupOptionMenuCount: hdr[4],
		PowerBoxMenuMounted:  hdr[4] == 17,
		L1Watchdog:           l1,
		WifiSession:          wifiTxt,
		BootLogPresent:       bootLogPresent,
	}, nil
}

// sanitizeWifiSession extracts ONLY typed public fields (active, ip, port, boot_gen), never PIN.
func sanitizeWifiSession(raw []byte) string {
	lines := strings.Split(string(raw), "\n")
	if len(raw) == 159 && !bytes.HasSuffix(raw, []byte("\n")) && len(lines) > 0 {
		lines = lines[:len(lines)-1]
	}
	vals := make(map[string]string)
	seen := make(map[string]bool)
	dup := make(map[string]bool)
	for _, line := range lines {
		k, v, ok := strings.Cut(line, "=")
		if !ok || (k != "active" && k != "ip" && k != "port" && k != "boot_gen") {
			continue
		}
		if seen[k] {
			dup[k] = true
			delete(vals, k)
			continue
		}
		seen[k] = true
		if k == "ip" {
			addr, err := netip.ParseAddr(v)
			if err != nil || !addr.Is4() {
				continue
			}
			vals[k] = addr.String()
		} else {
			n, err := strconv.ParseUint(v, 10, 64)
			if err != nil {
				continue
			}
			if (k == "active" && n > 1) || (k == "port" && n > 65535) {
				continue
			}
			vals[k] = strconv.FormatUint(n, 10)
		}
	}
	var out []string
	for _, k := range []string{"active", "ip", "port", "boot_gen"} {
		if v, ok := vals[k]; ok && !dup[k] {
			out = append(out, k+"="+v)
		}
	}
	return strings.Join(out, "\n")
}

func (ins *Installer) baseMasks() [][64]byte {
	out := make([][64]byte, len(ins.BaseRecipe.Entries))
	for i, row := range ins.BaseRecipe.Entries {
		for _, ed := range row.Edits {
			for k := ed.Offset; k < ed.Offset+len(ed.Disabled); k++ {
				out[i][k/8] |= 1 << (k % 8)
			}
		}
	}
	return out
}

// ReadBaseBlocks executes the dedicated 13-sector Stage-0 pb_base_reader.elf
// (nflasha15 + nflasha5 only, zero nflasha8 CP dependency, ext2 superblock runtime normalization).
func (ins *Installer) ReadBaseBlocks(sess usb.CameraSession) ([][]byte, error) {
	nonce := make([]byte, 16)
	_, _ = rand.Read(nonce)
	req, err := legacy.BuildTransactionRequest(ins.BaseRecipe.ProfileSHA256, nonce, nil, nil, nil)
	if err != nil {
		return nil, err
	}
	raw, err := sess.Invoke(ins.BaseReaderELF, req)
	if err != nil {
		return nil, err
	}
	res, err := legacy.ParseTransactionResponse(raw, nonce, len(ins.BaseRecipe.Entries))
	if err != nil {
		return nil, err
	}
	if res.Status != 0 {
		return nil, fmt.Errorf("PowerBox 基座 13 扇区守卫校验未通过：%s", res.ErrorText)
	}
	return res.Sectors, nil
}

// WriteBaseBlocks executes the dedicated 13-sector Stage-0 pb_base_writer.elf.
func (ins *Installer) WriteBaseBlocks(sess usb.CameraSession, before, after [][]byte) error {
	nonce := make([]byte, 16)
	_, _ = rand.Read(nonce)
	req, err := legacy.BuildTransactionRequest(ins.BaseRecipe.ProfileSHA256, nonce, before, after, ins.baseMasks())
	if err != nil {
		return err
	}
	raw, err := sess.Invoke(ins.BaseWriterELF, req)
	if err != nil {
		return err
	}
	res, err := legacy.ParseTransactionResponse(raw, nonce, 0)
	if err != nil {
		return err
	}
	if res.Status != 0 {
		return fmt.Errorf("PowerBox 基座 13 扇区写入失败：%s", res.ErrorText)
	}
	return nil
}

// PauseBaseStartupBranches returns a 13-sector copy with only the 2 boot-entry jumps disabled.
func (ins *Installer) PauseBaseStartupBranches(sectors [][]byte) ([][]byte, error) {
	if len(sectors) != len(ins.BaseRecipe.Entries) {
		return nil, fmt.Errorf("base sector count mismatch: %d != %d", len(sectors), len(ins.BaseRecipe.Entries))
	}
	out := make([][]byte, len(sectors))
	for i, s := range sectors {
		cp := make([]byte, legacy.SectorSize)
		copy(cp, s)
		if ins.BaseRecipe.Entries[i].BootEntry {
			for _, ed := range ins.BaseRecipe.Entries[i].Edits {
				copy(cp[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
			}
		}
		out[i] = cp
	}
	return out, nil
}

// PlanBaseBlocks validates all 13 Stage-0 resident sectors and computes install/uninstall targets.
func (ins *Installer) PlanBaseBlocks(sectors [][]byte, action string) (*MinimalBasePlan, [][]byte, error) {
	if len(sectors) != len(ins.BaseRecipe.Entries) {
		return nil, nil, fmt.Errorf("PowerBox 基座扇区数量不符：%d != %d", len(sectors), len(ins.BaseRecipe.Entries))
	}
	masks := ins.baseMasks()
	after := make([][]byte, len(sectors))
	var states []string
	changedRes := 0

	for i, row := range ins.BaseRecipe.Entries {
		sec := sectors[i]
		if len(sec) != legacy.SectorSize {
			return nil, nil, fmt.Errorf("基座扇区 %d 长度异常", i)
		}
		norm := make([]byte, legacy.SectorSize)
		for k := 0; k < legacy.SectorSize; k++ {
			if masks[i][k/8]&(1<<(k%8)) == 0 {
				norm[k] = sec[k]
			}
		}
		if sha256Hex(norm) != row.UnmanagedSHA256 {
			return nil, nil, fmt.Errorf("PowerBox 基座常驻扇区 %d 非托管字节校验未通过", i)
		}
		cp := make([]byte, legacy.SectorSize)
		copy(cp, sec)
		for _, ed := range row.Edits {
			cur := sec[ed.Offset : ed.Offset+len(ed.Disabled)]
			switch {
			case bytes.Equal(cur, ed.Disabled):
				states = append(states, "disabled")
			case bytes.Equal(cur, ed.Enabled):
				states = append(states, "enabled")
			default:
				matched := false
				for _, leg := range ed.Legacy {
					if bytes.Equal(cur, leg) {
						matched = true
						break
					}
				}
				if !matched {
					return nil, nil, fmt.Errorf("PowerBox 基座常驻扇区 %d 含未识别启动代码", i)
				}
				states = append(states, "legacy")
			}
			if action == "install" {
				copy(cp[ed.Offset:ed.Offset+len(ed.Enabled)], ed.Enabled)
			} else if action == "uninstall" {
				copy(cp[ed.Offset:ed.Offset+len(ed.Disabled)], ed.Disabled)
			}
		}
		after[i] = cp
		for k := 0; k < legacy.SectorSize; k++ {
			if sec[k] != cp[k] {
				changedRes++
			}
		}
	}

	startupState := "disabled"
	if len(states) > 0 {
		set := make(map[string]bool)
		for _, s := range states {
			set[s] = true
		}
		if len(set) == 1 {
			for k := range set {
				startupState = k
			}
		} else {
			startupState = "partial"
		}
	}
	return &MinimalBasePlan{
		StartupBefore:        startupState,
		CPBefore:             "disabled",
		NativeFL23Before:     "disabled",
		ResidentSectorCount:  len(ins.BaseRecipe.Entries),
		ChangedBytesResident: changedRes,
		ChangedBytesCP:       0,
		ChangedBytesNative:   0,
	}, after, nil
}

// UploadCarrier atomically writes pb_carrier.bin to /setting/fl23 and verifies SHA-256 readback.
func (ins *Installer) UploadCarrier(sess usb.CameraSession, progress func(string)) (SettingFileState, error) {
	if progress != nil {
		progress(fmt.Sprintf("正在原子写入 PowerBox %s 载体至 /setting/fl23…", ins.CarrierInfo.CoreVersion))
	}
	st, err := ins.SettingFileOp(sess, 0, 0, nil)
	if err != nil || st.Err != 0 {
		return st, fmt.Errorf("/setting/fl23.tmp 创建失败 (err=%d %v)", st.Err, err)
	}
	for off := 0; off < len(ins.Carrier); off += ChunkSize {
		end := min(off+ChunkSize, len(ins.Carrier))
		st, err = ins.SettingFileOp(sess, 1, uint64(off), ins.Carrier[off:end])
		if err != nil || st.Err != 0 {
			return st, fmt.Errorf("/setting/fl23 分段写入失败 @%d (err=%d %v)", off, st.Err, err)
		}
	}
	st, err = ins.SettingFileOp(sess, 2, 0, nil)
	if err != nil || st.Err != 0 {
		return st, fmt.Errorf("/setting/fl23 原子提交失败 (err=%d %v)", st.Err, err)
	}
	verify, err := ins.SettingFileOp(sess, 3, 0, nil)
	if err != nil || verify.Err != 0 || verify.Bytes != int64(len(ins.Carrier)) || verify.SHA256 != ins.CarrierInfo.CarrierSHA256 {
		return verify, fmt.Errorf("/setting/fl23 写后独立 SHA-256 回读不一致 (err=%d bytes=%d sha=%s)", verify.Err, verify.Bytes, verify.SHA256)
	}
	return verify, nil
}

// InstallBase installs PowerBox base (13 Stage-0 sectors + /setting/fl23) via dedicated pb_base_writer.elf.
func (ins *Installer) InstallBase(sess usb.CameraSession, before13 [][]byte, progress func(string)) (*MinimalBasePlan, SettingFileState, error) {
	plan, after, err := ins.PlanBaseBlocks(before13, "install")
	if err != nil {
		return nil, SettingFileState{}, err
	}
	cur := before13
	if plan.StartupBefore == "enabled" || plan.StartupBefore == "legacy" || plan.StartupBefore == "partial" {
		if progress != nil {
			progress("正在暂停旧启动入口以安全刷新基座载体…")
		}
		inert, err := ins.PauseBaseStartupBranches(cur)
		if err != nil {
			return nil, SettingFileState{}, err
		}
		if !sectorsEqual(cur, inert) {
			if err := ins.WriteBaseBlocks(sess, cur, inert); err != nil {
				return nil, SettingFileState{}, err
			}
			rb, err := ins.ReadBaseBlocks(sess)
			if err != nil || !sectorsEqual(rb, inert) {
				return nil, SettingFileState{}, errors.New("启动入口暂停后独立回读失败")
			}
			cur = inert
		}
	}

	fileAfter, err := ins.UploadCarrier(sess, progress)
	if err != nil {
		return nil, fileAfter, err
	}

	if !sectorsEqual(cur, after) {
		if progress != nil {
			progress("正在写入 13 个 PowerBox Stage-0 常驻启动扇区…")
		}
		if err := ins.WriteBaseBlocks(sess, cur, after); err != nil {
			return nil, fileAfter, err
		}
		rb, err := ins.ReadBaseBlocks(sess)
		if err != nil || !sectorsEqual(rb, after) {
			return nil, fileAfter, errors.New("PowerBox Stage-0 扇区写后独立回读不一致")
		}
	}
	return plan, fileAfter, nil
}

// UninstallBase cleanly reverts the 13 Stage-0 resident sectors and unlinks /setting/fl23.
func (ins *Installer) UninstallBase(sess usb.CameraSession, before13 [][]byte, progress func(string)) (*MinimalBasePlan, SettingFileState, error) {
	plan, after, err := ins.PlanBaseBlocks(before13, "uninstall")
	if err != nil {
		return nil, SettingFileState{}, err
	}
	if !sectorsEqual(before13, after) {
		if progress != nil {
			progress("正在将 13 个常驻启动扇区恢复为纯原厂 2.00…")
		}
		if err := ins.WriteBaseBlocks(sess, before13, after); err != nil {
			return nil, SettingFileState{}, err
		}
		rb, err := ins.ReadBaseBlocks(sess)
		if err != nil || !sectorsEqual(rb, after) {
			return nil, SettingFileState{}, errors.New("纯原厂恢复后独立回读不一致")
		}
	}
	st, err := ins.SettingFileOp(sess, 3, 0, nil)
	if err != nil {
		return nil, st, err
	}
	if st.Err == 0 {
		if progress != nil {
			progress("正在移除 /setting/fl23 基座载体…")
		}
		u, err := ins.SettingFileOp(sess, 4, 0, nil)
		if err != nil || u.Err != 0 {
			return nil, u, fmt.Errorf("移除 /setting/fl23 失败 (err=%d %v)", u.Err, err)
		}
	}
	chk, err := ins.SettingFileOp(sess, 3, 0, nil)
	if err != nil {
		return nil, chk, err
	}
	if chk.Err == 0 {
		return nil, chk, errors.New("移除后 /setting/fl23 仍然存在")
	}
	return plan, chk, nil
}

// ResetCoreSlots clears /setting/pb/core/ override slots so next cold boot runs built-in carrier.
func (ins *Installer) ResetCoreSlots(sess usb.CameraSession) ([]string, error) {
	st, err := ins.SettingFileOp(sess, 5, 0, nil)
	if err != nil || st.Err != 0 {
		return nil, fmt.Errorf("清空核心覆盖槽失败 (err=%d %v)", st.Err, err)
	}
	chk, err := ins.SettingFileOp(sess, 5, 0, nil)
	if err != nil || chk.Err != 0 || chk.Bytes != 0 {
		return nil, fmt.Errorf("清空核心覆盖槽后回读异常 (err=%d rem=%d)", chk.Err, chk.Bytes)
	}
	names := []string{"state.bin", "confirmed.a1", "pending.a1", "shell.html.gz", "shell.meta", "menu.a", "menu.b"}
	var removed []string
	for i, n := range names {
		if (st.Bytes>>i)&1 != 0 {
			removed = append(removed, n)
		}
	}
	return removed, nil
}

type ColdRebootStatus struct {
	Err        int64  `json:"err"`
	Armed      bool   `json:"armed"`
	GuardsMask uint32 `json:"guards_mask"`
	TrampBytes uint32 `json:"tramp_bytes"`
}

// ArmColdReboot schedules a guarded native Sony UPM cold reboot inside appFw after delayMs
// (typically 3000ms), leaving time for /tmp/jiritsu service-file restoration and STOP_SENSER
// to complete cleanly before the camera powers off and automatically cold-boots.
func (ins *Installer) ArmColdReboot(sess usb.CameraSession, delayMs uint32) (ColdRebootStatus, error) {
	if len(ins.ColdRebootELF) == 0 {
		return ColdRebootStatus{}, errors.New("cold reboot helper ELF unavailable")
	}
	if delayMs < 1500 {
		delayMs = 1500
	}
	if delayMs > 15000 {
		delayMs = 15000
	}
	req := make([]byte, 16)
	binary.LittleEndian.PutUint64(req[0:8], ColdRebootReqMagic)
	binary.LittleEndian.PutUint32(req[8:12], 1) // mode = arm
	binary.LittleEndian.PutUint32(req[12:16], delayMs)

	raw, err := sess.Invoke(ins.ColdRebootELF, req)
	if err != nil {
		return ColdRebootStatus{}, err
	}
	if len(raw) < 72 {
		return ColdRebootStatus{}, fmt.Errorf("cold reboot reply truncated (%d B)", len(raw))
	}
	magic := binary.LittleEndian.Uint64(raw[0:8])
	if magic != ColdRebootReplyMagic {
		return ColdRebootStatus{}, fmt.Errorf("cold reboot reply magic mismatch (0x%016x)", magic)
	}
	st := ColdRebootStatus{
		Err:        int64(binary.LittleEndian.Uint64(raw[8:16])),
		GuardsMask: binary.LittleEndian.Uint32(raw[32:36]),
		Armed:      binary.LittleEndian.Uint32(raw[56:60]) != 0,
		TrampBytes: binary.LittleEndian.Uint32(raw[60:64]),
	}
	if st.Err != 0 || !st.Armed || st.GuardsMask != ColdRebootAllGuards {
		return st, fmt.Errorf("cold reboot preflight declined (err=%d guards=0x%03x armed=%v)", st.Err, st.GuardsMask, st.Armed)
	}
	return st, nil
}

func sectorsEqual(a, b [][]byte) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if !bytes.Equal(a[i], b[i]) {
			return false
		}
	}
	return true
}

func sha256Hex(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}
