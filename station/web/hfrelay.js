"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const by = id => document.getElementById(id);
  let info, reading = false, writing = false;
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) { by("connection").textContent = "Choose a radio from Programs."; return; }
  by("radio").textContent = radio;
  const api = (cmd,data) => dxb.runJSON(["dxberry-relay",cmd,radio,"--json"],data && JSON.stringify(data));
  function paint() {
    const live = !!info?.running, canSend = live && info.connected && info.transmit;
    by("connection").textContent = live ? (info.connected ? (info.transmit ? "Two-way packet link" : "Receive monitor") : "Waiting for packet modem") : info?.active ? "Starting relay" : "Relay stopped";
    by("detail").textContent = live ? (info.relay ? "Authorized to forward messages for trusted stations." : "Station forwarding is off.") :
      info?.packet_running ? "Start the messenger alongside the running packet terminal." : "Assign HF APRS / Packet to this radio and start it in Radio desk.";
    by("start-options").hidden = live;
    by("start").disabled = writing || live || info?.active || !info?.packet_running;
    by("stop").disabled = writing || !(live || info?.active);
    by("send").disabled = writing || !canSend;
    by("add").disabled = writing || !live;
    by("identity").textContent = info?.identity || "Available when running.";
    by("heard").textContent = (info?.heard || []).map(h => h.station + " · " + h.ago + " s ago").join(", ") || "No packet stations heard in this session.";
    by("trusted").textContent = (info?.trust?.stations || []).map(h => h.station).join(", ") || "No trusted stations shown.";
    const list=by("messages");
    list.replaceChildren();
    for (const m of info?.messages || []) {
      if (m.kind === "Receipt" || m.kind === "CustodyFail" || !m.text && !m.subject) continue;
      const row = document.createElement("article"), title=document.createElement("strong"), body=document.createElement("p");
      row.className="relay-message";
      title.textContent = (m.direction==="out" ? "To "+m.to : "From "+m.from) + " · " + ({InTransit:"In relay custody",Delivered:"Destination confirmed"}[m.state] || m.state);
      body.textContent=m.text || m.subject || "";
      row.append(title,body);list.append(row);
    }
    if (!list.childNodes.length) list.textContent=live ? "No messages in the recent history." : "Start the relay to open its saved messages.";
  }
  async function refresh() {
    if (reading || writing || document.hidden) return;
    reading=true;
    try { const next=await api("status"); if (!writing) { info=next; paint(); } }
    catch(e) { info=null; paint(); by("connection").textContent="Relay status unavailable"; by("detail").textContent=e.message; }
    finally {reading=false;}
  }
  async function act(cmd, data) {
    if(writing) return false;
    writing=true;paint();
    try { await api(cmd,data);by("feedback").textContent=({start:"Starting relay.",stop:"Relay stopped.",trust:"Trusted identity saved.",send:"Message queued. Delivery requires a destination receipt."})[cmd];return true; }
    catch(e) {by("feedback").textContent=e.message;return false;}
    finally {writing=false;await refresh();}
  }
  by("start").onclick=()=>{
    const mode=by("access").value;
    if(mode!=="rx" && !window.confirm(mode==="relay" ? "Allow this radio to transmit messages, acknowledgements and forwarded traffic?" : "Allow this radio to transmit messages and acknowledgements?")) return;
    act("start",{transmit:mode!=="rx",relay:mode==="relay"});
  };
  by("stop").onclick=()=>act("stop",{});
  by("trust").onsubmit=async e=>{e.preventDefault();if(await act("trust",{identity:by("key").value})) by("key").value="";};
  by("compose").onsubmit=async e=>{e.preventDefault();if(await act("send",{to:by("peer").value,text:by("message").value})) by("message").value="";};
  dxb.onVisible(refresh);refresh();setInterval(refresh,4000);
})();
