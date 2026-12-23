package migrator

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"hash/crc32"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

// Only a completed PBCST01 confirmation, no pending image or trial.
type slotRule struct {
	Bytes   uint32 `json:"bytes"`
	Code    uint64 `json:"code"`
	Runtime string `json:"sha256"`
}

type confirmedSlot struct {
	Mask  int64
	Code  uint64
	Proof string
}

// Derive the exact state independently of the native helper. The signed
// policy may activate a subset of that tool's compiled table, never extend it.
func (c *compatibility) bindSlots(tool []byte, target uint64) bool {
	if len(c.Slots) == 0 || len(c.Slots) > 64 {
		return false
	}
	c.confirmed = make(map[string]uint64, len(c.Slots))
	seen := map[string]bool{}
	var last uint64
	for _, row := range c.Slots {
		if row.Code < 10000 || row.Code >= target || row.Code <= last || row.Bytes == 0 || row.Bytes > 0x200000 || !shaPattern.MatchString(row.Runtime) || seen[row.Runtime] {
			return false
		}
		last = row.Code
		seen[row.Runtime] = true
		runtime, _ := hex.DecodeString(row.Runtime)
		var state [128]byte
		copy(state[:], "PBCST01")
		state[8], state[20] = 1, 1
		binary.LittleEndian.PutUint64(state[24:], row.Code)
		binary.LittleEndian.PutUint32(state[32:], row.Bytes)
		copy(state[56:88], runtime)
		binary.LittleEndian.PutUint32(state[120:], crc32.ChecksumIEEE(state[:120]))
		proof := sha256.Sum256(state[:])
		// Slot is two little-endian u64s followed by two SHA-256 values.
		var compiled [80]byte
		binary.LittleEndian.PutUint64(compiled[:], row.Code)
		binary.LittleEndian.PutUint64(compiled[8:], uint64(row.Bytes))
		copy(compiled[16:], proof[:])
		copy(compiled[48:], runtime)
		if !bytes.Contains(tool, compiled[:]) {
			return false
		}
		c.confirmed[hex.EncodeToString(proof[:])] = row.Code
	}
	return true
}

func (e *Engine) checkedSlots(sess usb.CameraSession) (confirmedSlot, error) {
	invalid := confirmedSlot{Mask: -1}
	state, err := e.PB.SettingFileOp(sess, 6, 0, nil)
	if err != nil {
		return invalid, err
	}
	if state.Err == 0 {
		switch state.Bytes {
		case 0:
			return confirmedSlot{}, nil
		case 2, 3:
			proof, err := e.PB.SettingFileOp(sess, 8, 0, nil)
			if err != nil {
				return invalid, err
			}
			code, known := e.policy.confirmed[proof.SHA256]
			if proof.Err == 0 && proof.Bytes == state.Bytes && known {
				e.PB.Diagnostics.Add(legacy.Check{Scope: "carrier", Kind: "slot_proof", State: "verified", Values: map[string]int64{"code": int64(code), "mask": state.Bytes}})
				return confirmedSlot{Mask: state.Bytes, Code: code, Proof: proof.SHA256}, nil
			}
			e.PB.Diagnostics.Add(legacy.Check{Scope: "carrier", Kind: "slot_proof", State: "mismatch"})
		}
	}
	return invalid, errors.New("核心槽位未通过验证，可能存在待确认的升级或其他版本。已停止 USB 修复。")
}
