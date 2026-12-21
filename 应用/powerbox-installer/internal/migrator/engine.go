package migrator

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/powerbox"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

const (
	MarketBaseURL     = "https://pb.susukele.com/"
	WelcomeInstallURL = "https://pb.susukele.com/welcome/"
	WelcomeMigrateURL = "https://pb.susukele.com/welcome/?from=migrate"
)

// CameraMode classifies the inspected ILCE-6700 2.00 camera.
type CameraMode string

const (
	ModeStock             CameraMode = "stock"
	ModeLegacyPowerful    CameraMode = "legacy_powerful6700"
	ModePowerBoxInstalled CameraMode = "powerbox_installed"
	ModeBlocked           CameraMode = "blocked"
)

type InspectResult struct {
	Schema                string                    `json:"schema"`
	Mode                  CameraMode                `json:"mode"`
	TargetCoreVersion     string                    `json:"target_core_version"`
	TargetChannel         string                    `json:"target_channel"`
	ProductName           string                    `json:"product_name"`
	IdentitySHA256        string                    `json:"identity_sha256,omitempty"`
	ServiceDriver         string                    `json:"service_driver,omitempty"`
	LegacyCount           int                       `json:"legacy_count"`
	HasLegacyCustomSound  bool                      `json:"has_legacy_custom_sound"`
	HasLegacyResident     bool                      `json:"has_legacy_resident,omitempty"`
	NeedsLegacyFTPFix     bool                      `json:"needs_legacy_ftp_fix"`
	PreserveNativeEnglish bool                      `json:"preserve_native_english,omitempty"`
	CompatNotes           []string                  `json:"compat_notes,omitempty"`
	LegacyCarrierRev      int                       `json:"legacy_carrier_revision,omitempty"`
	LegacyCarrierFlags    int                       `json:"legacy_carrier_flags,omitempty"`
	CloseChecks           *legacy.CloseCheckReport  `json:"close_checks,omitempty"`
	APCreativeLookError   string                    `json:"ap_creative_look_error,omitempty"`
	PowerBoxObs           *powerbox.LiveObservation `json:"powerbox_observation,omitempty"`
	SettingFile           powerbox.SettingFileState `json:"setting_fl23"`
	CoreSlotMask          int64                     `json:"core_slot_mask,omitempty"`
	CarrierMatchesTarget  bool                      `json:"carrier_matches_target"`
	RecommendedAction     string                    `json:"recommended_action"` // install | migrate | open_market | prepare_required | blocked
	BlockReason           string                    `json:"block_reason,omitempty"`
	MarketURL             string                    `json:"market_url"`
	RunDirectory          string                    `json:"run_directory"`
	NormalMSCObserved     bool                      `json:"normal_msc_observed"`
	CleanupWarning        string                    `json:"cleanup_warning,omitempty"`
}

// Exact released fingerprints. Never infer a writable version from a stale boot log.
const state1023SHA = "e1a2ffc5cac39f0e2f74e8711609fae502fabc29d6d51871cfc378cb09d094c4"
const carrier1023SHA = "fa7ee0a5236d19eed857fbca0c28bb6e01056d8f87a8c554680624311f8c58ca"
const carrier1022SHA = "c97ed33f593c52f2ea37b1dce68f0dd182bb4f4d744f5625843c1fe31ce95588"

type ExecuteOptions struct{ ExpectedIdentity string }

type ExecuteResult struct {
	Schema                string                     `json:"schema"`
	Action                string                     `json:"action"`
	Status                string                     `json:"status"` // INSTALLED | MIGRATED | ALREADY_INSTALLED | CARRIER_UPDATED | CORE_SLOTS_RESET | UNINSTALLED | BLOCKED | UNCERTAIN | ERROR
	Verified              bool                       `json:"verified"`
	WriteAttempted        bool                       `json:"write_attempted"`
	RestartRequired       bool                       `json:"restart_required"`
	TargetCoreVersion     string                     `json:"target_core_version"`
	CoreSlotArchived      bool                       `json:"core_slot_archived,omitempty"`
	CoreSlotsRemoved      []string                   `json:"core_slots_removed,omitempty"`
	SettingFileAfter      *powerbox.SettingFileState `json:"setting_fl23_after,omitempty"`
	L1Recovery            *powerbox.L1RecoveryResult `json:"l1_recovery,omitempty"`
	MarketURL             string                     `json:"market_url"`
	Message               string                     `json:"message"`
	Error                 string                     `json:"error,omitempty"`
	RunDirectory          string                     `json:"run_directory"`
	NormalMSCObserved     bool                       `json:"normal_msc_observed"`
	ColdRebootTriggered   bool                       `json:"cold_reboot_triggered,omitempty"`
	CleanupWarning        string                     `json:"cleanup_warning,omitempty"`
	StorageDriverRestored bool                       `json:"storage_driver_restored,omitempty"`
	DriverRestoreWarning  string                     `json:"driver_restore_warning,omitempty"`
}

type Engine struct {
	Store    *assets.Store
	Driver   usb.HostDriver
	StateDir string
	MainProf *legacy.ProfileBundle
	CloseObs *legacy.CloseObserver
	FL23     *legacy.FL23Bundle
	FTPMig   *legacy.FTPMigrationBundle
	PB       *powerbox.Installer
}

func NewEngine(driver usb.HostDriver, stateDir string) (*Engine, error) {
	store, err := assets.Load()
	if err != nil {
		return nil, err
	}
	if stateDir == "" {
		stateDir, err = lock.DefaultStateDir()
		if err != nil {
			return nil, err
		}
	}
	mainProf, err := legacy.LoadMainProfile(store)
	if err != nil {
		return nil, err
	}
	closeObs, err := legacy.LoadCloseObserver(store)
	if err != nil {
		return nil, err
	}
	fl23, err := legacy.LoadFL23Bundle(store)
	if err != nil {
		return nil, err
	}
	ftpMig, err := legacy.LoadFTPMigrationBundle(store)
	if err != nil {
		return nil, err
	}
	pbIns, err := powerbox.LoadInstaller(store, fl23)
	if err != nil {
		return nil, err
	}
	return &Engine{
		Store:    store,
		Driver:   driver,
		StateDir: stateDir,
		MainProf: mainProf,
		CloseObs: closeObs,
		FL23:     fl23,
		FTPMig:   ftpMig,
		PB:       pbIns,
	}, nil
}

func (e *Engine) CheckHost() (usb.AccessCheck, error) {
	st, err := e.Driver.CheckAccess()
	if err != nil {
		return st, err
	}
	// Only a hint. Inspect and Execute still acquire both locks and check pending transactions.
	lk, err := lock.Acquire(e.StateDir, false)
	if errors.Is(err, lock.ErrDeviceBusy) {
		st.LockBusy = true
		st.ReadyToConnect = false
		st.BenchPresent = lock.BenchPresent()
		st.Message = lock.ErrDeviceBusy.Error()
		return st, nil
	}
	if err != nil {
		return st, err
	}
	lk.Release()
	return st, nil
}

// RestoreStorageDriver restores Windows native USBSTOR mass-storage driver for Sony A6700 (no-op on macOS).
func (e *Engine) RestoreStorageDriver(progress func(string)) (usb.DriverRestoreResult, error) {
	lk, err := lock.Acquire(e.StateDir, false)
	if err != nil {
		return usb.DriverRestoreResult{}, err
	}
	defer lk.Release()
	return e.Driver.RestoreStorageDriver(progress)
}

func (e *Engine) newRunDir(action string) (string, error) {
	ts := time.Now().UTC().Format("20060102T150405Z")
	parent := filepath.Join(e.StateDir, "powerbox-migrations")
	if err := lock.MakeDirectory(parent); err != nil {
		return "", err
	}
	// Each attempt needs its own durable journal even within the same second.
	dir, err := os.MkdirTemp(parent, ts+"-"+action+"-")
	if err != nil {
		return "", err
	}
	if err := lock.SyncDir(parent); err != nil {
		return "", err
	}
	return dir, nil
}

// Inspect performs a read-only locked inspection of the connected ILCE-6700 2.00 camera.
func (e *Engine) Inspect(progress func(string)) (*InspectResult, error) {
	lk, err := lock.Acquire(e.StateDir, true)
	if err != nil {
		return nil, err
	}
	defer lk.Release()

	runDir, err := e.newRunDir("inspect")
	if err != nil {
		return nil, err
	}
	sess, err := e.Driver.OpenSession(runDir, progress)
	if err != nil {
		return nil, err
	}
	var out *InspectResult
	defer func() {
		_, msc, _ := sess.Close(progress)
		if out != nil {
			out.NormalMSCObserved = msc
			out.CleanupWarning = sess.GetCleanupWarning()
			_ = lock.AtomicWriteJSON(filepath.Join(runDir, "result.json"), out)
		}
	}()

	out, err = e.inspectInsideSession(sess, runDir, progress)
	return out, err
}

// 0 = builtin only, 3 = exact confirmed 1.0.23, 2 = retained 1.0.23 with
// archived descriptor. Unresolved journals still block all retries.
func (e *Engine) checkedSlots(sess usb.CameraSession) (int64, error) {
	state, err := e.PB.SettingFileOp(sess, 6, 0, nil)
	if err != nil {
		return -1, err
	}
	if state.Err == 0 {
		switch state.Bytes {
		case 0:
			return 0, nil
		case 2, 3:
			proof, err := e.PB.SettingFileOp(sess, 8, 0, nil)
			if err != nil {
				return -1, err
			}
			if proof.Err == 0 && proof.Bytes == state.Bytes && proof.SHA256 == state1023SHA {
				return state.Bytes, nil
			}
		}
	}
	return -1, errors.New("核心槽位未通过验证，可能存在待确认的升级或其他版本。已停止 USB 修复。")
}

func (e *Engine) inspectInsideSession(sess usb.CameraSession, runDir string, progress func(string)) (*InspectResult, error) {
	res := &InspectResult{
		Schema:            "powerbox.migrator.inspect/v1",
		TargetCoreVersion: e.PB.CarrierInfo.CoreVersion,
		TargetChannel:     e.PB.CarrierInfo.Channel,
		ProductName:       sess.ProductName(),
		IdentitySHA256:    sess.IdentitySHA256(),
		MarketURL:         MarketBaseURL,
		RunDirectory:      runDir,
	}
	if dr, ok := sess.(interface{ ServiceDriver() string }); ok {
		res.ServiceDriver = dr.ServiceDriver()
	}

	if progress != nil {
		progress("正在读取相机状态…")
	}

	// 1. Always verify the dedicated 13-sector PowerBox Stage-0 base & core ILCE-6700 2.00 structure first.
	//    pb_base_reader.elf verifies /dev/nflasha15 + /dev/nflasha5 (including /usr/lib active entries,
	//    appFw.so extents, WBI2 header 0x0, and ext2 superblock structural bytes with runtime fields normalized),
	//    while never touching or blocking on /dev/nflasha8 CP or CP Backup units.
	baseSectors, err := e.PB.ReadBaseBlocks(sess)
	if err != nil {
		res.Mode = ModeBlocked
		res.RecommendedAction = "blocked"
		res.BlockReason = "固件结构与 ILCE-6700 2.00 基座要求不匹配（若曾安装 Pilot 或其他持久改机工具，请先还原后再试）。"
		return res, nil
	}
	basePlan, _, err := e.PB.PlanBaseBlocks(baseSectors, "inspect")
	if err != nil {
		res.Mode = ModeBlocked
		res.RecommendedAction = "blocked"
		res.BlockReason = err.Error()
		return res, nil
	}

	settingFile, err := e.PB.SettingFileOp(sess, 3, 0, nil)
	if err != nil {
		return nil, err
	}
	res.SettingFile = settingFile
	res.CarrierMatchesTarget = settingFile.Err == 0 &&
		settingFile.Bytes == int64(len(e.PB.Carrier)) &&
		settingFile.SHA256 == e.PB.CarrierInfo.CarrierSHA256

	pbObs, err := e.PB.Observe(sess)
	if err != nil {
		return nil, err
	}
	res.PowerBoxObs = pbObs

	isKnownLegacyCarrier := false
	if settingFile.Err == 0 {
		if spec, ok := e.FL23.KnownCarrierBySHA[settingFile.SHA256]; ok {
			isKnownLegacyCarrier = true
			res.LegacyCarrierRev = spec.Revision
			res.LegacyCarrierFlags = spec.Flags
		}
	}
	known1022 := settingFile.Err == 0 && settingFile.Bytes == 270568 && settingFile.SHA256 == carrier1022SHA
	known1023 := settingFile.Err == 0 && settingFile.Bytes == 281320 && settingFile.SHA256 == carrier1023SHA
	isPowerBoxPresent := !isKnownLegacyCarrier &&
		basePlan.StartupBefore == "enabled" &&
		(known1022 || known1023 || res.CarrierMatchesTarget || pbObs.PowerBoxMenuMounted || pbObs.L1Watchdog != nil || pbObs.BootLogPresent)

	// Already PowerBox (including PB-installed persistent native features or non-conflicting compat environments).
	if isPowerBoxPresent {
		res.Mode = ModePowerBoxInstalled
		res.RecommendedAction = "open_market"
		bypass := pbObs.L1Watchdog != nil && pbObs.L1Watchdog.CRCValid && pbObs.L1Watchdog.Streak >= 2
		if pbObs.InvalidL1 {
			res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
			res.BlockReason = "启动保护记录损坏，无法安全修复。请保留诊断日志。"
			return res, nil
		}
		if (known1022 || known1023 || res.CarrierMatchesTarget) && res.TargetCoreVersion == "1.0.24" && e.PB.CarrierInfo.CoreVersionCode == 10024 {
			mask, probeErr := e.checkedSlots(sess)
			res.CoreSlotMask = mask
			switch {
			case res.IdentitySHA256 == "":
				res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
				res.BlockReason = "无法确认相机身份，请重新连接。"
			case probeErr != nil || (mask == 2 && !res.CarrierMatchesTarget):
				if !bypass && pbObs.PowerBoxMenuMounted && !known1022 {
					return res, nil // A working wireless installation can still use its market.
				}
				res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
				res.BlockReason = "核心槽位或升级记录未通过校验，已停止 USB 修复。请保留诊断日志。"
			case known1022 && mask == 0 && !bypass:
				res.RecommendedAction = "upgrade_1022"
			case known1022 || known1023 || mask == 3:
				res.RecommendedAction = "repair_upgrade"
			case bypass:
				res.RecommendedAction = "recover_l1"
			}
		} else if bypass {
			res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
			res.BlockReason = "无法确认当前核心版本，已保留启动保护。"
		}
		return res, nil
	}

	// 2. Inspect regular Powerful6700 catalog sectors (with ext2 superblock runtime-fields & FTP compat overlays).
	mainSectors, err := e.MainProf.ReadSectors(sess)
	if err != nil {
		return nil, err
	}
	mainPlan, _, err := e.MainProf.InspectSectors(mainSectors, "inspect", nil, true)
	if err != nil {
		return nil, err
	}

	hasSuperblockCompat := false
	hasFreeBlockCompat := false
	for _, hit := range mainPlan.CompatGuards {
		if hit.Source == "ext2-superblock-runtime-fields" {
			hasSuperblockCompat = true
		} else if hit.Source == legacy.Ext2FreeBlockCompatSource {
			hasFreeBlockCompat = true
		} else if hit.Index == 118 || hit.Index == 141 || hit.Index == 184 {
			res.NeedsLegacyFTPFix = true
		}
	}
	if hasSuperblockCompat {
		res.CompatNotes = append(res.CompatNotes, "已兼容文件系统运行态记录差异")
	}
	if hasFreeBlockCompat {
		res.CompatNotes = append(res.CompatNotes, "已兼容历史挂载残留的 ext2 空闲块差异")
	}

	// Check whether any MainProf issues are strictly non-conflicting (e.g. Wildcard CP / external language patch).
	nonConflictingOnly := true
	for _, iss := range mainPlan.Issues {
		if !isNonConflictingBaseIssue(iss) {
			nonConflictingOnly = false
			break
		}
	}
	if !mainPlan.Compatible && !nonConflictingOnly {
		res.Mode = ModeBlocked
		res.RecommendedAction = "blocked"
		res.BlockReason = fmt.Sprintf("检测到 %d 处未识别固件结构差异（请确认相机为 ILCE-6700 FW 2.00；若曾安装 Pilot 请先卸载还原）。", len(mainPlan.Issues))
		return res, nil
	}

	legacyMainCount := 0
	nativeEnglishActive := false
	var closeCheckTargets []string
	for _, f := range mainPlan.Features {
		if f.State == "disabled" {
			continue
		}
		if f.State == "unknown" && nonConflictingOnly {
			// Unknown non-catalog byte in a target sector (e.g. external language patch) is evaluated below.
			continue
		}
		if !f.Available {
			res.Mode = ModeBlocked
			res.RecommendedAction = "blocked"
			res.BlockReason = fmt.Sprintf("检测到未开放研究功能「%s」，已拦截。", f.Name)
			return res, nil
		}
		if f.ID == "native_english" {
			nativeEnglishActive = true
		}
		legacyMainCount++
		if _, hasRule := legacy.CloseRules[f.ID]; hasRule {
			closeCheckTargets = append(closeCheckTargets, f.ID)
		}
	}

	// 3. Inspect legacy FL23 / custom_sound ONLY without false-blocking on Wildcard CP Backup or superblock drift.
	menuState, _, err := e.FL23.InspectMenuUI(sess)
	if err != nil {
		res.Mode = ModeBlocked
		res.RecommendedAction = "blocked"
		res.BlockReason = err.Error()
		return res, nil
	}

	var flBlocks *legacy.FL23BlockPlan
	cpOrig := true
	flSectors, flErr := e.FL23.ReadBlocks(sess)
	if flErr == nil {
		flBlocks, _, err = e.FL23.PlanBlocks(flSectors, "inspect")
		if err != nil {
			res.Mode = ModeBlocked
			res.RecommendedAction = "blocked"
			res.BlockReason = err.Error()
			return res, nil
		}
		// Only inspect CP Backup units (0x02a40001 / 0x02a4000d) when legacy Powerful6700 FL23
		// is actually present on flash. Pure stock, Wildcard-residue, and regional cameras skip this!
		needCPUnitCheck := flBlocks.CP != "disabled" ||
			(flBlocks.NativeFL23 != "" && flBlocks.NativeFL23 != "disabled") ||
			(isKnownLegacyCarrier && res.LegacyCarrierFlags&1 != 0)
		if needCPUnitCheck {
			_, cpOrig, _, err = e.FL23.ReadCPUnits(sess)
			if err != nil {
				res.Mode = ModeBlocked
				res.RecommendedAction = "blocked"
				res.BlockReason = err.Error()
				return res, nil
			}
		}
	} else {
		// 68-sector fl23/reader.elf failed (typically due to ext2 superblock runtime drift or nflasha8 CP residue),
		// while dedicated 13-sector pb_base_reader.elf ALREADY passed.
		if basePlan.StartupBefore != "disabled" || isKnownLegacyCarrier || settingFile.Err == 0 || menuState != "disabled" {
			res.Mode = ModeBlocked
			res.RecommendedAction = "blocked"
			res.BlockReason = flErr.Error()
			return res, nil
		}
		res.CompatNotes = append(res.CompatNotes, "已兼容 Wildcard / CP 残留差异")
	}

	hasLegacyResident := isKnownLegacyCarrier ||
		(flBlocks != nil && (flBlocks.CP != "disabled" || (flBlocks.NativeFL23 != "" && flBlocks.NativeFL23 != "disabled") || flBlocks.Startup != "disabled")) ||
		!cpOrig ||
		menuState != "disabled" ||
		basePlan.StartupBefore != "disabled"
	res.HasLegacyResident = hasLegacyResident

	legacyCount := legacyMainCount
	if hasLegacyResident {
		flags := res.LegacyCarrierFlags
		if (flBlocks != nil && flBlocks.CP != "disabled") || !cpOrig || flags&1 != 0 {
			legacyCount++
		}
		if flags&2 != 0 {
			legacyCount++
		}
		if menuState != "disabled" || flags&4 != 0 {
			legacyCount++
			res.HasLegacyCustomSound = true
		}
		if flags&8 != 0 {
			legacyCount++
			closeCheckTargets = append(closeCheckTargets, "cine_ei")
		}
	}
	res.LegacyCount = legacyCount

	// Pure stock OR compatible non-conflicting environment (Wildcard residue / regional Chinese unlock) with zero legacy Powerful6700!
	if legacyCount == 0 && !res.NeedsLegacyFTPFix && !hasLegacyResident && basePlan.StartupBefore == "disabled" && settingFile.Err != 0 {
		if !mainPlan.Compatible {
			res.CompatNotes = append(res.CompatNotes, "已兼容非冲突外部语言或 CP 差异")
		}
		res.Mode = ModeStock
		res.RecommendedAction = "install"
		return res, nil
	}

	// If legacy Powerful6700 cleanup is required, MainProf itself must not contain unknown un-restorable bytes.
	if !mainPlan.Compatible {
		res.Mode = ModeBlocked
		res.RecommendedAction = "blocked"
		res.BlockReason = fmt.Sprintf("检测到 %d 处未识别固件差异，无法自动清理旧版修改。", len(mainPlan.Issues))
		return res, nil
	}

	// 4. Legacy Powerful6700 detected -> check safety preconditions for restoring stock.
	res.Mode = ModeLegacyPowerful
	if progress != nil {
		progress("检测到旧版修改，正在检查安全复原条件…")
	}
	if len(closeCheckTargets) > 0 {
		cc, err := e.CloseObs.Observe(sess, closeCheckTargets)
		if err != nil {
			res.Mode = ModeBlocked
			res.RecommendedAction = "blocked"
			res.BlockReason = err.Error()
			return res, nil
		}
		// Smart language compatibility: if native_english is active and camera is currently in English / non-Chinese,
		// preserve the harmless 4-byte native_english predicate instead of blocking the user with "需切中文"!
		if nativeEnglishActive {
			for i := range cc.Rows {
				if cc.Rows[i].ID == "native_english" && cc.Rows[i].Status == "blocked" && cc.Rows[i].ReasonCode == "manual_reset_required" {
					res.PreserveNativeEnglish = true
					cc.Rows[i].Status = "safe"
					cc.Rows[i].ReasonCode = "preserved_active_language"
					cc.Rows[i].Reason = "当前为非中文界面，将自动保留英文菜单状态，无需手动切换语言。"
					res.CompatNotes = append(res.CompatNotes, "已自动兼容当前英文/多语言界面")
				}
			}
			if res.PreserveNativeEnglish {
				var remBlocked []string
				for _, b := range cc.Blocked {
					if b != "native_english" {
						remBlocked = append(remBlocked, b)
					}
				}
				cc.Blocked = remBlocked
				cc.Ready = len(remBlocked) == 0
			}
		}
		res.CloseChecks = cc
	}

	// If native_english was the ONLY legacy feature and we are preserving it, jump straight to clean install!
	if res.PreserveNativeEnglish && legacyCount == 1 && !res.NeedsLegacyFTPFix && !hasLegacyResident && basePlan.StartupBefore == "disabled" && settingFile.Err != 0 {
		res.Mode = ModeStock
		res.RecommendedAction = "install"
		return res, nil
	}

	if (flBlocks != nil && flBlocks.CP != "disabled") || !cpOrig {
		if _, err := e.FL23.CheckAPStockCreativeLooks(sess); err != nil {
			res.APCreativeLookError = err.Error()
		}
	}

	if (res.CloseChecks != nil && !res.CloseChecks.Ready) || res.APCreativeLookError != "" {
		res.RecommendedAction = "prepare_required"
	} else {
		res.RecommendedAction = "migrate"
	}
	return res, nil
}

// Execute performs a locked, journaled, independently verified camera transaction.
// Supported actions: "install", "migrate", "upgrade_1022", "repair_upgrade", "recover_l1", "update_carrier", "reset_core_slots", "uninstall".
func (e *Engine) Execute(action string, opts ExecuteOptions, progress func(string)) (*ExecuteResult, error) {
	switch action {
	case "install", "migrate", "upgrade_1022", "repair_upgrade", "recover_l1", "update_carrier", "reset_core_slots", "uninstall":
	default:
		return nil, fmt.Errorf("不支持的操作类型：%s", action)
	}

	lk, err := lock.Acquire(e.StateDir, true)
	if err != nil {
		return nil, err
	}
	defer lk.Release()

	runDir, err := e.newRunDir(action)
	if err != nil {
		return nil, err
	}

	res := &ExecuteResult{
		Schema:            "powerbox.migrator.execute/v1",
		Action:            action,
		Status:            "STARTED",
		TargetCoreVersion: e.PB.CarrierInfo.CoreVersion,
		MarketURL:         MarketBaseURL,
		RunDirectory:      runDir,
	}
	saveResult := func() {
		_ = lock.AtomicWriteJSON(filepath.Join(runDir, "result.json"), res)
	}
	saveResult()

	sess, err := e.Driver.OpenSession(runDir, progress)
	if err != nil {
		res.Status = "ERROR"
		res.Error = err.Error()
		saveResult()
		return res, err
	}
	defer func() {
		if res.Verified && res.RestartRequired && res.Error == "" && !sess.IsUncertain() {
			if progress != nil {
				progress("正在触发相机安全冷重启…")
			}
			if st, rerr := e.PB.ArmColdReboot(sess, 3000); rerr == nil && st.Armed {
				res.ColdRebootTriggered = true
				sess.MarkRebootArmed()
			}
		}
		_, msc, closeErr := sess.Close(progress)
		res.NormalMSCObserved = msc
		res.CleanupWarning = sess.GetCleanupWarning()
		if closeErr != nil && res.Error == "" {
			res.CleanupWarning = closeErr.Error()
		}
		if res.Verified && res.Error == "" && !sess.IsUncertain() && res.CleanupWarning == "" &&
			(action == "install" || action == "migrate" || action == "upgrade_1022" || action == "repair_upgrade" || action == "recover_l1" || action == "uninstall") {
			dr, derr := e.Driver.RestoreStorageDriver(progress)
			if derr != nil {
				res.DriverRestoreWarning = fmt.Sprintf("Windows 原生读卡驱动未自动恢复（%v）。完成后可点击下方「恢复正常读卡驱动」按钮。", derr)
			} else if dr.Restored && !dr.AlreadyStock {
				res.StorageDriverRestored = true
			}
		}
		saveResult()
	}()

	// Fresh read inside lock — never trust pre-lock UI inspection!
	if progress != nil {
		progress("正在持锁重新核对相机当前状态…")
	}
	fresh, err := e.inspectInsideSession(sess, runDir, progress)
	if err != nil {
		res.Status = "ERROR"
		res.Error = err.Error()
		return res, err
	}

	switch action {
	case "install":
		if fresh.Mode == ModePowerBoxInstalled && fresh.CarrierMatchesTarget {
			res.Status = "ALREADY_INSTALLED"
			res.Verified = true
			res.Message = fmt.Sprintf("相机已是 PowerBox %s 基座，无需重复写入。", e.PB.CarrierInfo.CoreVersion)
			return res, nil
		}
		if fresh.Mode != ModeStock {
			res.Status = "BLOCKED"
			res.Error = "当前机身不是纯原厂 2.00（状态：" + string(fresh.Mode) + "）；若为老用户请使用「一键迁移」。"
			return res, errors.New(res.Error)
		}
		if err := e.writeIntent(runDir, action, fresh); err != nil {
			res.Status = "ERROR"
			res.Error = err.Error()
			return res, err
		}
		res.WriteAttempted = true
		saveResult()

		before13, err := e.PB.ReadBaseBlocks(sess)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		_, fAfter, err := e.PB.InstallBase(sess, before13, progress)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		res.SettingFileAfter = &fAfter
		res.Status = "INSTALLED"
		res.Verified = true
		res.RestartRequired = true
		res.MarketURL = WelcomeInstallURL
		res.Message = fmt.Sprintf("PowerBox %s 核心已写入，已自动打开欢迎页。", e.PB.CarrierInfo.CoreVersion)
		return res, nil

	case "migrate":
		if fresh.Mode != ModeLegacyPowerful {
			res.Status = "BLOCKED"
			res.Error = "当前机身无需迁移（状态：" + string(fresh.Mode) + "）。"
			return res, errors.New(res.Error)
		}
		if fresh.APCreativeLookError != "" {
			res.Status = "BLOCKED"
			res.Error = fresh.APCreativeLookError
			return res, errors.New(res.Error)
		}
		if fresh.CloseChecks != nil && !fresh.CloseChecks.Ready {
			res.Status = "BLOCKED"
			res.Error = "请先在相机调整提示的设置项，再重新检测。"
			return res, errors.New(res.Error)
		}
		res.MarketURL = WelcomeMigrateURL

		// 1. Write durable intent BEFORE the first camera modification!
		if err := e.writeIntent(runDir, action, fresh); err != nil {
			res.Status = "ERROR"
			res.Error = err.Error()
			return res, err
		}
		res.WriteAttempted = true
		saveResult()

		// 2. Automatically reset any active settings that support verified native reset.
		if fresh.CloseChecks != nil && len(fresh.CloseChecks.NeedsReset) > 0 {
			var targets []string
			for _, r := range fresh.CloseChecks.Rows {
				if fresh.PreserveNativeEnglish && r.ID == "native_english" {
					continue
				}
				targets = append(targets, r.ID)
			}
			for _, id := range fresh.CloseChecks.NeedsReset {
				var cur string
				for _, r := range fresh.CloseChecks.Rows {
					if r.ID == id {
						cur = r.Current
					}
				}
				if progress != nil {
					progress(fmt.Sprintf("正在复原机身设置：%s…", legacy.CloseRules[id].Name))
				}
				if err := e.CloseObs.AutoResetSetting(sess, id, cur); err != nil {
					res.Status = "UNCERTAIN"
					res.Error = err.Error()
					return res, err
				}
			}
			recheck, err := e.CloseObs.Observe(sess, targets)
			if err != nil || !recheck.Ready || len(recheck.NeedsReset) > 0 {
				res.Status = "BLOCKED"
				res.Error = "设置已关闭，但网络释放需要断电重启。请拔线、关机拔电池 10 秒后开机重试。"
				return res, errors.New(res.Error)
			}
		}

		// 4. Clean all FL23 / Resident / CP / Menu-UI / CSND / /setting/fl23 modifications back to 100% stock (if present).
		if fresh.HasLegacyResident || fresh.SettingFile.Err == 0 {
			if err := e.cleanLegacyFL23ToStock(sess, progress); err != nil {
				res.Status = "UNCERTAIN"
				res.Error = err.Error()
				return res, err
			}
		}

		// 5. Clean legacy FTP migration guards (if present) and all regular catalog features back to 100% stock.
		if fresh.NeedsLegacyFTPFix {
			if progress != nil {
				progress("正在清理历史 FTP 兼容守卫与自定义键矩阵…")
			}
			if _, err := e.FTPMig.CloseLegacyFTPToStock(sess); err != nil {
				res.Status = "UNCERTAIN"
				res.Error = err.Error()
				return res, err
			}
		}
		if err := e.cleanLegacyMainProfileToStock(sess, fresh.PreserveNativeEnglish, progress); err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}

		// 6. Independent full stock checkpoint verification BEFORE installing PowerBox base!
		if progress != nil {
			progress("正在独立回读核验机身已复原完毕…")
		}
		stockMain, err := e.MainProf.ReadSectors(sess)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		stockPlan, _, err := e.MainProf.InspectSectors(stockMain, "inspect", nil, true)
		if err != nil || !stockPlan.Compatible {
			res.Status = "UNCERTAIN"
			res.Error = "清理后常规固件区未通过原厂校验，已停止安装 PowerBox。"
			return res, errors.New(res.Error)
		}
		for _, hit := range stockPlan.CompatGuards {
			if hit.Source != "ext2-superblock-runtime-fields" && hit.Source != legacy.Ext2FreeBlockCompatSource {
				res.Status = "UNCERTAIN"
				res.Error = "清理后仍存在历史第三方兼容守卫，已停止安装 PowerBox。"
				return res, errors.New(res.Error)
			}
		}
		for _, f := range stockPlan.Features {
			if f.State != "disabled" {
				if fresh.PreserveNativeEnglish && f.ID == "native_english" && f.State == "enabled" {
					continue
				}
				res.Status = "UNCERTAIN"
				res.Error = fmt.Sprintf("清理后功能 %s 仍非原厂状态 (%s)，已停止安装 PowerBox。", f.Name, f.State)
				return res, errors.New(res.Error)
			}
		}
		stockBase13, err := e.PB.ReadBaseBlocks(sess)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		stockBasePlan, _, err := e.PB.PlanBaseBlocks(stockBase13, "inspect")
		if err != nil || stockBasePlan.StartupBefore != "disabled" {
			res.Status = "UNCERTAIN"
			res.Error = "清理后 13 个常驻启动扇区未通过原厂校验，已停止安装 PowerBox。"
			return res, errors.New(res.Error)
		}

		// 7. Install PowerBox base on top of the verified pure-stock state!
		_, fAfter, err := e.PB.InstallBase(sess, stockBase13, progress)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		res.SettingFileAfter = &fAfter
		res.Status = "MIGRATED"
		res.Verified = true
		res.RestartRequired = true
		res.Message = fmt.Sprintf("已完成复原并写入 PowerBox %s 核心，已自动打开欢迎页。", e.PB.CarrierInfo.CoreVersion)
		return res, nil

	case "upgrade_1022", "repair_upgrade", "update_carrier":
		if action != "update_carrier" && (fresh.RecommendedAction != action || opts.ExpectedIdentity == "" || opts.ExpectedIdentity != fresh.IdentitySHA256) {
			res.Status = "BLOCKED"
			res.Error = "相机身份或核心状态已变化，请重新连接检查。"
			return res, errors.New(res.Error)
		}
		if fresh.Mode != ModePowerBoxInstalled {
			res.Status = "BLOCKED"
			res.Error = "仅已安装 PowerBox 的机身支持刷新基座载体。"
			return res, errors.New(res.Error)
		}
		if fresh.CarrierMatchesTarget && action != "repair_upgrade" {
			res.Status = "ALREADY_INSTALLED"
			res.Verified = true
			res.Message = fmt.Sprintf("内置基座载体已是 %s，无需刷新。", e.PB.CarrierInfo.CoreVersion)
			return res, nil
		}
		if err := e.writeIntent(runDir, action, fresh); err != nil {
			res.Status = "ERROR"
			res.Error = err.Error()
			return res, err
		}
		res.WriteAttempted = true
		saveResult()
		failRepair := func(err error) (*ExecuteResult, error) {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		if !fresh.CarrierMatchesTarget {
			fAfter, err := e.PB.UploadCarrier(sess, progress)
			if err != nil {
				return failRepair(err)
			}
			res.SettingFileAfter = &fAfter
			saveResult()
		} else {
			res.SettingFileAfter = &fresh.SettingFile
		}
		if action == "repair_upgrade" || action == "upgrade_1022" {
			mask, err := e.checkedSlots(sess)
			if err != nil {
				return failRepair(err)
			}
			if mask != fresh.CoreSlotMask {
				return failRepair(errors.New("核心槽位发生变化，已暂停修复。"))
			}
			if mask == 3 {
				if progress != nil {
					progress("正在保留旧无线核心并核对启动槽位…")
				}
				moved, err := e.PB.SettingFileOp(sess, 9, 0, nil)
				if err != nil {
					return failRepair(err)
				}
				if moved.Err != 0 || moved.Bytes != 2 || moved.SHA256 != state1023SHA {
					return failRepair(errors.New("旧核心记录归档未确认，请重新检查。"))
				}
				after, err := e.checkedSlots(sess)
				if err != nil || after != 2 {
					return failRepair(errors.New("旧核心归档回读失败，未重置启动保护。"))
				}
				res.CoreSlotArchived = true
				saveResult()
			}
			if wd := fresh.PowerBoxObs.L1Watchdog; wd != nil && wd.Streak >= 2 {
				if progress != nil {
					progress("正在恢复启动保护计数并独立回读…")
				}
				_, current, err := e.PB.InspectL1Watchdog(sess)
				if err != nil || current != *wd {
					return failRepair(errors.New("启动保护记录已变化，请重新检查。"))
				}
				l1, err := e.PB.RecoverL1Watchdog(sess)
				res.L1Recovery = &l1
				_ = lock.AtomicWriteJSON(filepath.Join(runDir, "l1-recovery.json"), l1)
				if err != nil {
					return failRepair(err)
				}
			}
		}
		res.Status = "CARRIER_UPDATED"
		if action == "upgrade_1022" || action == "repair_upgrade" {
			res.MarketURL = WelcomeInstallURL
		}
		res.Verified = true
		res.RestartRequired = true
		res.Message = fmt.Sprintf("内置 PowerBox 载体已刷新为 %s（0 固件扇区写入，保留已装功能）。", e.PB.CarrierInfo.CoreVersion)
		return res, nil

	case "recover_l1":
		if !fresh.CarrierMatchesTarget || fresh.RecommendedAction == "repair_upgrade" || opts.ExpectedIdentity == "" || opts.ExpectedIdentity != fresh.IdentitySHA256 {
			res.Status = "BLOCKED"
			res.Error = "相机身份已变化，请重新连接检查。"
			return res, errors.New(res.Error)
		}
		if fresh.Mode != ModePowerBoxInstalled {
			res.Status = "BLOCKED"
			res.Error = "仅已安装 PowerBox 的机身支持 L1 启动保护恢复。"
			return res, errors.New(res.Error)
		}
		if fresh.PowerBoxObs == nil || fresh.PowerBoxObs.L1Watchdog == nil || !fresh.PowerBoxObs.L1Watchdog.CRCValid {
			res.Status = "BLOCKED"
			res.Error = "未检测到有效的 L1 看门狗记录，已停止恢复。"
			return res, errors.New(res.Error)
		}
		if fresh.PowerBoxObs.L1Watchdog.Streak == 0 {
			res.Status = "L1_ALREADY_CLEAR"
			res.Verified = true
			res.Message = "相机启动保护计数已为 0，无需恢复。"
			return res, nil
		}
		if fresh.PowerBoxObs.L1Watchdog.Streak < 2 {
			res.Status = "BLOCKED"
			res.Error = fmt.Sprintf("当前启动保护计数为 %d（尚未进入旁路状态），无需重置。", fresh.PowerBoxObs.L1Watchdog.Streak)
			return res, errors.New(res.Error)
		}
		if err := e.writeIntent(runDir, action, fresh); err != nil {
			res.Status = "ERROR"
			res.Error = err.Error()
			return res, err
		}
		res.WriteAttempted = true
		saveResult()
		if progress != nil {
			progress("正在重置 PowerBox L1 启动保护并独立回读…")
		}
		l1Res, err := e.PB.RecoverL1Watchdog(sess)
		res.L1Recovery = &l1Res
		_ = lock.AtomicWriteJSON(filepath.Join(runDir, "l1-recovery.json"), l1Res)
		if err != nil {
			if sess.IsUncertain() {
				res.Status = "UNCERTAIN"
			} else {
				res.Status = "ERROR"
			}
			res.Error = err.Error()
			return res, err
		}
		res.Status = "L1_RECOVERED"
		res.MarketURL = WelcomeInstallURL
		res.Verified = true
		res.RestartRequired = true
		res.Message = "已重置 PowerBox L1 启动保护（0 固件扇区写入，保留已装功能与设置），请在重启后核对 PowerBox 菜单与无线连接。"
		return res, nil

	case "reset_core_slots":
		if fresh.Mode != ModePowerBoxInstalled {
			res.Status = "BLOCKED"
			res.Error = "仅已安装 PowerBox 的机身支持重置核心覆盖槽。"
			return res, errors.New(res.Error)
		}
		if err := e.writeIntent(runDir, action, fresh); err != nil {
			res.Status = "ERROR"
			res.Error = err.Error()
			return res, err
		}
		res.WriteAttempted = true
		saveResult()
		removed, err := e.PB.ResetCoreSlots(sess)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		res.CoreSlotsRemoved = removed
		res.Status = "CORE_SLOTS_RESET"
		res.Verified = true
		res.RestartRequired = true
		res.Message = "已清空核心覆盖槽，下次冷启动将直接从内置基座载体启动（保留已装功能）。"
		return res, nil

	case "uninstall":
		if fresh.Mode != ModePowerBoxInstalled {
			res.Status = "BLOCKED"
			res.Error = "仅支持从已安装 PowerBox 的机身卸载基座。"
			return res, errors.New(res.Error)
		}
		if err := e.writeIntent(runDir, action, fresh); err != nil {
			res.Status = "ERROR"
			res.Error = err.Error()
			return res, err
		}
		res.WriteAttempted = true
		saveResult()
		before13, err := e.PB.ReadBaseBlocks(sess)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		_, fAfter, err := e.PB.UninstallBase(sess, before13, progress)
		if err != nil {
			res.Status = "UNCERTAIN"
			res.Error = err.Error()
			return res, err
		}
		res.SettingFileAfter = &fAfter
		res.Status = "UNINSTALLED"
		res.Verified = true
		res.RestartRequired = true
		res.Message = "已撤回 PowerBox 基座（13 个常驻扇区与 /setting/fl23），请关机重启。"
		return res, nil
	}
	return res, nil
}

func (e *Engine) writeIntent(runDir, action string, fresh *InspectResult) error {
	intent := map[string]any{
		"schema":              "powerbox.migrator.intent/v1",
		"action":              action,
		"mode_before":         fresh.Mode,
		"carrier_before":      fresh.SettingFile,
		"identity_sha256":     fresh.IdentitySHA256,
		"target_core_version": e.PB.CarrierInfo.CoreVersion,
		"carrier_sha256":      e.PB.CarrierInfo.CarrierSHA256,
		"timestamp_utc":       time.Now().UTC().Format(time.RFC3339),
	}
	if action == "repair_upgrade" || action == "recover_l1" {
		intent["core_slot_mask_before"] = fresh.CoreSlotMask
		intent["l1_before"] = fresh.PowerBoxObs.L1Watchdog
		intent["archive_confirmed_1023"] = fresh.CoreSlotMask == 3
	}
	return lock.WriteExclusiveJSON(filepath.Join(runDir, "write-intent.json"), intent)
}

func (e *Engine) cleanLegacyFL23ToStock(sess usb.CameraSession, progress func(string)) error {
	before, err := e.FL23.ReadBlocks(sess)
	if err != nil {
		return err
	}
	plan, after, err := e.FL23.PlanBlocks(before, "close")
	if err != nil {
		return err
	}
	var units [][]byte
	cpOrig := true
	if plan.CP != "disabled" || (plan.NativeFL23 != "" && plan.NativeFL23 != "disabled") {
		units, cpOrig, _, err = e.FL23.ReadCPUnits(sess)
		if err != nil {
			return err
		}
	}
	menuState, _, err := e.FL23.InspectMenuUI(sess)
	if err != nil {
		return err
	}
	fileSt, err := e.PB.SettingFileOp(sess, 3, 0, nil)
	if err != nil {
		return err
	}
	if plan.ChangedBytes == 0 && cpOrig && menuState == "disabled" && fileSt.Err != 0 {
		return nil
	}

	// Step A: Disable AP/WBI startup & native_fl23 branches first before touching CP!
	cur := before
	inert := make([][]byte, len(cur))
	inertDiff := false
	for i, row := range e.FL23.Recipe.Entries {
		if row.Device != 2 {
			inert[i] = after[i]
			if !bytes.Equal(cur[i], after[i]) {
				inertDiff = true
			}
		} else {
			inert[i] = cur[i]
		}
	}
	if inertDiff {
		if progress != nil {
			progress("正在撤回旧版 AP/WBI 启动入口…")
		}
		if err := e.FL23.WriteBlocks(sess, cur, inert); err != nil {
			return err
		}
		rb, err := e.FL23.ReadBlocks(sess)
		if err != nil || !equalSectorSlices(rb, inert) {
			return errors.New("撤回旧启动入口后独立回读不一致")
		}
		cur = inert
	}

	// Step B: Restore FL23 CP parameter units (preserving user AP/MR creative looks).
	if !cpOrig {
		if progress != nil {
			progress("正在恢复旧版 FL23 CP 参数至原厂…")
		}
		if err := e.FL23.RestoreCPUnitsToStock(sess, units); err != nil {
			return err
		}
	}

	// Step C: Restore remaining CP flash sectors in the 68-sector recipe.
	if !equalSectorSlices(cur, after) {
		if progress != nil {
			progress("正在恢复旧版 FL23 / 快门声闪存扇区至原厂…")
		}
		if err := e.FL23.WriteBlocks(sess, cur, after); err != nil {
			return err
		}
		rb, err := e.FL23.ReadBlocks(sess)
		if err != nil || !equalSectorSlices(rb, after) {
			return errors.New("旧版 68 扇区恢复原厂后独立回读不一致")
		}
	}

	// Step D: Revert legacy custom-shutter-sound menu-UI parts + wipe /setting/csnd.
	if menuState != "disabled" {
		if progress != nil {
			progress("正在恢复旧版自定义快门声菜单 UI 并清理 /setting/csnd…")
		}
		if err := e.FL23.CloseMenuUIToStock(sess); err != nil {
			return err
		}
		if err := e.FL23.WipeCSND(sess); err != nil {
			return err
		}
	}

	// Step E: Remove old /setting/fl23 carrier & generation marker via files.elf + pb_setting_tool.
	if progress != nil {
		progress("正在清理旧版 /setting/fl23 载体文件…")
	}
	_, _ = e.FL23.FileOp(sess, 6, 0, 0)
	_, _ = e.FL23.FileOp(sess, 8, 0, 0)
	chk, err := e.PB.SettingFileOp(sess, 3, 0, nil)
	if err != nil {
		return err
	}
	if chk.Err == 0 {
		if u, err := e.PB.SettingFileOp(sess, 4, 0, nil); err != nil || u.Err != 0 {
			return fmt.Errorf("移除旧 /setting/fl23 失败 (err=%d %v)", u.Err, err)
		}
		chk2, err := e.PB.SettingFileOp(sess, 3, 0, nil)
		if err != nil || chk2.Err == 0 {
			return errors.New("旧 /setting/fl23 清理后仍然存在")
		}
	}
	return nil
}

func (e *Engine) cleanLegacyMainProfileToStock(sess usb.CameraSession, preserveNativeEnglish bool, progress func(string)) error {
	before, err := e.MainProf.ReadSectors(sess)
	if err != nil {
		return err
	}
	var closeFeatures []string
	if preserveNativeEnglish {
		for _, f := range e.MainProf.Catalog.Features {
			if f.IsAvailable() && f.ID != "native_english" {
				closeFeatures = append(closeFeatures, f.ID)
			}
		}
	}
	plan, after, err := e.MainProf.InspectSectors(before, "close", closeFeatures, true)
	if err != nil {
		return err
	}
	if !plan.Compatible {
		return errors.New("清理常规功能前检测到未识别扇区守卫差异")
	}
	for _, hit := range plan.CompatGuards {
		if hit.Source != "ext2-superblock-runtime-fields" && hit.Source != legacy.Ext2FreeBlockCompatSource {
			return errors.New("清理常规功能前仍存在未清理的第三方兼容守卫")
		}
	}
	if len(plan.ChangedIndices) == 0 {
		return nil
	}
	if progress != nil {
		progress(fmt.Sprintf("正在将常规固件功能（%d 个扇区 / %d 字节）恢复至纯原厂…", len(plan.ChangedIndices), plan.ChangedBytes))
	}
	res, err := e.MainProf.WriteSectors(sess, before, after)
	if err != nil {
		return err
	}
	if res.Status != 0 {
		return fmt.Errorf("常规固件恢复原厂失败：%s（rolled_back=%v）", res.ErrorText, res.RolledBack)
	}
	readback, err := e.MainProf.ReadSectors(sess)
	if err != nil || !equalSectorSlices(readback, after) {
		return errors.New("常规固件恢复原厂后独立回读不一致")
	}
	return nil
}

// isNonConflictingBaseIssue returns true ONLY for differences that cannot interfere with
// PowerBox Stage-0 13-sector base installation:
//   - /dev/nflasha8 CP partition guards (PowerBox base never opens or writes nflasha8)
//   - non-guard appFw.so target sectors (outside the 13 Stage-0 sectors and all structural guards,
//     such as third-party language unlock patches)
func isNonConflictingBaseIssue(iss legacy.SectorIssue) bool {
	if iss.Device == "/dev/nflasha8" {
		return true
	}
	if iss.Kind == "unknown-field" && iss.Image == "app" {
		return true
	}
	if iss.Role == "target" && iss.Device == "/dev/nflasha15" {
		return true
	}
	return false
}

func equalSectorSlices(a, b [][]byte) bool {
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
