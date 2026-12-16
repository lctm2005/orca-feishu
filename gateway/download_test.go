package feishu

import (
	"bytes"
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestRelayFileRange(t *testing.T) {
	for _, total := range []int64{24621073, 27, defaultResourceMaxBytes + 1, -10} {
		t.Run(fmt.Sprint(total), func(t *testing.T) {
			dir := t.TempDir()
			if err := os.Chmod(dir, 0700); err != nil {
				t.Fatal(err)
			}
			var want []byte
			if total > 0 && total <= defaultResourceMaxBytes {
				want = make([]byte, total)
				for i := range want {
					want[i] = byte(i % 223)
				}
			}
			ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Header.Get("Authorization") != "Bearer fixture" {
					t.Error("wrong credentials")
					w.WriteHeader(403)
					return
				}
				var first, last int64
				if n, err := fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &first, &last); err != nil || n != 2 || last-first >= 2<<20 {
					t.Errorf("invalid range")
					w.WriteHeader(400)
					return
				}
				size := total
				if size < 0 {
					size = 10
				}
				w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", first, last, size))
				w.WriteHeader(206)
				if len(want) == 0 {
					w.Write([]byte("x"))
					return
				}
				w.Write(want[first : last+1])
			}))
			defer ts.Close()
			p := &Platform{platformName: "feishu", domain: ts.URL, resourceDownloadHTTP: ts.Client(), resourceMaxBytes: 20 << 20, fetchResourceToken: func(context.Context) (string, error) { return "fixture", nil }}
			q := command{Name: "abcdef0123456789abcdef01.dmg", Mid: "om_demo", Resource: "file_test"}
			got, err := p.downloadPrivate(context.Background(), dir, q)
			entries, _ := os.ReadDir(dir)
			if len(want) == 0 {
				if err == nil || len(entries) != 0 || total > defaultResourceMaxBytes && !errors.Is(err, tooLarge) {
					t.Fatalf("bad refusal: %v", err)
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			b, err := os.ReadFile(filepath.Join(dir, q.Name))
			if err != nil || !bytes.Equal(b, want) || len(entries) != 1 || got["size"] != total || got["digest"] != fmt.Sprintf("%x", sha256.Sum256(want)) {
				t.Fatal("incomplete file")
			}
			q.Name = "../bad.dmg"
			if _, err = p.downloadPrivate(context.Background(), dir, q); err == nil {
				t.Fatal("unsafe filename")
			}
		})
	}
}
