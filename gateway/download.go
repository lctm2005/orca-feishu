package feishu

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
)

var fileNamePattern = regexp.MustCompile(`^[a-f0-9]{24}\.[a-z0-9]{1,10}$`)
var tooLarge = errors.New("attachment too large")

// Ordinary files never cross the JSON socket. The destination is supplied
// once by the trusted parent, not by an incoming message or a card.
func (p *Platform) downloadPrivate(ctx context.Context, dir string, q command) (obj, error) {
	if dir == "" || !filepath.IsAbs(dir) || !fileNamePattern.MatchString(q.Name) || !msgID.MatchString(q.Mid) || !resourceID.MatchString(q.Resource) {
		return nil, invalid
	}
	stat, err := os.Lstat(dir)
	if err != nil || !stat.IsDir() || stat.Mode().Perm()&0077 != 0 {
		return nil, invalid
	}
	token, err := p.fetchResourceTokenOrDefault(ctx)
	if err != nil {
		return nil, err
	}
	first, total, err := p.resourceFetchFirstChunk(ctx, token, q.Mid, q.Resource, "file")
	if err != nil {
		return nil, err
	}
	if total == 0 {
		total = int64(len(first))
	}
	if total > defaultResourceMaxBytes {
		return nil, tooLarge
	}
	if total <= 0 || len(first) == 0 || int64(len(first)) > total {
		return nil, invalid
	}
	tmp, err := os.CreateTemp(dir, ".incoming-")
	if err != nil {
		return nil, err
	}
	defer os.Remove(tmp.Name())
	defer tmp.Close()
	h := sha256.New()
	dest := io.MultiWriter(tmp, h)
	if _, err = dest.Write(first); err != nil {
		return nil, err
	}
	for offset := int64(len(first)); offset < total; {
		end := min(offset+(2<<20)-1, total-1)
		part, err := p.resourceRangeChunk(ctx, token, q.Mid, q.Resource, "file", offset, end, total)
		if err != nil {
			return nil, err
		}
		if int64(len(part)) != end-offset+1 {
			return nil, invalid
		}
		if _, err = dest.Write(part); err != nil {
			return nil, err
		}
		offset = end + 1
	}
	if err = tmp.Sync(); err != nil {
		return nil, err
	}
	if err = tmp.Close(); err != nil {
		return nil, err
	}
	if err = os.Link(tmp.Name(), filepath.Join(dir, q.Name)); err != nil {
		return nil, err
	}
	return obj{"size": total, "digest": fmt.Sprintf("%x", h.Sum(nil))}, nil
}
