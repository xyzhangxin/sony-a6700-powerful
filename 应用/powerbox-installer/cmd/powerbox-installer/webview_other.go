//go:build !darwin && !windows

package main

import (
	"errors"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
)

func runGUI(_ *migrator.Engine) error {
	return errors.New("GUI 仅支持 macOS 与 Windows，当前平台请使用 --cli 参数运行")
}
