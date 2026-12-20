//go:build windows

package main

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/web"
)

func validSessionToken(got, want string) bool {
	return len(got) > 0 && subtle.ConstantTimeCompare([]byte(got), []byte(want)) == 1
}

// runGUI starts an ephemeral 127.0.0.1 loopback server protected by a random 256-bit
// per-session token (zero unauthenticated access, zero persistent service) and opens
// a dedicated Microsoft Edge app window (falling back to the default browser).
func runGUI(eng *migrator.Engine) error {
	tokBytes := make([]byte, 32)
	if _, err := rand.Read(tokBytes); err != nil {
		return err
	}
	token := hex.EncodeToString(tokBytes)

	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return err
	}
	defer ln.Close()
	addr := ln.Addr().String()

	var logMu sync.Mutex
	var logs []string
	life := newGUILifecycle(defaultGUILifecycleConfig())

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" || !validSessionToken(r.URL.Query().Get("t"), token) {
			http.Error(w, "forbidden", http.StatusForbidden)
			return
		}
		life.OnPageServed()
		html := strings.Replace(
			web.BundledHTML(),
			"<script>",
			fmt.Sprintf("<script>window.__PB_TOKEN__=%q;", token),
			1,
		)
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		_, _ = w.Write([]byte(html))
	})

	mux.HandleFunc("/api/lifecycle", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		if !validSessionToken(r.URL.Query().Get("t"), token) {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		flusher, ok := w.(http.Flusher)
		if !ok {
			http.Error(w, "streaming unsupported", http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Connection", "keep-alive")
		w.Header().Set("X-Accel-Buffering", "no")
		life.OnStreamOpen()
		defer life.OnStreamClose()

		if _, err := fmt.Fprint(w, ": connected\n\n"); err != nil {
			return
		}
		flusher.Flush()

		ticker := time.NewTicker(5 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-r.Context().Done():
				return
			case <-ticker.C:
				life.OnActivity()
				if _, err := fmt.Fprint(w, ": ping\n\n"); err != nil {
					return
				}
				flusher.Flush()
			}
		}
	})

	mux.HandleFunc("/api/bye", func(w http.ResponseWriter, r *http.Request) {
		if !validSessionToken(r.URL.Query().Get("t"), token) && !validSessionToken(r.Header.Get("X-PB-Token"), token) {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		life.OnBye()
		w.WriteHeader(http.StatusNoContent)
	})

	mux.HandleFunc("/api/progress", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		if !validSessionToken(r.Header.Get("X-PB-Token"), token) {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		life.OnActivity()
		since, _ := strconv.Atoi(r.URL.Query().Get("since"))
		logMu.Lock()
		if since < 0 || since > len(logs) {
			since = 0
		}
		chunk := append([]string(nil), logs[since:]...)
		next := len(logs)
		logMu.Unlock()
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "next": next, "lines": chunk})
	})

	mux.HandleFunc("/api/rpc", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		if !validSessionToken(r.Header.Get("X-PB-Token"), token) {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		life.OnRPCStart()
		defer life.OnRPCEnd()
		var req struct {
			Method string          `json:"method"`
			Params json.RawMessage `json:"params"`
		}
		if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]any{"ok": false, "error": err.Error()})
			return
		}
		if req.Method == "inspect" || req.Method == "execute" || req.Method == "restore_storage_driver" {
			logMu.Lock()
			logs = nil
			logMu.Unlock()
		}
		progress := func(line string) {
			logMu.Lock()
			logs = append(logs, line)
			logMu.Unlock()
		}
		res, err := HandleRPC(eng, req.Method, req.Params, progress)
		if err != nil {
			writeJSON(w, http.StatusOK, map[string]any{"ok": false, "error": err.Error()})
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"ok": true, "result": res})
	})

	srv := &http.Server{Handler: mux}
	go func() { _ = srv.Serve(ln) }()

	appURL := fmt.Sprintf("http://%s/?t=%s", addr, token)
	var profileDir string
	launchedEdge := false
	if edge := findEdgeExe(); edge != "" {
		profileDir, _ = os.MkdirTemp("", "pb-installer-edge-")
		seedCleanEdgeProfile(profileDir)
		cmd := exec.Command(edge,
			"--app="+appURL,
			"--window-size=520,460",
			"--user-data-dir="+profileDir,
			"--no-first-run",
			"--no-default-browser-check",
			"--disable-sync",
			"--disable-extensions",
			"--disable-default-apps",
			"--disable-background-networking",
			"--disable-background-mode",
			"--no-proxy-server",
			"--edge-skip-compat-layer-relaunch",
			"--disable-features=msImplicitSignIn,msImplicitSignInV2,msAccountConsistency,msEdgeFRE,msEdgeSyncPromo",
		)
		if err := cmd.Start(); err == nil {
			launchedEdge = true
			go func() {
				_ = cmd.Wait()
				life.OnProcessExit()
			}()
		}
	}
	if !launchedEdge {
		_ = openExternalURL(appURL)
	}

	life.Wait()
	_ = srv.Close()
	if profileDir != "" {
		for i := 0; i < 6; i++ {
			if os.RemoveAll(profileDir) == nil {
				break
			}
			time.Sleep(250 * time.Millisecond)
		}
	}
	return nil
}

// seedCleanEdgeProfile pre-creates Edge First Run & Preferences markers so the ephemeral
// app profile never triggers Microsoft Account implicit sign-in or browsing-data sync dialogs.
func seedCleanEdgeProfile(profileDir string) {
	if profileDir == "" {
		return
	}
	_ = os.WriteFile(filepath.Join(profileDir, "First Run"), []byte{}, 0600)
	defDir := filepath.Join(profileDir, "Default")
	if err := os.MkdirAll(defDir, 0700); err != nil {
		return
	}
	prefs := `{
  "browser": {
    "has_seen_welcome_page": true,
    "check_default_browser": false
  },
  "edge": {
    "first_run_complete": true
  },
  "signin": {
    "allowed": false,
    "allowed_on_next_startup": false
  },
  "sync": {
    "suppress_start": true
  },
  "profile": {
    "default_content_setting_values": {
      "notifications": 2
    }
  }
}`
	_ = os.WriteFile(filepath.Join(defDir, "Preferences"), []byte(prefs), 0600)
}

func findEdgeExe() string {
	candidates := []string{
		filepath.Join(os.Getenv("ProgramFiles(x86)"), "Microsoft", "Edge", "Application", "msedge.exe"),
		filepath.Join(os.Getenv("ProgramFiles"), "Microsoft", "Edge", "Application", "msedge.exe"),
	}
	for _, p := range candidates {
		if info, err := os.Stat(p); err == nil && !info.IsDir() {
			return p
		}
	}
	return ""
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}
