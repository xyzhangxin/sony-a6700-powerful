package usb

import (
	"errors"
	"testing"
	"time"
)

func TestPassiveDiscovery(t *testing.T) {
	dev := func(pid uint16, ready bool) DeviceSummary {
		return DeviceSummary{VendorID: SonyVendorID, ProductID: pid, DriverReady: ready}
	}
	m := dev(PIDMassA6700, true)
	slow := dev(PIDMassA6700, false)
	for _, tc := range []struct {
		name     string
		expected uint16
		scans    [][]DeviceSummary
		attempts int
		success  bool
	}{
		{"initial_driver_missing", 0, [][]DeviceSummary{{slow}}, 1, true},
		{"delayed_hotplug", 0, [][]DeviceSummary{nil, nil, {m}}, 3, true},
		{"wait_through_disconnect", PIDMassA6700, [][]DeviceSummary{{slow}, {m}, nil, {slow}, {m}, {m}}, 6, true},
		{"different_product", PIDMassA6700, [][]DeviceSummary{{dev(PIDMassAlt, true)}}, 1, false},
		{"second_device", PIDMassA6700, [][]DeviceSummary{{m}, {m, m}}, 2, false},
		{"service_mode", 0, [][]DeviceSummary{{dev(PIDSenser, false), m}}, 1, false},
		{"stuck_driver", PIDMassA6700, [][]DeviceSummary{{slow}}, 21, false},
		{"not_present", 0, [][]DeviceSummary{nil}, 6, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			n := 0
			_, err := waitForMSC(func() ([]DeviceSummary, error) {
				list := tc.scans[min(n, len(tc.scans)-1)]
				n++
				return list, nil
			}, tc.expected, func(time.Duration) {})
			if (err == nil) != tc.success || n != tc.attempts {
				t.Fatal(n, err)
			}
		})
	}
	n := 0
	_, err := waitForMSC(func() ([]DeviceSummary, error) {
		n++
		if n == 1 {
			return nil, errors.New("hotplug")
		}
		return []DeviceSummary{m}, nil
	}, 0, func(time.Duration) {})
	if err != nil || n != 2 {
		t.Fatal(n, err)
	}
	for _, pid := range []uint16{0xec2, 0xec3, 0xf53, 0xf54} {
		if !normalMSC([]DeviceSummary{m, dev(pid, false)}) || normalMSC([]DeviceSummary{dev(pid, false)}) {
			t.Fatal(pid)
		}
	}
	for _, more := range []uint16{PIDSenser, PIDMassA6700, PIDMassAlt, 0xfff} {
		if normalMSC([]DeviceSummary{m, dev(more, true)}) {
			t.Fatal(more)
		}
	}
	if normalMSC([]DeviceSummary{{VendorID: 1, ProductID: PIDMassA6700}}) {
		t.Fatal("unrelated vendor")
	}
}
