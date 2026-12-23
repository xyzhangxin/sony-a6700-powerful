package lock

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
)

// Only enumerated values cross the UI / feedback boundary. Pending is never
// evidence that an interrupted operation can safely be replayed.
type Pending struct {
	State, Action                                 string
	Attempted, Verified, Identity, TargetReadback bool
	ExitUnconfirmed                               bool
}

func (p *Pending) Error() string {
	label := map[string]string{"started": "上次写入停在 STARTED", "missing": "上次写入缺少结果记录", "damaged": "上次写入结果无法解析", "uncertain": "上次写入结果不确定（UNCERTAIN）", "failed": "上次写入未成功"}[p.State]
	if label == "" {
		label = "上次写入未确认结束"
	}
	if p.Action == "migrate" {
		label = "迁移记录待核对。" + label
	}
	if p.ExitUnconfirmed {
		label += "。本机另有未确认退出服务的恢复记录（R30）"
	}
	return label + "。已暂停相机操作，请保持连接和供电，保留原记录并提交意见反馈。"
}

func localJSON(path string, out any) bool {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() > 2<<20 {
		return false
	}
	b, err := os.ReadFile(path)
	return err == nil && json.Unmarshal(b, out) == nil
}

func pending(dir, state string) error {
	p := &Pending{State: state, Action: "other"}
	var intent struct {
		Action   string
		Identity string `json:"identity_sha256"`
		Target   string `json:"carrier_sha256"`
	}
	var res struct {
		Attempted bool `json:"write_attempted"`
		Verified  bool
		File      *struct {
			SHA string `json:"sha256"`
			Err int64
		} `json:"setting_fl23_after"`
	}
	if localJSON(filepath.Join(dir, "write-intent.json"), &intent) {
		switch intent.Action {
		case "migrate", "install", "repair_upgrade", "recover_l1", "upgrade_1022", "uninstall":
			p.Action = intent.Action
		}
		p.Identity = len(intent.Identity) == 64
	}
	if localJSON(filepath.Join(dir, "result.json"), &res) {
		p.Attempted, p.Verified = res.Attempted, res.Verified
		p.TargetReadback = res.File != nil && res.File.Err == 0 && len(intent.Target) == 64 && res.File.SHA == intent.Target
	}
	// An older recovery's exit failure is only a local advisory, never a
	// device identity or a basis to release the journal.
	if p.Action == "migrate" && filepath.Base(filepath.Dir(dir)) == "powerbox-migrations" {
		entries, _ := os.ReadDir(filepath.Dir(dir))
		for i := len(entries) - 1; i >= 0; i-- {
			name := entries[i].Name()
			if !entries[i].IsDir() || name <= filepath.Base(dir) || !strings.Contains(name, "-reconcile-") {
				continue
			}
			var report struct{ Code string }
			if localJSON(filepath.Join(filepath.Dir(dir), name, "diagnostic.json"), &report) {
				p.ExitUnconfirmed = report.Code == "R30"
				break
			}
		}
	}
	return p
}

// LocalReview never starts a driver session or edits a journal.
func LocalReview(stateDir string) error {
	h, err := Acquire(stateDir, false)
	if err != nil {
		return err
	}
	defer h.Release()
	return GuardPendingTransactions(stateDir)
}
