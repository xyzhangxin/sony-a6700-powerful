package main

import (
	"encoding/json"
	"testing"
)

func TestDesktopWindowRequiresExplicitHandler(t *testing.T) {
	var ui desktopWindow
	for _, method := range []string{"check_host", "inspect", "execute", "restore_storage_driver", "submit_report", "page_view", "refresh_components", "open_url"} {
		if _, err := ui.dispatch(method, nil, nil); err == nil {
			t.Fatal(method)
		}
	}
	ui.handle = func(method string, p json.RawMessage, progress func(string)) (any, error) {
		progress("ready")
		return method + string(p), nil
	}
	var line string
	got, err := ui.dispatch("inspect", json.RawMessage("{}"), func(s string) { line = s })
	if err != nil || got != "inspect{}" || line != "ready" {
		t.Fatal(got, err, line)
	}
}
