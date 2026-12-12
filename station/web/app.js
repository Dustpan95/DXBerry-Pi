/* The station app's shell and the layer the page scripts run on: window.dxb.
 * dxb.run sends a command to the station's command endpoint and answers the way the page scripts
 * expect: the standard output on success, a rejection carrying message, exit_status and problem
 * otherwise. Text from the Pi goes on the page as text nodes, never as HTML. */
"use strict";

(() => {
  // The same pattern the server applies to a unit name before it lets journalctl read it.
  const UNIT = /^(dxberry-[a-z0-9@._-]+|dxberryd|rigctld@[a-z0-9-]+|graywolf[a-z0-9-]*|gpsd|chrony|nginx|php[0-9.]*-fpm|mariadb)\.(service|timer|socket)$/;
  const LOG_LINES = "300";

  const byId = (id) => document.getElementById(id);

  // fail MESSAGE EXIT PROBLEM: a rejection shaped like the one a failed command gives the page
  function fail(message, exit, problem) {
    return {
      message,
      exit_status: exit,
      problem,
      toString() { return exit ? `Exit ${exit}: ${message}` : message; },
    };
  }

  // The page scripts name a command by its path on the Pi; the endpoint takes the bare name.
  const commandName = (arg) => String(arg).split("/").pop();

  // toLogin: the session is gone; log in again and come back to this page (the hash included).
  function toLogin() {
    location.assign("/login?next=" + encodeURIComponent(location.pathname + location.search + location.hash));
  }

  function run(args, input) {
    return fetch("/api/cli/" + encodeURIComponent(commandName(args[0])), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ args: args.slice(1), stdin: input }),
    }).then(
      (r) => {
        if (r.status === 401) {
          toLogin();
          return new Promise(() => {});
        }
        if (r.status !== 200 && r.status !== 400) return Promise.reject(fail(`The station answered HTTP ${r.status}.`, null, "unreachable"));
        return r.json().then(
          (body) => {
            if (r.status === 400) return Promise.reject(fail(String(body.error || "refused"), null, "refused"));
            if (body.exit === 0) return body.stdout;
            return Promise.reject(fail(body.stderr, body.exit, null));
          },
          () => Promise.reject(fail("The station's answer could not be read.", null, "unreachable")));
      },
      (e) => Promise.reject(fail(String((e && e.message) || e), null, "unreachable")));
  }

  // ---- the radio API and the tab token ------------------------------------------------------
  // One random token per tab. It goes on every radio request as X-DXB-Tab and on the events
  // socket as ?tab=, so the station can tell this tab's claim from another's and drop it when
  // the socket closes.
  let tabToken = null;

  // deviceLabel: a short name for this browser's device, from the user agent; other devices see
  // it as the name of whoever holds a radio's transmitter
  function deviceLabel() {
    const ua = (typeof navigator !== "undefined" && navigator.userAgent) || "";
    if (/iPhone/.test(ua)) return "iPhone";
    if (/iPad/.test(ua)) return "iPad";
    if (/Android/.test(ua)) return "Android";
    if (/Windows/.test(ua)) return "Windows";
    if (/Macintosh|Mac OS/.test(ua)) return "Mac";
    if (/Linux|X11/.test(ua)) return "Linux";
    return "Browser";
  }

  // The token is "<device>#<nonce>": the station shows the part before the # as the owner's name.
  // At most 64 printable characters (the station's rule), so the nonce is 36 at most.
  function tab() {
    if (tabToken === null) {
      let nonce;
      if (typeof crypto !== "undefined" && crypto.randomUUID) nonce = crypto.randomUUID();
      else nonce = Date.now().toString(36) + Math.random().toString(36).slice(2, 12) + Math.random().toString(36).slice(2, 12);
      tabToken = deviceLabel() + "#" + nonce.slice(0, 36);
    }
    return tabToken;
  }

  // api METHOD PATH [BODY]: a call to the station's own API. It resolves with the answer's JSON;
  // an intent answers {ok:true} or {ok:false, reason, fix}, and anything that went wrong on the
  // way (HTTP error, unreadable answer, no network) is turned into that same shape.
  // OPTS.timeout (ms) abandons a request that hangs.
  function api(method, path, body, opts) {
    const headers = {};
    let ctl = null;
    let timer = null;
    if (opts && opts.timeout && typeof AbortController !== "undefined") {
      ctl = new AbortController();
      timer = setTimeout(() => ctl.abort(), opts.timeout);
    }
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (path.startsWith("/api/radio/")) headers["X-DXB-Tab"] = tab();
    return fetch(path, { method, headers, credentials: "same-origin", signal: ctl ? ctl.signal : undefined, body: body === undefined ? undefined : JSON.stringify(body) }).then(
      (r) => {
        if (timer !== null) clearTimeout(timer);
        if (r.status === 401) {
          toLogin();
          return new Promise(() => {});
        }
        return r.json().then(
          (j) => {
            if (r.status === 200 || (j && typeof j.ok === "boolean")) return j;
            return { ok: false, reason: String((j && j.error) || `The station answered HTTP ${r.status}.`), fix: "reload the page and try again" };
          },
          () => ({ ok: false, reason: "The station's answer could not be read.", fix: "reload the page and try again" }));
      },
      () => {
        if (timer !== null) clearTimeout(timer);
        return { ok: false, reason: "The station could not be reached.", fix: "check the connection and try again" };
      });
  }

  // ---- the log panel ----------------------------------------------------------------------
  let logUnit = null;

  function loadLog() {
    const unit = logUnit;
    const text = byId("logs-text");
    const err = byId("logs-error");
    err.hidden = true;
    return run(["journalctl", "-u", unit, "-n", LOG_LINES, "--no-pager", "-o", "short-iso"]).then(
      (out) => { if (unit === logUnit) text.textContent = out; },
      (ex) => {
        if (unit !== logUnit) return;
        text.textContent = "";
        err.textContent = `The log could not be read. ${(ex && ex.message) || ""}`.trim();
        err.hidden = false;
      });
  }

  function openLog(unit) {
    byId("logs-title").textContent = `Log of ${unit}`;
    byId("logs").hidden = false;
    if (!UNIT.test(String(unit))) {
      logUnit = null;
      byId("logs-text").textContent = "";
      byId("logs-error").textContent = "The station does not show the log of this unit.";
      byId("logs-error").hidden = false;
      return Promise.resolve();
    }
    logUnit = unit;
    byId("logs-text").textContent = "Reading…";
    if (byId("logs").scrollIntoView) byId("logs").scrollIntoView();
    return loadLog();
  }

  function closeLog() {
    logUnit = null;
    byId("logs").hidden = true;
    byId("logs-text").textContent = "";
  }

  // ---- the events stream ------------------------------------------------------------------
  // dxb.events.start(onStatus) opens /api/events and calls onStatus(data) for every status
  // message. While it is not open the "reconnecting" chip shows and the socket is retried with a
  // growing delay (1 s to 30 s). dxb.events.open tells the page whether to leave polling to it.
  // A hidden tab lets the socket go, so a tab left in the background does not hold the station at
  // its busy status rate, and opens it again when shown (the pages refresh themselves then). On a
  // radio page the socket carries the tab token, and closing it releases the tab's claim with any
  // carrier or PTT on it: the page names what must not be lost through dxb.events.keepOpenWhile.
  const EV_MIN = 1000;
  const EV_MAX = 30000;
  let evWant = false;
  let evSock = null;
  let evOpen = false;
  let evTimer = null;
  let evDelay = EV_MIN;
  let evOnStatus = null;
  let resumeTimer = null;
  let evWatching = false;  // the visibility listener is in place
  const evKeep = [];       // functions that say the socket must stay open while hidden
  const evHandlers = {};   // message type -> functions, for the types besides "status"
  const evOpenFns = [];    // called each time the socket opens
  const evCloseFns = [];   // called each time it closes

  function showLink(down) {
    const chip = byId("link");
    if (chip) chip.hidden = !down;
  }

  function evSchedule() {
    if (!evWant || evTimer !== null) return;
    evTimer = setTimeout(() => { evTimer = null; evConnect(); }, evDelay);
    evDelay = Math.min(evDelay * 2, EV_MAX);
  }

  // evRest: the tab is hidden and nothing in it needs the socket. A function that throws counts as
  // needing it: a socket left open costs less than a lost claim.
  function evRest() {
    return dxb.hidden && !evKeep.some((f) => { try { return f(); } catch (e) { return true; } });
  }

  function evConnect() {
    if (!evWant || evSock || evRest()) return;
    let s;
    // On a radio page the socket carries the tab token, so the station can release this tab's
    // claim when the socket closes.
    const q = /^\/radio\//.test(location.pathname) ? "?tab=" + encodeURIComponent(tab()) : "";
    try { s = dxb.ws("/api/events" + q); } catch (e) { showLink(true); evSchedule(); return; }
    evSock = s;
    s.onopen = () => {
      if (evSock !== s) return;
      clearTimeout(resumeTimer); resumeTimer = null;
      evOpen = true;
      evDelay = EV_MIN;
      showLink(false);
      for (const f of evOpenFns) f();
    };
    s.onmessage = (e) => {
      if (evSock !== s) return;
      let m = null;
      try { m = JSON.parse(e.data); } catch (x) { m = null; }
      if (m?.type === "resumed") { clearTimeout(resumeTimer); resumeTimer = null; return; }
      if (m && m.type === "status" && m.data && evOnStatus) evOnStatus(m.data);
      else if (m && typeof m.type === "string" && evHandlers[m.type]) for (const f of evHandlers[m.type]) f(m);
    };
    s.onclose = () => {
      if (evSock !== s) return;
      evSock = null;
      evOpen = false;
      for (const f of evCloseFns) f();
      if (!evWant) return;
      showLink(true);
      evSchedule();
      // A socket refused for want of a session closes the same way as one that lost the network:
      // ask, and send an ended session to the login page instead of retrying for ever.
      if (typeof fetch === "function") {
        fetch("/api/auth/check", { credentials: "same-origin", cache: "no-store" }).then(
          (r) => { if (r.status === 401) toLogin(); }, () => {});
      }
    };
  }

  // evVisibility: shown, the socket comes back now, whatever delay it was waiting out; hidden, it
  // goes unless the page keeps it. A page sees this close as any other (controls dim, no chip).
  function evVisibility() {
    if (!evWant) return;
    if (dxb.hidden && !evRest()) return;
    if (evTimer !== null) { clearTimeout(evTimer); evTimer = null; }
    evDelay = EV_MIN;
    if (!dxb.hidden) { evResume(); return; }
    evDetach();
  }

  function evDetach() {
    clearTimeout(resumeTimer);
    resumeTimer = null;
    const s = evSock;
    const was = evOpen;
    evSock = null;
    evOpen = false;
    if (s) { try { s.close(); } catch (e) { /* already gone */ } }
    showLink(false);
    if (was) for (const f of evCloseFns) f();
  }

  // Safari can thaw a socket that still reports OPEN but carries no frames.
  // Keep a healthy transmitter claim. Replace only the unresponsive connection.
  function evResume() {
    if (!evWant || dxb.hidden) return;
    if (!evSock) { evConnect(); return; }
    const old = evSock;
    clearTimeout(resumeTimer);
    resumeTimer = setTimeout(() => {
      resumeTimer = null;
      if (evSock !== old || dxb.hidden) return;
      evDetach();
      evConnect();
    }, 5000);
    if (evOpen) {
      try { old.send(JSON.stringify({type:"resume"})); } catch (_) { evDetach(); evConnect(); }
    }
  }

  const events = {
    get open() { return evOpen; },
    // on TYPE FN: FN(message) for every message of that type (rig, radios, ...)
    on(type, fn) { (evHandlers[type] = evHandlers[type] || []).push(fn); },
    onOpen(fn) { evOpenFns.push(fn); },
    onClose(fn) { evCloseFns.push(fn); },
    // keepOpenWhile FN: while FN() is true a hidden tab keeps the socket
    keepOpenWhile(fn) { evKeep.push(fn); },
    // send OBJ: a message to the station; false when the socket is not open (the caller sends
    // again from onOpen)
    send(obj) {
      if (!evSock || !evOpen) return false;
      try { evSock.send(JSON.stringify(obj)); return true; } catch (e) { return false; }
    },
    start(onStatus) {
      evOnStatus = onStatus;
      evWant = true;
      if (!evWatching) {
        evWatching = true;
        document.addEventListener("visibilitychange", evVisibility);
        window.addEventListener("pageshow", (e) => { if (e.persisted) evResume(); });
        window.addEventListener("online", evResume);
      }
      evConnect();
    },
    stop() {
      evWant = false;
      evOpen = false;
      if (evTimer !== null) { clearTimeout(evTimer); evTimer = null; }
      const s = evSock;
      evSock = null;
      if (s) { try { s.close(); } catch (e) { /* already gone */ } }
      showLink(false);
    },
  };

  // ---- the dxb object ---------------------------------------------------------------------
  const dxb = {
    run,
    runJSON: (args, input) => run(args, input).then(JSON.parse),
    ws: (path) => new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + path),
    get hidden() { return document.hidden; },
    onVisible(fn) {
      document.addEventListener("visibilitychange", () => { if (!document.hidden) fn(); });
      window.addEventListener("pageshow", (e) => { if (e.persisted && !document.hidden) fn(); });
    },
    logout() {
      const done = () => location.assign("/login");
      return fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).then((r) => {
        if (!r.ok) throw new Error();
        done();
      }).catch(() => { window.alert("Sign-out could not be confirmed. Reconnect to the station and try again."); });
    },
    openLog,
    toLogin,
    api,
    tab,
    events,
  };
  window.dxb = dxb;

  // Reuse the authenticated, read-only program monitor. Do not subscribe until opened.
  // Changing the selected radio tears down the old watcher, even during profile reload.
  const tools = byId("desk-instruments");
  if (tools?.tagName === "ASIDE") {
    const button = document.createElement("button");
    const dock = document.createElement("div");
    button.type = "button";
    button.className = "btn";
    button.textContent = "Radio status";
    dock.id = "desk-meters";
    button.setAttribute("aria-controls", dock.id);
    tools.prepend(button);
    tools.append(dock);
    let radio;
    function toggle(open) {
      button.setAttribute("aria-expanded", String(open));
      dock.hidden = !open;
      dock.replaceChildren();
      if (!open) return;
      const frame = document.createElement("iframe");
      frame.title = "Radio status";
      frame.src = "/radio-monitor#" + radio;
      dock.append(frame);
    }
    button.onclick = () => toggle(dock.hidden);
    dxb.monitorRadio = name => {
      const next = /^[a-z][a-z0-9-]{0,31}$/.test(name || "") ? name : "";
      if (radio === next) return;
      radio = next;
      button.hidden = !radio;
      tools.hidden = !radio && !!byId("modem-form");
      toggle(false);
    };
    dxb.monitorRadio(byId("modem-form") ? "" : new URLSearchParams(location.search).get("radio"));
  }

  // ---- the shell --------------------------------------------------------------------------
  function tickClock() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    byId("utc").textContent = `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())} UTC`;
  }

  function setMenu(open) {
    byId("menu-list").hidden = !open;
    byId("menu").setAttribute("aria-expanded", open ? "true" : "false");
  }

  if (!byId("menu")) return; // Standalone program and radio-monitor windows use only the shared API.
  byId("menu").addEventListener("click", () => setMenu(byId("menu-list").hidden));
  byId("menu-list").addEventListener("click", () => setMenu(false));
  byId("logout").addEventListener("click", () => dxb.logout());
  byId("logs-refresh").addEventListener("click", () => { if (logUnit) loadLog(); });
  byId("logs-close").addEventListener("click", closeLog);
  // Use the existing section links as destinations and preserve browser Back/Forward.
  if (byId("view-title")?.id === "view-title" && location.pathname === "/") {
    const links = Array.from(byId("menu-list").querySelectorAll('a[href^="#"]'));
    function showSection(event) {
      const selected = links.find(a => a.hash === location.hash) || links[0];
      if (!selected) return;
      for (const link of links) {
        byId(link.hash.slice(1)).hidden = link !== selected;
        if (link === selected) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      }
      byId("view-title").textContent = selected.hash === "#dashboard" ? "Station dashboard" : selected.textContent;
      if (logUnit) closeLog();
      if (event) byId("view-title").focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
    showSection();
    window.addEventListener("hashchange", showSection);
  }
  tickClock();
  setInterval(tickClock, 1000);
})();
