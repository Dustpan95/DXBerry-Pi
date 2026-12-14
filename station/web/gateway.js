"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const by = id => document.getElementById(id);
  const text = (tag, value) => { const node = document.createElement(tag); node.textContent = value; return node; };
  const detectorDefaults = {busy_detect:true, busy_threshold_db:10, busy_hysteresis_db:3,
    busy_on_debounce_ms:300, busy_hang_ms:1500, busy_reseed_on_hop:false};
  const numeric = ["rx_filter_hz", ...Object.keys(detectorDefaults).filter(k => typeof detectorDefaults[k] === "number"), "bandwidth", "interval", "visit_interval", "dwell", "jitter"];
  const flags = ["busy_detect", "busy_reseed_on_hop", "answer", "posts", "beacon", "monitor", "scan", "probes"];
  const fields = ["callsign", "grid", "mode", "timezone", "start", "end", "bulletin", "announcements", ...numeric, ...flags];
  let revision, capable, pending = false;
  let detectorKeys = [], measuring = false, canMeasure = false, posting = false;
  const call = (action, config) => dxb.runJSON(["dxberry-gateway", action, radio, "--json"], config && JSON.stringify(config));
  const when = n => n ? new Date(n * 1000).toLocaleString() : "—";
  const shown = (v, unit = "") => v == null ? "—" : String(v) + unit;
  let ranges = [], runningDetector = null, liveMeter = null, freshUntil = 0, lastReport = null;
  const fixed = n => Number(n).toFixed(1);
  function distance(value, threshold) {
    const delta = value - threshold;
    return Math.abs(delta) < .05 ? "at" : fixed(Math.abs(delta)) + " dB " + (delta < 0 ? "below" : "above");
  }
  function drawTrend(reading, settings) {
    const canvas = by("meter-trend"), g = canvas.getContext("2d");
    const w = canvas.clientWidth, h = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
    if (!w || !h || !g) return;
    canvas.width = Math.round(w*ratio); canvas.height = Math.round(h*ratio);
    g.scale(ratio,ratio);
    if (!settings) return;
    const busy = settings.busy_threshold_db, clear = busy-settings.busy_hysteresis_db;
    const points = (reading?.history || []).filter(([ts,v]) => ts >= reading.ts-60 && Number.isFinite(v));
    const high = Math.max(12,busy+2,...points.map(p => p[1]+2)), low = Math.min(0,clear-1,...points.map(p => p[1]));
    const right = Math.max(30,w-80), y = value => 9+(high-value)/(high-low)*(h-18);
    function line(value, label, color, dashed) {
      g.strokeStyle = color; g.fillStyle = color; g.font = "11px system-ui";
      g.setLineDash(dashed ? [4,4] : []);
      g.beginPath(); g.moveTo(0,y(value)); g.lineTo(right,y(value)); g.stroke();
      g.fillText(label,right+4,Math.min(h-2, Math.max(10,y(value)+3)));
    }
    line(busy, "Busy "+busy+" dB", "#ffc774", false);
    if (clear !== busy && Math.abs(y(clear)-y(busy)) > 12) line(clear,"Clear "+clear+" dB","#bed1d3",true);
    g.setLineDash([]); g.strokeStyle="#69d9cd"; g.lineWidth=2; g.beginPath();
    let previous = null;
    for (const [ts,value] of points) {
      const x = right*(1-Math.min(1,Math.max(0,(reading.ts-ts)/60)));
      if (previous == null || ts-previous>2) g.moveTo(x,y(value)); else g.lineTo(x,y(value));
      previous = ts;
    }
    g.stroke();
    if (reading) {
      g.fillStyle="#69d9cd"; g.beginPath(); g.arc(right,y(reading.excess_db),3,0,2*Math.PI); g.fill();
    }
  }
  function mhz(hz) {
    return Number((hz / 1e6).toFixed(6)) + " MHz";
  }
  function dialHz(input, checkRange = true) {
    const match = /^(\d+)(?:\.(\d+))?\s*(MHz|kHz|Hz)?$/i.exec(input.trim());
    if (!match) throw new Error("Enter a frequency in MHz, kHz or Hz.");
    const [, whole, fraction = "", unit] = match;
    if (!unit && Number(whole) >= 1000) {
      const exampleUnit = Number(whole) >= 1000000 ? "Hz" : "kHz";
      const exampleHz = Number(input.trim()) * (exampleUnit === "Hz" ? 1 : 1000);
      throw new Error(`Add a unit to ${input.trim()}. For ${mhz(exampleHz)}, enter ${input.trim()} ${exampleUnit}.`);
    }
    const places = {mhz: 6, khz: 3, hz: 0}[(unit || "MHz").toLowerCase()];
    if (/[1-9]/.test(fraction.slice(places))) throw new Error("Enter a whole number of hertz.");
    const hz = Number(whole + fraction.slice(0, places).padEnd(places, "0"));
    if (!Number.isSafeInteger(hz) || hz < 1 || hz > 99999999999)
      throw new Error("The dial must be between 1 and 99,999,999,999 Hz.");
    if (checkRange && ranges.length && !ranges.some(r => r.Lo <= hz && hz <= r.Hi))
      throw new Error(`${mhz(hz)} is outside this radio's reported tuning ranges. Check the units or use the current radio dial.`);
    return hz;
  }
  function previewDial() {
    const field = by("frequency");
    let error = "", preview = "";
    if (field.value.trim()) {
      try {
        const hz = dialHz(field.value);
        preview = `${mhz(hz)} · ${hz.toLocaleString()} Hz`;
      } catch (e) { error = e.message; }
    }
    field.setCustomValidity(error);
    by("dial-preview").textContent = error || preview;
  }
  async function radioView() {
    const view = await dxb.api("GET", "/api/radio/" + radio, undefined, {timeout: 4000});
    if (view?.radio?.name !== radio) return null;
    ranges = (view.caps?.FreqRanges || []).filter(r => Number.isSafeInteger(r.Lo) && Number.isSafeInteger(r.Hi) && r.Hi > 0 && r.Hi >= r.Lo);
    previewDial();
    return view.state;
  }
  function table(id, heads, rows, empty) {
    const box = by(id);
    if (!rows.length) { box.replaceChildren(text("p", empty)); return; }
    const t = document.createElement("table"), h = t.createTHead().insertRow(), body = t.createTBody();
    for (const name of heads) h.append(text("th", name));
    for (const cells of rows) { const row = body.insertRow(); for (const v of cells) { const cell = row.insertCell(); if (v instanceof Node) cell.append(v); else cell.textContent=v; } }
    box.replaceChildren(t);
  }
  function metrics(id, items) {
    by(id).replaceChildren(...items.map(([label, value]) => {
      const item = document.createElement("div");
      item.append(text("dt", label), text("dd", value));
      return item;
    }));
  }
  function channel(r) {
    const v = r.live, d = v.detector, e = v.detector_edge;
    const now = r.reported_at || Date.now()/1000, age = now-v.updated;
    const fresh = r.owner === "mercurygw" && age >= -1 && age < 10 &&
      v.state !== "No current modem report" && d;
    const m = v.meter;
    runningDetector = fresh && d.busy_detect ? d : null;
    const measuringRX = runningDetector && v.keyed === false && !v.peer && !v.pending &&
      ["Listening","Monitoring","Discovery visit"].includes(v.state);
    liveMeter = measuringRX && Number.isFinite(m?.excess_db) && now-m.ts >= -1 && now-m.ts < 7 ? m : null;
    freshUntil = performance.now()+Math.max(0, (10-age)*1000);
    let status;
    if (!fresh) status = "No current modem report";
    else if (!d.busy_detect) status = "Detection off";
    else if (!measuringRX) status = "Paused during radio activity";
    else if (v.busy != null) status = v.busy ? "Busy" : "Clear";
    else if (liveMeter) status = m.excess_db >= d.busy_threshold_db ? "Above busy threshold" : "Below busy threshold";
    else status = m?.reason || "Waiting for receive spectrum";
    by("channel-state").textContent = status;
    by("meter-value").textContent = liveMeter ? fixed(m.excess_db) : "—";
    by("meter-margin").textContent = liveMeter ?
      `${distance(m.excess_db,d.busy_threshold_db)} the active ${d.busy_threshold_db} dB busy threshold` :
      (measuringRX ? (m?.reason || "No fresh receive spectrum from Mercury.") : status);
    metrics("meter-levels", liveMeter ? [["Peak band",fixed(m.peak_db)+" dB at "+m.peak_hz+" Hz"],
      [m.anchored ? "Tracked floor estimate" : "Quiet-band floor estimate",fixed(m.floor_db)+" dB"],["Sample time",new Date(m.ts*1000).toLocaleTimeString()]] : []);
    drawTrend(liveMeter,runningDetector);
    previewThreshold();
    by("detector-applied").textContent = fresh && d.busy_detect ?
      `Running at ${d.busy_threshold_db} dB above the noise floor · ${d.busy_hysteresis_db} dB clear margin · ${d.busy_on_debounce_ms} ms to busy · ${d.busy_hang_ms} ms to clear.` : "";
    by("detector-time").textContent = e ? `${e.verdict} · ${when(e.ts)}` :
      "Mercury reports these measurements when its energy detector changes state.";
    metrics("detector-reading", !e ? [] : [
      ["Noise floor", shown(e.floor_db, " dB")], ["Peak", shown(e.peak_db, " dB") + " at " + shown(e.peak_hz, " Hz")],
      ["Above floor", shown(e.excess_db, " dB")], ["Quietest band", shown(e.quiet_db, " dB") + " at " + shown(e.quiet_hz, " Hz")],
      ["Bands over threshold", e.bands_over + " / " + e.bands]]);
    by("filter-reading").textContent = fresh && v.rx_filter_hz ?
      `Radio reports a ${v.rx_filter_hz.toLocaleString()} Hz receive filter.` : "No current receive filter readback from the radio.";
    canMeasure = fresh && ["Listening","Monitoring","Discovery visit"].includes(v.state) &&
      v.keyed === false && !v.peer && !v.pending;
    by("measure-audio").disabled = measuring || !canMeasure;
    return status;
  }
  let keyboardReport, keyboardPending = false, lastTranscript = "", draftKey = null;
  function showKeyboard(r) {
    const v = r.live, k = v.keyboard;
    const age = (r.reported_at || Date.now()/1000) - v.updated;
    const fresh = r.owner === "mercurygw" && age >= -1 && age < 10 && !!k && v.state !== "No current modem report";
    keyboardReport = fresh ? r : null;
    window.dispatchEvent(new CustomEvent("gateway-file-state",{detail:keyboardReport}));
    by("keyboard-dial").textContent = v.dial ? mhz(v.dial) + " · " + r.profile.bandwidth + " Hz" : "";
    const idleStatus = v.keyed ? "Transmitting" : k?.unavailable || "Listening · ready to call";
    by("keyboard-status").textContent = fresh ?
      [k.note, v.peer ? v.state + " · " + v.peer : idleStatus].filter(Boolean).join(" · ") :
      (r.owner === "mercurygw" ? v.state : "Assign this radio to Mercury HF Gateway to use the keyboard.");
    by("keyboard-call").disabled = !fresh || v.keyed !== false || keyboardPending || !!k.unavailable || !by("keyboard-peer").value.trim();
    for (const type of ["mail-rms","mail-p2p"]) by("keyboard-"+type).disabled = by("keyboard-call").disabled;
    by("keyboard-join").hidden = !(fresh && v.peer && !k.active && v.stats?.direction === "inbound");
    by("keyboard-end").hidden = !(fresh && k.active);
    by("keyboard-join").disabled = by("keyboard-end").disabled = keyboardPending || !!k?.stopping;
    by("keyboard-send").disabled = !(fresh && k.active && v.stats?.direction !== "outbound mail" && v.stats?.connected && !k.stopping && !keyboardPending && by("keyboard-body").value.trim());
    const log = by("keyboard-log"), lines = k?.lines || [], signature = JSON.stringify(lines);
    if (signature !== lastTranscript) {
      const follow = log.scrollHeight-log.scrollTop-log.clientHeight < 5;
      log.replaceChildren(...lines.map(([who, message]) => {
        const row = document.createElement("p");
        row.append(text("strong", who === "tx" ? "You" : who === "board" ? "Gateway" : "Peer"), document.createTextNode(message));
        return row;
      }));
      if (follow) log.scrollTop = log.scrollHeight;
      lastTranscript = signature;
    }
    const peers = (r.heard || []).filter(h => h.frequency === v.dial);
    by("keyboard-heard").replaceChildren(...peers.map(h => {const option = document.createElement("option"); option.value=h.call; return option;}));
  }

  async function keyboardAction(action) {
    const r = keyboardReport, button = by("keyboard-"+action);
    if (!r || keyboardPending || button.disabled || button.hidden) return;
    const v = r.live, payload = {action, visit:v.visit, session:v.keyboard.session};
    if (["call","mail-p2p","mail-rms"].includes(action)) {
      payload.peer = by("keyboard-peer").value.trim().toUpperCase();
      const verb = action === "call" ? "Call" : action === "mail-rms" ? "Exchange Winlink mail with RMS" : "Exchange peer-to-peer mail with";
      if (!window.confirm(`${verb} ${payload.peer} on ${mhz(v.dial)} at ${r.profile.bandwidth} Hz bandwidth?`)) return;
    }
    if (action === "send") {
      payload.body = by("keyboard-body").value;
      const key = JSON.stringify([payload.visit,payload.session,payload.body]);
      if (draftKey?.key !== key) {
        draftKey = {key,id:Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,"0")).join("")};
      }
      payload.id = draftKey.id;
    }
    keyboardPending = true; showKeyboard(r);
    try {
      await call("keyboard", payload);
      if (action === "send" && by("keyboard-body").value === payload.body) by("keyboard-body").value="";
      draftKey=null;
      by("keyboard-result").textContent = action === "send" ? "Submitted to modem." : "Request accepted.";
    } catch(e) { by("keyboard-result").textContent = String(e.message || e); }
    finally { keyboardPending=false; await refresh(); }
  }
  for (const action of ["call","mail-rms","mail-p2p","join","send","end"]) by("keyboard-"+action).addEventListener("click",()=>keyboardAction(action));
  for (const field of ["peer","body"]) by("keyboard-"+field).addEventListener("input",()=>{if (keyboardReport) showKeyboard(keyboardReport);});
  by("keyboard-body").addEventListener("keydown", e=>{if (e.key === "Enter" && !e.isComposing) {e.preventDefault(); keyboardAction("send");}});

  function activity(r) {
    showKeyboard(r);
    const v = r.live, s = v.stats || {};
    const age = (r.reported_at || Date.now()/1000) - v.updated;
    const current = r.owner === "mercurygw" && age >= -1 && age < 10 && v.state !== "No current modem report";
    const transmitting = current && v.keyed === true;
    by("gateway-tx").hidden = !transmitting;
    let state = v.state;
    if (transmitting && ["Listening", "Monitoring", "Discovery visit"].includes(state)) state = "Transmitting";
    if (v.updated && !current) state = "No current modem report";
    by("state").textContent = r.owner === "mercurygw" ? state : "Unassigned";
    by("assignment").textContent = r.owner === "mercurygw" ? "This radio is assigned to the gateway." :
      `Current program: ${r.owner || "none"}. Save the profile, then choose Mercury HF Gateway under Switch program.`;
    const items = [["Peer", v.peer || "—"], ["Channel", channel(r)],
      ["Dial", v.dial ? mhz(v.dial) : "—"], ["Modem", v.version || "—"], ["Modem CPU", shown(s.cpu_pct, "%")],
      ["Visit due", v.next_visit_utc ? when(v.next_visit_utc) : "—"],
      ["DATAC16 send mode", v.datac16_tx == null ? "—" : v.datac16_tx ? "Confirmed" : "Unavailable"],
      ["Scan hold", v.defer_reason || (v.pending ? "Pending" : "—")], ["Signal", shown(s.snr, " dB")], ["Throughput", shown(s.bps, " bps")], ["Modulation", s.modulation || "—"],
      ["Received / sent (host bytes)", shown(s.rx_bytes) + " / " + shown(s.tx_bytes)],
      ["Queued bytes", shown(s.queued_bytes)], ["Observed disconnect retries", shown(s.disconnect_retries)],
      ["Round repeat requests", shown(s.repeat_requests)]];
    metrics("metrics", items);
    by("last-seen").textContent = v.updated ? "Modem report " + when(v.updated) : "";
    by("announce").disabled = !current || v.keyed !== false || !v.can_announce;
    function probeButton(a) {
      if (!current || v.keyed !== false || !v.can_probe || !a.advertised_hz || !a.bandwidth || r.owner !== "mercurygw") return "—";
      const button=text("button","Test ARQ"); button.type="button"; button.className="btn small";
      button.addEventListener("click",async () => {
        if (!window.confirm(`Call ${a.call} on ${a.advertised_hz} Hz at ${a.bandwidth} Hz bandwidth? Confirm this operating frequency and mode are permitted for your station.`)) return;
        button.disabled=true;
        try { await call("probe",{id:a.id}); by("message").textContent="Link test requested. Watch Station activity."; }
        catch(e) { by("message").textContent=String(e.message || e); }
      });
      return button;
    }
    table("announcements-log", ["UTC","Station","Received on (Hz)","Advertised dial (Hz)","Grid","BW (Hz)","SNR (dB)","Link test"],
      (r.gateways || r.announcements || []).map(a => [a.utc,a.call,a.received_hz,shown(a.advertised_hz),shown(a.grid),shown(a.bandwidth),shown(a.snr_db),probeButton(a)]),
      "No DATAC16 gateway announcements received.");
    table("diagnostics", ["UTC","Event","Dial (Hz)","Details"], (r.diagnostics || []).map(e=>[e.utc,e.kind.replaceAll("_"," "),
      e.dial,Object.entries(e.detail).filter(([k,v])=>v!=null && typeof v!=="object").map(([k,v])=>k.replaceAll("_"," ")+" "+v).join(" · ")]),"No measurements recorded.");
    table("history", ["Opened", "Direction", "Peer", "Dial (Hz)", "Bandwidth", "Result", "SNR (dB)", "Rate (bps)", "Mode", "Disconnect retries", "Repeat requests","Prior beacon (UTC)","Setup (s)","Duration (s)","Host rate (bps)"],
      r.history.map(h => [when(h.start), h.stats.direction || "inbound", h.peer, h.frequency, h.bandwidth, h.stats.mail_success == null ? h.result :
        h.result + " · " + (h.stats.mail_sent ?? "—") + " sent / " + (h.stats.mail_received ?? "—") + " received", shown(h.stats.snr), shown(h.stats.bps),
        h.stats.modulation || "—", shown(h.stats.disconnect_retries), shown(h.stats.repeat_requests),h.stats.announcement ? new Date(h.stats.announcement.ts*1000).toISOString() : "—",shown(h.stats.setup_s),shown(h.stats.duration_s),shown(h.stats.host_bps)]), "No connections recorded.");
    table("heard", ["Last heard", "Call", "Dial (Hz)", "Grid", "Bandwidth", "SNR (dB)"],
      r.heard.map(h => [when(h.seen), h.call, h.frequency, h.grid || "—", h.bw, shown(h.snr)]), "No CQ calls or gateway announcements heard.");
    by("publish-post").disabled = posting || !r.profile.revision || !r.profile.callsign;
    table("posts-list", ["Number", "Posted", "Call", "Message"], r.posts.map(p => [p.id, when(p.ts), p.call, p.body]), "No public messages.");
  }
  function enabled() {
    by("beacon").disabled = !capable || !by("answer").checked || by("scan").checked;
    if (by("beacon").disabled) by("beacon").checked = false;
    for (const id of ["calling","visit_interval","dwell","jitter","announcements"]) by(id).disabled = !by("scan").checked;
    by("interval").disabled = !by("beacon").checked;
    const required = ["answer","scan","probes","beacon"].some(k => by(k).checked);
    if (required) by("busy_detect").checked = true;
    for (const key of Object.keys(detectorDefaults)) {
      by(key).disabled = !detectorKeys.includes(key) || (key === "busy_detect" ? required : !by("busy_detect").checked);
    }
    by("detector-reset").disabled = !detectorKeys.length;
    for (const k of ["threshold-down","threshold-up"]) by(k).disabled = by("busy_threshold_db").disabled;
    by("apply-detector").disabled = !revision;
    if (!revision) by("detector-message").textContent = "Save the operating profile before applying detector settings.";
    previewThreshold();
    by("detector-help").textContent = [
      required ? "Automatic replies, channel visits, beacons and directed link tests require detection." :
        "Stationary receive-only monitoring can run with detection off.",
      detectorKeys.length < Object.keys(detectorDefaults).length ? "Some controls are unavailable on this installed Mercury build." : ""
    ].filter(Boolean).join(" ");
  }
  function previewThreshold() {
    const threshold = by("busy_threshold_db").valueAsNumber, margin = by("busy_hysteresis_db").valueAsNumber;
    const valid = Number.isInteger(threshold) && threshold >= 3 && threshold <= 40;
    let tip = "";
    if (!valid) tip = "Choose a threshold from 3 to 40 dB.";
    else if (liveMeter && runningDetector) {
      tip = threshold === runningDetector.busy_threshold_db ?
        "Raise the threshold to require a stronger signal. Lower it to detect weaker signals." :
        `Preview at ${threshold} dB · the current peak is ${distance(liveMeter.excess_db,threshold)} this setting. Apply to use it.`;
    }
    by("threshold-preview").textContent = tip;
    by("release-level").textContent = Number.isFinite(threshold - margin) && by("busy_detect").checked ?
      `Clear requires the peak to fall below ${threshold - margin} dB above the tracked noise floor.` +
      (margin >= threshold ? " With this margin, even ordinary band noise can keep the detector busy." : "") : "";
  }
  async function refresh() {
    if (pending || document.hidden) return;
    pending = true;
    try {
      const r = await call("get");
      if (!r?.live || !Array.isArray(r.profile?.calling) ||
          ![r.history, r.heard, r.posts].every(Array.isArray)) {
        throw new Error("Incomplete gateway report. Check the station service and installed version.");
      }
      activity(r);
      lastReport = r;
      by("report-error").hidden = true;
      if (revision === undefined) {
        // New installations land on the fields they must complete, unless a task was requested.
        if (!r.profile.revision && !location.hash && by("desk-view")?.value === "operate") {
          location.replace("#setup");
        }
        revision = r.profile.revision; capable = r.beacon_supported; detectorKeys = r.detector_keys || [];
        for (const k of fields) { if (flags.includes(k)) by(k).checked = r.profile[k]; else by(k).value = r.profile[k]; }
        if (!r.profile.rx_filter_hz) by("rx_filter_hz").value = "";
        by("frequency").value = r.profile.frequency ? mhz(r.profile.frequency) : "";
        by("calling").value = r.profile.calling.map(mhz).join(", ");
        previewDial();
        radioView();
        by("controls").disabled = false;
        by("beacon-help").textContent = capable ? "Enable only where your licence permits automatic beacons on the selected dial frequency." :
          "This installed Mercury build does not support upstream gateway beacons.";
        enabled();
      }
    } catch (e) {
      expireReading();
      by("state").textContent = "Status unavailable";
      by("report-error").textContent = String(e.message || e) + " Retrying…";
      by("report-error").hidden = false;
    }
    finally { pending = false; }
  }
  function expireReading() {
    // Invalidate actions and live values together. Never replay an incomplete report.
    const stale = {owner:lastReport?.owner, profile:lastReport?.profile || {},
      live:{updated:0, state:"No current modem report"}};
    lastReport = null;
    by("gateway-tx").hidden = true;
    showKeyboard(stale);
    channel(stale);
    by("announce").disabled = true;
    for (const button of by("announcements-log").querySelectorAll("button")) button.disabled = true;
    by("metrics").replaceChildren();
    by("state").textContent = stale.live.state;
  }
  setInterval(() => { if (lastReport && performance.now() > freshUntil) expireReading(); }, 1000);
  for (const [id,delta] of [["threshold-down",-1],["threshold-up",1]]) {
    by(id).addEventListener("click", () => {
      const f = by("busy_threshold_db");
      f.value = Math.max(Number(f.min),Math.min(Number(f.max),(f.valueAsNumber || 10)+delta));
      previewThreshold(); f.focus();
    });
  }
  by("apply-detector").addEventListener("click", async () => {
    const c = {revision};
    for (const k of ["rx_filter_hz",...Object.keys(detectorDefaults)]) {
      const field = by(k);
      if (!field.reportValidity()) return;
      c[k] = flags.includes(k) ? field.checked : Number(field.value);
    }
    by("controls").disabled = true;
    try {
      const saved = await call("set-detector", c);
      revision = saved.revision;
      by("detector-message").textContent = `Saved · ${saved.busy_threshold_db} dB busy threshold. The gateway applies changes when idle.`;
    } catch (e) { by("detector-message").textContent = String(e.message || e); }
    finally { by("controls").disabled = false; enabled(); refresh(); }
  });
  by("gateway-form").addEventListener("submit", async event => {
    event.preventDefault();
    const c = {revision};
    for (const k of fields) c[k] = flags.includes(k) ? by(k).checked : numeric.includes(k) ? Number(by(k).value) : by(k).value;
    try {
      c.frequency = dialHz(by("frequency").value);
      const calling = by("calling").value.trim();
      c.calling = calling ? calling.split(",").map(v => dialHz(v, c.scan)) : [];
    } catch (e) { by("message").textContent = e.message; return; }
    if (!c.scan) c.announcements = "off";
    by("controls").disabled = true;
    try { const saved = await call("set", c); revision = saved.revision; by("message").textContent = "Settings saved."; }
    catch (e) { by("message").textContent = String(e.message || e); }
    finally { by("controls").disabled = false; enabled(); refresh(); }
  });
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) { by("message").textContent = "Open the gateway from a registered radio."; return; }
  by("frequency").addEventListener("input", previewDial);
  by("copy-dial").addEventListener("click", async () => {
    const button = by("copy-dial"), field = by("frequency"), before = field.value, mode = by("mode").value;
    button.disabled = true;
    try {
      const state = await radioView();
      const age = Date.now() - Date.parse(state?.updated_at);
      if (!state?.connected || !state.answering || !(age >= 0 && age < 30000) ||
          state.optimistic?.freq || !Number.isSafeInteger(state.freq) || state.freq <= 0) {
        by("dial-preview").textContent = "No confirmed dial reading is available. Enter the frequency manually or retry with the radio on.";
        return;
      }
      if (field.value !== before || by("mode").value !== mode || by("controls").disabled) return;
      field.value = mhz(state.freq);
      const supported = !state.optimistic?.mode && [...by("mode").options].some(o => o.value === state.mode);
      if (supported) by("mode").value = state.mode;
      previewDial();
      by("message").textContent = supported ? "Dial and radio mode copied. Save settings to apply." :
        "Dial copied. Choose the upper-sideband mode for this radio before saving.";
    } finally { button.disabled = false; }
  });
  by("radio-name").textContent = radio;
  for (const tz of ["UTC", ...(Intl.supportedValuesOf?.("timeZone") || [])]) { const op = document.createElement("option"); op.value = tz; by("zones").append(op); }
  function flatten(obj, prefix = "", row = {}) {
    for (const [k,v] of Object.entries(obj)) {
      const name = prefix + k;
      if (v && typeof v === "object") flatten(v,name+"_",row);
      else row[name] = v ?? "";
    }
    return row;
  }
  async function download(format) {
    try {
      const report = await call("export");
      let content = JSON.stringify(report,null,2);
      if (format === "csv") {
        const rows = Object.entries(report).filter(([,v])=>Array.isArray(v)).flatMap(([kind,v])=>v.map(x=>flatten({record_type:kind,...x})));
        rows.unshift(flatten({record_type:"station",schema_version:report.schema_version,utc:report.generated_utc,...report.station}));
        const keys = [...new Set(["record_type","utc",...rows.flatMap(Object.keys)])];
        const quote = v => {
          let value = String(v ?? "");
          if (typeof v === "string" && /^[=+@\-\t\r]/.test(value)) value = "'" + value;
          return '"' + value.replaceAll('"','""') + '"';
        };
        content = [keys,...rows.map(r=>keys.map(k=>r[k]))].map(row=>row.map(quote).join(",")).join("\r\n")+"\r\n";
      }
      const url = URL.createObjectURL(new Blob([content], {type:format==="csv"?"text/csv;charset=utf-8":"application/json"}));
      const link = document.createElement("a");
      link.href=url; link.download=`mercury-${radio}-${new Date().toISOString().slice(0,10)}.${format}`;
      document.body.append(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(url),30000);
    } catch(e) { by("message").textContent=String(e.message || e); }
  }
  for (const format of ["csv","json"]) by(format).addEventListener("click",()=>download(format));
  by("announce").addEventListener("click",async () => {
    by("announce").disabled=true;
    try { await call("announce"); by("message").textContent="Announcement requested for this visit."; }
    catch(e) { by("message").textContent=String(e.message || e); }
  });
  by("publish-post").addEventListener("click", async () => {
    const input = by("post-body"), body = input.value;
    if (!/^[ -~]{1,195}$/.test(body) || !body.trim()) {
      by("post-result").textContent = "Enter up to 195 printable ASCII characters.";
      input.focus();
      return;
    }
    posting = true; by("publish-post").disabled = true;
    try {
      const p = await call("post", {body});
      by("post-result").textContent = `Posted message ${p.id} as ${p.call}.`;
      if (input.value === body) input.value = "";
    } catch (e) { by("post-result").textContent = String(e.message || e); }
    finally { posting = false; refresh(); }
  });
  by("measure-audio").addEventListener("click", async () => {
    measuring = true;
    by("measure-audio").disabled = true;
    by("audio-result").textContent = "Measuring two seconds of receive audio…";
    try {
      const a = await call("audio-check");
      const level = n => n == null ? "digital silence" : shown(n, " dBFS");
      by("audio-result").textContent = `${when(a.ts)} · ${mhz(a.dial)} · RMS ${level(a.rms_dbfs)} · peak ${level(a.peak_dbfs)} · ${a.clipped} clipped samples of ${a.samples.toLocaleString()} · strongest band ${shown(a.strongest_band_hz, " Hz")} · peak band above lower quartile ${shown(a.band_spread_db, " dB")}.`;
    } catch (e) { by("audio-result").textContent = String(e.message || e); }
    finally { measuring = false; by("measure-audio").disabled = !canMeasure; refresh(); }
  });
  by("detector-reset").addEventListener("click", () => {
    for (const [key,value] of Object.entries(detectorDefaults)) {
      if (typeof value === "boolean") by(key).checked = value;
      else by(key).value = value;
    }
    enabled();
    by("detector-message").textContent = "Detector defaults selected. Apply detector settings to use them.";
  });
  for (const k of ["busy_threshold_db","busy_hysteresis_db"]) by(k).addEventListener("input", previewThreshold);
  for (const k of ["scan","probes","busy_detect"]) by(k).addEventListener("change", enabled);
  by("answer").addEventListener("change", enabled); by("beacon").addEventListener("change", enabled);
  refresh(); setInterval(refresh, 3000); document.addEventListener("visibilitychange", refresh);
})();
