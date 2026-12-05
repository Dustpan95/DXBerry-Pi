package rig

import (
	"context"
	"fmt"
	"strconv"
	"strings"
)

func addFT891Menus(c *Caps) {
	if c.ModelName != "FT-891" {
		return
	}
	c.NativeCAT = ft891Commands
	if c.Controls == nil {
		c.Controls = make(map[string]*Control)
	}
	for id, spec := range ft891Menus {
		lo, hi := float64(spec.min), float64(spec.max)
		control := &Control{Family: "menu", Name: id, Label: id[:2] + "-" + id[2:] + " " + spec.label,
			Read: id != "1701", Write: id != "1701" && !strings.HasPrefix(id, "18"),
			Integer: true, Min: &lo, Max: &hi, Step: spec.step}
		if spec.choices != "" {
			for i, label := range strings.Split(spec.choices, "|") {
				control.Options = append(control.Options, ControlOption{strconv.Itoa(spec.min + i), label})
			}
		}
		c.Controls["menu/"+id] = control
	}
}

// catReply checks the radio's own response in addition to rigctld's transport status.
func catReply(ctx context.Context, link Commander, frame, prefix string) (string, error) {
	r, err := link.Do(ctx, "send_cmd", frame)
	if err != nil {
		return "", err
	}
	for _, line := range r.Lines {
		if strings.TrimPrefix(line, "Reply: ") == "?;" {
			return "", fmt.Errorf("radio rejected CAT request")
		}
	}
	for _, line := range r.Lines {
		data := strings.TrimPrefix(line, "Reply: ")
		if strings.HasPrefix(data, prefix) && strings.HasSuffix(data, ";") && strings.Count(data, ";") == 1 {
			return strings.TrimSuffix(strings.TrimPrefix(data, prefix), ";"), nil
		}
	}
	return "", fmt.Errorf("missing matching CAT response")
}

func (in *Intents) menuValue(ctx context.Context, id string, value *string) Result {
	s, ok := ft891Menus[id]
	if !ok || id == "1701" || (value != nil && strings.HasPrefix(id, "18")) {
		return in.refuse("menu", "Unsupported menu operation", "Choose a supported radio setting")
	}
	key := "EX" + id
	query := key + ";"
	frame := query
	var want int
	if value != nil {
		n, err := strconv.Atoi(*value)
		if err != nil || n < s.min || n > s.max || (n-s.min)%s.step != 0 {
			return in.refuse("menu", "Value outside the menu range or step", "Check the menu limits")
		}
		want = n
		format := "%0*d"
		if s.min < 0 {
			format = "%+0*d"
		}
		// Yaesu setters are silent. One set followed by one query obtains readback
		// without treating silence as acceptance or replaying a write.
		frame = key + fmt.Sprintf(format, s.width, n) + ";" + query
	}
	var reading string
	err := in.Poller.Write(ctx, func(link Commander) error {
		if value != nil {
			model, err := catReply(ctx, link, "ID;", "ID")
			if err != nil || model != "0650" {
				return fmt.Errorf("FT-891 identity unconfirmed")
			}
		}
		data, err := catReply(ctx, link, frame, key)
		if err != nil {
			return err
		}
		n, err := strconv.Atoi(data)
		if err != nil || len(data) != s.width {
			return fmt.Errorf("invalid menu readback")
		}
		reading = strconv.Itoa(n)
		if strings.HasPrefix(id, "18") {
			reading = data
		}
		if value != nil && n != want {
			return fmt.Errorf("readback differs")
		}
		return nil
	}, nil)
	if err != nil {
		if value != nil {
			return Result{Reason: "Menu write unconfirmed", Fix: "Read the setting before retrying. A CAT link change can require reconnecting.", Reading: reading}
		}
		return in.refuse("menu", "Menu read failed", "Check the CAT connection and read again")
	}
	return Result{OK: true, Reading: reading}
}

// PanelAction runs an explicitly confirmed front-panel gesture with a fresh model
// and receive-state check on the same serialized connection as the gesture.
func (in *Intents) PanelAction(ctx context.Context, op, value string) Result {
	_, caps, bad := in.check("panel")
	if bad != nil {
		return *bad
	}
	if caps.ModelName != "FT-891" {
		return in.refuse("panel", "This radio has no FT-891 front panel", "Refresh the radio desk")
	}
	switch op {
	case "reset":
		if value != "0" && value != "1" && value != "2" {
			return Result{Reason: "Choose a reset scope"}
		}
		op = "EX1701"
	case "EU", "ED":
		if len(value) != 3 || (value[0] != '0' && value[0] != '8') || value[1] < '0' || value[1] > '9' || value[2] < '0' || value[2] > '9' || value[1:] == "00" {
			return Result{Reason: "Choose a knob and between 1 and 99 steps"}
		}
	case "EK":
		if value != "" {
			return Result{Reason: "Unexpected button value"}
		}
	default:
		return Result{Reason: "Unknown panel action"}
	}
	if in.Owners != nil {
		if _, held := in.Owners.Holder(in.Radio); held {
			return Result{Reason: "Release the transmitter before using front-panel actions"}
		}
	}
	err := in.Poller.Write(ctx, func(link Commander) error {
		id, err := catReply(ctx, link, "ID;", "ID")
		if err != nil || id != "0650" {
			return fmt.Errorf("radio identity unconfirmed")
		}
		tx, err := catReply(ctx, link, "TX;", "TX")
		if err != nil || tx != "0" {
			return fmt.Errorf("radio must confirm it is receiving")
		}
		// A reset may immediately restart the radio. Never replay a silent setter.
		_, err = catReply(ctx, link, op+value+";ID;", "ID")
		return err
	}, nil)
	if err != nil {
		return Result{Reason: "Front-panel action unconfirmed", Fix: "Check the radio before retrying"}
	}
	return Result{OK: true}
}
