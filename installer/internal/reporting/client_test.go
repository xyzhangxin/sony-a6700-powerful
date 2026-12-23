package reporting

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
)

type fakeCloud struct {
	mu    sync.Mutex
	posts []string
	keys  []string
	fail  bool
}

func (m *fakeCloud) RoundTrip(r *http.Request) (*http.Response, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	b, _ := io.ReadAll(r.Body)
	m.posts = append(m.posts, string(b))
	m.keys = append(m.keys, r.Header.Get("X-Delete-Token"))
	if !strings.HasPrefix(r.URL.String(), endpoint) {
		panic("unexpected cloud host")
	}
	var v map[string]any
	json.Unmarshal(b, &v)
	ack := fmt.Sprintf(`{"accepted":true,"event_id":"%v"}`, v["event_id"])
	if r.URL.String() == endpoint+"feedback" {
		ack = fmt.Sprintf(`{"status":"received","feedback_id":"%v"}`, v["feedback_id"])
	}
	if m.fail {
		ack = `{"status":"received","feedback_id":"wrong"}`
	}
	return &http.Response{StatusCode: 201, Body: io.NopCloser(strings.NewReader(ack)), Header: http.Header{}}, nil
}
func waitFor(t *testing.T, c *Client, condition func() bool) {
	t.Helper()
	for i := 0; i < 300; i++ {
		c.mu.Lock()
		ok := condition()
		c.mu.Unlock()
		if ok {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("cloud client did not settle")
}
func TestPrivacyAndDelivery(t *testing.T) {
	dir := t.TempDir()
	c := New(dir, "1.1.0", false)
	if err := c.Configure(Settings{}); err != nil {
		t.Fatal(err)
	}
	m := &fakeCloud{fail: true}
	c.http.Transport = m
	rec := func() {
		c.Record("inspect", &migrator.InspectResult{Mode: migrator.ModeBlocked, BlockReason: "FL23 扇区 15 偏移 164 代码不是已知状态 /Users/private WiFi pin", IdentitySHA256: "camera-serial"}, nil, nil, time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
	}
	c.Page("prepare")
	rec()
	if len(m.posts) != 0 {
		t.Fatal("opt-out leaked request")
	}
	info := c.Info()
	id := info["id"].(string)
	preview := info["preview"].(string)
	for _, s := range []string{"private", "pin", "camera-serial", "/Users"} {
		if strings.Contains(preview, s) {
			t.Fatal("privacy", s)
		}
	}
	if !strings.Contains(preview, "fl23_sector_15_offset_164") {
		t.Fatal("missing diagnostic")
	}
	if _, err := c.Upload(id, false); err == nil {
		t.Fatal("unconfirmed receipt accepted")
	}
	c = New(dir, "1.1.0", false)
	m.fail = false
	c.http.Transport = m
	if got, err := c.Upload(id, false); err != nil || got != id {
		t.Fatal(err)
	}
	if _, err := c.Upload(id, false); err != nil || len(m.posts) != 2 || m.posts[0] != preview || m.posts[1] != preview || m.keys[0] != m.keys[1] {
		t.Fatal("retry changed request")
	}
	if err := c.Configure(Settings{Usage: true, Automatic: true}); err != nil {
		t.Fatal(err)
	}
	c.Page("prepare")
	c.Page("prepare")
	c.Record("repair_upgrade", nil, &migrator.ExecuteResult{Verified: true, WriteAttempted: true}, nil, time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
	rec()
	waitFor(t, c, func() bool { return !c.draining && !c.sending && c.state.Receipt == c.state.Pending.ID })
	if len(m.posts) != 6 || len(c.state.Queue) != 0 {
		t.Fatalf("posts=%d", len(m.posts))
	}
	if p := os.Getenv("PBA_SYNTHETIC_REPORTS"); p != "" {
		if err := os.WriteFile(p, []byte(strings.Join(m.posts, "\n")), 0600); err != nil {
			t.Fatal(err)
		}
	}
	off := New(dir, "1.1.0", true)
	off.http.Transport = m
	off.Page("prepare")
	if _, err := off.Upload(c.state.Pending.ID, false); err == nil || len(m.posts) != 6 {
		t.Fatal("offline sent")
	}
	if err := c.Configure(Settings{}); err != nil || len(c.state.Queue) != 0 {
		t.Fatal(err)
	}
}
func TestOptOutClearsEvents(t *testing.T) {
	c := New(t.TempDir(), "1.1.0", false)
	c.http.Transport = &fakeCloud{fail: true}
	if err := c.Configure(Settings{Usage: true}); err != nil {
		t.Fatal(err)
	}
	c.Page("progress")
	waitFor(t, c, func() bool { return !c.draining })
	if len(c.state.Queue) != 1 {
		t.Fatal("missing bounded retry")
	}
	if err := c.Configure(Settings{}); err != nil || len(c.state.Queue) != 0 {
		t.Fatal(err)
	}
}
