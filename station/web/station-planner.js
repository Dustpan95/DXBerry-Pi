"use strict";
(() => {
  const el=id=>document.getElementById(id);
  const radio=new URLSearchParams(location.search).get("radio")||"";
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) return;
  el("heading").textContent="Station operations · "+radio;
  const api=(op,data={})=>dxb.runJSON(["dxberry-planner",op,radio,"--json"],JSON.stringify(data));
  const show=(id,s)=>{el(id).textContent=s;};
  function peerField(){
    const required=el("transport").value!=="internet";
    el("peer-label").hidden=!required; el("peer").required=required;
  }
  el("transport").onchange=peerField;
  for (const zone of (Intl.supportedValuesOf?.("timeZone")||[])) el("zones").append(new Option(zone,zone));
  function render(state,fill=false){
    const r=state.request;
    show("current",r ? r.app+" · "+r.state+" · "+r.note : "No pending assignment.");
    el("clear").disabled=!r;
    if(fill && state.schedule) {
      const cfg=state.schedule;
      for(const key of ["transport","peer","clock","zone","window"]) el(key).value=cfg[key];
      el("enabled").checked=cfg.enabled;
    }
    if(fill || state.mail_note) show("schedule-result",state.mail_note || "Daily exchange is off.");
    peerField();
  }
  async function update(op,data){
    const id=op==="schedule"?"schedule-result":"request-result";
    try {render(await api(op,data));show(id,op==="schedule"?"Mail schedule saved.":op==="queue"?"Assignment queued.":"Request cleared.");}
    catch(e){show(id,e.message);}
  }
  el("request").onsubmit=e=>{
    e.preventDefault();
    if(!window.confirm("Start "+el("program").value+" on "+radio+" when the current program stops or releases it?")) return;
    update("queue",{app:el("program").value,minutes:el("minutes").valueAsNumber,policy:el("policy").value});
  };
  el("clear").onclick=()=>update("cancel",{});
  el("schedule").onsubmit=e=>{
    e.preventDefault();
    const cfg={transport:el("transport").value,peer:el("peer").value.trim().toUpperCase(),clock:el("clock").value,
               zone:el("zone").value.trim(),window:el("window").valueAsNumber,enabled:el("enabled").checked};
    if(cfg.enabled && cfg.transport!=="internet" && !window.confirm("Authorize a daily RF mail call to "+cfg.peer+" on "+radio+" at "+cfg.clock+" "+cfg.zone+"?"))return;
    update("schedule",cfg);
  };
  (async()=>{
    try {
      const [state,programs]=await Promise.all([api("get"),dxb.runJSON(["dxberry-app","list","--json"])]);
      for(const p of programs.filter(p=>p.kind==="radio" && p.installed))el("program").append(new Option(p.label,p.name));
      render(state,true);
    } catch(e){show("request-result",e.message);}
  })();
  setInterval(async()=>{if(!document.hidden)try{render(await api("get"));}catch(e){show("request-result",e.message);}},15000);
})();
