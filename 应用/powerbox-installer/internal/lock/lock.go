package lock

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

var ErrDeviceBusy = errors.New("相机访问权暂未释放，请稍后重试")

// DefaultStateDir matches Powerful6700's host_io.default_state_dir().
func DefaultStateDir() (string, error) {
	if custom := strings.TrimSpace(os.Getenv("A6700_STATE_DIR")); custom != "" {
		return custom, nil
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return "", err
	}
	switch runtime.GOOS {
	case "darwin":
		return filepath.Join(home, "Library", "Application Support", "sony-a6700-ftp"), nil
	case "windows":
		base := os.Getenv("LOCALAPPDATA")
		if base == "" {
			base = filepath.Join(home, "AppData", "Local")
		}
		return filepath.Join(base, "sony-a6700-ftp"), nil
	default:
		base := os.Getenv("XDG_STATE_HOME")
		if base == "" {
			base = filepath.Join(home, ".local", "state")
		}
		return filepath.Join(base, "sony-a6700-ftp"), nil
	}
}

// HostLockPath matches Powerful6700's host_io.host_lock_path().
func HostLockPath() (string, error) {
	dir, err := DefaultStateDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, ".assistant.lock"), nil
}

// MakeDirectory creates directories with private permissions and syncs parent directories.
func MakeDirectory(path string) error {
	var missing []string
	cur := filepath.Clean(path)
	for {
		info, err := os.Stat(cur)
		if err == nil {
			if !info.IsDir() {
				return fmt.Errorf("path exists and is not a directory: %s", cur)
			}
			break
		}
		if !os.IsNotExist(err) {
			return err
		}
		missing = append(missing, cur)
		parent := filepath.Dir(cur)
		if parent == cur {
			break
		}
		cur = parent
	}
	for i := len(missing) - 1; i >= 0; i-- {
		if err := os.Mkdir(missing[i], 0o700); err != nil && !os.IsExist(err) {
			return err
		}
		if err := SyncDir(filepath.Dir(missing[i])); err != nil {
			return err
		}
	}
	return nil
}

// WriteExclusiveBytes writes a new file exclusively, flushes to storage, and syncs its parent dir.
func WriteExclusiveBytes(path string, data []byte) error {
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return err
	}
	if _, err := f.Write(data); err != nil {
		_ = f.Close()
		return err
	}
	if err := f.Sync(); err != nil {
		_ = f.Close()
		return err
	}
	if err := f.Close(); err != nil {
		return err
	}
	return SyncDir(filepath.Dir(path))
}

// WriteExclusiveJSON writes pretty-printed JSON durably with O_EXCL.
func WriteExclusiveJSON(path string, v any) error {
	raw, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	raw = append(raw, '\n')
	return WriteExclusiveBytes(path, raw)
}

// AtomicWriteJSON atomically replaces a status/result file via tmp + fsync + rename + dir sync.
func AtomicWriteJSON(path string, v any) error {
	raw, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	raw = append(raw, '\n')
	tmp := path + ".tmp"
	f, err := os.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0o600)
	if err != nil {
		return err
	}
	if _, err := f.Write(raw); err != nil {
		_ = f.Close()
		_ = os.Remove(tmp)
		return err
	}
	if err := f.Sync(); err != nil {
		_ = f.Close()
		_ = os.Remove(tmp)
		return err
	}
	if err := f.Close(); err != nil {
		_ = os.Remove(tmp)
		return err
	}
	if err := os.Rename(tmp, path); err != nil {
		return err
	}
	return SyncDir(filepath.Dir(path))
}

// GuardPendingTransactions refuses new writes if an earlier write-intent lacks a verified terminal result.
func GuardPendingTransactions(stateDir string) error {
	patterns := []string{
		filepath.Join(stateDir, "runs", "*", "write-intent.json"),
		filepath.Join(stateDir, "package-installations", "*", "write-intent.json"),
		filepath.Join(stateDir, "powerbox-migrations", "*", "write-intent.json"),
	}
	for _, pat := range patterns {
		matches, err := filepath.Glob(pat)
		if err != nil {
			continue
		}
		for _, intentPath := range matches {
			runDir := filepath.Dir(intentPath)
			resultPath := filepath.Join(runDir, "result.json")
			raw, err := os.ReadFile(resultPath)
			if err != nil {
				return pending(runDir, "missing")
			}
			var res struct {
				Status           string `json:"status"`
				Verified         bool   `json:"verified"`
				RollbackVerified bool   `json:"rollback_verified"`
				NativeResult     *struct {
					Touched    int  `json:"touched"`
					RolledBack bool `json:"rolled_back"`
				} `json:"native_result"`
			}
			if err := json.Unmarshal(raw, &res); err != nil {
				return pending(runDir, "damaged")
			}
			safe := (res.Verified && (res.Status == "completed" || res.Status == "no-op" ||
				res.Status == "INSTALLED" || res.Status == "MIGRATED" || res.Status == "UNINSTALLED" ||
				res.Status == "ALREADY_INSTALLED" || res.Status == "CARRIER_UPDATED" || res.Status == "CORE_SLOTS_RESET" ||
				res.Status == "L1_RECOVERED" || res.Status == "L1_ALREADY_CLEAR")) ||
				(res.Status == "rolled-back" && ((res.NativeResult != nil && res.NativeResult.RolledBack) || res.RollbackVerified)) ||
				(res.Status == "rejected" && res.NativeResult != nil && res.NativeResult.Touched == 0)
			if !safe {
				state := "unverified"
				switch res.Status {
				case "STARTED":
					state = "started"
				case "UNCERTAIN":
					state = "uncertain"
				case "ERROR", "BLOCKED":
					state = "failed"
				}
				return pending(runDir, state)
			}
		}
	}
	return nil
}

// Handle holds both host-level and per-state-dir exclusive locks.
type Handle struct {
	files []*os.File
}

// Acquire acquires the shared host lock and per-directory lock non-blockingly.
func Acquire(stateDir string, checkPending bool) (*Handle, error) {
	hostPath, err := HostLockPath()
	if err != nil {
		return nil, err
	}
	paths := []string{hostPath}
	dirLock := filepath.Join(stateDir, "device.lock")
	if filepath.Clean(dirLock) != filepath.Clean(hostPath) {
		paths = append(paths, dirLock)
	}
	h := &Handle{}
	for _, p := range paths {
		if err := MakeDirectory(filepath.Dir(p)); err != nil {
			h.Release()
			return nil, err
		}
		ensureLockPermissions(filepath.Dir(p))
		f, err := os.OpenFile(p, os.O_RDWR|os.O_CREATE, 0o600)
		if err != nil {
			h.Release()
			return nil, wrapLockOpenError(p, err)
		}
		if err := lockFileExclusive(f); err != nil {
			_ = f.Close()
			h.Release()
			if isContention(err) {
				return nil, ErrDeviceBusy
			}
			return nil, fmt.Errorf("无法锁定相机访问权限：%w", err)
		}
		h.files = append(h.files, f)
	}
	if checkPending {
		if err := GuardPendingTransactions(stateDir); err != nil {
			h.Release()
			return nil, err
		}
	}
	return h, nil
}

// Release releases all held locks without unlinking lock files (preserving inode identity).
func (h *Handle) Release() {
	if h == nil {
		return
	}
	for i := len(h.files) - 1; i >= 0; i-- {
		_ = unlockFile(h.files[i])
		_ = h.files[i].Close()
	}
	h.files = nil
}
