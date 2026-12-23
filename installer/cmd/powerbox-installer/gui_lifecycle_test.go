package main

import (
	"sync"
	"testing"
	"time"
)

type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	c.now = c.now.Add(d)
	c.mu.Unlock()
}

func TestGUILifecycleSurvivesEdgeRelaunch(t *testing.T) {
	clk := &fakeClock{now: time.Date(2026, 12, 20, 21, 0, 0, 0, time.UTC)}
	life := newGUILifecycle(guiLifecycleConfig{
		StartupGrace:  45 * time.Second,
		LoadGrace:     15 * time.Second,
		CloseGrace:    3500 * time.Millisecond,
		ByeCloseGrace: 1500 * time.Millisecond,
		Now:           clk.Now,
	})

	// Launcher msedge.exe exits after 100ms while spawning --edge-skip-compat-layer-relaunch child.
	clk.Advance(100 * time.Millisecond)
	life.OnProcessExit()
	if life.shouldExit(clk.Now()) {
		t.Fatalf("server exited prematurely on Edge relaunch handoff")
	}

	// Relaunched Edge connects 800ms later.
	clk.Advance(800 * time.Millisecond)
	life.OnPageServed()
	clk.Advance(150 * time.Millisecond)
	life.OnStreamOpen()
	if life.shouldExit(clk.Now()) {
		t.Fatalf("server exited while SSE stream is open")
	}

	// User refreshes (F5): old stream closes + bye fires, new page/stream opens 300ms later.
	life.OnBye()
	life.OnStreamClose()
	clk.Advance(300 * time.Millisecond)
	if life.shouldExit(clk.Now()) {
		t.Fatalf("server exited during brief F5 reload grace window")
	}
	life.OnPageServed()
	life.OnStreamOpen()
	clk.Advance(10 * time.Second)
	if life.shouldExit(clk.Now()) {
		t.Fatalf("server exited after reload reconnected")
	}

	// User closes window while an RPC (e.g. flash write / UAC) is in flight.
	life.OnRPCStart()
	life.OnBye()
	life.OnStreamClose()
	clk.Advance(20 * time.Second)
	if life.shouldExit(clk.Now()) {
		t.Fatalf("server exited while active RPC was still in progress")
	}

	// RPC finishes -> exits cleanly once grace has elapsed.
	life.OnRPCEnd()
	if !life.shouldExit(clk.Now()) {
		t.Fatalf("server should exit once window is closed and RPC has finished")
	}
}

func TestGUILifecycleStartupTimeoutWithoutBrowser(t *testing.T) {
	clk := &fakeClock{now: time.Date(2026, 12, 20, 21, 0, 0, 0, time.UTC)}
	life := newGUILifecycle(guiLifecycleConfig{
		StartupGrace: 30 * time.Second,
		Now:          clk.Now,
	})

	life.OnProcessExit()
	clk.Advance(29 * time.Second)
	if life.shouldExit(clk.Now()) {
		t.Fatalf("exited before StartupGrace elapsed")
	}
	clk.Advance(1 * time.Second)
	if !life.shouldExit(clk.Now()) {
		t.Fatalf("failed to exit after StartupGrace elapsed")
	}
}
