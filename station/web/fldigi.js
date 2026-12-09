"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const el = id => document.getElementById(id);
  const names = {RTTY: "RTTY", NAVTEX: "NAVTEX marine bulletins", SITORB: "SITOR-B maritime text", WEFAX576: "Weatherfax • IOC 576", WEFAX288: "Weatherfax • IOC 288",
    MFSK16: "MFSK16", MFSK32: "MFSK32", MFSK64: "MFSK64", MFSK128: "MFSK128"};
  const call = (action, data) => dxb.runJSON(["dxberry-fldigi", action, radio, "--json"], data && JSON.stringify(data));
  let last, loading = false;
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) {
    el("reading").textContent = "Open the digital operating desk from a radio running fldigi.";
    return;
  }
  el("radio").textContent = radio;
  el("desktop").href = "/screen#fldigi-" + radio;
  el("desktop").hidden = false;
  el("archive").href = "/fldigi-images.html?radio=" + radio;
  el("archive").hidden = false;

  const edits = new Map();
  const labels = {afc:"AFC", reverse:"Reverse tones", squelch:"Squelch"};
  for (const [key,name] of Object.entries(labels)) {
    const button = document.createElement("button");
    button.type="button"; button.className="btn"; button.id="rtty-"+key; button.textContent=name;
    button.onclick=()=>adjust(key, !last.rtty.values[key], last.rtty.values[key]);
    el("rtty-switches").append(button);
  }
  function controls(r) {
    const operating = r && r.mode === "RTTY" && r.rtty;
    el("rtty-panel").hidden = !operating;
    el("rtty-keyboard").hidden = !operating;
    if (!operating) { edits.clear(); return; }
    if (!el("contact-khz").value && r.dial_hz > 0) el("contact-khz").value = (r.dial_hz/1000).toFixed(3);
    const {quality, bandwidth, sideband, status, values} = r.rtty;
    el("rtty-quality").value = quality;
    el("rtty-measure").textContent = "Signal quality " + Math.round(quality) + "/100 · Squelch " +
      (values.squelch ? values.level + "/100" : "off") + " · " + bandwidth + " Hz modem bandwidth · " + sideband +
      (status ? " · " + status : "");
    for (const [key, label] of Object.entries(labels)) {
      const button=el("rtty-"+key);
      button.setAttribute("aria-pressed", String(values[key]));
      button.textContent=label + (values[key] ? " on" : " off");
    }
    for (const key of ["carrier","level"]) if (!edits.has(key)) el("rtty-"+key).value = values[key];
    for (const input of el("rtty-panel").querySelectorAll("input,button")) input.disabled = r.state !== "RX" || changing;
  }
  let changing = false, commandCount = 0;
  async function adjust(key, value, previous) {
    if (changing || !last?.rtty || last.state !== "RX") return;
    changing=true; commandCount++; controls(last);
    try {
      const result = await call("adjust", {key,value,previous});
      edits.delete(key); render(result); el("rtty-result").textContent="Confirmed by fldigi.";
    } catch(e) {
      edits.delete(key); el("rtty-result").textContent=e.message;
    } finally { changing=false; controls(last); await refresh(); }
  }
  for (const [form,key] of [["tune","carrier"],["sql","level"]]) {
    const input=el("rtty-"+key);
    input.oninput=()=>{if (!edits.has(key) && last?.rtty) edits.set(key,last.rtty.values[key]);};
    el("rtty-"+form).onsubmit=event=>{
      event.preventDefault();
      if (last?.rtty) adjust(key,input.valueAsNumber,edits.get(key) ?? last.rtty.values[key]);
    };
  }
  function buttons() {
    el("mode").disabled = !last || last.state !== "RX";
    el("apply").disabled = loading || el("mode").disabled || !el("mode").value || el("mode").value === last?.mode;
  }
  const marineMode = mode => mode === "NAVTEX" || mode === "SITORB";
  function dialReading() {
    const output = el("marine-dial"), rf = el("marine-rf"), side = el("marine-side").value;
    const center = Number(last?.carrier_hz);
    if (!rf.value || !rf.validity.valid || !(center > 0)) {
      output.textContent = "Enter the published center frequency to calculate the receiver dial."; return;
    }
    const hz = Math.round(rf.valueAsNumber * 1000) + (side === "USB" ? -center : center);
    output.textContent = "Set the receiver to " + (hz / 1000).toFixed(3) + " kHz " + side +
      " with the fldigi audio center at " + center + " Hz.";
  }
  el("marine-rf").oninput = dialReading;
  el("marine-side").onchange = dialReading;
  function render(result) {
    const selector = el("mode"), choices = result.choices;
    const previous = last && last.mode === result.mode ? selector.value : result.mode;
    if (JSON.stringify(choices) !== JSON.stringify(last?.choices)) {
      selector.replaceChildren(...choices.map(m => new Option(names[m] || m, m)));
    }
    selector.value = choices.includes(previous) ? previous : (choices.includes(result.mode) ? result.mode : "");
    const marine = marineMode(result.mode);
    el("marine").hidden = !marine;
    if (marine && result.mode !== last?.mode) {
      el("marine-rf").value = result.mode === "NAVTEX" ? "4209.5" : "";
      el("marine-side").value = "USB";
      el("marine-format").textContent = result.mode === "NAVTEX" ?
        "NAVTEX bulletins begin with ZCZC and a station, subject and serial number. NNNN marks the end. Check the transmitting station’s schedule." :
        "SITOR-B broadcasts carry forward-error-corrected text. Enter the RF center published for the transmitting station.";
    }
    last = result; controls(result);
    if (marine) dialReading();
    el("reading").textContent = [result.state, names[result.mode] || result.mode, result.carrier_hz + " Hz audio", "fldigi " + result.version].join(" · ");
    el("detail").textContent = result.mode.startsWith("WEFAX") ? "Open the waterfall to see the chart build and save it." :
      "Use the waterfall to tune a signal. The native keyboard provides transmit, macros, logging, and MFSK pictures.";
    if (marine) el("detail").textContent = "Use the native waterfall to center the two tones and select reverse tones if required.";
    el("output-heading").textContent = result.mode.startsWith("WEFAX") ? "Chart reception" : "Received text";
    el("decoded").textContent = result.mode.startsWith("WEFAX") ? (result.fax || "Waiting for chart synchronisation…") : (result.text || "Waiting for decoded text…");
  }
  async function refresh() {
    if (loading || changing || document.hidden) return;
    loading = true;
    const atStart=commandCount;
    try { const result = await call("status"); if (atStart === commandCount) render(result); }
    catch (e) {
      if (atStart !== commandCount) return;
      last = null; controls(null); el("marine").hidden = true;
      el("reading").textContent = e.message;
      el("decoded").textContent = "Receiver unavailable.";
      el("detail").textContent = "";
    } finally { loading = false; buttons(); }
  }
  el("mode").addEventListener("change", buttons);
  el("mode-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (loading || el("apply").disabled || !last) return;
    loading = true;
    buttons();
    try {
      render(await call("mode", {mode: el("mode").value, current: last.mode}));
      el("feedback").textContent = (last.mode.startsWith("WEFAX") || marineMode(last.mode)) ? "Receive mode selected with transmit disabled in fldigi." : "Mode confirmed. Manage transmit permissions in fldigi.";
    } catch (e) { el("feedback").textContent = e.message; last = null; }
    finally { loading = false; buttons(); }
  });
  refresh();
  setInterval(refresh, 4000);
  document.addEventListener("visibilitychange", refresh);
})();
