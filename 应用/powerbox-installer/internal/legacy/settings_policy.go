package legacy

import (
	"errors"
	"slices"
)

// These rules select recognized values, never addresses, setters or reset targets.
type SettingPolicy struct {
	Allowed           map[string][]string `json:"allowed"`
	BlockedKeys       map[string][]uint32 `json:"blocked_keys"`
	Derived           []string            `json:"derived"`
	LookActive        []int               `json:"look_active"`
	LookSlots         []int               `json:"look_slots"`
	Pairs             []SettingPair       `json:"pairs"`
	PreserveLanguages []string            `json:"preserve_languages"`
	Reset             map[string][]string `json:"reset"`
}

type SettingPair struct {
	Current   string   `json:"current"`
	Feature   string   `json:"feature"`
	Saved     []string `json:"saved"`
	Shadow    string   `json:"shadow"`
	Unrelated bool     `json:"unrelated"`
}

func subset(list, domain []string) bool {
	if list == nil || len(list) > len(domain) {
		return false
	}
	for i, v := range list {
		if !slices.Contains(domain, v) || slices.Contains(list[:i], v) {
			return false
		}
	}
	return true
}

func (o *CloseObserver) Configure(p SettingPolicy) error {
	bad := errors.New("设置兼容清单与读取字段或原厂取值不符")
	if len(p.Allowed) != len(CloseRules) || len(p.Reset) != len(CloseRules) || p.Pairs == nil || len(p.Pairs) > 64 ||
		!subset(p.Derived, []string{"ftp_function_internal_state", "ftp_current_connecting_method", "ftp_disconnecting_state"}) {
		return bad
	}
	// An exception for a derived FTP indicator must never match a numbered user setting.
	seen := map[uint32]bool{}
	fields := map[string]uint32{}
	for _, fld := range o.closeStateMan.Fields {
		if seen[fld.ID] || fields[fld.Name] != 0 || fld.ID == 0 || fld.Name == "" {
			return bad
		}
		fields[fld.Name] = fld.ID
		seen[fld.ID] = true
		for _, m := range settingsMeta {
			if fld.ID == m.paramID && (fld.Width != 4 || fld.Name != m.fieldName) {
				return bad
			}
		}
	}
	for _, name := range p.Derived {
		if fields[name] == 0 {
			return bad
		}
	}
	for name, rule := range CloseRules {
		if !subset(p.Allowed[name], rule.Safe) || !slices.Contains(p.Allowed[name], rule.Target) ||
			!subset(p.Reset[name], rule.Active) || (!rule.AutoCapable && len(p.Reset[name]) > 0) {
			return bad
		}
		if m, ok := settingsMeta[name]; ok && fields[m.fieldName] != m.paramID {
			return bad
		}
	}
	for i, r := range p.Pairs {
		m, ok := settingsMeta[r.Feature]
		allowed := p.Allowed[r.Feature]
		if !ok || !slices.Contains(allowed, r.Current) || !slices.Contains(allowed, r.Shadow) ||
			len(r.Saved) == 0 || !subset(r.Saved, allowed) || (r.Current == r.Shadow && r.Unrelated) {
			return bad
		}
		for _, prev := range p.Pairs[:i] {
			if prev.Feature == r.Feature && prev.Current == r.Current && prev.Shadow == r.Shadow {
				return bad
			}
		}
		if !slices.Contains(m.values, r.Current) || !slices.Contains(m.values, r.Shadow) {
			return bad
		}
	}
	if !subset(p.PreserveLanguages, []string{"english", "other"}) || !lookSet(p.LookActive, 15) || !lookSet(p.LookSlots, 9) {
		return bad
	}
	// Additional conflicts are permitted only within the bound model enum.
	// A signed update cannot remove a known dependency.
	required := map[string][]uint32{"ftp": {0x4a8, 0x4c7}, "exposure": {0x171, 0x172, 0x173}, "cine_ei": {0x46b}}
	if len(p.BlockedKeys) != len(required) {
		return bad
	}
	for feature, minimal := range required {
		list := p.BlockedKeys[feature]
		if len(list) > 128 || !slices.IsSorted(list) {
			return bad
		}
		for i, key := range list {
			if key == 0 || int(key) >= len(o.choiceStateMan.EnumConversion.BackupByModel) || (i > 0 && key == list[i-1]) {
				return bad
			}
		}
		for _, key := range minimal {
			if !slices.Contains(list, key) {
				return bad
			}
		}
	}
	o.policy = p
	return nil
}

func (o *CloseObserver) pair(id, cur, shadow uint32) *SettingPair {
	for i, r := range o.policy.Pairs {
		m := settingsMeta[r.Feature]
		if id == m.paramID && int(cur) < len(m.values) && int(shadow) < len(m.values) &&
			m.values[cur] == r.Current && m.values[shadow] == r.Shadow {
			return &o.policy.Pairs[i]
		}
	}
	return nil
}

func lookSet(values []int, max int) bool {
	if len(values) == 0 || values[0] != 0 || len(values) > max+1 {
		return false
	}
	for i, v := range values {
		if v > max || (i > 0 && v <= values[i-1]) {
			return false
		}
	}
	return true
}
