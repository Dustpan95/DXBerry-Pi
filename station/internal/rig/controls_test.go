package rig

import (
	"context"
	"testing"
)

func TestModelSpecificControls(t *testing.T) {
	caps := parseCaps(fixture(t, "1036"))
	pre := caps.Controls["level/PREAMP"]
	if pre == nil || !pre.Read || !pre.Write || !pre.accepts("10") || pre.accepts("20") || pre.accepts("1") {
		t.Fatalf("preamp must use discrete model stages: %+v", pre)
	}
	agc := caps.Controls["level/AGC"]
	if !agc.accepts("6") || agc.accepts("4") {
		t.Fatal("AGC choices")
	}
	if !caps.Controls["level/IF"].accepts("-1200") || caps.Controls["level/IF"].accepts("-1400") {
		t.Fatal("signed range")
	}
	if !caps.Controls["level/APF_WIDTH"].accepts("2") || caps.Controls["level/APF_WIDTH"].accepts("3") {
		t.Fatal("extension choices")
	}
	if caps.Controls["func/TUNER"].Write || caps.Controls["level/SWR"].Write {
		t.Fatal("unexpected write capability")
	}
	if !caps.Controls["parm/BANDSELECT"].accepts("BAND20M") || caps.Controls["parm/BANDSELECT"].accepts("BANDUNUSED") {
		t.Fatal("band options")
	}
	h := newIxHarness(caps)
	ctx := context.Background()
	if r := h.in.Level(ctx, "PREAMP", 10); !r.OK || !h.rig.has("set_level PREAMP 10") {
		t.Fatalf("%+v", r)
	}
	if r := h.in.Level(ctx, "PREAMP", 5); r.OK {
		t.Fatal("accepted invalid dB")
	}
	val := "1"
	if r := h.in.ControlValue(ctx, "func/NB", &val); r.OK || !h.rig.has("set_func NB 1") || !h.rig.has("get_func NB") {
		t.Fatal("must report missing readback after accepted write")
	}
	if r := h.in.ControlValue(ctx, "func/TUNER", &val); r.OK || h.rig.has("set_func TUNER 1") {
		t.Fatal("must use guarded tuner action")
	}
}

func TestDeskChoicesFollowConnectedModel(t *testing.T) {
	for _, tc := range []struct {
		model, preamp string
		tone          bool
	}{{"1036", "10 dB", true}, {"2031", "12 dB", false}, {"3073", "Preamp 1", true}} {
		c := parseCaps(fixture(t, tc.model)).Controls
		if c["level/PREAMP"].Options[1].Label != tc.preamp || c["command/ctcss_tone"].accepts("693") != tc.tone {
			t.Errorf("incorrect stage or tone choices on %s", tc.model)
		}
	}
}
