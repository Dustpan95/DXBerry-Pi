package rig

import (
	"context"
	"fmt"
	"net"
	"strings"
	"testing"
)

// Exercise Hamlib's packed wire reply through the real TCP client.
type catTestWriter struct{ *Client }

func (catTestWriter) State() State { return State{Connected: true} }
func (w catTestWriter) Write(ctx context.Context, f func(Commander) error, _ func(*State)) error {
	return f(w.Client)
}

func TestFT891Wire(t *testing.T) {
	replies := map[string]string{
		"ID;": "ID0650;", "EX0809;": "EX08091;", "EX0803-0010;EX0803;": "EX0803-0010;",
		"EX09050400;EX0905;": "EX09050400;", "EX1801;": "EX18010110;",
		"EX1601005;EX1601;": "EX1601080;", "PA0;": "PA01;", "PA01;ID;": "ID0650;",
	}
	f := newFake(t, func(_ int, line string, w net.Conn) bool {
		frame := strings.TrimPrefix(line, `+\send_cmd `)
		reply, ok := replies[frame]
		if !ok {
			t.Errorf("unexpected CAT frame %q", frame)
			reply = "?;"
		}
		fmt.Fprintf(w, "send_cmd: %s\nReply: %s\x00RPRT 0\n", frame, reply)
		return true
	})
	c := fastClient(t, f.ln.Addr().String())
	waitConnected(t, c)
	caps := parseCaps(fixture(t, "1036"))
	in := &Intents{Poller: catTestWriter{c}, Caps: func() (Caps, bool) { return caps, true }}
	ctx := context.Background()
	ptr := func(s string) *string { return &s }
	for _, tc := range []struct {
		id      string
		value   *string
		reading string
		ok      bool
	}{
		{"0809", nil, "1", true}, {"0803", ptr("-10"), "-10", true}, {"0905", ptr("400"), "400", true},
		{"1801", nil, "0110", true}, {"1801", ptr("110"), "", false}, {"0803", ptr("-11"), "", false},
		{"1601", ptr("5"), "80", false}, {"0809", ptr("1;TX1;"), "", false}, {"1701", ptr("0"), "", false},
	} {
		got := in.ControlValue(ctx, "menu/"+tc.id, tc.value)
		if got.OK != tc.ok || got.Reading != tc.reading {
			t.Errorf("%s: %+v", tc.id, got)
		}
	}
	for _, tc := range []struct {
		op, p string
		w, ok bool
	}{
		{"PA", "0", false, true}, {"PA", "01", true, true}, {"TX", "1", true, false}, {"RM", "00", false, false},
		{"ID", "", true, false}, {"EX", "17010", true, false}, {"KY", "1", true, false}, {"FA", "0000;TX1;", true, false},
	} {
		if got := in.NativeCAT(ctx, tc.op, tc.p, tc.w); got.OK != tc.ok {
			t.Errorf("%+v: %+v", tc, got)
		}
	}
	if len(caps.NativeCAT) != 89 || len(ft891Menus) != 159 {
		t.Fatal("incomplete FT-891 catalogue")
	}
	caps = parseCaps(fixture(t, "3073"))
	if caps.Controls["menu/0809"] != nil || in.NativeCAT(ctx, "ID", "", false).OK {
		t.Fatal("other radio received FT-891 controls")
	}
}

func TestPanelActionRefusesUnknownInputBeforeWriting(t *testing.T) {
	h := newIxHarness(parseCaps(fixture(t, "1036")))
	for _, pair := range [][2]string{{"TX", "1"}, {"reset", "3"}, {"EK", "1"}, {"EU", "000"}, {"ED", "101"}, {"ED", "0+1"}} {
		if got := h.in.PanelAction(context.Background(), pair[0], pair[1]); got.OK || h.rig.has("send_cmd ID;") {
			t.Fatalf("invalid panel action reached radio: %v", pair)
		}
	}
}
