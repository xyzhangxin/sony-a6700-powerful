package main

import (
	"encoding/json"
	"errors"
	"os/exec"
	"runtime"
)

// The native shell owns the window only. A preview build has no device RPC handler.
type desktopWindow struct {
	title, html   string
	width, height int
	handle        func(string, json.RawMessage, func(string)) (any, error)
	shutdown      func()
}

func (w desktopWindow) dispatch(method string, params json.RawMessage, progress func(string)) (any, error) {
	if w.handle == nil {
		return nil, errors.New("调试窗口不支持设备或网络操作")
	}
	return w.handle(method, params, progress)
}

func openExternalURL(target string) error {
	switch runtime.GOOS {
	case "darwin":
		return exec.Command("/usr/bin/open", target).Start()
	case "windows":
		return exec.Command("rundll32", "url.dll,FileProtocolHandler", target).Start()
	default:
		return exec.Command("xdg-open", target).Start()
	}
}
