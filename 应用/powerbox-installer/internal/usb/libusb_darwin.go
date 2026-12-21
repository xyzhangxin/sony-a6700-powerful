//go:build darwin

package usb

/*
#cgo LDFLAGS: -ldl -framework IOKit -framework CoreFoundation
#include <IOKit/IOKitLib.h>
#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct libusb_context libusb_context;
typedef struct libusb_device libusb_device;
typedef struct libusb_device_handle libusb_device_handle;

struct libusb_device_descriptor {
    uint8_t  bLength;
    uint8_t  bDescriptorType;
    uint16_t bcdUSB;
    uint8_t  bDeviceClass;
    uint8_t  bDeviceSubClass;
    uint8_t  bDeviceProtocol;
    uint8_t  bMaxPacketSize0;
    uint16_t idVendor;
    uint16_t idProduct;
    uint16_t bcdDevice;
    uint8_t  iManufacturer;
    uint8_t  iProduct;
    uint8_t  iSerialNumber;
    uint8_t  bNumConfigurations;
};

struct libusb_endpoint_descriptor {
    uint8_t  bLength;
    uint8_t  bDescriptorType;
    uint8_t  bEndpointAddress;
    uint8_t  bmAttributes;
    uint16_t wMaxPacketSize;
    uint8_t  bInterval;
    uint8_t  bRefresh;
    uint8_t  bSynchAddress;
    const unsigned char *extra;
    int extra_length;
};

struct libusb_interface_descriptor {
    uint8_t  bLength;
    uint8_t  bDescriptorType;
    uint8_t  bInterfaceNumber;
    uint8_t  bAlternateSetting;
    uint8_t  bNumEndpoints;
    uint8_t  bInterfaceClass;
    uint8_t  bInterfaceSubClass;
    uint8_t  bInterfaceProtocol;
    uint8_t  iInterface;
    const struct libusb_endpoint_descriptor *endpoint;
    const unsigned char *extra;
    int extra_length;
};

struct libusb_interface {
    const struct libusb_interface_descriptor *altsetting;
    int num_altsetting;
};

struct libusb_config_descriptor {
    uint8_t  bLength;
    uint8_t  bDescriptorType;
    uint16_t wTotalLength;
    uint8_t  bNumInterfaces;
    uint8_t  bConfigurationValue;
    uint8_t  iConfiguration;
    uint8_t  bmAttributes;
    uint8_t  MaxPower;
    const struct libusb_interface *interface;
    const unsigned char *extra;
    int extra_length;
};

typedef int (*fn_init)(libusb_context **);
typedef void (*fn_exit)(libusb_context *);
typedef ssize_t (*fn_get_device_list)(libusb_context *, libusb_device ***);
typedef void (*fn_free_device_list)(libusb_device **, int);
typedef int (*fn_get_device_descriptor)(libusb_device *, struct libusb_device_descriptor *);
typedef int (*fn_get_active_config_descriptor)(libusb_device *, struct libusb_config_descriptor **);
typedef void (*fn_free_config_descriptor)(struct libusb_config_descriptor *);
typedef int (*fn_open)(libusb_device *, libusb_device_handle **);
typedef void (*fn_close)(libusb_device_handle *);
typedef int (*fn_detach_kernel_driver)(libusb_device_handle *, int);
typedef int (*fn_attach_kernel_driver)(libusb_device_handle *, int);
typedef int (*fn_claim_interface)(libusb_device_handle *, int);
typedef int (*fn_release_interface)(libusb_device_handle *, int);
typedef int (*fn_control_transfer)(libusb_device_handle *, uint8_t, uint8_t, uint16_t, uint16_t, unsigned char *, uint16_t, unsigned int);
typedef int (*fn_bulk_transfer)(libusb_device_handle *, unsigned char, unsigned char *, int, int *, unsigned int);
typedef int (*fn_get_string_descriptor_ascii)(libusb_device_handle *, uint8_t, unsigned char *, int);

static void *g_lib = NULL;
static fn_init p_init;
static fn_exit p_exit;
static fn_get_device_list p_list;
static fn_free_device_list p_free_list;
static fn_get_device_descriptor p_desc;
static fn_get_active_config_descriptor p_cfg;
static fn_free_config_descriptor p_free_cfg;
static fn_open p_open;
static fn_close p_close;
static fn_detach_kernel_driver p_detach;
static fn_attach_kernel_driver p_attach;
static fn_claim_interface p_claim;
static fn_release_interface p_release;
static fn_control_transfer p_ctrl;
static fn_bulk_transfer p_bulk;
static fn_get_string_descriptor_ascii p_str;

static int pb_load_libusb(const char *path) {
    if (g_lib != NULL) return 0;
    g_lib = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!g_lib) return -1;
    p_init = (fn_init)dlsym(g_lib, "libusb_init");
    p_exit = (fn_exit)dlsym(g_lib, "libusb_exit");
    p_list = (fn_get_device_list)dlsym(g_lib, "libusb_get_device_list");
    p_free_list = (fn_free_device_list)dlsym(g_lib, "libusb_free_device_list");
    p_desc = (fn_get_device_descriptor)dlsym(g_lib, "libusb_get_device_descriptor");
    p_cfg = (fn_get_active_config_descriptor)dlsym(g_lib, "libusb_get_active_config_descriptor");
    p_free_cfg = (fn_free_config_descriptor)dlsym(g_lib, "libusb_free_config_descriptor");
    p_open = (fn_open)dlsym(g_lib, "libusb_open");
    p_close = (fn_close)dlsym(g_lib, "libusb_close");
    p_detach = (fn_detach_kernel_driver)dlsym(g_lib, "libusb_detach_kernel_driver");
    p_attach = (fn_attach_kernel_driver)dlsym(g_lib, "libusb_attach_kernel_driver");
    p_claim = (fn_claim_interface)dlsym(g_lib, "libusb_claim_interface");
    p_release = (fn_release_interface)dlsym(g_lib, "libusb_release_interface");
    p_ctrl = (fn_control_transfer)dlsym(g_lib, "libusb_control_transfer");
    p_bulk = (fn_bulk_transfer)dlsym(g_lib, "libusb_bulk_transfer");
    p_str = (fn_get_string_descriptor_ascii)dlsym(g_lib, "libusb_get_string_descriptor_ascii");
    if (!p_init || !p_exit || !p_list || !p_free_list || !p_desc || !p_cfg || !p_free_cfg ||
        !p_open || !p_close || !p_claim || !p_release || !p_ctrl || !p_bulk || !p_str) {
        dlclose(g_lib);
        g_lib = NULL;
        return -2;
    }
    return 0;
}

typedef struct {
    libusb_context *ctx;
    libusb_device_handle *handle;
    uint16_t pid;
    int iface;
    uint8_t iface_class;
    uint8_t ep_in;
    uint8_t ep_out;
    char product[128];
    char serial[128];
} pb_usb_handle;

typedef struct {
    uint16_t vid;
    uint16_t pid;
 } pb_usb_info;

// Read live registry entries without opening USB devices, even during capture.
static int pb_number(io_service_t dev, CFStringRef key) {
    CFTypeRef value = IORegistryEntryCreateCFProperty(dev, key, kCFAllocatorDefault, 0);
    int n = -1;
    if (value) {
        if (CFGetTypeID(value) == CFNumberGetTypeID())
            CFNumberGetValue((CFNumberRef)value, kCFNumberIntType, &n);
        CFRelease(value);
    }
    return n;
}

static int pb_list_sony(pb_usb_info *out, int cap) {
    io_iterator_t it;
    if (IOServiceGetMatchingServices(0, IOServiceMatching("IOUSBHostDevice"), &it) != KERN_SUCCESS)
        return -1;
    int count = 0;
    io_service_t dev;
    while ((dev = IOIteratorNext(it))) {
        int vid = pb_number(dev, CFSTR("idVendor"));
        int pid = pb_number(dev, CFSTR("idProduct"));
        IOObjectRelease(dev);
        if (vid != 0x054c || pid < 0 || pid == 0x0f53 || pid == 0x0f54) continue;
        if (count == cap) { IOObjectRelease(it); return -1; }
        out[count++] = (pb_usb_info){(uint16_t)vid, (uint16_t)pid};
    }
    int valid = IOIteratorIsValid(it);
    IOObjectRelease(it);
    return valid ? count : -1;
}

static int pb_open_sony(uint16_t want_pid, int want_msc, pb_usb_handle *out) {
    memset(out, 0, sizeof(*out));
    libusb_context *ctx = NULL;
    if (p_init(&ctx) != 0) return -1;
    libusb_device **list = NULL;
    ssize_t n = p_list(ctx, &list);
    libusb_device *chosen = NULL;
    struct libusb_device_descriptor chosen_desc;
    int matches = 0;

    for (ssize_t i = 0; i < n; i++) {
        struct libusb_device_descriptor d;
        if (p_desc(list[i], &d) != 0) continue;
        if (d.idVendor != 0x054C) continue;
        if (d.idProduct == 0x0F53 || d.idProduct == 0x0F54) continue;
        if (want_pid != 0) {
            if (d.idProduct != want_pid) continue;
        } else if (want_msc) {
            if (d.idProduct != 0x0E76 && d.idProduct != 0x047D) continue;
        }
        chosen = list[i];
        chosen_desc = d;
        matches++;
    }
    if (matches != 1 || !chosen) {
        if (list) p_free_list(list, 1);
        p_exit(ctx);
        return matches == 0 ? -10 : -11;
    }

    struct libusb_config_descriptor *cfg = NULL;
    if (p_cfg(chosen, &cfg) != 0 || !cfg) {
        p_free_list(list, 1);
        p_exit(ctx);
        return -12;
    }
    int found_iface = -1;
    uint8_t found_class = 0, ep_in = 0, ep_out = 0;
    for (int i = 0; i < cfg->bNumInterfaces && found_iface < 0; i++) {
        if (cfg->interface[i].num_altsetting <= 0) continue;
        const struct libusb_interface_descriptor *id = &cfg->interface[i].altsetting[0];
        uint8_t in_ep = 0, out_ep = 0;
        for (int e = 0; e < id->bNumEndpoints; e++) {
            const struct libusb_endpoint_descriptor *ep = &id->endpoint[e];
            if ((ep->bmAttributes & 0x03) != 2) continue;
            if (ep->bEndpointAddress & 0x80) {
                if (!in_ep) in_ep = ep->bEndpointAddress;
            } else {
                if (!out_ep) out_ep = ep->bEndpointAddress;
            }
        }
        if (in_ep && out_ep) {
            found_iface = id->bInterfaceNumber;
            found_class = id->bInterfaceClass;
            ep_in = in_ep;
            ep_out = out_ep;
        }
    }
    p_free_cfg(cfg);
    if (found_iface < 0) {
        p_free_list(list, 1);
        p_exit(ctx);
        return -13;
    }

    libusb_device_handle *h = NULL;
    int rc = p_open(chosen, &h);
    p_free_list(list, 1);
    if (rc != 0 || !h) {
        p_exit(ctx);
        return rc ? rc : -14;
    }
    if (p_detach) p_detach(h, found_iface);
    rc = p_claim(h, found_iface);
    if (rc != 0) {
        p_close(h);
        p_exit(ctx);
        return rc;
    }
    if (chosen_desc.iProduct) p_str(h, chosen_desc.iProduct, (unsigned char *)out->product, sizeof(out->product) - 1);
    if (chosen_desc.iSerialNumber) p_str(h, chosen_desc.iSerialNumber, (unsigned char *)out->serial, sizeof(out->serial) - 1);
    out->ctx = ctx;
    out->handle = h;
    out->pid = chosen_desc.idProduct;
    out->iface = found_iface;
    out->iface_class = found_class;
    out->ep_in = ep_in;
    out->ep_out = ep_out;
    return 0;
}

static void pb_close_sony(pb_usb_handle *h) {
    if (!h || !h->handle) return;
    p_release(h->handle, h->iface);
    if (p_attach) p_attach(h->handle, h->iface);
    p_close(h->handle);
    h->handle = NULL;
    if (h->ctx) {
        p_exit(h->ctx);
        h->ctx = NULL;
    }
}

static int pb_ctrl_out(pb_usb_handle *h, uint8_t rt, uint8_t req, uint16_t val, uint16_t idx, unsigned int timeout_ms) {
    return p_ctrl(h->handle, rt, req, val, idx, NULL, 0, timeout_ms);
}

static int pb_bulk_write(pb_usb_handle *h, unsigned char *buf, int len, int *transferred, unsigned int timeout_ms) {
    return p_bulk(h->handle, h->ep_out, buf, len, transferred, timeout_ms);
}

static int pb_bulk_read(pb_usb_handle *h, unsigned char *buf, int len, int *transferred, unsigned int timeout_ms) {
    return p_bulk(h->handle, h->ep_in, buf, len, transferred, timeout_ms);
}
*/
import "C"

import (
	"bufio"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
	"unsafe"
)

const installedCapturePath = "/usr/local/sbin/a6700-capture"
const installedCaptureSHA256 = "56c073e2116a9a30cb3f5297d8c1527bd77f9988cadc3f6d05952f1a48f00999"

type darwinEndpoint struct {
	h C.pb_usb_handle
}

func (e *darwinEndpoint) ProductID() uint16     { return uint16(e.h.pid) }
func (e *darwinEndpoint) InterfaceClass() uint8 { return uint8(e.h.iface_class) }
func (e *darwinEndpoint) ProductName() string   { return C.GoString(&e.h.product[0]) }
func (e *darwinEndpoint) Serial() string        { return C.GoString(&e.h.serial[0]) }

func (e *darwinEndpoint) ControlOut(req ControlRequest, timeoutMs int) error {
	rc := C.pb_ctrl_out(&e.h, C.uint8_t(req.RequestType), C.uint8_t(req.Request),
		C.uint16_t(req.Value), C.uint16_t(req.Index), C.uint(timeoutMs))
	if rc < 0 {
		return fmt.Errorf("libusb control transfer failed: %d", int(rc))
	}
	return nil
}

func (e *darwinEndpoint) BulkWrite(data []byte, timeoutMs int) (int, error) {
	var ptr *C.uchar
	if len(data) > 0 {
		ptr = (*C.uchar)(unsafe.Pointer(&data[0]))
	}
	var transferred C.int
	rc := C.pb_bulk_write(&e.h, ptr, C.int(len(data)), &transferred, C.uint(timeoutMs))
	if rc != 0 {
		return int(transferred), fmt.Errorf("libusb bulk write failed: %d", int(rc))
	}
	return int(transferred), nil
}

func (e *darwinEndpoint) BulkRead(maxLen int, timeoutMs int) ([]byte, error) {
	buf := make([]byte, maxLen)
	var ptr *C.uchar
	if len(buf) > 0 {
		ptr = (*C.uchar)(unsafe.Pointer(&buf[0]))
	}
	var transferred C.int
	rc := C.pb_bulk_read(&e.h, ptr, C.int(maxLen), &transferred, C.uint(timeoutMs))
	if rc != 0 {
		return nil, fmt.Errorf("libusb bulk read failed: %d", int(rc))
	}
	return buf[:int(transferred)], nil
}

func (e *darwinEndpoint) Close() error {
	C.pb_close_sony(&e.h)
	return nil
}

type captureBroker struct {
	mu     sync.Mutex
	dir    string
	sock   string
	conn   net.Conn
	reader *bufio.Reader
}

func (b *captureBroker) capture(helperPath string, progress func(string)) error {
	b.mu.Lock()
	defer b.mu.Unlock()

	if b.conn == nil {
		if err := b.startLocked(helperPath, progress); err != nil {
			b.closeLocked()
			return err
		}
	}
	if progress != nil {
		progress("正在接管相机 MSC 接口…")
	}
	_ = b.conn.SetDeadline(time.Now().Add(30 * time.Second))
	if _, err := b.conn.Write([]byte("capture\n")); err != nil {
		b.closeLocked()
		return fmt.Errorf("授权接管组件连接中断，请重新点击连接: %w", err)
	}
	reply, err := b.reader.ReadString('\n')
	if err != nil {
		b.closeLocked()
		return fmt.Errorf("授权接管组件未返回结果，请重新点击连接: %w", err)
	}
	if reply != "OK\n" {
		return fmt.Errorf("相机接口接管未完成：%s", strings.TrimSpace(reply))
	}
	return nil
}

func (b *captureBroker) startLocked(helperPath string, progress func(string)) error {
	dir, err := os.MkdirTemp("", "pb-capture-session-")
	if err != nil {
		return err
	}
	sock := filepath.Join(dir, "capture.sock")
	b.dir = dir
	b.sock = sock
	if progress != nil {
		progress("首次接管需要 macOS 管理员授权；本次应用运行期间将复用该授权…")
	}
	script := `on run argv
set command to quoted form of item 1 of argv & " --session " & quoted form of item 2 of argv & " --uid " & quoted form of item 3 of argv
do shell script command with administrator privileges
end run`
	cmd := exec.Command("/usr/bin/osascript", "-e", script, helperPath, sock, strconv.Itoa(os.Getuid()))
	out, err := cmd.CombinedOutput()
	if err != nil {
		if strings.Contains(string(out), "(-128)") {
			return errors.New("macOS 管理员授权已取消；准备好后可重新点击连接。")
		}
		return fmt.Errorf("macOS 授权接管未完成：%s", strings.TrimSpace(string(out)))
	}
	deadline := time.Now().Add(30 * time.Second)
	for {
		conn, err := net.DialTimeout("unix", sock, 2*time.Second)
		if err == nil {
			_ = conn.SetDeadline(time.Now().Add(10 * time.Second))
			rd := bufio.NewReader(conn)
			line, rerr := rd.ReadString('\n')
			if rerr != nil || line != "READY\n" {
				_ = conn.Close()
				return errors.New("本机授权接管组件握手失败")
			}
			b.conn = conn
			b.reader = rd
			return nil
		}
		if time.Now().After(deadline) {
			return errors.New("本机授权接管组件启动超时")
		}
		time.Sleep(50 * time.Millisecond)
	}
}

func (b *captureBroker) closeLocked() {
	if b.conn != nil {
		_ = b.conn.SetDeadline(time.Now().Add(2 * time.Second))
		_, _ = b.conn.Write([]byte("stop\n"))
		_, _ = b.reader.ReadString('\n')
		_ = b.conn.Close()
		b.conn = nil
		b.reader = nil
	}
	if b.sock != "" {
		_ = os.Remove(b.sock)
		b.sock = ""
	}
	if b.dir != "" {
		_ = os.Remove(b.dir)
		b.dir = ""
	}
}

func (b *captureBroker) Close() {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.closeLocked()
}

type DarwinDriver struct {
	mu     sync.Mutex
	loaded bool
	broker captureBroker
}

func NewHostDriver() HostDriver {
	return &DarwinDriver{}
}

func (d *DarwinDriver) ensureLibusb() error {
	d.mu.Lock()
	defer d.mu.Unlock()
	if d.loaded {
		return nil
	}
	exe, _ := os.Executable()
	exeDir := filepath.Dir(exe)
	candidates := []string{
		filepath.Join(exeDir, "..", "Resources", "lib", "libusb-1.0.dylib"),
		filepath.Join(exeDir, "libusb-1.0.dylib"),
		"/opt/homebrew/opt/libusb/lib/libusb-1.0.dylib",
		"/usr/local/opt/libusb/lib/libusb-1.0.dylib",
	}
	for _, p := range candidates {
		if _, err := os.Stat(p); err != nil {
			continue
		}
		cs := C.CString(p)
		rc := C.pb_load_libusb(cs)
		C.free(unsafe.Pointer(cs))
		if rc == 0 {
			d.loaded = true
			return nil
		}
	}
	return errors.New("未找到内置或本机 libusb-1.0.dylib")
}

func bundledCaptureHelper() string {
	exe, _ := os.Executable()
	exeDir := filepath.Dir(exe)
	candidates := []string{
		filepath.Join(exeDir, "..", "Resources", "helpers", "mac_capture"),
		filepath.Join(exeDir, "mac_capture"),
	}
	for _, p := range candidates {
		if info, err := os.Stat(p); err == nil && !info.IsDir() {
			return p
		}
	}
	return ""
}

func tryInstalledCapture(progress func(string)) bool {
	info, err := os.Stat(installedCapturePath)
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0o022 != 0 {
		return false
	}
	raw, err := os.ReadFile(installedCapturePath)
	if err != nil {
		return false
	}
	sum := sha256.Sum256(raw)
	actual := hex.EncodeToString(sum[:])
	bundled := bundledCaptureHelper()
	if bundled != "" {
		braw, err := os.ReadFile(bundled)
		if err != nil {
			return false
		}
		bsum := sha256.Sum256(braw)
		if actual != hex.EncodeToString(bsum[:]) {
			return false
		}
	} else if actual != installedCaptureSHA256 {
		return false
	}
	if progress != nil {
		progress("正在使用本机已授权的接管组件…")
	}
	out, err := exec.Command("/usr/bin/sudo", "-n", installedCapturePath).CombinedOutput()
	return err == nil && strings.Contains(string(out), "capture: OK")
}

func (d *DarwinDriver) CheckAccess() (AccessCheck, error) {
	res := AccessCheck{Platform: "macos", DriverReady: true}
	var raw [16]C.pb_usb_info
	n := int(C.pb_list_sony(&raw[0], 16))
	if n < 0 {
		return res, errors.New("系统 USB 列表读取失败")
	}
	mscCount := 0
	for i := 0; i < n; i++ {
		pid := uint16(raw[i].pid)
		isMSC := pid == PIDMassA6700 || pid == PIDMassAlt
		isSvc := pid == PIDSenser || pid == PIDSenserAlt
		if isMSC {
			mscCount++
		}
		if isSvc {
			res.InServiceMode = true
		}
		res.Devices = append(res.Devices, DeviceSummary{
			VendorID:    uint16(raw[i].vid),
			ProductID:   pid,
			IsMSC:       isMSC,
			IsService:   isSvc,
			DriverReady: true,
		})
	}
	res.CameraDetected = mscCount > 0 || res.InServiceMode
	res.MultipleCameras = mscCount > 1
	res.NeedsPrivilege = mscCount == 1
	res.ReadyToConnect = mscCount == 1 && !res.InServiceMode
	switch {
	case res.MultipleCameras:
		res.Message = "检测到多台 Sony 相机，请只连接一台 ILCE-6700。"
	case res.InServiceMode:
		res.Message = "相机仍处于 USB 服务模式（0x0336），请拔线后关机重启再连接。"
	case mscCount == 1:
		res.Message = "已检测到 Sony A6700（USB 大容量存储模式），点击按钮开始连接。"
	default:
		res.Message = "未检测到处于大容量存储（MSC）模式的 Sony 相机；请开机并连接 USB 数据线。"
	}
	return res, nil
}

func (d *DarwinDriver) PrepareAccess(progress func(string)) error {
	if err := d.ensureLibusb(); err != nil {
		return err
	}
	if tryInstalledCapture(progress) {
		return nil
	}
	helper := bundledCaptureHelper()
	if helper == "" {
		return errors.New("未找到内置 mac_capture 接管组件；请使用完整打包后的 macOS 应用运行。")
	}
	return d.broker.capture(helper, progress)
}

func (d *DarwinDriver) OpenSession(runDir string, progress func(string)) (CameraSession, error) {
	if err := d.PrepareAccess(progress); err != nil {
		return nil, err
	}
	if progress != nil {
		progress("正在打开相机 USB 接口并进行第一次认证…")
	}
	initEp := &darwinEndpoint{}
	if rc := C.pb_open_sony(0, 1, &initEp.h); rc != 0 {
		return nil, fmt.Errorf("无法打开唯一的 Sony MSC 相机（错误码 %d）", int(rc))
	}
	product := initEp.ProductName()
	identity := HashSerial(initEp.Serial())
	if err := AuthenticateTarget(initEp); err != nil {
		_ = initEp.Close()
		return nil, fmt.Errorf("第一次 USB 认证失败：%w", err)
	}
	_ = initEp.Close()

	if progress != nil {
		progress("正在等待相机进入服务模式（0x0336）…")
	}
	deadline := time.Now().Add(10 * time.Second)
	svcEp := &darwinEndpoint{}
	for {
		rc := C.pb_open_sony(C.uint16_t(PIDSenser), 0, &svcEp.h)
		if rc == 0 {
			break
		}
		if time.Now().After(deadline) {
			return nil, fmt.Errorf("等待相机服务模式（0x0336）超时（错误码 %d）", int(rc))
		}
		time.Sleep(250 * time.Millisecond)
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
	if progress != nil {
		progress("正在确认相机服务响应…")
	}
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
	sess := NewRealCameraSession(svcEp, product, identity, svc, observeDarwinNormalMSC)
	sess.SetServiceDriver("macos-iokit")
	return sess, nil
}

func (d *DarwinDriver) RestoreStorageDriver(progress func(string)) (DriverRestoreResult, error) {
	return DriverRestoreResult{Platform: "macos", AlreadyStock: true, Message: "macOS 无需恢复存储驱动。"}, nil
}

func (d *DarwinDriver) Shutdown() {
	d.broker.Close()
}

var ioregPIDBlock = regexp.MustCompile(`(?s)<key>idProduct</key>\s*<integer>(\d+)</integer>.*?<key>idVendor</key>\s*<integer>1356</integer>|<key>idVendor</key>\s*<integer>1356</integer>.*?<key>idProduct</key>\s*<integer>(\d+)</integer>`)

func observeDarwinNormalMSC() bool {
	deadline := time.Now().Add(3500 * time.Millisecond)
	for {
		out, err := exec.Command("/usr/sbin/ioreg", "-p", "IOUSB", "-l", "-a").Output()
		if err == nil {
			matches := ioregPIDBlock.FindAllStringSubmatch(string(out), -1)
			var pids []uint16
			for _, m := range matches {
				s := m[1]
				if s == "" {
					s = m[2]
				}
				v, convErr := strconv.Atoi(s)
				if convErr == nil && !InzoneBudsPIDs[uint16(v)] {
					pids = append(pids, uint16(v))
				}
			}
			if len(pids) == 1 && pids[0] == PIDMassA6700 {
				return true
			}
		}
		if time.Now().After(deadline) {
			return false
		}
		time.Sleep(250 * time.Millisecond)
	}
}
