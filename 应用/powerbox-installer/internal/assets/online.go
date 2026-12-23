package assets

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/lock"
)

// The release key is pinned by the desktop update installer as well. The
// signed message domain and the component feed are specific to this host ABI.
const releaseKey = "QJ7yie3xdBnI6byKw3Fsgb6lRcMeT1Bv8AXsHLkgxPU="
const feed = "https://pb.susukele.com/updates/pba/v1/"
const domain = "PowerBox.InstallerBundle/v1\n"
const maxIndex = 8192
const maxArchive = 4 << 20

type index struct {
	Host     string `json:"host"`
	Model    string `json:"model"`
	Firmware string `json:"firmware"`
	Revision uint64 `json:"revision"`
	Issued   int64  `json:"issued"`
	Expires  int64  `json:"expires"`
	Bytes    int    `json:"bytes"`
	SHA      string `json:"sha256"`
	Core     uint64 `json:"core"`
}

type source struct {
	key      ed25519.PublicKey
	now      time.Time
	dir      string
	fetch    func(string, int) ([]byte, error)
	validate func(*Store) error
}

func bounded(r io.Reader, limit int) ([]byte, error) {
	b, err := io.ReadAll(io.LimitReader(r, int64(limit)+1))
	if err != nil || len(b) == 0 || len(b) > limit {
		return nil, errors.New("组件响应长度异常")
	}
	return b, nil
}

// Signature followed by the exact signed JSON bytes. No URL or device data.
func (s source) verify(raw []byte, cached bool) (index, error) {
	var x index
	if len(raw) <= ed25519.SignatureSize || len(raw) > maxIndex ||
		!ed25519.Verify(s.key, append([]byte(domain), raw[64:]...), raw[:64]) {
		return x, errors.New("更新签名无效")
	}
	body := raw[64:]
	if json.Unmarshal(body, &x) != nil {
		return x, errors.New("无效的组件清单")
	}
	canonical, _ := json.Marshal(x)
	hash, err := hex.DecodeString(x.SHA)
	if !bytes.Equal(body, canonical) || err != nil || len(hash) != 32 || x.SHA != hex.EncodeToString(hash) ||
		x.Host != "pba-1.1.0" || x.Model != "ILCE-6700" || x.Firmware != "2.00" || x.Core < 10100 || x.Core >= 10200 ||
		x.Revision == 0 || x.Bytes <= 0 || x.Bytes > maxArchive || x.Issued <= 0 || x.Issued > s.now.Unix()+300 ||
		x.Expires <= x.Issued || x.Expires-x.Issued > 180*86400 || (!cached && x.Expires <= s.now.Unix()) {
		return x, errors.New("组件不兼容或更新清单已过期")
	}
	return x, nil
}

func (s source) open(x index, b []byte) (*Store, error) {
	if len(b) != x.Bytes {
		return nil, errors.New("组件大小不符")
	}
	store, err := loadAndVerify(b, x.SHA)
	if err != nil {
		return nil, err
	}
	meta := store.Manifest.PowerBox
	var inner PowerBoxMeta
	if json.Unmarshal(store.files["powerbox/manifest.json"], &inner) != nil || inner != meta ||
		meta.TargetFirmware != x.Firmware || meta.TargetModel != x.Model || meta.CoreVersionCode != x.Core ||
		meta.CoreVersion != fmt.Sprintf("1.1.%d", x.Core%100) || meta.Channel != "compatibility" || meta.Schema != "powerbox.installer-carrier/v1" {
		return nil, errors.New("组件与机型或核心不匹配")
	}
	seed, err := Load()
	if err != nil {
		return nil, err
	}
	if len(seed.files) != len(store.files) {
		return nil, errors.New("适配集文件数量不符")
	}
	for k := range seed.files {
		if _, ok := store.files[k]; !ok {
			return nil, errors.New("适配集文件缺失")
		}
	}
	if err := s.validate(store); err != nil {
		return nil, err
	}
	return store, nil
}

func fileBytes(name string, limit int) ([]byte, error) {
	f, err := os.Open(name)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	return bounded(f, limit)
}

func (s source) cached() (*Store, index, error) {
	var x index
	entries, err := os.ReadDir(s.dir)
	if os.IsNotExist(err) {
		return nil, x, nil
	}
	if err != nil {
		return nil, x, err
	}
	// Revision directories are immutable. Never roll back past a damaged head.
	for i := len(entries) - 1; i >= 0; i-- {
		name := entries[i].Name()
		rev, err := strconv.ParseUint(name, 10, 64)
		if err != nil || len(name) != 20 {
			continue
		}
		dir := filepath.Join(s.dir, name)
		raw, err := fileBytes(filepath.Join(dir, "index.bin"), maxIndex)
		if err != nil {
			return nil, x, err
		}
		x, err = s.verify(raw, true)
		if err != nil || rev != x.Revision {
			return nil, x, errors.New("本地更新签名或版本不符")
		}
		b, err := fileBytes(filepath.Join(dir, "bundle.tar.gz"), maxArchive)
		if err != nil {
			return nil, x, err
		}
		store, err := s.open(x, b)
		return store, x, err
	}
	return nil, x, nil
}

func (s source) refresh(last index) (*Store, index, error) {
	raw, err := s.fetch("index.bin", maxIndex)
	if err != nil {
		return nil, last, err
	}
	x, err := s.verify(raw, false)
	if err != nil {
		return nil, last, err
	}
	if x.Core < last.Core || x.Revision < last.Revision || (x.Revision == last.Revision && x.SHA != last.SHA) {
		return nil, last, errors.New("组件版本回退或同号变更")
	}
	if x.Revision == last.Revision {
		return nil, last, nil
	}
	b, err := s.fetch(x.SHA+".tar.gz", x.Bytes)
	if err != nil {
		return nil, last, err
	}
	store, err := s.open(x, b)
	if err != nil {
		return nil, last, err
	}
	if err = lock.MakeDirectory(s.dir); err != nil {
		return nil, last, err
	}
	tmp, err := os.MkdirTemp(s.dir, ".stage-")
	if err != nil {
		return nil, last, err
	}
	defer os.RemoveAll(tmp)
	if err = lock.WriteExclusiveBytes(filepath.Join(tmp, "index.bin"), raw); err != nil {
		return nil, last, err
	}
	if err = lock.WriteExclusiveBytes(filepath.Join(tmp, "bundle.tar.gz"), b); err != nil {
		return nil, last, err
	}
	if err = os.Rename(tmp, filepath.Join(s.dir, fmt.Sprintf("%020d", x.Revision))); err != nil {
		return nil, last, err
	}
	if err = lock.SyncDir(s.dir); err != nil {
		return nil, last, err
	}
	return store, x, nil
}

// A newer installer can share a cache with an older build of the same host.
// Keep the signed revision floor even when the embedded core supersedes it.
func selectBaseline(seed, cached *Store, head index) (*Store, index, string) {
	if cached == nil || head.Core < seed.Manifest.PowerBox.CoreVersionCode {
		head.Core = seed.Manifest.PowerBox.CoreVersionCode
		return seed, head, "内置"
	}
	return cached, head, fmt.Sprintf("缓存 %d", head.Revision)
}

// Resolve at startup or between camera operations. A network failure keeps the
// validated cache or embedded seed. Never activate an unverified partial update.
func Resolve(state string, online bool, issue *string, validate func(*Store) error) (*Store, string, error) {
	key, err := base64.StdEncoding.DecodeString(releaseKey)
	if err != nil || len(key) != ed25519.PublicKeySize {
		return nil, "", errors.New("更新信任根无效")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	s := source{key: key, now: time.Now(), dir: filepath.Join(state, "pba-components", "1.1.0"), validate: validate}
	s.fetch = func(name string, limit int) ([]byte, error) {
		req, err := http.NewRequestWithContext(ctx, "GET", feed+name, nil)
		if err != nil {
			return nil, err
		}
		resp, err := client.Do(req)
		if err != nil {
			return nil, err
		}
		defer resp.Body.Close()
		if resp.StatusCode != 200 {
			kind := "archive"
			if name == "index.bin" {
				kind = "index"
			}
			return nil, fmt.Errorf("%s_http_%d", kind, resp.StatusCode)
		}
		if resp.ContentLength > int64(limit) {
			return nil, errors.New("组件暂不可用")
		}
		return bounded(resp.Body, limit)
	}
	current, x, err := s.cached()
	if err != nil {
		return nil, "", fmt.Errorf("本地组件验证失败，已停止加载：%w", err)
	}
	seed, err := Load()
	if err != nil {
		return nil, "", err
	}
	current, x, label := selectBaseline(seed, current, x)
	if online { // Adapter cache only. Camera operations check the journal separately.
		next, update, err := s.refresh(x)
		if err != nil {
			if issue != nil {
				*issue = updateIssue(err)
			}
			return current, label + " · 更新未完成", nil
		}
		if next != nil {
			current = next
		}
		label = fmt.Sprintf("已验证 %d", update.Revision)
	}
	return current, label, nil
}

// Do not expose error strings, URLs or local storage paths to diagnostics.
func updateIssue(err error) string {
	if errors.Is(err, context.DeadlineExceeded) {
		return "timeout"
	}
	var network *url.Error
	if errors.As(err, &network) {
		return "network"
	}
	var disk *os.PathError
	if errors.As(err, &disk) {
		return "storage"
	}
	if httpIssue.MatchString(err.Error()) {
		return err.Error()
	}
	for _, item := range [][2]string{{"签名", "signature"}, {"过期", "incompatible_or_expired"}, {"回退", "rollback"}, {"规则", "rules"}, {"清单", "manifest"}, {"SHA-256", "digest"}, {"摘要", "digest"}, {"长度", "length"}, {"大小", "length"}} {
		if strings.Contains(err.Error(), item[0]) {
			return item[1]
		}
	}
	return "validation"
}

var httpIssue = regexp.MustCompile("^(index|archive)_http_[1-5][0-9]{2}$")
