package usb

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/md5"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"math/bits"
	"path/filepath"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
)

const (
	SonyVendorID uint16 = 0x054C
	PIDMassA6700 uint16 = 0x0E76
	PIDMassAlt   uint16 = 0x047D
	PIDSenser    uint16 = 0x0336
	PIDSenserAlt uint16 = 0x02A9

	AuthPacketSize   = 0x204
	AuthDataSize     = 0x200
	SenserHeaderSize = 12
	SenserMinSize    = 0x200
	SenserMaxSize    = 0x100000

	PFuncProductInfo   uint16 = 0x0010
	PFuncAdjustControl uint16 = 0x0040

	JiritsuCategory   uint16 = 0x1001
	JiritsuMountCode  uint16 = 0x4002
	JiritsuSetFile    uint16 = 0x4007
	JiritsuGetFile    uint16 = 0x4008
	JiritsuFileDelete uint16 = 0x4009
	JiritsuSetAlias   uint16 = 0x400F
	JiritsuSetFile2   uint16 = 0x4010

	// JiritsuStatusFileNotFound is returned by adj_cmd_get_file (0x4008) when
	// CFileAccess::stat fails ("adj_cmd_get_file: file non-existent", wire 06000010).
	JiritsuStatusFileNotFound uint32 = 0x10000006

	AreaJiritsu   byte = 0x00
	FileIDConfig  byte = 0x00
	FileIDLibJit  byte = 0x02
	FileIDAlias   byte = 0xFF
	TransferPlain byte = 0x00
	TransferAES   byte = 0x01
)

// InzoneBudsPIDs are Sony audio devices that must never be confused with cameras.
var InzoneBudsPIDs = map[uint16]bool{
	0x0EC2: true,
	0x0EC3: true,
	0x0F53: true,
	0x0F54: true,
}

type ControlRequest struct {
	RequestType uint8
	Request     uint8
	Value       uint16
	Index       uint16
}

var (
	StartSenser = ControlRequest{0x43, 0x01, 0x37FF, 0xD7AA}
	StopSenser  = ControlRequest{0x43, 0x01, 0xC800, 0x2855}
)

// SHA1Faulty reproduces the exact Sony Senser SHA-1 length quirk:
// pads and hashes message using (len(message) & 0x1f) as the bit-length source.
func SHA1Faulty(message []byte) [20]byte {
	return sha1WithLength(message, len(message)&0x1f)
}

func sha1WithLength(message []byte, length int) [20]byte {
	var h0 uint32 = 0x67452301
	var h1 uint32 = 0xEFCDAB89
	var h2 uint32 = 0x98BADCFE
	var h3 uint32 = 0x10325476
	var h4 uint32 = 0xC3D2E1F0

	padZero := (56 - (len(message)+1)%64 + 64) % 64
	buf := make([]byte, 0, len(message)+1+padZero+8)
	buf = append(buf, message...)
	buf = append(buf, 0x80)
	for i := 0; i < padZero; i++ {
		buf = append(buf, 0)
	}
	var lenBits [8]byte
	binary.BigEndian.PutUint64(lenBits[:], uint64(length)*8)
	buf = append(buf, lenBits[:]...)

	var w [80]uint32
	for off := 0; off < len(buf); off += 64 {
		for j := 0; j < 16; j++ {
			w[j] = binary.BigEndian.Uint32(buf[off+j*4 : off+j*4+4])
		}
		for j := 16; j < 80; j++ {
			w[j] = bits.RotateLeft32(w[j-3]^w[j-8]^w[j-14]^w[j-16], 1)
		}
		a, b, c, d, e := h0, h1, h2, h3, h4
		for i := 0; i < 80; i++ {
			var f, k uint32
			switch {
			case i <= 19:
				f = d ^ (b & (c ^ d))
				k = 0x5A827999
			case i <= 39:
				f = b ^ c ^ d
				k = 0x6ED9EBA1
			case i <= 59:
				f = (b & c) | (b & d) | (c & d)
				k = 0x8F1BBCDC
			default:
				f = b ^ c ^ d
				k = 0xCA62C1D6
			}
			tmp := bits.RotateLeft32(a, 5) + f + e + k + w[i]
			e = d
			d = c
			c = bits.RotateLeft32(b, 30)
			b = a
			a = tmp
		}
		h0 += a
		h1 += b
		h2 += c
		h3 += d
		h4 += e
	}

	var out [20]byte
	binary.BigEndian.PutUint32(out[0:4], h0)
	binary.BigEndian.PutUint32(out[4:8], h1)
	binary.BigEndian.PutUint32(out[8:12], h2)
	binary.BigEndian.PutUint32(out[12:16], h3)
	binary.BigEndian.PutUint32(out[16:20], h4)
	return out
}

// JiritsuAESKey returns MD5("jiritsu team\x00\x00\x00\x00").
func JiritsuAESKey() [16]byte {
	return md5.Sum([]byte("jiritsu team\x00\x00\x00\x00"))
}

// JiritsuAESIV returns 0x00..0x0f.
func JiritsuAESIV() [16]byte {
	var iv [16]byte
	for i := range iv {
		iv[i] = byte(i)
	}
	return iv
}

// AESCTRTransform performs symmetric libCommuTalk AES-128-CTR transformation.
func AESCTRTransform(data []byte) ([]byte, error) {
	key := JiritsuAESKey()
	iv := JiritsuAESIV()
	block, err := aes.NewCipher(key[:])
	if err != nil {
		return nil, err
	}
	out := make([]byte, len(data))
	stream := cipher.NewCTR(block, iv[:])
	stream.XORKeyStream(out, data)
	return out, nil
}

// BuildFileFrame builds a complete Senser + AdjustControl Jiritsu wire frame.
func BuildFileFrame(data []byte, fileID, area, transferMode byte, sequence, command uint16) ([]byte, error) {
	bodyData := data
	if transferMode == TransferAES {
		var err error
		bodyData, err = AESCTRTransform(data)
		if err != nil {
			return nil, err
		}
	} else if transferMode != TransferPlain {
		return nil, fmt.Errorf("unsupported transfer mode: 0x%02x", transferMode)
	}
	payload := make([]byte, 3+len(bodyData))
	payload[0] = area
	payload[1] = fileID
	payload[2] = transferMode
	copy(payload[3:], bodyData)

	body := make([]byte, 4+len(payload))
	binary.LittleEndian.PutUint16(body[0:2], JiritsuCategory)
	binary.LittleEndian.PutUint16(body[2:4], command)
	copy(body[4:], payload)

	frame := make([]byte, SenserHeaderSize+len(body))
	binary.LittleEndian.PutUint32(frame[0:4], uint32(len(body)))
	binary.LittleEndian.PutUint16(frame[4:6], PFuncAdjustControl)
	binary.LittleEndian.PutUint16(frame[6:8], sequence)
	copy(frame[SenserHeaderSize:], body)
	return frame, nil
}

// RawBulkEndpoint abstracts one opened Sony USB target (MSC or Senser 0x0336).
type RawBulkEndpoint interface {
	ProductID() uint16
	InterfaceClass() uint8
	ControlOut(req ControlRequest, timeoutMs int) error
	BulkWrite(data []byte, timeoutMs int) (int, error)
	BulkRead(maxLen int, timeoutMs int) ([]byte, error)
	Close() error
}

// AuthenticateTarget performs the verified 3-round Sony Senser USB authentication.
func AuthenticateTarget(ep RawBulkEndpoint) error {
	// Control transfer status may stall on some cameras while auth succeeds.
	_ = ep.ControlOut(StartSenser, 3000)

	sendAuth := func(command uint16, data []byte) (uint16, []byte, error) {
		if len(data) > AuthDataSize {
			return 0, nil, errors.New("authentication data exceeds 512 bytes")
		}
		frame := make([]byte, AuthPacketSize)
		binary.BigEndian.PutUint16(frame[0:2], ^command)
		binary.BigEndian.PutUint16(frame[2:4], 0)
		copy(frame[4:], data)
		n, err := ep.BulkWrite(frame, 5000)
		if err != nil {
			return 0, nil, fmt.Errorf("auth write cmd %d: %w", command, err)
		}
		if n != len(frame) {
			return 0, nil, fmt.Errorf("short auth write: %d/%d", n, len(frame))
		}
		resp, err := ep.BulkRead(AuthPacketSize, 5000)
		if err != nil {
			return 0, nil, fmt.Errorf("auth read cmd %d: %w", command, err)
		}
		if len(resp) != AuthPacketSize {
			return 0, nil, fmt.Errorf("auth response length %d != %d", len(resp), AuthPacketSize)
		}
		respCmd := binary.BigEndian.Uint16(resp[0:2])
		salt := binary.BigEndian.Uint16(resp[2:4])
		result := (^respCmd) - salt
		return result, resp[4:], nil
	}

	for round := 0; round < 3; round++ {
		res, challenge, err := sendAuth(1, nil)
		if err != nil {
			return err
		}
		if res != 2 && res != 8 {
			return fmt.Errorf("authentication challenge round %d returned %d", round+1, res)
		}
		var challengeData []byte
		if ep.ProductID() == PIDSenser {
			key := senserKeysSha1[round]
			if res == 8 {
				key = senserKeysSha256[round]
			}
			challengeData = make([]byte, 0, len(challenge)+len(key))
			challengeData = append(challengeData, challenge...)
			challengeData = append(challengeData, key...)
		} else {
			challengeData = challenge[:4]
		}
		var digest []byte
		if res == 2 {
			d := SHA1Faulty(challengeData)
			digest = d[:]
		} else {
			d := sha256.Sum256(challengeData)
			digest = d[:]
		}
		proof := make([]byte, 1+len(digest))
		proof[0] = 0x01
		copy(proof[1:], digest)
		res2, _, err := sendAuth(3, proof)
		if err != nil {
			return err
		}
		if res2 != 4 {
			return fmt.Errorf("authentication proof round %d returned %d", round+1, res2)
		}
	}

	res, completion, err := sendAuth(5, nil)
	if err != nil {
		return err
	}
	if res != 6 {
		return fmt.Errorf("authentication completion returned %d", res)
	}
	if len(completion) == 0 || completion[0] != 1 {
		return fmt.Errorf("authentication completed with camera error 0x%02x", completion[0])
	}
	return nil
}

// SenserChannel handles framed Senser pFunc packets after second authentication.
type SenserChannel struct {
	ep       RawBulkEndpoint
	sequence uint16
}

func NewSenserChannel(ep RawBulkEndpoint) *SenserChannel {
	return &SenserChannel{ep: ep, sequence: 1}
}

func (c *SenserChannel) Send(pfunc uint16, body []byte) (byte, []byte, error) {
	if c.sequence == 0 {
		return 0, nil, errors.New("Senser sequence exhausted; close session without retrying")
	}
	if len(body) > SenserMaxSize {
		return 0, nil, errors.New("Senser request exceeds maximum single packet size")
	}
	frame := make([]byte, SenserHeaderSize+len(body))
	binary.LittleEndian.PutUint32(frame[0:4], uint32(len(body)))
	binary.LittleEndian.PutUint16(frame[4:6], pfunc)
	binary.LittleEndian.PutUint16(frame[6:8], c.sequence)
	copy(frame[SenserHeaderSize:], body)

	sent, err := c.ep.BulkWrite(frame, 10000)
	if err != nil {
		return 0, nil, err
	}
	if sent != len(frame) {
		return 0, nil, errors.New("short USB transfer; do not automatically retry a writer")
	}

	minRead := SenserHeaderSize
	if c.ep.ProductID() != PIDSenser && SenserMinSize > minRead {
		minRead = SenserMinSize
	}
	resp, err := c.ep.BulkRead(minRead, 10000)
	if err != nil {
		return 0, nil, err
	}
	if len(resp) < SenserHeaderSize {
		return 0, nil, errors.New("Senser response shorter than 12-byte header")
	}
	size := binary.LittleEndian.Uint32(resp[0:4])
	respPFunc := binary.LittleEndian.Uint16(resp[4:6])
	respSeq := binary.LittleEndian.Uint16(resp[6:8])
	respCode := resp[11]

	if respSeq != c.sequence {
		return 0, nil, fmt.Errorf("Senser sequence mismatch: got %d want %d", respSeq, c.sequence)
	}
	if respPFunc != pfunc {
		return 0, nil, fmt.Errorf("Senser pFunc mismatch: got 0x%04x want 0x%04x", respPFunc, pfunc)
	}
	if size > SenserMaxSize {
		return 0, nil, errors.New("Senser response exceeds maximum supported size")
	}

	payload := resp[SenserHeaderSize:]
	if uint32(len(payload)) > size {
		payload = payload[:size]
	}
	if uint32(len(payload)) < size {
		out := make([]byte, len(payload), size)
		copy(out, payload)
		remaining := int(size) - len(out)
		for remaining > 0 {
			part, err := c.ep.BulkRead(remaining, 10000)
			if err != nil {
				return 0, nil, err
			}
			if len(part) == 0 || len(part) > remaining {
				return 0, nil, errors.New("truncated or oversized USB response")
			}
			out = append(out, part...)
			remaining -= len(part)
		}
		payload = out
	}

	c.sequence++
	return respCode, payload, nil
}

// ReadZeroTerminator reads the trailing ZLP/empty packet after 512-byte-aligned CP reads.
func (c *SenserChannel) ReadZeroTerminator() error {
	tail, err := c.ep.BulkRead(512, 10000)
	if err != nil {
		return err
	}
	if len(tail) != 0 {
		return fmt.Errorf("unexpected CP read terminator payload (%d bytes)", len(tail))
	}
	return nil
}

// JiritsuStatusError represents a non-zero 4-byte status returned by a Jiritsu command.
type JiritsuStatusError struct {
	Command uint16
	Status  uint32
	Raw     []byte
}

func (e *JiritsuStatusError) Error() string {
	return fmt.Sprintf("Jiritsu command 0x%04x failed (status=%x); do not resend", e.Command, e.Raw)
}

func isJiritsuFileNotFound(err error) bool {
	var jerr *JiritsuStatusError
	return errors.As(err, &jerr) && jerr.Status == JiritsuStatusFileNotFound
}

// AdjustCommand sends a Jiritsu AdjustControl (0x1001, code) command and checks the 4-byte zero status.
func (c *SenserChannel) AdjustCommand(code uint16, data []byte) ([]byte, error) {
	body := make([]byte, 4+len(data))
	binary.LittleEndian.PutUint16(body[0:2], JiritsuCategory)
	binary.LittleEndian.PutUint16(body[2:4], code)
	copy(body[4:], data)

	respCode, respBody, err := c.Send(PFuncAdjustControl, body)
	if err != nil {
		return nil, err
	}
	if respCode != 0 && respCode != 1 {
		return nil, fmt.Errorf("Jiritsu command 0x%04x returned response code %d", code, respCode)
	}
	if len(respBody) < 4 {
		return nil, fmt.Errorf("Jiritsu command 0x%04x failed (status=%x); do not resend", code, respBody)
	}
	if !bytes.Equal(respBody[:4], []byte{0, 0, 0, 0}) {
		raw := append([]byte(nil), respBody[:4]...)
		return nil, &JiritsuStatusError{
			Command: code,
			Status:  binary.LittleEndian.Uint32(raw),
			Raw:     raw,
		}
	}
	return respBody[4:], nil
}

// ServiceSession manages Jiritsu /tmp/jiritsu service-file backup, ELF execution, and verified restore.
type ServiceSession struct {
	Channel            *SenserChannel
	RunDir             string
	TransportUncertain bool
	ServiceRestored    bool
	CleanupWarning     string

	mounted  bool
	dirty    bool
	original map[byte][]byte
	absent   map[byte]bool
}

func OpenServiceSession(ch *SenserChannel, runDir string) (*ServiceSession, error) {
	if err := lock.MakeDirectory(runDir); err != nil {
		return nil, err
	}
	s := &ServiceSession{
		Channel:  ch,
		RunDir:   runDir,
		original: make(map[byte][]byte),
		absent:   make(map[byte]bool),
	}
	if resp, err := ch.AdjustCommand(JiritsuMountCode, []byte{0, 0, 0}); err != nil || len(resp) != 0 {
		return nil, fmt.Errorf("Jiritsu 服务挂载失败: %v", err)
	}
	s.mounted = true

	get := func(id byte) ([]byte, error) {
		return ch.AdjustCommand(JiritsuGetFile, []byte{AreaJiritsu, id, TransferPlain})
	}
	for _, id := range []byte{FileIDConfig, FileIDLibJit} {
		a, err := get(id)
		if isJiritsuFileNotFound(err) {
			// Cameras cleaned by Wildcard (unlink /tmp/jiritsu/libJit.so) or never
			// initialized with a service file legitimately return 0x10000006.
			// Double-read to confirm stable absence before recording an absent baseline.
			_, err2 := get(id)
			if !isJiritsuFileNotFound(err2) {
				if err2 != nil {
					return nil, fmt.Errorf("二次读取服务文件 %d 失败: %w", id, err2)
				}
				return nil, fmt.Errorf("服务文件 %d 前态不稳定或不受支持", id)
			}
			s.absent[id] = true
			if werr := lock.WriteExclusiveBytes(filepath.Join(runDir, fmt.Sprintf("service-%d.absent", id)), []byte("status=0x10000006\n")); werr != nil {
				return nil, fmt.Errorf("保存服务文件前态失败: %w", werr)
			}
			continue
		}
		if err != nil {
			return nil, fmt.Errorf("读取服务文件 %d 失败: %w", id, err)
		}
		b, err := get(id)
		if err != nil {
			return nil, fmt.Errorf("二次读取服务文件 %d 失败: %w", id, err)
		}
		if len(a) == 0 || !bytes.Equal(a, b) || len(a) > 1048572 {
			return nil, fmt.Errorf("服务文件 %d 前态不稳定或不受支持", id)
		}
		s.original[id] = a
		if err := lock.WriteExclusiveBytes(filepath.Join(runDir, fmt.Sprintf("service-%d.before", id)), a); err != nil {
			return nil, fmt.Errorf("保存服务文件前态失败: %w", err)
		}
	}
	return s, nil
}

// Invoke uploads config to file_id=0, executes ELF via file_id=2 (SET_FILE), and reads reply from file_id=0.
func (s *ServiceSession) Invoke(binaryELF, config []byte) ([]byte, error) {
	if s.TransportUncertain {
		return nil, errors.New("传输结果未知；请保留报告，禁止重发执行器")
	}
	s.dirty = true
	cfgPayload := make([]byte, 3+len(config))
	cfgPayload[0] = AreaJiritsu
	cfgPayload[1] = FileIDConfig
	cfgPayload[2] = TransferPlain
	copy(cfgPayload[3:], config)
	if resp, err := s.Channel.AdjustCommand(JiritsuSetFile2, cfgPayload); err != nil || len(resp) != 0 {
		s.TransportUncertain = true
		return nil, fmt.Errorf("写入执行配置失败: %v", err)
	}

	binPayload := make([]byte, 3+len(binaryELF))
	binPayload[0] = AreaJiritsu
	binPayload[1] = FileIDLibJit
	binPayload[2] = TransferPlain
	copy(binPayload[3:], binaryELF)
	if resp, err := s.Channel.AdjustCommand(JiritsuSetFile, binPayload); err != nil || len(resp) != 0 {
		s.TransportUncertain = true
		return nil, fmt.Errorf("执行原生载荷失败: %v", err)
	}

	reply, err := s.Channel.AdjustCommand(JiritsuGetFile, []byte{AreaJiritsu, FileIDConfig, TransferPlain})
	if err != nil {
		s.TransportUncertain = true
		return nil, fmt.Errorf("读取执行结果失败: %w", err)
	}
	return reply, nil
}

// Restore restores original service files via the non-executing alias (or deletes files
// that were originally absent via JIRITSU_FILE_DELETE 0x4009) and verifies readback.
func (s *ServiceSession) Restore() error {
	if !s.dirty {
		s.ServiceRestored = true
		return nil
	}
	if s.TransportUncertain {
		s.CleanupWarning = "执行结果未知，服务文件未自动覆写；请保留本机记录，切勿重复写入。"
		return errors.New(s.CleanupWarning)
	}

	if s.absent[FileIDLibJit] {
		if resp, err := s.Channel.AdjustCommand(JiritsuFileDelete, []byte{AreaJiritsu, FileIDLibJit, 0}); err != nil || len(resp) != 0 {
			s.TransportUncertain = true
			return fmt.Errorf("服务文件删除恢复失败 (id=%d): %v", FileIDLibJit, err)
		}
	} else {
		aliasPath := append([]byte{0}, []byte("/tmp/jiritsu/./libJit.so")...)
		if resp, err := s.Channel.AdjustCommand(JiritsuSetAlias, aliasPath); err != nil || len(resp) != 0 {
			s.TransportUncertain = true
			return fmt.Errorf("服务恢复路径设置未确认: %v", err)
		}
		libData := s.original[FileIDLibJit]
		payload := make([]byte, 3+len(libData))
		payload[0] = AreaJiritsu
		payload[1] = FileIDAlias
		payload[2] = TransferPlain
		copy(payload[3:], libData)
		if resp, err := s.Channel.AdjustCommand(JiritsuSetFile2, payload); err != nil || len(resp) != 0 {
			s.TransportUncertain = true
			return fmt.Errorf("服务文件恢复失败 (id=%d): %v", FileIDAlias, err)
		}
	}

	if s.absent[FileIDConfig] {
		if resp, err := s.Channel.AdjustCommand(JiritsuFileDelete, []byte{AreaJiritsu, FileIDConfig, 0}); err != nil || len(resp) != 0 {
			s.TransportUncertain = true
			return fmt.Errorf("服务文件删除恢复失败 (id=%d): %v", FileIDConfig, err)
		}
	} else {
		cfgData := s.original[FileIDConfig]
		payload := make([]byte, 3+len(cfgData))
		payload[0] = AreaJiritsu
		payload[1] = FileIDConfig
		payload[2] = TransferPlain
		copy(payload[3:], cfgData)
		if resp, err := s.Channel.AdjustCommand(JiritsuSetFile2, payload); err != nil || len(resp) != 0 {
			s.TransportUncertain = true
			return fmt.Errorf("服务文件恢复失败 (id=%d): %v", FileIDConfig, err)
		}
	}

	for _, id := range []byte{FileIDLibJit, FileIDConfig} {
		actual, err := s.Channel.AdjustCommand(JiritsuGetFile, []byte{AreaJiritsu, id, TransferPlain})
		if s.absent[id] {
			if !isJiritsuFileNotFound(err) {
				s.TransportUncertain = true
				return fmt.Errorf("服务文件 %d 恢复删除后独立回读仍存在或异常", id)
			}
			continue
		}
		if err != nil || !bytes.Equal(actual, s.original[id]) {
			s.TransportUncertain = true
			return fmt.Errorf("服务文件 %d 恢复后独立回读不一致", id)
		}
	}
	s.ServiceRestored = true
	return nil
}

// ReadBackup reads a Sony Backup parameter via Senser AdjustControl (0x0603, 0x0001, key).
func (s *ServiceSession) ReadBackup(key uint32) ([]byte, error) {
	body := make([]byte, 8)
	binary.LittleEndian.PutUint16(body[0:2], 0x0603)
	binary.LittleEndian.PutUint16(body[2:4], 1)
	binary.LittleEndian.PutUint32(body[4:8], key)
	code, val, err := s.Channel.Send(PFuncAdjustControl, body)
	if err != nil {
		s.TransportUncertain = true
		return nil, fmt.Errorf("读取机身 Backup 参数 0x%08x 失败: %w", key, err)
	}
	if code != 0 {
		return nil, fmt.Errorf("backup key 0x%08x read rejected (code=%d)", key, code)
	}
	return val, nil
}

// ReadCPUnit reads a CP parameter group via Senser (0x0603, 0x0040, key, 1).
func (s *ServiceSession) ReadCPUnit(key uint32, expectedBytes int) ([]byte, error) {
	body := make([]byte, 12)
	binary.LittleEndian.PutUint16(body[0:2], 0x0603)
	binary.LittleEndian.PutUint16(body[2:4], 0x0040)
	binary.LittleEndian.PutUint32(body[4:8], key)
	binary.LittleEndian.PutUint32(body[8:12], 1)
	code, val, err := s.Channel.Send(PFuncAdjustControl, body)
	if err != nil {
		s.TransportUncertain = true
		return nil, fmt.Errorf("读取旧版 CP 参数 0x%08x（%d 字节）失败: %w", key, expectedBytes, err)
	}
	if len(val) > 0 && len(val)%512 == 0 {
		if err := s.Channel.ReadZeroTerminator(); err != nil {
			s.TransportUncertain = true
			return nil, fmt.Errorf("读取旧版 CP 参数 0x%08x 尾部终止包（ZLP）失败（请确认 0x0336 已使用 WinUSB 驱动）: %w", key, err)
		}
	}
	if code != 0 || len(val) != expectedBytes {
		return nil, fmt.Errorf("CP unit 0x%08x read mismatch: code=%d len=%d want=%d", key, code, len(val), expectedBytes)
	}
	return val, nil
}

// WriteCPUnit writes a CP parameter group via Senser (0x0603, 0x0041, key, 1, value).
func (s *ServiceSession) WriteCPUnit(key uint32, value []byte) error {
	body := make([]byte, 12+len(value))
	binary.LittleEndian.PutUint16(body[0:2], 0x0603)
	binary.LittleEndian.PutUint16(body[2:4], 0x0041)
	binary.LittleEndian.PutUint32(body[4:8], key)
	binary.LittleEndian.PutUint32(body[8:12], 1)
	copy(body[12:], value)
	code, resp, err := s.Channel.Send(PFuncAdjustControl, body)
	if err != nil {
		s.TransportUncertain = true
		return err
	}
	if code != 0 || len(resp) != 0 {
		return fmt.Errorf("CP unit 0x%08x write rejected: code=%d respLen=%d", key, code, len(resp))
	}
	return nil
}

// SaveCP persists CP parameter changes via Senser (0x0603, 0x0003, 0x02a4).
func (s *ServiceSession) SaveCP() error {
	body := make([]byte, 6)
	binary.LittleEndian.PutUint16(body[0:2], 0x0603)
	binary.LittleEndian.PutUint16(body[2:4], 3)
	binary.LittleEndian.PutUint16(body[4:6], 0x02a4)
	code, resp, err := s.Channel.Send(PFuncAdjustControl, body)
	if err != nil {
		s.TransportUncertain = true
		return err
	}
	if code != 0 || len(resp) != 0 {
		return fmt.Errorf("CP save rejected: code=%d respLen=%d", code, len(resp))
	}
	return nil
}
