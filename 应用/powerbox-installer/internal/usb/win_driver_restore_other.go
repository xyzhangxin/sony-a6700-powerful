//go:build !windows

package usb

import "errors"

// RunWindowsDriverHelper is only supported on Windows.
func RunWindowsDriverHelper(mode, pidHex, outPath string) error {
	return errors.New("Windows 驱动助手仅支持在 Windows 平台运行")
}
