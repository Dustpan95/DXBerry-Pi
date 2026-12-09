"use strict";
(() => {
  const el = id => document.getElementById(id);
  const radio = el("modem-radio"), mode = el("modem-type"), form = el("modem-form");
  const status = text => { el("modem-status").textContent = text; };
  let revision = 0;
  const hints = {
    ardop: "Start Pat on the Radio Desk, then select ARDOP in Send & Receive.",
    packet300: "Tune both stations for 300 baud HF packet. Start Pat on the Radio Desk, then choose AX.25.",
    packet1200: "Tune both stations to the packet FM channel. Start Pat on the Radio Desk, then choose AX.25.",
    agwpe: "The external TNC controls its radio. Select AX.25 in Pat.",
    xara: "Install XARA HF under Programs. Start Pat on this radio, then select VARA HF in Pat. XARA uses the radio profile’s audio and PTT.",
    varahf: "Enter the HF modem’s command port. The adjacent data port must also be reachable. Select VARA HF in Pat.",
    varafm: "Enter the external VARA FM command port. The adjacent data port must also be reachable. Select VARA FM in Pat.",
    pactor: "Connect a dedicated SCS controller to the station and select PACTOR in Pat.",
    kenwood: "Use a dedicated Kenwood packet TNC port and select AX.25 in Pat."
  };
  function fields() {
    const m = mode.value, serial = ["pactor", "kenwood"].includes(m);
    for (const [id, visible] of Object.entries({endpoint:["agwpe","varahf","varafm"].includes(m), channel:m==="agwpe",
      width:["varahf","xara"].includes(m), path:serial, baud:serial, air:m==="kenwood"})) {
      const row = el(id+"-row");
      row.hidden = !visible;
      row.querySelector("input,select").disabled = !visible;
    }
    el("modem-hint").textContent = hints[m];
  }
  const api = (action, data) => dxb.runJSON(["dxberry-winlink", action, radio.value, "--json"], JSON.stringify(data));
  async function load() {
    const seq = ++revision;
    el("modem-save").disabled = true; status("");
    try {
      const p = await api("get", {});
      if (seq !== revision) return;
      mode.value = p.mode;
      el("modem-endpoint").value = p.endpoint || "";
      el("modem-path").value = p.path || "";
      el("modem-channel").value = p.channel || 0;
      el("modem-width").value = p.bandwidth || 500;
      el("modem-air").value = p.airbaud || 1200;
      el("modem-baud").value = p.baud || 57600;
      fields(); el("modem-save").disabled = false;
    } catch (e) { if (seq === revision) status(e.message); }
  }
  async function openSettings(requestedRadio,requestedMode) {
    form.hidden = false; el("modem-save").disabled = true;
    try {
      const radios = await dxb.runJSON(["dxberry-winlink","radios","--json"], "");
      radio.replaceChildren(...radios.map(r => new Option(r.label && r.label !== r.name ? r.label+" ("+r.name+")" : r.name,r.name)));
      if (!radios.length) { status("Add a radio in Radio Desk to configure a modem."); return; }
      if (radios.some(r=>r.name===requestedRadio)) radio.value=requestedRadio;
      await load();
      if (!el("modem-save").disabled && radio.value===requestedRadio && Object.hasOwn(hints,requestedMode)) {
        mode.value=requestedMode; fields();
        status("Review this profile and save it for the next session.");
      }
    } catch (e) { status(e.message); }
  }
  el("open-modem").onclick=()=>openSettings();
  const selection=new URLSearchParams(location.search);
  if(selection.has("modem")) openSettings(selection.get("radio"),selection.get("modem"));
  radio.onchange = load; mode.onchange = fields;
  el("close-modem").onclick = () => { revision++; form.hidden = true; };
  form.onsubmit = async event => {
    event.preventDefault();
    if (el("modem-save").disabled) return;
    el("modem-save").disabled = true; radio.disabled = true;
    try {
      await api("save", {mode:mode.value, endpoint:el("modem-endpoint").value.trim(), path:el("modem-path").value.trim(),
        channel:Number(el("modem-channel").value), baud:Number(el("modem-baud").value),
        airbaud:Number(el("modem-air").value), bandwidth:Number(el("modem-width").value)});
      status("Saved for the next Pat session on "+radio.value+".");
    } catch (e) { status(e.message); }
    finally { radio.disabled = false; el("modem-save").disabled = false; }
  };
})();
