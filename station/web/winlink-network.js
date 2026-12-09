"use strict";
(() => {
  const get = id => document.getElementById(id);
  const api = (action,input={}) => dxb.runJSON(["dxberry-netmail",action,"--json"], JSON.stringify(input));
  let page=0, timer, directoryPending=false, sessionPending=false;
  const utc = t => new Date(t*1000).toISOString().replace("T"," ").slice(0,19)+" UTC";
  async function session(action="history") {
    if (sessionPending) return;
    sessionPending=true;
    get("net-start").disabled=get("net-cancel").disabled=true;
    try {
      const r=await api(action);
      get("net-start").disabled=r.running;
      get("net-cancel").disabled=!r.running;
      const events=r.history.map(s=>{
        const item=document.createElement("li");
        item.textContent=utc(s.started)+" · "+s.result+(s.sent==null?"":" · "+s.sent+" sent, "+s.received+" received");
        return item;
      });
      get("net-history").replaceChildren(...events);
      get("net-status").textContent=r.running?"Internet exchange in progress.":action==="cancel"?"Exchange stopped.":"";
      clearTimeout(timer);
      if ((r.running || action==="start") && get("netmail").open) timer=setTimeout(()=>session(),1500);
    } catch(e) { get("net-status").textContent=e.message; get("net-start").disabled=false; }
    finally { sessionPending=false; }
  }
  async function directory(refresh=false) {
    if (directoryPending) return;
    directoryPending=true;
    const controls=["rms-prev","rms-next","rms-refresh"];
    controls.forEach(id=>get(id).disabled=true);
    try {
      const r=await api(refresh?"refresh":"directory",{page,search:get("rms-query").value,service:get("rms-service").value});
      const content=r.rows.map(row=>{
        const item=document.createElement("p"), name=document.createElement("strong");
        name.textContent=row.call+" · "+row.mode;
        const dial=(row.dial/1e6).toFixed(6), center=(row.center/1e6).toFixed(6);
        item.append(name,document.createElement("br"),dial+" MHz dial · "+center+" MHz center · "+row.service+" · "+(row.grid||"Grid unreported"),
          document.createElement("br"),"Published hours "+(row.hours||"unreported")+(row.reported?" · Last report "+row.reported:""));
        return item;
      });
      get("rms-results").replaceChildren(...content);
      const dates=Object.entries(r.checked).map(([key,ts])=>key+" "+utc(ts)).join(" · ");
      get("rms-age").textContent=dates?r.total+" matching channels · "+dates:"Use Update from Winlink to download channel listings.";
      if(r.failed.length) get("rms-age").append(" · Update unavailable for "+r.failed.join(", ")+".");
      get("rms-prev").disabled=!page; get("rms-next").disabled=(page+1)*30>=r.total;
    } catch(e) {get("net-status").textContent=e.message;}
    finally {directoryPending=false;get("rms-refresh").disabled=false;}
  }
  get("netmail").ontoggle=()=>{if(get("netmail").open){session();directory();}else clearTimeout(timer);};
  get("net-start").onclick=()=>session("start");get("net-cancel").onclick=()=>session("cancel");
  get("rms-find").onsubmit=e=>{e.preventDefault();page=0;directory();};
  get("rms-prev").onclick=()=>{if(page){page--;directory();}};
  get("rms-next").onclick=()=>{page++;directory();};
  get("rms-refresh").onclick=()=>{page=0;directory(true);};
})();
