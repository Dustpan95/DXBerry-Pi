"use strict";
(() => {
  const el = id => document.getElementById(id);
  const radio = el("modem-radio"), mode = el("modem-type"), route = el("radio-route");
  const save = el("modem-save"), start = el("pat-start"), open = el("pat-open");
  const hints = {
    ardop: "For an HF gateway offering ARDOP. Pat starts the local sound-card modem. Choose ARDOP in Pat.",
    packet300: "For a 300 baud HF packet gateway. Pat starts Dire Wolf. Choose AX.25 in Pat.",
    packet1200: "For a 1200 baud FM packet gateway. Pat starts Dire Wolf. Choose AX.25 in Pat.",
    agwpe: "Use the address and radio port of your external packet TNC. Choose AX.25 in Pat.",
    xara: "Uses the radio’s sound card and PTT. Install XARA HF under Programs and choose VARA HF in Pat.",
    varahf: "Use a network HF modem with a VARA host interface. Enter its command port. The next port carries data.",
    varafm: "Use a network VARA FM modem on the gateway’s FM channel. Enter its command port. The next port carries data.",
    pactor: "Connect the SCS controller to the station. Choose PACTOR in Pat.",
    kenwood: "Select the Kenwood TNC’s serial device and packet rate. Choose AX.25 in Pat."
  };
  const fields = {endpoint:["agwpe","varahf","varafm"], channel:["agwpe"], width:["varahf","xara"],
    path:["pactor","kenwood"], baud:["pactor","kenwood"], air:["kenwood"]};
  let radios = [], saved = null, revision = 0, busy = false;
  const selection = new URLSearchParams(location.search);
  let requestedMode = selection.get("modem"), preferredRadio = selection.get("radio");
  let startupPoll, loadedRadio = "";
  const dirty = () => saved && saved !== JSON.stringify(values());
  const mayDiscard = () => !dirty() || window.confirm("Discard unsaved modem settings for " + loadedRadio + "?");
  const selected = () => radios.find(row => row.name === radio.value);
  const status = message => { el("modem-status").textContent = message; };
  function values() {
    return {mode:mode.value, endpoint:el("modem-endpoint").value.trim(), path:el("modem-path").value.trim(),
      channel:Number(el("modem-channel").value), baud:Number(el("modem-baud").value),
      airbaud:Number(el("modem-air").value), bandwidth:Number(el("modem-width").value)};
  }
  function render() {
    const r = selected(), active = r?.owner === "pat" && r.pat_state === "active";
    const editable = !!r && !!saved && !busy && (r.owner !== "pat" || ["inactive","failed"].includes(r.pat_state));
    const other = radios.find(row => row.owner === "pat" && row !== r);
    const changed = !!dirty();
    for (const [key, modes] of Object.entries(fields)) {
      const row = el(key + "-row");
      row.hidden = !modes.includes(mode.value);
      row.querySelector("input, select").disabled = row.hidden || !editable;
    }
    radio.disabled = busy || !radios.length;
    if (!saved) mode.selectedIndex = -1;
    mode.disabled = !editable;
    save.disabled = !editable || !changed;
    open.hidden = !active || !saved;
    el("pat-steps").hidden = !active || !saved;
    const nativeMode = {ardop:"ARDOP",packet300:"AX.25",packet1200:"AX.25",kenwood:"AX.25",agwpe:"AX.25",
      xara:"VARA HF",varahf:"VARA HF",varafm:"VARA FM",pactor:"PACTOR"};
    el("pat-transport").textContent = nativeMode[mode.value] || "";
    el("radio-refresh").disabled = busy;
    open.href = "https://" + location.hostname + ":8081/";
    start.hidden = !r || !saved || !!other || r.present !== true || (!editable || (r.owner && r.owner !== "pat"));
    start.disabled = changed || busy;
    start.textContent = r?.owner === "pat" ? "Start Pat" : "Assign radio and start Pat";
    el("modem-hint").textContent = saved ? hints[mode.value] : "";
    let reason = "";
    if (r) {
      if (r.present === false) reason = "Radio interface disconnected. Reconnect it to start a session.";
      else if (active) reason = "Pat is running. Open its connection window and choose your gateway.";
      else if (r.owner === "mercurygw") reason = "Mercury Gateway owns this radio. Use its mail exchange below.";
      else if (r.owner && r.owner !== "pat") reason = "Assigned to " + r.owner + ". Choose another radio or manage its assignment.";
      else if (other) reason = "Pat is assigned to " + (other.label || other.name) + ". Choose that radio to use it.";
      else if (r.owner === "pat" && !editable && !busy && saved) reason = "Pat is changing state. Recheck the radio before starting.";
      else reason = r.owner ? "Assigned to Pat." : "Available for a Winlink session.";
    }
    el("radio-owner").textContent = reason;
    el("modem-dirty").hidden = !changed || !editable;
    const links = el("mercury-radios");
    links.replaceChildren();
    if (r?.owner === "mercurygw") {
      const link = document.createElement("a");
      link.href = "/gateway.html?radio=" + encodeURIComponent(r.name) + "#keyboard-heading";
      link.className = "btn primary"; link.textContent = "Open Mercury mail exchange"; links.append(link);
    }
  }
  async function loadProfile() {
    const seq = ++revision;
    loadedRadio = radio.value;
    dxb.monitorRadio(loadedRadio);
    saved = null; render(); status("Reading saved modem…");
    try {
      const profile = await dxb.runJSON(["dxberry-winlink","get",radio.value,"--json"], "{}");
      if (seq !== revision) return;
      if (!Object.hasOwn(hints,profile.mode)) throw new Error("This modem profile cannot be displayed.");
      mode.value = profile.mode;
      for (const [key,value] of Object.entries({endpoint:profile.endpoint || "",path:profile.path || "",channel:profile.channel || 0,
        width:profile.bandwidth || 500,air:profile.airbaud || 1200,baud:profile.baud || 57600})) el("modem-"+key).value=value;
      saved = JSON.stringify(values());
      status("");
      if (requestedMode && preferredRadio === radio.value && Object.hasOwn(hints,requestedMode) &&
          (selected().owner !== "pat" || ["inactive","failed"].includes(selected().pat_state))) {
        mode.value = requestedMode;
        if (requestedMode !== profile.mode) status("Review this modem and save to use it on this radio.");
      }
      requestedMode = null; render();
    } catch (e) { if (seq === revision) status(e.message); }
  }
  async function refresh() {
    const seq = ++revision;
    const previous = radio.value || preferredRadio;
    saved = null; radios = []; render(); status("Reading radio assignments…");
    try {
      const rows = await dxb.runJSON(["dxberry-winlink","radios","--json"], "");
      if (seq !== revision) return;
      radios = rows;
      radio.replaceChildren(...rows.map(r => new Option(r.label || r.name,r.name)));
      if (previous && !rows.some(r => r.name === previous) && rows.length) {
        radio.prepend(new Option("Choose a radio", "", true, true));
        radio.value = "";
        requestedMode = null;
        dxb.monitorRadio("");
        render();
        status("The requested radio is no longer registered. Choose another radio.");
        return;
      }
      const choice = rows.find(r => r.name === previous) || rows.find(r => r.owner === "pat") ||
        rows.find(r => r.present && !r.owner) || rows.find(r => r.present) || rows[0];
      if (!choice) {
        dxb.monitorRadio("");
        status("Open Station → Radios to add a radio interface first."); return;
      }
      radio.value = choice.name;
      await loadProfile();
    } catch (e) { if (seq === revision) status(e.message); }
  }
  radio.onchange = () => {
    if (!mayDiscard()) { radio.value = loadedRadio; render(); return; }
    if (!radio.value) { saved = null; dxb.monitorRadio(""); render(); return; }
    clearTimeout(startupPoll); requestedMode = null; loadProfile();
  };
  el("modem-form").oninput = render;
  route.ontoggle = () => {
    clearTimeout(startupPoll);
    if (route.open && !busy && (!saved || saved === JSON.stringify(values()))) refresh();
  };
  el("modem-form").onsubmit = async event => {
    event.preventDefault();
    if (save.disabled || busy) return;
    const data = values();
    busy = true; render();
    try {
      await dxb.runJSON(["dxberry-winlink","save",radio.value,"--json"],JSON.stringify(data));
      saved = JSON.stringify(data); status("Saved for the next Pat session on " + radio.selectedOptions[0].text + ".");
    } catch (e) { status(e.message); }
    finally { busy = false; render(); }
  };
  start.onclick = async () => {
    const r = selected();
    if (busy || start.hidden || start.disabled || !r) return;
    if (!window.confirm("Start Pat with " + mode.selectedOptions[0].text + " on " + (r.label || r.name) + "?")) return;
    const command = r.owner === "pat" ? ["dxberry-app","start-expected"] : ["dxberry-radio","claim-free"];
    busy = true; render(); status("Starting Pat…");
    let result, started = false;
    try {
      await dxb.run([...command,r.name,"pat","--json"]);
      started = true;
      result = "Start requested. Open Pat when the connection window is ready.";
    } catch (e) { result = e.message; }
    finally { busy=false; }
    await refresh();
    if (!saved) return;
    status(result);
    async function checkStart(remaining) {
      if (!route.open || radio.value !== r.name || busy || !saved || saved !== JSON.stringify(values())) return;
      if (selected()?.pat_state === "active") { status("Pat is running on " + (r.label || r.name) + "."); return; }
      if (!remaining) { status("Pat has not reported ready. Recheck the radio or inspect its session on Radio Desk."); return; }
      startupPoll = setTimeout(async () => {
        if (!route.open || radio.value !== r.name || busy || saved !== JSON.stringify(values())) return;
        await refresh();
        await checkStart(remaining - 1);
      }, 1800);
    }
    if (started) await checkStart(4);
  };
  el("radio-refresh").onclick = () => { if (mayDiscard()) refresh(); };
  if (selection.has("modem")) { el("tab-exchange").click(); route.open = true; }
})();
