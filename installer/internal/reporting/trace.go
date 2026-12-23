package reporting

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

// Trace lives for one synchronous operation. Only fixed identifiers and
// bounded numeric values are collected. Never persist the original message.
type Trace struct {
	Details migrator.Diagnostics
	start   time.Time
	events  []object
	phase   string
	issue   string
}

func (t *Trace) add(step, phase, status string) {
	if len(t.events) >= 100 {
		return
	}
	t.events = append(t.events, object{"step_id": "pba." + step, "phase": phase, "status": status, "source": "core", "elapsed_ms": min(max(0, time.Since(t.start).Milliseconds()), 604800000)})
}
func (t *Trace) flag(name, phase string, yes bool) {
	value := ".no"
	if yes {
		value = ".yes"
	}
	t.add(name+value, phase, "observed")
}

var usbFailure = regexp.MustCompile(`libusb( bulk read| bulk write| control transfer|_init|)(?: failed:|) -(1[0-2]|[1-9]|99)(?:[^0-9]|$)`)
var macOpenFailure = regexp.MustCompile(`错误码 -(1[0-9]|[1-9])）`)
var revision = regexp.MustCompile(`^(缓存|已验证) ([0-9]{1,20})`)
var updateCode = regexp.MustCompile(`^((index|archive)_http_[1-5][0-9]{2}|timeout|network|storage|signature|incompatible_or_expired|rollback|rules|manifest|digest|length|validation)$`)

func Begin(e *migrator.Engine, start time.Time) *Trace {
	t := &Trace{start: start}
	if m := revision.FindStringSubmatch(e.ComponentStatus); m != nil {
		t.add("components.rev_"+m[2], "environment", "observed")
	} else {
		t.add("components.builtin", "environment", "observed")
	}
	return t
}

// A display string can include OS paths or device names. Only map recognized
// prefixes, keeping the original progress callback unchanged.
var stages = [][3]string{
	{"正在等待 Windows", "driver_ready", "connect"}, {"正在通过管理员", "driver_setup", "connect"},
	{"正在为相机服务", "service_driver", "connect"}, {"正在将相机服务", "service_driver", "connect"},
	{"检测到服务模式", "service_driver", "connect"}, {"正在接管", "capture", "connect"},
	{"首次接管", "permission", "connect"}, {"正在使用本机", "capture", "connect"},
	{"正在打开相机 USB", "open_usb", "connect"}, {"正在等待相机进入", "service_wait", "connect"},
	{"正在进行第二次", "service_auth", "connect"}, {"正在确认相机服务", "service_ready", "connect"},
	{"正在持锁", "fresh_inspect", "inspect"}, {"正在读取相机状态", "read_state", "inspect"},
	{"检测到旧版", "legacy_checks", "preparation"}, {"正在复原机身设置", "reset_setting", "prepare_settings"},
	{"正在撤回", "legacy_remove", "execute"}, {"正在清理", "legacy_clean", "execute"},
	{"正在恢复旧版", "legacy_restore", "execute"}, {"正在独立回读", "legacy_verify", "verify"},
	{"正在原子写入", "carrier_write", "execute"}, {"正在写入 13", "base_write", "execute"},
	{"正在暂停旧启动", "pause_startup", "execute"}, {"正在保留旧无线", "archive_slot", "execute"},
	{"正在恢复启动保护", "startup_guard", "execute"}, {"正在重置启动保护", "startup_guard", "execute"},
	{"正在触发相机", "reboot", "restart"},
}

func (t *Trace) Progress(next func(string)) func(string) {
	return func(msg string) {
		for _, s := range stages {
			if strings.HasPrefix(msg, s[0]) {
				t.add(s[1], s[2], "started")
				t.phase = s[2]
				break
			}
		}
		if next != nil {
			next(msg)
		}
	}
}

// Keep the last passive observation only. No serial, descriptor string,
// driver path, connection token, or other device's identifiers.
func (c *Client) Host(e *migrator.Engine, st usb.AccessCheck, err error, manual bool, start time.Time) {
	state := "waiting"
	switch {
	case err != nil:
		state = "scan_error"
	case st.LockBusy:
		state = "busy"
	case st.MultipleCameras:
		state = "multiple"
	case st.InServiceMode:
		state = "service_mode"
	case st.ReadyToConnect:
		state = "msc"
	}
	flags := []string{"usb." + state}
	if st.BenchPresent {
		flags = append(flags, "usb.bench")
	}
	if err == nil {
		if st.NeedsPrivilege {
			flags = append(flags, "driver.privilege_needed")
		}
		if st.DriverReady {
			flags = append(flags, "driver.ready")
		}
		if st.WinUSBInstalled {
			flags = append(flags, "driver.winusb_installed")
		}
		for _, d := range st.Devices {
			if d.VendorID == usb.SonyVendorID && (d.ProductID == usb.PIDMassA6700 || d.ProductID == usb.PIDMassAlt || d.ProductID == usb.PIDSenser || d.ProductID == usb.PIDSenserAlt) {
				flags = append(flags, fmt.Sprintf("usb.pid_%04x", d.ProductID))
			}
			if len(flags) >= 7 {
				break
			}
		}
	}
	c.mu.Lock()
	c.host = flags
	// An empty port is normal. A persistent polling error gets one report,
	// while a blocked status is recorded only on an explicit connection attempt.
	bad := err != nil || (manual && (state == "busy" || state == "multiple" || state == "service_mode"))
	emit := bad && c.hostFailure != state
	if bad {
		c.hostFailure = state
	} else if c.hostFailure != state {
		c.hostFailure = ""
	}
	c.mu.Unlock()
	if emit {
		t := Begin(e, start)
		t.issue = state
		c.Record("check_host", nil, nil, errors.New("USB 列表"), start, e.PB.CarrierInfo.CoreVersion, e.Store.BundleSHA256, t)
	}
}

func (c *Client) Update(e *migrator.Engine, err error, start time.Time, automatic bool) {
	if err == nil && (e.ComponentIssue == "" || automatic && e.ComponentIssue == "index_http_404") {
		return
	}
	action := "refresh_components"
	if automatic {
		action = "startup_components"
	}
	t := Begin(e, start)
	if updateCode.MatchString(e.ComponentIssue) {
		t.issue = e.ComponentIssue
		err = errors.New("组件更新未完成")
	}
	c.Record(action, nil, nil, err, start, e.PB.CarrierInfo.CoreVersion, e.Store.BundleSHA256, t)
}

func (t *Trace) inspect(r *migrator.InspectResult, closed bool) {
	switch r.Mode {
	case migrator.ModeStock, migrator.ModePowerBoxInstalled, migrator.ModeLegacyPowerful, migrator.ModeBlocked:
		t.add("mode."+string(r.Mode), "inspect", "observed")
	}
	t.flag("identity_available", "inspect", r.IdentitySHA256 != "")
	if closed {
		t.flag("msc_after_exit", "exit", r.NormalMSCObserved)
	}
	if o := r.PowerBoxObs; o != nil {
		t.flag("carrier_target", "inspect", r.CarrierMatchesTarget)
		t.flag("carrier_absent", "inspect", r.SettingFile.Err == -2)
		t.flag("menu", "inspect", o.PowerBoxMenuMounted)
		t.flag("boot_log", "inspect", o.BootLogPresent)
		t.flag("invalid_l1", "inspect", o.InvalidL1)
		if o.L1Watchdog != nil {
			t.flag("startup_bypass", "inspect", o.L1Watchdog.Streak >= 2)
		}
		if r.CoreSlotMask >= 0 && r.CoreSlotMask <= 127 {
			t.add(fmt.Sprintf("slot_mask_%d", r.CoreSlotMask), "inspect", "observed")
		}
		t.flag("plugin_profile", "inspect", r.CompatibilityProfile != "")
	}
	if r.Mode == migrator.ModeLegacyPowerful {
		t.flag("legacy_resident", "inspect", r.HasLegacyResident)
		t.flag("legacy_custom_sound", "inspect", r.HasLegacyCustomSound)
		t.flag("ftp_fix", "inspect", r.NeedsLegacyFTPFix)
		t.flag("preserve_english", "inspect", r.PreserveNativeEnglish)
		t.flag("creative_look_blocked", "prepare_settings", r.APCreativeLookError != "")
	}
	if r.CloseChecks != nil {
		t.flag("camera_idle", "prepare_settings", r.CloseChecks.CameraIdle)
		for _, row := range r.CloseChecks.Rows {
			switch row.ID {
			case "ftp", "sound", "exposure", "cine_ei", "shutter", "native_english":
			default:
				continue
			}
			switch row.Status {
			case "safe", "needs-reset", "blocked", "unknown":
				t.add("setting."+row.ID+"."+row.Status, "prepare_settings", "observed")
			}
			switch row.ReasonCode {
			case "camera_not_idle", "unverified", "recall_active", "saved_mismatch", "ftp_busy", "ftp_release_unknown", "active_setting", "manual_reset_required", "preserve_silent_audio", "silent_audio_extended":
				t.add("setting."+row.ID+"."+row.ReasonCode, "prepare_settings", "observed")
			}
		}
	}
}

func (t *Trace) execution(r *migrator.ExecuteResult) {
	t.flag("write_attempted", "execute", r.WriteAttempted)
	t.flag("verified", "verify", r.Verified)
	t.flag("restart_required", "restart", r.RestartRequired)
	if r.RestartRequired {
		t.flag("reboot_armed", "restart", r.ColdRebootTriggered)
	}
	t.flag("exit_warning", "exit", r.CleanupWarning != "")
	t.flag("msc_after_exit", "exit", r.NormalMSCObserved)
	t.flag("driver_warning", "exit", r.DriverRestoreWarning != "")
	if r.StorageDriverRestored {
		t.add("driver.restored", "exit", "passed")
	}
	if r.L1Recovery != nil && r.L1Recovery.RollbackAttempted {
		t.flag("rollback_verified", "verify", r.L1Recovery.RollbackVerified)
	}
}
