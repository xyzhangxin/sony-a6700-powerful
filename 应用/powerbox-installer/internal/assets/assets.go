package assets

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path"
	"strings"
	"sync"
)

//go:embed bundle.tar.gz
var bundleTarGz []byte

//go:embed bundle_sha256.txt
var bundleSHA256Text string

type FileEntry struct {
	Bytes  int    `json:"bytes"`
	SHA256 string `json:"sha256"`
}

type PowerBoxMeta struct {
	Schema              string `json:"schema"`
	TargetModel         string `json:"target_model"`
	TargetFirmware      string `json:"target_firmware"`
	CoreVersion         string `json:"core_version"`
	CoreVersionCode     uint64 `json:"core_version_code"`
	Channel             string `json:"channel"`
	CoreA1SHA256        string `json:"core_a1_sha256"`
	CarrierFormat       string `json:"carrier_format"`
	CarrierBytes        int    `json:"carrier_bytes"`
	CarrierSHA256       string `json:"carrier_sha256"`
	StageBytes          int    `json:"stage_bytes"`
	StageSHA256         string `json:"stage_sha256"`
	SettingToolBytes    int    `json:"setting_tool_bytes"`
	SettingToolSHA256   string `json:"setting_tool_sha256"`
	ObserverELFBytes    int    `json:"observer_elf_bytes"`
	ObserverELFSHA256   string `json:"observer_elf_sha256"`
	L1ToolELFBytes      int    `json:"l1_tool_elf_bytes"`
	L1ToolELFSHA256     string `json:"l1_tool_elf_sha256"`
	ColdRebootELFBytes  int    `json:"cold_reboot_elf_bytes"`
	ColdRebootELFSHA256 string `json:"cold_reboot_elf_sha256"`
	BaseProfileSHA256   string `json:"base_profile_sha256"`
	BaseRecipeBytes     int    `json:"base_recipe_bytes"`
	BaseRecipeSHA256    string `json:"base_recipe_sha256"`
	BaseReaderBytes     int    `json:"base_reader_bytes"`
	BaseReaderSHA256    string `json:"base_reader_sha256"`
	BaseWriterBytes     int    `json:"base_writer_bytes"`
	BaseWriterSHA256    string `json:"base_writer_sha256"`
}

type BundleManifest struct {
	Schema        string               `json:"schema"`
	PowerBox      PowerBoxMeta         `json:"powerbox"`
	FileCount     int                  `json:"file_count"`
	RawTotalBytes int                  `json:"raw_total_bytes"`
	Files         map[string]FileEntry `json:"files"`
}

type Store struct {
	Manifest     BundleManifest
	BundleSHA256 string
	files        map[string][]byte
}

var (
	once      sync.Once
	cached    *Store
	cachedErr error
)

// Load verifies the embedded bundle SHA-256 and every contained file digest once.
func Load() (*Store, error) {
	once.Do(func() {
		cached, cachedErr = loadAndVerify(bundleTarGz, strings.TrimSpace(bundleSHA256Text))
	})
	return cached, cachedErr
}

func loadAndVerify(archive []byte, expectedSHA string) (*Store, error) {
	sum := sha256.Sum256(archive)
	actualSHA := hex.EncodeToString(sum[:])
	if actualSHA != expectedSHA {
		return nil, fmt.Errorf("embedded asset bundle SHA-256 mismatch: got %s want %s", actualSHA, expectedSHA)
	}
	gz, err := gzip.NewReader(bytes.NewReader(archive))
	if err != nil {
		return nil, fmt.Errorf("decompress asset bundle: %w", err)
	}
	defer gz.Close()

	tr := tar.NewReader(io.LimitReader(gz, 18<<20))
	total := 0
	files := make(map[string][]byte)
	for {
		hdr, err := tr.Next()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, fmt.Errorf("read asset tar: %w", err)
		}
		if hdr.Typeflag != tar.TypeReg || len(files) >= 128 || hdr.Size < 0 || hdr.Size > 8<<20 || int64(total)+hdr.Size > 16<<20 {
			return nil, errors.New("invalid bundle entry or size")
		}
		if _, dup := files[hdr.Name]; dup || hdr.Name == "" || path.Clean(hdr.Name) != hdr.Name || strings.ContainsAny(hdr.Name, "\\:") {
			return nil, errors.New("duplicate or invalid bundle path")
		}
		total += int(hdr.Size)
		if strings.HasPrefix(hdr.Name, "/") || strings.Contains(hdr.Name, "..") {
			return nil, fmt.Errorf("unsafe embedded path: %q", hdr.Name)
		}
		data, err := io.ReadAll(io.LimitReader(tr, 8*1024*1024))
		if err != nil {
			return nil, fmt.Errorf("read embedded file %s: %w", hdr.Name, err)
		}
		if int64(len(data)) != hdr.Size {
			return nil, fmt.Errorf("truncated embedded file %s", hdr.Name)
		}
		files[hdr.Name] = data
	}

	manifestRaw, ok := files["bundle-manifest.json"]
	if !ok {
		return nil, errors.New("embedded bundle missing bundle-manifest.json")
	}
	var manifest BundleManifest
	if err := json.Unmarshal(manifestRaw, &manifest); err != nil {
		return nil, fmt.Errorf("parse bundle-manifest.json: %w", err)
	}
	if manifest.Schema != "powerbox.installer-bundle/v1" {
		return nil, fmt.Errorf("unsupported bundle schema: %s", manifest.Schema)
	}
	if len(manifest.Files) != manifest.FileCount || len(files) != manifest.FileCount+1 || total-len(manifestRaw) != manifest.RawTotalBytes {
		return nil, fmt.Errorf("bundle file count mismatch: %d != %d", len(manifest.Files), manifest.FileCount)
	}
	for name, entry := range manifest.Files {
		if name == "bundle-manifest.json" {
			return nil, errors.New("recursive bundle manifest")
		}
		raw, exists := files[name]
		if !exists {
			return nil, fmt.Errorf("missing embedded asset: %s", name)
		}
		if len(raw) != entry.Bytes {
			return nil, fmt.Errorf("embedded asset size mismatch for %s: %d != %d", name, len(raw), entry.Bytes)
		}
		h := sha256.Sum256(raw)
		if hex.EncodeToString(h[:]) != entry.SHA256 {
			return nil, fmt.Errorf("embedded asset digest mismatch for %s", name)
		}
	}
	return &Store{
		Manifest:     manifest,
		BundleSHA256: actualSHA,
		files:        files,
	}, nil
}

// Read returns an immutable copy of a verified embedded file.
func (s *Store) Read(name string) ([]byte, error) {
	raw, ok := s.files[name]
	if !ok {
		return nil, fmt.Errorf("embedded asset not found: %s", name)
	}
	out := make([]byte, len(raw))
	copy(out, raw)
	return out, nil
}
