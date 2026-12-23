package usb

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"strings"
)

// DeviceSummary describes a visible Sony USB device (read-only descriptor info).
type DeviceSummary struct {
	VendorID     uint16 `json:"vendor_id"`
	ProductID    uint16 `json:"product_id"`
	Product      string `json:"product,omitempty"`
	SerialSHA256 string `json:"serial_sha256,omitempty"`
	IsMSC        bool   `json:"is_msc"`
	IsService    bool   `json:"is_service"`
	Driver       string `json:"driver,omitempty"`
	DriverReady  bool   `json:"driver_ready"`
}

// AccessCheck reports host readiness (macOS capture / Windows WinUSB) without authenticating.
type AccessCheck struct {
	LockBusy        bool            `json:"lock_busy"`
	BenchPresent    bool            `json:"bench_present"`
	Platform        string          `json:"platform"`
	CameraDetected  bool            `json:"camera_detected"`
	MultipleCameras bool            `json:"multiple_cameras"`
	InServiceMode   bool            `json:"in_service_mode"`
	NeedsPrivilege  bool            `json:"needs_privilege"`
	DriverReady     bool            `json:"driver_ready"`
	WinUSBInstalled bool            `json:"winusb_installed,omitempty"`
	ReadyToConnect  bool            `json:"ready_to_connect"`
	Message         string          `json:"message"`
	Devices         []DeviceSummary `json:"devices"`
}

// DriverRestoreResult reports the outcome of restoring Windows native USBSTOR storage driver.
type DriverRestoreResult struct {
	Platform        string   `json:"platform"`
	Restored        bool     `json:"restored"`
	AlreadyStock    bool     `json:"already_stock,omitempty"`
	RemovedINFs     []string `json:"removed_infs,omitempty"`
	RemovedDevices  []string `json:"removed_devices,omitempty"`
	CameraConnected bool     `json:"camera_connected,omitempty"`
	ObservedDriver  string   `json:"observed_driver,omitempty"`
	Message         string   `json:"message"`
}

// CameraSession is the authenticated service session interface used by all higher layers.
// Both real USB sessions and offline mock cameras implement this exact contract.
type CameraSession interface {
	IdentitySHA256() string
	ProductName() string
	Invoke(binaryELF, config []byte) ([]byte, error)
	ReadBackup(key uint32) ([]byte, error)
	ReadCPUnit(key uint32, expectedBytes int) ([]byte, error)
	WriteCPUnit(key uint32, value []byte) error
	SaveCP() error
	Restore() error
	MarkUncertain(reason string)
	MarkRebootArmed()
	IsUncertain() bool
	IsServiceRestored() bool
	GetCleanupWarning() string
	Close(progress func(string)) (stopAck bool, normalMSC bool, err error)
}

// HostDriver abstracts platform USB discovery, permission/driver prep, and opening a CameraSession.
type HostDriver interface {
	CheckAccess() (AccessCheck, error)
	PrepareAccess(progress func(string)) error
	OpenSession(runDir string, progress func(string)) (CameraSession, error)
	RestoreStorageDriver(progress func(string)) (DriverRestoreResult, error)
	Shutdown()
}

func HashSerial(serial string) string {
	trimmed := strings.TrimSpace(serial)
	if trimmed == "" {
		return ""
	}
	sum := sha256.Sum256([]byte(trimmed))
	return hex.EncodeToString(sum[:])
}

// RealCameraSession wraps a live SenserChannel + ServiceSession + RawBulkEndpoint.
type RealCameraSession struct {
	ep            RawBulkEndpoint
	identityHash  string
	productName   string
	serviceDriver string
	svc           *ServiceSession
	observeMSC    func() bool
	rebootArmed   bool
	closed        bool
}

func NewRealCameraSession(ep RawBulkEndpoint, product, identityHash string, svc *ServiceSession, observeMSC func() bool) *RealCameraSession {
	return &RealCameraSession{
		ep:           ep,
		identityHash: identityHash,
		productName:  product,
		svc:          svc,
		observeMSC:   observeMSC,
	}
}

func (r *RealCameraSession) IdentitySHA256() string        { return r.identityHash }
func (r *RealCameraSession) ProductName() string           { return r.productName }
func (r *RealCameraSession) ServiceDriver() string         { return r.serviceDriver }
func (r *RealCameraSession) SetServiceDriver(drv string)   { r.serviceDriver = drv }

func (r *RealCameraSession) Invoke(binaryELF, config []byte) ([]byte, error) {
	return r.svc.Invoke(binaryELF, config)
}

func (r *RealCameraSession) ReadBackup(key uint32) ([]byte, error) {
	return r.svc.ReadBackup(key)
}

func (r *RealCameraSession) ReadCPUnit(key uint32, expectedBytes int) ([]byte, error) {
	return r.svc.ReadCPUnit(key, expectedBytes)
}

func (r *RealCameraSession) WriteCPUnit(key uint32, value []byte) error {
	return r.svc.WriteCPUnit(key, value)
}

func (r *RealCameraSession) SaveCP() error {
	return r.svc.SaveCP()
}

func (r *RealCameraSession) Restore() error {
	return r.svc.Restore()
}

func (r *RealCameraSession) MarkUncertain(reason string) {
	r.svc.TransportUncertain = true
	if reason != "" && r.svc.CleanupWarning == "" {
		r.svc.CleanupWarning = reason
	}
}

func (r *RealCameraSession) MarkRebootArmed() {
	r.rebootArmed = true
}

func (r *RealCameraSession) IsUncertain() bool       { return r.svc.TransportUncertain }
func (r *RealCameraSession) IsServiceRestored() bool { return r.svc.ServiceRestored }
func (r *RealCameraSession) GetCleanupWarning() string {
	return r.svc.CleanupWarning
}

func (r *RealCameraSession) Close(progress func(string)) (bool, bool, error) {
	if r.closed {
		return false, false, nil
	}
	r.closed = true

	var restoreErr error
	if !r.svc.ServiceRestored && !r.svc.TransportUncertain {
		restoreErr = r.svc.Restore()
	}

	// Never send STOP_SENSER if transport outcome is uncertain or service files were not restored.
	if r.svc.TransportUncertain || restoreErr != nil {
		_ = r.ep.Close()
		if restoreErr != nil {
			return false, false, restoreErr
		}
		return false, false, fmt.Errorf("未发送退出服务命令（传输状态未知）；请保留日志并手动拔插 USB")
	}

	if progress != nil {
		if r.rebootArmed {
			progress("正在退出相机服务模式，相机即将自动冷重启…")
		} else {
			progress("正在退出相机服务模式并确认恢复 USB 存储模式…")
		}
	}
	stopErr := r.ep.ControlOut(StopSenser, 3000)
	stopAck := stopErr == nil
	_ = r.ep.Close()

	normalMSC := false
	if r.rebootArmed {
		// Camera is scheduled to power off and cold-boot in ~3s; do not flag transient
		// MSC absence during shutdown as a cleanup error.
		return stopAck, false, nil
	}
	if r.observeMSC != nil {
		normalMSC = r.observeMSC()
	}
	if !normalMSC {
		r.svc.CleanupWarning = "退出服务后尚未观察到相机回到正常 MSC（0x0e76）；请断开 USB、正常关机并拔电池 10 秒后再开机。"
	}
	return stopAck, normalMSC, nil
}
