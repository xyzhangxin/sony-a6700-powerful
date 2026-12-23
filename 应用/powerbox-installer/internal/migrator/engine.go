package migrator

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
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
	RetentionID          string `json:"retention_id,omitempty"`
	retainedCP           [2]string
	RetainedCPRule       string `json:"retained_cp_rule,omitempty"`
	slot                 confirmedSlot
	RetainedSoundMenu    bool   `json:"retained_sound_menu,omitempty"`
	CompatibilityProfile string `json:"compatibility_profile,omitempty"`

	BundleSHA256          string                    `json:"bundle_sha256"`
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

type ExecuteOptions struct {
	ExpectedIdentity, ExpectedBundle string
	ExpectedRetention                *string
}

type ExecuteResult struct {
	BundleSHA256          string                     `json:"bundle_sha256"`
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
	diagnostics     *Diagnostics
	policy          *compatibility
	ComponentStatus string
	ComponentIssue  string
	Store           *assets.Store
	Driver          usb.HostDriver
	StateDir        string
	MainProf        *legacy.ProfileBundle
	CloseObs        *legacy.CloseObserver
	FL23            *legacy.FL23Bundle
	FTPMig          *legacy.FTPMigrationBundle
	PB              *powerbox.Installer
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
	return engineFromStore(driver, stateDir, store)
}

// The UI starts with one validated adapter set. Refresh is serialized with camera RPCs.
// CLI self-tests always run the embedded baseline, without a network request.
func NewDesktopEngine(driver usb.HostDriver, stateDir string, offline bool) (*Engine, error) {
	if stateDir == "" {
		var err error
		stateDir, err = lock.DefaultStateDir()
		if err != nil {
			return nil, err
		}
	}
	var issue string
	store, status, err := assets.Resolve(stateDir, !offline && autoCheckEnabled(stateDir), &issue, func(store *assets.Store) error {
		_, err := engineFromStore(driver, stateDir, store)
		return err
	})
	if err != nil {
		return nil, err
	}
	eng, err := engineFromStore(driver, stateDir, store)
	if err != nil {
		return nil, err
	}
	eng.ComponentStatus = status
	eng.ComponentIssue = issue
	return eng, nil
}

// Called by the desktop dispatcher only between operations, under its RPC lock.
// Manual refresh works with automatic checks disabled. Old inspection receipts
// are bound to their original bundle and cannot authorize the new adapter set.
func (e *Engine) RefreshComponents() (bool, error) {
	e.ComponentIssue = ""
	store, status, err := assets.Resolve(e.StateDir, true, &e.ComponentIssue, func(s *assets.Store) error {
		_, err := engineFromStore(e.Driver, e.StateDir, s)
		return err
	})
	if err != nil {
		return false, err
	}
	if store.BundleSHA256 == e.Store.BundleSHA256 {
		e.ComponentStatus = status
		return false, nil
	}
	if strings.HasPrefix(status, "内置") || store.Manifest.PowerBox.CoreVersionCode < e.PB.CarrierInfo.CoreVersionCode {
		return false, errors.New("已保留当前组件，拒绝回退")
	}
	candidate, err := engineFromStore(e.Driver, e.StateDir, store)
	if err != nil {
		return false, err
	}
	e.PB, e.Store, e.MainProf, e.CloseObs, e.FL23, e.FTPMig, e.policy = candidate.PB, candidate.Store, candidate.MainProf, candidate.CloseObs, candidate.FL23, candidate.FTPMig, candidate.policy
	e.ComponentStatus = status
	return true, nil
}

func autoCheckEnabled(dir string) bool {
	_, err := os.Stat(filepath.Join(dir, "pba-offline"))
	return os.IsNotExist(err)
}

func (e *Engine) AutoCheckEnabled() bool { return autoCheckEnabled(e.StateDir) }

func (e *Engine) SetAutoCheck(on bool) error {
	if on == e.AutoCheckEnabled() {
		return nil
	}
	path := filepath.Join(e.StateDir, "pba-offline")
	if on {
		return os.Remove(path)
	}
	if err := lock.MakeDirectory(e.StateDir); err != nil {
		return err
	}
	return lock.WriteExclusiveBytes(path, []byte("offline\n"))
}

func engineFromStore(driver usb.HostDriver, stateDir string, store *assets.Store) (*Engine, error) {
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
	raw, err := store.Read("powerbox/compatibility.json")
	if err != nil {
		return nil, err
	}
	policy, err := parseCompatibility(raw, store, fl23, closeObs)
	if err != nil {
		return nil, err
	}
	mainProf.DisableSuperblockCompat = !policy.allows("superblock-runtime")
	mainProf.DisableFreeBlockCompat = !policy.allows("unallocated-blocks")
	return &Engine{
		policy:   policy,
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
		// Hotplug can invalidate a passive OS iterator. Retry enumeration once only.
		time.Sleep(150 * time.Millisecond)
		st, err = e.Driver.CheckAccess()
		if err != nil {
			return st, err
		}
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

func (e *Engine) inspectInsideSession(sess usb.CameraSession, runDir string, progress func(string)) (*InspectResult, error) {
	res := &InspectResult{
		BundleSHA256:      e.Store.BundleSHA256,
		Schema:            "powerbox.migrator.inspect/v1",
		TargetCoreVersion: e.PB.CarrierInfo.CoreVersion,
		TargetChannel:     e.PB.CarrierInfo.Channel,
		ProductName:       sess.ProductName(),
		IdentitySHA256:    sess.IdentitySHA256(),
		MarketURL:         MarketBaseURL,
		RunDirectory:      runDir,
	}
	if e.diagnostics != nil {
		e.diagnostics.Preflight = res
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
	if e.diagnostics != nil {
		c := legacy.Check{Scope: "base", Kind: "observer", State: "observed", Values: map[string]int64{"errno": pbObs.Err}}
		if pbObs.L1Watchdog != nil {
			c.Values["streak"] = int64(pbObs.L1Watchdog.Streak)
		}
		if pbObs.InvalidL1 {
			c.State = "invalid_l1"
		}
		e.diagnostics.Add(c)
	}

	isKnownLegacyCarrier := false
	if settingFile.Err == 0 {
		if spec, ok := e.FL23.KnownCarrierBySHA[settingFile.SHA256]; ok {
			isKnownLegacyCarrier = true
			res.LegacyCarrierRev = spec.Revision
			res.LegacyCarrierFlags = spec.Flags
		}
	}
	route := e.policy.previous(settingFile, e.PB.CarrierInfo.CoreVersionCode)
	knownPrevious := route != ""
	isPowerBoxPresent := !isKnownLegacyCarrier &&
		basePlan.StartupBefore == "enabled" &&
		(knownPrevious || res.CarrierMatchesTarget || pbObs.PowerBoxMenuMounted || pbObs.L1Watchdog != nil || pbObs.BootLogPresent)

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
		if (knownPrevious || res.CarrierMatchesTarget) && e.PB.CarrierInfo.CoreVersionCode >= 10100 && e.PB.CarrierInfo.CoreVersionCode < 10200 && res.TargetCoreVersion == fmt.Sprintf("1.1.%d", e.PB.CarrierInfo.CoreVersionCode%100) {
			slot, probeErr := e.checkedSlots(sess)
			res.slot = slot
			mask := slot.Mask
			res.CoreSlotMask = mask
			switch {
			case res.IdentitySHA256 == "":
				res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
				res.BlockReason = "无法确认相机身份，请重新连接。"
			case probeErr != nil || (mask == 2 && !res.CarrierMatchesTarget && route != "archived"):
				if !bypass && pbObs.PowerBoxMenuMounted && route != "direct" {
					return res, nil // A working wireless installation can still use its market.
				}
				res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
				res.BlockReason = "核心槽位或升级记录未通过校验，已停止 USB 修复。请保留诊断日志。"
			case route == "direct" && mask == 0 && !bypass:
				res.RecommendedAction = "upgrade_1022"
			case knownPrevious || mask == 3:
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
		} else if e.isFTPRepairTarget(hit.Index) {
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
		if !e.policy.isNonConflictingBaseIssue(iss) {
			nonConflictingOnly = false
			break
		}
	}
	if !mainPlan.Compatible && !nonConflictingOnly {
		e.MainProf.Diagnostics.Add(legacy.Check{Scope: "main", Kind: "policy", State: "blocked"})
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
		// A removed base can leave newer PowerBox plugin fields in place.
		// Reuse install without passing any of these fields to legacy migration.
		if v := e.matchPluginProfile(flSectors); v != nil {
			e.FL23.Diagnostics.Add(legacy.Check{Scope: "fl23", Kind: "plugin_profile", State: "compatible", Rule: v.ID})
			res.CompatibilityProfile = v.ID
			res.Mode, res.RecommendedAction = ModeBlocked, "blocked"
			// Preserve only known complete states. Never send these fields to legacy cleanup.
			failures := []string{}
			check := func(ok bool, key, message string) {
				state := "verified"
				if !ok {
					state = "blocked"
					failures = append(failures, message)
				}
				e.FL23.Diagnostics.Add(legacy.Check{Scope: "plugin", Kind: key, State: state, Rule: v.ID})
			}
			check(mainPlan.Compatible, "main", "主功能校验不匹配")
			check(v.allowsMenu(menuState, mainPlan.Features), "sound_menu", "自定义快门声菜单与现有功能组合未通过校验")
			check(basePlan.StartupBefore == "disabled", "startup", "基座启动入口未撤回")
			check(!res.NeedsLegacyFTPFix, "ftp", "存在待处理的旧版 FTP 记录")
			check(!isKnownLegacyCarrier && settingFile.Err == -2, "carrier", "基座文件未确认移除")
			check(!sess.IsUncertain() && res.IdentitySHA256 != "", "identity", "机身身份或会话未确认")
			check(pbObs.Err == 0 && !pbObs.PowerBoxMenuMounted && pbObs.BootLogPresent, "boot", "基座启动记录异常或菜单仍处于挂载状态")
			check(!pbObs.InvalidL1 && (pbObs.L1Watchdog == nil || pbObs.L1Watchdog.CRCValid), "watchdog", "启动保护记录校验失败")
			if len(failures) > 0 {
				res.BlockReason = strings.Join(failures, "，") + "。已停止安装。"
				return res, nil
			}
			res.RetainedSoundMenu = menuState == "enabled"
			if slot, err := e.checkedSlots(sess); err != nil || slot.Mask != 0 {
				res.BlockReason = "核心槽位仍有未核实的升级记录，已保留原状。"
				return res, nil
			}
			if err := e.inspectRetainedCP(sess, v, res); err != nil {
				res.BlockReason = err.Error()
				return res, nil
			}
			res.Mode, res.RecommendedAction, res.BlockReason = ModeStock, "install", ""
			res.CompatNotes = append(res.CompatNotes, "已兼容现有 PowerBox 功能数据")
			return res, nil
		}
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
		if !e.policy.allows("missing-fl23-reader") || sess.IsUncertain() || pbObs.BootLogPresent || pbObs.L1Watchdog != nil || basePlan.StartupBefore != "disabled" || isKnownLegacyCarrier || settingFile.Err == 0 || menuState != "disabled" {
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
			e.MainProf.Diagnostics.Add(legacy.Check{Scope: "main", Kind: "policy", State: "compatible", Rule: "non_conflicting"})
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
				if cc.Rows[i].ID == "native_english" && cc.Rows[i].Status == "blocked" && cc.Rows[i].ReasonCode == "manual_reset_required" && slices.Contains(e.policy.Settings.PreserveLanguages, cc.Rows[i].Current) {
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

func (e *Engine) clearStartupBypass(sess usb.CameraSession, fresh *InspectResult, res *ExecuteResult, progress func(string)) error {
	if wd := fresh.PowerBoxObs.L1Watchdog; wd != nil && wd.Streak >= 2 {
		if progress != nil {
			progress("正在恢复启动保护计数并独立回读…")
		}
		_, current, err := e.PB.InspectL1Watchdog(sess)
		if err != nil || current != *wd {
			return errors.New("启动保护记录已变化，请重新检查。")
		}
		l1, err := e.PB.RecoverL1Watchdog(sess)
		res.L1Recovery = &l1
		_ = lock.AtomicWriteJSON(filepath.Join(res.RunDirectory, "l1-recovery.json"), l1)
		if err != nil {
			return err
		}
	}
	return nil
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
		BundleSHA256:      e.Store.BundleSHA256,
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

	if (opts.ExpectedBundle != "" && opts.ExpectedBundle != e.Store.BundleSHA256) ||
		(opts.ExpectedIdentity != "" && opts.ExpectedIdentity != fresh.IdentitySHA256) {
		if opts.ExpectedBundle != "" && opts.ExpectedBundle != e.Store.BundleSHA256 {
			e.PB.Diagnostics.Add(legacy.Check{Scope: "preflight", Kind: "bundle", State: "changed"})
		}
		if opts.ExpectedIdentity != "" && opts.ExpectedIdentity != fresh.IdentitySHA256 {
			e.PB.Diagnostics.Add(legacy.Check{Scope: "preflight", Kind: "identity", State: "changed"})
		}
		res.Status, res.Error = "BLOCKED", "相机或组件已变化，请重新检测。"
		return res, errors.New(res.Error)
	}
	switch action {
	case "install":
		if fresh.Mode == ModePowerBoxInstalled && fresh.CarrierMatchesTarget {
			res.Status = "ALREADY_INSTALLED"
			res.Verified = true
			res.Message = fmt.Sprintf("相机已是 PowerBox %s 基座，无需重复写入。", e.PB.CarrierInfo.CoreVersion)
			return res, nil
		}
		if opts.ExpectedRetention != nil && *opts.ExpectedRetention != fresh.RetentionID {
			res.Status, res.Error = "BLOCKED", "保留的插件或 CP 参数发生变化，请重新检测。"
			return res, errors.New(res.Error)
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
		if fresh.CompatibilityProfile != "" {
			if err := e.confirmRetainedCP(sess, fresh); err != nil {
				res.Status, res.Error = "UNCERTAIN", err.Error()
				return res, err
			}
		}
		if fresh.RetainedSoundMenu {
			state, _, readErr := e.FL23.InspectMenuUI(sess)
			if readErr != nil || state != "enabled" {
				res.Status, res.Error = "UNCERTAIN", "基座已提交，自定义快门声菜单回读未确认，请保留记录并暂停操作。"
				return res, errors.New(res.Error)
			}
		}
		if fresh.CompatibilityProfile != "" {
			if err := e.clearStartupBypass(sess, fresh, res, progress); err != nil {
				res.Status, res.Error = "UNCERTAIN", err.Error()
				return res, err
			}
		}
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
				res.Error = "机身设置复查未通过，已停止迁移。"
				if err != nil {
					res.Error += err.Error()
				} else {
					for _, row := range recheck.Rows {
						if row.Status != "safe" {
							res.Error += row.Name + "：" + row.Reason
						}
					}
				}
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
			slot, err := e.checkedSlots(sess)
			if err != nil {
				return failRepair(err)
			}
			if slot != fresh.slot {
				return failRepair(errors.New("核心槽位发生变化，已暂停修复。"))
			}
			if slot.Mask == 3 {
				if progress != nil {
					progress("正在保留旧无线核心并核对启动槽位…")
				}
				moved, err := e.PB.SettingFileOp(sess, 9, slot.Code, nil)
				if err != nil {
					return failRepair(err)
				}
				if moved.Err != 0 || moved.Bytes != 2 || moved.SHA256 != slot.Proof {
					return failRepair(errors.New("旧核心记录归档未确认，请重新检查。"))
				}
				after, err := e.checkedSlots(sess)
				slot.Mask = 2
				if err != nil || after != slot {
					return failRepair(errors.New("旧核心归档回读失败，未重置启动保护。"))
				}
				res.CoreSlotArchived = true
				saveResult()
			}
			if err := e.clearStartupBypass(sess, fresh, res, progress); err != nil {
				return failRepair(err)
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
		res.Message = "已撤回基座（13 个常驻扇区与 /setting/fl23）。插件、功能修改及个人素材未清理，不能视为已恢复原厂。"
		return res, nil
	}
	return res, nil
}

func (e *Engine) writeIntent(runDir, action string, fresh *InspectResult) error {
	intent := map[string]any{
		"bundle_sha256":       e.Store.BundleSHA256,
		"schema":              "powerbox.migrator.intent/v1",
		"action":              action,
		"mode_before":         fresh.Mode,
		"carrier_before":      fresh.SettingFile,
		"identity_sha256":     fresh.IdentitySHA256,
		"target_core_version": e.PB.CarrierInfo.CoreVersion,
		"carrier_sha256":      e.PB.CarrierInfo.CarrierSHA256,
		"timestamp_utc":       time.Now().UTC().Format(time.RFC3339),
	}
	if fresh.CompatibilityProfile != "" {
		intent["compatibility_profile"] = fresh.CompatibilityProfile
		intent["retain_sound_menu"] = fresh.RetainedSoundMenu
		intent["retain_cp_rule"] = fresh.RetainedCPRule
		intent["retain_cp_sha256"] = fresh.retainedCP
		intent["l1_before"] = fresh.PowerBoxObs.L1Watchdog
	}
	if action == "repair_upgrade" || action == "recover_l1" {
		intent["core_slot_mask_before"] = fresh.CoreSlotMask
		intent["l1_before"] = fresh.PowerBoxObs.L1Watchdog
		intent["archive_confirmed_slot"] = fresh.CoreSlotMask == 3
		if fresh.slot.Code != 0 {
			intent["confirmed_slot_code"] = fresh.slot.Code
			intent["confirmed_slot_proof"] = fresh.slot.Proof
		}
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
			e.FL23.Diagnostics.Readback("fl23", e.FL23.Recipe.Devices, e.FL23.Recipe.Entries, rb, inert)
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
			e.FL23.Diagnostics.Readback("fl23", e.FL23.Recipe.Devices, e.FL23.Recipe.Entries, rb, after)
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
		e.MainProf.ObserveReadback(readback, after)
		return errors.New("常规固件恢复原厂后独立回读不一致")
	}
	return nil
}

// isNonConflictingBaseIssue returns true ONLY for differences that cannot interfere with
// PowerBox Stage-0 13-sector base installation:
//   - /dev/nflasha8 CP partition guards (PowerBox base never opens or writes nflasha8)
//   - non-guard appFw.so target sectors (outside the 13 Stage-0 sectors and all structural guards,
//     such as third-party language unlock patches)
func (p *compatibility) isNonConflictingBaseIssue(iss legacy.SectorIssue) bool {
	if iss.Device == "/dev/nflasha8" {
		return p.allows("cp-partition")
	}
	if iss.Kind == "unknown-field" && iss.Image == "app" {
		return p.allows("app-field")
	}
	if iss.Role == "target" && iss.Device == "/dev/nflasha15" {
		return p.allows("app-target")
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
