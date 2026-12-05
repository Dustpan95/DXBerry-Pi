package auth

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

const deviceLifetime = 30 * 24 * time.Hour

// The bearer cookie stays in the browser. Only its digest identifies a device on disk.
func sessionKey(id string) string {
	sum := sha256.Sum256([]byte(id))
	return hex.EncodeToString(sum[:])
}

type deviceRecord struct {
	User    string
	Created time.Time
}

// OpenDevices restores unexpired logins before serving any requests.
func (m *Manager) OpenDevices(dir string) error {
	if err := os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	info, err := os.Lstat(dir)
	if err != nil {
		return err
	}
	st, ok := info.Sys().(*syscall.Stat_t)
	if !ok || int(st.Uid) != os.Geteuid() || !info.IsDir() || info.Mode().Perm()&0077 != 0 {
		return errors.New("trusted device directory must be private")
	}
	files, err := os.ReadDir(dir)
	if err != nil {
		return err
	}
	loaded := make(map[string]*Session)
	now := m.now()
	for _, f := range files {
		key := f.Name()
		if len(key) != 64 || !f.Type().IsRegular() {
			continue
		}
		if _, err := hex.DecodeString(key); err != nil {
			continue
		}
		path := filepath.Join(dir, key)
		data, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		var rec deviceRecord
		if json.Unmarshal(data, &rec) != nil || rec.Created.After(now) || !now.Before(rec.Created.Add(deviceLifetime)) || rec.User == "root" || !reAccount.MatchString(rec.User) {
			if err := os.Remove(path); err != nil {
				return err
			}
			continue
		}
		admin, err := m.groups.IsAdmin(rec.User)
		if err != nil {
			return err
		}
		if !admin {
			if err := os.Remove(path); err != nil {
				return err
			}
			continue
		}
		loaded[key] = &Session{User: rec.User, Created: rec.Created, LastUsed: now}
	}
	for key, s := range loaded {
		m.sessions[key] = s
		m.remembered[key] = true
	}
	m.trustedDir = dir
	return nil
}

func (m *Manager) saveDevice(key string, s *Session) error {
	if m.trustedDir == "" {
		return errors.New("trusted device storage unavailable")
	}
	f, err := os.CreateTemp(m.trustedDir, ".login-*")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	err = json.NewEncoder(f).Encode(deviceRecord{s.User, s.Created})
	if err == nil {
		err = f.Sync()
	}
	closeErr := f.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(f.Name(), filepath.Join(m.trustedDir, key))
}

func (m *Manager) removeLocked(key string) error {
	if m.remembered[key] {
		err := os.Remove(filepath.Join(m.trustedDir, key))
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			return fmt.Errorf("remove trusted device: %w", err)
		}
		delete(m.remembered, key)
	}
	delete(m.sessions, key)
	return nil
}
