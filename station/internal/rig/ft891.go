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
