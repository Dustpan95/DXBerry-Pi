// Operator-facing names and values. Only controls advertised by the connected radio are shown.
"use strict";
(() => {
  const groups = ["", "Automatic gain control", "Display", "Voice memories", "CW keyer",
    "Station preferences", "AM", "CW", "Digital modes", "FM and repeaters", "RTTY",
    "SSB", "Receiver filters", "Band scope", "Tuning", "Microphone equalizer",
    "Transmitter", "Maintenance", "Firmware"];
  const menus = [
    "",
    "Fast AGC delay|Medium AGC delay|Slow AGC delay",
    "LCD contrast|Button backlight brightness|LCD brightness|Transmit and busy indicator brightness|Meter peak hold time|CW tuning indicator|Pop-up menu position",
    "Voice memory receive output level|Voice memory transmit output level",
    "Paddle keyer type|Paddle dot and dash orientation|CW dash-to-dot ratio|Beacon repeat interval (0 turns it off)|Contest number character style|Contest serial number|CW memory 1 entry method|CW memory 2 entry method|CW memory 3 entry method|CW memory 4 entry method|CW memory 5 entry method",
    "Noise blanker pulse width|Noise blanker rejection|Noise blanker level|Key beep volume|RF gain / squelch knob assignment|Radio connection speed|Radio connection timeout|Serial RTS flow control|Memory channel groups|FM settings menu|Recording settings menu|ATAS antenna settings menu|Quick split frequency offset|Transmit time limit (0 turns it off)|Microphone scanning|Microphone scan resume method|Reference oscillator adjustment|Clarifier assignment|Automatic power off|Cooling fan mode",
    "AM low-cut frequency|AM low-cut slope|AM high-cut frequency|AM high-cut slope|AM microphone input|AM receive audio output level|AM push-to-talk input",
    "CW low-cut frequency|CW low-cut slope|CW high-cut frequency|CW high-cut slope|CW receive audio output level|Automatic CW mode|CW sideband|CW break-in type|CW break-in delay|CW keying rise time|CW dial frequency display|Computer CW keying input|Full break-in delay",
    "Digital modulation type|PSK audio tone|Digital dial display offset|Digital carrier shift|Digital low-cut frequency|Digital low-cut slope|Digital high-cut frequency|Digital high-cut slope|Digital audio input|Digital push-to-talk input|Digital receive audio output level|Digital sideband",
    "FM microphone input|FM receive audio output level|Packet push-to-talk input|10 m repeater offset|6 m repeater offset|DCS transmit and receive polarity",
    "RTTY low-cut frequency|RTTY low-cut slope|RTTY high-cut frequency|RTTY high-cut slope|RTTY shift input|RTTY receive polarity|RTTY transmit polarity|RTTY receive audio output level|RTTY shift frequency|RTTY mark frequency|RTTY sideband",
    "SSB low-cut frequency|SSB low-cut slope|SSB high-cut frequency|SSB high-cut slope|SSB microphone input|SSB receive audio output level|SSB sideband|SSB push-to-talk input|SSB transmit passband",
    "Audio peak filter width|Contour filter level|Contour filter width|IF notch filter width",
    "Band scope refresh interval|Band scope frequency span",
    "Fast tuning step|SSB tuning step|AM tuning step|FM tuning step|Main dial step|AM channel step|FM channel step",
    Array.from({length:18}, (_, i) => (i < 9 ? "Microphone EQ" : "Speech processor EQ") + " band " +
      (Math.floor(i % 9 / 3) + 1) + " " + ["frequency","gain","bandwidth"][i % 3]).join("|"),
    "HF SSB transmit power|HF AM transmit power|HF transmit power (other modes)|6 m SSB transmit power|6 m AM transmit power|6 m transmit power (other modes)|SSB microphone gain|AM microphone gain|FM microphone gain|Digital microphone gain|SSB data input gain|AM data input gain|FM data input gain|Digital data input gain|Antenna tuner selection|Voice-operated transmit input|Voice-operated transmit gain|Voice-operated transmit delay|Anti-VOX gain|Digital VOX gain|Digital VOX delay|Digital anti-VOX gain|Emergency frequency",
    "Reset radio settings",
    "Main firmware version|Signal processor firmware version|Display firmware version"
  ].map(row => row.split("|"));
  const labels = {
    PREAMP:"RF preamplifier", ATT:"RF attenuator", RF:"RF gain", AF:"Speaker volume (AF gain)",
    AGC:"Automatic gain control", RFPOWER:"RF output power", MICGAIN:"Microphone gain", SQL:"Squelch",
    NB:"Noise blanker", NB2:"Second noise blanker", NR:"Noise reduction", IF:"IF shift",
    CWPITCH:"CW sidetone pitch", KEYSPD:"CW keyer speed", COMP:"Speech compressor",
    RIT:"Receive incremental tuning", XIT:"Transmit incremental tuning", MON:"Transmit audio monitor",
    ANF:"Automatic notch filter", APF:"Audio peak filter", MN:"Manual notch filter", NOTCHF:"Notch frequency",
    NOTCHF_RAW:"Notch position", TONE:"Repeater tone encoder", TSQL:"Tone squelch", VOX:"Voice-operated transmit",
    FBKIN:"Full CW break-in", SBKIN:"Semi CW break-in", LOCK:"Tuning dial lock", BC:"Beat cancel",
    BC2:"Second beat cancel", TUNER:"Antenna tuner", TRANSCEIVE:"Automatic radio updates",
    SCOPE:"Band scope", OVF_STATUS:"Receiver overload", KEYERTYPE:"CW key type", BANDSELECT:"Operating band",
    ANTIVOX:"Anti-VOX gain", VOXGAIN:"Voice-operated transmit gain", VOXDELAY:"Voice-operated transmit delay",
    SWR:"Standing wave ratio (SWR)", ALC:"Automatic level control (ALC)", ID_METER:"Final amplifier current",
    VD_METER:"Supply voltage", RFPOWER_METER_WATTS:"Measured output power", RFPOWER_METER:"Relative output power",
    COMP_METER:"Compression meter", RAWSTR:"Signal meter position", STRENGTH:"Signal strength",
    MONITOR_GAIN:"Transmit monitor volume", BKINDL:"CW break-in delay", BKIN_DLYMS:"CW break-in time",
    PBT_IN:"Inner passband tuning", PBT_OUT:"Outer passband tuning", BAND_SELECT:"Band selection",
    USB_AF:"USB audio output level", USB_AF_INPUT:"USB audio input level", SLOPE_LOW:"Low-cut frequency",
    SLOPE_HIGH:"High-cut frequency", AGC_TIME:"Automatic gain control time", ANN:"Voice announcement",
    AFIF:"Audio / IF output", METER:"Front panel meter", BEEP:"Key beep", APO:"Automatic power off",
    BAT:"Battery level", BAL:"Audio balance", TIME:"Radio clock", SCREENSAVER:"Screen saver",
    BACKLIGHT:"Display backlight", KEYLIGHT:"Key backlight", SEND_MORSE:"CW message playback", SEND_VOICE_MEM:"Voice memory playback",
    SPECTRUM:"Spectrum display",SPECTRUM_HOLD:"Freeze spectrum display",SPECTRUM_REF:"Spectrum reference level",
    SPECTRUM_EDGE_LOW:"Spectrum lower edge",SPECTRUM_EDGE_HIGH:"Spectrum upper edge",SPECTRUM_SPEED:"Spectrum refresh speed",
    SPECTRUM_MODE:"Spectrum display mode",SPECTRUM_AVG:"Spectrum averaging",SPECTRUM_SPAN:"Spectrum span",
    TEMP_METER:"Radio temperature", APF_FREQ:"Audio peak filter frequency", APF_WIDTH:"Audio peak filter width",
    rit:"Receive tuning offset", xit:"Transmit tuning offset", rptr_shift:"Repeater shift direction",
    rptr_offs:"Repeater offset", ctcss_tone:"Repeater tone frequency", ctcss_sql:"Tone squelch frequency",
    dcs_code:"Digital coded squelch code", dcs_sql:"Digital receive squelch code", bank:"Memory bank",
    ts:"Tuning step", mem:"Memory channel", split_freq:"Split transmit frequency"
  };
  const choices = {
    CENTER:"Centered on VFO", FIXED:"Fixed edges", CENTER_SCROLL:"Scrolling center", FIXED_SCROLL:"Scrolling edges",
    MIC:"Front microphone", REAR:"Rear DATA jack", DAKY:"Rear DATA jack (PTT pin)", RTS:"USB serial RTS",
    DTR:"USB serial DTR", NOR:"Normal", REV:"Reversed", RX:"Receive", TX:"Transmit", TRX:"Receive and transmit",
    DISABLE:"Off", ENABLE:"On", OFF:"Off", ON:"On", AUTO:"Automatic", USB:"Upper sideband", LSB:"Lower sideband",
    RF:"RF gain", SQL:"Squelch", "50M":"6 m only", BANDRGEN:"General coverage", BANDMW:"Medium wave",
    "Tn-Rn":"Transmit normal / receive normal", "Tn-Riv":"Transmit normal / receive inverted",
    "Tiv-Rn":"Transmit inverted / receive normal", "Tiv-Riv":"Transmit inverted / receive inverted",
    "ELEKEY-A":"Iambic A", "ELEKEY-B":"Iambic B", "ELEKEY-Y":"Yambic", ACS:"Automatic character spacing",
    DATA:"Data input", MESSAGE:"Record with paddle", TEXT:"Enter as text", FREQ:"Carrier frequency",
    PITCH:"Pitch offset", OTHERS:"Other digital modes"
  };
  function choice(label) {
    if (choices[label]) return choices[label];
    const band = /^BAND(\d+)(M|CM)$/.exec(label);
    if (band) return band[1] + " " + band[2].toLowerCase();
    return /^[A-Z]{3,}$/.test(label) && !["RTTY","ATAS","DCS","PSK","SSB","VOX"].includes(label)
      ? label.charAt(0) + label.slice(1).toLowerCase() : label;
  }
  function setting(id, c) {
    const menu = c.Family === "menu";
    const group = Number(c.Name.slice(0,2)), row = Number(c.Name.slice(2))-1;
    const label = menu ? menus[group]?.[row] : labels[c.Name];
    const unitMap = {IF:"Hz",CWPITCH:"Hz",KEYSPD:"WPM",NOTCHF:"Hz",rit:"Hz",xit:"Hz",ts:"Hz",
      rptr_offs:"Hz",split_freq:"MHz",ctcss_sql:"Hz",ctcss_tone:"Hz",RFPOWER_METER_WATTS:"W",
      BKIN_DLYMS:"ms",VOXDELAY:"s",BKINDL:"dots",VD_METER:"V",ID_METER:"A",TEMP_METER:"°C",COMP_METER:"dB",STRENGTH:"dB relative to S9",AGC_TIME:"s",APF_FREQ:"Hz",CONTOUR_FREQ:"Hz",SLOPE_LOW:"Hz",SLOPE_HIGH:"Hz"};
    let unit = unitMap[c.Name] || "", scale = 1;
    if (menu) {
      unit = /\(ms\)/.test(c.Label) ? "ms" : /\(Hz\)/.test(c.Label) ? "Hz" : /\(kHz\)/.test(c.Label) ? "kHz" :
        /\(minutes/.test(c.Label) ? "min" : /\(seconds/.test(c.Label) ? "s" : / PWR$/.test(c.Label) ? "W" : "";
      if (c.Name === "0403") scale = 0.1;
    } else if (c.Name === "split_freq") scale = 0.000001;
    else if (["ctcss_sql","ctcss_tone","VOXDELAY","BKINDL"].includes(c.Name)) scale = 0.1;
    else if (c.Family === "level" && c.Min != null && c.Min >= 0 && c.Max === 1 && !c.Integer &&
      /^(AF|RF|SQL|MICGAIN|RFPOWER|VOXGAIN|ANTIVOX|COMP|NB|NR|USB_AF(_INPUT)?|MONITOR_GAIN|RFPOWER_METER|ALC)$/.test(c.Name)) {
      scale = 100; unit = "%";
    }
    const name = label || c.Label.replace(/_/g," ").replace(/^SPECTRUM /,"Spectrum ").replace(/\b[A-Z]{4,}\b/g,w=>w[0]+w.slice(1).toLowerCase());
    const groupName = menu ? groups[group] : {level:c.Write?"Levels":"Meters",func:"Switches",parm:"Station preferences",command:"Tuning and memory"}[c.Family];
    const named={
      AFIF:{"0":"Receiver audio","1":"Intermediate frequency"},
      AFIF_LAN:{"0":"Receiver audio","1":"Intermediate frequency"},
      AFIF_WLAN:{"0":"Receiver audio","1":"Intermediate frequency"},
      AFIF_ACC:{"0":"Receiver audio","1":"Intermediate frequency"},
      METER:{"1":"Standing wave ratio","2":"Compression","4":"Automatic level control","8":"Final amplifier current",
        "16":"Signal level","32":"Output power","64":"Final amplifier voltage","128":"Final amplifier temperature"}
    };
    let options=c.Options?.map(o=>[o.Value,choice(o.Label)]);
    if (!options?.length && named[c.Name]) options=Object.entries(named[c.Name]);
    if (!options?.length && c.Integer && c.Min===0 && c.Max===1) options=[["0","Off"],["1","On"]];
    return {id, options, clock:c.Family==="parm" && c.Name==="TIME" && c.Max===86399, label:name + (!menu && c.Family==="level" && ["NB","NR","COMP"].includes(c.Name) ? " level" : ""),
      group:groupName, unit, scale, search:c.Label+" "+c.Name, c};
  }
  window.dxbRadioControls = {setting, choice};
})();
