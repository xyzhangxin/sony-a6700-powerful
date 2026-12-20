//go:build !darwin && !windows

package usb

import "errors"

type unsupportedDriver struct{}

func NewHostDriver() HostDriver { return unsupportedDriver{} }

func (unsupportedDriver) CheckAccess() (AccessCheck, error) {
	return AccessCheck{Platform: "other", Message: "当前平台仅支持 macOS 与 Windows。"}, nil
}

func (unsupportedDriver) PrepareAccess(func(string)) error {
	return errors.New("当前平台仅支持 macOS 与 Windows")
}

func (unsupportedDriver) OpenSession(string, func(string)) (CameraSession, error) {
	return nil, errors.New("当前平台仅支持 macOS 与 Windows")
}

func (unsupportedDriver) RestoreStorageDriver(func(string)) (DriverRestoreResult, error) {
	return DriverRestoreResult{Platform: "other", AlreadyStock: true, Message: "当前平台无需恢复存储驱动。"}, nil
}
func (unsupportedDriver) Shutdown() {}
