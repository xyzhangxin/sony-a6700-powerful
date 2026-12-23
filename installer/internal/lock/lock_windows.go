//go:build windows

package lock

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"syscall"
	"unsafe"
)

var (
	modKernel32    = syscall.NewLazyDLL("kernel32.dll")
	procLockFileEx = modKernel32.NewProc("LockFileEx")
	procUnlockEx   = modKernel32.NewProc("UnlockFileEx")

	lockPermMu    sync.Mutex
	lockPermFixed = map[string]bool{}
)

const (
	lockfileExclusiveLock   = 0x00000002
	lockfileFailImmediately = 0x00000001
)

func isContention(err error) bool { return err == syscall.Errno(33) }

func lockFileExclusive(f *os.File) error {
	var ol syscall.Overlapped
	r1, _, err := procLockFileEx.Call(
		f.Fd(),
		uintptr(lockfileExclusiveLock|lockfileFailImmediately),
		0,
		1,
		0,
		uintptr(unsafe.Pointer(&ol)),
	)
	if r1 == 0 {
		return err
	}
	return nil
}

func unlockFile(f *os.File) error {
	var ol syscall.Overlapped
	r1, _, err := procUnlockEx.Call(
		f.Fd(),
		0,
		1,
		0,
		uintptr(unsafe.Pointer(&ol)),
	)
	if r1 == 0 {
		return err
	}
	return nil
}

func SyncDir(_ string) error {
	// NTFS does not support directory fsync via standard user-mode handles;
	// individual files are flushed with FlushFileBuffers via os.File.Sync().
	return nil
}

// ensureLockPermissions ensures that if PowerBoxInstaller is ever run elevated (Admin),
// the underlying user account (TokenUser SID, not just BUILTIN\Administrators) retains
// full control over the state directory and lock files so subsequent normal launches
// never hit Access is denied.
func ensureLockPermissions(dir string) {
	clean := filepath.Clean(dir)
	lockPermMu.Lock()
	if lockPermFixed[clean] {
		lockPermMu.Unlock()
		return
	}
	lockPermFixed[clean] = true
	lockPermMu.Unlock()

	sid, elevated := currentUserSIDIfElevated()
	if !elevated || sid == "" {
		return
	}
	cmd := exec.Command("icacls", clean, "/grant", "*"+sid+":(OI)(CI)(F)", "/T", "/Q")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	_ = cmd.Run()
}

func currentUserSIDIfElevated() (string, bool) {
	var tok syscall.Token
	proc, err := syscall.GetCurrentProcess()
	if err != nil {
		return "", false
	}
	if err := syscall.OpenProcessToken(proc, syscall.TOKEN_QUERY, &tok); err != nil {
		return "", false
	}
	defer tok.Close()

	var elevation uint32
	var outLen uint32
	const tokenElevationClass = 20
	if err := syscall.GetTokenInformation(tok, tokenElevationClass, (*byte)(unsafe.Pointer(&elevation)), uint32(unsafe.Sizeof(elevation)), &outLen); err != nil || elevation == 0 {
		return "", false
	}
	tu, err := tok.GetTokenUser()
	if err != nil || tu == nil || tu.User.Sid == nil {
		return "", true
	}
	sidStr, err := tu.User.Sid.String()
	if err != nil {
		return "", true
	}
	return sidStr, true
}

func wrapLockOpenError(path string, err error) error {
	if errors.Is(err, os.ErrPermission) {
		return fmt.Errorf("无法访问锁文件（%s）：权限不足，通常是之前以管理员身份运行工具所致；请右键「以管理员身份运行」一次 PowerBox 助手以自动修复权限，再正常打开（%v）", path, err)
	}
	return err
}
