package legacy

import (
	"encoding/binary"
	"encoding/json"
	"strings"
	"testing"
)

func TestParseCloseStateDerivedFTPFields(t *testing.T) {
	var man closeStateManifest
	if err := json.Unmarshal([]byte(`{"fields":[
		{"id":23,"name":"movie_recording_status","width":4},
		{"id":1445,"name":"setting_ftp_function","width":4},
		{"id":3595,"name":"ftp_disconnecting_state","width":4},
		{"id":3603,"name":"ftp_function_internal_state","width":4},
		{"id":3604,"name":"ftp_current_connecting_method","width":4},
		{"id":613,"name":"ftp_transfer_canceling","width":4},
		{"id":2366,"name":"ftp_transfer_state","width":4},
		{"id":3610,"name":"ftp_stopping","width":4}
	]}`), &man); err != nil {
		t.Fatal(err)
	}
	obs := &CloseObserver{closeStateMan: man, policy: SettingPolicy{Derived: []string{"ftp_function_internal_state", "ftp_current_connecting_method", "ftp_disconnecting_state"}}}
	nonce := []byte("0123456789abcdef")
	makeRaw := func(settingShadow uint32, methodCur, methodShd uint32) []byte {
		raw := make([]byte, 1068)
		copy(raw[0:4], "A67B")
		binary.LittleEndian.PutUint32(raw[4:8], 1)
		copy(raw[8:24], nonce)
		binary.LittleEndian.PutUint32(raw[24:28], 0)
		binary.LittleEndian.PutUint64(raw[44+0*8:], 1)
		binary.LittleEndian.PutUint64(raw[44+4*8:], 2)
		binary.LittleEndian.PutUint64(raw[44+5*8:], uint64(len(obs.closeStateMan.Fields)))
		rows := [][4]uint32{
			{0x0017, 4, 0, 0},
			{0x05a5, 4, 1, settingShadow},
			{0x0e0b, 4, 2, 0},
			{0x0e13, 4, 0, 1},
			{0x0e14, 4, methodCur, methodShd},
			{0x0265, 4, 1, 1},
			{0x093e, 4, 10, 10},
			{0x0e1a, 4, 1, 1},
		}
		for i, r := range rows {
			off := 300 + i*16
			binary.LittleEndian.PutUint32(raw[off:off+4], r[0])
			binary.LittleEndian.PutUint32(raw[off+4:off+8], r[1])
			binary.LittleEndian.PutUint32(raw[off+8:off+12], r[2])
			binary.LittleEndian.PutUint32(raw[off+12:off+16], r[3])
		}
		return raw
	}

	vals, meta, err := obs.parseCloseStateReply(makeRaw(1, 3, 0), nonce)
	if err != nil {
		t.Fatalf("expected derived FTP fields with cur!=shd to succeed, got: %v", err)
	}
	if vals[0x0e14] != 3 || !meta.quiescent || !meta.resourcesIdle {
		t.Fatalf("unexpected parse result: vals=%v meta=%+v", vals, meta)
	}

	_, _, err = obs.parseCloseStateReply(makeRaw(0, 3, 0), nonce)
	if err == nil || !strings.Contains(err.Error(), "setting_ftp_function") {
		t.Fatalf("expected setting_ftp_function shadow mismatch to fail, got: %v", err)
	}
}
