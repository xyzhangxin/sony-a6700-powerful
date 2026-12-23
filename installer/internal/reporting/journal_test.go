package reporting

import (
	"encoding/json"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestPendingReceipt(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", dir)
	c := New(dir, "1.1.0", false)
	if err := c.Configure(Settings{}); err != nil {
		t.Fatal(err)
	}
	run := filepath.Join(dir, "powerbox-migrations", "001-migrate-private")
	rec := filepath.Join(dir, "powerbox-migrations", "002-reconcile-private")
	for _, p := range []string{run, rec} {
		if err := os.MkdirAll(p, 0700); err != nil {
			t.Fatal(err)
		}
	}
	write := func(path, data string) {
		if err := os.WriteFile(path, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	write(filepath.Join(run, "write-intent.json"), `{"action":"migrate","identity_sha256":"private"}`)
	write(filepath.Join(rec, "diagnostic.json"), `{"Code":"R30","Stage":"private"}`)
	for _, row := range []struct{ state, data string }{
		{"missing", ""}, {"damaged", "{"}, {"uncertain", `{"status":"UNCERTAIN","error":"private"}`}, {"started", `{"status":"STARTED","write_attempted":true,"run_directory":"private"}`},
	} {
		if row.data != "" {
			write(filepath.Join(run, "result.json"), row.data)
		}
		err := lock.LocalReview(dir)
		if err == nil || !strings.Contains(err.Error(), "R30") || strings.Contains(err.Error(), "private") {
			t.Fatal(err)
		}
		c.Record("journal", nil, nil, err, time.Now(), "1.1.0", strings.Repeat("a", 64), nil)
		p := c.Info()["preview"].(string)
		if strings.Contains(p, "private") || strings.Contains(p, dir) || !strings.Contains(p, "pba.journal.pending_"+row.state) || !strings.Contains(p, "recovery_exit_unconfirmed") || !strings.Contains(p, "pba.prior.migrate") {
			t.Fatal(p)
		}
	}
	if path := os.Getenv("PBA_SYNTHETIC_REPORTS"); path != "" {
		z, err := archiveReport(c.state.Details)
		if err != nil {
			t.Fatal(err)
		}
		data, err := json.Marshal(object{"request": json.RawMessage(c.state.Pending.Body), "zip": z})
		if err != nil {
			t.Fatal(err)
		}
		write(path+".journal", string(data))
	}
	write(filepath.Join(run, "result.json"), `{"status":"MIGRATED","verified":true}`)
	if err := lock.LocalReview(dir); err != nil {
		t.Fatal(err)
	}
}
