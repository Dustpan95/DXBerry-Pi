package rig

import (
	"context"
	"fmt"
	"math"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

// Control describes one driver-advertised value. The id includes its command family
// because a radio may have both a noise reduction switch and a noise reduction level.
type Control struct {
	Family, Name, Label string
	Read, Write         bool
	Min, Max            *float64
	Integer             bool
	Step                int `json:",omitempty"`
	Options             []ControlOption
}
type ControlOption struct{ Value, Label string }

var limitsPattern = regexp.MustCompile(`^(-?[0-9]+(?:\.[0-9]+)?)\.\.(-?[0-9]+(?:\.[0-9]+)?)/([0-9.]+)$`)
var optionPattern = regexp.MustCompile(`(-?[0-9]+)=(?:"([^"]+)"|([^ ]+))`)

// Standard single-value commands which Hamlib describes with "Can get/set" flags.
var scalarCommands = map[string]string{
	"RIT": "rit", "XIT": "xit", "Tuning Step": "ts", "Repeater Duplex": "rptr_shift",
	"Repeater Offset": "rptr_offs", "CTCSS": "ctcss_tone", "DCS": "dcs_code",
	"CTCSS Squelch": "ctcss_sql", "DCS Squelch": "dcs_sql", "Mem": "mem", "Bank": "bank", "Split Freq": "split_freq",
}

var switchOptions = []ControlOption{{"0", "Off"}, {"1", "On"}}

func bounds(c *Control, raw string) {
	m := limitsPattern.FindStringSubmatch(raw)
	if m == nil {
		return
	}
	lo, _ := strconv.ParseFloat(m[1], 64)
	hi, _ := strconv.ParseFloat(m[2], 64)
	c.Integer = !strings.ContainsAny(m[1]+m[2]+m[3], ".")
	if lo < hi {
		c.Min, c.Max = &lo, &hi
	}
}

func optionValues(raw string) []ControlOption {
	var opts []ControlOption
	for _, m := range optionPattern.FindAllStringSubmatch(raw, -1) {
		opts = append(opts, ControlOption{m[1], m[2] + m[3]})
	}
	return opts
}

func catalog(lines []string) map[string]*Control {
	out := map[string]*Control{}
	entry := func(family, name string) *Control {
		id := family + "/" + name
		if out[id] == nil {
			out[id] = &Control{Family: family, Name: name, Label: name}
		}
		return out[id]
	}
	families := map[string]string{"level": "level", "functions": "func", "parameters": "parm", "levels": "level"}
	choices := map[string][]ControlOption{}
	tones := map[string][]ControlOption{}
	var extra, model string
	var item *Control
	for _, line := range lines {
		if strings.HasPrefix(line, "\t") && extra != "" {
			if !strings.HasPrefix(line, "\t\t") {
				name := strings.TrimSpace(line)
				item = nil
				if nameRe.MatchString(name) {
					item = entry(extra, name)
					item.Read, item.Write = true, true
				}
			} else if item != nil {
				key, val, _ := strings.Cut(strings.TrimSpace(line), ": ")
				switch key {
				case "Label":
					item.Label = val
				case "Range":
					bounds(item, val)
				case "Values":
					item.Options = optionValues(val)
				case "Type":
					switch val {
					case "CHECKBUTTON":
						item.Options = switchOptions
					case "INT":
						item.Integer = true
					case "NUMERIC", "COMBO":
					default:
						item.Write = false
					}
				}
			}
			continue
		}
		extra = ""
		item = nil
		key, val, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		val = strings.TrimSpace(val)
		for _, access := range []string{"get", "set"} {
			if label, ok := strings.CutPrefix(key, "Can "+access+" "); ok && val == "Y" {
				if cmd := scalarCommands[label]; cmd != "" {
					c := entry("command", cmd)
					c.Label = label
					c.Integer = true
					if access == "get" {
						c.Read = true
					} else {
						c.Write = true
					}
					if cmd == "rptr_shift" {
						c.Options = []ControlOption{{"None", "Simplex"}, {"+", "Plus"}, {"-", "Minus"}}
					}
				}
			}
		}
		switch key {
		case "Model name":
			model = val
		case "Spectrum modes":
			choices["SPECTRUM_MODE"] = optionValues(val)
		case "Spectrum averaging modes":
			choices["SPECTRUM_AVG"] = optionValues(val)
		case "Spectrum spans":
			for _, hz := range strings.Fields(val) {
				if n, err := strconv.Atoi(hz); err == nil && n > 0 {
					choices["SPECTRUM_SPAN"] = append(choices["SPECTRUM_SPAN"], ControlOption{hz, fmt.Sprintf("%g kHz", float64(n)/1000)})
				}
			}
		case "Preamp", "Attenuator":
			n := "PREAMP"
			if key == "Attenuator" {
				n = "ATT"
			}
			opts := []ControlOption{{"0", "Off"}}
			for _, db := range strings.Fields(val) {
				v := strings.TrimSuffix(db, "dB")
				if num, e := strconv.Atoi(v); e == nil && num != 0 {
					label := v + " dB"
					if model == "IC-7300" && n == "PREAMP" {
						label = "Preamp " + v
					}
					opts = append(opts, ControlOption{v, label})
				}
			}
			if len(opts) > 1 {
				choices[n] = opts
			}
		case "CTCSS", "DCS":
			for _, token := range strings.Fields(val) {
				v, err := strconv.ParseFloat(token, 64)
				if err != nil || v <= 0 {
					break
				}
				label := token
				if key == "CTCSS" {
					v = math.Round(v * 10)
					label += " Hz"
				}
				tones[key] = append(tones[key], ControlOption{strconv.Itoa(int(v)), label})
			}
		case "AGC levels":
			choices["AGC"] = optionValues(val)
		}
		prefix, group, _ := strings.Cut(key, " ")
		family := families[group]
		if family == "" {
			continue
		}
		if prefix == "Extra" {
			extra = family
			continue
		}
		if prefix != "Get" && prefix != "Set" {
			continue
		}
		for _, token := range strings.Fields(val) {
			n, raw, _ := strings.Cut(token, "(")
			if !nameRe.MatchString(n) || n == "None" {
				continue
			}
			c := entry(family, n)
			if prefix == "Get" {
				c.Read = true
			} else {
				c.Write = true
			}
			raw = strings.TrimSuffix(raw, ")")
			bounds(c, raw)
			if family == "func" {
				c.Options = switchOptions
			}
			if family == "parm" && strings.Contains(raw, ",") {
				c.Options = nil
				for _, v := range strings.Split(raw, ",") {
					if nameRe.MatchString(v) && v != "BANDUNUSED" {
						c.Options = append(c.Options, ControlOption{v, v})
					}
				}
			}
		}
	}
	for k, opts := range choices {
		if c := out["level/"+k]; c != nil && len(opts) > 0 {
			c.Options = opts
		}
	}
	for _, key := range []string{"CTCSS", "DCS"} {
		names := []string{"ctcss_tone", "ctcss_sql"}
		if key == "DCS" {
			names = []string{"dcs_code", "dcs_sql"}
		}
		for _, name := range names {
			if c := out["command/"+name]; c != nil && len(tones[key]) > 0 {
				c.Options = append([]ControlOption{{"0", "Off"}}, tones[key]...)
			}
		}
	}
	// Tuning has its own transmitter ownership, timeout and SWR handling.
	if c := out["func/TUNER"]; c != nil {
		c.Write = false
	}
	return out
}

func (c Control) accepts(value string) bool {
	if len(c.Options) > 0 {
		return slices.ContainsFunc(c.Options, func(o ControlOption) bool { return o.Value == value })
	}
	v, err := strconv.ParseFloat(value, 64)
	return err == nil && !math.IsNaN(v) && !math.IsInf(v, 0) && (!c.Integer || v == math.Trunc(v)) &&
		(c.Min == nil || v >= *c.Min) && (c.Max == nil || v <= *c.Max)
}

// ControlValue reads or sets one named value using the radio's existing serialized connection.
func (in *Intents) ControlValue(ctx context.Context, id string, value *string) Result {
	_, caps, bad := in.check("control")
	if bad != nil {
		return *bad
	}
	c := caps.Controls[id]
	if c == nil || caps.ModelName == "Dummy" {
		return in.refuse("control", "Unknown radio control", "Refresh the VFO page")
	}
	if value == nil && !c.Read || value != nil && (!c.Write || !c.accepts(*value)) {
		return in.refuse("control", "Unsupported operation or value for "+c.Label, "Choose a value supported by this radio")
	}
	if c.Family == "menu" {
		if caps.ModelName != "FT-891" {
			return in.refuse("menu", "Radio model changed", "Refresh the VFO page")
		}
		return in.menuValue(ctx, c.Name, value)
	}
	var reading string
	written := false
	err := in.Poller.Write(ctx, func(link Commander) error {
		cmd := c.Family
		args := []string{c.Name}
		if cmd == "command" {
			cmd = c.Name
			args = nil
		}
		if value != nil {
			setting := *value
			if len(c.Options) == 0 {
				v, _ := strconv.ParseFloat(setting, 64)
				setting = strconv.FormatFloat(v, 'f', -1, 64)
			}
			if _, err := link.Do(ctx, "set_"+cmd, append(args, setting)...); err != nil {
				return err
			}
			written = true
		}
		if c.Read {
			reply, err := link.Do(ctx, "get_"+cmd, args...)
			if err != nil {
				return err
			}
			if len(reply.Lines) == 0 {
				return fmt.Errorf("empty radio reply")
			}
			reading = strings.TrimSpace(reply.Lines[len(reply.Lines)-1])
			if _, v, ok := strings.Cut(reading, ": "); ok {
				reading = v
			}
			if reading == "" {
				return fmt.Errorf("empty radio value")
			}
		}
		return nil
	}, nil)
	if err != nil {
		reason := rigFailure(err)
		if written {
			reason = "Setting accepted, readback unavailable: " + reason
		}
		return in.refuse("control", reason, "Check the radio and refresh the reading")
	}
	return Result{OK: true, Reading: reading}
}
