//go:build !pba_debug

package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"runtime"
	"strings"
	"sync"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/reporting"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/web"
)

const AppVersion = "1.1.0"

var (
	rpcMu       sync.Mutex
	reports     *reporting.Client
	offlineMode bool
)

func main() {
	offline := flag.Bool("offline", false, "Skip the desktop component update check")
	cliAction := flag.String("cli", "", "Run headless action: self-test | check-host | inspect | install | migrate | repair_upgrade | recover_l1 | update_carrier | reset_core_slots | uninstall | restore-storage-driver")
	stateDir := flag.String("state-dir", "", "Override local lock/journal state directory")
	winDrvHelper := flag.String("win-driver-helper", "", "Internal elevated Windows driver helper mode")
	winDrvPID := flag.String("win-driver-pid", "", "Internal Windows driver helper USB PID")
	winDrvOut := flag.String("win-driver-out", "", "Internal Windows driver helper output path")
	flag.Parse()

	if *winDrvHelper != "" {
		if err := usb.RunWindowsDriverHelper(*winDrvHelper, *winDrvPID, *winDrvOut); err != nil {
			fmt.Fprintf(os.Stderr, "%v\n", err)
			os.Exit(1)
		}
		os.Exit(0)
	}

	driver := usb.NewHostDriver()
	defer driver.Shutdown()

	startup := time.Now()
	var eng *migrator.Engine
	var err error
	if *cliAction == "" {
		eng, err = migrator.NewDesktopEngine(driver, *stateDir, *offline)
	} else {
		eng, err = migrator.NewEngine(driver, *stateDir)
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "初始化 PowerBox 助手失败：%v\n", err)
		os.Exit(1)
	}

	if *cliAction != "" {
		os.Exit(runCLI(eng, *cliAction))
	}
	offlineMode = *offline
	reports = reporting.New(eng.StateDir, AppVersion, offlineMode)
	reports.Update(eng, nil, startup, true)
	ui := desktopWindow{title: "PowerBox 助手", html: web.BundledHTML(), width: 640, height: 560,
		shutdown: func() { driver.Shutdown() },
		handle: func(method string, params json.RawMessage, progress func(string)) (any, error) {
			return HandleRPC(eng, method, params, progress)
		},
	}
	if err := runGUI(ui); err != nil {
		fmt.Fprintf(os.Stderr, "启动界面失败：%v\n", err)
		os.Exit(1)
	}
}

func runCLI(eng *migrator.Engine, action string) int {
	progress := func(msg string) {
		fmt.Fprintf(os.Stderr, "[powerbox-installer] %s\n", msg)
	}
	switch action {
	case "self-test":
		out := map[string]any{
			"schema":              "powerbox.installer.self-test/v1",
			"status":              "PASS",
			"camera_access":       false,
			"hardware_verified":   false,
			"app_version":         AppVersion,
			"bundle_sha256":       eng.Store.BundleSHA256,
			"file_count":          eng.Store.Manifest.FileCount,
			"raw_total_bytes":     eng.Store.Manifest.RawTotalBytes,
			"core_version":        eng.PB.CarrierInfo.CoreVersion,
			"core_version_code":   eng.PB.CarrierInfo.CoreVersionCode,
			"carrier_sha256":      eng.PB.CarrierInfo.CarrierSHA256,
			"carrier_bytes":       eng.PB.CarrierInfo.CarrierBytes,
			"main_profile_sha256": eng.MainProf.ProfileSHA256,
			"fl23_profile_sha256": eng.FL23.Recipe.ProfileSHA256,
			"menu_ui_parts":       len(eng.FL23.MenuUIParts),
		}
		enc, _ := json.MarshalIndent(out, "", "  ")
		fmt.Println(string(enc))
		return 0
	case "check-host":
		res, err := eng.CheckHost()
		if err != nil {
			fmt.Fprintf(os.Stderr, "error: %v\n", err)
			return 2
		}
		enc, _ := json.MarshalIndent(res, "", "  ")
		fmt.Println(string(enc))
		return 0
	case "inspect":
		res, err := eng.Inspect(progress)
		if err != nil {
			fmt.Fprintf(os.Stderr, "error: %v\n", err)
			return 2
		}
		enc, _ := json.MarshalIndent(res, "", "  ")
		fmt.Println(string(enc))
		return 0
	case "install", "migrate", "repair_upgrade", "recover_l1", "update_carrier", "reset_core_slots", "uninstall":
		opts := migrator.ExecuteOptions{}
		if action == "recover_l1" || action == "repair_upgrade" {
			ins, err := eng.Inspect(progress)
			if err != nil || ins.IdentitySHA256 == "" || ins.RecommendedAction != action {
				fmt.Fprintln(os.Stderr, "相机状态不符合该修复操作，请重新检查。", err)
				return 2
			}
			opts.ExpectedIdentity = ins.IdentitySHA256
			opts.ExpectedBundle = ins.BundleSHA256
		}
		res, err := eng.Execute(action, opts, progress)
		if res != nil {
			enc, _ := json.MarshalIndent(res, "", "  ")
			fmt.Println(string(enc))
		}
		if err != nil {
			fmt.Fprintf(os.Stderr, "error: %v\n", err)
			return 2
		}
		return 0
	case "restore-storage-driver":
		res, err := eng.RestoreStorageDriver(progress)
		enc, _ := json.MarshalIndent(res, "", "  ")
		fmt.Println(string(enc))
		if err != nil {
			fmt.Fprintf(os.Stderr, "error: %v\n", err)
			return 2
		}
		return 0
	default:
		fmt.Fprintf(os.Stderr, "未知 CLI 操作：%s\n", action)
		return 2
	}
}

// HandleRPC dispatches strictly allowlisted UI commands to the single Go core.
func HandleRPC(eng *migrator.Engine, method string, rawParams json.RawMessage, progress func(string)) (any, error) {
	switch method {
	case "privacy", "preferences", "submit_report", "page_view", "feedback":
		if reports == nil {
			return nil, errors.New("诊断服务未初始化")
		}
		switch method {
		case "preferences":
			var settings reporting.Settings
			if json.Unmarshal(rawParams, &settings) != nil {
				return nil, errors.New("无效的诊断设置")
			}
			if err := reports.Configure(settings); err != nil {
				return nil, err
			}
		case "feedback":
			var f reporting.Form
			if json.Unmarshal(rawParams, &f) != nil {
				return nil, errors.New("无法读取反馈表单")
			}
			rpcMu.Lock()
			version := eng.PB.CarrierInfo.CoreVersion
			rpcMu.Unlock()
			id, err := reports.Feedback(f, version)
			if err != nil {
				return nil, err
			}
			return map[string]string{"receipt": id}, nil
		case "submit_report":
			var body struct{ ID string }
			if json.Unmarshal(rawParams, &body) != nil || body.ID == "" {
				return nil, errors.New("请先预览本次报告")
			}
			if _, err := reports.Upload(body.ID, false); err != nil {
				return nil, err
			}
		case "page_view":
			var body struct{ Page string }
			if json.Unmarshal(rawParams, &body) == nil {
				reports.Page(body.Page)
			}
			return true, nil
		}
		return reports.Info(), nil
	case "refresh_components":
		if !rpcMu.TryLock() {
			return nil, errors.New("当前操作结束后才能更换组件")
		}
		defer rpcMu.Unlock()
		if offlineMode {
			return nil, errors.New("当前为离线模式")
		}
		start := time.Now()
		changed, err := eng.RefreshComponents()
		if reports != nil {
			reports.Update(eng, err, start, false)
		}
		if err != nil {
			return nil, err
		}
		return map[string]any{"changed": changed, "status": eng.ComponentStatus, "issue": eng.ComponentIssue}, nil
	case "set_auto_check":
		if !rpcMu.TryLock() {
			return nil, errors.New("正在操作，请稍后重试")
		}
		defer rpcMu.Unlock()
		var p struct {
			Enabled *bool `json:"enabled"`
		}
		if json.Unmarshal(rawParams, &p) != nil || p.Enabled == nil {
			return nil, errors.New("未指定更新偏好")
		}
		if err := eng.SetAutoCheck(*p.Enabled); err != nil {
			return nil, err
		}
		return map[string]bool{"enabled": eng.AutoCheckEnabled()}, nil
	case "app_info":
		rpcMu.Lock()
		defer rpcMu.Unlock()
		return map[string]any{
			"component_status":  eng.ComponentStatus,
			"component_issue":   eng.ComponentIssue,
			"auto_check":        eng.AutoCheckEnabled(),
			"app_version":       AppVersion,
			"core_version":      eng.PB.CarrierInfo.CoreVersion,
			"core_version_code": eng.PB.CarrierInfo.CoreVersionCode,
			"channel":           eng.PB.CarrierInfo.Channel,
			"carrier_sha256":    eng.PB.CarrierInfo.CarrierSHA256,
			"platform":          runtime.GOOS,
			"arch":              runtime.GOARCH,
		}, nil
	case "check_host":
		if !rpcMu.TryLock() {
			return nil, errors.New("正在操作")
		}
		defer rpcMu.Unlock()
		var p struct {
			Manual bool `json:"manual"`
		}
		_ = json.Unmarshal(rawParams, &p)
		start := time.Now()
		st, err := eng.CheckHost()
		if reports != nil {
			reports.Host(eng, st, err, p.Manual, start)
		}
		return st, err
	case "open_url":
		var p struct {
			URL string `json:"url"`
		}
		if err := json.Unmarshal(rawParams, &p); err != nil {
			return nil, err
		}
		if !strings.HasPrefix(p.URL, "https://pb.susukele.com/") && p.URL != "https://pb.susukele.com" {
			return nil, errors.New("仅允许打开官方 PowerBox 网页市场（https://pb.susukele.com）")
		}
		return map[string]any{"opened": true, "url": p.URL}, openExternalURL(p.URL)
	case "journal":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		start := time.Now()
		err := lock.LocalReview(eng.StateDir)
		var prior *lock.Pending
		if errors.As(err, &prior) {
			if reports != nil {
				reports.Record("journal", nil, nil, err, start, eng.PB.CarrierInfo.CoreVersion, eng.Store.BundleSHA256, reporting.Begin(eng, start))
			}
			return map[string]any{"pending": true, "message": prior.Error()}, nil
		}
		if err != nil {
			return nil, err
		}
		return map[string]any{"pending": false, "message": "本机未发现未完成的写入记录。未连接或检查相机。"}, nil
	case "inspect":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		start := time.Now()
		trace := reporting.Begin(eng, start)
		progress = trace.Progress(progress)
		result, err := eng.WithDiagnostics(&trace.Details).Inspect(progress)
		if reports != nil {
			reports.Record("inspect", result, nil, err, start, eng.PB.CarrierInfo.CoreVersion, eng.Store.BundleSHA256, trace)
		}
		return result, err
	case "execute":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		var p struct {
			Action            string `json:"action"`
			ExpectedIdentity  string `json:"expected_identity"`
			ExpectedBundle    string `json:"expected_bundle"`
			ExpectedRetention string `json:"expected_retention"`
		}
		if err := json.Unmarshal(rawParams, &p); err != nil {
			return nil, err
		}
		if p.Action != "install" && p.Action != "migrate" && p.Action != "upgrade_1022" && p.Action != "repair_upgrade" && p.Action != "recover_l1" {
			return nil, errors.New("PowerBox 助手仅支持新装、迁移、1.0.22 升级和 L1 启动保护恢复")
		}
		if p.ExpectedBundle != eng.Store.BundleSHA256 {
			return nil, errors.New("适配集已更新，请重新检测")
		}
		start := time.Now()
		trace := reporting.Begin(eng, start)
		progress = trace.Progress(progress)
		result, err := eng.WithDiagnostics(&trace.Details).Execute(p.Action, migrator.ExecuteOptions{ExpectedIdentity: p.ExpectedIdentity, ExpectedBundle: p.ExpectedBundle, ExpectedRetention: &p.ExpectedRetention}, progress)
		if reports != nil {
			reports.Record(p.Action, nil, result, err, start, eng.PB.CarrierInfo.CoreVersion, eng.Store.BundleSHA256, trace)
		}
		return result, err
	case "restore_storage_driver":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		start := time.Now()
		trace := reporting.Begin(eng, start)
		progress = trace.Progress(progress)
		result, err := eng.RestoreStorageDriver(progress)
		if reports != nil {
			reports.Record("restore_storage_driver", nil, nil, err, start, eng.PB.CarrierInfo.CoreVersion, eng.Store.BundleSHA256, trace)
		}
		return result, err
	default:
		return nil, fmt.Errorf("未知方法：%s", method)
	}
}
