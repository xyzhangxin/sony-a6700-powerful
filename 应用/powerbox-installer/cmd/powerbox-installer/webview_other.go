//go:build !darwin && !windows

package main

import (
	"errors"
)

func runGUI(_ desktopWindow) error {
	return errors.New("GUI 仅支持 macOS 与 Windows，当前平台请使用 --cli 参数运行")
}
