package assets

import (
	"bytes"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestSignedComponentFeed(t *testing.T) {
	pub, private, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Unix(1800000000, 0)
	x := index{"pba-1.1.0", "ILCE-6700", "2.00", 2, now.Unix(), now.Unix() + 3600, len(bundleTarGz), fmt.Sprintf("%x", sha256.Sum256(bundleTarGz)), 10102}
	sign := func(i index) []byte {
		body, _ := json.Marshal(i)
		return append(ed25519.Sign(private, append([]byte(domain), body...)), body...)
	}
	manifest := sign(x)
	payload := bytes.Clone(bundleTarGz)
	downloads := 0
	reject := false
	s := source{key: pub, now: now, dir: t.TempDir(), fetch: func(name string, limit int) ([]byte, error) {
		if name == "index.bin" {
			return manifest, nil
		}
		if name != x.SHA+".tar.gz" || limit != len(bundleTarGz) {
			return nil, errors.New("unexpected endpoint")
		}
		downloads++
		return payload, nil
	}, validate: func(store *Store) error {
		if reject {
			return errors.New("profile rejected")
		}
		if store.Manifest.PowerBox.CoreVersion != "1.1.2" {
			t.Fatal("wrong core")
		}
		return nil
	}}
	for _, tc := range []struct {
		name   string
		mutate func(*index)
	}{
		{"wrong model", func(i *index) { i.Model = "other" }},
		{"wrong firmware", func(i *index) { i.Firmware = "1.00" }},
		{"wrong host", func(i *index) { i.Host = "pba-1.0.7" }},
		{"expired", func(i *index) { i.Issued -= 5000; i.Expires -= 5000 }},
		{"future", func(i *index) { i.Issued += 301 }},
		{"oversize", func(i *index) { i.Bytes = maxArchive + 1 }},
		{"wrong core", func(i *index) { i.Core = 10024 }},
		{"invalid digest", func(i *index) { i.SHA = "../path" }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			bad := x
			tc.mutate(&bad)
			manifest = sign(bad)
			if _, _, err := s.refresh(index{}); err == nil {
				t.Fatal("accepted invalid index")
			}
		})
	}
	older := x
	older.Core = 10100
	manifest = sign(older)
	if _, _, err := s.refresh(index{Core: 10102}); err == nil || downloads != 0 {
		t.Fatal("older core fetched over a newer seed")
	}
	manifest = sign(x)
	manifest[0] ^= 1
	if _, _, err := s.refresh(index{}); err == nil || downloads != 0 {
		t.Fatal("bad signature fetched payload")
	}
	manifest = sign(x)
	payload[3] ^= 1
	if _, _, err := s.refresh(index{}); err == nil {
		t.Fatal("accepted changed bundle")
	}
	payload[3] ^= 1
	reject = true
	if _, _, err := s.refresh(index{}); err == nil {
		t.Fatal("ignored profile rejection")
	}
	if got, _, err := s.cached(); err != nil || got != nil {
		t.Fatal("failed activation changed cache")
	}
	reject = false
	got, last, err := s.refresh(index{})
	if err != nil || last != x || got.BundleSHA256 != x.SHA {
		t.Fatal(err, last)
	}
	if next, _, err := s.refresh(last); err != nil || next != nil || downloads != 3 {
		t.Fatal("duplicate download")
	}
	for _, mod := range []func(*index){func(i *index) { i.Revision-- }, func(i *index) { i.SHA = fmt.Sprintf("%064x", 1) }} {
		bad := x
		mod(&bad)
		manifest = sign(bad)
		if _, _, err := s.refresh(last); err == nil {
			t.Fatal("rollback or equivocation accepted")
		}
	}
	s.now = now.Add(2 * time.Hour)
	if store, rev, err := s.cached(); err != nil || rev != last || store.BundleSHA256 != x.SHA {
		t.Fatal("offline cache unusable", err)
	}
	dir := filepath.Join(s.dir, fmt.Sprintf("%020d", last.Revision))
	if err := os.WriteFile(filepath.Join(dir, "bundle.tar.gz"), []byte("bad"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.cached(); err == nil {
		t.Fatal("corrupt cache accepted")
	}
}

func TestEmbeddedCoreFloor(t *testing.T) {
	seed, err := Load()
	if err != nil {
		t.Fatal(err)
	}
	old := &Store{}
	for _, tc := range []struct {
		cached *Store
		head   index
	}{
		{nil, index{}}, {old, index{Revision: 7, Core: 10100, SHA: "previous"}},
	} {
		got, floor, label := selectBaseline(seed, tc.cached, tc.head)
		if got != seed || label != "内置" || floor.Core != 10102 || floor.Revision != tc.head.Revision || floor.SHA != tc.head.SHA {
			t.Fatal("lost the embedded core or signed revision floor", floor)
		}
	}
	head := index{Core: 10102, Revision: 8}
	if got, floor, label := selectBaseline(seed, old, head); got != old || label != "缓存 8" || floor != head {
		t.Fatal("ignored a compatible cache")
	}
}

func TestOfflineSeed(t *testing.T) {
	got, label, err := Resolve(t.TempDir(), false, nil, nil)
	if err != nil || got == nil || label != "内置" {
		t.Fatal(err, label)
	}
	if _, err := bounded(bytes.NewReader([]byte{1, 2, 3}), 2); err == nil {
		t.Fatal("limit ignored")
	}
}

func TestComponentIssueRedaction(t *testing.T) {
	for _, tc := range []struct {
		err  error
		want string
	}{
		{errors.New("index_http_404"), "index_http_404"},
		{errors.New("archive_http_503"), "archive_http_503"},
		{errors.New("index_http_404 /private"), "validation"},
		{&os.PathError{Op: "open", Path: "private", Err: os.ErrNotExist}, "storage"},
		{errors.New("签名验证失败 private"), "signature"},
	} {
		if got := updateIssue(tc.err); got != tc.want {
			t.Fatal(got)
		}
	}
}
