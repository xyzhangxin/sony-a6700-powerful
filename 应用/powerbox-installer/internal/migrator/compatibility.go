package migrator

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"errors"
	"maps"
	"regexp"
	"slices"
	"strconv"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/powerbox"
)

type variant struct {
	Fields map[string]string `json:"fields"`
	ID     string            `json:"id"`

	CP       []cpRetention `json:"retain_cp,omitempty"`
	Menu     *retainedMenu `json:"retain_menu,omitempty"`
	observed map[int][]byte
}

// Sorted JSON member order is part of the signed rule format. Round-tripping
// rejects duplicate, missing, misspelled and unknown members before activation.
type carrierRule struct {
	Bytes int64  `json:"bytes"`
	Code  uint64 `json:"code"`
	Route string `json:"route"`
	SHA   string `json:"sha256"`
}

type compatibility struct {
	Base         []string             `json:"base"`
	Carriers     []carrierRule        `json:"carriers"`
	ChoiceState  string               `json:"choice_state"`
	CloseState   string               `json:"close_state"`
	GuardCatalog string               `json:"guard_catalog"`
	Recipe       string               `json:"recipe"`
	Schema       int                  `json:"schema"`
	SettingTool  string               `json:"setting_tool"`
	Settings     legacy.SettingPolicy `json:"settings"`
	Slots        []slotRule           `json:"slots"`
	confirmed    map[string]uint64
	Variants     []variant `json:"variants"`
}

func (c *compatibility) previous(file powerbox.SettingFileState, target uint64) string {
	if file.Err == 0 {
		for _, v := range c.Carriers {
			if v.Code < target && file.Bytes == v.Bytes && file.SHA256 == v.SHA {
				return v.Route
			}
		}
	}
	return ""
}

var shaPattern = regexp.MustCompile("^[0-9a-f]{64}$")
var profileName = regexp.MustCompile("^[a-z0-9-]{1,48}$")

func parseCompatibility(raw []byte, store *assets.Store, f *legacy.FL23Bundle, obs *legacy.CloseObserver) (*compatibility, error) {
	var doc compatibility
	bad := errors.New("兼容规则与当前适配集不匹配")
	if len(raw) > 512*1024 || json.Unmarshal(raw, &doc) != nil {
		return nil, bad
	}
	encoded, err := json.Marshal(doc)
	meta := store.Manifest.PowerBox
	if err != nil || !bytes.Equal(raw, encoded) || doc.Schema != 4 || !doc.validBase() ||
		doc.ChoiceState != store.Manifest.Files["legacy/native/choice-state.json"].SHA256 ||
		doc.GuardCatalog != store.Manifest.Files["legacy/guard-compatibility.json"].SHA256 ||
		doc.Recipe != store.Manifest.Files["legacy/fl23/recipe.json"].SHA256 ||
		doc.CloseState != store.Manifest.Files["legacy/native/close-state.json"].SHA256 ||
		doc.SettingTool != meta.SettingToolSHA256 ||
		doc.Variants == nil || len(doc.Variants) > 32 || len(f.Recipe.Entries) != 68 ||
		doc.Carriers == nil || len(doc.Carriers) > 256 {
		return nil, bad
	}
	tool, err := store.Read("powerbox/pb_setting_tool.elf")
	if err != nil || !doc.bindSlots(tool, meta.CoreVersionCode) {
		return nil, bad
	}
	seen := map[string]bool{}
	for _, v := range doc.Carriers {
		_, legacyCarrier := f.KnownCarrierBySHA[v.SHA]
		if v.Bytes <= 0 || v.Bytes > 0x200200 || v.Code < 10000 || v.Code > meta.CoreVersionCode ||
			!shaPattern.MatchString(v.SHA) || seen[v.SHA] || legacyCarrier ||
			(v.Route != "direct" && v.Route != "standard" && v.Route != "archived") ||
			((v.Code == meta.CoreVersionCode || v.SHA == meta.CarrierSHA256) &&
				(v.SHA != meta.CarrierSHA256 || v.Code != meta.CoreVersionCode || v.Bytes != int64(meta.CarrierBytes))) {
			return nil, bad
		}
		seen[v.SHA] = true
	}
	for i, row := range f.Recipe.Entries {
		if row.Index != i || len(row.Edits) == 0 || (f.EntryScope(row) == "resident") != (i >= 55) {
			return nil, bad
		}
		for _, ed := range row.Edits {
			if ed.Offset < 0 || ed.Offset > 511 || len(ed.Enabled) == 0 || len(ed.Disabled) != len(ed.Enabled) || len(ed.Enabled) > 512-ed.Offset {
				return nil, bad
			}
		}
	}
	ids := map[string]bool{}
	for j := range doc.Variants {
		v := &doc.Variants[j]
		if !v.validCP(f) || !v.Menu.valid(f) || !profileName.MatchString(v.ID) || ids[v.ID] || len(v.Fields) == 0 {
			return nil, bad
		}
		for _, other := range doc.Variants[:j] {
			if maps.Equal(other.Fields, v.Fields) {
				return nil, bad
			}
		}
		ids[v.ID] = true
		v.observed = map[int][]byte{}
		for k, s := range v.Fields {
			i, err := strconv.Atoi(k)
			if err != nil || i < 0 || i >= 68 || strconv.Itoa(i) != k {
				return nil, bad
			}
			row := f.Recipe.Entries[i]
			if f.EntryScope(row) != "cp_fl23" || len(row.SectorStates) > 0 {
				return nil, bad
			}
			var on, off []byte
			for _, ed := range row.Edits {
				on = append(on, ed.Enabled...)
				off = append(off, ed.Disabled...)
			}
			b, err := hex.DecodeString(s)
			if err != nil || hex.EncodeToString(b) != s || len(b) != len(on) || bytes.Equal(b, on) || bytes.Equal(b, off) {
				return nil, bad
			}
			v.observed[i] = b
		}
	}
	if err := obs.Configure(doc.Settings); err != nil {
		return nil, err
	}
	f.LookActive, f.LookSlots = doc.Settings.LookActive, doc.Settings.LookSlots
	return &doc, nil
}

// Compare every managed byte. Only the inspection copy is normalized. Never
// supply normalized data to a writer, old migration planner, or restoration.
func (e *Engine) matchPluginProfile(sectors [][]byte) *variant {
	if len(sectors) != 68 {
		return nil
	}
	var match *variant
next:
	for j := range e.policy.Variants {
		v := &e.policy.Variants[j]
		inspection := slices.Clone(sectors)
		for i, want := range v.observed {
			if len(sectors[i]) != 512 {
				return nil
			}
			inspection[i] = bytes.Clone(sectors[i])
			for _, ed := range e.FL23.Recipe.Entries[i].Edits {
				n := len(ed.Enabled)
				if !bytes.Equal(sectors[i][ed.Offset:ed.Offset+n], want[:n]) {
					continue next
				}
				copy(inspection[i][ed.Offset:], ed.Enabled)
				want = want[n:]
			}
		}
		plan, _, err := e.FL23.PlanBlocks(inspection, "inspect")
		if err == nil && plan.Startup == "disabled" && plan.NativeFL23 == "enabled" && plan.CP == "enabled" {
			if match != nil {
				return nil
			}
			match = v
		}
	}
	return match
}
