package rig

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Commander is the part of Client that capability discovery needs.
type Commander interface {
	Do(ctx context.Context, cmd string, args ...string) (Reply, error)
}

var _ Commander = (*Client)(nil)

// HiddenControl is a control or meter the VFO page does not show, with the
// plain-words reason shown under "Why isn't X here?".
type HiddenControl struct{ Name, Kind, Why string }

// Kinds of HiddenControl.
const (
	KindMeter   = "meter"
	KindControl = "control"
)

// FreqRange is one receive range in Hz, inclusive.
type FreqRange struct{ Lo, Hi int64 }

// Caps is what one radio model can do over CAT.
type Caps struct {
	NativeCAT                                      map[string]CATCommand `json:",omitempty"`
	Controls                                       map[string]*Control
	ModelName                                      string
	Modes                                          []string
	VFOs                                           []string
	CanSetSplit, CanGetSplit, CanSetPTT, CanGetPTT bool
	CanSetVFO, CanGetVFO                           bool
	SettableLevels                                 []string
	SettableFuncs                                  []string
	ReadableMeters                                 []string
	Hidden                                         []HiddenControl
	FreqRanges                                     []FreqRange
	Probed                                         time.Time
}

const dummyWhy = "rig control is Hamlib's dummy model: this radio has no CAT"

// probedLevels are read with get_level to see what the radio reports.
var probedLevels = []string{"STRENGTH", "SWR", "ALC", "RFPOWER", "RFPOWER_METER_WATTS", "AF", "RF", "SQL", "VD_METER", "ID_METER", "TEMP_METER", "COMP_METER"}

// settableControls are the levels the page offers as controls.
var settableControls = []string{"RFPOWER", "AF", "RF", "SQL"}

// Allows reports whether mode is one of the radio's modes (exact match).
func (c Caps) Allows(mode string) bool { return slices.Contains(c.Modes, mode) }

// InRange reports whether hz lies inside any receive range, bounds included.
func (c Caps) InRange(hz int64) bool {
	for _, r := range c.FreqRanges {
		if hz >= r.Lo && hz <= r.Hi {
			return true
		}
	}
	return false
}

var rangeRe = regexp.MustCompile(`^\s+(\d+) Hz - (\d+) Hz\s*$`)

// parseCaps reads the text of dump_caps. Only unindented lines are the
// top-level fields; indented ones belong to the range blocks.
func parseCaps(lines []string) Caps {
	var c Caps
	inRX := false
	seen := map[FreqRange]bool{}
	for _, l := range lines {
		l = strings.TrimRight(l, "\r")
		if m := rangeRe.FindStringSubmatch(l); m != nil {
			if inRX {
				lo, e1 := strconv.ParseInt(m[1], 10, 64)
				hi, e2 := strconv.ParseInt(m[2], 10, 64)
				r := FreqRange{lo, hi}
				if e1 == nil && e2 == nil && !seen[r] {
					seen[r] = true
					c.FreqRanges = append(c.FreqRanges, r)
				}
			}
			continue
		}
		if l == "" || l[0] == ' ' || l[0] == '\t' {
			continue
		}
		inRX = strings.HasPrefix(l, "RX ranges #") && strings.HasSuffix(l, ":")
		key, val, ok := strings.Cut(l, ":")
		if !ok {
			continue
		}
		val = strings.TrimSpace(val)
		switch key {
		case "Model name":
			c.ModelName = val
		case "Mode list":
			if c.Modes == nil {
				c.Modes = strings.Fields(val)
			}
		case "VFO list":
			if c.VFOs == nil {
				c.VFOs = strings.Fields(val)
			}
		case "Can set Split VFO":
			c.CanSetSplit = val == "Y"
		case "Can get Split VFO":
			c.CanGetSplit = val == "Y"
		case "Can set VFO":
			c.CanSetVFO = val == "Y"
		case "Can get VFO":
			c.CanGetVFO = val == "Y"
		case "Can set PTT":
			c.CanSetPTT = val == "Y"
		case "Can get PTT":
			c.CanGetPTT = val == "Y"
		case "Set level":
			c.SettableLevels = levelNames(val)
		case "Set functions":
			c.SettableFuncs = strings.Fields(val)
		}
	}
	slices.SortFunc(c.FreqRanges, func(a, b FreqRange) int {
		return cmp.Or(cmp.Compare(a.Lo, b.Lo), cmp.Compare(a.Hi, b.Hi))
	})
	if c.ModelName != "Dummy" {
		c.Controls = catalog(lines)
		addFT891Menus(&c)
	}
	return c
}

// levelNames turns "AF(0..1/0.1) RF(0..1/0.1)" into [AF RF].
func levelNames(s string) []string {
	var out []string
	for _, f := range strings.Fields(s) {
		name, _, _ := strings.Cut(f, "(")
		if name != "" {
			out = append(out, name)
		}
	}
	return out
}

// numericReply reports whether a get_level reply carries a number, with or
// without rigctld's "Level Value:" label.
func numericReply(r Reply) bool {
	_, ok := number(r)
	return ok
}

// notReadable are the rigctld codes that say a level cannot be read: invalid (-1), not
// implemented (-4), rejected (-9) and not available (-11). Others (timeout -5, I/O -6, protocol
// -8, ...) say nothing about the radio.
var notReadable = []int{-1, -4, -9, -11}

// Discover reads the radio's dump_caps and probes which meters it answers. A
// *RigError from a probe with a notReadable code means "not readable"; any other
// error (another code, deadline, protocol, closed) aborts so the caller can retry
// later instead of caching a passing failure as a fact.
func Discover(ctx context.Context, c Commander) (Caps, error) {
	rep, err := c.Do(ctx, "dump_caps")
	if err != nil {
		return Caps{}, fmt.Errorf("rig: dump_caps: %w", err)
	}
	caps := parseCaps(rep.Lines)
	caps.Probed = time.Now()

	if caps.ModelName == "Dummy" {
		for _, n := range probedLevels {
			caps.Hidden = append(caps.Hidden, HiddenControl{n, KindMeter, dummyWhy})
		}
		caps.Hidden = append(caps.Hidden, HiddenControl{"SPLIT", KindControl, dummyWhy}, HiddenControl{"VFO", KindControl, dummyWhy})
		return caps, nil
	}

	for _, n := range probedLevels {
		r, err := c.Do(ctx, "get_level", n)
		var re *RigError
		switch {
		case err == nil && r.RPRT == 0 && numericReply(r):
			caps.ReadableMeters = append(caps.ReadableMeters, n)
			continue
		case err == nil || errors.As(err, &re) && slices.Contains(notReadable, re.Code):
			caps.Hidden = append(caps.Hidden, HiddenControl{n, KindMeter, fmt.Sprintf("this radio does not report %s over CAT", n)})
		default:
			return Caps{}, fmt.Errorf("rig: get_level %s: %w", n, err)
		}
	}
	cannot := func(n string) {
		caps.Hidden = append(caps.Hidden, HiddenControl{n, KindControl, fmt.Sprintf("this radio cannot set %s over CAT", n)})
	}
	for _, n := range settableControls {
		if !slices.Contains(caps.SettableLevels, n) {
			cannot(n)
		}
	}
	if !caps.CanSetSplit {
		cannot("SPLIT")
	}
	// Choosing a VFO needs the radio to accept it over CAT and two real VFOs
	// to choose between; MEM is not one.
	if !caps.CanSetVFO || !slices.Contains(caps.VFOs, "VFOA") || !slices.Contains(caps.VFOs, "VFOB") {
		cannot("VFO")
	}
	return caps, nil
}

const capsMaxAge = 7 * 24 * time.Hour

var modelRe = regexp.MustCompile(`^[A-Za-z0-9_-]{1,32}$`)

// CapsCache keeps one JSON file per radio model under Dir. The key is CapsKey:
// the Hamlib model number as a string ("3073"), or "flrig-3073" for a radio
// flrig controls, stored as caps-<key>.json (the station uses
// <state dir>/rigcaps/). The caller loads before Discover and stores after.
type CapsCache struct{ Dir string }

// Older probes did not check voltage, current, temperature or compression.
type cachedCaps struct {
	Caps
	MeterSchema int `json:"meter_schema"`
}

func (cc CapsCache) path(model string) (string, bool) {
	if !modelRe.MatchString(model) {
		return "", false
	}
	return filepath.Join(cc.Dir, "caps-"+model+".json"), true
}

// Load returns the cached caps, or false when missing, unreadable or older
// than a week (by the file or by its Probed stamp).
func (cc CapsCache) Load(model string) (Caps, bool) {
	p, ok := cc.path(model)
	if !ok {
		return Caps{}, false
	}
	st, err := os.Stat(p)
	if err != nil || time.Since(st.ModTime()) > capsMaxAge {
		return Caps{}, false
	}
	b, err := os.ReadFile(p)
	if err != nil {
		return Caps{}, false
	}
	var c cachedCaps
	if json.Unmarshal(b, &c) != nil || c.MeterSchema != 2 || c.Probed.IsZero() || time.Since(c.Probed) > capsMaxAge || time.Until(c.Probed) > 10*time.Minute {
		return Caps{}, false
	}
	addFT891Menus(&c.Caps)
	return c.Caps, true
}

// Store writes caps for model, mode 0644, replacing any earlier file.
func (cc CapsCache) Store(model string, c Caps) error {
	p, ok := cc.path(model)
	if !ok {
		return fmt.Errorf("rig: bad model %q for the caps cache", model)
	}
	if err := os.MkdirAll(cc.Dir, 0o755); err != nil {
		return err
	}
	b, err := json.Marshal(cachedCaps{Caps: c, MeterSchema: 2})
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(cc.Dir, ".caps-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	if _, err := tmp.Write(b); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Chmod(tmp.Name(), 0o644); err != nil {
		return err
	}
	return os.Rename(tmp.Name(), p)
}
