package lock

import (
	"context"
	"os/exec"
	"runtime"
	"strings"
	"time"
)

// BenchPresent only identifies a known open file for UI guidance. It never grants access.
func BenchPresent() bool {
	if runtime.GOOS != "darwin" {
		return false
	}
	path, err := HostLockPath()
	if err != nil {
		return false
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, "/usr/sbin/lsof", "-nP", "-Fc", path).Output()
	if err != nil {
		return false
	}
	for _, line := range strings.Split(string(out), "\n") {
		if line == "ca6700-validator" {
			return true
		}
	}
	return false
}
