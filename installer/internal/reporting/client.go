// Package reporting implements the existing Powerful6700 Cloud v1 contract.
// Raw USB logs, error strings, device identity and backup files never enter a request.
package reporting

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
)

const endpoint = "https://powerful6700-api.susukele.com/v1/"
const maxEvents = 256

type object = map[string]any
type Settings struct {
	Usage     bool `json:"usage"`
	Automatic bool `json:"automatic"`
}
type envelope struct {
	ID, Token string
	Body      []byte
}
type saved struct {
	Settings
	Install, Secret string
	Queue           []envelope
	Pending         *envelope
	Details         []byte `json:",omitempty"`
	Receipt         string
	RetryAt         int64
	UsageRetryAt    int64
	DefaultUsage    bool
}
type Client struct {
	mu            sync.Mutex
	path, version string
	offline       bool
	state         saved
	http          *http.Client
	sending       bool
	autoID        string
	formMu        sync.Mutex
	form          *formRetry
	draining      bool
	lastPage      string
	host          []string
	hostFailure   string
}

func uuid() string {
	b := make([]byte, 16)
	rand.Read(b)
	b[6] = b[6]&15 | 64
	b[8] = b[8]&63 | 128
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[:4], b[4:6], b[6:8], b[8:10], b[10:])
}
func token() string { b := make([]byte, 32); rand.Read(b); return hex.EncodeToString(b) }
func platform() string {
	if runtime.GOOS == "darwin" {
		return "macos"
	}
	return runtime.GOOS
}
func arch() string {
	if runtime.GOARCH == "amd64" {
		return "x64"
	}
	return runtime.GOARCH
}
func New(dir, version string, offline bool) *Client {
	c := &Client{path: filepath.Join(dir, "pba-privacy.json"), version: version, offline: offline, http: &http.Client{
		Timeout: 8 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
	if raw, err := os.ReadFile(c.path); err == nil {
		var s saved
		if json.Unmarshal(raw, &s) == nil && len(s.Queue) <= maxEvents {
			c.state = s
		}
	} else if os.IsNotExist(err) {
		// Only a missing preferences file means a new installation.
		c.state.Usage = true
		c.state.Automatic = true
		c.state.DefaultUsage = true
	}
	return c
}
func (c *Client) save() error {
	if err := lock.MakeDirectory(filepath.Dir(c.path)); err != nil {
		return err
	}
	return lock.AtomicWriteJSON(c.path, c.state)
}
func (c *Client) Configure(p Settings) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	old := c.state
	if old.Usage != p.Usage {
		c.state.DefaultUsage = false
	}
	c.state.Settings = p
	if !p.Usage {
		c.state.Queue = nil
		c.state.UsageRetryAt = 0
		c.lastPage = ""
	}
	if err := c.save(); err != nil {
		c.state = old
		return errors.New("未能保存统计与诊断偏好")
	}
	if !p.Automatic {
		c.autoID = ""
	}
	return nil
}
func (c *Client) Info() object {
	c.mu.Lock()
	defer c.mu.Unlock()
	s := c.state
	v := object{"usage": s.Usage, "automatic": s.Automatic, "offline": c.offline, "receipt": s.Receipt, "sending": c.sending || c.autoID != ""}
	if s.Pending != nil {
		v["preview"] = string(s.Pending.Body)
		if len(s.Details) > 0 {
			var preview map[string]json.RawMessage
			if json.Unmarshal(s.Pending.Body, &preview) == nil && preview != nil && json.Valid(s.Details) {
				preview["report.json"] = s.Details
				raw, _ := json.Marshal(preview)
				v["preview"] = string(raw)
			}
		}
		v["id"] = s.Pending.ID
	}
	return v
}
func (c *Client) post(route string, e envelope) (int, error) {
	req, err := http.NewRequest("POST", endpoint+route, bytes.NewReader(e.Body))
	if err != nil {
		return 0, err
	}
	if artifactRoute(route) {
		req.Header.Set("Content-Type", "application/zip")
	} else {
		req.Header.Set("Content-Type", "application/json")
	}
	req.Header.Set("X-Delete-Token", e.Token)
	resp, err := c.http.Do(req)
	if err != nil {
		return 0, errors.New("网络不可用，接收结果待确认")
	}
	defer resp.Body.Close()
	var ack struct {
		Status   string
		Artifact string
		Bytes    int
		SHA      string `json:"sha256"`
		Accepted bool
		Feedback string `json:"feedback_id"`
		Event    string `json:"event_id"`
	}
	if resp.StatusCode == 429 {
		var seconds int
		if _, err := fmt.Sscanf(resp.Header.Get("Retry-After"), "%d", &seconds); err != nil || seconds < 1 {
			seconds = 60
		}
		return min(seconds, 86400), errors.New("服务限流，请稍后重试")
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 4097))
	if (resp.StatusCode != 200 && resp.StatusCode != 201) || err != nil || len(raw) > 4096 || json.Unmarshal(raw, &ack) != nil ||
		(artifactRoute(route) && (ack.Feedback != e.ID || ack.Status != "received" || ack.Artifact != "zip" || ack.Bytes != len(e.Body) || ack.SHA != artifactHash(e.Body))) ||
		(route == "feedback" && (ack.Feedback != e.ID || ack.Status != "received")) ||
		(route == "telemetry/events" && (!ack.Accepted || ack.Event != e.ID)) {
		return 0, errors.New("服务未确认接收，请保留本地记录")
	}
	return 0, nil
}
func (c *Client) Upload(id string, automatic bool) (string, error) {
	c.mu.Lock()
	s := &c.state
	if c.offline || c.sending || s.Pending == nil || s.Pending.ID != id || automatic && (!s.Automatic || c.autoID != id) || time.Now().Unix() < s.RetryAt {
		c.mu.Unlock()
		return "", errors.New("请检查网络、发送状态及报告编号后稍后重试")
	}
	if s.Receipt != "" {
		receipt := s.Receipt
		c.mu.Unlock()
		return receipt, nil
	}
	e := *s.Pending
	details := s.Details
	c.sending = true
	c.mu.Unlock()
	wait, err := c.sendReport(e, details)
	c.mu.Lock()
	defer c.mu.Unlock()
	c.sending = false
	if wait > 0 {
		s.RetryAt = time.Now().Unix() + int64(wait)
	}
	if err == nil && s.Pending != nil && s.Pending.ID == e.ID {
		s.Receipt = e.ID
	}
	if wait > 0 || c.autoID == e.ID {
		c.autoID = ""
	}
	if s.Automatic && s.Pending != nil && s.Pending.ID == c.autoID && s.Pending.ID != e.ID && wait == 0 {
		go c.Upload(s.Pending.ID, true)
	}
	if saveErr := c.save(); saveErr != nil && err == nil {
		return e.ID, errors.New("已接收，未能在本地记录反馈编号 " + e.ID)
	}
	if err != nil {
		return "", err
	}
	return e.ID, nil
}
func (c *Client) Page(name string) {
	switch name {
	case "prepare", "features", "progress", "result":
	default:
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if name == c.lastPage {
		return
	}
	c.lastPage = name
	c.enqueue("page_view", "page", name)
}
func (c *Client) enqueue(kind, key, val string) {
	s := &c.state
	if !s.Usage || c.offline {
		return
	}
	if s.Install == "" || s.Secret == "" {
		s.Install = uuid()
		s.Secret = token()
	}
	id := uuid()
	notice := "usage-v1"
	if s.DefaultUsage {
		notice = "usage-default-on-v1"
	}
	raw, _ := json.Marshal(object{"schema_version": 1, "installation_id": s.Install, "app_version": c.version, "platform": platform(), "arch": arch(),
		"channel": "stable", "consent_version": notice, "event_id": id, "kind": kind, key: val})
	if len(s.Queue) < maxEvents {
		s.Queue = append(s.Queue, envelope{id, s.Secret, raw})
	}
	if c.save() != nil || c.draining || time.Now().Unix() < s.UsageRetryAt {
		return
	}
	c.draining = true
	go c.drain()
}
func (c *Client) drain() {
	c.mu.Lock()
	defer c.mu.Unlock()
	defer func() { c.draining = false }()
	for c.state.Usage && len(c.state.Queue) > 0 {
		e := c.state.Queue[0]
		c.mu.Unlock()
		wait, err := c.post("telemetry/events", e)
		c.mu.Lock()
		if !c.state.Usage || len(c.state.Queue) == 0 || c.state.Queue[0].ID != e.ID {
			return
		}
		if err != nil {
			c.state.UsageRetryAt = time.Now().Unix() + int64(max(wait, 30))
			_ = c.save()
			return
		}
		c.state.Queue = c.state.Queue[1:]
		if c.save() != nil {
			return
		}
	}
}

var flField = regexp.MustCompile("FL23 扇区 ([0-9]{1,2}) 偏移 ([0-9]{1,3}) ")
var audioField = regexp.MustCompile(`setting_audio_signals 双槽不一致 \(([0-3]) != ([0-3])\)`)

func classify(raw string) (string, string) {
	if m := flField.FindStringSubmatch(raw); m != nil {
		return "guard_mismatch", "fl23_sector_" + m[1] + "_offset_" + m[2]
	}
	if m := audioField.FindStringSubmatch(raw); m != nil {
		return "guard_mismatch", "audio_signals_" + m[1] + "_" + m[2]
	}
	for _, p := range [][3]string{
		{"回读", "readback_failed", "readback"}, {"服务退出", "service_exit_unconfirmed", "exit"},
		{"自定义快门声菜单", "guard_mismatch", "sound_menu"}, {"已有功能数据", "guard_mismatch", "plugin_profile"}, {"未确认结束的前序写入", "record_failed", "pending_transaction"}, {"前序写入结果文件损坏", "record_failed", "pending_damaged"}, {"未闭合", "record_failed", "pending_transaction"}, {"占用", "device_busy", "busy"},
		{"未检测到", "device_missing", "not_found"}, {"多台", "device_busy", "multiple"}, {"服务模式", "device_busy", "service_mode"},
		{"权限", "permission_denied", "permission"}, {"授权", "permission_denied", "permission"}, {"认证", "authentication_failed", "authentication"},
		{"断开", "usb_disconnected", "disconnect"}, {"USB 设备列表", "unknown", "usb_scan"}, {"USB 列表", "unknown", "usb_scan"},
		{"驱动", "driver_required", "driver"}, {"超时", "usb_timeout", "timeout"}, {"timeout", "usb_timeout", "timeout"},
		{"身份", "guard_mismatch", "identity"}, {"FL23", "guard_mismatch", "fl23"}, {"固件", "guard_mismatch", "firmware"},
		{"重启未确认", "unknown", "restart_unconfirmed"}, {"设置", "guard_mismatch", "settings"}, {"保存", "guard_mismatch", "settings"}, {"备份", "guard_mismatch", "backup"}} {
		if strings.Contains(raw, p[0]) {
			return p[1], p[2]
		}
	}
	return "unknown", "operation"
}

// Record is called after the camera method returns and its lock is released.
// The diagnostic is constructed field-by-field. No arbitrary string is serialized.
func (c *Client) Record(action string, ins *migrator.InspectResult, res *migrator.ExecuteResult, opErr error, start time.Time, version, sha string, trace *Trace) {
	c.mu.Lock()
	defer c.mu.Unlock()
	cloudAction, metric := "inspect", "inspect"
	switch action {
	case "install", "migrate":
		cloudAction, metric = "unlock", "unlock"
	case "recover_l1", "repair_upgrade", "upgrade_1022":
		cloudAction, metric = "update", "restore"
	case "check_host":
	case "refresh_components", "startup_components":
		cloudAction, metric = "update", "restore"
	case "restore_storage_driver":
		cloudAction, metric = "diagnose", "restore"
	case "journal":
		cloudAction = "diagnose"
	case "inspect":
	default:
		return
	}
	msg := ""
	status, phase := "error", "connect"
	if ins != nil {
		phase = "inspect"
		if ins.RecommendedAction == "prepare_required" {
			status, phase, msg = "blocked", "prepare_settings", "设置"
		}
		if ins.Mode == migrator.ModeBlocked {
			status = "blocked"
			msg = ins.BlockReason
			if msg == "" {
				msg = "固件"
			}
		}
		if ins.CleanupWarning != "" {
			phase = "exit"
			msg = "服务退出"
		}
	}
	if res != nil {
		phase = "execute"
		if res.Verified && opErr == nil {
			status = "verified"
		} else if res.Status == "UNCERTAIN" {
			status = "uncertain"
		} else if res.Status == "BLOCKED" {
			status = "blocked"
		}
		if res.CleanupWarning != "" {
			phase = "exit"
			msg = "服务退出"
		}
		if res.DriverRestoreWarning != "" && msg == "" {
			phase = "exit"
			msg = "驱动"
		}
		if res.Verified && res.RestartRequired && !res.ColdRebootTriggered && msg == "" {
			msg, phase = "重启未确认", "restart"
		}
		if res.Verified && res.WriteAttempted && opErr == nil {
			c.enqueue("flash_success", "action", metric)
		}
	}
	if opErr != nil {
		msg = opErr.Error()
	}
	if msg == "" {
		return
	}
	// Background feed availability is distinct from user operations.
	if action != "startup_components" {
		c.enqueue("operation_error", "action", metric)
	}
	if action == "startup_components" && c.state.Pending != nil && c.state.Receipt == "" {
		return
	}
	code, reason := classify(msg)
	if trace == nil {
		trace = &Trace{start: start}
	}
	var pending *lock.Pending
	if errors.As(opErr, &pending) {
		status, phase, code, reason = "blocked", "environment", "record_failed", "pending_"+pending.State
		trace.add("prior."+pending.Action, phase, "observed")
		values := map[string]int64{}
		for k, v := range map[string]bool{"write_attempted": pending.Attempted, "verified": pending.Verified, "identity_recorded": pending.Identity, "target_readback": pending.TargetReadback, "recovery_exit_unconfirmed": pending.ExitUnconfirmed} {
			values[k] = 0
			if v {
				values[k] = 1
			}
		}
		trace.Details.Add(legacy.Check{Scope: "journal", Kind: pending.Action, State: pending.State, Values: values})
	} else if trace.phase != "" && opErr != nil {
		phase = trace.phase
	}
	if action == "refresh_components" || action == "startup_components" {
		phase = "environment"
		if trace.issue != "" {
			reason = trace.issue
			code = "unknown"
		}
	} else if action != "journal" {
		host := make([]object, 0, len(c.host))
		for _, flag := range c.host {
			host = append(host, object{"step_id": "pba." + flag, "phase": "environment", "status": "observed", "source": "core", "elapsed_ms": 0})
		}
		trace.events = append(host, trace.events...)
	}
	if action == "check_host" {
		reason = trace.issue
		if reason != "scan_error" {
			code = "device_busy"
			status = "blocked"
		}
	}
	if m := usbFailure.FindStringSubmatch(msg); m != nil {
		trace.add("usb.libusb"+strings.ReplaceAll(m[1], " ", "_")+".err_"+m[2], phase, "failed")
		if code == "unknown" {
			switch m[2] {
			case "3":
				code, reason = "permission_denied", "permission"
			case "4":
				code, reason = "usb_disconnected", "disconnect"
			case "6":
				code, reason = "device_busy", "busy"
			case "7":
				code, reason = "usb_timeout", "timeout"
			}
		}
	}
	if m := macOpenFailure.FindStringSubmatch(msg); m != nil {
		trace.add("usb.open.err_"+m[1], phase, "failed")
	}
	if ins != nil {
		trace.inspect(ins, true)
	} else if pre := trace.Details.Preflight; pre != nil {
		trace.inspect(pre, false)
	}
	if res != nil {
		trace.execution(res)
	}
	step := "pba." + action + "." + reason
	trace.add(action+"."+reason, phase, "failed")
	operation := uuid()
	c.state.Details = trace.report(operation, sha)
	if len(c.state.Details) > 0 {
		trace.events = append(trace.events, object{"step_id": fmt.Sprintf("pba.details.checks_%d.transactions_%d", len(trace.Details.Checks), len(trace.Details.Transactions)), "phase": phase, "status": "observed", "source": "core", "elapsed_ms": min(max(0, time.Since(start).Milliseconds()), 604800000)})
	}
	events := trace.events
	diag := object{"app_version": c.version, "core_version": version, "platform": platform(), "arch": arch(), "channel": "stable", "operation_id": operation,
		"action": cloudAction, "transaction_status": status, "error_code": code, "stage_id": step, "package_set_sha256": sha, "packages": []object{}, "events": events}
	id := uuid()
	body, _ := json.Marshal(object{"schema_version": 1, "feedback_id": id, "consent_version": "feedback-v1", "description": "PowerBox Assistant · " + step, "diagnostic": diag})
	c.state.Pending = &envelope{id, token(), body}
	c.state.Receipt = ""
	c.autoID = ""
	if c.save() == nil && c.state.Automatic && !c.offline && time.Now().Unix() >= c.state.RetryAt {
		c.autoID = id
		if !c.sending {
			go c.Upload(id, true)
		}
	}
}
