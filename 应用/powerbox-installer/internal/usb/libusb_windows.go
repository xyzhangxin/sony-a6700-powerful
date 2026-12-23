//go:build windows

package usb

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

const expectedWDISHA256 = "27b6d9847d874674b7c412af124acf64b0b1efa397e3bbea8eab9950a6a08ee0"

var (
	modSetupAPI                 = syscall.NewLazyDLL("setupapi.dll")
	procSetupDiGetClassDevsW    = modSetupAPI.NewProc("SetupDiGetClassDevsW")
	procSetupDiDestroyList      = modSetupAPI.NewProc("SetupDiDestroyDeviceInfoList")
	procSetupDiEnumDeviceInfo   = modSetupAPI.NewProc("SetupDiEnumDeviceInfo")
	procSetupDiGetInstanceIDW   = modSetupAPI.NewProc("SetupDiGetDeviceInstanceIdW")
	procSetupDiGetRegistryPropW = modSetupAPI.NewProc("SetupDiGetDeviceRegistryPropertyW")

	modShell32          = syscall.NewLazyDLL("shell32.dll")
	procShellExecuteExW = modShell32.NewProc("ShellExecuteExW")

	modKernel32Win      = syscall.NewLazyDLL("kernel32.dll")
	procWaitForSingle   = modKernel32Win.NewProc("WaitForSingleObject")
	procGetExitCodeProc = modKernel32Win.NewProc("GetExitCodeProcess")
	procCloseHandle     = modKernel32Win.NewProc("CloseHandle")
)

type guid struct {
	Data1 uint32
	Data2 uint16
	Data3 uint16
	Data4 [8]byte
}

type spDevInfoData struct {
	CbSize    uint32
	ClassGuid guid
	DevInst   uint32
	Reserved  uintptr
}

type shellExecuteInfoW struct {
	CbSize       uint32
	FMask        uint32
	Hwnd         uintptr
	LpVerb       *uint16
	LpFile       *uint16
	LpParameters *uint16
	LpDirectory  *uint16
	NShow        int32
	HInstApp     uintptr
	LpIDList     uintptr
	LpClass      *uint16
	HkeyClass    uintptr
	DwHotKey     uint32
	HIcon        uintptr
	HProcess     uintptr
}

type winUSBDeviceDescriptor struct {
	BLength            uint8
	BDescriptorType    uint8
	BcdUSB             uint16
	BDeviceClass       uint8
	BDeviceSubClass    uint8
	BDeviceProtocol    uint8
	BMaxPacketSize0    uint8
	IdVendor           uint16
	IdProduct          uint16
	BcdDevice          uint16
	IManufacturer      uint8
	IProduct           uint8
	ISerialNumber      uint8
	BNumConfigurations uint8
}

type winUSBEndpointDescriptor struct {
	BLength          uint8
	BDescriptorType  uint8
	BEndpointAddress uint8
	BmAttributes     uint8
	WMaxPacketSize   uint16
	BInterval        uint8
	BRefresh         uint8
	BSynchAddress    uint8
	Extra            uintptr
	ExtraLength      int32
}

type winUSBInterfaceDescriptor struct {
	BLength            uint8
	BDescriptorType    uint8
	BInterfaceNumber   uint8
	BAlternateSetting  uint8
	BNumEndpoints      uint8
	BInterfaceClass    uint8
	BInterfaceSubClass uint8
	BInterfaceProtocol uint8
	IInterface         uint8
	Endpoint           *winUSBEndpointDescriptor
	Extra              uintptr
	ExtraLength        int32
}

type winUSBInterface struct {
	Altsetting    *winUSBInterfaceDescriptor
	NumAltsetting int32
}

type winUSBConfigDescriptor struct {
	BLength             uint8
	BDescriptorType     uint8
	WTotalLength        uint16
	BNumInterfaces      uint8
	BConfigurationValue uint8
	IConfiguration      uint8
	BmAttributes        uint8
	MaxPower            uint8
	Interface           *winUSBInterface
	Extra               uintptr
	ExtraLength         int32
}

type libusbWinAPI struct {
	dll             *syscall.LazyDLL
	init            *syscall.LazyProc
	exit            *syscall.LazyProc
	getDeviceList   *syscall.LazyProc
	freeDeviceList  *syscall.LazyProc
	getDevDesc      *syscall.LazyProc
	getActiveConfig *syscall.LazyProc
	freeConfig      *syscall.LazyProc
	open            *syscall.LazyProc
	close           *syscall.LazyProc
	claimInterface  *syscall.LazyProc
	releaseIface    *syscall.LazyProc
	controlTransfer *syscall.LazyProc
	bulkTransfer    *syscall.LazyProc
	getStringASCII  *syscall.LazyProc
}

func loadLibusbWin() (*libusbWinAPI, error) {
	exe, _ := os.Executable()
	exeDir := filepath.Dir(exe)
	candidates := []string{
		filepath.Join(exeDir, "libusb-1.0.dll"),
		filepath.Join(exeDir, "driver", "libusb-1.0.dll"),
		"libusb-1.0.dll",
	}
	var dllPath string
	for _, p := range candidates {
		if p == "libusb-1.0.dll" {
			dllPath = p
			break
		}
		if _, err := os.Stat(p); err == nil {
			dllPath = p
			break
		}
	}
	dll := syscall.NewLazyDLL(dllPath)
	if err := dll.Load(); err != nil {
		return nil, fmt.Errorf("无法加载 libusb-1.0.dll：%w", err)
	}
	return &libusbWinAPI{
		dll:             dll,
		init:            dll.NewProc("libusb_init"),
		exit:            dll.NewProc("libusb_exit"),
		getDeviceList:   dll.NewProc("libusb_get_device_list"),
		freeDeviceList:  dll.NewProc("libusb_free_device_list"),
		getDevDesc:      dll.NewProc("libusb_get_device_descriptor"),
		getActiveConfig: dll.NewProc("libusb_get_active_config_descriptor"),
		freeConfig:      dll.NewProc("libusb_free_config_descriptor"),
		open:            dll.NewProc("libusb_open"),
		close:           dll.NewProc("libusb_close"),
		claimInterface:  dll.NewProc("libusb_claim_interface"),
		releaseIface:    dll.NewProc("libusb_release_interface"),
		controlTransfer: dll.NewProc("libusb_control_transfer"),
		bulkTransfer:    dll.NewProc("libusb_bulk_transfer"),
		getStringASCII:  dll.NewProc("libusb_get_string_descriptor_ascii"),
	}, nil
}

type winEndpoint struct {
	api         *libusbWinAPI
	ctx         uintptr
	handle      uintptr
	pid         uint16
	iface       int
	ifaceClass  uint8
	epIn        uint8
	epOut       uint8
	productName string
	serial      string
}

func (e *winEndpoint) ProductID() uint16     { return e.pid }
func (e *winEndpoint) InterfaceClass() uint8 { return e.ifaceClass }

func (e *winEndpoint) ControlOut(req ControlRequest, timeoutMs int) error {
	r, _, _ := e.api.controlTransfer.Call(
		e.handle,
		uintptr(req.RequestType),
		uintptr(req.Request),
		uintptr(req.Value),
		uintptr(req.Index),
		0,
		0,
		uintptr(timeoutMs),
	)
	if int32(r) < 0 {
		return fmt.Errorf("libusb control transfer failed: %d", int32(r))
	}
	return nil
}

func (e *winEndpoint) BulkWrite(data []byte, timeoutMs int) (int, error) {
	var ptr uintptr
	if len(data) > 0 {
		ptr = uintptr(unsafe.Pointer(&data[0]))
	}
	var transferred int32
	r, _, _ := e.api.bulkTransfer.Call(
		e.handle,
		uintptr(e.epOut),
		ptr,
		uintptr(len(data)),
		uintptr(unsafe.Pointer(&transferred)),
		uintptr(timeoutMs),
	)
	if int32(r) != 0 {
		return int(transferred), fmt.Errorf("libusb bulk write failed: %d", int32(r))
	}
	return int(transferred), nil
}

func (e *winEndpoint) BulkRead(maxLen int, timeoutMs int) ([]byte, error) {
	buf := make([]byte, maxLen)
	var ptr uintptr
	if len(buf) > 0 {
		ptr = uintptr(unsafe.Pointer(&buf[0]))
	}
	var transferred int32
	r, _, _ := e.api.bulkTransfer.Call(
		e.handle,
		uintptr(e.epIn),
		ptr,
		uintptr(maxLen),
		uintptr(unsafe.Pointer(&transferred)),
		uintptr(timeoutMs),
	)
	if int32(r) != 0 {
		return nil, fmt.Errorf("libusb bulk read failed: %d", int32(r))
	}
	return buf[:int(transferred)], nil
}

func (e *winEndpoint) Close() error {
	if e.handle != 0 {
		_, _, _ = e.api.releaseIface.Call(e.handle, uintptr(e.iface))
		_, _, _ = e.api.close.Call(e.handle)
		e.handle = 0
	}
	if e.ctx != 0 {
		_, _, _ = e.api.exit.Call(e.ctx)
		e.ctx = 0
	}
	return nil
}

func enumSetupAPISony() ([]DeviceSummary, error) {
	enumPtr, err := syscall.UTF16PtrFromString("USB")
	if err != nil {
		return nil, err
	}
	h, _, callErr := procSetupDiGetClassDevsW.Call(0, uintptr(unsafe.Pointer(enumPtr)), 0, 0x06) // DIGCF_PRESENT|DIGCF_ALLCLASSES
	if h == 0 || h == ^uintptr(0) {
		return nil, fmt.Errorf("SetupAPI 读取 USB 驱动列表失败：%w", callErr)
	}
	defer procSetupDiDestroyList.Call(h)

	var out []DeviceSummary
	for idx := uint32(0); ; idx++ {
		var info spDevInfoData
		info.CbSize = uint32(unsafe.Sizeof(info))
		ok, _, enumErr := procSetupDiEnumDeviceInfo.Call(h, uintptr(idx), uintptr(unsafe.Pointer(&info)))
		if ok == 0 {
			if enumErr != syscall.Errno(259) { // ERROR_NO_MORE_ITEMS is the only complete snapshot.
				return nil, fmt.Errorf("读取 USB 设备列表中断：%w", enumErr)
			}
			break
		}
		idBuf := make([]uint16, 512)
		var needed uint32
		ok, _, idErr := procSetupDiGetInstanceIDW.Call(h, uintptr(unsafe.Pointer(&info)),
			uintptr(unsafe.Pointer(&idBuf[0])), uintptr(len(idBuf)), uintptr(unsafe.Pointer(&needed)))
		if ok == 0 {
			return nil, fmt.Errorf("读取 USB 设备列表时设备变化：%w", idErr)
		}
		inst := strings.ToUpper(syscall.UTF16ToString(idBuf))
		if !strings.Contains(inst, "VID_054C&PID_") || strings.Contains(inst, "&MI_") {
			continue
		}
		parts := strings.SplitN(inst, "PID_", 2)
		if len(parts) < 2 || len(parts[1]) < 4 {
			continue
		}
		pidVal, err := strconv.ParseUint(parts[1][:4], 16, 16)
		if err != nil {
			continue
		}
		pid := uint16(pidVal)
		if InzoneBudsPIDs[pid] {
			continue
		}
		svcBuf := make([]uint16, 256)
		_, _, _ = procSetupDiGetRegistryPropW.Call(h, uintptr(unsafe.Pointer(&info)), 0x04, 0,
			uintptr(unsafe.Pointer(&svcBuf[0])), uintptr(len(svcBuf)*2), uintptr(unsafe.Pointer(&needed)))
		svc := strings.ToLower(strings.TrimSpace(syscall.UTF16ToString(svcBuf)))
		driverReady := IsAcceptableWindowsDriver(svc)
		out = append(out, DeviceSummary{
			VendorID:    SonyVendorID,
			ProductID:   pid,
			IsMSC:       pid == PIDMassA6700 || pid == PIDMassAlt,
			IsService:   pid == PIDSenser || pid == PIDSenserAlt,
			Driver:      svc,
			DriverReady: driverReady,
		})
	}
	return out, nil
}

func runWDIHelper(pid uint16, name string) error {
	exe, _ := os.Executable()
	wdi := filepath.Join(filepath.Dir(exe), "driver", "wdi-simple.exe")
	raw, err := os.ReadFile(wdi)
	if err != nil {
		return fmt.Errorf("缺少驱动安装助手 driver/wdi-simple.exe：%w", err)
	}
	sum := sha256.Sum256(raw)
	if hex.EncodeToString(sum[:]) != expectedWDISHA256 {
		return errors.New("driver/wdi-simple.exe 摘要校验失败，拒绝执行")
	}
	verb, _ := syscall.UTF16PtrFromString("runas")
	file, _ := syscall.UTF16PtrFromString(wdi)
	params, _ := syscall.UTF16PtrFromString(fmt.Sprintf(`--vid 0x054c --pid 0x%04x --name "%s" --type 0`, pid, name))
	sei := shellExecuteInfoW{
		CbSize:       uint32(unsafe.Sizeof(shellExecuteInfoW{})),
		FMask:        0x40, // SEE_MASK_NOCLOSEPROCESS
		LpVerb:       verb,
		LpFile:       file,
		LpParameters: params,
		NShow:        0,
	}
	ok, _, err := procShellExecuteExW.Call(uintptr(unsafe.Pointer(&sei)))
	if ok == 0 {
		return fmt.Errorf("Windows 管理员授权被取消或失败：%w", err)
	}
	if sei.HProcess != 0 {
		defer procCloseHandle.Call(sei.HProcess)
		_, _, _ = procWaitForSingle.Call(sei.HProcess, 120000)
		var exitCode uint32
		_, _, _ = procGetExitCodeProc.Call(sei.HProcess, uintptr(unsafe.Pointer(&exitCode)))
		if exitCode != 0 {
			return fmt.Errorf("WinUSB 驱动准备失败（退出码 %d）", exitCode)
		}
	}
	return nil
}

type WindowsDriver struct {
	mu  sync.Mutex
	api *libusbWinAPI
}

func NewHostDriver() HostDriver {
	return &WindowsDriver{}
}

func (d *WindowsDriver) ensureAPI() (*libusbWinAPI, error) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if d.api != nil {
		return d.api, nil
	}
	api, err := loadLibusbWin()
	if err != nil {
		return nil, err
	}
	d.api = api
	return api, nil
}

func (d *WindowsDriver) CheckAccess() (AccessCheck, error) {
	res := AccessCheck{Platform: "windows"}
	devs, err := enumSetupAPISony()
	if err != nil {
		return res, err
	}
	res.Devices = devs
	mscCount := 0
	mscDriverReady := false
	for _, dev := range devs {
		if dev.IsMSC {
			mscCount++
			mscDriverReady = dev.DriverReady
		}
		if dev.IsService {
			res.InServiceMode = true
		}
	}
	res.CameraDetected = mscCount > 0 || res.InServiceMode
	res.MultipleCameras = mscCount > 1
	svcLib0Insts, _ := enumSonyServiceLibusb0Instances()
	svcLib0INFs, _ := findSonyWinUSBINFs(MatchSonyServiceLibusb0INF)
	svcHasLibusb0 := len(svcLib0Insts) > 0 || len(svcLib0INFs) > 0
	res.DriverReady = mscDriverReady && !svcHasLibusb0
	mscINFs, _ := findSonyWinUSBINFs(MatchSonyMSCWinUSBINF)
	mscWinInsts, _ := enumSonyMSCWinUSBInstances()
	res.WinUSBInstalled = mscDriverReady || len(mscINFs) > 0 || len(mscWinInsts) > 0
	res.NeedsPrivilege = mscCount == 1 && (!mscDriverReady || svcHasLibusb0)
	res.ReadyToConnect = mscCount == 1 && !res.InServiceMode
	switch {
	case res.MultipleCameras:
		res.Message = "检测到多台 Sony 相机，请只连接一台 ILCE-6700。"
	case res.InServiceMode:
		res.Message = "相机仍处于 USB 服务模式（0x0336），请拔线后关机重启再连接。"
	case mscCount == 1 && !mscDriverReady:
		res.Message = "已检测到 Sony A6700；首次连接将通过管理员授权自动配置 WinUSB 驱动。"
	case mscCount == 1 && svcHasLibusb0:
		res.Message = "已检测到 Sony A6700；检测到服务模式（0x0336）使用旧版 libusb0 驱动，连接时将自动升级为 WinUSB。"
	case mscCount == 1:
		res.Message = "已检测到 Sony A6700 且 WinUSB 驱动已就绪。"
	default:
		res.Message = "未检测到处于大容量存储（MSC）模式的 Sony 相机；请开机并连接 USB 数据线。"
	}
	return res, nil
}

func (d *WindowsDriver) PrepareAccess(progress func(string)) error {
	if _, err := d.ensureAPI(); err != nil {
		return err
	}
	msc, err := waitForMSC(enumSetupAPISony, 0, time.Sleep)
	if err != nil {
		return err
	}
	svcNeedsPrep := serviceWinUSBNeedsPrep()
	if !msc.DriverReady || svcNeedsPrep {
		if progress != nil {
			if !msc.DriverReady {
				progress("正在通过管理员权限配置 Sony A6700 WinUSB 驱动（含服务模式预注册）…")
			} else {
				progress("正在将相机服务模式（0x0336）升级为 WinUSB 驱动…")
			}
		}
		if isProcessElevated() {
			if err := prepareDriversElevated(msc.ProductID); err != nil {
				return err
			}
		} else {
			if _, err := runElevatedHelper("prepare", msc.ProductID); err != nil {
				return err
			}
		}
		if progress != nil {
			progress("正在等待 Windows 重新识别相机和驱动…")
		}
		_, err = waitForMSC(enumSetupAPISony, msc.ProductID, time.Sleep)
		return err
	}
	return nil
}

func (d *WindowsDriver) openSonyEndpoint(wantPID uint16, wantMSC bool) (*winEndpoint, error) {
	api, err := d.ensureAPI()
	if err != nil {
		return nil, err
	}
	var ctx uintptr
	if r, _, _ := api.init.Call(uintptr(unsafe.Pointer(&ctx))); int32(r) != 0 {
		return nil, fmt.Errorf("libusb_init failed: %d", int32(r))
	}
	var listPtr uintptr
	n, _, _ := api.getDeviceList.Call(ctx, uintptr(unsafe.Pointer(&listPtr)))
	if int(n) < 0 {
		_, _, _ = api.exit.Call(ctx)
		return nil, errors.New("libusb_get_device_list failed")
	}
	devices := unsafe.Slice((*uintptr)(unsafe.Pointer(listPtr)), int(n))
	var chosen uintptr
	var chosenDesc winUSBDeviceDescriptor
	matches := 0
	for _, dev := range devices {
		var desc winUSBDeviceDescriptor
		if r, _, _ := api.getDevDesc.Call(dev, uintptr(unsafe.Pointer(&desc))); int32(r) != 0 {
			continue
		}
		if desc.IdVendor != SonyVendorID || InzoneBudsPIDs[desc.IdProduct] {
			continue
		}
		if wantPID != 0 && desc.IdProduct != wantPID {
			continue
		}
		if wantPID == 0 && wantMSC && desc.IdProduct != PIDMassA6700 && desc.IdProduct != PIDMassAlt {
			continue
		}
		chosen = dev
		chosenDesc = desc
		matches++
	}
	if matches != 1 {
		_, _, _ = api.freeDeviceList.Call(listPtr, 1)
		_, _, _ = api.exit.Call(ctx)
		if matches == 0 {
			return nil, errors.New("未找到匹配的 Sony USB 设备")
		}
		return nil, errors.New("检测到多台匹配的 Sony USB 设备")
	}
	var cfg *winUSBConfigDescriptor
	if r, _, _ := api.getActiveConfig.Call(chosen, uintptr(unsafe.Pointer(&cfg))); int32(r) != 0 || cfg == nil {
		_, _, _ = api.freeDeviceList.Call(listPtr, 1)
		_, _, _ = api.exit.Call(ctx)
		return nil, errors.New("无法读取 USB 配置描述符")
	}
	ifaces := unsafe.Slice(cfg.Interface, int(cfg.BNumInterfaces))
	foundIface := -1
	var foundClass, epIn, epOut uint8
	for _, ifc := range ifaces {
		if ifc.NumAltsetting <= 0 || ifc.Altsetting == nil {
			continue
		}
		alt := ifc.Altsetting
		eps := unsafe.Slice(alt.Endpoint, int(alt.BNumEndpoints))
		var inEP, outEP uint8
		for _, ep := range eps {
			if ep.BmAttributes&0x03 != 2 {
				continue
			}
			if ep.BEndpointAddress&0x80 != 0 {
				if inEP == 0 {
					inEP = ep.BEndpointAddress
				}
			} else if outEP == 0 {
				outEP = ep.BEndpointAddress
			}
		}
		if inEP != 0 && outEP != 0 {
			foundIface = int(alt.BInterfaceNumber)
			foundClass = alt.BInterfaceClass
			epIn, epOut = inEP, outEP
			break
		}
	}
	_, _, _ = api.freeConfig.Call(uintptr(unsafe.Pointer(cfg)))
	if foundIface < 0 {
		_, _, _ = api.freeDeviceList.Call(listPtr, 1)
		_, _, _ = api.exit.Call(ctx)
		return nil, errors.New("Sony USB 设备缺少 Bulk 端点")
	}
	var handle uintptr
	r, _, _ := api.open.Call(chosen, uintptr(unsafe.Pointer(&handle)))
	_, _, _ = api.freeDeviceList.Call(listPtr, 1)
	if int32(r) != 0 || handle == 0 {
		_, _, _ = api.exit.Call(ctx)
		return nil, fmt.Errorf("无法打开 Sony USB 接口（libusb %d）", int32(r))
	}
	if r, _, _ := api.claimInterface.Call(handle, uintptr(foundIface)); int32(r) != 0 {
		_, _, _ = api.close.Call(handle)
		_, _, _ = api.exit.Call(ctx)
		return nil, fmt.Errorf("无法声明 USB 接口（libusb %d）", int32(r))
	}
	readStr := func(idx uint8) string {
		if idx == 0 {
			return ""
		}
		buf := make([]byte, 128)
		n, _, _ := api.getStringASCII.Call(handle, uintptr(idx), uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)-1))
		if int32(n) <= 0 {
			return ""
		}
		return strings.TrimSpace(string(buf[:int(n)]))
	}
	return &winEndpoint{
		api:         api,
		ctx:         ctx,
		handle:      handle,
		pid:         chosenDesc.IdProduct,
		iface:       foundIface,
		ifaceClass:  foundClass,
		epIn:        epIn,
		epOut:       epOut,
		productName: readStr(chosenDesc.IProduct),
		serial:      readStr(chosenDesc.ISerialNumber),
	}, nil
}

func (d *WindowsDriver) OpenSession(runDir string, progress func(string)) (CameraSession, error) {
	if err := d.PrepareAccess(progress); err != nil {
		return nil, err
	}
	if progress != nil {
		progress("正在打开相机 USB 接口并进行第一次认证…")
	}
	initEp, err := d.openSonyEndpoint(0, true)
	if err != nil {
		return nil, err
	}
	product := initEp.productName
	identity := HashSerial(initEp.serial)
	if err := AuthenticateTarget(initEp); err != nil {
		_ = initEp.Close()
		return nil, fmt.Errorf("第一次 USB 认证失败：%w", err)
	}
	_ = initEp.Close()

	if progress != nil {
		progress("正在等待相机进入服务模式（0x0336）…")
	}
	deadline := time.Now().Add(15 * time.Second)
	var svcEp *winEndpoint
	var svcDriverName string
	installedSvcDriver := false
	for {
		// Inspect SetupAPI first so a live 0x0336 device bound to legacy libusb0 is upgraded
		// to WinUSB BEFORE opening a libusb handle (libusb0 stalls on 512B-aligned CP ZLP reads).
		var svcDev *DeviceSummary
		if devs, derr := enumSetupAPISony(); derr == nil {
			for i := range devs {
				if devs[i].ProductID == PIDSenser {
					svcDev = &devs[i]
					break
				}
			}
		}
		if svcDev != nil && !svcDev.DriverReady {
			if !installedSvcDriver {
				installedSvcDriver = true
				if progress != nil {
					if svcDev.Driver == "libusb0" {
						progress("检测到服务模式（0x0336）使用旧版 libusb0 驱动，正在自动升级为 WinUSB…")
					} else {
						progress("正在为相机服务模式（0x0336）配置 WinUSB 驱动…")
					}
				}
				if werr := runWDIHelper(PIDSenser, "Sony A6700 - Service"); werr != nil {
					return nil, werr
				}
				deadline = time.Now().Add(12 * time.Second)
				time.Sleep(500 * time.Millisecond)
				continue
			}
			if time.Now().After(deadline) {
				return nil, fmt.Errorf("相机服务模式（0x0336）当前驱动为 %s，未能切换至 WinUSB；请检查设备管理器后重试", svcDev.Driver)
			}
			time.Sleep(300 * time.Millisecond)
			continue
		}
		ep, oerr := d.openSonyEndpoint(PIDSenser, false)
		if oerr == nil {
			svcEp = ep
			if svcDev != nil && svcDev.Driver != "" {
				svcDriverName = svcDev.Driver
			} else {
				svcDriverName = "winusb"
			}
			break
		}
		if time.Now().After(deadline) {
			return nil, fmt.Errorf("等待相机服务模式（0x0336）超时：%w", oerr)
		}
		time.Sleep(300 * time.Millisecond)
	}

	if progress != nil {
		progress("正在进行第二次 USB 认证…")
	}
	if err := AuthenticateTarget(svcEp); err != nil {
		_ = svcEp.ControlOut(StopSenser, 3000)
		_ = svcEp.Close()
		return nil, fmt.Errorf("第二次 USB 认证失败：%w", err)
	}
	ch := NewSenserChannel(svcEp)
	infoReq := make([]byte, 5)
	binary.LittleEndian.PutUint16(infoReq[0:2], 0)
	binary.LittleEndian.PutUint16(infoReq[2:4], 0x001F)
	code, _, err := ch.Send(PFuncProductInfo, infoReq)
	if err != nil || code != 1 {
		_ = svcEp.ControlOut(StopSenser, 3000)
		_ = svcEp.Close()
		return nil, fmt.Errorf("ProductInfo 响应异常（code=%d err=%v）", code, err)
	}
	svc, err := OpenServiceSession(ch, runDir)
	if err != nil {
		_ = svcEp.ControlOut(StopSenser, 3000)
		_ = svcEp.Close()
		return nil, err
	}
	sess := NewRealCameraSession(svcEp, product, identity, svc, observeWinNormalMSC)
	sess.SetServiceDriver(svcDriverName)
	return sess, nil
}

func (d *WindowsDriver) Shutdown() {}

func observeWinNormalMSC() bool {
	deadline := time.Now().Add(3500 * time.Millisecond)
	for {
		devs, err := enumSetupAPISony()
		if err == nil && normalMSC(devs) {
			return true
		}
		if time.Now().After(deadline) {
			return false
		}
		time.Sleep(250 * time.Millisecond)
	}
}
