package status

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"log/slog"
	"net/http"
	"sort"
	"sync"
	"time"

	"github.com/Dustpan95/DXBerry-Pi/station/internal/radios"
	"github.com/coder/websocket"
)

// RadioSource is the radio records watcher as the events socket sees it.
type RadioSource interface {
	List() []radios.Radio
	Subscribe() <-chan []radios.Radio
	Unsubscribe(<-chan []radios.Radio)
}

// SetRadios makes events sockets also carry the radios part. Call it before serving.
func (s *Status) SetRadios(src RadioSource) { s.radios = src }

// RigUpdate is one rig delta from the hub. Package rig declares the same
// unnamed struct type (Link: the connection to the radio went up or down),
// so the two packages meet without importing each other.
type RigUpdate = struct {
	Radio string
	Data  []byte
	Link  bool
}

// RigHub is what the events socket needs from the rig layer (rig.Manager).
// Levels are plain ints: 0 none, 1 dashboard, 2 page.
type RigHub interface {
	SetWatch(radio string, level int)
	Snapshot(radio string) ([]byte, bool)
	Subscribe() (<-chan RigUpdate, func())
}

// SetRig connects the rig layer; without it watch messages are ignored.
func (s *Status) SetRig(h RigHub) { s.hub = h }

// ProgramSource publishes coalesced changes to bounded replacement snapshots.
// It shares the existing per-radio watch interest; watching never starts an app.
type ProgramSource interface {
	SetWatch(radio string, level int)
	Snapshot(radio string) ([]byte, bool)
	Subscribe() (<-chan struct{}, func())
}

func (s *Status) SetPrograms(p ProgramSource) { s.programs = p }

// SocketHook is told when an events socket opens and returns the function to run when it
// closes. The owner lock uses it to drop a tab's claim with its socket.
type SocketHook func(r *http.Request) (closed func())

// OnSocket sets the hook. Call it before serving.
func (s *Status) OnSocket(h SocketHook) { s.onSock = h }

const (
	watchNone      = 0
	watchDashboard = 1
	watchPage      = 2
)

// sock is one open events socket's per-radio watch levels.
type sock struct {
	mu     sync.Mutex
	levels map[string]int
	warned bool // an ignored watch has been logged for this socket
}

func (k *sock) level(radio string) int {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.levels[radio]
}

func (k *sock) watched() []string {
	k.mu.Lock()
	defer k.mu.Unlock()
	names := make([]string, 0, len(k.levels))
	for name := range k.levels {
		names = append(names, name)
	}
	sort.Strings(names)
	return names
}

// noticeBuffer is how many notices a socket may have waiting for its writer.
const noticeBuffer = 32

// Notify sends msg, encoded as JSON, to every open events socket now, whatever each one watches:
// a transient notice such as PTT dropping. radio is the radio it is about (for the log). Each
// socket's own writer sends it, after what that socket already had queued; a socket too far
// behind to take it is told in the log, not waited for.
func (s *Status) Notify(radio string, msg any) {
	b, err := json.Marshal(msg)
	if err != nil {
		slog.Error("a notice cannot be encoded", "radio", radio, "error", err)
		return
	}
	s.nmu.Lock()
	defer s.nmu.Unlock()
	for ch := range s.notes {
		select {
		case ch <- b:
		default:
			slog.Warn("an events socket is too far behind to take a notice", "radio", radio)
		}
	}
}

// subscribeNotes registers one socket's notice queue.
func (s *Status) subscribeNotes() (<-chan []byte, func()) {
	ch := make(chan []byte, noticeBuffer)
	s.nmu.Lock()
	if s.notes == nil {
		s.notes = map[chan []byte]struct{}{}
	}
	s.notes[ch] = struct{}{}
	s.nmu.Unlock()
	return ch, func() {
		s.nmu.Lock()
		delete(s.notes, ch)
		s.nmu.Unlock()
	}
}

func (s *Status) addSock(k *sock) {
	s.smu.Lock()
	if s.socks == nil {
		s.socks = map[*sock]struct{}{}
	}
	s.socks[k] = struct{}{}
	s.smu.Unlock()
}

// maxLevel is the highest level any open socket holds for radio; s.smu held.
func (s *Status) maxLevel(radio string) int {
	m := watchNone
	for k := range s.socks {
		if l := k.level(radio); l > m {
			m = l
		}
	}
	return m
}

// setLevel records a socket's level for a radio and tells the hub the new max.
func (s *Status) setLevel(k *sock, radio string, level int) {
	s.smu.Lock()
	defer s.smu.Unlock()
	k.mu.Lock()
	if level == watchNone {
		delete(k.levels, radio)
	} else {
		k.levels[radio] = level
	}
	k.mu.Unlock()
	s.updateInterest(radio)
}

// s.smu is held while both consumers receive the same aggregate interest.
func (s *Status) updateInterest(radio string) {
	level := s.maxLevel(radio)
	if s.hub != nil {
		s.hub.SetWatch(radio, level)
	}
	if s.programs != nil {
		s.programs.SetWatch(radio, level)
	}
}

// dropSock forgets a closed socket's contributions.
func (s *Status) dropSock(k *sock) {
	s.smu.Lock()
	defer s.smu.Unlock()
	delete(s.socks, k)
	k.mu.Lock()
	var held []string
	for r := range k.levels {
		held = append(held, r)
	}
	k.mu.Unlock()
	for _, r := range held {
		s.updateInterest(r)
	}
}

func (s *Status) knownRadio(name string) bool {
	if s.radios == nil {
		return false
	}
	for _, r := range s.radios.List() {
		if r.Name == name {
			return true
		}
	}
	return false
}

// handleFrame acts on one client frame; only watch messages mean anything.
// It returns the changed radio, for an immediate state or watch cleanup.
func (s *Status) handleFrame(k *sock, data []byte) (watched string) {
	var m struct {
		Type, Radio, Level string
	}
	if json.Unmarshal(data, &m) != nil || m.Type != "watch" || s.hub == nil && s.programs == nil {
		return ""
	}
	level, ok := map[string]int{"none": watchNone, "dashboard": watchDashboard, "page": watchPage}[m.Level]
	if !ok || !s.knownRadio(m.Radio) {
		k.mu.Lock()
		first := !k.warned
		k.warned = true
		k.mu.Unlock()
		if first {
			slog.Warn("events socket sent a watch for an unknown radio or level; ignored", "radio", m.Radio, "level", m.Level)
		}
		return ""
	}
	s.setLevel(k, m.Radio, level)
	return m.Radio
}

func programMessage(radio string, data []byte) []byte {
	if len(data) > 256<<10 {
		return nil
	}
	raw, _ := json.Marshal(struct {
		Type    string          `json:"type"`
		Program string          `json:"program"`
		Radio   string          `json:"radio"`
		SentAt  time.Time       `json:"sent_at"`
		Data    json.RawMessage `json:"data"`
	}{"program", "wsjtx", radio, time.Now(), data})
	return raw
}

func rigMessage(radio string, data []byte) []byte {
	b, _ := json.Marshal(struct {
		Type  string          `json:"type"`
		Radio string          `json:"radio"`
		Data  json.RawMessage `json:"data"`
	}{"rig", radio, data})
	return b
}

func radiosMessage(list []radios.Radio) []byte {
	if list == nil {
		list = []radios.Radio{}
	}
	b, _ := json.Marshal(struct {
		Type string         `json:"type"`
		Data []radios.Radio `json:"data"`
	}{"radios", list})
	return b
}

var (
	pingEvery    = 30 * time.Second
	writeTimeout = 5 * time.Second // a client that cannot take a message in this long is closed
)

const readLimit = 64 << 10 // the most a client frame may carry

const pollEvery = 5 * time.Second // how often an open events socket re-checks that its session is still logged in

// Register mounts GET /api/status and GET /api/events. Both sit behind httpapi's session gate
// and same-origin rule; alive re-checks the login session of an open events socket.
func (s *Status) Register(mux *http.ServeMux, alive func(*http.Request) bool) {
	mux.HandleFunc("GET /api/status", func(w http.ResponseWriter, r *http.Request) {
		s.Request()
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Cache-Control", "no-store")
		_, _ = w.Write(s.Snapshot())
	})
	mux.Handle("GET /api/events", s.eventsHandler(alive, pollEvery))
}

func (s *Status) message() []byte {
	snap := s.Snapshot()
	b := make([]byte, 0, len(snap)+32)
	b = append(b, `{"type":"status","data":`...)
	b = append(b, snap...)
	return append(b, '}')
}

// events serves one browser: the current status at once, then after every refresh, with a ping
// in between. This goroutine writes; one reader handles radio watch interest.
// Both end with the socket.
func (s *Status) eventsHandler(alive func(*http.Request) bool, every time.Duration) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { s.events(w, r, alive, every) })
}

func (s *Status) events(w http.ResponseWriter, r *http.Request, alive func(*http.Request) bool, every time.Duration) {
	ws, err := websocket.Accept(w, r, nil) // writes its own refusal, a foreign Origin among them
	if err != nil {
		return
	}
	ws.SetReadLimit(readLimit)
	ctx, cancel := context.WithCancel(r.Context())
	updates, unsubscribe := s.Subscribe()
	notes, unsubscribeNotes := s.subscribeNotes()
	defer unsubscribeNotes()
	readerDone := make(chan struct{})
	sk := &sock{levels: map[string]int{}}
	s.addSock(sk)
	var onClosed func()
	if s.onSock != nil {
		onClosed = s.onSock(r)
	}
	resume := make(chan struct{}, 1)
	watched := make(chan string, 16) // radios whose level just went up: send their state now
	defer func() {
		cancel()
		_ = ws.CloseNow() // ends the reader's Read
		<-readerDone
		s.dropSock(sk)
		unsubscribe()
		if onClosed != nil {
			onClosed()
		}
	}()
	go func() {
		defer close(readerDone)
		for {
			_, data, err := ws.Read(ctx)
			if err != nil {
				cancel()
				return
			}
			if string(data) == `{"type":"resume"}` {
				select {
				case resume <- struct{}{}:
				default:
				}
				continue
			}
			if radio := s.handleFrame(sk, data); radio != "" {
				select {
				case watched <- radio:
				default: // the writer is behind; the next delta carries the state
				}
			}
		}
	}()

	send := func(b []byte) bool {
		// A batch of program snapshots can take several writes. Recheck
		// authentication between frames rather than waiting for the ticker.
		if !alive(r) {
			_ = ws.Close(websocket.StatusPolicyViolation, "logged out")
			return false
		}
		wctx, c := context.WithTimeout(ctx, writeTimeout)
		defer c()
		return ws.Write(wctx, websocket.MessageText, b) == nil
	}
	var rigUpdates <-chan RigUpdate // nil (never ready) when no rig layer is set
	if s.hub != nil {
		var stop func()
		rigUpdates, stop = s.hub.Subscribe()
		defer stop()
	}
	var programUpdates <-chan struct{}
	if s.programs != nil {
		var stop func()
		programUpdates, stop = s.programs.Subscribe()
		defer stop()
	}
	lastPrograms := map[string][32]byte{}
	sendProgram := func(radio string, force bool) bool {
		if s.programs == nil || sk.level(radio) == watchNone || !s.knownRadio(radio) {
			delete(lastPrograms, radio)
			return true
		}
		data, ok := s.programs.Snapshot(radio)
		if !ok {
			return true
		}
		sum := sha256.Sum256(data)
		if old, exists := lastPrograms[radio]; !force && exists && old == sum {
			return true
		}
		message := programMessage(radio, data)
		if message == nil || !send(message) {
			return false
		}
		lastPrograms[radio] = sum
		return true
	}
	if !send(s.message()) {
		return
	}
	var radioUpdates <-chan []radios.Radio // nil (never ready) when no source is set
	if s.radios != nil {
		radioUpdates = s.radios.Subscribe()
		defer s.radios.Unsubscribe(radioUpdates)
		if !send(radiosMessage(s.radios.List())) {
			return
		}
	}
	ping := time.NewTicker(pingEvery)
	defer ping.Stop()
	check := time.NewTicker(every)
	defer check.Stop()
	pingMsg, _ := json.Marshal(map[string]string{"type": "ping"})
	for {
		select {
		case <-ctx.Done():
			return
		case <-resume:
			if !send([]byte(`{"type":"resumed"}`)) {
				return
			}
		case <-updates:
			if !send(s.message()) {
				return
			}
		case b := <-notes:
			if !send(b) {
				return
			}
		case l := <-radioUpdates:
			for _, name := range sk.watched() {
				if !s.knownRadio(name) {
					s.setLevel(sk, name, watchNone)
					delete(lastPrograms, name)
				}
			}
			if !send(radiosMessage(l)) {
				return
			}
		case u := <-rigUpdates:
			if u.Link || sk.level(u.Radio) > watchNone { // a connection change goes to every socket
				if !send(rigMessage(u.Radio, u.Data)) {
					return
				}
			}
		case radio := <-watched:
			if s.hub != nil {
				if data, ok := s.hub.Snapshot(radio); ok && sk.level(radio) > watchNone {
					if !send(rigMessage(radio, data)) {
						return
					}
				}
			}
			if !sendProgram(radio, true) {
				return
			}
		case <-programUpdates:
			for name := range lastPrograms {
				if sk.level(name) == watchNone {
					delete(lastPrograms, name)
				}
			}
			for _, name := range sk.watched() {
				if !sendProgram(name, false) {
					return
				}
			}
		case <-check.C:
			if !alive(r) {
				_ = ws.Close(websocket.StatusPolicyViolation, "logged out") // before cancel: see term.go
				return
			}
		case <-ping.C:
			if !send(pingMsg) {
				return
			}
		}
	}
}
