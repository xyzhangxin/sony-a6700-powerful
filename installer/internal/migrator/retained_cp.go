package migrator

import (
	"crypto/sha256"
	"errors"
	"fmt"
	"slices"
	"strings"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

// Exact read-only pairs, scoped to one retained plugin profile. No offsets,
// replacement values, migration instructions or per-unit wildcards.
type cpRetention struct {
	First  string `json:"first"`
	ID     string `json:"id"`
	Second string `json:"second"`
}

func (v *variant) validCP(f *legacy.FL23Bundle) bool {
	units := f.Recipe.CPUnits
	if len(units) != 2 || len(v.CP) > 128 {
		return false
	}
	ids := map[string]bool{"stock": true, "enabled": true}
	pairs := map[[2]string]bool{}
	for _, r := range v.CP {
		pair := [2]string{r.First, r.Second}
		if !profileName.MatchString(r.ID) || ids[r.ID] || pairs[pair] {
			return false
		}
		bothKnown := true
		for i, h := range pair {
			s := units[i]
			if !shaPattern.MatchString(h) || h == strings.Repeat("0", 64) {
				return false
			}
			if h != s.BeforeSHA256 && h != s.AfterSHA256 {
				bothKnown = false
			}
		}
		// Mixed stock/enabled states can indicate an interrupted migration.
		if bothKnown {
			return false
		}
		ids[r.ID], pairs[pair] = true, true
	}
	return true
}

func (v *variant) selectCP(units []legacy.CPUnitSpec, pair [2]string) string {
	switch pair {
	case [2]string{units[0].BeforeSHA256, units[1].BeforeSHA256}:
		return "stock"
	case [2]string{units[0].AfterSHA256, units[1].AfterSHA256}:
		return "enabled"
	}
	for _, r := range v.CP {
		if pair == [2]string{r.First, r.Second} {
			return r.ID
		}
	}
	return ""
}

func (e *Engine) inspectRetainedCP(sess usb.CameraSession, v *variant, r *InspectResult) error {
	_, pair, err := e.FL23.ReadStableCP(sess, "base_preflight")
	if err != nil {
		return err
	}
	rule := v.selectCP(e.FL23.Recipe.CPUnits, pair)
	c := legacy.Check{Scope: "plugin", Kind: "retain_cp", Rule: rule, State: "preserved"}
	if rule == "" {
		c.State = "unrecognized_pair"
		e.FL23.Diagnostics.Add(c)
		return errors.New("CP 参数组合未通过核验，已停止安装。请通过意见反馈提交诊断日志。")
	}
	e.FL23.Diagnostics.Add(c)
	r.retainedCP, r.RetainedCPRule = pair, rule
	// Bind the reviewed state even when both old and new pairs are permitted.
	r.RetentionID = fmt.Sprintf("%x", sha256.Sum256([]byte(fmt.Sprintf("%s/%t/%s/%s/%s", v.ID, r.RetainedSoundMenu, rule, pair[0], pair[1]))))
	r.CompatNotes = append(r.CompatNotes, "仅安装基座，保留现有插件和 CP 参数")
	return nil
}

func (e *Engine) confirmRetainedCP(sess usb.CameraSession, r *InspectResult) error {
	_, pair, err := e.FL23.ReadStableCP(sess, "base_readback")
	c := legacy.Check{Scope: "plugin", Kind: "retain_cp_readback", Rule: r.RetainedCPRule, State: "unchanged"}
	if err != nil || r.RetainedCPRule == "" || r.retainedCP != pair {
		c.State = "unconfirmed"
		e.FL23.Diagnostics.Add(c)
		return errors.New("基座已提交，CP 参数回读未确认。请保持供电和连接，暂停操作并提交诊断日志。")
	}
	e.FL23.Diagnostics.Add(c)
	return nil
}

func (p *compatibility) validBase() bool {
	if p.Base == nil || len(p.Base) > 6 {
		return false
	}
	for i, v := range p.Base {
		if slices.Contains(p.Base[:i], v) {
			return false
		}
		switch v {
		case "cp-partition", "app-target", "app-field", "missing-fl23-reader", "superblock-runtime", "unallocated-blocks":
		default:
			return false
		}
	}
	return true
}

func (p *compatibility) allows(rule string) bool { return slices.Contains(p.Base, rule) }

// Resolve the join via the actual signed profiles, not historical row numbers.
func (e *Engine) isFTPRepairTarget(index int) bool {
	main, ftp := e.MainProf.Profile, e.FTPMig.Profile.Profile
	row := main.Entries[index]
	for _, target := range ftp.Entries {
		if target.Role == "target" && target.DeviceOffset == row.DeviceOffset && ftp.Devices[target.Device] == main.Devices[row.Device] {
			return true
		}
	}
	return false
}
