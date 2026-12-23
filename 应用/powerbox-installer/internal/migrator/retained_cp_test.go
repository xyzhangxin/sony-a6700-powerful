package migrator

import (
	"bytes"
	"crypto/sha256"
	"fmt"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"strings"
	"testing"
)

func TestRetainedCP(t *testing.T) {
	for _, tc := range []string{"preserve", "unset", "unknown_second", "unstable", "short", "stale", "fresh_stock", "readback", "bad_profile", "pending_slot", "mixed", "wrong_action"} {
		t.Run(tc, func(t *testing.T) {
			engine, c := pluginFixture(t)
			setMenuFixture(engine, c)
			diag := new(Diagnostics)
			e := engine.WithDiagnostics(diag)
			c.cpUnits[0][0] ^= 1
			units := e.FL23.Recipe.CPUnits
			rule := cpRetention{ID: "fixture", First: fmt.Sprintf("%x", sha256.Sum256(c.cpUnits[0])), Second: units[1].BeforeSHA256}
			e.policy.Variants[0].CP = []cpRetention{rule}
			if !e.policy.Variants[0].validCP(e.FL23) {
				t.Fatal("fixture policy")
			}
			switch tc {
			case "unset":
				e.policy.Variants[0].CP = nil
			case "unknown_second":
				c.cpUnits[1][1] ^= 1
			case "bad_profile":
				c.fl23Sectors[15][0] ^= 1
			case "pending_slot":
				c.slotMask = 4
			case "mixed":
				c.cpUnits[0][0] ^= 1
				for _, ed := range units[0].Edits {
					copy(c.cpUnits[0][ed.Offset:], ed.Enabled)
				}
			case "unstable", "short", "readback":
				c.cpReadHook = func(n int, b []byte) ([]byte, error) {
					if tc == "short" && n == 1 {
						return b[:1], nil
					}
					if tc == "unstable" && n == 2 || tc == "readback" && (n == 9 || n == 10) {
						b[0] ^= 2
					}
					return b, nil
				}
			}
			defer func() {
				if c.cpWrites != 0 || c.cpSaves != 0 {
					t.Fatal("CP mutation", c.cpWrites, c.cpSaves)
				}
			}()
			before := bytes.Join(c.cpUnits, nil)
			fields := bytes.Join(c.fl23Sectors[:55], nil)
			r, err := e.Inspect(nil)
			if err != nil {
				t.Fatal(err)
			}
			switch tc {
			case "preserve", "stale", "fresh_stock", "readback", "wrong_action":
				if r.RecommendedAction != "install" || r.RetainedCPRule != "fixture" || !r.RetainedSoundMenu || c.cpReads != 4 {
					t.Fatal(r.BlockReason, c.cpReads)
				}
			default:
				if r.Mode != ModeBlocked {
					t.Fatal(r.RecommendedAction)
				}
				if tc == "short" && c.cpReads != 1 || tc == "unstable" && c.cpReads != 2 {
					t.Fatal(c.cpReads)
				}
				if tc == "unknown_second" {
					count := 0
					for _, ch := range diag.Checks {
						if ch.Scope == "cp" && ch.Kind == "managed_fields" && ch.Phase == "base_preflight" && ch.ActualRaw != "" {
							count++
						}
					}
					if count != 2 || c.cpReads != 4 {
						t.Fatal("need both CP diagnoses", count, c.cpReads)
					}
				}
				return
			}
			if tc == "stale" {
				c.cpUnits[1][0] ^= 2
			}
			if tc == "fresh_stock" {
				c.cpUnits[0][0] ^= 1
			}
			action := "install"
			if tc == "wrong_action" {
				action = "migrate"
			}
			result, err := e.Execute(action, ExecuteOptions{ExpectedIdentity: r.IdentitySHA256, ExpectedBundle: r.BundleSHA256, ExpectedRetention: &r.RetentionID}, nil)
			switch tc {
			case "stale", "fresh_stock", "wrong_action":
				if err == nil || result.WriteAttempted || result.Verified {
					t.Fatal(result, err)
				}
			case "readback":
				if err == nil || !result.WriteAttempted || result.Verified || result.ColdRebootTriggered || result.Status != "UNCERTAIN" || !strings.Contains(result.Error, "CP") {
					t.Fatal(result, err)
				}
			default:
				if err != nil || !result.Verified || !result.ColdRebootTriggered || c.cpReads != 12 || !bytes.Equal(fields, bytes.Join(c.fl23Sectors[:55], nil)) || !bytes.Equal(before, bytes.Join(c.cpUnits, nil)) {
					t.Fatal(result, err, c.cpReads)
				}
			}
		})
	}
}

func TestRetainedCPNeverAuthorizesMigration(t *testing.T) {
	e, _ := pluginFixture(t)
	c := newPureStockMockCamera(t, e)
	e.Driver = c
	c.enableLegacyFL23Full(true)
	c.cpUnits[0][0] ^= 1
	e.policy.Variants[0].CP = []cpRetention{{ID: "legacy-test", First: fmt.Sprintf("%x", sha256.Sum256(c.cpUnits[0])), Second: fmt.Sprintf("%x", sha256.Sum256(c.cpUnits[1]))}}
	r, err := e.Inspect(nil)
	if err != nil || r.Mode != ModeBlocked || !strings.Contains(r.BlockReason, "CP") || c.cpReads != 4 {
		t.Fatal(r.BlockReason, err, c.cpReads)
	}
	out, err := e.Execute("migrate", ExecuteOptions{}, nil)
	if err == nil || out.WriteAttempted || c.cpWrites+c.cpSaves != 0 {
		t.Fatal(out, err)
	}
}

func TestCPObservedPair(t *testing.T) {
	e, err := NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	units := e.FL23.Recipe.CPUnits
	v := e.policy.Variants[0]
	h := "7d79f81657ff2143dc620ecb056093d8214f0d6536375cf139807eabd7939d08"
	if v.selectCP(units, [2]string{h, units[1].BeforeSHA256}) != "retained-7d79f816-stock-matrix" || v.selectCP(units, [2]string{h, units[1].AfterSHA256}) != "" {
		t.Fatal("unexpected rule scope")
	}
}

func TestSignedBaseChoices(t *testing.T) {
	e, c := pluginFixture(t)
	for _, i := range []int{9, 12, 29, 118, 141, 184} {
		if e.isFTPRepairTarget(i) != (i >= 118) {
			t.Fatal(i)
		}
	}
	iss := legacy.SectorIssue{Device: "/dev/nflasha8"}
	if !e.policy.isNonConflictingBaseIssue(iss) {
		t.Fatal("missing CP classification")
	}
	e.policy.Base = []string{}
	if e.policy.isNonConflictingBaseIssue(iss) {
		t.Fatal("policy not applied")
	}
	c.backupValues[0x02cf036f] = []byte{1}
	sess := &mockSession{cam: c}
	if _, err := e.FL23.CheckAPStockCreativeLooks(sess); err != nil {
		t.Fatal(err)
	}
	e.FL23.LookActive = []int{0}
	if _, err := e.FL23.CheckAPStockCreativeLooks(sess); err == nil {
		t.Fatal("disabled code accepted")
	}
}
