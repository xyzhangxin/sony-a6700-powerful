package usb

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestPythonParityVectors(t *testing.T) {
	path := os.Getenv("PB_PARITY_VECTORS")
	if path == "" {
		return
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var vecs []struct {
		InputHex      string `json:"input_hex"`
		SHA1FaultyHex string `json:"sha1_faulty_hex"`
		AESCTRHex     string `json:"aes_ctr_hex"`
	}
	if err := json.Unmarshal(raw, &vecs); err != nil {
		t.Fatal(err)
	}
	for i, v := range vecs {
		in, err := hex.DecodeString(v.InputHex)
		if err != nil {
			t.Fatal(err)
		}
		gotSHA := SHA1Faulty(in)
		if hex.EncodeToString(gotSHA[:]) != v.SHA1FaultyHex {
			t.Fatalf("vector %d SHA1Faulty mismatch: got %x want %s", i, gotSHA, v.SHA1FaultyHex)
		}
		gotAES, err := AESCTRTransform(in)
		if err != nil {
			t.Fatal(err)
		}
		if hex.EncodeToString(gotAES) != v.AESCTRHex {
			t.Fatalf("vector %d AESCTR mismatch: got %x want %s", i, gotAES, v.AESCTRHex)
		}
	}
}

func TestSHA1FaultyMatchesSonyPMCA(t *testing.T) {
	// Verified against release/src/a6700_unlock/usb/reference/sony_pmca/crypto.py:sha1_faulty
	cases := []struct {
		in  []byte
		hex string
	}{
		{[]byte(""), "da39a3ee5e6b4b0d3255bfef95601890afd80709"},
		{[]byte("abc"), "a9993e364706816aba3e25717850c26c9cd0d89d"},
		// 36 bytes: length & 0x1f == 4 (triggers Sony's bit-length quirk!)
		{bytes.Repeat([]byte{0x41}, 36), ""},
	}
	for _, tc := range cases {
		got := SHA1Faulty(tc.in)
		if tc.hex != "" && hex.EncodeToString(got[:]) != tc.hex {
			t.Fatalf("SHA1Faulty(%x) = %x, want %s", tc.in, got, tc.hex)
		}
	}
	// Specifically verify 36-byte input differs from standard SHA-1 due to length&0x1f=4 quirk.
	q := SHA1Faulty(bytes.Repeat([]byte{0x41}, 36))
	std := sha1WithLength(bytes.Repeat([]byte{0x41}, 36), 36)
	if q == std {
		t.Fatal("SHA1Faulty must differ from standard SHA-1 for len>=32")
	}
}

func TestAESCTRAndBuildFileFrame(t *testing.T) {
	sample := make([]byte, 64)
	for i := range sample {
		sample[i] = byte(i)
	}
	frame, err := BuildFileFrame(sample, FileIDConfig, AreaJiritsu, TransferPlain, 1, JiritsuSetFile2)
	if err != nil {
		t.Fatal(err)
	}
	if len(frame) != 83 {
		t.Fatalf("frame len = %d, want 83", len(frame))
	}
	if !bytes.Equal(frame[12:16], []byte{0x01, 0x10, 0x10, 0x40}) {
		t.Fatalf("frame category/cmd = %x, want 01101040", frame[12:16])
	}

	enc, err := AESCTRTransform(sample)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Equal(enc, sample) {
		t.Fatal("AES-CTR did not encrypt")
	}
	dec, err := AESCTRTransform(enc)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(dec, sample) {
		t.Fatal("AES-CTR round-trip mismatch")
	}
}

type mockTimeoutZLPEndpoint struct {
	readStep int
	payload  []byte
}

func (m *mockTimeoutZLPEndpoint) ProductID() uint16     { return PIDSenser }
func (m *mockTimeoutZLPEndpoint) InterfaceClass() uint8 { return 0xff }
func (m *mockTimeoutZLPEndpoint) ControlOut(ControlRequest, int) error {
	return nil
}
func (m *mockTimeoutZLPEndpoint) BulkWrite(data []byte, _ int) (int, error) {
	return len(data), nil
}
func (m *mockTimeoutZLPEndpoint) BulkRead(maxLen int, _ int) ([]byte, error) {
	m.readStep++
	switch m.readStep {
	case 1:
		// 12-byte Senser header: size=8192, pfunc=0x0040, seq=1, code=0
		hdr := make([]byte, SenserHeaderSize)
		hdr[0], hdr[1] = 0x00, 0x20 // 8192 LE
		hdr[4], hdr[5] = 0x40, 0x00 // PFuncAdjustControl
		hdr[6], hdr[7] = 0x01, 0x00 // seq 1
		return hdr, nil
	case 2:
		return m.payload[:maxLen], nil
	default:
		return nil, &testErr{"libusb bulk read failed: -7"}
	}
}
func (m *mockTimeoutZLPEndpoint) Close() error { return nil }

type testErr struct{ msg string }

func (e *testErr) Error() string { return e.msg }

func TestReadCPUnitZLPTimeoutDiagnostics(t *testing.T) {
	ep := &mockTimeoutZLPEndpoint{payload: make([]byte, 8192)}
	sess := &ServiceSession{Channel: NewSenserChannel(ep)}
	_, err := sess.ReadCPUnit(0x02a40001, 8192)
	if err == nil {
		t.Fatal("expected ZLP timeout error")
	}
	if !sess.TransportUncertain {
		t.Fatal("ZLP timeout must mark TransportUncertain=true")
	}
	msg := err.Error()
	for _, want := range []string{"0x02a40001", "ZLP", "WinUSB", "-7"} {
		if !bytes.Contains([]byte(msg), []byte(want)) {
			t.Fatalf("error %q missing expected diagnostic token %q", msg, want)
		}
	}
}

type mockJiritsuEndpoint struct {
	files            map[byte][]byte
	alias            string
	commands         []uint16
	nextResp         []byte
	getHook          func(id byte, call int) (status uint32, data []byte, override bool)
	getCalls         map[byte]int
	ignoreDeleteFor  map[byte]bool
	dlopenExecutions int
}

func newMockJiritsuEndpoint(files map[byte][]byte) *mockJiritsuEndpoint {
	cp := make(map[byte][]byte, len(files))
	for k, v := range files {
		cp[k] = append([]byte(nil), v...)
	}
	return &mockJiritsuEndpoint{
		files:    cp,
		getCalls: make(map[byte]int),
	}
}

func (m *mockJiritsuEndpoint) ProductID() uint16                      { return PIDSenser }
func (m *mockJiritsuEndpoint) InterfaceClass() uint8                  { return 0xff }
func (m *mockJiritsuEndpoint) ControlOut(ControlRequest, int) error   { return nil }
func (m *mockJiritsuEndpoint) Close() error                           { return nil }
func (m *mockJiritsuEndpoint) BulkWrite(frame []byte, _ int) (int, error) {
	pfunc := binary.LittleEndian.Uint16(frame[4:6])
	seq := binary.LittleEndian.Uint16(frame[6:8])
	body := frame[SenserHeaderSize:]
	cmd := binary.LittleEndian.Uint16(body[2:4])
	data := body[4:]
	m.commands = append(m.commands, cmd)

	var status uint32
	var respData []byte

	switch cmd {
	case JiritsuMountCode:
		status = 0
	case JiritsuGetFile:
		id := data[1]
		m.getCalls[id]++
		if m.getHook != nil {
			if st, d, ok := m.getHook(id, m.getCalls[id]); ok {
				status, respData = st, d
				break
			}
		}
		if content, ok := m.files[id]; ok {
			respData = append([]byte(nil), content...)
		} else {
			status = JiritsuStatusFileNotFound
		}
	case JiritsuSetFile2:
		id := data[1]
		content := append([]byte(nil), data[3:]...)
		if id == FileIDAlias && m.alias == "/tmp/jiritsu/./libJit.so" {
			m.files[FileIDLibJit] = content
		} else {
			m.files[id] = content
		}
	case JiritsuSetFile:
		id := data[1]
		m.files[id] = append([]byte(nil), data[3:]...)
		if id == FileIDLibJit {
			m.dlopenExecutions++
			m.files[FileIDConfig] = []byte("ok-reply")
		}
	case JiritsuSetAlias:
		m.alias = string(data[1:])
	case JiritsuFileDelete:
		id := data[1]
		if !m.ignoreDeleteFor[id] {
			delete(m.files, id)
		}
	default:
		status = 0x10000201
	}

	respBody := make([]byte, 4+len(respData))
	binary.LittleEndian.PutUint32(respBody[0:4], status)
	copy(respBody[4:], respData)

	out := make([]byte, SenserHeaderSize+len(respBody))
	binary.LittleEndian.PutUint32(out[0:4], uint32(len(respBody)))
	binary.LittleEndian.PutUint16(out[4:6], pfunc)
	binary.LittleEndian.PutUint16(out[6:8], seq)
	copy(out[SenserHeaderSize:], respBody)
	m.nextResp = out
	return len(frame), nil
}

func (m *mockJiritsuEndpoint) BulkRead(maxLen int, _ int) ([]byte, error) {
	if len(m.nextResp) == 0 {
		return nil, &testErr{"unexpected empty read"}
	}
	n := maxLen
	if n > len(m.nextResp) {
		n = len(m.nextResp)
	}
	part := append([]byte(nil), m.nextResp[:n]...)
	m.nextResp = m.nextResp[n:]
	return part, nil
}

func TestServiceSessionWildcardAbsentLibJitRestoresByDelete(t *testing.T) {
	origCfg := []byte("original-tmmc-jit")
	ep := newMockJiritsuEndpoint(map[byte][]byte{
		FileIDConfig: origCfg,
		// FileIDLibJit intentionally absent (e.g. unlinked by Project Wildcard).
	})
	runDir := t.TempDir()
	svc, err := OpenServiceSession(NewSenserChannel(ep), runDir)
	if err != nil {
		t.Fatalf("OpenServiceSession failed when libJit.so is absent: %v", err)
	}
	if _, err := os.Stat(filepath.Join(runDir, "service-0.before")); err != nil {
		t.Fatalf("expected service-0.before to be saved: %v", err)
	}
	if _, err := os.Stat(filepath.Join(runDir, "service-2.absent")); err != nil {
		t.Fatalf("expected service-2.absent marker to be saved: %v", err)
	}

	reply, err := svc.Invoke([]byte("elf-payload"), []byte("req-cfg"))
	if err != nil {
		t.Fatalf("Invoke failed: %v", err)
	}
	if string(reply) != "ok-reply" || ep.dlopenExecutions != 1 {
		t.Fatalf("unexpected invoke result: reply=%q dlopen=%d", reply, ep.dlopenExecutions)
	}

	if err := svc.Restore(); err != nil {
		t.Fatalf("Restore failed: %v", err)
	}
	if !svc.ServiceRestored || svc.TransportUncertain {
		t.Fatalf("unexpected restore flags: restored=%v uncertain=%v", svc.ServiceRestored, svc.TransportUncertain)
	}
	if _, exists := ep.files[FileIDLibJit]; exists {
		t.Fatal("expected absent libJit.so to be deleted on restore")
	}
	if !bytes.Equal(ep.files[FileIDConfig], origCfg) {
		t.Fatalf("config not restored: got %q want %q", ep.files[FileIDConfig], origCfg)
	}
	for _, cmd := range ep.commands {
		if cmd == JiritsuSetAlias {
			t.Fatal("must not set restore alias when libJit.so was originally absent")
		}
	}
	if ep.dlopenExecutions != 1 {
		t.Fatalf("restore must never trigger dlopen (got %d executions)", ep.dlopenExecutions)
	}
}

func TestServiceSessionBothFilesAbsentAndPresentFlows(t *testing.T) {
	// Case 1: Both service files absent -> both deleted & verified absent on restore.
	epAbsent := newMockJiritsuEndpoint(nil)
	svc, err := OpenServiceSession(NewSenserChannel(epAbsent), t.TempDir())
	if err != nil {
		t.Fatalf("OpenServiceSession failed when both files absent: %v", err)
	}
	if _, err := svc.Invoke([]byte("elf"), []byte("cfg")); err != nil {
		t.Fatalf("Invoke failed: %v", err)
	}
	if err := svc.Restore(); err != nil {
		t.Fatalf("Restore failed: %v", err)
	}
	if len(epAbsent.files) != 0 {
		t.Fatalf("expected both service files removed, left: %v", epAbsent.files)
	}

	// Case 2: Both files present -> traditional alias writeback, never calls JiritsuFileDelete.
	origCfg := []byte("stock-cfg")
	origLib := []byte("stock-lib")
	epPresent := newMockJiritsuEndpoint(map[byte][]byte{
		FileIDConfig: origCfg,
		FileIDLibJit: origLib,
	})
	svc2, err := OpenServiceSession(NewSenserChannel(epPresent), t.TempDir())
	if err != nil {
		t.Fatalf("OpenServiceSession failed when both present: %v", err)
	}
	if _, err := svc2.Invoke([]byte("elf"), []byte("cfg")); err != nil {
		t.Fatalf("Invoke failed: %v", err)
	}
	if err := svc2.Restore(); err != nil {
		t.Fatalf("Restore failed: %v", err)
	}
	if !bytes.Equal(epPresent.files[FileIDConfig], origCfg) || !bytes.Equal(epPresent.files[FileIDLibJit], origLib) {
		t.Fatal("present service files not restored byte-for-byte")
	}
	for _, cmd := range epPresent.commands {
		if cmd == JiritsuFileDelete {
			t.Fatal("must not call JiritsuFileDelete when both service files were originally present")
		}
	}
}

func TestServiceSessionRejectsNonNotFoundErrorsAndFailedDeleteReadback(t *testing.T) {
	// 1. Non-0x10000006 error (e.g. jbusy 0x10000011) must still block session open.
	epBusy := newMockJiritsuEndpoint(map[byte][]byte{FileIDConfig: []byte("cfg")})
	epBusy.getHook = func(id byte, _ int) (uint32, []byte, bool) {
		if id == FileIDLibJit {
			return 0x10000011, nil, true
		}
		return 0, nil, false
	}
	if _, err := OpenServiceSession(NewSenserChannel(epBusy), t.TempDir()); err == nil {
		t.Fatal("expected OpenServiceSession to reject jbusy status 0x10000011")
	}

	// 2. Unstable absence (first read 0x10000006, second read returns bytes) must block.
	epFlaky := newMockJiritsuEndpoint(map[byte][]byte{FileIDConfig: []byte("cfg")})
	epFlaky.getHook = func(id byte, call int) (uint32, []byte, bool) {
		if id == FileIDLibJit && call == 1 {
			return JiritsuStatusFileNotFound, nil, true
		}
		if id == FileIDLibJit && call == 2 {
			return 0, []byte("appeared"), true
		}
		return 0, nil, false
	}
	if _, err := OpenServiceSession(NewSenserChannel(epFlaky), t.TempDir()); err == nil {
		t.Fatal("expected OpenServiceSession to reject unstable absent baseline")
	}

	// 3. Delete restore readback still finds libJit.so -> must fail and mark TransportUncertain.
	epSticky := newMockJiritsuEndpoint(map[byte][]byte{FileIDConfig: []byte("cfg")})
	epSticky.ignoreDeleteFor = map[byte]bool{FileIDLibJit: true}
	svc, err := OpenServiceSession(NewSenserChannel(epSticky), t.TempDir())
	if err != nil {
		t.Fatalf("OpenServiceSession failed: %v", err)
	}
	if _, err := svc.Invoke([]byte("elf"), []byte("cfg")); err != nil {
		t.Fatalf("Invoke failed: %v", err)
	}
	if err := svc.Restore(); err == nil || !svc.TransportUncertain {
		t.Fatalf("expected Restore failure with TransportUncertain=true, got err=%v uncertain=%v", err, svc.TransportUncertain)
	}
}
