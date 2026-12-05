package rig

import (
	"context"
	"fmt"
	"strings"
)

// CATCommand describes the parameter bytes for each operation. A negative length
// means Yaesu supplies no such operation. Page is the one-based PDF page number.
type CATCommand struct {
	Label                               string
	ReadBytes, WriteMin, WriteMax, Page int
	Route                               string
}

var ft891Commands = map[string]CATCommand{
	"AB": {"VFO-A TO VFO-B", -1, 0, 0, 5, ""},
	"AC": {"ANTENNA TUNER CONTROL", 0, 3, 3, 5, "tuner"},
	"AG": {"AF GAIN", 1, 4, 4, 5, ""},
	"AI": {"AUTO INFORMATION", 0, 1, 1, 5, ""},
	"AM": {"VFO-A TO MEMORY CHANNEL", -1, 0, 0, 5, ""},
	"BA": {"VFO-B TO VFO-A", -1, 0, 0, 5, ""},
	"BC": {"AUTO NOTCH", 1, 2, 2, 5, ""},
	"BD": {"BAND DOWN", -1, 1, 1, 5, ""},
	"BI": {"BREAK-IN", 0, 1, 1, 6, ""},
	"BP": {"MANUAL NOTCH", 2, 5, 5, 6, ""},
	"BS": {"BAND SELECT", -1, 2, 2, 6, ""},
	"BU": {"BAND UP", -1, 1, 1, 6, ""},
	"BY": {"BUSY", 0, -1, -1, 6, ""},
	"CF": {"CLAR", 1, 3, 3, 6, ""},
	"CH": {"CHANNEL UP/DOWN", -1, 1, 1, 6, ""},
	"CN": {"CTCSS/DCS NUMBER", 2, 5, 5, 6, ""},
	"CO": {"CONTOUR", 2, 6, 6, 7, ""},
	"CS": {"CW SPOT", 0, 1, 1, 7, ""},
	"CT": {"CTCSS", 1, 2, 2, 7, ""},
	"DA": {"DIMMER", 0, 8, 8, 7, ""},
	"DN": {"DOWN", -1, 0, 0, 8, ""},
	"ED": {"ENCODER DOWN", -1, 3, 3, 8, "console"},
	"EK": {"ENT KEY", -1, 0, 0, 8, "console"},
	"EU": {"ENCODER UP", -1, 3, 3, 8, "console"},
	"EX": {"MENU", 4, 5, 9, 8, "menu"},
	"FA": {"FREQUENCY VFO-A", 0, 9, 9, 10, ""},
	"FB": {"FREQUENCY VFO-B", 0, 9, 9, 10, ""},
	"FS": {"FAST STEP", 0, 1, 1, 11, ""},
	"GT": {"AGC FUNCTION", 1, 2, 2, 11, ""},
	"ID": {"IDENTIFICATION", 0, -1, -1, 11, ""},
	"IF": {"INFORMATION", 0, -1, -1, 11, ""},
	"IS": {"IF-SHIFT", 1, 7, 7, 11, ""},
	"KM": {"KEYER MEMORY", 1, 2, 51, 11, ""},
	"KP": {"KEY PITCH", 0, 2, 2, 11, ""},
	"KR": {"KEYER", 0, 1, 1, 12, ""},
	"KS": {"KEY SPEED", 0, 3, 3, 12, ""},
	"KY": {"CW KEYING", -1, 1, 1, 12, "console"},
	"LK": {"LOCK", 0, 1, 1, 12, ""},
	"LM": {"LOAD MESSAGE", 1, 2, 2, 12, ""},
	"MA": {"MEMORY CHANNEL TO VFO-A", -1, 0, 0, 12, ""},
	"MC": {"MEMORY CHANNEL", 0, 3, 3, 12, ""},
	"MD": {"MODE", 1, 2, 2, 12, ""},
	"MG": {"MIC GAIN", 0, 3, 3, 13, ""},
	"ML": {"MONITOR LEVEL", 1, 4, 4, 13, ""},
	"MR": {"MEMORY READ", 3, -1, -1, 13, ""},
	"MS": {"METER SW", 0, 1, 1, 13, ""},
	"MT": {"MEMORY WRITE & TAG", 3, 26, 38, 13, ""},
	"MW": {"MEMORY WRITE", -1, 25, 25, 14, ""},
	"MX": {"MOX SET", 0, 1, 1, 14, "PTT"},
	"NA": {"NARROW", 1, 2, 2, 14, ""},
	"NB": {"NOISE BLANKER", 1, 2, 2, 14, ""},
	"NL": {"NOISE BLANKER LEVEL", 1, 4, 4, 14, ""},
	"NR": {"NOISE REDUCTION", 1, 2, 2, 14, ""},
	"OI": {"OPPOSITE BAND INFORMATION", 0, -1, -1, 15, ""},
	"OS": {"OFFSET (Repeater Shift)", 1, 2, 2, 15, ""},
	"PA": {"PRE-AMP (IPO)", 1, 2, 2, 15, ""},
	"PB": {"PLAY BACK", 1, 2, 2, 15, "console"},
	"PC": {"POWER CONTROL", 0, 3, 3, 15, ""},
	"PL": {"SPEECH PROCESSOR LEVEL", 0, 3, 3, 15, ""},
	"PR": {"SPEECH PROCESSOR", 1, 2, 2, 15, ""},
	"PS": {"POWER SWITCH", 0, 1, 1, 16, "power"},
	"QI": {"QMB STORE", -1, 0, 0, 16, ""},
	"QR": {"QMB RECALL", -1, 0, 0, 16, ""},
	"QS": {"QUICK SPLIT", -1, 0, 0, 16, ""},
	"RA": {"RF ATTENUATOR", 1, 2, 2, 16, ""},
	"RC": {"CLAR CLEAR", -1, 0, 0, 16, ""},
	"RD": {"CLAR DOWN", -1, 4, 4, 16, ""},
	"RG": {"RF GAIN", 1, 4, 4, 16, ""},
	"RI": {"RADIO INFORMATION", 1, -1, -1, 17, ""},
	"RL": {"NOISE REDUCTION LEVEL", 1, 3, 3, 17, ""},
	"RM": {"READ METER", 1, -1, -1, 17, ""},
	"RS": {"RADIO STATUS", 0, -1, -1, 17, ""},
	"RU": {"CLAR UP", -1, 4, 4, 17, ""},
	"SC": {"SCAN", 0, 1, 1, 17, ""},
	"SD": {"SEMI BREAK-IN DELAY TIME", 0, 4, 4, 17, ""},
	"SH": {"WIDTH", 1, 4, 4, 17, ""},
	"SM": {"S METER", 1, -1, -1, 18, ""},
	"SQ": {"SQUELCH LEVEL", 1, 4, 4, 18, ""},
	"ST": {"SPLIT", 0, 1, 1, 18, ""},
	"SV": {"SWAP VFO", -1, 0, 0, 18, ""},
	"TS": {"TXW", 0, 1, 1, 18, ""},
	"TX": {"TX SET", 0, 1, 1, 19, "PTT"},
	"UL": {"UNLOCK", 0, -1, -1, 19, ""},
	"UP": {"UP", -1, 0, 0, 19, ""},
	"VD": {"VOX DELAY TIME", 0, 4, 4, 19, ""},
	"VG": {"VOX GAIN", 0, 3, 3, 19, ""},
	"VM": {"[V/M] KEY FUNCTION", -1, 0, 0, 19, ""},
	"VX": {"VOX", 0, 1, 1, 19, ""},
	"ZI": {"ZERO IN", -1, 0, 0, 19, ""},
}

// NativeCAT uses the existing poller so rigctld retains exclusive access to the UART.
func (in *Intents) NativeCAT(ctx context.Context, op, params string, write bool) Result {
	_, caps, bad := in.check("cat")
	if bad != nil {
		return *bad
	}
	spec, ok := ft891Commands[op]
	if caps.ModelName != "FT-891" || !ok || caps.NativeCAT == nil {
		return in.refuse("cat", "Native command unavailable", "Check the radio model")
	}
	if write && spec.Route != "" || op == "EX" {
		return in.refuse("cat", "Use the dedicated "+spec.Route+" control", "Open the radio desk")
	}
	n := len(params)
	if (!write && n != spec.ReadBytes) || (write && (spec.WriteMin < 0 || n < spec.WriteMin || n > spec.WriteMax)) {
		return in.refuse("cat", "Parameter length is invalid", "Check the command reference")
	}
	// rigctld accepts escape sequences as well as literal bytes. Restrict the
	// packet alphabet so a parameter cannot encode a second CAT or Hamlib command.
	for _, ch := range params {
		if !(ch >= '0' && ch <= '9' || ch >= 'A' && ch <= 'Z' || ch >= 'a' && ch <= 'z' || ch == '+' || ch == '-' || write && (op == "KM" || op == "MT") && strings.ContainsRune(" ./,?!:_@", ch)) {
			return in.refuse("cat", "Invalid parameter character", "Use the CAT reference or the Hamlib console for literal message text")
		}
	}
	frame := op + params + ";"
	var answer string
	err := in.Poller.Write(ctx, func(link Commander) error {
		if !write {
			data, err := catReply(ctx, link, frame, op)
			if err == nil {
				answer = op + data + ";"
			}
			return err
		}
		id, err := catReply(ctx, link, "ID;", "ID")
		if err != nil || id != "0650" {
			return fmt.Errorf("FT-891 identity unconfirmed")
		}
		// Most Yaesu writes have no acknowledgement. Request the identity as a
		// delimiter and report only that the frame was sent, never that it took effect.
		id, err = catReply(ctx, link, frame+"ID;", "ID")
		if err != nil || id != "0650" {
			return fmt.Errorf("write completion unknown")
		}
		return nil
	}, nil)
	if err != nil {
		return in.refuse("cat", "CAT operation unconfirmed", "Read the radio before retrying")
	}
	return Result{OK: true, Reading: answer}
}
