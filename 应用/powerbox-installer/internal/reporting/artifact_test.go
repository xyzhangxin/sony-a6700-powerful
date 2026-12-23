package reporting

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
)

type artifactCloud struct {
	fakeCloud
	archives [][]byte
	reject   bool
}

func (m *artifactCloud) RoundTrip(req *http.Request) (*http.Response, error) {
	if !strings.HasSuffix(req.URL.Path, "/artifact") {
		return m.fakeCloud.RoundTrip(req)
	}
	var doc struct {
		ID string `json:"feedback_id"`
	}
	json.Unmarshal([]byte(m.posts[len(m.posts)-1]), &doc)
	if req.URL.String() != endpoint+"feedback/"+doc.ID+"/artifact" || req.Method != "POST" || req.Header.Get("X-Delete-Token") != m.keys[len(m.keys)-1] || req.Header.Get("Content-Type") != "application/zip" {
		panic("wrong attachment route or token")
	}
	data, _ := io.ReadAll(req.Body)
	m.archives = append(m.archives, data)
	hash := artifactHash(data)
	if m.reject {
		hash = "bad_ack"
	}
	raw, _ := json.Marshal(object{"artifact": "zip", "status": "received", "feedback_id": doc.ID, "bytes": len(data), "sha256": hash})
	return &http.Response{StatusCode: 201, Body: io.NopCloser(bytes.NewReader(raw)), Header: http.Header{}}, nil
}
func syntheticFailure(c *Client) {
	start := time.Now()
	trace := &Trace{start: start}
	trace.Details.Preflight = &migrator.InspectResult{IdentitySHA256: "PRIVATE_ID", ProductName: "PRIVATE_NAME", Mode: migrator.ModeBlocked, BlockReason: "PRIVATE_TEXT"}
	d := &trace.Details.Diagnostics
	idx := uint32(0)
	d.Native("base.read", "response", nil, errors.New("bad native reply magic: PRIVATE_REPLY"))
	d.Native("main.read", "invoke", nil, errors.New("PRIVATE_PATH libusb bulk read failed: -7"))
	d.Native("base.write", "response", &legacy.NativeTxResult{Status: -5, ErrorText: "PRIVATE_ERROR", Touched: 2, RolledBack: true, FailedIndex: &idx, Sectors: [][]byte{[]byte("PRIVATE_SECTOR")}}, nil)
	for i := range 2050 {
		d.Add(legacy.Check{Scope: "main", Kind: "field", State: "unknown", Field: fmt.Sprintf("field_%04d", i), Rule: "/PRIVATE_RULE", Expected: strings.Repeat("a", 64), Actual: strings.Repeat("b", 64)})
	}
	c.Record("install", nil, &migrator.ExecuteResult{Status: "UNCERTAIN", WriteAttempted: true}, errors.New("固件 PRIVATE_TEXT"), start, "1.1.0", strings.Repeat("c", 64), trace)
}
func TestPrivateDiagnostics(t *testing.T) {
	for _, mode := range []string{"automatic", "manual", "retry", "offline", "detached"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			c := New(dir, "1.1.0", mode == "offline")
			m := &artifactCloud{reject: mode == "retry"}
			c.http.Transport = m
			if err := c.Configure(Settings{Automatic: mode == "automatic" || mode == "offline"}); err != nil {
				t.Fatal(err)
			}
			syntheticFailure(c)
			waitFor(t, c, func() bool { return !c.sending && c.autoID == "" })
			info := c.Info()
			preview := info["preview"].(string)
			for _, key := range []string{"report.json", "field_2049", "failed_index", `"libusb_error":-7`, `"stage":"magic"`, "pba.mode.blocked"} {
				if !strings.Contains(preview, key) {
					t.Fatal("missing", key)
				}
			}
			if strings.Contains(preview, "PRIVATE_") {
				t.Fatal("private data in preview")
			}
			id := info["id"].(string)
			switch mode {
			case "offline":
				if _, err := c.Upload(id, false); err == nil || len(m.posts) != 0 {
					t.Fatal("offline sent data")
				}
				return
			case "detached":
				if _, err := c.Feedback(Form{Description: "synthetic"}, "1.1.0"); err != nil || len(m.archives) > 0 || strings.Contains(m.posts[0], "pba.details") {
					t.Fatal("sent unchecked attachment")
				}
				return
			case "manual":
				if _, err := c.Feedback(Form{ID: id, Description: "synthetic"}, "1.1.0"); err != nil {
					t.Fatal(err)
				}
			case "retry":
				if _, err := c.Upload(id, false); err == nil || c.Info()["receipt"] != "" {
					t.Fatal("partial feedback marked complete")
				}
				m.reject = false
				c = New(dir, "1.1.0", false)
				c.http.Transport = m
				if _, err := c.Upload(id, false); err != nil {
					t.Fatal(err)
				}
				if len(m.archives) != 2 || !bytes.Equal(m.archives[0], m.archives[1]) || m.posts[0] != m.posts[1] {
					t.Fatal("retry changed")
				}
			}
			if c.Info()["receipt"] == "" || len(m.archives) == 0 {
				t.Fatal("missing report")
			}
			data := m.archives[0]
			z, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
			if err != nil || len(z.File) != 1 || z.File[0].Name != "report.json" {
				t.Fatal("unexpected archive")
			}
			f, err := z.File[0].Open()
			if err != nil {
				t.Fatal(err)
			}
			defer f.Close()
			raw, err := io.ReadAll(f)
			if err != nil || !bytes.Equal(raw, c.state.Details) || bytes.Contains(raw, []byte("PRIVATE_")) {
				t.Fatal("unsafe attachment")
			}
			var report legacy.Diagnostics
			if err := json.Unmarshal(raw, &report); err != nil || len(report.Checks) != 2050 || len(report.Transactions) != 3 || !report.Transactions[2].RolledBack {
				t.Fatal("incomplete attachment")
			}
			if path := os.Getenv("PBA_SYNTHETIC_REPORTS"); path != "" && mode == "automatic" {
				b, _ := json.Marshal(object{"request": json.RawMessage(m.posts[0]), "zip": data})
				if err := os.WriteFile(path+".diffs", b, 0600); err != nil {
					t.Fatal(err)
				}
			}
		})
	}
}
