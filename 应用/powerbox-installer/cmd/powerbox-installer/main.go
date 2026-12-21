package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"sync"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

const AppVersion = "1.0.7"

var (
	rpcMu     sync.Mutex
	globalEng *migrator.Engine
)

func main() {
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

	eng, err := migrator.NewEngine(driver, *stateDir)
	if err != nil {
		fmt.Fprintf(os.Stderr, "初始化 PowerBox 助手失败：%v\n", err)
		os.Exit(1)
	}
	globalEng = eng

	if *cliAction != "" {
		os.Exit(runCLI(eng, *cliAction))
	}
	if err := runGUI(eng); err != nil {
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
	case "app_info":
		return map[string]any{
			"app_version":       AppVersion,
			"core_version":      eng.PB.CarrierInfo.CoreVersion,
			"core_version_code": eng.PB.CarrierInfo.CoreVersionCode,
			"channel":           eng.PB.CarrierInfo.Channel,
			"carrier_sha256":    eng.PB.CarrierInfo.CarrierSHA256,
			"platform":          runtime.GOOS,
			"arch":              runtime.GOARCH,
		}, nil
	case "check_host":
		return eng.CheckHost()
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
	case "inspect":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		return eng.Inspect(progress)
	case "execute":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		var p struct {
			Action           string `json:"action"`
			ExpectedIdentity string `json:"expected_identity"`
		}
		if err := json.Unmarshal(rawParams, &p); err != nil {
			return nil, err
		}
		if p.Action != "install" && p.Action != "migrate" && p.Action != "upgrade_1022" && p.Action != "repair_upgrade" && p.Action != "recover_l1" {
			return nil, errors.New("PowerBox 助手仅支持新装、迁移、1.0.22 升级和 L1 启动保护恢复")
		}
		return eng.Execute(p.Action, migrator.ExecuteOptions{ExpectedIdentity: p.ExpectedIdentity}, progress)
	case "restore_storage_driver":
		if !rpcMu.TryLock() {
			return nil, errors.New("另一项操作正在进行中，请稍候")
		}
		defer rpcMu.Unlock()
		return eng.RestoreStorageDriver(progress)
	default:
		return nil, fmt.Errorf("未知方法：%s", method)
	}
}

func openExternalURL(target string) error {
	switch runtime.GOOS {
	case "darwin":
		return exec.Command("/usr/bin/open", target).Start()
	case "windows":
		return exec.Command("rundll32", "url.dll,FileProtocolHandler", target).Start()
	default:
		return exec.Command("xdg-open", target).Start()
	}
}
