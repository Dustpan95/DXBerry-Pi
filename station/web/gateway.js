"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const by = id => document.getElementById(id);
  const text = (tag, value) => { const node = document.createElement(tag); node.textContent = value; return node; };
  const numeric = ["frequency", "bandwidth", "interval"];
  const flags = ["answer", "posts", "beacon", "monitor"];
  const fields = ["callsign", "grid", "mode", "timezone", "start", "end", "bulletin", ...numeric, ...flags];
  let revision, capable, pending = false;
  const call = (action, config) => dxb.runJSON(["dxberry-gateway", action, radio, "--json"], config && JSON.stringify(config));
  const when = n => n ? new Date(n * 1000).toLocaleString() : "—";
  const shown = (v, unit = "") => v == null ? "—" : String(v) + unit;
  function table(id, heads, rows, empty) {
    const box = by(id);
    if (!rows.length) { box.replaceChildren(text("p", empty)); return; }
    const t = document.createElement("table"), h = t.createTHead().insertRow(), body = t.createTBody();
    for (const name of heads) h.append(text("th", name));
    for (const cells of rows) { const row = body.insertRow(); for (const v of cells) row.append(text("td", v)); }
    box.replaceChildren(t);
  }
  function activity(r) {
    const v = r.live, s = v.stats || {};
    by("state").textContent = r.owner === "mercurygw" ? v.state : "Unassigned";
    by("assignment").textContent = r.owner === "mercurygw" ? "This radio is assigned to the gateway." :
      `Current program: ${r.owner || "none"}. Save the profile, then choose Mercury HF Gateway under Switch program.`;
    const items = [["Peer", v.peer || "—"], ["Channel", v.busy == null ? "Unknown" : v.busy ? "Busy" : "Clear"],
      ["Signal", shown(s.snr, " dB")], ["Throughput", shown(s.bps, " bps")], ["Modulation", s.modulation || "—"],
      ["Received / sent (host bytes)", shown(s.rx_bytes) + " / " + shown(s.tx_bytes)],
      ["Queued bytes", shown(s.queued_bytes)], ["Observed disconnect retries", shown(s.disconnect_retries)],
      ["Round repeat requests", shown(s.repeat_requests)]];
    by("metrics").replaceChildren(...items.map(([label, value]) => {
      const item = document.createElement("div"); item.append(text("dt", label), text("dd", value)); return item;
    }));
    by("last-seen").textContent = v.updated ? "Modem report " + when(v.updated) : "";
    table("history", ["Opened", "Peer", "Dial (Hz)", "Bandwidth", "Result", "SNR (dB)", "Rate (bps)", "Mode", "Disconnect retries", "Repeat requests"],
      r.history.map(h => [when(h.start), h.peer, h.frequency, h.bandwidth, h.result, shown(h.stats.snr), shown(h.stats.bps),
        h.stats.modulation || "—", shown(h.stats.disconnect_retries), shown(h.stats.repeat_requests)]), "No incoming connections recorded.");
    table("heard", ["Last heard", "Call", "Dial (Hz)", "Grid", "Bandwidth", "SNR (dB)"],
      r.heard.map(h => [when(h.seen), h.call, h.frequency, h.grid || "—", h.bw, shown(h.snr)]), "No CQ calls or gateway announcements heard.");
    table("posts-list", ["Posted", "Call", "Message"], r.posts.map(p => [when(p.ts), p.call, p.body]), "No public messages.");
  }
  function enabled() {
    by("beacon").disabled = !capable || !by("answer").checked;
    if (by("beacon").disabled) by("beacon").checked = false;
    by("interval").disabled = !by("beacon").checked;
  }
  async function refresh() {
    if (pending || document.hidden) return;
    pending = true;
    try {
      const r = await call("get"); activity(r);
      if (revision === undefined) {
        revision = r.profile.revision; capable = r.beacon_supported;
        for (const k of fields) { if (flags.includes(k)) by(k).checked = r.profile[k]; else by(k).value = k === "frequency" && !r.profile[k] ? "" : r.profile[k]; }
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
    by("controls").disabled = true;
    try { const saved = await call("set", c); revision = saved.revision; by("message").textContent = "Settings saved."; }
    catch (e) { by("message").textContent = String(e.message || e); }
    finally { by("controls").disabled = false; enabled(); refresh(); }
  });
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) { by("message").textContent = "Open the gateway from a registered radio."; return; }
  by("radio-name").textContent = radio;
  for (const tz of ["UTC", ...(Intl.supportedValuesOf?.("timeZone") || [])]) { const op = document.createElement("option"); op.value = tz; by("zones").append(op); }
  by("answer").addEventListener("change", enabled); by("beacon").addEventListener("change", enabled);
  refresh(); setInterval(refresh, 5000); document.addEventListener("visibilitychange", refresh);
})();
