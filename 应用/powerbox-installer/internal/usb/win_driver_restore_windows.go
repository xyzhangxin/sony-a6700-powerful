//go:build windows

package usb

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

const createNoWindow = 0x08000000

var (
	modAdvapi32           = syscall.NewLazyDLL("advapi32.dll")
	procGetTokenInfo      = modAdvapi32.NewProc("GetTokenInformation")
)

func isProcessElevated() bool {
	h, err := syscall.GetCurrentProcess()
	if err != nil {
		return false
	}
	var tok syscall.Token
	if err := syscall.OpenProcessToken(h, syscall.TOKEN_QUERY, &tok); err != nil {
		return false
	}
	defer tok.Close()
	var elev uint32
	var outLen uint32
	r, _, _ := procGetTokenInfo.Call(
		uintptr(tok),
		20, // TokenElevation
		uintptr(unsafe.Pointer(&elev)),
		unsafe.Sizeof(elev),
		uintptr(unsafe.Pointer(&outLen)),
	)
	return r != 0 && elev != 0
}

func windowsINFDir() string {
	sysRoot := os.Getenv("SystemRoot")
	if sysRoot == "" {
		sysRoot = `C:\Windows`
	}
	return filepath.Join(sysRoot, "INF")
}

func pnputilExe() string {
	sysRoot := os.Getenv("SystemRoot")
	if sysRoot == "" {
		sysRoot = `C:\Windows`
	}
	p := filepath.Join(sysRoot, "System32", "pnputil.exe")
	if _, err := os.Stat(p); err == nil {
		return p
	}
	return "pnputil.exe"
}

func findSonyWinUSBINFs(matchFn func([]byte) bool) ([]string, error) {
	infDir := windowsINFDir()
	entries, err := os.ReadDir(infDir)
	if err != nil {
		return nil, err
	}
	var found []string
	for _, ent := range entries {
		if ent.IsDir() {
			continue
		}
		name := ent.Name()
		lower := strings.ToLower(name)
		if !strings.HasPrefix(lower, "oem") || !strings.HasSuffix(lower, ".inf") {
			continue
		}
		raw, rerr := os.ReadFile(filepath.Join(infDir, name))
		if rerr != nil {
			continue
		}
		if matchFn(raw) {
			found = append(found, name)
		}
	}
	sort.Strings(found)
	return found, nil
}

// enumSonyMSCWinUSBInstances returns all present AND non-present (phantom) Sony A6700 MSC
// device instance IDs currently bound to WinUSB/libusb0/libusbk.
func enumSonyMSCWinUSBInstances() ([]string, error) {
	enumPtr, err := syscall.UTF16PtrFromString("USB")
	if err != nil {
		return nil, err
	}
	// DIGCF_ALLCLASSES (0x04) without DIGCF_PRESENT catches unplugged phantom bindings too.
	h, _, callErr := procSetupDiGetClassDevsW.Call(0, uintptr(unsafe.Pointer(enumPtr)), 0, 0x04)
	if h == 0 || h == ^uintptr(0) {
		return nil, fmt.Errorf("SetupAPI 读取 USB 驱动列表失败：%w", callErr)
	}
	defer procSetupDiDestroyList.Call(h)

	var out []string
	for idx := uint32(0); ; idx++ {
		var info spDevInfoData
		info.CbSize = uint32(unsafe.Sizeof(info))
		ok, _, _ := procSetupDiEnumDeviceInfo.Call(h, uintptr(idx), uintptr(unsafe.Pointer(&info)))
		if ok == 0 {
			break
		}
		idBuf := make([]uint16, 512)
		var needed uint32
		ok, _, _ = procSetupDiGetInstanceIDW.Call(h, uintptr(unsafe.Pointer(&info)),
			uintptr(unsafe.Pointer(&idBuf[0])), uintptr(len(idBuf)), uintptr(unsafe.Pointer(&needed)))
		if ok == 0 {
			continue
		}
		instRaw := syscall.UTF16ToString(idBuf)
		inst := strings.ToUpper(instRaw)
		if (!strings.Contains(inst, "VID_054C&PID_0E76") && !strings.Contains(inst, "VID_054C&PID_0E75")) ||
			strings.Contains(inst, "&MI_") {
			continue
		}
		svcBuf := make([]uint16, 256)
		_, _, _ = procSetupDiGetRegistryPropW.Call(h, uintptr(unsafe.Pointer(&info)), 0x04, 0,
			uintptr(unsafe.Pointer(&svcBuf[0])), uintptr(len(svcBuf)*2), uintptr(unsafe.Pointer(&needed)))
		svc := strings.ToLower(strings.TrimSpace(syscall.UTF16ToString(svcBuf)))
		if svc == "winusb" || svc == "libusb0" || svc == "libusbk" {
			out = append(out, instRaw)
		}
	}
	sort.Strings(out)
	return out, nil
}

// enumSonyServiceLibusb0Instances returns all present AND non-present (phantom) Sony A6700
// Service Mode (VID_054C&PID_0336) device instance IDs currently bound to legacy libusb0.
func enumSonyServiceLibusb0Instances() ([]string, error) {
	enumPtr, err := syscall.UTF16PtrFromString("USB")
	if err != nil {
		return nil, err
	}
	h, _, callErr := procSetupDiGetClassDevsW.Call(0, uintptr(unsafe.Pointer(enumPtr)), 0, 0x04)
	if h == 0 || h == ^uintptr(0) {
		return nil, fmt.Errorf("SetupAPI 读取 USB 驱动列表失败：%w", callErr)
	}
	defer procSetupDiDestroyList.Call(h)

	var out []string
	for idx := uint32(0); ; idx++ {
		var info spDevInfoData
		info.CbSize = uint32(unsafe.Sizeof(info))
		ok, _, _ := procSetupDiEnumDeviceInfo.Call(h, uintptr(idx), uintptr(unsafe.Pointer(&info)))
		if ok == 0 {
			break
		}
		idBuf := make([]uint16, 512)
		var needed uint32
		ok, _, _ = procSetupDiGetInstanceIDW.Call(h, uintptr(unsafe.Pointer(&info)),
			uintptr(unsafe.Pointer(&idBuf[0])), uintptr(len(idBuf)), uintptr(unsafe.Pointer(&needed)))
		if ok == 0 {
			continue
		}
		instRaw := syscall.UTF16ToString(idBuf)
		inst := strings.ToUpper(instRaw)
		if !strings.Contains(inst, "VID_054C&PID_0336") || strings.Contains(inst, "&MI_") {
			continue
		}
		svcBuf := make([]uint16, 256)
		_, _, _ = procSetupDiGetRegistryPropW.Call(h, uintptr(unsafe.Pointer(&info)), 0x04, 0,
			uintptr(unsafe.Pointer(&svcBuf[0])), uintptr(len(svcBuf)*2), uintptr(unsafe.Pointer(&needed)))
		svc := strings.ToLower(strings.TrimSpace(syscall.UTF16ToString(svcBuf)))
		if svc == "libusb0" {
			out = append(out, instRaw)
		}
	}
	sort.Strings(out)
	return out, nil
}

// serviceWinUSBNeedsPrep returns true if Sony Service Mode (0x0336) has a legacy libusb0
// binding/INF or does not yet have a WinUSB INF staged in the Windows Driver Store.
func serviceWinUSBNeedsPrep() bool {
	if insts, err := enumSonyServiceLibusb0Instances(); err == nil && len(insts) > 0 {
		return true
	}
	if lib0INFs, err := findSonyWinUSBINFs(MatchSonyServiceLibusb0INF); err == nil && len(lib0INFs) > 0 {
		return true
	}
	if winINFs, err := findSonyWinUSBINFs(MatchSonyServiceWinUSBINF); err == nil && len(winINFs) == 0 {
		return true
	}
	return false
}

func runNoWindow(exe string, args ...string) (string, error) {
	cmd := exec.Command(exe, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: createNoWindow,
	}
	out, err := cmd.CombinedOutput()
	return strings.TrimSpace(string(out)), err
}

func verifiedWDIPath() (string, error) {
	exe, err := os.Executable()
	if err != nil {
		return "", err
	}
	wdi := filepath.Join(filepath.Dir(exe), "driver", "wdi-simple.exe")
	raw, err := os.ReadFile(wdi)
	if err != nil {
		return "", fmt.Errorf("缺少驱动安装助手 driver/wdi-simple.exe：%w", err)
	}
	sum := sha256.Sum256(raw)
	if hex.EncodeToString(sum[:]) != expectedWDISHA256 {
		return "", errors.New("driver/wdi-simple.exe 摘要校验失败，拒绝执行")
	}
	return wdi, nil
}

func runElevatedHelper(mode string, pid uint16) ([]byte, error) {
	exe, err := os.Executable()
	if err != nil {
		return nil, err
	}
	tmpDir, err := os.MkdirTemp("", "pb-win-drv-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(tmpDir)
	outPath := filepath.Join(tmpDir, "result.json")

	args := fmt.Sprintf(`--win-driver-helper %s --win-driver-out "%s"`, mode, outPath)
	if pid != 0 {
		args += fmt.Sprintf(` --win-driver-pid 0x%04x`, pid)
	}

	verb, _ := syscall.UTF16PtrFromString("runas")
	file, _ := syscall.UTF16PtrFromString(exe)
	params, _ := syscall.UTF16PtrFromString(args)
	sei := shellExecuteInfoW{
		CbSize:       uint32(unsafe.Sizeof(shellExecuteInfoW{})),
		FMask:        0x40, // SEE_MASK_NOCLOSEPROCESS
		LpVerb:       verb,
		LpFile:       file,
		LpParameters: params,
		NShow:        0, // SW_HIDE
	}
	ok, _, callErr := procShellExecuteExW.Call(uintptr(unsafe.Pointer(&sei)))
	if ok == 0 {
		return nil, fmt.Errorf("Windows 管理员授权被取消或失败：%w", callErr)
	}
	var exitCode uint32
	if sei.HProcess != 0 {
		defer procCloseHandle.Call(sei.HProcess)
		_, _, _ = procWaitForSingle.Call(sei.HProcess, 180000)
		_, _, _ = procGetExitCodeProc.Call(sei.HProcess, uintptr(unsafe.Pointer(&exitCode)))
	}
	raw, readErr := os.ReadFile(outPath)
	if exitCode != 0 {
		if readErr == nil && len(raw) > 0 {
			var errObj struct {
				Error string `json:"error"`
			}
			if json.Unmarshal(raw, &errObj) == nil && errObj.Error != "" {
				return nil, errors.New(errObj.Error)
			}
		}
		return nil, fmt.Errorf("Windows 驱动操作失败（退出码 %d）", exitCode)
	}
	if readErr != nil {
		return nil, fmt.Errorf("未收到 Windows 驱动助手回执：%w", readErr)
	}
	return raw, nil
}

func prepareDriversElevated(mscPID uint16) error {
	if mscPID != PIDMassA6700 && mscPID != PIDMassAlt {
		return fmt.Errorf("拒绝为非 A6700 MSC 身份（0x%04x）安装驱动", mscPID)
	}
	wdi, err := verifiedWDIPath()
	if err != nil {
		return err
	}
	tmpDir, err := os.MkdirTemp("", "pb-wdi-prep-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(tmpDir)

	// 1. Bind MSC PID to WinUSB if not already ready.
	mscAlreadyReady := false
	if devs, derr := enumSetupAPISony(); derr == nil {
		for _, dev := range devs {
			if dev.ProductID == mscPID && dev.DriverReady {
				mscAlreadyReady = true
				break
			}
		}
	}
	if !mscAlreadyReady {
		mscDest := filepath.Join(tmpDir, "msc")
		_ = os.MkdirAll(mscDest, 0700)
		if out, err := runNoWindow(wdi,
			"--vid", "0x054C",
			"--pid", fmt.Sprintf("0x%04X", mscPID),
			"--type", "0",
			"--name", "Sony A6700 - Storage",
			"--dest", mscDest,
			"--log", "0",
		); err != nil {
			return fmt.Errorf("安装 0x%04X WinUSB 驱动失败：%v (%s)", mscPID, err, out)
		}
	}

	// 2. Remove any 0x0336-exclusive legacy libusb0 INF/device bindings so Windows does not
	// keep selecting libusb-win32 when the camera enters Service Mode (0x0336).
	pnp := pnputilExe()
	if lib0INFs, err := findSonyWinUSBINFs(MatchSonyServiceLibusb0INF); err == nil {
		for _, inf := range lib0INFs {
			_, _ = runNoWindow(pnp, "/delete-driver", inf, "/uninstall", "/force")
		}
	}
	if lib0Insts, err := enumSonyServiceLibusb0Instances(); err == nil {
		for _, instID := range lib0Insts {
			_, _ = runNoWindow(pnp, "/remove-device", instID)
		}
	}

	// 3. Pre-stage 0x0336 Service Mode WinUSB in the same elevation so OpenSession needs no second UAC.
	svcINFs, _ := findSonyWinUSBINFs(MatchSonyServiceWinUSBINF)
	if len(svcINFs) == 0 {
		svcDest := filepath.Join(tmpDir, "svc")
		_ = os.MkdirAll(svcDest, 0700)
		_, _ = runNoWindow(wdi,
			"--vid", "0x054C",
			"--pid", fmt.Sprintf("0x%04X", PIDSenser),
			"--type", "0",
			"--name", "Sony A6700 - Service",
			"--dest", svcDest,
			"--extract",
			"--log", "0",
		)
		infPath := filepath.Join(svcDest, "usb_device.inf")
		if infRaw, rerr := os.ReadFile(infPath); rerr == nil && MatchSonyServiceWinUSBINF(infRaw) {
			_, _ = runNoWindow(pnp, "/add-driver", infPath, "/install")
		}
	}
	return nil
}

func restoreStorageElevated() (DriverRestoreResult, error) {
	res := DriverRestoreResult{Platform: "windows"}
	pnp := pnputilExe()

	infs, err := findSonyWinUSBINFs(MatchSonyMSCWinUSBINF)
	if err != nil {
		return res, fmt.Errorf("扫描 Windows 驱动库失败：%w", err)
	}
	for _, inf := range infs {
		out, derr := runNoWindow(pnp, "/delete-driver", inf, "/uninstall", "/force")
		if derr != nil {
			return res, fmt.Errorf("卸载 WinUSB 驱动包 %s 失败：%v (%s)", inf, derr, out)
		}
		res.RemovedINFs = append(res.RemovedINFs, inf)
	}

	// Clean any remaining present or phantom WinUSB bindings on 0x0E76 / 0x0E75.
	insts, _ := enumSonyMSCWinUSBInstances()
	for _, instID := range insts {
		if _, rerr := runNoWindow(pnp, "/remove-device", instID); rerr == nil {
			res.RemovedDevices = append(res.RemovedDevices, instID)
		}
	}

	if len(res.RemovedINFs) == 0 && len(res.RemovedDevices) == 0 {
		// Check whether a connected A6700 is already on USBSTOR.
		devs, _ := enumSetupAPISony()
		for _, d := range devs {
			if d.IsMSC {
				res.CameraConnected = true
				res.ObservedDriver = d.Driver
				if d.DriverReady {
					return res, fmt.Errorf("检测到 A6700 仍绑定 %s 驱动，但未找到对应的 libwdi OEM 驱动包，请在设备管理器中手动卸载该设备驱动", d.Driver)
				}
			}
		}
		res.AlreadyStock = true
		res.Restored = true
		res.Message = "当前系统已使用 Windows 原生存储驱动，无需恢复。"
		return res, nil
	}

	// Trigger PnP rescan so connected A6700 immediately re-binds inbox USBSTOR.
	_, _ = runNoWindow(pnp, "/scan-devices")

	// Verify Driver Store is clean.
	remainingINFs, _ := findSonyWinUSBINFs(MatchSonyMSCWinUSBINF)
	if len(remainingINFs) > 0 {
		return res, fmt.Errorf("仍检测到残留 WinUSB 驱动包（%s），请拔线重试", strings.Join(remainingINFs, ", "))
	}

	// Poll up to 6s for a connected A6700 to settle onto USBSTOR / UASPSTOR.
	deadline := time.Now().Add(6 * time.Second)
	for {
		devs, _ := enumSetupAPISony()
		var msc *DeviceSummary
		for i := range devs {
			if devs[i].IsMSC {
				msc = &devs[i]
				break
			}
		}
		if msc == nil {
			// Camera unplugged or still re-enumerating; give a brief window on the first 1.5s.
			if time.Now().Add(4500 * time.Millisecond).After(deadline) {
				time.Sleep(300 * time.Millisecond)
				continue
			}
			break
		}
		res.CameraConnected = true
		res.ObservedDriver = msc.Driver
		if !msc.DriverReady && (msc.Driver == "usbstor" || msc.Driver == "uaspstor") {
			res.Restored = true
			res.Message = fmt.Sprintf("已恢复 Windows 原生读卡驱动（%s），现在可正常访问相机 SD 卡。", strings.ToUpper(msc.Driver))
			return res, nil
		}
		if time.Now().After(deadline) {
			break
		}
		time.Sleep(300 * time.Millisecond)
	}

	if res.CameraConnected && res.ObservedDriver != "" && res.ObservedDriver != "usbstor" && res.ObservedDriver != "uaspstor" {
		return res, fmt.Errorf("已移除 WinUSB 驱动包，但相机当前驱动仍为 %s；请拔下 USB 数据线并重新插回即可恢复读卡", res.ObservedDriver)
	}
	res.Restored = true
	res.Message = "已清理 A6700 WinUSB 驱动，下次通过 USB 连接相机将自动使用 Windows 原生读卡驱动（USBSTOR）。"
	return res, nil
}

// RunWindowsDriverHelper executes the strictly allowlisted elevated Windows driver operation
// and writes a JSON receipt to outPath.
func RunWindowsDriverHelper(mode, pidHex, outPath string) error {
	writeErr := func(err error) error {
		if outPath != "" {
			raw, _ := json.Marshal(map[string]any{"ok": false, "error": err.Error()})
			_ = os.WriteFile(outPath, raw, 0600)
		}
		return err
	}
	switch mode {
	case "prepare":
		clean := strings.TrimPrefix(strings.ToLower(strings.TrimSpace(pidHex)), "0x")
		v, err := strconv.ParseUint(clean, 16, 16)
		if err != nil {
			return writeErr(fmt.Errorf("无效的 USB PID：%s", pidHex))
		}
		if err := prepareDriversElevated(uint16(v)); err != nil {
			return writeErr(err)
		}
		if outPath != "" {
			raw, _ := json.Marshal(map[string]any{"ok": true})
			_ = os.WriteFile(outPath, raw, 0600)
		}
		return nil
	case "restore-storage":
		res, err := restoreStorageElevated()
		if err != nil {
			return writeErr(err)
		}
		if outPath != "" {
			raw, _ := json.Marshal(res)
			_ = os.WriteFile(outPath, raw, 0600)
		}
		return nil
	default:
		return writeErr(fmt.Errorf("未知 Windows 驱动操作：%s", mode))
	}
}

func (d *WindowsDriver) RestoreStorageDriver(progress func(string)) (DriverRestoreResult, error) {
	// Fast read-only check before prompting UAC: skip elevation if already clean.
	infs, _ := findSonyWinUSBINFs(MatchSonyMSCWinUSBINF)
	insts, _ := enumSonyMSCWinUSBInstances()
	if len(infs) == 0 && len(insts) == 0 {
		devs, _ := enumSetupAPISony()
		res := DriverRestoreResult{Platform: "windows", AlreadyStock: true, Restored: true}
		for _, dev := range devs {
			if dev.IsMSC {
				res.CameraConnected = true
				res.ObservedDriver = dev.Driver
			}
		}
		res.Message = "当前系统已使用 Windows 原生存储驱动，无需恢复。"
		return res, nil
	}
	if progress != nil {
		progress("正在恢复 Windows 原生读卡驱动（USBSTOR）…")
	}
	if isProcessElevated() {
		return restoreStorageElevated()
	}
	raw, err := runElevatedHelper("restore-storage", 0)
	if err != nil {
		return DriverRestoreResult{Platform: "windows"}, err
	}
	var res DriverRestoreResult
	if err := json.Unmarshal(raw, &res); err != nil {
		return DriverRestoreResult{Platform: "windows"}, err
	}
	return res, nil
}
