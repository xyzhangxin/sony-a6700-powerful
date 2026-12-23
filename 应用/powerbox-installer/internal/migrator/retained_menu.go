package migrator

import (
	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"slices"
	"strings"
)

// A signed exception names the exact existing menu profiles. No addresses,
// operations, or replacement values can be supplied by the policy.
type retainedMenu struct {
	Features [][]string `json:"features"`
	Profiles []string   `json:"profiles"`
}

func (m *retainedMenu) valid(f *legacy.FL23Bundle) bool {
	if m == nil {
		return true
	}
	if len(m.Profiles) != 6 || len(m.Profiles) != len(f.MenuUIParts) || len(m.Features) == 0 || len(m.Features) > 32 {
		return false
	}
	for i, p := range f.MenuUIParts {
		if m.Profiles[i] != p.Manifest.ProfileSHA256 || !shaPattern.MatchString(m.Profiles[i]) {
			return false
		}
	}
	seen := map[string]bool{}
	for _, row := range m.Features {
		if !slices.Contains(row, "sound") || !slices.IsSorted(row) {
			return false
		}
		key := strings.Join(row, ",")
		if seen[key] {
			return false
		}
		seen[key] = true
		for i, id := range row {
			if i > 0 && row[i-1] == id {
				return false
			}
			switch id {
			case "ftp", "shutter", "exposure", "sound", "pixel_shift", "dynamic_active", "native_english":
			default:
				return false
			}
		}
	}
	return true
}

func (v *variant) allowsMenu(state string, features []legacy.FeatureStatus) bool {
	if state == "disabled" {
		return true
	}
	if state != "enabled" || v.Menu == nil {
		return false
	}
	var active []string
	for _, f := range features {
		if f.State == "disabled" {
			continue
		}
		if !f.Available || f.State != "enabled" {
			return false
		}
		active = append(active, f.ID)
	}
	slices.Sort(active)
	for _, approved := range v.Menu.Features {
		if slices.Equal(active, approved) {
			return true
		}
	}
	return false
}
