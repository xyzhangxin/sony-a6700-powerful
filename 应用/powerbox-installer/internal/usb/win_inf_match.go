package usb

import (
	"encoding/binary"
	"regexp"
	"strings"
	"unicode/utf16"
)

var (
	reVIDPID           = regexp.MustCompile(`(?i)VID_([0-9A-F]{4})&PID_([0-9A-F]{4})`)
	reAddService       = regexp.MustCompile(`(?im)^\s*AddService\s*=\s*(WinUSB|libusb0|libusbK)\b`)
	reAddServiceWinUSB = regexp.MustCompile(`(?im)^\s*AddService\s*=\s*WinUSB\b`)
	reAddServiceLib0   = regexp.MustCompile(`(?im)^\s*AddService\s*=\s*libusb0\b`)
)

// IsAcceptableWindowsDriver returns true for Windows USB drivers verified with libusb-1.0
// bulk + ZLP framing (WinUSB / libusbK). Legacy libusb0 (libusb-win32) is intentionally
// excluded because 512-byte-aligned CP reads with trailing ZLP stall with timeout (-7).
func IsAcceptableWindowsDriver(svc string) bool {
	s := strings.ToLower(strings.TrimSpace(svc))
	return s == "winusb" || s == "libusbk"
}

// DecodeINFText decodes a Windows .inf file that may be UTF-16LE/BE (as written by libwdi)
// or UTF-8/ANSI.
func DecodeINFText(raw []byte) string {
	if len(raw) >= 2 && raw[0] == 0xFF && raw[1] == 0xFE {
		u := make([]uint16, (len(raw)-2)/2)
		for i := range u {
			u[i] = binary.LittleEndian.Uint16(raw[2+i*2 : 4+i*2])
		}
		return string(utf16.Decode(u))
	}
	if len(raw) >= 2 && raw[0] == 0xFE && raw[1] == 0xFF {
		u := make([]uint16, (len(raw)-2)/2)
		for i := range u {
			u[i] = binary.BigEndian.Uint16(raw[2+i*2 : 4+i*2])
		}
		return string(utf16.Decode(u))
	}
	// Strip UTF-8 BOM if present.
	if len(raw) >= 3 && raw[0] == 0xEF && raw[1] == 0xBB && raw[2] == 0xBF {
		raw = raw[3:]
	}
	return string(raw)
}

// MatchSonyMSCWinUSBINF returns true iff the given Windows OEM INF installs WinUSB/libusb0/libusbK
// EXCLUSIVELY for Sony ILCE-6700 Mass Storage PIDs (VID_054C&PID_0E76 or PID_0E75).
// Multi-device third-party packages (e.g. gamepad extensions or generic 65-camera libusbK packs)
// and Sony Service Mode (PID_0336) packages are strictly excluded.
func MatchSonyMSCWinUSBINF(raw []byte) bool {
	text := DecodeINFText(raw)
	if !reAddService.MatchString(text) {
		return false
	}
	matches := reVIDPID.FindAllStringSubmatch(text, -1)
	if len(matches) == 0 {
		return false
	}
	hasTarget := false
	for _, m := range matches {
		vid := strings.ToUpper(m[1])
		pid := strings.ToUpper(m[2])
		if vid != "054C" || (pid != "0E76" && pid != "0E75") {
			return false
		}
		hasTarget = true
	}
	return hasTarget
}

// MatchSonyServiceWinUSBINF returns true iff the given Windows OEM INF installs WinUSB
// (not legacy libusb0) exclusively for Sony Service Mode (VID_054C&PID_0336).
func MatchSonyServiceWinUSBINF(raw []byte) bool {
	text := DecodeINFText(raw)
	if !reAddServiceWinUSB.MatchString(text) {
		return false
	}
	matches := reVIDPID.FindAllStringSubmatch(text, -1)
	if len(matches) == 0 {
		return false
	}
	for _, m := range matches {
		if strings.ToUpper(m[1]) != "054C" || strings.ToUpper(m[2]) != "0336" {
			return false
		}
	}
	return true
}

// MatchSonyServiceLibusb0INF returns true iff the given Windows OEM INF installs legacy
// libusb0 (libusb-win32) exclusively for Sony Service Mode (VID_054C&PID_0336).
func MatchSonyServiceLibusb0INF(raw []byte) bool {
	text := DecodeINFText(raw)
	if !reAddServiceLib0.MatchString(text) {
		return false
	}
	matches := reVIDPID.FindAllStringSubmatch(text, -1)
	if len(matches) == 0 {
		return false
	}
	for _, m := range matches {
		if strings.ToUpper(m[1]) != "054C" || strings.ToUpper(m[2]) != "0336" {
			return false
		}
	}
	return true
}
