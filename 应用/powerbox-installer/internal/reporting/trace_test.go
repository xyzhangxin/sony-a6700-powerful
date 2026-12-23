package reporting

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

func TestDefaultUsageAndDiagnosticTrace(t *testing.T) {
	dir := t.TempDir()
	c := New(dir, "1.1.0", false)
	m := &fakeCloud{}
	c.http.Transport = m
	if c.Info()["usage"] != true || c.Info()["automatic"] != true {
		t.Fatal("wrong default")
	}
	c.Page("prepare")
	waitFor(t, c, func() bool { return !c.draining })
	if len(m.posts) != 1 || !strings.Contains(m.posts[0], "usage-default-on-v1") {
		t.Fatal("missing default notice")
	}
	if err := c.Configure(Settings{}); err != nil {
		t.Fatal(err)
	}
	c = New(dir, "1.1.0", false)
	c.http.Transport = m
	c.Page("result")
	if c.Info()["usage"] != false {
		t.Fatal("forgot opt out")
	}
	e, err := migrator.NewEngine(nil, dir)
	if err != nil {
		t.Fatal(err)
	}
	e.ComponentStatus = "已验证 17"
	start := time.Now()
	c.Host(e, usb.AccessCheck{}, nil, false, start)
	if _, ok := c.Info()["preview"]; ok {
		t.Fatal("unplugged is not a failure")
	}
	c.Host(e, usb.AccessCheck{}, errors.New("private hostname"), false, start)
	scan := c.Info()["preview"].(string)
	c.Host(e, usb.AccessCheck{}, errors.New("private hostname"), false, start)
	if scan != c.Info()["preview"] {
		t.Fatal("repeated poll overwrote diagnostic")
	}
	c.Host(e, usb.AccessCheck{ReadyToConnect: true, DriverReady: true, Devices: []usb.DeviceSummary{{VendorID: usb.SonyVendorID, ProductID: usb.PIDMassA6700, SerialSHA256: "private", Driver: "private", Product: "private"}}}, nil, false, start)
	tr := Begin(e, start)
	progress := tr.Progress(nil)
	progress("正在打开相机 USB 接口 private")
	progress("private location")
	progress("正在读取相机状态…")
	ins := &migrator.InspectResult{Mode: migrator.ModeLegacyPowerful, RecommendedAction: "prepare_required", ProductName: "private", IdentitySHA256: "private", RunDirectory: "private", CloseChecks: &legacy.CloseCheckReport{Rows: []legacy.CloseCheckRow{{ID: "sound", Status: "blocked", ReasonCode: "silent_audio_extended", Reason: "private"}, {ID: "private", Status: "blocked"}}}}
	c.Record("inspect", ins, nil, nil, start, "1.1.0", e.Store.BundleSHA256, tr)
	detail := c.Info()["preview"].(string)
	for _, tag := range []string{"components.rev_17", "usb.pid_0e76", "driver.ready", "open_usb", "read_state", "silent_audio_extended", "prepare_settings"} {
		if !strings.Contains(detail, tag) {
			t.Fatal(tag)
		}
	}
	e.ComponentIssue = "index_http_404"
	c.Update(e, nil, start, true)
	if c.Info()["preview"] != detail {
		t.Fatal("background failure replaced camera report")
	}
	c.Update(e, nil, start, false)
	update := c.Info()["preview"].(string)
	if !strings.Contains(update, "index_http_404") {
		t.Fatal("wrong update diagnostic")
	}
	res := &migrator.ExecuteResult{WriteAttempted: true, Status: "UNCERTAIN", CleanupWarning: "private", RunDirectory: "private"}
	tr = Begin(e, start)
	tr.Progress(nil)("正在原子写入 PowerBox private")
	c.Record("install", nil, res, errors.New("回读失败 private"), start, "1.1.0", e.Store.BundleSHA256, tr)
	write := c.Info()["preview"].(string)
	if !strings.Contains(write, "readback_failed") || !strings.Contains(write, "write_attempted.yes") {
		t.Fatal("missing checkpoint")
	}
	fixtures := []string{m.posts[0], scan, detail, update, write}
	for _, row := range fixtures {
		if strings.Contains(row, "private") {
			t.Fatal("sensitive string")
		}
	}
	if len(m.posts) != 1 {
		t.Fatal("automatic reports or events without permission")
	}
	if p := os.Getenv("PBA_SYNTHETIC_REPORTS"); p != "" {
		if err := os.WriteFile(p+".details", []byte(strings.Join(fixtures, "\n")), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := c.Configure(Settings{Usage: true}); err != nil {
		t.Fatal(err)
	}
	c.Page("features")
	waitFor(t, c, func() bool { return !c.draining })
	if len(m.posts) != 2 || !strings.Contains(m.posts[1], "usage-v1") {
		t.Fatal("explicit opt-in not recorded")
	}
	if err := os.WriteFile(filepath.Join(dir, "pba-privacy.json"), []byte("{"), 0600); err != nil {
		t.Fatal(err)
	}
	if New(dir, "1.1.0", false).Info()["usage"] != false {
		t.Fatal("corrupt file enabled usage")
	}
}

func TestUSBFailureAndUploadScope(t *testing.T) {
	c := New(t.TempDir(), "1.1.0", false)
	m := &fakeCloud{}
	c.http.Transport = m
	if err := c.Configure(Settings{}); err != nil {
		t.Fatal(err)
	}
	record := func(err error, res *migrator.ExecuteResult) {
		c.Record("install", nil, res, err, time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
	}
	record(errors.New("libusb bulk read failed: -7 private"), nil)
	preview := c.Info()["preview"].(string)
	if !strings.Contains(preview, "usb.libusb_bulk_read.err_7") || !strings.Contains(preview, "usb_timeout") || strings.Contains(preview, "private") {
		t.Fatal(preview)
	}
	if err := c.Configure(Settings{Automatic: true}); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Upload(c.Info()["id"].(string), true); err == nil || len(m.posts) != 0 {
		t.Fatal("retroactive automatic upload")
	}
	if err := c.Configure(Settings{Usage: true}); err != nil {
		t.Fatal(err)
	}
	record(nil, &migrator.ExecuteResult{Verified: true})
	record(nil, &migrator.ExecuteResult{Verified: true, WriteAttempted: true, RestartRequired: true})
	waitFor(t, c, func() bool { return !c.draining })
	if len(m.posts) != 2 || !strings.Contains(m.posts[0], "flash_success") || !strings.Contains(m.posts[1], "operation_error") {
		t.Fatal(m.posts)
	}
	preview = c.Info()["preview"].(string)
	if !strings.Contains(preview, `"transaction_status":"verified"`) || !strings.Contains(preview, "restart_unconfirmed") {
		t.Fatal(preview)
	}
}

func TestUsageBackoffDoesNotBlockFeedback(t *testing.T) {
	c := New(t.TempDir(), "1.1.0", false)
	// Exercise the manual upload path without racing a default-on automatic submission.
	if err := c.Configure(Settings{Usage: true, Automatic: false}); err != nil {
		t.Fatal(err)
	}
	m := &fakeCloud{fail: true}
	c.http.Transport = m
	c.Page("prepare")
	waitFor(t, c, func() bool { return !c.draining })
	if c.state.UsageRetryAt == 0 {
		t.Fatal("usage backoff missing")
	}
	m.fail = false
	c.Record("inspect", nil, nil, errors.New("未检测到相机"), time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
	if _, err := c.Upload(c.Info()["id"].(string), false); err != nil {
		t.Fatal(err)
	}
	if len(m.posts) != 2 {
		t.Fatal(len(m.posts))
	}
}
