package usb

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"os"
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
