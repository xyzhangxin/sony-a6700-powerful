package legacy

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

const ftpMigrationBundleSHA256 = "c56725d3fc77393f741a5e225b172df682a7af536f15860c492100b965cf2138"

type FTPMigrationBundle struct {
	Profile *ProfileBundle
}

func LoadFTPMigrationBundle(store *assets.Store) (*FTPMigrationBundle, error) {
	raw, err := store.Read("legacy/ftp-migration/manifest.json")
	if err != nil {
		return nil, err
	}
	if sha256Hex(raw) != ftpMigrationBundleSHA256 {
		return nil, errors.New("FTP 历史迁移清单 SHA-256 校验失败")
	}
	var man struct {
		Schema int               `json:"schema"`
		Kind   string            `json:"kind"`
		Files  map[string]string `json:"files"`
	}
	if err := json.Unmarshal(raw, &man); err != nil {
		return nil, err
	}
	if man.Schema != 1 || man.Kind != "ftp-migration-to-public-042" {
		return nil, errors.New("FTP 历史迁移清单类型不匹配")
	}
	for name, digest := range man.Files {
		data, err := store.Read("legacy/ftp-migration/" + name)
		if err != nil || sha256Hex(data) != digest {
			return nil, fmt.Errorf("FTP 历史迁移资源校验失败：%s", name)
		}
	}
	prof, err := loadProfileBundle(store,
		"legacy/ftp-migration/catalog.json",
		"legacy/ftp-migration/profile.json",
		"",
		"",
		"legacy/ftp-migration/native/manifest.json",
		"legacy/ftp-migration/native/reader.elf",
		"legacy/ftp-migration/native/writer.elf",
	)
	if err != nil {
		return nil, err
	}
	prof.ftpProfile = true
	return &FTPMigrationBundle{Profile: prof}, nil
}

// CloseLegacyFTPToStock reverts any legacy third-party/dev1 FTP guards and edits back to pure stock.
func (m *FTPMigrationBundle) CloseLegacyFTPToStock(sess usb.CameraSession) (bool, error) {
	before, err := m.Profile.ReadSectors(sess)
	if err != nil {
		return false, err
	}
	plan, after, err := m.Profile.InspectSectors(before, "close",
		[]string{"ftp", "ftp-custom-key-matrix", "ftp-third-party-repair"}, false)
	if err != nil {
		return false, err
	}
	if !plan.Compatible {
		return false, errors.New("历史 FTP 迁移窗口存在未识别字节差异，拒绝写入")
	}
	if len(plan.ChangedIndices) == 0 {
		return false, nil
	}
	res, err := m.Profile.WriteSectors(sess, before, after)
	if err != nil {
		return false, err
	}
	if res.Status != 0 {
		return false, fmt.Errorf("历史 FTP 还原失败：%s（rolled_back=%v）", res.ErrorText, res.RolledBack)
	}
	readback, err := m.Profile.ReadSectors(sess)
	if err != nil {
		return false, err
	}
	m.Profile.ObserveReadback(readback, after)
	for i := range after {
		if !bytes.Equal(readback[i], after[i]) {
			return false, fmt.Errorf("历史 FTP 还原后扇区 %d 独立回读不一致", i)
		}
	}
	return true, nil
}
