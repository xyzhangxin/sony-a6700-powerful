package legacy

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"testing"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
)

func buildStockExt2FreeBlockTestFixture(t *testing.T) (*ProfileBundle, [][]byte) {
	t.Helper()
	store, err := assets.Load()
	if err != nil {
		t.Fatal(err)
	}
	pb, err := LoadMainProfile(store)
	if err != nil {
		t.Fatal(err)
	}

	// Verify the embedded real device-profile.json matches our exact stock constants for 193..206.
	if pb.Profile.Entries[193].DeviceOffset != 285214208 || pb.Profile.Entries[193].SHA256 != Ext2BitmapGroup34RawSHA256 {
		t.Fatalf("unexpected entry 193: %+v", pb.Profile.Entries[193])
	}
	if pb.Profile.Entries[202].DeviceOffset != 352322560 || pb.Profile.Entries[202].SHA256 != Ext2BitmapGroup42RawSHA256 {
		t.Fatalf("unexpected entry 202: %+v", pb.Profile.Entries[202])
	}
	if pb.Profile.Entries[205].DeviceOffset != 360711680 || pb.Profile.Entries[205].SHA256 != Ext2BitmapGroup34RawSHA256 {
		t.Fatalf("unexpected entry 205: %+v", pb.Profile.Entries[205])
	}

	// Build synthetic sectors matching every entry, using REAL stock bytes for 193..206.
	masks := pb.Masks(false)
	sectors := make([][]byte, len(pb.Profile.Entries))
	for i := range pb.Profile.Entries {
		sec := make([]byte, SectorSize)
		for k := 0; k < SectorSize; k++ {
			sec[k] = byte((i*17 + k*13) & 0xff)
		}
		sectors[i] = sec
	}
	// Populate real stock bitmap and zero free-block bytes for 193..206.
	bmp34 := bytes.Repeat([]byte{0xff}, SectorSize)
	bmp34[63] = 0x0f
	bmp42 := bytes.Repeat([]byte{0xff}, SectorSize)
	bmp42[116] = 0x7f
	bmp43 := bytes.Repeat([]byte{0xff}, SectorSize)
	bmp43[63] = 0x0f
	sectors[193] = bmp34
	for idx := 194; idx <= 201; idx++ {
		sectors[idx] = make([]byte, SectorSize)
	}
	sectors[202] = bmp42
	sectors[203] = make([]byte, SectorSize)
	sectors[204] = make([]byte, SectorSize)
	sectors[205] = bmp43
	sectors[206] = make([]byte, SectorSize)

	// Apply disabled bytes for all catalog edits.
	type fk struct {
		img string
		off int
	}
	idxByFile := make(map[fk]int)
	for _, row := range pb.Profile.Entries {
		if row.Role == "target" {
			idxByFile[fk{row.Image, row.FileOffset}] = row.Index
		}
	}
	for i := range pb.Catalog.Edits {
		e := &pb.Catalog.Edits[i]
		for k, b := range e.Disabled {
			at := e.Offset + k
			secIdx := idxByFile[fk{e.Image, (at / SectorSize) * SectorSize}]
			sectors[secIdx][at%SectorSize] = b
		}
	}

	pb.Volatile = nil
	for i := range pb.Profile.Entries {
		row := &pb.Profile.Entries[i]
		if row.Role == "target" {
			norm := make([]byte, SectorSize)
			copy(norm, sectors[i])
			for at := 0; at < SectorSize; at++ {
				if masks[i][at/8]&(1<<(at%8)) != 0 {
					norm[at] = 0
				}
			}
			for _, vo := range row.VolatileOffsets {
				norm[vo] = 0
			}
			s := sha256.Sum256(norm)
			row.UnmanagedSHA256 = hex.EncodeToString(s[:])
		} else if i < 193 || i > 206 {
			s := sha256.Sum256(sectors[i])
			row.SHA256 = hex.EncodeToString(s[:])
		}
	}
	return pb, sectors
}

func cloneSectors(in [][]byte) [][]byte {
	out := make([][]byte, len(in))
	for i, s := range in {
		cp := make([]byte, len(s))
		copy(cp, s)
		out[i] = cp
	}
	return out
}

func TestExt2FreeBlockResidueCompatibilityAndSecurityBoundaries(t *testing.T) {
	pb, stock := buildStockExt2FreeBlockTestFixture(t)

	// 1. Exact user-reported Pilot uninstall residue on Groups 34 & 42 (indices 193..204):
	//    193 and 202 are all-0xFF (originally-free bits set to 1), 194..201 & 203..204 non-zero.
	s := cloneSectors(stock)
	s[193] = bytes.Repeat([]byte{0xff}, SectorSize)
	s[202] = bytes.Repeat([]byte{0xff}, SectorSize)
	for _, idx := range []int{194, 195, 196, 197, 198, 199, 200, 201, 203, 204} {
		s[idx] = bytes.Repeat([]byte{byte(idx)}, SectorSize)
	}
	plan, _, err := pb.InspectSectors(s, "inspect", nil, true)
	if err != nil {
		t.Fatal(err)
	}
	if !plan.Compatible || len(plan.Issues) != 0 {
		t.Fatalf("expected Pilot-restored ext2 free-block residue to be compatible, got issues=%+v", plan.Issues)
	}
	if len(plan.CompatGuards) != 12 {
		t.Fatalf("expected 12 compat guard hits, got %d (%+v)", len(plan.CompatGuards), plan.CompatGuards)
	}
	for _, h := range plan.CompatGuards {
		if h.Source != Ext2FreeBlockCompatSource {
			t.Fatalf("unexpected compat source: %+v", h)
		}
	}

	// 2. allowCompat=false must still strictly reject 193..204.
	strictPlan, _, err := pb.InspectSectors(s, "inspect", nil, false)
	if err != nil {
		t.Fatal(err)
	}
	if strictPlan.Compatible || len(strictPlan.Issues) != 12 {
		t.Fatalf("allowCompat=false must reject 12 mismatches, got compatible=%v issues=%d", strictPlan.Compatible, len(strictPlan.Issues))
	}

	// 3. Partial allocation (only 1 of 4 free bits set in Group 34) + freed-with-leftover-data must pass.
	sPartial := cloneSectors(stock)
	sPartial[193][63] = 0x1f // bit 4604 allocated, 4605..4607 still free
	sPartial[194][0] = 0x7f
	sPartial[203][0] = 0xab // Group 42 bitmap still stock (0x7f), block 345000 has deleted-file leftover
	planPartial, _, err := pb.InspectSectors(sPartial, "inspect", nil, true)
	if err != nil || !planPartial.Compatible || len(planPartial.Issues) != 0 {
		t.Fatalf("partial free-block allocation should be compatible: %+v %v", planPartial, err)
	}

	// 4. NEGATIVE: Corrupted allocated bit in Group 34 bitmap (low nibble cleared from 0x0f -> 0x0e)
	//    MUST be rejected AND must also reject Group 34 free blocks 194..201!
	sBadBmp34 := cloneSectors(s)
	sBadBmp34[193][63] = 0xfe // bit 0 of byte 63 (allocated stock block) tampered!
	badPlan, _, err := pb.InspectSectors(sBadBmp34, "inspect", nil, true)
	if err != nil {
		t.Fatal(err)
	}
	if badPlan.Compatible || len(badPlan.Issues) != 9 { // 193 + 194..201
		t.Fatalf("corrupted allocated bit in Group 34 bitmap must fail 193 + 194..201 (9 issues), got compatible=%v issues=%d", badPlan.Compatible, len(badPlan.Issues))
	}

	// 5. NEGATIVE: Corrupted allocated bit in Group 42 bitmap (byte 0 != 0xff) MUST fail 202..204.
	sBadBmp42 := cloneSectors(s)
	sBadBmp42[202][0] = 0xfe
	badPlan42, _, err := pb.InspectSectors(sBadBmp42, "inspect", nil, true)
	if err != nil {
		t.Fatal(err)
	}
	if badPlan42.Compatible || len(badPlan42.Issues) != 3 { // 202 + 203..204
		t.Fatalf("corrupted allocated bit in Group 42 bitmap must fail 202..204 (3 issues), got compatible=%v issues=%d", badPlan42.Compatible, len(badPlan42.Issues))
	}

	// 6. NEGATIVE: Non-free structural guard modified (e.g. appFw.so ELF header index 29, indirect table 63, Group 69 index 207) MUST be rejected.
	for _, guardIdx := range []int{29, 63, 101, 207} {
		sTampered := cloneSectors(s)
		sTampered[guardIdx][0] ^= 0xff
		tp, _, err := pb.InspectSectors(sTampered, "inspect", nil, true)
		if err != nil {
			t.Fatal(err)
		}
		if tp.Compatible || len(tp.Issues) != 1 || tp.Issues[0].Index != guardIdx {
			t.Fatalf("tampered structural guard %d must be rejected, got compatible=%v issues=%+v", guardIdx, tp.Compatible, tp.Issues)
		}
	}
}
