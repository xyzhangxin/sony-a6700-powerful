package migrator

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
)

func pluginFixture(t *testing.T) (*Engine, *mockCamera) {
	dir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", dir)
	e, err := NewEngine(nil, dir)
	if err != nil {
		t.Fatal(err)
	}
	c := newPureStockMockCamera(t, e)
	e.Driver = c
	c.pbBootLog = true
	c.pbL1Record = makeL1Record(2, 0, 9)
	v := &e.policy.Variants[0]
	for i, row := range e.FL23.Recipe.Entries {
		if e.FL23.EntryScope(row) == "resident" {
			continue
		}
		actual := v.observed[i]
		for _, ed := range row.Edits {
			b := ed.Enabled
			if len(actual) > 0 {
				b, actual = actual[:len(b)], actual[len(b):]
			}
			copy(c.fl23Sectors[i][ed.Offset:], b)
		}
	}
	c.enableLegacyMainFeatures("shutter", "sound")
	return e, c
}

func TestIssue44(t *testing.T) {
	for _, tc := range []string{"install", "no-l1", "wrong-body", "old-bundle", "stale", "mixed", "guard", "slot", "l1", "no-profile", "read-failed", "no-boot"} {
		t.Run(tc, func(t *testing.T) {
			e, c := pluginFixture(t)
			switch tc {
			case "mixed":
				c.fl23Sectors[22][304] ^= 1
			case "guard":
				c.fl23Sectors[15][0] ^= 1
			case "slot":
				c.slotMask = 4
			case "l1":
				c.pbL1Record[20] ^= 1
			case "no-l1":
				c.pbL1Record = nil
			case "no-profile":
				e.policy.Variants = nil
			case "read-failed":
				c.fl23GuardFail = true
			case "no-boot":
				c.pbBootLog = false
			}
			r, err := e.Inspect(nil)
			if err != nil {
				t.Fatal(err)
			}
			switch tc {
			case "install", "no-l1", "wrong-body", "old-bundle", "stale":
				if r.Mode != ModeStock || r.RecommendedAction != "install" || r.CompatibilityProfile == "" {
					t.Fatalf("not recognized %+v", r)
				}
			default:
				if r.Mode != ModeBlocked {
					t.Fatalf("expected block %+v", r)
				}
				return
			}
			opts := ExecuteOptions{ExpectedIdentity: r.IdentitySHA256, ExpectedBundle: r.BundleSHA256}
			switch tc {
			case "wrong-body":
				opts.ExpectedIdentity = "other"
			case "old-bundle":
				opts.ExpectedBundle = "old"
			case "stale":
				c.fl23Sectors[15][0] ^= 1
			}
			before := bytes.Join(c.fl23Sectors[:55], nil)
			main := bytes.Join(c.mainSectors, nil)
			res, err := e.Execute("install", opts, nil)
			if tc != "install" && tc != "no-l1" {
				if err == nil || res.WriteAttempted || res.ColdRebootTriggered || len(c.settingFL23) != 0 {
					t.Fatal(res, err)
				}
				return
			}
			if err != nil || !res.Verified || !res.ColdRebootTriggered || !bytes.Equal(before, bytes.Join(c.fl23Sectors[:55], nil)) || !bytes.Equal(main, bytes.Join(c.mainSectors, nil)) {
				t.Fatal(res, err)
			}
			post, err := e.Inspect(nil)
			if err != nil || !post.CarrierMatchesTarget || post.RecommendedAction != "open_market" {
				t.Fatal(post, err)
			}
		})
	}
}

func TestExactVariant(t *testing.T) {
	e, c := pluginFixture(t)
	for i := range e.policy.Variants[0].observed {
		t.Run(strconv.Itoa(i), func(t *testing.T) {
			row := e.FL23.Recipe.Entries[i]
			old := bytes.Clone(c.fl23Sectors[i])
			defer func() { c.fl23Sectors[i] = old }()
			for _, ed := range row.Edits {
				copy(c.fl23Sectors[i][ed.Offset:], ed.Enabled)
			}
			if e.matchPluginProfile(c.fl23Sectors) != nil {
				t.Fatal("mixed version accepted")
			}
		})
	}
}

type feedTransport struct {
	dir      string
	rev      int
	requests int
}

func (f *feedTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	const prefix = "https://pb.susukele.com/updates/pba/v1/"
	if req.Method != "GET" || req.Body != nil || !strings.HasPrefix(req.URL.String(), prefix) {
		return nil, fmt.Errorf("unexpected feed request")
	}
	name := strings.TrimPrefix(req.URL.String(), prefix)
	if strings.ContainsAny(name, "/?") {
		return nil, fmt.Errorf("invalid path")
	}
	if name == "index.bin" {
		name = fmt.Sprintf("index%d.bin", f.rev)
	}
	f.requests++
	b, err := os.ReadFile(filepath.Join(f.dir, name))
	if err != nil {
		return nil, err
	}
	return &http.Response{StatusCode: 200, ContentLength: int64(len(b)), Body: io.NopCloser(bytes.NewReader(b))}, nil
}

func checkRuleRoutes(t *testing.T, e *Engine, updated bool) {
	t.Helper()
	driver := e.Driver
	defer func() { e.Driver = driver }()
	c := newPureStockMockCamera(t, e)
	e.Driver = c
	c.enableLegacyMainFeatures("sound")
	c.runtimeParams[0x69a] = 3
	for _, silent := range []bool{true, false} {
		c.audioShadowZero = silent
		c.backupValues[0x02cf048b] = []byte{3}
		want := "prepare_required"
		if silent {
			want = "blocked"
		}
		if updated {
			want = "migrate"
		}
		r, err := e.Inspect(nil)
		if err != nil || r.RecommendedAction != want || c.audioResetCount != 0 || (r.CloseChecks != nil && len(r.CloseChecks.NeedsReset) > 0) {
			t.Fatalf("silent=%v updated=%v got %+v, %v", silent, updated, r, err)
		}
		t.Logf("silent=%v, stock Off, action=%s, no reset", silent, r.RecommendedAction)
	}
	c = newPureStockMockCamera(t, e)
	e.Driver = c
	for i, row := range e.FL23.Recipe.Entries {
		if e.FL23.EntryScope(row) == "resident" {
			for _, ed := range row.Edits {
				copy(c.fl23Sectors[i][ed.Offset:], ed.Enabled)
			}
		}
	}
	c.settingFL23 = []byte("fixture1024")
	c.simulate1024 = true
	c.pbBootLog = true
	r, err := e.Inspect(nil)
	if err != nil || (r.RecommendedAction == "repair_upgrade") != updated {
		t.Fatalf("history updated=%v got %+v, %v", updated, r, err)
	}
	t.Log("1.0.24 route", r.RecommendedAction)
	c.settingFL23 = []byte("fixture1023")
	c.simulate1023 = true
	c.slotMask, c.valid1024Slot = 3, true
	r, err = e.Inspect(nil)
	if err != nil || (r.RecommendedAction == "repair_upgrade") != updated || (r.slot.Code == 10024) != updated {
		t.Fatalf("wireless updated=%v got %+v, %v", updated, r, err)
	}
	t.Log("1.0.24 confirmed slot", r.slot.Code, r.RecommendedAction)
}

func TestSignedRuleRefresh(t *testing.T) {
	dir := os.Getenv("PBA_TEST_FEEDS")
	if dir == "" {
		t.Skip("executed separately via scripts/test_component_refresh.py")
	}
	transport := &feedTransport{dir: dir, rev: 1}
	prev := http.DefaultTransport
	http.DefaultTransport = transport
	defer func() { http.DefaultTransport = prev }()
	_, cam := pluginFixture(t)
	state := t.TempDir()
	t.Setenv("A6700_STATE_DIR", state)
	e, err := NewDesktopEngine(cam, state, false)
	if err != nil || len(e.policy.Variants) != 0 || e.ComponentStatus != "已验证 1" {
		t.Fatal("old signed policy", err)
	}
	cam.eng = e
	// Use the same synthetic disk/guard fixture for each new profile instance.
	bind := func() {
		disk := cam.fl23Sectors
		cam.initSyntheticStockSectors(t)
		cam.fl23Sectors = disk
	}
	bind()
	old, err := e.Inspect(nil)
	if err != nil || old.Mode != ModeBlocked || !strings.Contains(old.BlockReason, "15 偏移 164") {
		t.Fatal(old, err)
	}
	t.Log(old.BlockReason)
	checkRuleRoutes(t, e, false)
	transport.rev = 2
	if changed, err := e.RefreshComponents(); err != nil || !changed || e.ComponentStatus != "已验证 2" {
		t.Fatal(changed, err)
	}
	bind()
	next, err := e.Inspect(nil)
	if err != nil || next.RecommendedAction != "install" || next.BundleSHA256 == old.BundleSHA256 || transport.requests != 4 {
		t.Fatal(next, err)
	}
	t.Log("same PBA, signed revision 2", next.RecommendedAction)
	checkRuleRoutes(t, e, true)
	opts := ExecuteOptions{ExpectedIdentity: next.IdentitySHA256, ExpectedBundle: old.BundleSHA256}
	stale, err := e.Execute("install", opts, nil)
	if err == nil || stale.WriteAttempted {
		t.Fatal("old receipt authorized a write")
	}
	transport.rev = 1
	if changed, err := e.RefreshComponents(); changed || err != nil || e.Store.BundleSHA256 != next.BundleSHA256 {
		t.Fatal("rollback", err)
	}
	offline, err := NewDesktopEngine(cam, state, true)
	if err != nil || offline.Store.BundleSHA256 != next.BundleSHA256 || transport.requests != 5 {
		t.Fatal("offline cache", err)
	}
	transport.rev = 3
	if changed, err := e.RefreshComponents(); changed || err != nil || e.Store.BundleSHA256 != next.BundleSHA256 || transport.requests != 7 {
		t.Fatal("incompatible rules became active", err)
	}
	restarted, err := NewDesktopEngine(cam, state, true)
	if err != nil || restarted.policy.confirmed[state1024SHA] != 10024 || restarted.Store.BundleSHA256 != next.BundleSHA256 {
		t.Fatal("invalid rules polluted cache", err)
	}
	t.Log("signed revision 3 containing an unsafe saved value rejected before activation and caching")
	opts.ExpectedBundle = next.BundleSHA256
	installed, err := e.Execute("install", opts, nil)
	if err != nil || !installed.Verified || !installed.ColdRebootTriggered || transport.requests != 7 {
		t.Fatal(installed, err)
	}
	t.Log("stale receipt refused, downgrade refused, offline cache verified, no network during install")

	// A user who only restarts the app should receive the same correction.
	clean := t.TempDir()
	t.Setenv("A6700_STATE_DIR", clean)
	transport.rev = 1
	prior, err := NewDesktopEngine(cam, clean, false)
	if err != nil || prior.ComponentStatus != "已验证 1" {
		t.Fatal("seed", err)
	}
	transport.rev = 2
	boot, err := NewDesktopEngine(cam, clean, false)
	if err != nil || boot.ComponentStatus != "已验证 2" || boot.Store.BundleSHA256 != next.BundleSHA256 {
		t.Fatal("startup refresh", err)
	}
	checkRuleRoutes(t, boot, true)
	t.Log("restart-only automatic update from revision 1 to 2 passed")
	// Demonstrate an update that cannot be explained by an embedded fallback.
	c := newPureStockMockCamera(t, boot)
	boot.Driver = c
	c.enableLegacyMainFeatures("sound")
	c.runtimeParams[0x69a] = 3
	c.backupValues[0x02cf048b] = []byte{0}
	before, err := boot.Inspect(nil)
	if err != nil || before.RecommendedAction != "prepare_required" {
		t.Fatal("unlisted combination accepted", before, err)
	}
	transport.rev = 4
	added, err := NewDesktopEngine(c, clean, false)
	if err != nil || added.ComponentStatus != "已验证 4" || added.Store.BundleSHA256 == boot.Store.BundleSHA256 {
		t.Fatal("new combination not downloaded", err)
	}
	c.eng = added
	c.initSyntheticStockSectors(t)
	c.enableLegacyMainFeatures("sound")
	after, err := added.Inspect(nil)
	if err != nil || after.RecommendedAction != "migrate" || len(after.CloseChecks.NeedsReset) > 0 || c.audioResetCount != 0 {
		t.Fatal("new rule failed", after, err)
	}
	c.backupValues[0x02cf048b] = []byte{1}
	blocked, err := added.Inspect(nil)
	if err != nil || blocked.RecommendedAction != "prepare_required" {
		t.Fatal("unlisted saved value allowed", blocked, err)
	}
	// A pending camera transaction must never authorize a write or suppress a signed component refresh.
	pendingDir := t.TempDir()
	t.Setenv("A6700_STATE_DIR", pendingDir)
	j := filepath.Join(pendingDir, "powerbox-migrations", "pending")
	if err := os.MkdirAll(j, 0700); err != nil {
		t.Fatal(err)
	}
	for k, v := range map[string]string{"write-intent.json": "{}", "result.json": `{"status":"STARTED"}`} {
		if err := os.WriteFile(filepath.Join(j, k), []byte(v), 0600); err != nil {
			t.Fatal(err)
		}
	}
	transport.rev = 1
	client, err := NewDesktopEngine(cam, pendingDir, false)
	if err != nil || client.ComponentStatus != "已验证 1" {
		t.Fatal("startup with pending journal", err)
	}
	transport.rev = 2
	if changed, err := client.RefreshComponents(); !changed || err != nil || client.ComponentStatus != "已验证 2" {
		t.Fatal("refresh with pending journal", err)
	}
	if _, err := client.Inspect(nil); err == nil || !strings.Contains(err.Error(), "STARTED") {
		t.Fatal(err)
	}
	if _, err := client.Execute("install", ExecuteOptions{}, nil); err == nil || !strings.Contains(err.Error(), "STARTED") {
		t.Fatal(err)
	}
	t.Log("pending journal allows component update but blocks USB session and writes")
	// Same signed feature profile, only the menu permission changes.
	menuEngine, mc := pluginFixture(t)
	setMenuFixture(menuEngine, mc)
	for _, rev := range []int{5, 6} {
		transport.rev = rev
		if changed, err := client.RefreshComponents(); err != nil || !changed {
			t.Fatal(rev, changed, err)
		}
		menuEngine.policy = client.policy
		result, err := menuEngine.Inspect(nil)
		if err != nil || (result.RecommendedAction == "install") != (rev == 6) {
			t.Fatal(rev, result, err)
		}
		t.Log("signed menu rule revision", rev, result.RecommendedAction)
		if _, err := client.Inspect(nil); err == nil || !strings.Contains(err.Error(), "STARTED") {
			t.Fatal(err)
		}
	}
	mc.cpUnits[0][0] ^= 1
	for _, rev := range []int{6, 7, 8} {
		transport.rev = rev
		changed, err := client.RefreshComponents()
		if err != nil || changed != (rev == 7) {
			t.Fatal(rev, changed, err)
		}
		menuEngine.policy = client.policy
		r, err := menuEngine.Inspect(nil)
		if err != nil || (r.RecommendedAction == "install") != (rev >= 7) || (rev >= 7 && r.RetainedCPRule != "synthetic-cp") {
			t.Fatal(rev, r, err)
		}
		t.Log("signed retention rule", rev, changed, r.RecommendedAction, r.RetainedCPRule)
	}
	if _, err := client.Inspect(nil); err == nil || !strings.Contains(err.Error(), "STARTED") {
		t.Fatal(err)
	}
	t.Log("restart installed a test-only rule absent from embedded assets. Unlisted saved value still blocked")
}

// The publisher runs this validator on canonical bytes before signing.
// Ordinary runs also check that the editable source and bundled policy agree.
func TestCandidatePolicy(t *testing.T) {
	e, err := NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	path := os.Getenv("PBA_RULES_FILE")
	if path == "" {
		path = "../../scripts/compatibility.json"
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var buf bytes.Buffer
	if err = json.Compact(&buf, raw); err != nil {
		t.Fatal(err)
	}
	if os.Getenv("PBA_RULES_FILE") == "" {
		embedded, err := e.Store.Read("powerbox/compatibility.json")
		if err != nil || !bytes.Equal(embedded, buf.Bytes()) {
			t.Fatal("stale embedded policy")
		}
	}
	if _, err = parseCompatibility(buf.Bytes(), e.Store, e.FL23, e.CloseObs); err != nil {
		t.Fatal(err)
	}
}

func TestRejectInvalidPolicy(t *testing.T) {
	e, err := NewEngine(nil, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	raw, err := e.Store.Read("powerbox/compatibility.json")
	if err != nil {
		t.Fatal(err)
	}
	for name, edit := range map[string]func(*compatibility){
		"schema":                    func(p *compatibility) { p.Schema++ },
		"base unknown":              func(p *compatibility) { p.Base = []string{"any"} },
		"base duplicate":            func(p *compatibility) { p.Base = []string{"app-field", "app-field"} },
		"choice ABI":                func(p *compatibility) { p.ChoiceState = p.Recipe },
		"guard ABI":                 func(p *compatibility) { p.GuardCatalog = p.Recipe },
		"look widened":              func(p *compatibility) { p.Settings.LookSlots = []int{0, 10} },
		"look active":               func(p *compatibility) { p.Settings.LookActive = []int{0, 16} },
		"conflict omitted":          func(p *compatibility) { p.Settings.BlockedKeys["ftp"] = nil },
		"unknown key":               func(p *compatibility) { p.Settings.BlockedKeys["ftp"] = append(p.Settings.BlockedKeys["ftp"], 99999) },
		"language":                  func(p *compatibility) { p.Settings.PreserveLanguages = []string{"any"} },
		"cp wildcard":               func(p *compatibility) { p.Variants[0].CP[0].Second = "*" },
		"cp duplicate":              func(p *compatibility) { p.Variants[0].CP = append(p.Variants[0].CP, p.Variants[0].CP[0]) },
		"cp mixed":                  func(p *compatibility) { p.Variants[0].CP[0].First = e.FL23.Recipe.CPUnits[0].AfterSHA256 },
		"cp stock label":            func(p *compatibility) { p.Variants[0].CP[0].ID = "stock" },
		"close ABI":                 func(p *compatibility) { p.CloseState = p.Recipe },
		"setting ABI":               func(p *compatibility) { p.SettingTool = p.Recipe },
		"slot proof":                func(p *compatibility) { p.Slots = nil },
		"unknown slot":              func(p *compatibility) { p.Slots[0].Bytes++ },
		"future slot":               func(p *compatibility) { p.Slots[len(p.Slots)-1].Code = 10102 },
		"swapped slot":              func(p *compatibility) { p.Slots[1].Runtime = p.Slots[0].Runtime },
		"duplicate slot":            func(p *compatibility) { p.Slots = append(p.Slots, p.Slots[1]) },
		"missing settings":          func(p *compatibility) { delete(p.Settings.Allowed, "ftp") },
		"extension":                 func(p *compatibility) { p.Settings.Allowed["sound"] = []string{"on", "electronic-only"} },
		"reset stock":               func(p *compatibility) { p.Settings.Reset["sound"] = []string{"off"} },
		"bad saved":                 func(p *compatibility) { p.Settings.Pairs[0].Saved = []string{"except-shutter"} },
		"duplicate pair":            func(p *compatibility) { p.Settings.Pairs = append(p.Settings.Pairs, p.Settings.Pairs[0]) },
		"unknown setting":           func(p *compatibility) { p.Settings.Pairs[0].Feature = "new_setting" },
		"live flag":                 func(p *compatibility) { p.Settings.Derived = []string{"movie_recording_status"} },
		"duplicate carrier":         func(p *compatibility) { p.Carriers = append(p.Carriers, p.Carriers[0]) },
		"unknown route":             func(p *compatibility) { p.Carriers[0].Route = "force" },
		"future core":               func(p *compatibility) { p.Carriers[0].Code = 10103 },
		"same version substitution": func(p *compatibility) { p.Carriers[0].Code = 10102 },
		"bad menu profile":          func(p *compatibility) { p.Variants[0].Menu.Profiles[0] = "unknown" },
		"menu without sound":        func(p *compatibility) { p.Variants[0].Menu.Features = [][]string{{"shutter"}} },
		"bad menu state":            func(p *compatibility) { p.Variants[0].Menu.Features = [][]string{{"sound", "unrecognized"}} },
		"bad digest":                func(p *compatibility) { p.Carriers[0].SHA = "bad" },
		"wrong plugin scope":        func(p *compatibility) { p.Variants[0].Fields["55"] = "ff" },
	} {
		t.Run(name, func(t *testing.T) {
			var doc compatibility
			if err := json.Unmarshal(raw, &doc); err != nil {
				t.Fatal(err)
			}
			edit(&doc)
			candidate, err := json.Marshal(doc)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := parseCompatibility(candidate, e.Store, e.FL23, e.CloseObs); err == nil {
				t.Fatal("accepted")
			}
		})
	}
	for _, extra := range []string{`"schema":2,`, `"unexpected":1,`} {
		candidate := append([]byte("{"+extra), raw[1:]...)
		if _, err := parseCompatibility(candidate, e.Store, e.FL23, e.CloseObs); err == nil {
			t.Fatal(extra)
		}
	}
}
