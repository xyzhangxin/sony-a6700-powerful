package legacy

import (
	"bytes"
	"fmt"
	"regexp"
	"strings"
)

// Only fixed codes, verified catalog identifiers, digests and numeric
// observations. Never attach device replies, errors, plans or raw hex.
type Diagnostics struct {
	Checks       []Check       `json:"checks,omitempty"`
	Transactions []Transaction `json:"transactions,omitempty"`
}
type Check struct {
	Phase            string           `json:"phase,omitempty"`
	HashScope        string           `json:"hash_scope,omitempty"`
	ActualRaw        string           `json:"actual_raw_sha256,omitempty"`
	IgnoredOffsets   []int            `json:"ignored_offsets,omitempty"`
	AfterTransaction int              `json:"after_transaction,omitempty"`
	Scope            string           `json:"scope"`
	Kind             string           `json:"kind"`
	State            string           `json:"state"`
	Image            string           `json:"image,omitempty"`
	Changed          []int            `json:"changed_byte_offsets,omitempty"`
	Field            string           `json:"field,omitempty"`
	Feature          string           `json:"feature,omitempty"`
	Device           string           `json:"device,omitempty"`
	Index            *int             `json:"index,omitempty"`
	Offset           string           `json:"offset,omitempty"`
	Length           int              `json:"length,omitempty"`
	Expected         string           `json:"expected_sha256,omitempty"`
	Actual           string           `json:"actual_sha256,omitempty"`
	Enabled          string           `json:"enabled_sha256,omitempty"`
	Rule             string           `json:"rule,omitempty"`
	Values           map[string]int64 `json:"values,omitempty"`
}
type Transaction struct {
	ResponseSlots int     `json:"response_sector_slots,omitempty"`
	Detail        string  `json:"detail,omitempty"`
	Operation     string  `json:"operation"`
	Stage         string  `json:"stage"`
	Status        *int32  `json:"status,omitempty"`
	FailedIndex   *uint32 `json:"failed_index,omitempty"`
	Flags         uint32  `json:"flags"`
	Touched       uint32  `json:"touched"`
	RolledBack    bool    `json:"rolled_back"`
	Returned      int     `json:"returned_sectors"`
	USBCode       int     `json:"libusb_error,omitempty"`
}

var catalogCode = regexp.MustCompile(`^[a-zA-Z0-9_.-]{1,128}$`)
var digestCode = regexp.MustCompile(`^[a-f0-9]{64}$`)
var transferError = regexp.MustCompile(`libusb(?: bulk read| bulk write| control transfer|_init)?(?: failed:)? -(1[0-2]|[1-9]|99)(?:[^0-9]|$)`)

func (d *Diagnostics) Add(c Check) {
	if d == nil {
		return
	}
	for _, p := range []*string{&c.Scope, &c.Kind, &c.State, &c.Field, &c.Feature, &c.Rule, &c.Image, &c.Phase, &c.HashScope} {
		if *p != "" && !catalogCode.MatchString(*p) {
			*p = "unknown"
		}
	}
	for _, p := range []*string{&c.Expected, &c.Actual, &c.Enabled, &c.ActualRaw} {
		if *p != "" && !digestCode.MatchString(*p) {
			*p = ""
		}
	}
	c.AfterTransaction = len(d.Transactions)
	d.Checks = append(d.Checks, c)
}
func (d *Diagnostics) Native(op, stage string, r *NativeTxResult, err error) {
	if d == nil {
		return
	}
	t := Transaction{Operation: op, Stage: stage}
	if r != nil {
		status := r.Status
		t.Status, t.FailedIndex, t.Touched, t.Flags, t.RolledBack, t.Returned = &status, r.FailedIndex, r.Touched, r.Flags, r.RolledBack, len(r.Sectors)
		t.Stage = "ok"
		if status != 0 {
			t.Stage = "native_status"
		}
	} else if err != nil {
		if m := transferError.FindStringSubmatch(err.Error()); m != nil {
			fmt.Sscanf(m[1], "%d", &t.USBCode)
			t.USBCode = -t.USBCode
		}
		if stage == "response" {
			for _, rule := range [][2]string{{"truncated native", "truncated"}, {"bad native reply", "magic"}, {"stale or mismatched", "nonce_or_version"}, {"native response sector", "count"}, {"native error response sector", "error_count"}, {"native diagnostic trailer", "trailer"}, {"native response length", "length"}} {
				if strings.HasPrefix(err.Error(), rule[0]) {
					t.Stage = rule[1]
					break
				}
			}
		}
	}
	d.Transactions = append(d.Transactions, t)
}

func position(scope, kind, state string, devices []string, dev, idx int, offset uint64) Check {
	c := Check{Scope: scope, Kind: kind, State: state, Index: &idx, Offset: fmt.Sprintf("0x%x", offset)}
	if dev >= 0 && dev < len(devices) {
		switch devices[dev] {
		case "/dev/nflasha15", "/dev/nflasha5", "/dev/nflasha8":
			c.Device = devices[dev]
		}
	}
	return c
}

func (b *ProfileBundle) scope() string {
	if b.ftpProfile {
		return "ftp"
	}
	return "main"
}
func (b *ProfileBundle) guard(row ProfileEntry, expected, actual, rule string) {
	if b.Diagnostics == nil {
		return
	}
	c := position(b.scope(), row.Role, "mismatch", b.Profile.Devices, row.Device, row.Index, row.DeviceOffset)
	c.Expected, c.Actual, c.Length = expected, actual, SectorSize
	if rule != "" {
		c.State = "compatible"
		c.Rule = rule
	}
	b.Diagnostics.Add(c)
}

func (c *Check) readback(got, want []byte) {
	c.Expected, c.Actual, c.Length = sha256Hex(want), sha256Hex(got), len(got)
	for i := 0; i < min(len(got), len(want)); i++ {
		if got[i] != want[i] {
			c.Changed = append(c.Changed, i)
		}
	}
}

func (d *Diagnostics) Readback(scope string, devices []string, rows []FL23Entry, got, want [][]byte) {
	if d == nil || got == nil {
		return
	}
	for i := 0; i < min(len(got), len(want), len(rows)); i++ {
		if bytes.Equal(got[i], want[i]) {
			continue
		}
		r := rows[i]
		c := position(scope, "readback", "mismatch", devices, r.Device, i, r.DeviceOffset)
		c.readback(got[i], want[i])
		d.Add(c)
	}
}
func (b *ProfileBundle) ObserveReadback(got, want [][]byte) {
	if b.Diagnostics == nil || got == nil {
		return
	}
	for i := 0; i < min(len(got), len(want), len(b.Profile.Entries)); i++ {
		if bytes.Equal(got[i], want[i]) {
			continue
		}
		r := b.Profile.Entries[i]
		c := position(b.scope(), "readback", "mismatch", b.Profile.Devices, r.Device, r.Index, r.DeviceOffset)
		c.readback(got[i], want[i])
		b.Diagnostics.Add(c)
	}
}

// Observe the entire returned batch, even when the planner will reject the
// first row. This read-only pass has no session and cannot choose a target.
func (d *Diagnostics) Recipe(scope string, r FL23Recipe, masks [][64]byte, sectors [][]byte) {
	if d == nil {
		return
	}
	for i := 0; i < min(len(r.Entries), len(sectors), len(masks)); i++ {
		row, sec := r.Entries[i], sectors[i]
		if len(sec) != SectorSize {
			continue
		}
		norm := maskedSector(sec, masks[i])
		c := position(scope, "unmanaged", "mismatch", r.Devices, row.Device, i, row.DeviceOffset)
		d.unmanaged(c, norm, row.UnmanagedSHA256)
		full := ""
		if len(row.SectorStates) > 0 {
			h := sha256Hex(sec)
			full = row.SectorStates[h]
			if full != "disabled" {
				c.Kind, c.Actual, c.Length = "sector_version", h, SectorSize
				if full == "enabled" || full == "previous" {
					c.State = full
				}
				for key, v := range row.SectorStates {
					if v == "disabled" {
						c.Expected = key
					}
					if v == "enabled" {
						c.Enabled = key
					}
				}
				d.Add(c)
			}
		}
		d.edits(c, sec, row.Edits, full == "previous")
	}
}
func maskedSector(raw []byte, mask [64]byte) []byte {
	norm := make([]byte, SectorSize)
	for k := range norm {
		if mask[k/8]&(1<<(k%8)) == 0 {
			norm[k] = raw[k]
		}
	}
	return norm
}
func (d *Diagnostics) unmanaged(c Check, norm []byte, want string) {
	if d == nil {
		return
	}
	if h := sha256Hex(norm); h != want {
		c.Expected, c.Actual, c.Length = want, h, len(norm)
		d.Add(c)
	}
}
func (d *Diagnostics) edits(c Check, sec []byte, edits []FL23Edit, previous bool) {
	if d == nil {
		return
	}
	for _, ed := range edits {
		if ed.Offset < 0 || ed.Offset > len(sec)-len(ed.Disabled) {
			continue
		}
		cur := sec[ed.Offset : ed.Offset+len(ed.Disabled)]
		if bytes.Equal(cur, ed.Disabled) {
			continue
		}
		c.Kind, c.Field, c.Length = "field", fmt.Sprintf("byte_%d", ed.Offset), len(cur)
		c.State = "unknown"
		if previous {
			c.State = "previous"
		} else if bytes.Equal(cur, ed.Enabled) {
			c.State = "enabled"
		} else {
			for _, old := range ed.Legacy {
				if bytes.Equal(cur, old) {
					c.State = "legacy"
					break
				}
			}
		}
		c.Expected, c.Enabled, c.Actual = sha256Hex(ed.Disabled), sha256Hex(ed.Enabled), sha256Hex(cur)
		d.Add(c)
	}
}

func (d *Diagnostics) cp(spec CPUnitSpec, stage string, data []byte, err error) {
	if d == nil {
		return
	}
	c := Check{Scope: "cp", Kind: stage, Field: fmt.Sprintf("key_%08x", spec.Key), State: "read_error", Length: len(data)}
	if err == nil {
		c.Expected, c.Enabled, c.Actual = spec.BeforeSHA256, spec.AfterSHA256, sha256Hex(data)
		switch c.Actual {
		case c.Expected:
			c.State = "stock"
		case c.Enabled:
			c.State = "enabled"
		default:
			c.State = "unknown"
		}
	}
	d.Add(c)
}
func (d *Diagnostics) setting(name, kind string, id uint32, raw []byte, err error) {
	if d == nil {
		return
	}
	c := Check{Scope: "setting", Kind: kind, Field: name, State: "unavailable", Values: map[string]int64{"id": int64(id)}}
	if err == nil && len(raw) > 0 && len(raw) <= 4 {
		c.State = "observed"
		c.Values["value"] = int64(decodeLittleUint(raw))
	}
	d.Add(c)
}
