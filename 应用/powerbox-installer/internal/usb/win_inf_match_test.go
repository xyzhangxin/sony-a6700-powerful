package usb

import (
	"encoding/binary"
	"testing"
	"unicode/utf16"
)

func encodeUTF16LEWithBOM(s string) []byte {
	u := utf16.Encode([]rune(s))
	out := make([]byte, 2+len(u)*2)
	out[0], out[1] = 0xFF, 0xFE
	for i, c := range u {
		binary.LittleEndian.PutUint16(out[2+i*2:], c)
	}
	return out
}

func TestMatchSonyMSCWinUSBINF(t *testing.T) {
	// Real libwdi UTF-16LE INF for Sony A6700 MSC (0x0E76), modeled after oem60.inf on Win11.
	oem60 := encodeUTF16LEWithBOM(`
[Strings]
DeviceName = "Sony A6700 - Storage"
DeviceID   = "VID_054C&PID_0E76"
Provider   = "libwdi"
[USB_Install.Services]
AddService = WinUSB,0x00000002,WinUSB_ServiceInstall
`)
	if !MatchSonyMSCWinUSBINF(oem60) {
		t.Fatalf("expected UTF-16LE 0E76 WinUSB INF to match")
	}
	if MatchSonyServiceWinUSBINF(oem60) {
		t.Fatalf("0E76 INF must not match 0336 service matcher")
	}

	// Real libwdi UTF-16LE INF for Sony Service Mode (0x0336), modeled after oem61.inf.
	oem61 := encodeUTF16LEWithBOM(`
DeviceName = "Sony A6700 - Service"
DeviceID   = "VID_054C&PID_0336"
AddService = WinUSB,0x00000002,WinUSB_ServiceInstall
`)
	if MatchSonyMSCWinUSBINF(oem61) {
		t.Fatalf("0336 Service INF must NOT be matched by MSC matcher")
	}
	if !MatchSonyServiceWinUSBINF(oem61) {
		t.Fatalf("expected UTF-16LE 0336 WinUSB INF to match service matcher")
	}

	// Multi-device pack (modeled after oem10.inf) must NEVER be touched even if it included 0E76.
	multi := []byte(`
src.device1.id = "VID_054C&PID_0CCC"
src.device2.id = "VID_054C&PID_0E76"
Addservice=libusbK,2,LUsbK_AddService
`)
	if MatchSonyMSCWinUSBINF(multi) {
		t.Fatalf("multi-device INF must never match")
	}

	// Non-WinUSB gamepad extension (modeled after oem58.inf) must NEVER match.
	gamepad := []byte(`
%HidDeviceName% = AddHwKey, USB\VID_054C&PID_0CE6&MI_03 ; PS5 Controller
`)
	if MatchSonyMSCWinUSBINF(gamepad) {
		t.Fatalf("non-WinUSB gamepad INF must never match")
	}
}

func TestServiceLibusb0INFAndDriverPolicy(t *testing.T) {
	if !IsAcceptableWindowsDriver("WinUSB") || !IsAcceptableWindowsDriver("libusbk") {
		t.Fatal("WinUSB and libusbK should be accepted")
	}
	if IsAcceptableWindowsDriver("libusb0") || IsAcceptableWindowsDriver("USBSTOR") || IsAcceptableWindowsDriver("") {
		t.Fatal("libusb0 / USBSTOR / empty must NOT be treated as ready Windows drivers")
	}

	// Single-device 0x0336 libusb-win32 (libusb0) INF must NOT satisfy WinUSB check,
	// and MUST be matched by MatchSonyServiceLibusb0INF for clean upgrade.
	lib0Svc := encodeUTF16LEWithBOM(`
DeviceName = "Sony A6700 Service"
DeviceID   = "VID_054C&PID_0336"
AddService = libusb0, 0x00000002, libusb0_ServiceInstall
`)
	if MatchSonyServiceWinUSBINF(lib0Svc) {
		t.Fatal("0336 libusb0 INF must NOT match MatchSonyServiceWinUSBINF")
	}
	if !MatchSonyServiceLibusb0INF(lib0Svc) {
		t.Fatal("0336 libusb0 INF must match MatchSonyServiceLibusb0INF")
	}
	if MatchSonyMSCWinUSBINF(lib0Svc) {
		t.Fatal("0336 libusb0 INF must NOT match MSC matcher")
	}

	// Multi-device libusb0 pack must never be deleted.
	multiLib0 := []byte(`
Device1 = "VID_054C&PID_0336"
Device2 = "VID_054C&PID_0CCC"
AddService = libusb0, 2, libusb0_ServiceInstall
`)
	if MatchSonyServiceLibusb0INF(multiLib0) {
		t.Fatal("multi-device libusb0 INF must never match")
	}
}
