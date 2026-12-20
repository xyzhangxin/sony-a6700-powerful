//go:build !windows

package lock

import (
	"os"
	"syscall"
)

func isContention(err error) bool { return err == syscall.EWOULDBLOCK }

func lockFileExclusive(f *os.File) error {
	return syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
}

func unlockFile(f *os.File) error {
	return syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
}

func SyncDir(dir string) error {
	fd, err := syscall.Open(dir, syscall.O_RDONLY, 0)
	if err != nil {
		return err
	}
	defer syscall.Close(fd)
	return syscall.Fsync(fd)
}

func ensureLockPermissions(_ string) {}

func wrapLockOpenError(_ string, err error) error { return err }
