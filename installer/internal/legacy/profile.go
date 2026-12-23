package legacy

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"sort"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

const (
	SectorSize                  = 512
	RequestHeaderLen            = 56 // <4sI16s32s
	ReplyHeaderLen              = 44 // <4sI16siIIII
	Ext2SuperblockRawSHA256     = "264930c556e6d4308bcc6e7b4dc6156e9e867fd7c02d056950c03b0c625207ad"
	Ext2SuperblockRuntimeSHA256 = "a4c466b8180ca921b44dba2a7499a079a18b3b116f1d772ddb8d94fd9864bb10"
	AllZeroSectorSHA256         = "076a27c79e5ace2a3d47f9dd2e83e4ff6ea8872b3c2218f66c92b89b55f36560"
	Ext2BitmapGroup34RawSHA256  = "aad9344c2ab81c1089f7193fb5601db46b3a849d7b712c101a285496005d200f"
	Ext2BitmapGroup42RawSHA256  = "96aa322916636853782ca02dbd377ced059ec5c8d38e40f7f25fecacdf54b347"
	Ext2FreeBlockCompatSource   = "ext2-unallocated-free-block-residue"
)

type ext2FreeBitmapSpec struct {
	byteOffset       int
	freeMask         byte
	expectedStockSHA string
	label            string
}

// Verified against stock ILCE-6700 FW 2.00 /dev/nflasha15 preimages:
// Only the exact stock-unallocated bits in Groups 34, 42, and 43 may transition 0 -> 1
// (e.g. historical RW mount / Pilot uninstall residue); all other 511 bytes and allocated
// bits in each half-sector remain strictly pinned to 0xFF.
var ext2StockFreeBitmaps = map[uint64]ext2FreeBitmapSpec{
	285214208: {byteOffset: 63, freeMask: 0xf0, expectedStockSHA: Ext2BitmapGroup34RawSHA256, label: "ext2-grp34-block-bitmap-free-bits"},
	352322560: {byteOffset: 116, freeMask: 0x80, expectedStockSHA: Ext2BitmapGroup42RawSHA256, label: "ext2-grp42-block-bitmap-free-bits"},
	360711680: {byteOffset: 63, freeMask: 0xf0, expectedStockSHA: Ext2BitmapGroup34RawSHA256, label: "ext2-grp43-block-bitmap-free-bits"},
}

// The 11 stock-unallocated (all-zero) free data sectors governed by the 3 bitmaps above.
// Neither Powerful6700 nor PowerBox writes to or executes from Groups 34/42/43.
var ext2StockFreeDataSectors = map[uint64]struct {
	bitmapOffset uint64
	label        string
}{
	289928192: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283133-lo"},
	289928704: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283133-hi"},
	289929216: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283134-lo"},
	289929728: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283134-hi"},
	289930240: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283135-lo"},
	289930752: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283135-hi"},
	289931264: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283136-lo"},
	289931776: {bitmapOffset: 285214208, label: "ext2-grp34-free-block-283136-hi"},
	353280000: {bitmapOffset: 352322560, label: "ext2-grp42-free-block-345000-lo"},
	353280512: {bitmapOffset: 352322560, label: "ext2-grp42-free-block-345000-hi"},
	365425664: {bitmapOffset: 360711680, label: "ext2-grp43-free-block-356861-lo"},
}

func isExt2FreeBitmapMaskMatch(row ProfileEntry, sec []byte, expected string) (string, bool) {
	if row.Role != "guard" || row.Device != 0 || len(sec) != SectorSize {
		return "", false
	}
	spec, ok := ext2StockFreeBitmaps[row.DeviceOffset]
	if !ok || expected != spec.expectedStockSHA {
		return "", false
	}
	norm := make([]byte, SectorSize)
	copy(norm, sec)
	// Clear ONLY the exact stock-free bits back to 0; any change outside those bits fails hash check.
	norm[spec.byteOffset] &^= spec.freeMask
	if sha256Hex(norm) != spec.expectedStockSHA {
		return "", false
	}
	return spec.label, true
}

func isExt2StockFreeDataBlock(row ProfileEntry, expected string, bitmapOK map[uint64]bool) (string, bool) {
	if row.Role != "guard" || row.Device != 0 || expected != AllZeroSectorSHA256 {
		return "", false
	}
	spec, ok := ext2StockFreeDataSectors[row.DeviceOffset]
	if !ok || !bitmapOK[spec.bitmapOffset] {
		return "", false
	}
	return spec.label, true
}

// ext2SuperblockRuntimeSpans are the exact 28 runtime-only ext2 superblock bytes
// (free block/inode counters, mount/write/check timestamps, mount counts, fs state, last orphan).
// Magic 0xef53 at [56:58] and all other 484 structural bytes remain strictly pinned.
var ext2SuperblockRuntimeSpans = [][2]int{
	{12, 20},
	{44, 54},
	{58, 60},
	{64, 68},
	{232, 236},
}

func isExt2SuperblockRuntimeOnly(row ProfileEntry, sec []byte, expected string) bool {
	if row.Device != 0 || row.DeviceOffset != 1024 || expected != Ext2SuperblockRawSHA256 {
		return false
	}
	if len(sec) != SectorSize || sec[56] != 0x53 || sec[57] != 0xef {
		return false
	}
	norm := make([]byte, SectorSize)
	copy(norm, sec)
	for _, sp := range ext2SuperblockRuntimeSpans {
		for k := sp[0]; k < sp[1]; k++ {
			norm[k] = 0
		}
	}
	return sha256Hex(norm) == Ext2SuperblockRuntimeSHA256
}

var NativeErrors = map[int32]string{
	1: "写前镜像已变化（preimage changed）",
	2: "请求格式无效",
	3: "无法打开机身分区",
	4: "闪存读取失败",
	5: "闪存写入失败",
	6: "闪存同步落盘失败",
	7: "写后回读校验不一致",
	8: "回滚未完整确认",
}

type CatalogFeature struct {
	ID                string   `json:"id"`
	Name              string   `json:"name"`
	Available         *bool    `json:"available,omitempty"`
	UnavailableReason string   `json:"unavailable_reason,omitempty"`
	Requires          []string `json:"requires,omitempty"`
}

func (f CatalogFeature) IsAvailable() bool {
	if f.Available == nil {
		return true
	}
	return *f.Available
}

type CatalogEdit struct {
	ID          string   `json:"id"`
	Image       string   `json:"image"`
	Offset      int      `json:"offset"`
	DisabledHex string   `json:"disabled"`
	EnabledHex  string   `json:"enabled"`
	KnownHex    []string `json:"known_values"`
	Feature     string   `json:"feature"`
	Purpose     string   `json:"purpose"`

	Disabled []byte   `json:"-"`
	Enabled  []byte   `json:"-"`
	Known    [][]byte `json:"-"`
}

func (e *CatalogEdit) End() int { return e.Offset + len(e.Disabled) }

func (e *CatalogEdit) State(actual []byte) string {
	found := false
	for _, k := range e.Known {
		if bytes.Equal(actual, k) {
			found = true
			break
		}
	}
	if !found {
		return "unknown"
	}
	if bytes.Equal(e.Disabled, e.Enabled) && bytes.Equal(actual, e.Disabled) {
		return "neutral"
	}
	if bytes.Equal(actual, e.Disabled) {
		return "disabled"
	}
	if bytes.Equal(actual, e.Enabled) {
		return "enabled"
	}
	return "legacy"
}

type CatalogData struct {
	SchemaVersion int              `json:"schema_version"`
	CatalogID     string           `json:"catalog_id"`
	Model         string           `json:"model"`
	Firmware      string           `json:"firmware"`
	BundleVersion string           `json:"bundle_version"`
	SectorSize    int              `json:"sector_size"`
	Features      []CatalogFeature `json:"features"`
	Edits         []CatalogEdit    `json:"edits"`
}

type ProfileEntry struct {
	Index           int      `json:"index"`
	Role            string   `json:"role"`
	Device          int      `json:"device"`
	DeviceOffset    uint64   `json:"device_offset"`
	Image           string   `json:"image,omitempty"`
	FileOffset      int      `json:"file_offset,omitempty"`
	EditIDs         []string `json:"edit_ids,omitempty"`
	UnmanagedSHA256 string   `json:"unmanaged_sha256,omitempty"`
	NormalizedSHA   string   `json:"normalized_sha256,omitempty"`
	SHA256          string   `json:"sha256,omitempty"`
	VolatileOffsets []int    `json:"volatile_offsets,omitempty"`
}

type GuardVolatileFile struct {
	Schema         int                          `json:"schema"`
	Kind           string                       `json:"kind"`
	ProfileSHA256  string                       `json:"profile_sha256"`
	InodeSize      int                          `json:"inode_size"`
	VolatileFields [][]int                      `json:"volatile_fields"`
	Records        map[string]GuardVolatileItem `json:"records"`
}

type GuardVolatileItem struct {
	Device           int    `json:"device"`
	DeviceOffset     uint64 `json:"device_offset"`
	Normalization    string `json:"normalization"`
	NormalizedSHA256 string `json:"normalized_sha256"`
	DirectoryTail    *struct {
		Offset      int `json:"offset"`
		MinimumSize int `json:"minimum_size"`
		RecordSize  int `json:"record_size"`
	} `json:"directory_tail,omitempty"`
}

type GuardCompatFile struct {
	Schema        int    `json:"schema"`
	Kind          string `json:"kind"`
	ProfileSHA256 string `json:"profile_sha256"`
	Source        struct {
		Name string `json:"name"`
	} `json:"source"`
	Records map[string]GuardCompatItem `json:"records"`
}

type GuardCompatItem struct {
	Device         int    `json:"device"`
	DeviceOffset   uint64 `json:"device_offset"`
	OriginalSHA256 string `json:"original_sha256"`
	Variants       []struct {
		SHA256  string   `json:"sha256"`
		Patches []string `json:"patches"`
	} `json:"variants"`
}

type DeviceProfileData struct {
	SchemaVersion int            `json:"schema_version"`
	ProfileID     string         `json:"profile_id"`
	CatalogSHA256 string         `json:"catalog_sha256"`
	SectorSize    int            `json:"sector_size"`
	Devices       []string       `json:"devices"`
	Entries       []ProfileEntry `json:"entries"`
}

type NativeManifest struct {
	ProfileSHA256 string `json:"profile_sha256"`
	Payloads      map[string]struct {
		Bytes  int    `json:"bytes"`
		SHA256 string `json:"sha256"`
	} `json:"payloads"`
}

type ProfileBundle struct {
	DisableSuperblockCompat, DisableFreeBlockCompat bool
	Diagnostics                                     *Diagnostics `json:"-"`
	Catalog                                         CatalogData
	Profile                                         DeviceProfileData
	ProfileSHA256                                   string
	Volatile                                        map[int]volatileRule
	Compat                                          map[int]map[string]CompatHit
	ReaderELF                                       []byte
	WriterELF                                       []byte

	ftpProfile bool
	editsByID  map[string]*CatalogEdit
}

type volatileRule struct {
	inodeSize     int
	fields        [][2]int
	normalizedSHA string
}

type CompatHit struct {
	Index   int      `json:"index"`
	Source  string   `json:"source"`
	Patches []string `json:"patches"`
}

type FeatureStatus struct {
	ID        string `json:"id"`
	Name      string `json:"name"`
	State     string `json:"state"`
	Available bool   `json:"available"`
}

type SectorIssue struct {
	Kind         string `json:"kind"`
	Role         string `json:"role,omitempty"`
	Index        int    `json:"index,omitempty"`
	Device       string `json:"device,omitempty"`
	Offset       uint64 `json:"offset,omitempty"`
	ExpectedSHA  string `json:"expected_sha256,omitempty"`
	ActualSHA    string `json:"actual_sha256,omitempty"`
	EditID       string `json:"edit_id,omitempty"`
	Image        string `json:"image,omitempty"`
	ActualHex    string `json:"actual,omitempty"`
	KnownFTPFlag bool   `json:"known_ftp_variant,omitempty"`
}

type ProfilePlan struct {
	ProfileID      string          `json:"profile_id"`
	ProfileSHA256  string          `json:"profile_sha256"`
	Model          string          `json:"model"`
	Firmware       string          `json:"firmware"`
	Compatible     bool            `json:"compatible"`
	Features       []FeatureStatus `json:"features"`
	Issues         []SectorIssue   `json:"issues"`
	CompatGuards   []CompatHit     `json:"guard_compatibility"`
	ChangedIndices []int           `json:"changed_indices"`
	ChangedBytes   int             `json:"changed_bytes"`
}

func LoadMainProfile(store *assets.Store) (*ProfileBundle, error) {
	return loadProfileBundle(store,
		"legacy/a6700-2.00.json",
		"legacy/device-profile.json",
		"legacy/guard-volatile.json",
		"legacy/guard-compatibility.json",
		"legacy/native/manifest.json",
		"legacy/native/reader.elf",
		"legacy/native/writer.elf",
	)
}

func loadProfileBundle(store *assets.Store, catPath, profPath, volPath, compatPath, natManifestPath, readerPath, writerPath string) (*ProfileBundle, error) {
	catRaw, err := store.Read(catPath)
	if err != nil {
		return nil, err
	}
	var cat CatalogData
	if err := json.Unmarshal(catRaw, &cat); err != nil {
		return nil, fmt.Errorf("parse catalog %s: %w", catPath, err)
	}
	editsByID := make(map[string]*CatalogEdit, len(cat.Edits))
	for i := range cat.Edits {
		e := &cat.Edits[i]
		e.Disabled, err = hex.DecodeString(e.DisabledHex)
		if err != nil {
			return nil, err
		}
		e.Enabled, err = hex.DecodeString(e.EnabledHex)
		if err != nil {
			return nil, err
		}
		e.Known = make([][]byte, len(e.KnownHex))
		for j, kh := range e.KnownHex {
			e.Known[j], err = hex.DecodeString(kh)
			if err != nil {
				return nil, err
			}
		}
		editsByID[e.ID] = e
	}

	profRaw, err := store.Read(profPath)
	if err != nil {
		return nil, err
	}
	var prof DeviceProfileData
	if err := json.Unmarshal(profRaw, &prof); err != nil {
		return nil, fmt.Errorf("parse profile %s: %w", profPath, err)
	}

	natManRaw, err := store.Read(natManifestPath)
	if err != nil {
		return nil, err
	}
	var natMan NativeManifest
	if err := json.Unmarshal(natManRaw, &natMan); err != nil {
		return nil, fmt.Errorf("parse native manifest %s: %w", natManifestPath, err)
	}
	readerELF, err := store.Read(readerPath)
	if err != nil {
		return nil, err
	}
	writerELF, err := store.Read(writerPath)
	if err != nil {
		return nil, err
	}
	if sha256Hex(readerELF) != natMan.Payloads["reader"].SHA256 {
		return nil, fmt.Errorf("reader ELF SHA-256 mismatch for %s", readerPath)
	}
	if sha256Hex(writerELF) != natMan.Payloads["writer"].SHA256 {
		return nil, fmt.Errorf("writer ELF SHA-256 mismatch for %s", writerPath)
	}

	volMap := make(map[int]volatileRule)
	if volPath != "" {
		volRaw, err := store.Read(volPath)
		if err != nil {
			return nil, err
		}
		var vf GuardVolatileFile
		if err := json.Unmarshal(volRaw, &vf); err != nil {
			return nil, err
		}
		if vf.ProfileSHA256 == natMan.ProfileSHA256 {
			for k, rec := range vf.Records {
				var idx int
				if _, err := fmt.Sscanf(k, "%d", &idx); err != nil {
					return nil, err
				}
				r := volatileRule{
					inodeSize:     vf.InodeSize,
					normalizedSHA: rec.NormalizedSHA256,
				}
				for _, sp := range vf.VolatileFields {
					r.fields = append(r.fields, [2]int{sp[0], sp[1]})
				}
				if rec.Normalization == "ext2-directory-tail-padding" && rec.DirectoryTail != nil {
					r.inodeSize = 512
					r.fields = [][2]int{{rec.DirectoryTail.Offset + rec.DirectoryTail.MinimumSize, 512}}
				}
				volMap[idx] = r
			}
		}
	}

	compatMap := make(map[int]map[string]CompatHit)
	if compatPath != "" {
		cRaw, err := store.Read(compatPath)
		if err != nil {
			return nil, err
		}
		var cf GuardCompatFile
		if err := json.Unmarshal(cRaw, &cf); err != nil {
			return nil, err
		}
		if cf.ProfileSHA256 == natMan.ProfileSHA256 {
			for k, rec := range cf.Records {
				var idx int
				if _, err := fmt.Sscanf(k, "%d", &idx); err != nil {
					return nil, err
				}
				m := make(map[string]CompatHit, len(rec.Variants))
				for _, v := range rec.Variants {
					m[v.SHA256] = CompatHit{
						Index:   idx,
						Source:  cf.Source.Name,
						Patches: append([]string(nil), v.Patches...),
					}
				}
				compatMap[idx] = m
			}
		}
	}

	return &ProfileBundle{
		Catalog:       cat,
		Profile:       prof,
		ProfileSHA256: natMan.ProfileSHA256,
		Volatile:      volMap,
		Compat:        compatMap,
		ReaderELF:     readerELF,
		WriterELF:     writerELF,
		editsByID:     editsByID,
	}, nil
}

func (b *ProfileBundle) Masks(writableOnly bool) [][64]byte {
	avail := make(map[string]bool, len(b.Catalog.Features))
	for _, f := range b.Catalog.Features {
		avail[f.ID] = f.IsAvailable()
	}
	out := make([][64]byte, len(b.Profile.Entries))
	for i, row := range b.Profile.Entries {
		if row.Role != "target" {
			continue
		}
		for _, id := range row.EditIDs {
			e := b.editsByID[id]
			if writableOnly && !avail[e.Feature] {
				continue
			}
			start := max(e.Offset, row.FileOffset)
			end := min(e.End(), row.FileOffset+SectorSize)
			for at := start; at < end; at++ {
				rel := at - row.FileOffset
				out[i][rel/8] |= 1 << (rel % 8)
			}
		}
	}
	return out
}

func zeroInodeTimes(sector []byte, inodeSize int, fields [][2]int) []byte {
	if inodeSize <= 0 || len(sector)%inodeSize != 0 {
		out := make([]byte, len(sector))
		copy(out, sector)
		return out
	}
	out := make([]byte, len(sector))
	copy(out, sector)
	for base := 0; base < len(out); base += inodeSize {
		for _, f := range fields {
			for k := base + f[0]; k < base+f[1]; k++ {
				out[k] = 0
			}
		}
	}
	return out
}

func combinedState(states []string) string {
	filtered := make([]string, 0, len(states))
	for _, s := range states {
		if s != "neutral" {
			filtered = append(filtered, s)
		}
	}
	if len(filtered) == 0 {
		return "disabled"
	}
	set := make(map[string]bool)
	for _, s := range filtered {
		set[s] = true
	}
	if set["unknown"] {
		return "unknown"
	}
	if len(set) == 1 {
		for k := range set {
			return k
		}
	}
	return "partial"
}

// InspectSectors validates every guard/unmanaged hash and computes stock-close targets for selected features.
// If action == "close", all requested features (or all available non-disabled features if features == nil) are reverted to Disabled bytes.
func (b *ProfileBundle) InspectSectors(sectors [][]byte, action string, features []string, allowCompat bool) (*ProfilePlan, [][]byte, error) {
	if action != "inspect" && action != "close" {
		return nil, nil, fmt.Errorf("unsupported profile action: %s", action)
	}
	if len(sectors) != len(b.Profile.Entries) {
		return nil, nil, fmt.Errorf("sector count mismatch: got %d want %d", len(sectors), len(b.Profile.Entries))
	}
	for i, s := range sectors {
		if len(s) != SectorSize {
			return nil, nil, fmt.Errorf("sector %d invalid length %d", i, len(s))
		}
	}

	masks := b.Masks(false)
	type fileKey struct {
		image string
		off   int
	}
	idxByFile := make(map[fileKey]int)
	for _, row := range b.Profile.Entries {
		if row.Role == "target" {
			idxByFile[fileKey{row.Image, row.FileOffset}] = row.Index
		}
	}

	var issues []SectorIssue
	var compatHits []CompatHit

	// Pre-verify the 3 stock ext2 block-bitmap guards so free-block residue checks
	// are strictly gated on an intact governing bitmap.
	freeBitmapOK := make(map[uint64]bool, len(ext2StockFreeBitmaps))
	if allowCompat && !b.DisableFreeBlockCompat {
		for i, row := range b.Profile.Entries {
			if row.Role != "guard" || row.Device != 0 {
				continue
			}
			if _, isBitmap := ext2StockFreeBitmaps[row.DeviceOffset]; !isBitmap {
				continue
			}
			if sha256Hex(sectors[i]) == row.SHA256 {
				freeBitmapOK[row.DeviceOffset] = true
			} else if _, ok := isExt2FreeBitmapMaskMatch(row, sectors[i], row.SHA256); ok {
				freeBitmapOK[row.DeviceOffset] = true
			}
		}
	}

	for i, row := range b.Profile.Entries {
		sec := sectors[i]
		var normalized []byte
		var expected string
		if row.Role == "target" {
			if b.Profile.SchemaVersion == 2 {
				norm := make([]byte, SectorSize)
				copy(norm, sec)
				for at := 0; at < SectorSize; at++ {
					if masks[i][at/8]&(1<<(at%8)) != 0 {
						norm[at] = 0
					}
				}
				for _, vo := range row.VolatileOffsets {
					norm[vo] = 0
				}
				normalized = norm
				expected = row.UnmanagedSHA256
			} else {
				norm := make([]byte, SectorSize)
				copy(norm, sec)
				for _, id := range row.EditIDs {
					e := b.editsByID[id]
					start := max(e.Offset, row.FileOffset)
					end := min(e.End(), row.FileOffset+SectorSize)
					copy(norm[start-row.FileOffset:end-row.FileOffset], e.Disabled[start-e.Offset:end-e.Offset])
				}
				normalized = norm
				expected = row.NormalizedSHA
			}
		} else {
			normalized = sec
			expected = row.SHA256
			if vr, ok := b.Volatile[row.Index]; ok {
				normalized = zeroInodeTimes(sec, vr.inodeSize, vr.fields)
				expected = vr.normalizedSHA
			}
		}

		actualSHA := sha256Hex(normalized)
		if actualSHA != expected {
			if allowCompat {
				if !b.DisableSuperblockCompat && isExt2SuperblockRuntimeOnly(row, sec, expected) {
					b.guard(row, expected, actualSHA, "ext2-superblock-runtime-fields")
					compatHits = append(compatHits, CompatHit{
						Index:   row.Index,
						Source:  "ext2-superblock-runtime-fields",
						Patches: []string{"superblock-runtime-fields"},
					})
					continue
				}
				if label, ok := isExt2FreeBitmapMaskMatch(row, sec, expected); ok && !b.DisableFreeBlockCompat {
					b.guard(row, expected, actualSHA, label)
					compatHits = append(compatHits, CompatHit{Index: row.Index, Source: Ext2FreeBlockCompatSource,
						Patches: []string{label},
					})
					continue
				}
				if label, ok := isExt2StockFreeDataBlock(row, expected, freeBitmapOK); ok {
					b.guard(row, expected, actualSHA, label)
					compatHits = append(compatHits, CompatHit{Index: row.Index, Source: Ext2FreeBlockCompatSource,
						Patches: []string{label},
					})
					continue
				}
				if hit, ok := b.Compat[row.Index][actualSHA]; ok {
					b.guard(row, expected, actualSHA, hit.Source)
					compatHits = append(compatHits, hit)
					continue
				}
			}
			b.guard(row, expected, actualSHA, "")
			_, knownFTP := b.Compat[row.Index][actualSHA]
			issues = append(issues, SectorIssue{
				Kind:         "sector-guard-mismatch",
				Role:         row.Role,
				Index:        row.Index,
				Device:       b.Profile.Devices[row.Device],
				Offset:       row.DeviceOffset,
				ExpectedSHA:  expected,
				ActualSHA:    actualSHA,
				KnownFTPFlag: knownFTP,
			})
		}
	}

	featStatesMap := make(map[string][]string)
	for i := range b.Catalog.Edits {
		e := &b.Catalog.Edits[i]
		actual := make([]byte, len(e.Disabled))
		for k := 0; k < len(e.Disabled); k++ {
			at := e.Offset + k
			secIdx := idxByFile[fileKey{e.Image, (at / SectorSize) * SectorSize}]
			actual[k] = sectors[secIdx][at%SectorSize]
		}
		st := e.State(actual)
		if b.Diagnostics != nil && st != "disabled" && st != "neutral" {
			row := b.Profile.Entries[idxByFile[fileKey{e.Image, (e.Offset / SectorSize) * SectorSize}]]
			c := position(b.scope(), "field", st, b.Profile.Devices, row.Device, row.Index, row.DeviceOffset+uint64(e.Offset%SectorSize))
			c.Image, c.Field, c.Feature, c.Length = e.Image, e.ID, e.Feature, len(actual)
			c.Expected, c.Enabled, c.Actual = sha256Hex(e.Disabled), sha256Hex(e.Enabled), sha256Hex(actual)
			c.Values = map[string]int64{"image_offset": int64(e.Offset)}
			b.Diagnostics.Add(c)
		}
		featStatesMap[e.Feature] = append(featStatesMap[e.Feature], st)
		if st == "unknown" {
			issues = append(issues, SectorIssue{
				Kind:      "unknown-field",
				EditID:    e.ID,
				Image:     e.Image,
				Offset:    uint64(e.Offset),
				ActualHex: hex.EncodeToString(actual),
			})
		}
	}

	featureRows := make([]FeatureStatus, 0, len(b.Catalog.Features))
	closeSet := make(map[string]bool)
	if len(features) > 0 {
		for _, id := range features {
			closeSet[id] = true
		}
	}
	for _, f := range b.Catalog.Features {
		st := combinedState(featStatesMap[f.ID])
		b.Diagnostics.Add(Check{Scope: b.scope(), Kind: "feature", State: st, Feature: f.ID})
		featureRows = append(featureRows, FeatureStatus{
			ID:        f.ID,
			Name:      f.Name,
			State:     st,
			Available: f.IsAvailable(),
		})
		if action == "close" && len(features) == 0 && f.IsAvailable() && st != "disabled" {
			closeSet[f.ID] = true
		}
	}

	after := make([][]byte, len(sectors))
	for i, s := range sectors {
		cp := make([]byte, SectorSize)
		copy(cp, s)
		after[i] = cp
	}

	compatible := len(issues) == 0
	if compatible && action == "close" {
		for i := range b.Catalog.Edits {
			e := &b.Catalog.Edits[i]
			if !closeSet[e.Feature] {
				continue
			}
			for k := 0; k < len(e.Disabled); k++ {
				at := e.Offset + k
				secIdx := idxByFile[fileKey{e.Image, (at / SectorSize) * SectorSize}]
				after[secIdx][at%SectorSize] = e.Disabled[k]
			}
		}
	}

	var changed []int
	changedBytes := 0
	for i := range sectors {
		if !bytes.Equal(sectors[i], after[i]) {
			changed = append(changed, i)
			for k := 0; k < SectorSize; k++ {
				if sectors[i][k] != after[i][k] {
					changedBytes++
				}
			}
		}
	}

	return &ProfilePlan{
		ProfileID:      b.Profile.ProfileID,
		ProfileSHA256:  b.ProfileSHA256,
		Model:          b.Catalog.Model,
		Firmware:       b.Catalog.Firmware,
		Compatible:     compatible,
		Features:       featureRows,
		Issues:         issues,
		CompatGuards:   compatHits,
		ChangedIndices: changed,
		ChangedBytes:   changedBytes,
	}, after, nil
}

// BuildTransactionRequest builds the exact A67Q (read) or A67W (write) request payload.
func BuildTransactionRequest(profileDigestHex string, nonce []byte, before, after [][]byte, masks [][64]byte) ([]byte, error) {
	if len(nonce) != 16 {
		return nil, errors.New("nonce must be 16 bytes")
	}
	dig, err := hex.DecodeString(profileDigestHex)
	if err != nil || len(dig) != 32 {
		return nil, errors.New("invalid profile SHA-256")
	}
	writing := before != nil
	magic := "A67Q"
	if writing {
		magic = "A67W"
	}
	hdr := make([]byte, RequestHeaderLen)
	copy(hdr[0:4], magic)
	binary.LittleEndian.PutUint32(hdr[4:8], 1)
	copy(hdr[8:24], nonce)
	copy(hdr[24:56], dig)
	if !writing {
		return hdr, nil
	}
	if len(before) != len(after) || len(before) != len(masks) {
		return nil, errors.New("before/after/masks length mismatch")
	}
	out := make([]byte, RequestHeaderLen, RequestHeaderLen+len(before)*SectorSize*2)
	copy(out, hdr)
	for i := range before {
		if len(before[i]) != SectorSize || len(after[i]) != SectorSize {
			return nil, fmt.Errorf("sector %d length != 512", i)
		}
		for k := 0; k < SectorSize; k++ {
			if before[i][k] != after[i][k] && (masks[i][k/8]&(1<<(k%8)) == 0) {
				return nil, fmt.Errorf("request modifies byte outside writable mask at sector %d offset %d", i, k)
			}
		}
		out = append(out, before[i]...)
		out = append(out, after[i]...)
	}
	return out, nil
}

type NativeTxResult struct {
	Status      int32    `json:"status"`
	ErrorText   string   `json:"error,omitempty"`
	FailedIndex *uint32  `json:"failed_index,omitempty"`
	Touched     uint32   `json:"touched"`
	RolledBack  bool     `json:"rolled_back"`
	Flags       uint32   `json:"flags"`
	Sectors     [][]byte `json:"-"`
}

// ParseTransactionResponse parses A67R (and optional F67D diagnostic trailer from FL23 payloads).
func ParseTransactionResponse(raw []byte, nonce []byte, expectedCount int) (*NativeTxResult, error) {
	if len(raw) < ReplyHeaderLen {
		return nil, fmt.Errorf("truncated native response: %d bytes", len(raw))
	}
	if string(raw[0:4]) != "A67R" {
		return nil, fmt.Errorf("bad native reply magic: %q", string(raw[0:4]))
	}
	ver := binary.LittleEndian.Uint32(raw[4:8])
	if ver != 1 || !bytes.Equal(raw[8:24], nonce) {
		return nil, errors.New("stale or mismatched native response nonce/version")
	}
	status := int32(binary.LittleEndian.Uint32(raw[24:28]))
	count := int(binary.LittleEndian.Uint32(raw[28:32]))
	failed := binary.LittleEndian.Uint32(raw[32:36])
	touched := binary.LittleEndian.Uint32(raw[36:40])
	flags := binary.LittleEndian.Uint32(raw[40:44])

	baseSize := ReplyHeaderLen + count*SectorSize
	if status == 0 && count != expectedCount {
		return nil, fmt.Errorf("native response sector count %d != %d", count, expectedCount)
	}
	if status != 0 && count != 0 && count != expectedCount {
		return nil, fmt.Errorf("native error response sector count %d != 0/%d", count, expectedCount)
	}
	if flags&2 != 0 {
		if status == 0 {
			return nil, errors.New("native diagnostic trailer on successful response")
		}
		if len(raw) != baseSize+nativeDetailLen {
			return nil, fmt.Errorf("native diagnostic trailer length mismatch: %d != %d", len(raw), baseSize+nativeDetailLen)
		}
	} else if len(raw) != baseSize {
		return nil, fmt.Errorf("native response length %d != %d", len(raw), baseSize)
	}

	sectors := make([][]byte, count)
	for i := 0; i < count; i++ {
		sec := make([]byte, SectorSize)
		copy(sec, raw[ReplyHeaderLen+i*SectorSize:ReplyHeaderLen+(i+1)*SectorSize])
		sectors[i] = sec
	}
	var failedPtr *uint32
	if failed != 0xffffffff {
		f := failed
		failedPtr = &f
	}
	var errText string
	if status != 0 {
		if msg, ok := NativeErrors[status]; ok {
			errText = msg
		} else {
			errText = fmt.Sprintf("未知原生错误 (%d)", status)
		}
	}
	return &NativeTxResult{
		Status:      status,
		ErrorText:   errText,
		FailedIndex: failedPtr,
		Touched:     touched,
		RolledBack:  flags&1 != 0,
		Flags:       flags,
		Sectors:     sectors,
	}, nil
}

// ReadSectors executes reader.elf over an active CameraSession.
func (b *ProfileBundle) ReadSectors(sess usb.CameraSession) ([][]byte, error) {
	nonce := randomNonce16()
	req, err := BuildTransactionRequest(b.ProfileSHA256, nonce, nil, nil, nil)
	if err != nil {
		b.Diagnostics.Native(b.scope()+".read", "request", nil, err)
		return nil, err
	}
	raw, err := sess.Invoke(b.ReaderELF, req)
	if err != nil {
		b.Diagnostics.Native(b.scope()+".read", "invoke", nil, err)
		return nil, err
	}
	res, err := ParseTransactionResponse(raw, nonce, len(b.Profile.Entries))
	b.Diagnostics.Native(b.scope()+".read", "response", res, err)
	if err != nil {
		return nil, err
	}
	if res.Status != 0 {
		return nil, fmt.Errorf("读取机身固件扇区失败：%s", res.ErrorText)
	}
	return res.Sectors, nil
}

// WriteSectors executes writer.elf over an active CameraSession.
func (b *ProfileBundle) WriteSectors(sess usb.CameraSession, before, after [][]byte) (*NativeTxResult, error) {
	nonce := randomNonce16()
	req, err := BuildTransactionRequest(b.ProfileSHA256, nonce, before, after, b.Masks(true))
	if err != nil {
		b.Diagnostics.Native(b.scope()+".write", "request", nil, err)
		return nil, err
	}
	raw, err := sess.Invoke(b.WriterELF, req)
	if err != nil {
		b.Diagnostics.Native(b.scope()+".write", "invoke", nil, err)
		return nil, err
	}
	res, err := ParseTransactionResponse(raw, nonce, 0)
	b.Diagnostics.Native(b.scope()+".write", "response", res, err)
	if err != nil {
		return nil, err
	}
	return res, nil
}

func randomNonce16() []byte {
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	return b
}

func sha256Hex(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

// SortedKeys returns sorted map keys for deterministic output.
func SortedKeys[V any](m map[string]V) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}
