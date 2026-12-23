package legacy

import (
	"bytes"
	"errors"
	"fmt"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

// This is the transport ABI. A policy can never add, reorder or shrink reads.
func validateCPUnits(units []CPUnitSpec) error {
	bad := errors.New("CP 备份参数组与当前协议不匹配")
	if len(units) != 2 || units[0].Key != 0x02a40001 || units[0].Bytes != 8192 ||
		units[1].Key != 0x02a4000d || units[1].Bytes != 28672 {
		return bad
	}
	for _, s := range units {
		if len(s.Edits) == 0 || !digestCode.MatchString(s.BeforeSHA256) || !digestCode.MatchString(s.AfterSHA256) || s.BeforeSHA256 == s.AfterSHA256 {
			return bad
		}
		used := make([]bool, s.Bytes)
		for _, ed := range s.Edits {
			n := len(ed.Enabled)
			if n == 0 || len(ed.Disabled) != n || ed.Offset < 0 || ed.Offset > s.Bytes-n {
				return bad
			}
			for i := ed.Offset; i < ed.Offset+n; i++ {
				if used[i] {
					return bad
				}
				used[i] = true
			}
		}
	}
	return nil
}

// Collect both groups before classification. A transport or consistency
// failure ends the session's reads immediately. No raw data enters reports.
func (f *FL23Bundle) ReadStableCP(sess usb.CameraSession, phase string) ([][]byte, [2]string, error) {
	var pair [2]string
	if err := validateCPUnits(f.Recipe.CPUnits); err != nil {
		return nil, pair, err
	}
	units := make([][]byte, 2)
	for i, s := range f.Recipe.CPUnits {
		for _, stage := range []string{"first", "second"} {
			if sess.IsUncertain() {
				return nil, pair, errors.New("CP 参数读取会话状态未确认")
			}
			data, err := sess.ReadCPUnit(s.Key, s.Bytes)
			if err == nil && (len(data) != s.Bytes || sess.IsUncertain()) {
				err = fmt.Errorf("CP 参数组 %d 读取长度或会话异常", i)
			}
			f.Diagnostics.cp(s, stage, data, err)
			if err != nil {
				return nil, pair, err
			}
			if stage == "first" {
				units[i] = bytes.Clone(data)
			} else if !bytes.Equal(units[i], data) {
				f.Diagnostics.Add(Check{Scope: "cp", Phase: phase, Kind: "double_read", State: "unstable", Field: fmt.Sprintf("key_%08x", s.Key)})
				return nil, pair, fmt.Errorf("FL23 CP 参数组 %d 连续两次读取不一致", i)
			}
		}
		pair[i] = sha256Hex(units[i])
		if pair[i] != s.BeforeSHA256 && pair[i] != s.AfterSHA256 {
			f.Diagnostics.cpFields(s, units[i], phase)
		}
	}
	return units, pair, nil
}

// Separate deviations inside the managed edits from other calibration data.
// Normalize a diagnostic copy only. Never return it to a writer.
func (d *Diagnostics) cpFields(s CPUnitSpec, data []byte, phase string) {
	if d == nil {
		return
	}
	normalized := bytes.Clone(data)
	c := Check{Scope: "cp", Phase: phase, Kind: "managed_fields", Field: fmt.Sprintf("key_%08x", s.Key), Length: len(data),
		Expected: s.BeforeSHA256, ActualRaw: sha256Hex(data), HashScope: "disabled_edits_copy", State: "other_bytes_differ",
		Values: map[string]int64{"stock": 0, "enabled": 0, "other": 0}}
	for _, ed := range s.Edits {
		v := data[ed.Offset : ed.Offset+len(ed.Disabled)]
		switch {
		case bytes.Equal(v, ed.Disabled):
			c.Values["stock"]++
		case bytes.Equal(v, ed.Enabled):
			c.Values["enabled"]++
		default:
			c.Values["other"]++
			c.Changed = append(c.Changed, ed.Offset)
		}
		copy(normalized[ed.Offset:], ed.Disabled)
	}
	c.Actual = sha256Hex(normalized)
	if c.Actual == s.BeforeSHA256 {
		c.State = "only_managed_edits"
	}
	d.Add(c)
}
