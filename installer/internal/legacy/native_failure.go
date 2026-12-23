package legacy

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
)

// The two readers and their writers share the fixed F67D layout. Index in
// A67R is global (entries then guards), while F67D indexes each table locally.
const nativeDetailLen = 112

// ParseResponse binds failure diagnostics to the very same recipe and
// request that produced the reply. A report cannot change a transaction's
// status. In particular, never treat the padded reader output as good data.
func (r *FL23Recipe) ParseResponse(d *Diagnostics, scope string, raw, nonce []byte, before [][]byte) (*NativeTxResult, error) {
	count, op := len(r.Entries), scope+".read"
	if before != nil {
		count, op = 0, scope+".write"
	}
	result, err := ParseTransactionResponse(raw, nonce, count)
	d.Native(op, "response", result, err)
	if d == nil || err != nil || result.Status == 0 {
		return result, err
	}
	tx := &d.Transactions[len(d.Transactions)-1]
	// A failed reader reserves all output slots, even if no target was read.
	tx.ResponseSlots, tx.Returned = tx.Returned, 0
	if result.FailedIndex == nil {
		if result.Flags&2 != 0 {
			tx.Detail = "invalid_index"
		}
		return result, nil
	}
	index := int(*result.FailedIndex)
	var detail []byte
	if result.Flags&2 != 0 {
		detail = raw[len(raw)-nativeDetailLen:]
	}
	c, outcome := r.failure(scope, result.Status, index, detail, before)
	tx.Detail = outcome
	if before == nil && outcome == "verified_f67d" && c.Kind == "target-content" && index <= tx.ResponseSlots {
		tx.Returned = index
	}
	if c != nil {
		d.Add(*c)
	}
	return result, nil
}

func (r *FL23Recipe) failure(scope string, status int32, index int, detail []byte, before [][]byte) (*Check, string) {
	if index < 0 || index >= len(r.Entries)+len(r.Guards) {
		return nil, "invalid_index"
	}
	var c Check
	if index >= len(r.Entries) {
		index -= len(r.Entries)
		g := r.Guards[index]
		c = position(scope, "guard", "mismatch", r.Devices, g.Device, index, g.DeviceOffset)
		c.Expected, c.IgnoredOffsets = g.SHA256, g.IgnoredOffsets
		c.HashScope = "raw"
		if len(g.IgnoredOffsets) > 0 {
			c.HashScope = "normalized"
		}
		switch {
		case c.Device == "/dev/nflasha15" && g.DeviceOffset == 1024:
			c.Field = "ext2_superblock"
		case c.Device == "/dev/nflasha5" && g.DeviceOffset == 0:
			c.Field = "wbi2_header"
		}
	} else {
		e := r.Entries[index]
		c = position(scope, "target-content", "mismatch", r.Devices, e.Device, index, e.DeviceOffset)
		c.Expected, c.HashScope = e.UnmanagedSHA256, "normalized"
	}
	c.Length = SectorSize
	if c.Device == "" || !digestCode.MatchString(c.Expected) {
		return nil, "invalid_recipe"
	}
	// Older readers may return just the global index. Do not infer an
	// observed value or call a read error a digest mismatch.
	if len(detail) == 0 {
		if status == 4 {
			c.State = "read_error"
		} else if status != 1 || (before != nil && c.Kind != "guard") {
			return nil, "index_only"
		}
		return &c, "index_only"
	}
	if len(detail) != nativeDetailLen || string(detail[:4]) != "F67D" {
		return nil, "invalid_format"
	}
	phase, kind, local := binary.LittleEndian.Uint32(detail[4:8]), binary.LittleEndian.Uint32(detail[8:12]), binary.LittleEndian.Uint32(detail[12:16])
	if int(local) != index {
		return nil, "invalid_index"
	}
	if status != 1 && !(status == 8 && phase == 2 && before != nil) {
		return nil, "invalid_status"
	}
	c.Phase = "preflight"
	if phase == 2 && kind == 3 && before != nil {
		c.Phase = "write-recheck"
	} else if phase != 1 {
		return nil, "invalid_phase"
	}
	switch {
	case kind == 1 && c.Kind == "guard":
	case kind == 2 && c.Kind == "target-content":
	case kind == 3 && c.Kind == "target-content" && index < len(before) && len(before[index]) == SectorSize:
		expected := before[index]
		// During the second check the writer has already paused boot entries.
		e := r.Entries[index]
		if phase == 2 && e.BootEntry {
			if len(e.Edits) != 1 || len(e.Edits[0].Disabled) != 4 || e.Edits[0].Offset < 0 || e.Edits[0].Offset > SectorSize-4 {
				return nil, "invalid_recipe"
			}
			expected = bytes.Clone(expected)
			copy(expected[e.Edits[0].Offset:], e.Edits[0].Disabled)
		}
		c.Kind, c.HashScope, c.Expected = "preimage", "raw", sha256Hex(expected)
	default:
		return nil, "invalid_kind"
	}
	if hex.EncodeToString(detail[16:48]) != c.Expected {
		return nil, "invalid_expected"
	}
	c.Actual = hex.EncodeToString(detail[48:80])
	c.ActualRaw = hex.EncodeToString(detail[80:112])
	if c.Actual == c.Expected || (c.HashScope == "raw" && c.ActualRaw != c.Actual) {
		return nil, "invalid_actual"
	}
	return &c, "verified_f67d"
}
