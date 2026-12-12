"use strict";
(() => {
  const el = id => document.getElementById(id);
  const api = (action, data) => dxb.runJSON(["dxberry-mail", action, "--json"], JSON.stringify(data));
  function workspace(exchange) {
    el("mail-view").hidden = exchange;
    el("exchange-view").hidden = !exchange;
    el("tab-mail").setAttribute("aria-pressed", String(!exchange));
    el("tab-exchange").setAttribute("aria-pressed", String(exchange));
    if (!exchange) {
      el("netmail").open = false;
      el("radio-route").open = false;
    }
  }
  el("tab-mail").onclick = () => { workspace(false); load(); };
  el("tab-exchange").onclick = () => { workspace(true); note(""); };
  function closeAccount() {
    el("account-password").value = "";
    el("account-dialog").close();
    el("open-account").focus();
  }
  let accountRevision = "";
  el("open-account").onclick = async () => {
    el("open-account").disabled = true;
    try {
      const data = await api("account", {});
      el("account-call").value = data.call; el("account-password").value = ""; accountRevision=data.revision;
      el("password-state").textContent = data.has_password ? "Password saved. Leave blank to keep it." : "No secure login password saved.";
      if (el("open-account").hidden) return;
      el("account-error").textContent = "";
      el("account-dialog").showModal(); el("account-call").focus();
    } catch(e) { note(e.message); }
    finally { el("open-account").disabled = false; }
  };
  el("account-dialog").onclose = () => { el("account-password").value = ""; };
  el("close-account").onclick = closeAccount;
  el("account-form").onsubmit = async event => {
    event.preventDefault();
    const button=el("account-form").querySelector("button");
    if (button.disabled) return;
    button.disabled=true;
    el("account-error").textContent = "";
    try {
      await api("set-account", {revision:accountRevision, call:el("account-call").value.trim().toUpperCase(), password:el("account-password").value});
      closeAccount(); await load("Winlink account saved.");
    } catch(e) {
      if (el("account-dialog").open) el("account-error").textContent = e.message;
      else note(e.message);
    } finally { button.disabled=false; }
  };
  const folders = {in:"Inbox", out:"Outbox", sent:"Sent", archive:"Archive"};
  let attachment = null;
  let folder = "in", page = 0, generation = 0, posting = false, revision = "", fingerprint = "";
  const panel = view => {
    el("mail-tools").hidden = view !== "listing";
    el("mail-tabs").hidden = view === "form";
    el("open-account").hidden = view === "form";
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
      const links = el("attachments"); links.replaceChildren();
      (msg.attachments || []).forEach((file,index)=>{
        const button = document.createElement("button");
        button.type="button"; button.className="btn"; button.textContent="Download " + file.name + " · " + file.size.toLocaleString() + " bytes";
        button.onclick=async()=>{
          button.disabled=true;
          try {
            if (file.size > 32*1024*1024) throw new Error("Open this attachment in native Pat; it exceeds the web download limit of 32 MiB.");
            const chunks=[];
            for (let offset=0; offset<file.size;) {
              const part=await api("attachment",{folder,mid,index,offset});
              if (part.offset !== offset || part.size !== file.size || part.name !== file.name) throw new Error("Message changed. Reopen it and retry.");
              const bytes=Uint8Array.from(atob(part.data),c=>c.charCodeAt(0));
              if (!bytes.length || offset+bytes.length>file.size) throw new Error("Incomplete attachment.");
              chunks.push(bytes); offset+=bytes.length;
            }
            const url=URL.createObjectURL(new Blob(chunks,{type:"application/octet-stream"}));
            const link=document.createElement("a"); link.href=url;link.download=file.name; link.click();
            setTimeout(()=>URL.revokeObjectURL(url),60000);
          } catch(e) { note(e.message); }
          finally { button.disabled=false; }
        };
        links.append(button);
      });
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
      el("connection").textContent = result.radio ? "Pat is running on " + result.radio + "." : "Your mailbox is available with the radio off.";
      el("rows").replaceChildren();
      for (const msg of result.messages) {
        const b = document.createElement("button"), title = document.createElement("strong"), sub = document.createElement("small");
        title.textContent = msg.subject || "(No subject)";
        sub.textContent = [folder === "in" ? msg.sender : msg.to.join(", "), msg.date ? msg.date + " UTC" : ""].filter(Boolean).join(" · ");
        b.className = "mail-row"; b.append(title, sub); b.onclick = () => read(msg.mid); el("rows").append(b);
      }
      if (!result.messages.length) {
        const title = document.createElement("strong"), hint = document.createElement("span");
        const empty = document.createElement("div");
        empty.className = "mail-empty";
        const messages = {
          in: ["Your inbox is empty", "Choose Send & receive to check for incoming mail."],
          out: ["Nothing queued", "Compose a message to put it in the outbox."],
          sent: ["No sent messages", "Mail appears here after a successful exchange."],
          archive: ["Your archive is empty", "Archived messages appear here."]
        };
        [title.textContent, hint.textContent] = messages[folder];
        empty.append(title, hint); el("rows").append(empty);
      }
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
  const fields = () => ({to:el("to").value.trim(), subject:el("topic").value, body:el("body").value,p2p_only:el("delivery").value === "peer",attachment});
  function writing(value) {
    posting = value;
    for (const id of ["queue","save","to","topic","body","delivery","attach-file","remove-file","close","compose","refresh","back","older","newer"]) el(id).disabled = value;
    for (const b of el("folders").children) b.disabled = value;
  }
  el("compose").onclick = async () => {
    const check = ++generation;
    try {
      const draft = await api("draft", {});
      if (generation !== check) return;
      revision = draft.revision; el("delivery").value = draft.p2p_only ? "peer" : "rms";
      el("to").value = draft.to; el("topic").value = draft.subject; el("body").value = draft.body;
      attachment=draft.attachment || null; el("message-options").open = !!(attachment || draft.p2p_only); el("attach-file").value=""; showFile();
      fingerprint = JSON.stringify(fields());
      panel("form"); note(""); el("to").focus();
    } catch (e) { note(e.message); }
  };
  function showFile() {
    el("draft-file").textContent=attachment ? attachment.name+" · "+attachment.size.toLocaleString()+" bytes" : "";
    el("remove-file").hidden = !attachment;
  }
  el("remove-file").onclick=async()=>{
    if (posting) return;
    writing(true);
    const previous=attachment;
    try { attachment=null; await save(fields()); el("attach-file").value=""; showFile(); }
    catch(e) {attachment=previous;showFile();note(e.message);}
    finally { writing(false); }
  };
  el("attach-file").onchange=async()=>{
    const file=el("attach-file").files[0];
    if (!file || posting) return;
    const previous=attachment;
    writing(true);
    try {
      if (!file.size || file.size>512*1024) throw new Error("Select a file of 1 byte to 512 KiB.");
      const bytes=new Uint8Array(await file.arrayBuffer());
      const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
      const item={name:file.name,size:bytes.length,sha256:Array.from(digest,x=>x.toString(16).padStart(2,"0")).join("")};
      for (let offset=0; offset<bytes.length;) {
        const data=btoa(String.fromCharCode(...bytes.subarray(offset,offset+16384)));
        const part=await api("upload",{file:item,offset,data});
        if (part.offset<=offset || part.offset>bytes.length) throw new Error("Incomplete upload. Select the file again.");
        offset=part.offset;el("draft-file").textContent="Uploading "+Math.round(offset*100/bytes.length)+"%";
      }
      attachment=item; await save(fields());showFile();note("Attachment saved with the draft.");
    } catch(e) {attachment=previous;showFile();note(e.message);}
    finally { el("attach-file").value="";writing(false); }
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
      const result = await api("queue", {...values, id:revision});
      el("form").reset(); revision = ""; fingerprint = "";
      folder = "out"; page = 0; await load("Queued in your outbox (" + result.mid + "). Choose Send & receive to deliver it.");
    } catch (e) { note(e.message); }
    finally { writing(false); }
  };
  load();
})();
