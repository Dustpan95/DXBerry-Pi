"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio");
  const by = id => document.getElementById(id);
  const valid = /^[a-z][a-z0-9]{0,11}$/.test(radio || "");
  const fields = ["startup_mode", "timezone", "start", "stop", "start_date", "stop_date", "host", "username", "prefix"];
  const switches = ["power_on", "power_off", "mqtt", "mqtt_program", "mqtt_power", "tls"];
  let revision, startupSupported;
  function startupHint() {
    const descriptions = {
      manual: "Open WSJT-Z with neither automatic calling mode selected.",
      "auto-call": "Listen for eligible stations and answer automatically.",
      "auto-cq": "Enable transmit and call CQ automatically when WSJT-Z opens."
    };
    by("startup-hint").textContent = startupSupported ? descriptions[by("startup_mode").value] + " Applies on the next launch." :
      "Update WSJT-Z from Programs to enable automatic calling modes.";
  }
  const call = (cmd, body) => dxb.runJSON(["dxberry-automation", cmd, radio, "--json"], body && JSON.stringify(body));
  function say(text, bad = false) {
    by("message").textContent = text;
    by("message").className = bad ? "error" : "muted";
  }
  function topics() {
    const base = by("prefix").value + "/" + radio;
    by("command-topic").textContent = base + "/command";
    by("result-topic").textContent = base + "/result";
  }
  function status(view) {
    by("broker-state").textContent = view.config.mqtt ? view.broker : "Off";
    const last = view.last;
    by("last").textContent = last ? new Date(last.time * 1000).toLocaleString() + " · " +
      last.source.toUpperCase() + " · " + last.action + " · " + last.message : "No automated actions yet.";
    by("last").className = last && !last.ok ? "error" : "muted";
  }
  function operatingProfile(view) {
    const supported = view.profile_supported;
    for (const [key, values] of [["digital_mode", view.digital_modes], ["band", view.bands]]) {
      const select = by(key);
      select.replaceChildren(new Option("Keep current", ""), ...(values || []).map(v => new Option(v, v)));
      select.value = view.config[key] || "";
      select.disabled = !supported;
    }
    const controls = by("level-controls");
    controls.replaceChildren();
    const saved = view.config.levels || {};
    const capabilities = view.level_controls || {};
    for (const key of new Set([...Object.keys(capabilities), ...Object.keys(saved)])) {
      const cap = capabilities[key];
      const field = document.createElement("div");
      field.className = "field";
      const label = document.createElement("label");
      label.htmlFor = "level-" + key;
      label.textContent = (cap?.label || key + " (unavailable)") + " (" + (cap?.unit || "%") + ")";
      const input = document.createElement(cap?.choices ? "select" : "input");
      if (cap?.choices) {
        input.append(new Option("Keep current", ""), ...cap.choices.map(v => new Option(v === 0 ? "Off" : v + " dB", v)));
      } else {
        input.type = "number";
      }
      input.id = label.htmlFor;
      input.dataset.level = key;
      input.min = cap?.min ?? 0;
      input.max = cap?.max ?? 100;
      input.placeholder = "Keep current";
      input.value = saved[key] ?? "";
      input.disabled = !supported && !(key in saved);
      field.append(label, input);
      controls.append(field);
    }
    by("profile-note").textContent = supported ?
      "On launch, WSJT-Z uses the working frequency for the selected band and mode. Empty levels keep the radio’s settings." :
      "Update WSJT-Z in Programs to enable these launch settings.";
  }
  function render(view) {
    const cfg = view.config;
    revision = cfg.revision;
    by("timezone").replaceChildren(...view.zones.map(zone => new Option(zone, zone)));
    for (const k of fields) by(k).value = cfg[k];
    for (const k of switches) by(k).checked = cfg[k];
    operatingProfile(view);
    startupSupported = view.startup_supported;
    for (const option of by("startup_mode").options) option.disabled = option.value !== "manual" && !startupSupported;
    startupHint();
    by("port").value = cfg.port;
    by("password").value = "";
    by("password").placeholder = view.password_saved ? "Saved · leave blank to keep" : "";
    by("clear").checked = false;
    by("clear-row").hidden = !view.password_saved;
    by("power-note").hidden = view.power_capable;
    by("power_on").disabled = by("power_off").disabled = !view.power_capable;
    by("owner").textContent = view.owner === "wsjtz" ? "WSJT-Z is assigned to this radio." :
      "Assign WSJT-Z to this radio before its program timers or MQTT program commands run.";
    by("connection").hidden = !cfg.mqtt;
    topics();
    status(view);
    by("controls").disabled = false;
  }
  async function refresh() {
    try {
      const view = await call("get");
      if (revision === undefined) { render(view); say(""); } else status(view);
    } catch (e) { say(e.message || "Could not read automation settings.", true); }
  }
  by("settings-form").onsubmit = async e => {
    e.preventDefault();
    const payload = { revision, port: Number(by("port").value) };
    payload.digital_mode = by("digital_mode").value;
    payload.band = by("band").value;
    payload.levels = {};
    for (const input of by("level-controls").querySelectorAll("[data-level]")) {
      if (input.value !== "") payload.levels[input.dataset.level] = Number(input.value);
    }
    for (const k of fields) payload[k] = by(k).value;
    for (const k of switches) payload[k] = by(k).checked;
    if (by("clear").checked || by("password").value) payload.password = by("clear").checked ? "" : by("password").value;
    by("controls").disabled = true;
    say("Saving…");
    try { render(await call("set", payload)); say("Automation saved."); }
    catch (err) { say(err.message || "Could not save automation.", true); }
    finally { by("controls").disabled = false; }
  };
  by("startup_mode").onchange = startupHint;
  by("mqtt").onchange = () => { by("connection").hidden = !by("mqtt").checked; };
  by("tls").onchange = () => {
    if (by("port").value === (by("tls").checked ? "1883" : "8883")) by("port").value = by("tls").checked ? "8883" : "1883";
  };
  by("prefix").oninput = topics;
  by("refresh").onclick = refresh;
  if (valid) {
    by("radio-name").textContent = radio;
    refresh();
  } else {
    by("refresh").disabled = true;
    say("Choose a radio from the Radio desk.", true);
  }
})();
