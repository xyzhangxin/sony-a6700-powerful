package migrator

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func setMenuFixture(e *Engine, c *mockCamera) int {
	n := 0
	for pi, part := range e.FL23.MenuUIParts {
		for ei, row := range part.Manifest.Entries {
			for _, ed := range row.Edits {
				copy(c.menuSectors[pi][ei][ed.Offset:], ed.Enabled)
				n++
			}
		}
	}
	return n
}
func TestRetainedMenu(t *testing.T) {
	for _, tc := range []string{"complete", "without_rule", "partial", "corrupt", "other_feature", "stale", "pending_slot", "unknown_field"} {
		t.Run(tc, func(t *testing.T) {
			e, c := pluginFixture(t)
			if setMenuFixture(e, c) != 208 {
				t.Fatal("fixture")
			}
			ed := e.FL23.MenuUIParts[0].Manifest.Entries[0].Edits[0]
			switch tc {
			case "partial":
				copy(c.menuSectors[0][0][ed.Offset:], ed.Disabled)
			case "corrupt":
				c.menuSectors[0][0][ed.Offset] ^= 0x7e
			case "other_feature":
				c.enableLegacyMainFeatures("ftp")
			case "pending_slot":
				c.slotMask = 4
			case "without_rule":
				e.policy.Variants[0].Menu = nil
			case "unknown_field":
				c.fl23Sectors[22][304] ^= 1
			}
			var diag Diagnostics
			e = e.WithDiagnostics(&diag)
			ins, err := e.Inspect(nil)
			if err != nil {
				t.Fatal(err)
			}
			if tc != "complete" && tc != "stale" {
				if ins.RecommendedAction != "blocked" {
					t.Fatalf("unexpected %s", ins.RecommendedAction)
				}
				return
			}
			if !ins.RetainedSoundMenu || ins.RecommendedAction != "install" {
				t.Fatal(ins.BlockReason)
			}
			if tc == "stale" {
				copy(c.menuSectors[0][0][ed.Offset:], ed.Disabled)
			}
			snapshot := func() []byte {
				data := bytes.Join(c.fl23Sectors[:55], nil)
				data = append(data, bytes.Join(c.mainSectors, nil)...)
				for _, part := range c.menuSectors {
					data = append(data, bytes.Join(part, nil)...)
				}
				return data
			}
			old := snapshot()
			r, err := e.Execute("install", ExecuteOptions{ExpectedIdentity: ins.IdentitySHA256, ExpectedBundle: ins.BundleSHA256}, nil)
			if !bytes.Equal(old, snapshot()) {
				t.Fatal("preserved data changed")
			}
			if tc == "stale" {
				if err == nil || r.WriteAttempted {
					t.Fatal("stale write")
				}
				return
			}
			if err != nil || !r.Verified || !r.ColdRebootTriggered || c.l1WriteCalls != 1 {
				t.Fatal(r, err)
			}
			post, err := e.Inspect(nil)
			if err != nil || !post.CarrierMatchesTarget || post.RecommendedAction != "open_market" {
				t.Fatal(post, err)
			}
		})
	}
}
func TestInterruptedJournal(t *testing.T) {
	e, c := pluginFixture(t)
	dir := filepath.Join(e.StateDir, "powerbox-migrations", "20261221T000000Z-migrate-123")
	os.MkdirAll(dir, 0700)
	intent := filepath.Join(dir, "write-intent.json")
	os.WriteFile(intent, []byte(`{"action":"migrate"}`), 0600)
	result := filepath.Join(dir, "result.json")
	orig := `{"status":"STARTED","write_attempted":true}`
	os.WriteFile(result, []byte(orig), 0600)
	var d Diagnostics
	e = e.WithDiagnostics(&d)
	if _, err := e.Inspect(nil); err == nil || !strings.Contains(err.Error(), "STARTED") {
		t.Fatal(err)
	}
	if _, err := e.Execute("install", ExecuteOptions{}, nil); err == nil || !strings.Contains(err.Error(), "STARTED") {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(result)
	if len(d.Transactions) > 0 || len(c.settingFL23) > 0 || string(b) != orig {
		t.Fatal("journal replay")
	}
}
