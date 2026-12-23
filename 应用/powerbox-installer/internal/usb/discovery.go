package usb

import (
	"errors"
	"fmt"
	"time"
)

// Only read descriptors. Never repeat a driver installation, an authentication
// attempt or a camera transaction. After driver installation require two fresh
// observations with the expected product and a usable driver.
func waitForMSC(scan func() ([]DeviceSummary, error), expected uint16, pause func(time.Duration)) (DeviceSummary, error) {
	tries := 6
	if expected != 0 {
		tries = 21
	}
	stable := 0
	var last error
	for i := 0; i < tries; i++ {
		if i > 0 {
			pause(250 * time.Millisecond)
		}
		devs, err := scan()
		if err != nil {
			stable = 0
			last = fmt.Errorf("读取 USB 设备列表失败：%w", err)
			continue
		}
		var found *DeviceSummary
		for j := range devs {
			d := &devs[j]
			if d.VendorID != SonyVendorID || InzoneBudsPIDs[d.ProductID] {
				continue
			}
			switch d.ProductID {
			case PIDSenser, PIDSenserAlt:
				return DeviceSummary{}, errors.New("相机仍处于 USB 服务模式，请先确认上次操作已结束")
			case PIDMassA6700, PIDMassAlt:
				if found != nil {
					return DeviceSummary{}, errors.New("检测到多台 Sony MSC 相机，请只连接一台")
				}
				found = d
			}
		}
		switch {
		case found == nil:
			stable = 0
			last = errors.New("未检测到大容量存储（MSC）相机，请检查 USB 模式和数据线")
		case expected == 0:
			return *found, nil
		case found.ProductID != expected:
			return DeviceSummary{}, errors.New("USB 设备型号已变化，请重新连接检测")
		case !found.DriverReady:
			stable = 0
			last = errors.New("Windows 驱动尚未就绪，请等待系统完成配置后再连接")
		default:
			stable++
			if stable == 2 {
				return *found, nil
			}
			last = errors.New("USB 设备刚重新出现，请稍后再连接")
		}
	}
	return DeviceSummary{}, last
}

// MSC return is only an observation, never permission to write.
func normalMSC(devices []DeviceSummary) bool {
	count := 0
	for _, d := range devices {
		if d.VendorID != SonyVendorID || InzoneBudsPIDs[d.ProductID] {
			continue
		}
		if d.ProductID != PIDMassA6700 {
			return false
		}
		count++
	}
	return count == 1
}
