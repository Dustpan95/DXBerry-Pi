"use strict";
(() => {
  const el = id => document.getElementById(id);
  const radio = new URLSearchParams(location.search).get("radio");
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio || "")) return;
  const api = (action,data={}) => dxb.runJSON(["dxberry-fldigi",action,radio,"--json"], JSON.stringify(data));
  const say = (id,text) => { el(id).textContent = text; };
  let mycall="", canSend=false, request=null;
  const templates = new Map();
  function uid() { return Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join(""); }
  function macroUI(name,value) {
    const field=document.createElement("textarea"), label=document.createElement("label"), button=document.createElement("button");
    field.value=value; field.maxLength=200; field.rows=2;
    label.append(name, field); el("macro-inputs").append(label); templates.set(name,field);
    button.className="btn"; button.textContent=name; el("macro-buttons").append(button);
    button.onclick=()=>{
      const tokens={MYCALL:mycall,CALL:el("rtty-peer").value.trim().toUpperCase(), RST:el("rtty-report").value.trim()};
      const missing=Array.from(field.value.matchAll(/\{(MYCALL|CALL|RST)\}/g),m=>m[1]).find(t=>!tokens[t]);
      if(missing) { say("send-result","Set "+({MYCALL:"your station callsign",CALL:"the other callsign",RST:"the signal report"})[missing]+" first."); return; }
      el("rtty-message").value=field.value.replace(/\{(MYCALL|CALL|RST)\}/g,(_,k)=>tokens[k]); request=null;
      say("send-result","Review the text before transmitting.");
    };
  }
  el("rtty-send").disabled=true;
  el("rtty-message").oninput=()=>{request=null;};
  el("rtty-send").onclick=async()=>{
    const message=el("rtty-message").value.trim().toUpperCase();
    if (!message || !canSend) return;
    if (!request || request.text!==message) request={id:uid(),text:message};
    el("rtty-send").disabled=true;
    try {
      const r=await api("send",request); say("send-result",r.status);
      el("rtty-message").value=""; request=null;
    } catch(e) {say("send-result",e.message);}
    finally {el("rtty-send").disabled=!canSend;}
  };
  el("rtty-stop").onclick=async()=>{try{say("send-result",(await api("stop")).status);}catch(e){say("send-result",e.message);}};
  el("save-macros").onclick=async()=>{
    try{await api("macros",Object.fromEntries(Array.from(templates,([k,v])=>[k,v.value.toUpperCase()])));
      say("send-result","Station macros saved.");}catch(e){say("send-result",e.message);}
  };
  const profileFields = ["baud","shift","stop"];
  let profiles = {};
  function selectProfile() {
    const values = profiles[el("profile-name").value];
    if (values) for (const key of profileFields) el("profile-"+key).value=values[key];
  }
  function fillProfiles() {
    el("profile-names").replaceChildren(...Object.keys(profiles).map(name => new Option(name,name)));
  }
  el("profile-name").onchange = selectProfile;
  el("profile-form").onsubmit=async e=>{
    e.preventDefault();
    const name=el("profile-name").value.trim();
    const values=Object.fromEntries(profileFields.map(key=>[key, Number(el("profile-"+key).value)]));
    try { const res=await api("profile",{name,...values}); profiles[name]=values; fillProfiles(); say("profile-state",res.status); }
    catch(err){say("profile-state",err.message);}
  };
  el("contact-utc").value=new Date().toISOString().slice(0,16);
  el("contact-log").onsubmit=async e=>{
    e.preventDefault();
    const data={call:el("rtty-peer").value.trim().toUpperCase(),sent:el("rtty-report").value,received:el("rst-in").value,
                utc:el("contact-utc").value,khz:el("contact-khz").value};
    try {say("log-state",(await api("log",data)).status);} catch(err){say("log-state",err.message);}
  };
  el("fax-form").onsubmit=async e=>{
    e.preventDefault();
    const data={center:Math.round(el("fax-center").valueAsNumber*1000),start:el("fax-start").value,end:el("fax-end").value,
                enabled:el("fax-enabled").checked};
    try {say("fax-state",(await api("fax",data)).status);} catch(err){say("fax-state",err.message);}
  };
  async function archive(){
    try {
      const r=await api("bulletins",{search:el("bulletin-query").value});
      el("bulletin-list").replaceChildren(...r.entries.map(row=>{
        const card=document.createElement("details"), title=document.createElement("summary"), msg=document.createElement("pre");
        title.textContent=new Date(row.utc*1000).toISOString().slice(0,19).replace("T"," ")+" UTC · "+row.mode+" · "+(row.frequency/1000).toFixed(3)+" kHz";
        msg.textContent=row.body;card.append(title,msg);return card;
      }));
      say("bulletin-status",r.entries.length ? r.entries.length+" recent entries" : "No matching bulletins.");
    } catch(e){say("bulletin-status",e.message);}
  }
  el("bulletin-search").onsubmit=e=>{e.preventDefault();archive();};
  el("bulletin-window").onsubmit=async e=>{
    e.preventDefault();
    try{await api("schedule",{mode:el("bulletin-mode").value,start:el("bulletin-start").value,end:el("bulletin-end").value,
      enabled:el("bulletin-enabled").checked});say("bulletin-status","Receive window saved.");}catch(err){say("bulletin-status",err.message);}
  };
  (async()=>{
    try {
      const cfg=await api("get");
      profiles=cfg.presets; fillProfiles();
      for (const key of profileFields) el("profile-"+key).replaceChildren(...cfg.options[key].map(v=>new Option(v,v)));
      el("profile-name").value=cfg.pendingProfile?.name || Object.keys(profiles)[0]; selectProfile();
      const saved=cfg.savedProfile;
      say("profile-state", (saved.baud ? "Saved fldigi settings: "+saved.baud+" baud, "+saved.shift+" Hz, "+saved.stop+" stop bits." : "fldigi has not saved a modem profile yet.")+
          (cfg.pendingProfile ? " Pending at next start: "+cfg.pendingProfile.name : ""));
      el("fax-center").value=cfg.fax.center/1000; el("fax-start").value=cfg.fax.start;
      el("fax-end").value=cfg.fax.end; el("fax-enabled").checked=cfg.fax.enabled; say("fax-state",cfg.faxStatus);
      mycall=cfg.mycall;canSend=cfg.tx;el("rtty-send").disabled=!canSend;
      for (const [k,v] of Object.entries(cfg.macros)) macroUI(k,v);
      el("bulletin-mode").value=cfg.schedule.mode;el("bulletin-start").value=cfg.schedule.start;
      el("bulletin-end").value=cfg.schedule.end;el("bulletin-enabled").checked=cfg.schedule.enabled;
      await archive();
    } catch(e){say("send-result",e.message);say("bulletin-status",e.message);}
  })();
})();
