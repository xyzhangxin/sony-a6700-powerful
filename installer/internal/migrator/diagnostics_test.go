package migrator

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"testing"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

func observedCamera(t *testing.T) (*Engine, *mockCamera) {
	t.Helper()
	dir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", dir)
	e, err := NewEngine(nil, dir)
	if err != nil {
		t.Fatal(err)
	}
	c := newPureStockMockCamera(t, e)
	e.Driver = c
	return e, c
}

func TestFailureDiagnosticsFreshPreflight(t *testing.T) {
	e, c := observedCamera(t)
	// Seven historical free blocks and two independent unknown guard changes.
	c.mainSectors[193] = bytes.Repeat([]byte{255}, 512)
	c.mainSectors[193][63] = 15
	e.MainProf.Profile.Entries[193].SHA256 = legacy.Ext2BitmapGroup34RawSHA256
	for i := 194; i <= 201; i++ {
		e.MainProf.Profile.Entries[i].SHA256 = legacy.AllZeroSectorSHA256
		c.mainSectors[i] = make([]byte, 512)
		if i != 195 {
			c.mainSectors[i][1] = byte(i)
		}
	}
	var first Diagnostics
	r, err := e.WithDiagnostics(&first).Inspect(nil)
	if err != nil || r.Mode != ModeStock {
		t.Fatalf("initial inspection: %v %v", r, err)
	}
	changed := 0
	for i, row := range e.MainProf.Profile.Entries {
		if row.Role == "guard" && row.Device == 0 && (i < 193 || i > 201) {
			c.mainSectors[i][10] ^= 1
			changed++
			if changed == 2 {
				break
			}
		}
	}
	var d Diagnostics
	result, err := e.WithDiagnostics(&d).Execute("install", ExecuteOptions{}, nil)
	if changed != 2 || err == nil || result.WriteAttempted || d.Preflight == nil || d.Preflight.Mode != ModeBlocked {
		t.Fatalf("unexpected result %d %+v %v", changed, result, err)
	}
	compat, bad := 0, 0
	for _, row := range d.Checks {
		if row.Scope != "main" || row.Kind != "guard" {
			continue
		}
		if row.Index == nil || row.Offset == "" || row.Device != "/dev/nflasha15" || len(row.Actual) != 64 || len(row.Expected) != 64 || row.Expected == row.Actual {
			t.Fatal(row)
		}
		if row.State == "compatible" && *row.Index >= 194 && *row.Index <= 201 && row.Rule != "" {
			compat++
		}
		if row.State == "mismatch" {
			bad++
		}
	}
	if bad != 2 || compat != 7 {
		t.Fatalf("missing checks blocked=%d compatible=%d: %+v", bad, compat, d.Checks)
	}
	if e.MainProf.Diagnostics != nil || first.Preflight.Mode != ModeStock {
		t.Fatal("cross-operation leak")
	}
	c.baseGuardFail = true
	var early Diagnostics
	r, err = e.WithDiagnostics(&early).Inspect(nil)
	if err != nil || r.Mode != ModeBlocked || len(early.Checks) != 0 || len(early.Transactions) != 1 {
		t.Fatalf("unavailable sectors must not produce diffs %+v", early)
	}
	tx := early.Transactions[0]
	if tx.Operation != "base.read" || tx.Stage != "native_status" || tx.Status == nil || *tx.Status != 1 || tx.Returned != 0 {
		t.Fatal(tx)
	}
}

func TestObserveWholeBatch(t *testing.T) {
	e, c := observedCamera(t)
	for i := 0; i < 2; i++ {
		c.fl23Sectors[len(c.fl23Sectors)-1-i][511] ^= 0xff
	}
	var d Diagnostics
	r, err := e.WithDiagnostics(&d).Inspect(nil)
	if err != nil || r.Mode != ModeBlocked {
		t.Fatalf("guard lost: %v %v", r, err)
	}
	seen := map[int]bool{}
	for _, row := range d.Checks {
		if row.Scope == "base" && row.Index != nil {
			seen[*row.Index] = true
		}
	}
	if !seen[11] || !seen[12] {
		t.Fatal(d.Checks)
	}
}
func TestAudioDiagnostics(t *testing.T) {
	e, c := observedCamera(t)
	c.enableLegacyMainFeatures("sound")
	c.runtimeParams[0x69a] = 3
	c.backupValues[0x02cf048b] = []byte{1}
	c.audioShadowZero = true
	var d Diagnostics
	r, err := e.WithDiagnostics(&d).Inspect(nil)
	if err != nil || r.RecommendedAction != "prepare_required" {
		t.Fatalf("decision changed %v %v", r, err)
	}
	seen := map[string]bool{}
	for _, c := range d.Checks {
		if c.Field != "setting_audio_signals" {
			continue
		}
		if c.Kind == "runtime" && c.State == "known_pair" && c.Values["current"] == 3 && c.Values["shadow"] == 0 {
			seen[c.Kind] = true
		}
		if c.Values["value"] == 1 {
			seen[c.Kind] = true
		}
	}
	if !seen["runtime"] || !seen["saved_first"] || !seen["saved_second"] {
		t.Fatal(seen)
	}
}

func TestAllReadbackDifferences(t *testing.T) {
	e, c := observedCamera(t)
	var d Diagnostics
	engine := e.WithDiagnostics(&d)
	want := c.mainSectors
	got := append([][]byte(nil), want...)
	for _, i := range []int{0, len(want) - 1} {
		got[i] = bytes.Clone(want[i])
		got[i][0] ^= 1
		got[i][511] ^= 1
	}
	engine.MainProf.ObserveReadback(got, want)
	if len(d.Checks) != 2 {
		t.Fatal(d.Checks)
	}
	for _, r := range d.Checks {
		if r.Kind != "readback" || len(r.Changed) != 2 || r.Changed[0] != 0 || r.Changed[1] != 511 || r.Expected == r.Actual {
			t.Fatal(r)
		}
	}
}

func TestDiagnosticsPreserveSuccessfulWrite(t *testing.T) {
	e, _ := observedCamera(t)
	var d Diagnostics
	result, err := e.WithDiagnostics(&d).Execute("install", ExecuteOptions{}, nil)
	if err != nil || !result.Verified || !result.ColdRebootTriggered {
		t.Fatalf("changed install outcome: %+v %v", result, err)
	}
	for _, row := range d.Checks {
		if row.State == "mismatch" || row.State == "unknown" {
			t.Fatal("unexpected stock difference", row)
		}
	}
	if len(d.Transactions) < 2 || d.Transactions[len(d.Transactions)-1].Operation != "base.read" {
		t.Fatal("missing independent readback")
	}
}

// Simulate a late guard refusal on the first call. No fallback invocation,
// setting changes or write may follow an authenticated native failure.
type refusedDriver struct {
	*mockCamera
	calls int
	t     *testing.T
}
type refusedSession struct {
	usb.CameraSession
	driver *refusedDriver
}

func (d *refusedDriver) OpenSession(dir string, p func(string)) (usb.CameraSession, error) {
	s, err := d.mockCamera.OpenSession(dir, p)
	return &refusedSession{s, d}, err
}
func (s *refusedSession) Invoke(elf, req []byte) ([]byte, error) {
	d := s.driver
	d.calls++
	pb := d.eng.PB
	if d.calls != 1 || !bytes.Equal(elf, pb.BaseReaderELF) || string(req[:4]) != "A67Q" {
		d.t.Fatal("unexpected invocation")
	}
	r := pb.BaseRecipe
	index := len(r.Guards) - 1
	digest, err := hex.DecodeString(r.Guards[index].SHA256)
	if err != nil {
		d.t.Fatal(err)
	}
	b := packA67R(req[8:24], 1, make([][]byte, len(r.Entries)))
	binary.LittleEndian.PutUint32(b[32:], uint32(len(r.Entries)+index))
	b[40] = 2
	detail := make([]byte, 112)
	copy(detail, "F67D")
	detail[4], detail[8] = 1, 1
	binary.LittleEndian.PutUint32(detail[12:], uint32(index))
	copy(detail[16:], digest)
	copy(detail[48:], bytes.Repeat([]byte{3}, 64))
	return append(b, detail...), nil
}
func TestNativeGuardStopsFreshInstall(t *testing.T) {
	e, cam := observedCamera(t)
	driver := &refusedDriver{mockCamera: cam, t: t}
	e.Driver = driver
	var d Diagnostics
	res, err := e.WithDiagnostics(&d).Execute("install", ExecuteOptions{}, nil)
	if err == nil || res.WriteAttempted || driver.calls != 1 || d.Preflight.Mode != ModeBlocked || len(d.Checks) != 1 || len(d.Transactions) != 1 {
		t.Fatal(res, err, d)
	}
	idx := len(e.PB.BaseRecipe.Guards) - 1
	c := d.Checks[0]
	if c.Index == nil || *c.Index != idx || c.Expected != e.PB.BaseRecipe.Guards[idx].SHA256 || c.Scope != "base" || c.Actual == "" || d.Transactions[0].Returned != 0 {
		t.Fatal(d)
	}
}
