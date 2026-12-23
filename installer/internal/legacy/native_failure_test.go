package legacy

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"testing"
)

func TestGuardDetailValidation(t *testing.T) {
	nonce := bytes.Repeat([]byte{9}, 16)
	digest := bytes.Repeat([]byte{1}, 32)
	r := FL23Recipe{Devices: []string{"/dev/nflasha5"}, Entries: []FL23Entry{{UnmanagedSHA256: sha256Hex(nil)}}, Guards: []FL23Guard{{SHA256: sha256Hex(nil)}, {SHA256: "0101010101010101010101010101010101010101010101010101010101010101"}}}
	makeFrame := func() []byte {
		b := make([]byte, ReplyHeaderLen+nativeDetailLen)
		copy(b, "A67R")
		b[4] = 1
		copy(b[8:], nonce)
		b[24], b[32], b[40] = 1, 2, 2
		detail := b[ReplyHeaderLen:]
		copy(detail, "F67D")
		detail[4], detail[8], detail[12] = 1, 1, 1
		copy(detail[16:], digest)
		for i := 48; i < len(detail); i++ {
			detail[i] = 2
		}
		return b
	}
	for _, tc := range []struct {
		name    string
		at      int
		value   byte
		outcome string
	}{
		{"valid", 4, 1, "verified_f67d"}, {"magic", 44, 0, "invalid_format"}, {"phase", 48, 2, "invalid_phase"},
		{"type", 52, 2, "invalid_kind"}, {"relative", 56, 0, "invalid_index"}, {"global", 32, 255, "invalid_index"},
		{"expected", 60, 4, "invalid_expected"}, {"raw", 124, 3, "invalid_actual"}, {"status", 24, 4, "invalid_status"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			b := makeFrame()
			b[tc.at] = tc.value
			var d Diagnostics
			res, err := r.ParseResponse(&d, "base", b, nonce, nil)
			if err != nil || res.Status == 0 || d.Transactions[0].Detail != tc.outcome {
				t.Fatal(res, err, d)
			}
			if tc.name == "valid" {
				if len(d.Checks) != 1 || *d.Checks[0].Index != 1 || d.Checks[0].Field != "wbi2_header" || d.Checks[0].Kind != "guard" {
					t.Fatal(d)
				}
			} else if len(d.Checks) != 0 {
				t.Fatal("unverified digest in report")
			}
		})
	}
	for _, mode := range []string{"nonce", "truncated", "success_with_trailer"} {
		b := makeFrame()
		switch mode {
		case "nonce":
			b[8]++
		case "truncated":
			b = b[:len(b)-1]
		case "success_with_trailer":
			b[24] = 0
		}
		var d Diagnostics
		if _, err := r.ParseResponse(&d, "base", b, nonce, [][]byte{make([]byte, SectorSize)}); err == nil || len(d.Checks) != 0 {
			t.Fatal(mode)
		}
	}
	for _, status := range []byte{1, 4} {
		b := makeFrame()[:ReplyHeaderLen]
		b[24], b[40] = status, 0
		var d Diagnostics
		result, err := r.ParseResponse(&d, "base", b, nonce, nil)
		if err != nil || result.Status == 0 || len(d.Checks) != 1 || d.Checks[0].Actual != "" || d.Checks[0].Expected == "" || (status == 4) != (d.Checks[0].State == "read_error") {
			t.Fatal(d, err)
		}
	}
}

func TestNativeTargetAndPreimage(t *testing.T) {
	data := bytes.Repeat([]byte{7}, SectorSize)
	r := FL23Recipe{Devices: []string{"/dev/nflasha15"}, Entries: []FL23Entry{{DeviceOffset: 512, UnmanagedSHA256: sha256Hex(data), BootEntry: true, Edits: []FL23Edit{{Offset: 5, Disabled: make([]byte, 4)}}}}}
	for _, test := range []struct {
		phase, kind uint32
		label       string
	}{{1, 2, "target-content"}, {1, 3, "preimage"}, {2, 3, "preimage"}} {
		expected := bytes.Clone(data)
		if test.phase == 2 {
			clear(expected[5:9])
		}
		detail := make([]byte, nativeDetailLen)
		copy(detail, "F67D")
		binary.LittleEndian.PutUint32(detail[4:], test.phase)
		binary.LittleEndian.PutUint32(detail[8:], test.kind)
		hash := sha256.Sum256(expected)
		copy(detail[16:], hash[:])
		actual := sha256.Sum256([]byte("synthetic"))
		copy(detail[48:], actual[:])
		copy(detail[80:], actual[:])
		c, code := r.failure("base", 1, 0, detail, [][]byte{data})
		if code != "verified_f67d" || c.Kind != test.label || c.Expected != sha256Hex(expected) || data[5] != 7 {
			t.Fatal(c, code)
		}
		if test.kind == 3 {
			if _, code := r.failure("base", 1, 0, detail, nil); code == "verified_f67d" {
				t.Fatal("reader accepted writer-only detail")
			}
		}
	}
}
