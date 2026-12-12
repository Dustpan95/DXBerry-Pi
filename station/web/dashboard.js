/* DXBerry page, the station dashboard (applications spec section 5.1): who is on the air, one card
 * per radio with the program it runs, the recent contacts and the station's links. Loaded after
 * dxberry.js, settings.js and updates.js and shares their global scope, so every top-level name here
 * starts with dash or DASH_ (plus the one state object, dashboard). It draws from the last
 * dxberry-status report; its actions are dxberry-app start|stop and dxberry.js's claim and release. */
"use strict";

const DASH_SCREEN = "/screen#";
// a program's state on a radio, in words, with its badge
const DASH_STATES = { running: ["Running", "good"], starting: ["Starting", "warn"], stopped: ["Stopped", "warn"], failed: ["Failed", "bad"],
  unplugged: ["Unplugged", "warn"] };
// the update jobs that stop or change a program (its radios wait for them)
const DASH_APP_JOBS = ["app", "app-install", "app-remove"];
const DASH_LOGBOOKS = { wavelog: "Wavelog", cloudlog: "Cloudlog" };

// skew: the Pi's clock minus the browser's (ms), taken when a new report arrives (generated is that
// report's time, to the millisecond); timer: what ticks the two clocks - first a timeout to the
// Pi's next second, then one 1 s interval, made once and kept across redraws (it ticks whichever
// clock elements are current); utc/local: those elements; switching: the radio the Switch program
// dialog is open for.
// rig: radio -> the last live state from a rig event; owners: radio -> the owner from the radio API
// (null: nobody); watched: the radios this socket has been told to watch at the dashboard level.
const dashboard = { skew: 0, generated: null, timer: null, utc: null, local: null, switching: null, rig: {}, owners: {}, audio: {}, watched: new Set(), ownersAt: 0 };

// ---- the live frequency and the owner line ----------------------------------------------------
// dashLiveFreq N FALLBACK: the radio's frequency and mode as the last rig event has them
function dashLiveFreq(n, fallback) {
  const st = dashboard.rig[n];
  if (st && st.connected && st.answering === false) return "not answering";
  if (!st || !st.connected || !(st.freq > 0)) return fallback;
  return `${window.dxbVFO.formatFreq(st.freq)} Hz${st.mode ? " " + st.mode : ""}`;
}

function dashOwnerText(n) {
  return n in dashboard.owners ? window.dxbVFO.ownerLine(dashboard.owners[n]) : DASH;
}

// a rig event changes the text of the card in place; nothing is redrawn
function dashOnRig(m) {
  if (!m || !m.data || typeof m.radio !== "string") return;
  dashboard.rig[m.radio] = m.data;
  for (const e of document.querySelectorAll("[data-live-freq]")) {
    if (e.dataset.liveFreq === m.radio) e.textContent = dashLiveFreq(m.radio, e.dataset.was || DASH);
  }
}

// dashWatch: ask the station for dashboard-level rig events for every listed radio. On a radio's
// own page that page asks for more, so the dashboard asks for nothing there.
function dashWatch(names) {
  if (!dxb.events || !dxb.events.send || (window.dxbVFO && window.dxbVFO.onRadioPage())) return;
  for (const n of names) {
    if (dashboard.watched.has(n) || !DASH_RADIO_RE.test(n)) continue;
    if (dxb.events.send({ type: "watch", radio: n, level: "dashboard" })) dashboard.watched.add(n);
  }
}

function dashLoadOwners(names, force) {
  if (!dxb.api || (window.dxbVFO && window.dxbVFO.onRadioPage())) return;
  // a status report arrives every few seconds; the owners are asked for at most every 8 s
  if (!force && Date.now() - dashboard.ownersAt < 8000) return;
  dashboard.ownersAt = Date.now();
  for (const n of names) {
    if (!DASH_RADIO_RE.test(n)) continue;
    dxb.api("GET", `/api/radio/${n}`).then(j => {
      if (!j || j.ok === false) return;
      if (j.audio && j.radio) dashboard.audio[n] = {owner:j.radio.owner, available:j.audio.available};
      const was = JSON.stringify(dashboard.owners[n]);
      dashboard.owners[n] = j.owner || null;
      if (JSON.stringify(dashboard.owners[n]) !== was) {
        for (const e of document.querySelectorAll("[data-live-owner]")) if (e.dataset.liveOwner === n) e.textContent = dashOwnerText(n);
      }
    });
  }
}

// the radio names the station accepts on /api/radio (wider than NAME_RE, which names programs' radios)
const DASH_RADIO_RE = /^[a-z][a-z0-9-]{0,31}$/;


// ---- reading the report ---------------------------------------------------------------------
function dashPrograms(s) {
  return s && s.apps && s.apps.ok && Array.isArray(s.apps.programs) ? s.apps.programs : [];
}

function dashProgram(s, name) {
  return dashPrograms(s).find(p => p.name === name) || null;
}

// dashState S NAME X: the state of the program on radio NAME (running, starting, stopped, failed,
// unplugged), or null when it cannot be told.
function dashState(s, n, x) {
  if (!x.owner) return null;
  if (!x.present) return "unplugged";
  const p = dashProgram(s, x.owner);
  const here = p && (p.sessions || []).find(q => q.radio === n);
  if (here) return here.state;
  if (x.owner === "graywolf" && s.graywolf && s.graywolf.ok) {
    const a = s.graywolf.active;
    return a === "active" ? "running" : a === "failed" ? "failed" : a === "activating" ? "starting" : "stopped";
  }
  return null;
}

// dashJobFor APP: the running update job that installs, updates or removes APP, or null.
function dashJobFor(app) {
  const j = updates.job && updates.job.job;
  return j && j.state === "running" && DASH_APP_JOBS.includes(j.kind) && j.name === app ? j : null;
}

function dashLogbookUrl(lb) {
  if (/^http:\/\/(127\.0\.0\.1|localhost):8083\/?$/.test(lb.url || "")) {
    return (lb.local && lb.local.web) || `https://${location.hostname}:8082/`;
  }
  return /^https?:\/\//.test(lb.url || "") ? lb.url : null;
}

function dashLogbookName(lb) {
  if (/^http:\/\/(127\.0\.0\.1|localhost):8083\/?$/.test(lb.url || "")) return "this Pi's Wavelog";
  const host = /^https?:\/\/([^/]+)/.exec(lb.url || "");
  return `${DASH_LOGBOOKS[lb.type] || "A logbook"}${host ? " at " + host[1] : ""}`;
}

const dashPlural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// ---- the station strip ------------------------------------------------------------------------
function dashTick() {
  const d = new Date(Date.now() + dashboard.skew);
  const p = v => String(v).padStart(2, "0");
  if (dashboard.utc) dashboard.utc.textContent = `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}`;
  if (dashboard.local) dashboard.local.textContent = `${p(d.getHours())}:${p(d.getMinutes())}`;
}

// Decode the center of a Maidenhead field, square, subsquare or extended square.
function dashGridCenter(grid) {
  const g = String(grid || "").toUpperCase();
  if (!/^[A-R]{2}(?:[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?)?$/.test(g)) return null;
  let lon = -180, lat = -90, width = 360, height = 180;
  const sizes = [18, 10, 24, 10];
  for (let pos = 0; pos < g.length; pos += 2) {
    const size = sizes[pos / 2];
    const base = size === 10 ? 48 : 65;
    width /= size;
    height /= size;
    lon += (g.charCodeAt(pos) - base) * width;
    lat += (g.charCodeAt(pos + 1) - base) * height;
  }
  return { lat: lat + height / 2, lon: lon + width / 2 };
}

const dashAtlas = { grid: null, plate: null };

function dashLocator(grid) {
  if (dashAtlas.plate && dashAtlas.grid === grid) return dashAtlas.plate;
  const point = dashGridCenter(grid);
  const canvas = point ? el("canvas", { width: 432, height: 432, "aria-hidden": "true" }) : null;
  const plate = el("div", { class: "dash-atlas", "aria-hidden": "true" }, canvas);
  dashAtlas.grid = grid;
  dashAtlas.plate = plate;
  if (canvas?.getContext) {
    import("./station-atlas.js").then(module => module.paintGlobe(canvas, point))
      .then(() => plate.classList.add("is-projected")).catch(() => {});
  }
  return plate;
}

function dashStrip(s, channels = 0) {
  const st = s.station && s.station.ok ? s.station : null;
  const call = st ? st.callsign : "";
  const radios = s.radios && s.radios.ok ? Object.keys(s.radios.radios || {}).length : null;
  const problems = Object.keys(s).filter(k => s[k] && typeof s[k] === "object" && s[k].ok === false);
  const health = problems.length ? badge(dashPlural(problems.length, "problem", "problems"), "bad") : badge("Station healthy", "good");
  const grid = st && st.grid;
  const point = dashGridCenter(grid);
  const coordinate = (value, positive, negative) => `${Math.abs(value).toFixed(2)}° ${value < 0 ? negative : positive}`;
  dashboard.utc = el("span", { class: "dash-clock", id: "dash-utc" });
  dashboard.local = el("span", { class: "dash-clock", id: "dash-local" });
  return el("div", { class: "card dash-strip" + (call ? "" : " no-call") },
    el("div", { class: "dash-welcome" },
      el("div", { class: "dash-call-label" }, el("span", { class: "dash-caption" }, "Station callsign")),
      el("h2", { id: "dashboard-title" }, call || "Station overview"),
      st && !call ? el("p", { class: "muted hint" }, "Set CALLSIGN in dxberry.txt to see it here.") : null,
      el("div", { class: "dash-facts" }, health, radios === null ? null : dashPlural(radios, "radio", "radios"),
        channels ? dashPlural(channels, "APRS channel", "APRS channels") : null),
      problems.length ? el("p", { class: "muted hint" }, "Some station details could not be read.") : null),
    dashLocator(grid),
    el("div", { class: "dash-grid-readout" }, el("span", { class: "dash-caption" }, "Maidenhead locator"),
      el("strong", {}, grid || "Unavailable"),
      point ? el("span", { class: "dash-position", title: "Approximate center of the grid square" },
        `${coordinate(point.lat, "N", "S")} · ${coordinate(point.lon, "E", "W")}`) : null),
    el("div", { class: "dash-clocks" },
      el("div", {}, el("span", { class: "muted" }, "UTC"), dashboard.utc),
      el("div", {}, el("span", { class: "muted" }, "Local"), dashboard.local)));
}

// ---- one card per radio -----------------------------------------------------------------------
function dashGraywolfChannels(radios, channels) {
  const owners = Object.keys(radios).filter(n => radios[n].owner === "graywolf");
  const byRadio = new Map();
  const remaining = new Set(channels);
  // Exact registry names take priority over display labels. Ambiguous channels stay visible.
  for (const nameOf of [n => n, n => radios[n].label]) {
    const available = owners.filter(n => !byRadio.has(n));
    for (const n of available) {
      const name = nameOf(n);
      if (!name || available.filter(other => nameOf(other) === name).length !== 1) continue;
      const matches = [...remaining].filter(ch => ch.name === name);
      if (matches.length === 1) {
        byRadio.set(n, matches[0]);
        remaining.delete(matches[0]);
      }
    }
  }
  return { byRadio, remaining };
}

function dashChannelCard(s, ch) {
  const name = ch.name || `Channel ${ch.id}`;
  return el("section", { class: "card dash-radio dash-channel", "aria-label": `APRS channel ${name}` },
    el("h3", {}, name), kv([["Program", "Graywolf APRS"], ["Channel", ch.enabled === false ? "Disabled" : "Enabled"],
      ["Frames heard", num(ch.rx_frames)], ["Frames sent", num(ch.tx_frames)]]),
    el("div", { class: "actions" }, dashOpenLink(s, `channel-${ch.id}`, {owner: "graywolf"})));
}

function dashGraywolfLine(g, c) {
  if (!g || !g.ok || !g.api_ok) return (g && g.api_error) || DASH;
  const bits = [];
  if (c && c.enabled === false) bits.push("Disabled");
  if (c) bits.push(`Heard ${num(c.rx_frames)}`, `sent ${num(c.tx_frames)}`);
  if (g.igate) bits.push(`${num(g.igate.rf_to_is_gated)} gated to APRS-IS`);
  return bits.join(" · ") || DASH;
}

function dashProgramUrl(open) {
  if (!open || open.kind !== "url") return null;
  const path = open.path == null ? "/" : String(open.path);
  if (!/^\d{1,5}$/.test(String(open.port)) || Number(open.port) < 1 || Number(open.port) > 65535 ||
      !/^\/[A-Za-z0-9._~/-]*$/.test(path)) return null;
  return `https://${location.hostname}:${open.port}${path}`;
}

function dashOpenLink(s, n, x, label, context = "dash") {
  const a = (href, text, rel) => el("a", { class: "btn small primary", href, target: "_blank", rel, "data-key": `${context}:${n}:open` }, text);
  if (x.owner === "graywolf") {
    return a(`http://${location.hostname}:${(s.graywolf && s.graywolf.web_port) || 8080}/`, "Open Graywolf", "noopener noreferrer");
  }
  const p = dashProgram(s, x.owner);
  const o = (p && p.open) || { kind: "screen" };
  if (x.owner === "mercurygw" && DASH_RADIO_RE.test(n)) return a(`/gateway.html?radio=${n}`, "Open gateway", "noopener");
  if (o.kind === "url") {
    const href = dashProgramUrl(o);
    if (href && x.owner === "pat" && NAME_RE.test(n)) return a("/winlink.html?radio="+encodeURIComponent(n), "Open Winlink Mail", "noopener");
    return href ? a(href, `Open ${label}`, "noopener") : null;
  }
  if (!PROGRAM_RE.test(x.owner) || !NAME_RE.test(n)) return null;
  return a(DASH_SCREEN + `${x.owner}-${n}`, `Open ${label}`, "noopener");
}

// dashNamesOk RADIO [PROGRAM]: the names are fit to go into a command's arguments; otherwise a
// notice says so and nothing runs.
function dashNamesOk(n, app) {
  if (NAME_RE.test(n) && (app === undefined || PROGRAM_RE.test(app))) return true;
  notice(`${n}${app === undefined ? "" : " / " + app} is not a valid radio or program name, so nothing was changed.`, "bad");
  return false;
}

// dashAppAction NAME VERB LABEL: dxberry-app start|stop for radio NAME; the radio stays the program's.
function dashAppAction(n, verb, label, expected) {
  if (!dashNamesOk(n)) return;
  pending[n] = verb === "stop" ? `Stopping ${label}` : `Starting ${label}`;
  show();
  dxb.run(expected && verb === "start" ? [APP, "start-expected", n, expected, "--json"] : [APP, verb, n, "--json"]).then(() => {
    delete pending[n];
    notice(verb === "stop" ? `${label} stopped on ${n}.` : `${label} started on ${n}.`, "good");
    refresh(true);
  }, ex => {
    delete pending[n];
    // 9: the program did not start (its own reason is under Services)
    if (verb === "start" && ex && ex.exit_status === 9) notice(`${label} did not start on ${n}; see Services.`, "bad");
    else failure(verb === "stop" ? `Stopping ${label} on ${n}` : `Starting ${label} on ${n}`, ex, APP_EXITS);
    show();
    refresh(true);
  });
}

function dashHasPower(cat, model, control) {
  return !!cat && [1035, 1036].includes(model) && (!control || control === "hamlib");
}

function dashPowerControls(n, label, view, busy = false, why = "") {
  const id = `${view}-power-${n}`;
  function markBusy(on) {
    const group = document.getElementById(id);
    if (group) for (const b of group.querySelectorAll("button")) b.disabled = on;
  }
  return el("div", { id, class: "actions dash-power", role: "group", "aria-label": "Transceiver power" },
    ["on", "off"].map(action => btn(`Power ${action}`, () => dashPower(n, label, action, markBusy), {
      key: `${view}:${n}:power-${action}`, aria: `Power ${action} ${label}`, disabled: busy || !!pending[n], title: why
    })));
}

function dashPower(n, label, action, markBusy) {
  if (!dashNamesOk(n) || pending[n]) return;
  const run = () => {
    if (pending[n]) return;
    markBusy(true);
    pending[n] = `Requesting power ${action} for ${label}`;
    show();
    dxb.run([RADIO, "power", n, action, "--json"]).then(out => {
      const state = JSON.parse(out).state;
      if (state === action) notice(`${label} reports power ${state}.`, "good");
      else if (state === "on" || state === "off") notice(`${label} still reports power ${state}.`, "warn");
      else notice(`Power ${action} requested. ${label} has not confirmed its state.`, "warn");
    }).catch(ex => failure(`Power ${action} for ${label}`, ex, RADIO_EXITS)).finally(() => {
      delete pending[n];
      markBusy(false);
      refresh(true);
      show();
    });
  };
  if (action === "off") confirmThen(`Power off ${label}?`, "The transceiver will stop receiving. Its current program may lose contact with the radio.", "Power off radio", run);
  else run();
}

function dashRadioCard(s, n, x, channel) {
  const r = s.radios;
  const label = x.owner ? appLabel(r, x.owner) : "";
  const job = x.owner ? dashJobFor(x.owner) : null;
  const busyText = pending[n] || (job ? `${label} is being ${job.kind === "app-remove" ? "removed" : "updated"}` : null);
  const why = busyText ? "Wait for the change shown on this card to finish" : null;
  const state = dashState(s, n, x);
  const [stText, stKind] = DASH_STATES[state] || [state || DASH, "muted"];
  const rows = [];
  let dial = null;
  if (x.cat) {
    const reading = freq(x.freq, x.mode);
    const was = reading === DASH ? "No CAT reading" : reading;
    dial = el("div", { class: "dash-dial" }, el("span", { class: "dash-caption" }, "Dial frequency"),
      el("strong", { "data-live-freq": n, "data-was": was }, dashLiveFreq(n, was)));
    rows.push(["Transmitter", el("span", { "data-live-owner": n }, dashOwnerText(n))]);
  }
  rows.push(["Program", x.owner ? [label, " ", badge(stText, stKind)] : "No program"]);
  rows.push(["Interface", parts(x)]);
  if (x.owner === "graywolf") rows.push(["APRS", dashGraywolfLine(s.graywolf, channel)]);
  const acts = [];
  const options = [];
  // no Open while a job installs, updates or removes the program
  if (x.owner && state === "running" && !job) acts.push(dashOpenLink(s, n, x, label));
  if (x.cat && DASH_RADIO_RE.test(n)) {
    acts.push(el("a", { class:"btn small", href:"/radio-monitor#" + n, target:"_blank", rel:"noopener",
      "data-key":"dash:" + n + ":meters", "aria-label":"Radio status for " + (x.label || n) }, "Radio status"));
  }
  if (x.owner === "fldigi" && state === "running" && !job && DASH_RADIO_RE.test(n)) {
    acts.push(el("a", { class: "btn small", href: `/fldigi.html?radio=${n}` }, "Digital operating desk"));
  }
  if (x.owner === "wsjtx" && DASH_RADIO_RE.test(n)) {
    acts.push(el("a", { class: "btn small", href: `/radio/${encodeURIComponent(n)}#wsjtx-status`, "data-key": `dash:${n}:program-status`, "aria-label": `WSJT-X status for ${n}` }, "WSJT-X status"));
  }
  if (x.cat && DASH_RADIO_RE.test(n)) acts.push(el("a", { class: "btn small", href: `/radio/${n}`, "data-key": `dash:${n}:vfo`, "aria-label": `Open the VFO page of ${n}` }, "Open VFO"));
  if (DASH_RADIO_RE.test(n)) acts.push(el("a", { class: "btn small", href: `/automation.html?radio=${n}`, "data-key": `dash:${n}:automation`, "aria-label": `Automation for ${n}` }, "Automation"));
  if (DASH_RADIO_RE.test(n) && x.audio && dashProgram(s, "fldigi")?.installed) {
    options.push(el("a", { class: "btn small", href: `/fldigi-images.html?radio=${n}` }, "Received fldigi images"));
  }
  if (x.owner !== "mercurygw" && x.cat && x.audio && DASH_RADIO_RE.test(n) && dashProgram(s, "mercurygw")?.installed) {
    options.push(el("a", { class: "btn small", href: `/gateway.html?radio=${n}` }, "Mercury gateway settings"));
  }
  // Listen opens the radio's page, which starts the audio at the first tap there (#listen; a
  // browser plays sound only from a gesture on the page itself). Graywolf holds its radio's sound
  // card directly, so such a radio has no browser audio.
  const audio = dashboard.audio[n];
  const directAudio = x.audio && state === "running" && (audio && audio.owner === x.owner
    ? audio.available === false : ["wsjtx", "wsjtz", "hfpacket", "pat", "linbpq", "ardopmesh"].includes(x.owner));
  if (directAudio) rows.push(["Audio", el("a", {href:"/help.html#sound"}, "Browser audio unavailable · help")]);
  if (x.audio && x.present && x.owner !== "graywolf" && !directAudio && DASH_RADIO_RE.test(n)) {
    acts.push(el("a", { class: "btn small", href: `/radio/${n}#listen`, "data-key": `dash:${n}:listen`, "aria-label": `Listen to ${n}` }, "Listen"));
  }
  const flrig = dashProgram(s, "flrig");
  if (x.rig && x.rig.control === "flrig" && flrig && flrig.installed && NAME_RE.test(n)) {
    acts.push(el("a", { class: "btn small", href: DASH_SCREEN + `flrig-${n}`, target: "_blank", rel: "noopener", "data-key": `dash:${n}:flrig` }, "Open flrig"));
  }
  if (x.owner) {
    options.push(btn("Switch program", () => dashSwitchOpen(n), { key: `dash:${n}:switch`, aria: `Switch the program on ${n}`, disabled: !!busyText, title: why }));
    if (perRadioProgram(x.owner)) {
      if (state === "running" || state === "starting") {
        options.push(btn("Stop", () => dashAppAction(n, "stop", label), { key: `dash:${n}:stop`, aria: `Stop ${label} on ${n}`, disabled: !!busyText, title: why }));
      } else if (state) {
        acts.unshift(btn("Start", () => dashAppAction(n, "start", label), { cls: "primary", key: `dash:${n}:start`, aria: `Start ${label} on ${n}`,
          disabled: !!busyText || !x.present, title: why || (x.present ? null : "Plug the radio in first") }));
      }
    }
  } else {
    acts.push(btn("Choose a program", () => dashSwitchOpen(n), { cls: "primary", key: `dash:${n}:choose`, aria: `Choose a program for ${n}`, disabled: !!busyText, title: why }));
  }
  const power = NAME_RE.test(n) && dashHasPower(x.cat, x.rig?.model, x.rig?.control)
    ? dashPowerControls(n, x.label || n, "dash", !!busyText, why) : null;
  options.push(btn("Radio settings", () => openRadioForm(n), { key: `dash:${n}:settings`, aria: `Settings of ${n}`, disabled: !!busyText, title: why }));
  // the radio's settings changed while the program ran: it takes them at its next start (ruling 7)
  const prog = x.owner ? dashProgram(s, x.owner) : null;
  const here = prog ? (prog.sessions || []).find(q => q.radio === n) : null;
  const rewire = state === "running" && here && here.rewire_pending === true;
  return el("section", { class: "card dash-radio", "data-radio": n, "aria-label": `Radio ${n}` },
    el("h3", {}, el("span", { class: "radio-emblem", "aria-hidden": "true" }), x.label || n, x.label ? el("span", { class: "muted" }, ` ${n}`) : null),
    busyText ? el("p", {}, badge(busyText + "…", "warn")) : null,
    rewire ? el("p", { class: "hint" }, badge(`Restart ${label} to use the new radio settings`, "warn")) : null,
    dial, power, kv(rows),
    el("div", { class: "actions" }, acts),
    el("details", { id: `dash-options-${n}`, class: "dash-options", open: document.getElementById(`dash-options-${n}`)?.open },
      el("summary", { "data-key": `dash:${n}:options` }, "Radio controls"), el("div", { class: "actions" }, options)));
}

// ---- the Switch program dialog ------------------------------------------------------------------
function dashSwitchOpen(n) {
  const r = last.radios;
  const x = r.radios[n];
  const state = dashState(last, n, x);
  dashboard.switching = n;
  const opts = [["", "No program"]];
  for (const a of r.apps || []) {
    if (a.installed === false) continue;
    let text = a.label;
    if (a.name === x.owner) text += state === "running" || state === "starting" ? " (running now)" : " (chosen now)";
    const p = dashProgram(last, a.name);
    const elsewhere = p && p.single_copy ? (p.sessions || []).map(q => q.radio).filter(q => q !== n) : [];
    if (elsewhere.length) text += ` (on ${elsewhere.join(", ")} now; it runs on one radio at a time)`;
    opts.push([a.name, text]);
  }
  const sel = choice("sw-app", opts, x.owner || "");
  for (const o of sel.options) {
    const p = dashProgram(last, o.getAttribute("value"));
    if (p && p.single_copy && (p.sessions || []).some(q => q.radio !== n)) o.setAttribute("disabled", "");
  }
  document.getElementById("switch-dialog-title").textContent = x.owner ? `Switch the program on ${n}` : `Choose a program for ${n}`;
  document.getElementById("switch-fields").replaceChildren(
    field("Program", "sw-app", sel, "What stops first is said before anything changes."),
    el("p", {}, btn("Install more…", dashInstallMore, { cls: "link", key: "dash:switch:more" })));
  document.getElementById("switch-dialog").showModal();
}

// dashToPrograms: the page scrolls to the Programs section (Install more…, Set up the logbook).
function dashToPrograms() {
  if (location.hash !== "#programs") location.hash = "#programs";
  const p = document.getElementById("programs");
  if (p && p.scrollIntoView) p.scrollIntoView({ behavior: "smooth", block: "start" });
}

function dashInstallMore() {
  dashboard.switching = null;
  document.getElementById("switch-dialog").close();
  dashToPrograms();
}

function dashSwitchSave(e) {
  e.preventDefault();
  const n = dashboard.switching;
  const value = document.getElementById("sw-app").value;
  dashboard.switching = null;
  document.getElementById("switch-dialog").close();
  const x = last && last.radios && last.radios.radios[n];
  if (!x) return;
  if (value === (x.owner || "")) { notice(`${n}: nothing changed.`, "good"); return; }
  if (!dashNamesOk(n, value || undefined)) return;
  if (!value) { release(n); return; }
  const app = (last.radios.apps || []).find(a => a.name === value);
  if (app) giveTo(n, app);
}

// ---- recent contacts and the station box --------------------------------------------------------
function dashTime(t) {
  const m = /^(\d{4}-\d\d-\d\d)T(\d\d:\d\d)/.exec(t || "");
  return m ? `${m[1]} ${m[2]}` : t || DASH;
}

function dashRecent(s) {
  const kids = [el("h2", {}, "Recent contacts")];
  const a = s.apps;
  const lb = a && a.ok ? a.logbook || {} : null;
  const rec = a && a.ok ? a.recent || {} : null;
  if (!a || !a.ok) kids.push(el("p", { class: "error" }, (a && a.error) || "The logbook could not be read."));
  else if (lb.error) kids.push(el("p", { class: "error" }, lb.error));
  else if (!lb.configured) {
    kids.push(el("p", { class: "muted" }, "No logbook yet. Set one up under Programs → Logbook."),
      el("div", { class: "actions" }, btn("Set up the logbook", dashToPrograms, { cls: "primary", key: "dash:logbook:setup" })));
  }
  else if (rec.ok !== true) kids.push(el("p", { class: "error" }, rec.error || "The recent contacts could not be read."));
  else if (!(rec.contacts || []).length) kids.push(el("p", { class: "muted" }, "No contacts in the logbook yet."));
  else {
    kids.push(table(["UTC", "Call", "Band", "Mode", "Sent", "Rcvd", "Grid"],
      rec.contacts.map(c => [dashTime(c.time_utc), c.call, c.band, c.mode, c.rst_sent, c.rst_rcvd, c.grid])));
  }
  const href = lb && lb.configured ? dashLogbookUrl(lb) : null;
  if (href) kids.push(el("div", { class: "actions" }, el("a", { class: "btn small", href, target: "_blank", rel: "noopener", "data-key": "dash:logbook" }, "Open the logbook")));
  return el("section", { class: "card dash-recent" }, kids);
}

function dashLogbookState(s) {
  const a = s.apps;
  if (!a || !a.ok) return DASH;
  const lb = a.logbook || {};
  if (lb.error) return lb.error;
  const bits = [lb.configured ? dashLogbookName(lb) : badge("not set", "muted")];
  if (lb.queue > 0) bits.push(" ", badge(`${dashPlural(lb.queue, "contact", "contacts")} waiting to be sent`, "warn"));
  if (lb.refused > 0) bits.push(" ", badge(`${dashPlural(lb.refused, "contact", "contacts")} refused by the logbook`, "bad"));
  return bits;
}

function dashStationBox(s) {
  const g = s.graywolf;
  const ig = g && g.ok && g.api_ok ? g.igate : null;
  const n = s.network;
  const how = n && n.ok ? ({ ETH: "Ethernet", WIFI: "WiFi", NONE: "no connection" }[n.state] || n.state) : null;
  return el("section", { class: "card dash-box" }, el("h2", {}, "Station"), kv([
    ["Logbook", dashLogbookState(s)],
    ["APRS-IS", ig ? [badge(ig.connected ? "connected" : "not connected", ig.connected ? "good" : "warn"), " ", ig.server] : (g && g.ok && g.api_error) || DASH],
    ["GPS", s.radios && s.radios.ok ? gps(s.radios.gps) : DASH],
    ["Version", s.release && s.release.ok && s.release.dxberry ? `DXBerry ${s.release.dxberry}` : DASH],
    ["Network", how ? [badge(how, n.state === "ETH" || n.state === "WIFI" ? "good" : "bad"), n.address ? ` ${n.address}` : ""] : DASH],
  ]));
}

// ---- drawing ------------------------------------------------------------------------------------
// dashRender S: the dashboard from report S. The clocks' offset is taken once per new report; the
// one 1 s interval is replaced with the nodes it ticks.
function dashRender(s) {
  const sec = document.getElementById("dashboard");
  if (!sec || !s) return;
  const a = document.activeElement;
  const focused = a && a.dataset ? a.dataset.key : undefined;
  if (s.generated !== dashboard.generated) {
    dashboard.generated = s.generated;
    const t = Date.parse(s.generated);
    dashboard.skew = Number.isNaN(t) ? 0 : t - Date.now();
  }
  const radios = s.radios && s.radios.ok ? s.radios.radios || {} : {};
  const names = Object.keys(radios);
  const setup = document.getElementById("first-run");
  if (setup) {
    setup.hidden = !s.radios?.ok || !!names.length;
    if (!setup.hidden) {
      const count = s.radios.candidates?.length || 0;
      setup.replaceChildren(
        el("div", {}, el("span", {class:"dash-caption"}, "First steps"),
          el("h2", {}, count ? "Register your interface" : "Connect your first radio"),
          el("p", {}, count ? dashPlural(count, "USB interface detected", "USB interfaces detected") +
            ". Open Station and choose Add beside the matching USB port." :
            "Plug a USB radio or sound card into the Pi. Allow up to 30 seconds for it to appear in Station."),
          el("div", {class:"actions"},
            el("a", {class:"btn primary", href:"#cards", "data-key":"setup:radio"}, "Open Station"),
            el("a", {href:"/help.html#start", "data-key":"setup:help"}, "Setup guide"))),
        el("ol", {}, el("li", {}, "Check audio and radio control with transmit disabled."),
          el("li", {}, "Install a program from ", el("a",{href:"#programs"},"Programs"), "."),
          el("li", {}, "Return here to choose it on the radio and check reception.")));
    }
  }
  const channels = dashGraywolfChannels(radios, s.graywolf?.api_ok ? s.graywolf.channels || [] : []);
  document.getElementById("dash-identity").replaceChildren(dashStrip(s, channels.remaining.size));
  const cards = names.map(n => dashRadioCard(s, n, radios[n], channels.byRadio.get(n)));
  for (const ch of channels.remaining) cards.push(dashChannelCard(s, ch));
  if (!cards.length) cards.push(el("p", { class: "card muted" },
    s.radios && s.radios.ok ? "No radios configured. Open Station → Radios to add an interface." : "Radio status unavailable."));
  document.getElementById("dash-instruments").replaceChildren(...cards);
  document.getElementById("dash-summary").replaceChildren(dashRecent(s), dashStationBox(s));
  dashPreviewUpdate(s, radios);
  dashTick();
  dashWatch(names);
  dashLoadOwners(names);
  if (dashboard.timer === null) {
    // the first tick lands on the Pi's next whole second, then one tick a second
    dashboard.timer = setTimeout(() => {
      dashTick();
      dashboard.timer = setInterval(dashTick, 1000);
    }, 1000 - (((Date.now() + dashboard.skew) % 1000) + 1000) % 1000);
  }
  if (focused) {
    const again = [...sec.querySelectorAll("[data-key]")].find(e => e.dataset.key === focused);
    if (again && again !== document.activeElement) again.focus({ preventScroll: true });
  }
}

// Keep the framebuffer outside status redraws. Only a visible dashboard holds a shared viewer.
const dashPreview = { choices: [], selected: "", key: "", revision: 0, viewer: null, visible: true, signature: null, standby: "No program window is running." };

function dashPreviewMessage(state, message) {
  const status = document.getElementById("preview-state");
  status.textContent = state;
  status.dataset.state = state;
  const note = document.getElementById("preview-note");
  note.textContent = message;
  note.hidden = !message;
  document.getElementById("preview-surface").hidden = !!message;
  const retry = document.getElementById("preview-retry");
  if (retry) retry.hidden = state !== "Unavailable";
}

async function dashPreviewConnect(retry = false) {
  const item = dashPreview.choices.find(c => c.session === dashPreview.selected);
  const key = item && !document.hidden && dashPreview.visible ? item.session : "";
  if (!retry && key === dashPreview.key) return;
  const revision = ++dashPreview.revision;
  dashPreview.key = key;
  if (dashPreview.viewer) dashPreview.viewer.disconnect();
  dashPreview.viewer = null;
  const surface = document.getElementById("preview-surface");
  surface.replaceChildren();
  if (!key) {
    dashPreviewMessage(item ? "Paused" : "Standby", item ? "Preview paused." : dashPreview.standby);
    return;
  }
  dashPreviewMessage("Connecting", "Opening program preview…");
  const failed = () => {
    if (revision === dashPreview.revision) dashPreviewMessage("Unavailable", "Program preview unavailable.");
  };
  try {
    const { default: RFB } = await import("./vendor/novnc/core/rfb.js");
    if (revision !== dashPreview.revision) return;
    const viewer = new RFB(surface, dxb.ws("/api/vnc/" + key), { shared: true });
    dashPreview.viewer = viewer;
    viewer.viewOnly = true;
    viewer.focusOnClick = false;
    viewer.resizeSession = false;
    viewer.scaleViewport = true;
    viewer.addEventListener("connect", () => {
      if (revision === dashPreview.revision) dashPreviewMessage("Live", "");
    });
    viewer.addEventListener("disconnect", () => {
      if (revision === dashPreview.revision) dashPreview.viewer = null;
      failed();
    });
    viewer.addEventListener("securityfailure", failed);
    viewer.addEventListener("credentialsrequired", () => { viewer.disconnect(); failed(); });
  } catch { failed(); }
}

function dashPreviewUpdate(s, radios) {
  const choices = [];
  const stopped = [];
  for (const [n, radio] of Object.entries(radios)) {
    const p = dashProgram(s, radio.owner);
    if (!p || p.name === "graywolf" || (p.open && p.open.kind !== "screen") ||
        !PROGRAM_RE.test(p.name) || !NAME_RE.test(n)) continue;
    const state = dashState(s, n, radio);
    if (state === "stopped") stopped.push(p.label || p.name);
    if (state !== "running") continue;
    choices.push({ session: p.name + "-" + n, label: (p.label || p.name) + " · " + (radio.label || n) });
  }
  dashPreview.standby = stopped.length === 1
    ? `${stopped[0]} is stopped. Start it from the radio desk to see its window here.`
    : "No program window is running.";
  const signature = JSON.stringify([choices, choices.length ? "" : dashPreview.standby]);
  if (signature === dashPreview.signature) return;
  dashPreview.signature = signature;
  dashPreview.choices = choices;
  if (!choices.some(c => c.session === dashPreview.selected)) dashPreview.selected = choices[0]?.session || "";
  const tools = document.getElementById("preview-tools");
  if (!choices.length) {
    tools.replaceChildren(el("a", { href: "#programs" }, "Browse programs"));
  } else {
    const link = el("a", { href: DASH_SCREEN + dashPreview.selected, target: "_blank", rel: "noopener" }, "Open full screen");
    const selector = choices.length === 1 ? el("strong", {}, choices[0].label)
      : el("select", { "aria-label": "Program to preview", onchange: e => {
        dashPreview.selected = e.target.value;
        link.href = DASH_SCREEN + dashPreview.selected;
        dashPreviewConnect();
      } }, choices.map(c => el("option", { value: c.session, selected: c.session === dashPreview.selected }, c.label)));
    tools.replaceChildren(selector, el("button", { id: "preview-retry", class: "btn small", type: "button", hidden: true,
      onclick: () => dashPreviewConnect(true) }, "Retry preview"), link);
  }
  dashPreviewConnect(true);
}

function dashInit() {
  const monitor = document.querySelector(".dash-monitor");
  if (monitor && window.IntersectionObserver) {
    dashPreview.visible = false;
    new IntersectionObserver(entries => {
      dashPreview.visible = entries[0].isIntersecting;
      dashPreviewConnect();
    }).observe(monitor);
  }
  document.addEventListener("visibilitychange", () => dashPreviewConnect());

  document.getElementById("switch-form").addEventListener("submit", dashSwitchSave);
  document.getElementById("switch-cancel").addEventListener("click", () => { dashboard.switching = null; document.getElementById("switch-dialog").close(); });
  // a job starting or ending changes which radios wait for it
  updWatchers.push(() => { if (last) dashRender(last); });
  if (dxb.events && dxb.events.on) {
    dxb.events.on("rig", dashOnRig);
    // a new socket starts with no watches: ask again, and read the owners afresh
    dxb.events.onOpen(() => {
      dashboard.watched.clear();
      const names = last && last.radios && last.radios.ok ? Object.keys(last.radios.radios || {}) : [];
      dashWatch(names);
      dashLoadOwners(names, true);
    });
  }
  setInterval(() => {
    if (dxb.hidden || !last || !last.radios || !last.radios.ok) return;
    dashLoadOwners(Object.keys(last.radios.radios || {}));
  }, 10000);
}

dashInit();
