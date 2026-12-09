/* Background modem assignments. All radio changes go through the normal radio lock. */
"use strict";
const modemDesk = {radio:"", engines:null, loading:false, at:0, error:""};
const MODEM_APPS = [
  {id:"mercury", label:"Mercury HF", apps:[["mercurygw","Gateway, keyboard and Winlink"],["mercury","Mercury desktop"]]},
  {id:"ardop", label:"ARDOP", apps:[["pat","Winlink Mail"]]},
  {id:"meshardop", label:"ARDOP mesh modem", apps:[["ardopmesh","ARDOP Mesh Chat"]]},
  {id:"xara", label:"XARA HF", apps:[["varac","VarAC"],["xara","Receive monitor"]]},
  {id:"packet", label:"Dire Wolf", apps:[["hfpacket","HF APRS and AX.25 packet"],["linbpq","LinBPQ packet node and bulletin board"]]},
  {id:"freedata", label:"FreeDATA", apps:[["freedata","Messaging and files"]]},
  {id:"hfmodem", label:"Experimental HF modems", apps:[["hfmodem","Shrike, Brubru, Kestrel and Besra"]]},
  {id:"fldigi", label:"fldigi", apps:[["fldigi","Digital operating desk"],["hrrm","Ham Radio Relay Messenger"]]},
  {id:"js8call", label:"JS8Call", apps:[["js8call","JS8Call desktop"],["js8mail","JS8Mail relay mailbox"]]}
];

function modemInstalled(id) { return modemDesk.engines?.find(engine => engine.id === id); }

function modemInventory(force) {
  if (location.hash !== "#modems" || document.hidden || modemDesk.loading || (!force && Date.now() - modemDesk.at < 20000)) return;
  modemDesk.at = Date.now();
  modemDesk.loading = true;
  dxb.runJSON([APP, "modems", "--json"]).then(rows => {
    if (!Array.isArray(rows)) throw new Error("Invalid modem inventory");
    modemDesk.engines = rows;
    modemDesk.error = "";
  }).catch(() => {
    modemDesk.engines = null;
    modemDesk.error = "The installed modem versions could not be read.";
  }).finally(() => { modemDesk.loading = false; if (last) modemRender(last); });
}

function modemApp(s, n, radio, engine, app, title) {
  const p = dashProgram(s, app);
  const row = el("div", {class:"modem-app"}, el("strong", {}, title));
  const actions = el("div", {class:"actions"});
  const here = radio.owner === app;
  const manual = app === "varac" && (radio.wiring !== "full" || !["auto","receive"].includes(radio.varac_modem));
  const needsCAT = app === "mercurygw" && !radio.cat;
  const available = modemInstalled(engine.id)?.installed;
  if (app === "hfpacket" && radio.audio && dashProgram(s, "hfrelay")?.installed) {
    actions.append(el("a", {class:"btn small", href:"/hfrelay.html?radio=" + n}, "Relay desk"));
  }
  if (app === "mercurygw" && radio.cat && radio.audio && p?.installed) {
    actions.append(el("a", {class:"btn small", href:"/gateway.html?radio=" + n}, "Gateway desk"));
  }
  if ((app === "pat" || app === "mercurygw") && dashProgram(s, "pat")?.installed) {
    actions.append(el("a", {class:"btn small", href:"/winlink.html"}, "Mailbox"));
  }
  if (manual && p?.installed) actions.append(btn("Configure modem", () => openRadioForm(n), {key:"modem:varac:settings"}));
  const state = here && dashState(s, n, radio);
  const installed = p?.installed;
  const note = !p ? "Program status unavailable" : !installed ? "Program is not installed" : manual ?
    "This profile uses its own VarAC modem settings" : needsCAT ? "Gateway requires CAT on this radio" : !radio.audio ?
    "Assign a sound interface to this radio" : !radio.present ? "Radio interface disconnected" : here ?
    "Assigned · " + (state || "session status unavailable") : radio.owner ?
    "Radio assigned to " + appLabel(s.radios, radio.owner) : !available ? "Modem must be installed" : "Radio available";
  row.append(el("small", {class:"muted"}, note));
  if (here && state === "running" && app !== "mercurygw" && !manual) {
    const link = dashOpenLink(s, n, radio, p.label);
    if (link) actions.append(link);
  } else if (!here && !radio.owner && installed && available && radio.present && radio.audio && !needsCAT && !manual) {
    const go = () => radioAction(n, {busy:"Starting " + p.label, what:"Assigning " + n, done:p.label + " assigned to " + n + "."}, ["claim-free", n, app]);
    actions.append(btn("Assign and start", () => confirmThen("Start " + p.label + "?", "This assigns " + (radio.label || n) + " to " + p.label + " using its saved station settings.", "Assign and start", go),
      {key:"modem:" + n + ":" + app, disabled:!!pending[n] || !!dashJobFor(app) || progBusy()}));
  } else if (here && state === "stopped" && radio.present && available && !manual) {
    actions.append(btn("Start assigned program", () => dashAppAction(n, "start", p.label, app), {key:"modem:start:" + n, disabled:!!pending[n] || progBusy()}));
  }
  if (p && !installed) actions.append(el("a", {class:"btn small", href:"#programs"}, "Programs"));
  row.append(actions);
  return row;
}

function modemRender(s) {
  const section = document.getElementById("modems");
  if (!section || location.hash !== "#modems") return;
  modemInventory(false);
  const focus = section.contains(document.activeElement) && document.activeElement.dataset.key;
  const radios = s.radios?.ok ? Object.entries(s.radios.radios || {}).filter(([key]) => NAME_RE.test(key)) : [];
  const nodes = [el("h2", {id:"modems-title"}, "Modems")];
  if (!radios.length) {
    nodes.push(el("p", {}, s.radios?.ok ? "Add a radio interface in Station to see its modem choices." : "Waiting for the radio profiles."));
  } else {
    if (!radios.some(([key]) => key === modemDesk.radio)) modemDesk.radio = radios[0][0];
    const n = modemDesk.radio;
    const radio = s.radios.radios[n];
    const selector = el("select", {id:"modem-radio","data-key":"modem:radio",onchange:event => { modemDesk.radio = event.target.value; modemRender(s); }});
    for (const [key, rec] of radios) selector.append(el("option", {value:key}, rec.label || key));
    selector.value = n;
    nodes.push(el("div", {class:"modem-profile"}, el("div",{},el("label", {for:"modem-radio"}, "Radio"), selector),
      el("div", {}, el("small", {}, "Current assignment"), el("strong", {}, radio.owner ? appLabel(s.radios,radio.owner) : "Available")),
      el("div", {}, el("small", {}, "Audio interface"), el("strong", {}, radio.alsa_id || radio.kernel?.audio || (radio.audio ? "Configured" : "None")))));
    nodes.push(el("a", {class:"btn", href:"/station-planner.html?radio="+encodeURIComponent(n)}, "Assignment queue and mail schedule"));
    if (modemDesk.error) nodes.push(el("p", {class:"error"}, modemDesk.error));
    const cards = el("div", {class:"modem-grid"});
    for (const engine of MODEM_APPS) {
      const info = modemInstalled(engine.id);
      const version = !info ? "Inventory unavailable" : info.installed ? (info.version || "Installed · version unavailable") : "Not installed";
      const card = el("article", {class:"modem-card"}, el("header",{},el("h3",{},engine.label),el("span", {class:"muted"}, version)));
      const profiles = {xara:["xara","XARA HF"],packet:["packet300","connected packet"],ardop:["ardop","ARDOP"]};
      if (profiles[engine.id] && dashProgram(s,"pat")?.installed) {
        const [mode, title] = profiles[engine.id];
        card.append(el("a",{class:"btn small",href:"/winlink.html?radio="+encodeURIComponent(n)+"&modem="+mode},"Configure "+title+" for Winlink"));
      }
      for (const [app, title] of engine.apps) card.append(modemApp(s, n, radio, engine, app, title));
      cards.append(card);
    }
    nodes.push(cards);
  }
  section.replaceChildren(...nodes);
  if (focus) [...section.querySelectorAll("[data-key]")].find(e => e.dataset.key === focus)?.focus({preventScroll:true});
}

window.addEventListener("hashchange", () => { if (last && location.hash === "#modems") { modemInventory(true); modemRender(last); } });
