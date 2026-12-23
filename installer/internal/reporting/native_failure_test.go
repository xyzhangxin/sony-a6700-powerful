package reporting

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/migrator"
)

// Fixtures come from the shipped AArch64 binaries on a synthetic disk.
// Compare the actual ZIP contents to the independent Python decoder.
func TestEmulatedNativeGuard(t *testing.T) {
	dir := os.Getenv("PBA_NATIVE_FIXTURES")
	if dir == "" {
		t.Skip("run scripts/test_native_guard.py")
	}
	e, err := migrator.NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	read := func(path string) []byte {
		data, err := os.ReadFile(filepath.Join(dir, path))
		if err != nil {
			t.Fatal(err)
		}
		return data
	}
	for _, scope := range []string{"base", "fl23"} {
		recipe := &e.PB.BaseRecipe
		if scope == "fl23" {
			recipe = &e.FL23.Recipe
		}
		for _, name := range []string{"reader", "writer"} {
			id := scope + "-" + name
			t.Run(id, func(t *testing.T) {
				c := New(t.TempDir(), "1.1.0", false)
				cloud := &artifactCloud{}
				c.http.Transport = cloud
				if err := c.Configure(Settings{Automatic: true}); err != nil {
					t.Fatal(err)
				}
				var want struct {
					Expected  string `json:"expected_sha256"`
					Actual    string `json:"actual_sha256"`
					Raw       string `json:"actual_raw_sha256"`
					HashScope string `json:"hash_scope"`
				}
				if err := json.Unmarshal(read(id+".json"), &want); err != nil {
					t.Fatal(err)
				}
				start := time.Now()
				trace := Begin(e, start)
				var before [][]byte
				if name == "writer" {
					before = make([][]byte, len(recipe.Entries))
				}
				res, err := recipe.ParseResponse(&trace.Details.Diagnostics, scope, read(id), bytes.Repeat([]byte{'n'}, 16), before)
				if err != nil || res.Status != 1 {
					t.Fatal("native failure lost", res, err)
				}
				c.Record("inspect", &migrator.InspectResult{Mode: migrator.ModeBlocked, BlockReason: "固件结构"}, nil, nil, start, "1.1.0", e.Store.BundleSHA256, trace)
				waitFor(t, c, func() bool { return !c.sending && c.autoID == "" })
				if c.Info()["receipt"] == "" || len(cloud.archives) != 1 {
					t.Fatal("missing archive")
				}
				data := cloud.archives[0]
				z, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
				if err != nil {
					t.Fatal(err)
				}
				f, err := z.Open("report.json")
				if err != nil {
					t.Fatal(err)
				}
				defer f.Close()
				raw, err := io.ReadAll(f)
				if err != nil {
					t.Fatal(err)
				}
				var d legacy.Diagnostics
				if err := json.Unmarshal(raw, &d); err != nil || len(d.Checks) != 1 || len(d.Transactions) != 1 {
					t.Fatalf("bad report: %s", raw)
				}
				x, tx := d.Checks[0], d.Transactions[0]
				if x.Expected != want.Expected || x.Actual != want.Actual || x.ActualRaw != want.Raw || x.HashScope != want.HashScope ||
					x.Scope != scope || x.Kind != "guard" || x.Field != "ext2_superblock" || x.Offset != "0x400" || x.Device != "/dev/nflasha15" || x.Index == nil || *x.Index != 0 ||
					tx.Detail != "verified_f67d" || tx.Returned != 0 || tx.FailedIndex == nil || int(*tx.FailedIndex) != len(recipe.Entries) {
					t.Fatalf("diagnostics diverged: %s", raw)
				}
				if path := os.Getenv("PBA_SYNTHETIC_REPORTS"); path != "" && id == "base-reader" {
					out, _ := json.Marshal(object{"request": json.RawMessage(cloud.posts[0]), "zip": data})
					if err := os.WriteFile(path+".guard", out, 0600); err != nil {
						t.Fatal(err)
					}
				}
			})
		}
	}
}
