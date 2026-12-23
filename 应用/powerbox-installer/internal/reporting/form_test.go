package reporting

import (
	"bytes"
	"encoding/json"
	"fmt"
	"image"
	"image/jpeg"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type imageCloud struct {
	fakeCloud
	images   []string
	wrongAck bool
}

func (m *imageCloud) RoundTrip(r *http.Request) (*http.Response, error) {
	if r.Method == "POST" {
		return m.fakeCloud.RoundTrip(r)
	}
	b, _ := io.ReadAll(r.Body)
	parts := strings.Split(r.URL.Path, "/")
	if len(parts) != 6 || parts[4] != "images" || r.Method != "PUT" || r.Header.Get("X-Filename") != "screenshot.jpg" || r.Header.Get("X-Delete-Token") != m.keys[len(m.keys)-1] {
		panic("unexpected image request")
	}
	m.images = append(m.images, r.URL.Path)
	id := parts[5]
	if m.wrongAck {
		id = "wrong"
	}
	body := fmt.Sprintf(`{"feedback_id":"%s","image_id":"%s","status":"received","bytes":%d,"sha256":"%s"}`, parts[3], id, len(b), r.Header.Get("X-Content-SHA256"))
	return &http.Response{StatusCode: 201, Body: io.NopCloser(strings.NewReader(body))}, nil
}

func TestManualFormAndDefaultAutomatic(t *testing.T) {
	dir := t.TempDir()
	c := New(dir, "1.1.0", false)
	m := &imageCloud{}
	c.http.Transport = m
	c.Record("inspect", nil, nil, fmt.Errorf("FL23 扇区 15 偏移 164 private"), time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
	waitFor(t, c, func() bool { return !c.draining && !c.sending && c.state.Receipt != "" })
	id := c.Info()["receipt"].(string)
	if len(m.posts) != 2 || strings.Contains(strings.Join(m.posts, ""), "private") {
		t.Fatal("automatic reporting")
	}
	var buf bytes.Buffer
	if err := jpeg.Encode(&buf, image.NewRGBA(image.Rect(0, 0, 2, 2)), nil); err != nil {
		t.Fatal(err)
	}
	f := Form{Description: "synthetic form", ID: id, Images: [][]byte{buf.Bytes()}}
	m.wrongAck = true
	if _, err := c.Feedback(f, "1.1.0"); err == nil {
		t.Fatal("wrong image receipt")
	}
	m.wrongAck = false
	got, err := c.Feedback(f, "1.1.0")
	if err != nil || got == "" || got == id || len(m.posts) != 3 || len(m.images) != 2 || m.images[0] != m.images[1] || !strings.Contains(m.posts[2], id) || !strings.Contains(m.posts[2], "synthetic form") {
		t.Fatal("retry or linking", err)
	}
	if p := os.Getenv("PBA_SYNTHETIC_REPORTS"); p != "" {
		raw, _ := json.Marshal(object{"request": json.RawMessage(m.posts[2]), "path": m.images[1], "jpeg": buf.Bytes()})
		if err := os.WriteFile(p+".form", raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := c.Feedback(Form{Description: "description only"}, "1.1.0"); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []Form{{}, {ID: "stale"}, {Description: strings.Repeat("x", 1801)}, {Description: "test", Images: [][]byte{[]byte("raw")}}} {
		if _, err := c.Feedback(bad, "1.1.0"); err == nil {
			t.Fatal("invalid submission")
		}
	}
	if err := c.Configure(Settings{}); err != nil {
		t.Fatal(err)
	}
	c = New(dir, "1.1.0", false)
	c.http.Transport = m
	if c.Info()["automatic"] != false {
		t.Fatal("lost opt out")
	}
	c.Record("inspect", nil, nil, fmt.Errorf("回读失败"), time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
	if _, err := c.Feedback(Form{Description: "manual repro", ID: c.Info()["id"].(string)}, "1.1.0"); err != nil || !strings.Contains(m.posts[len(m.posts)-1], "readback_failed") {
		t.Fatal("missing selected report", err)
	}
	if c.Info()["receipt"] == "" {
		t.Fatal("missing manual log receipt")
	}
	raw, _ := os.ReadFile(filepath.Join(dir, "pba-privacy.json"))
	if bytes.Contains(raw, []byte("synthetic form")) || bytes.Contains(raw, []byte("manual repro")) {
		t.Fatal("draft saved to disk")
	}
	if _, err := New(dir, "1.1.0", true).Feedback(f, "1.1.0"); err == nil {
		t.Fatal("sent offline")
	}
}
