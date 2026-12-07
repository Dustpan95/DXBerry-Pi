"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const by = id => document.getElementById(id);
  const text = (tag, value) => { const node = document.createElement(tag); node.textContent = value; return node; };
  const numeric = ["bandwidth", "interval", "visit_interval", "dwell", "jitter"];
  const flags = ["answer", "posts", "beacon", "monitor", "scan", "probes"];
  const fields = ["callsign", "grid", "mode", "timezone", "start", "end", "bulletin", "announcements", ...numeric, ...flags];
  let revision, capable, pending = false;
  const call = (action, config) => dxb.runJSON(["dxberry-gateway", action, radio, "--json"], config && JSON.stringify(config));
  const when = n => n ? new Date(n * 1000).toLocaleString() : "—";
  const shown = (v, unit = "") => v == null ? "—" : String(v) + unit;
  let ranges = [];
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
  function activity(r) {
    const v = r.live, s = v.stats || {};
    by("state").textContent = r.owner === "mercurygw" ? v.state : "Unassigned";
    by("assignment").textContent = r.owner === "mercurygw" ? "This radio is assigned to the gateway." :
      `Current program: ${r.owner || "none"}. Save the profile, then choose Mercury HF Gateway under Switch program.`;
    const items = [["Peer", v.peer || "—"], ["Channel", v.busy == null ? "Unknown" : v.busy ? "Busy" : "Clear"],
      ["Dial", v.dial ? mhz(v.dial) : "—"], ["Modem", v.version || "—"], ["Modem CPU", shown(s.cpu_pct, "%")],
      ["Visit due", v.next_visit_utc ? when(v.next_visit_utc) : "—"],
      ["DATAC16 send mode", v.datac16_tx == null ? "—" : v.datac16_tx ? "Confirmed" : "Unavailable"],
      ["Scan hold", v.defer_reason || (v.pending ? "Pending" : "—")], ["Signal", shown(s.snr, " dB")], ["Throughput", shown(s.bps, " bps")], ["Modulation", s.modulation || "—"],
      ["Received / sent (host bytes)", shown(s.rx_bytes) + " / " + shown(s.tx_bytes)],
      ["Queued bytes", shown(s.queued_bytes)], ["Observed disconnect retries", shown(s.disconnect_retries)],
      ["Round repeat requests", shown(s.repeat_requests)]];
    by("metrics").replaceChildren(...items.map(([label, value]) => {
      const item = document.createElement("div"); item.append(text("dt", label), text("dd", value)); return item;
    }));
    by("last-seen").textContent = v.updated ? "Modem report " + when(v.updated) : "";
    by("announce").disabled = !v.can_announce || r.owner !== "mercurygw";
    function probeButton(a) {
      if (!v.can_probe || !a.advertised_hz || !a.bandwidth || r.owner !== "mercurygw") return "—";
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
      r.history.map(h => [when(h.start), h.stats.direction || "inbound", h.peer, h.frequency, h.bandwidth, h.result, shown(h.stats.snr), shown(h.stats.bps),
        h.stats.modulation || "—", shown(h.stats.disconnect_retries), shown(h.stats.repeat_requests),h.stats.announcement ? new Date(h.stats.announcement.ts*1000).toISOString() : "—",shown(h.stats.setup_s),shown(h.stats.duration_s),shown(h.stats.host_bps)]), "No connections recorded.");
    table("heard", ["Last heard", "Call", "Dial (Hz)", "Grid", "Bandwidth", "SNR (dB)"],
      r.heard.map(h => [when(h.seen), h.call, h.frequency, h.grid || "—", h.bw, shown(h.snr)]), "No CQ calls or gateway announcements heard.");
    table("posts-list", ["Posted", "Call", "Message"], r.posts.map(p => [when(p.ts), p.call, p.body]), "No public messages.");
  }
  function enabled() {
    by("beacon").disabled = !capable || !by("answer").checked || by("scan").checked;
    if (by("beacon").disabled) by("beacon").checked = false;
    for (const id of ["calling","visit_interval","dwell","jitter","announcements"]) by(id).disabled = !by("scan").checked;
    by("interval").disabled = !by("beacon").checked;
  }
  async function refresh() {
    if (pending || document.hidden) return;
    pending = true;
    try {
      const r = await call("get"); activity(r);
      if (revision === undefined) {
        revision = r.profile.revision; capable = r.beacon_supported;
        for (const k of fields) { if (flags.includes(k)) by(k).checked = r.profile[k]; else by(k).value = r.profile[k]; }
        by("frequency").value = r.profile.frequency ? mhz(r.profile.frequency) : "";
        by("calling").value = r.profile.calling.map(mhz).join(", ");
        previewDial();
        radioView();
        by("controls").disabled = false;
        by("beacon-help").textContent = capable ? "Enable only where your licence permits automatic beacons on the selected dial frequency." :
          "This installed Mercury build does not support upstream gateway beacons.";
        enabled();
      }
    } catch (e) { by("state").textContent = "Status unavailable"; by("message").textContent = String(e.message || e); }
    finally { pending = false; }
  }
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
  by("scan").addEventListener("change",enabled);
  by("answer").addEventListener("change", enabled); by("beacon").addEventListener("change", enabled);
  refresh(); setInterval(refresh, 5000); document.addEventListener("visibilitychange", refresh);
})();
