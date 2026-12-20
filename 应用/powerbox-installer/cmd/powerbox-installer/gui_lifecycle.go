package main

import (
	"sync"
	"time"
)

type guiLifecycleConfig struct {
	StartupGrace  time.Duration
	LoadGrace     time.Duration
	CloseGrace    time.Duration
	ByeCloseGrace time.Duration
	PollInterval  time.Duration
	Now           func() time.Time
}

func defaultGUILifecycleConfig() guiLifecycleConfig {
	return guiLifecycleConfig{
		StartupGrace:  45 * time.Second,
		LoadGrace:     15 * time.Second,
		CloseGrace:    5 * time.Second,
		ByeCloseGrace: 1500 * time.Millisecond,
		PollInterval:  200 * time.Millisecond,
		Now:           time.Now,
	}
}

// guiLifecycle tracks browser-backed GUI sessions so an early launcher process exit
// (such as Microsoft Edge's --edge-skip-compat-layer-relaunch handoff) never tears down
// the local HTTP server before the visible window connects, while still exiting promptly
// once the window is closed and all in-flight RPCs complete.
type guiLifecycle struct {
	cfg guiLifecycleConfig

	mu             sync.Mutex
	startedAt      time.Time
	lastActivity   time.Time
	disconnectedAt time.Time
	everLoaded     bool
	everStreamed   bool
	openStreams    int
	activeRPCs     int
	byeSeen        bool
	processExited  bool
	notifyCh       chan struct{}
}

func newGUILifecycle(cfg guiLifecycleConfig) *guiLifecycle {
	def := defaultGUILifecycleConfig()
	if cfg.StartupGrace <= 0 {
		cfg.StartupGrace = def.StartupGrace
	}
	if cfg.LoadGrace <= 0 {
		cfg.LoadGrace = def.LoadGrace
	}
	if cfg.CloseGrace <= 0 {
		cfg.CloseGrace = def.CloseGrace
	}
	if cfg.ByeCloseGrace <= 0 {
		cfg.ByeCloseGrace = def.ByeCloseGrace
	}
	if cfg.PollInterval <= 0 {
		cfg.PollInterval = def.PollInterval
	}
	if cfg.Now == nil {
		cfg.Now = def.Now
	}
	now := cfg.Now()
	return &guiLifecycle{
		cfg:          cfg,
		startedAt:    now,
		lastActivity: now,
		notifyCh:     make(chan struct{}, 1),
	}
}

func (l *guiLifecycle) notify() {
	select {
	case l.notifyCh <- struct{}{}:
	default:
	}
}

func (l *guiLifecycle) OnPageServed() {
	l.mu.Lock()
	now := l.cfg.Now()
	l.everLoaded = true
	l.byeSeen = false
	l.lastActivity = now
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) OnActivity() {
	l.mu.Lock()
	l.lastActivity = l.cfg.Now()
	l.mu.Unlock()
}

func (l *guiLifecycle) OnStreamOpen() {
	l.mu.Lock()
	now := l.cfg.Now()
	l.everLoaded = true
	l.everStreamed = true
	l.openStreams++
	l.byeSeen = false
	l.disconnectedAt = time.Time{}
	l.lastActivity = now
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) OnStreamClose() {
	l.mu.Lock()
	now := l.cfg.Now()
	if l.openStreams > 0 {
		l.openStreams--
	}
	l.lastActivity = now
	if l.openStreams == 0 && l.disconnectedAt.IsZero() {
		l.disconnectedAt = now
	}
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) OnBye() {
	l.mu.Lock()
	now := l.cfg.Now()
	l.byeSeen = true
	if l.openStreams == 0 && l.disconnectedAt.IsZero() {
		l.disconnectedAt = now
	}
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) OnRPCStart() {
	l.mu.Lock()
	l.activeRPCs++
	l.lastActivity = l.cfg.Now()
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) OnRPCEnd() {
	l.mu.Lock()
	now := l.cfg.Now()
	if l.activeRPCs > 0 {
		l.activeRPCs--
	}
	l.lastActivity = now
	if l.activeRPCs == 0 && l.everStreamed && l.openStreams == 0 && l.disconnectedAt.IsZero() {
		l.disconnectedAt = now
	}
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) OnProcessExit() {
	l.mu.Lock()
	l.processExited = true
	l.mu.Unlock()
	l.notify()
}

func (l *guiLifecycle) shouldExit(now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()

	if l.activeRPCs > 0 {
		return false
	}
	if l.everStreamed {
		if l.openStreams > 0 {
			return false
		}
		if l.disconnectedAt.IsZero() {
			return false
		}
		grace := l.cfg.CloseGrace
		if l.byeSeen {
			grace = l.cfg.ByeCloseGrace
		}
		return now.Sub(l.disconnectedAt) >= grace
	}
	if l.everLoaded {
		if l.byeSeen && !l.disconnectedAt.IsZero() && now.Sub(l.disconnectedAt) >= l.cfg.ByeCloseGrace {
			return true
		}
		return now.Sub(l.lastActivity) >= l.cfg.LoadGrace
	}
	return now.Sub(l.startedAt) >= l.cfg.StartupGrace
}

func (l *guiLifecycle) Wait() {
	ticker := time.NewTicker(l.cfg.PollInterval)
	defer ticker.Stop()
	for {
		if l.shouldExit(l.cfg.Now()) {
			return
		}
		select {
		case <-l.notifyCh:
		case <-ticker.C:
		}
	}
}
