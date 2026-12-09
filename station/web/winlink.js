"use strict";
(() => {
  const el = id => document.getElementById(id);
  const api = (action, data) => dxb.runJSON(["dxberry-mail", action, "--json"], JSON.stringify(data));
  let accountRevision = "";
  el("open-account").onclick = async () => {
    try {
      const data = await api("account", {});
      el("account-call").value = data.call; el("account-password").value = ""; accountRevision=data.revision;
      el("password-state").textContent = data.has_password ? "Password saved. Leave blank to keep it." : "No secure login password saved.";
      el("account-form").hidden=false; el("account-call").focus();
    } catch(e) { note(e.message); }
  };
  el("close-account").onclick = () => { el("account-password").value=""; el("account-form").hidden=true; };
  el("account-form").onsubmit = async event => {
    event.preventDefault();
    const form=el("account-form"), button=form.querySelector("button");
    if (button.disabled) return;
    button.disabled=true;
    try {
      await api("set-account", {revision:accountRevision, call:el("account-call").value.trim().toUpperCase(), password:el("account-password").value});
      el("account-password").value=""; form.hidden=true; await load("Winlink account saved.");
    } catch(e) { note(e.message); }
    finally { button.disabled=false; }
  };
  const folders = {in:"Inbox", out:"Outbox", sent:"Sent", archive:"Archive"};
  let folder = "in", page = 0, generation = 0, posting = false, revision = "", fingerprint = "";
  const panel = view => {
    for (const id of ["listing", "reader", "form"]) el(id).hidden = id !== view;
  };
  const note = msg => { el("notice").textContent = msg; };
  for (const [id, name] of Object.entries(folders)) {
    const button = document.createElement("button");
    button.className = "btn"; button.textContent = name; button.dataset.folder = id;
    button.onclick = () => { folder = id; page = 0; load(); };
    el("folders").append(button);
  }
  async function read(mid) {
    const check = ++generation;
    try {
      const msg = await api("read", {folder, mid});
      if (check !== generation) return;
      el("subject").textContent = msg.subject || "(No subject)";
      el("sender").textContent = [msg.sender, "to " + msg.to.join(", "), msg.date + " UTC"].join(" · ");
      el("message").textContent = msg.body + (msg.truncated ? "\n[Preview ends here]" : "");
      el("attachments").textContent = msg.files.length ? "Attachments · " + msg.files.join(", ") + " · Open in Pat to download." : "";
      panel("reader"); note("");
    } catch (e) { if (check === generation) note(e.message); }
  }
  async function load(announcement = "") {
    const check = ++generation;
    panel("listing"); el("box").textContent = folders[folder];
    el("rows").textContent = "Loading…"; el("older").hidden = el("newer").hidden = true;
    for (const b of el("folders").children) b.setAttribute("aria-current", b.dataset.folder === folder ? "page" : "false");
    try {
      const result = await api("list", {folder, page});
      if (check !== generation) return;
      el("call").textContent = result.call;
      el("transport").textContent = result.radio ? "Open Pat to send & receive" : "Assign a radio";
      el("transport").href = result.radio ? "https://" + location.hostname + ":8081/" : "/#dashboard";
      el("connection").textContent = result.radio ? "Pat is running on " + result.radio + "." : "Offline mailbox · available while another program uses the radio.";
      el("mercury-radios").replaceChildren(...(result.gateways || []).map(radio => {
        const link = document.createElement("a");
        link.className = "btn"; link.textContent = "Exchange via Mercury · " + radio;
        link.href = "/gateway.html?radio=" + encodeURIComponent(radio);
        return link;
      }));
      el("rows").replaceChildren();
      for (const msg of result.messages) {
        const b = document.createElement("button"), title = document.createElement("strong"), sub = document.createElement("small");
        title.textContent = msg.subject || "(No subject)";
        sub.textContent = [folder === "in" ? msg.sender : msg.to.join(", "), msg.date ? msg.date + " UTC" : ""].filter(Boolean).join(" · ");
        b.className = "mail-row"; b.append(title, sub); b.onclick = () => read(msg.mid); el("rows").append(b);
      }
      if (!result.messages.length) el("rows").textContent = "This folder is empty.";
      el("older").hidden = (page + 1) * 25 >= result.total; el("newer").hidden = !page;
      note(announcement);
    } catch (e) {
      if (check === generation) { el("rows").textContent = ""; note(e.message); }
    }
  }
  el("older").onclick = () => { page++; load(); };
  el("newer").onclick = () => { if (page) page--; load(); };
  el("refresh").onclick = () => load();
  el("back").onclick = () => load();
  const fields = () => ({to:el("to").value.trim(), subject:el("topic").value, body:el("body").value,p2p_only:el("delivery").value === "peer"});
  function writing(value) {
    posting = value;
    for (const id of ["queue","save","to","topic","body","delivery","close","compose","refresh","back","older","newer"]) el(id).disabled = value;
    for (const b of el("folders").children) b.disabled = value;
  }
  el("compose").onclick = async () => {
    const check = ++generation;
    try {
      const draft = await api("draft", {});
      if (generation !== check) return;
      revision = draft.revision; el("delivery").value = draft.p2p_only ? "peer" : "rms";
      el("to").value = draft.to; el("topic").value = draft.subject; el("body").value = draft.body;
      fingerprint = JSON.stringify(fields());
      panel("form"); note(""); el("to").focus();
    } catch (e) { note(e.message); }
  };
  async function save(values) {
    const signature = JSON.stringify(values);
    if (revision && fingerprint === signature) return;
    const draft = await api("save", {...values, revision});
    revision = draft.revision; fingerprint = signature;
  }
  el("save").onclick = async () => {
    if (posting) return;
    writing(true);
    try { await save(fields()); note("Draft saved on the station."); }
    catch (e) { note(e.message); }
    finally { writing(false); }
  };
  el("close").onclick = async () => {
    if (posting) return;
    writing(true);
    try { await save(fields()); await load("Draft saved on the station."); }
    catch (e) { note(e.message); }
    finally { writing(false); }
  };
  el("form").onsubmit = async event => {
    event.preventDefault();
    if (posting) return;
    const values = fields();
    writing(true);
    try {
      await save(values);
      const msg = await api("queue", {...values, id:revision});
      el("form").reset(); revision = ""; fingerprint = "";
      folder = "out"; page = 0; await load("Queued in Pat’s outbox · " + msg.mid);
    } catch (e) { note(e.message); }
    finally { writing(false); }
  };
  load();
})();
