"use strict";
(() => {
  const id=n=>document.getElementById(n), radio=new URLSearchParams(location.search).get("radio");
  if(!/^[a-z][a-z0-9]{0,11}$/.test(radio||"")) return;
  let station=null, pending=false;
  const api=(op,data)=>dxb.runJSON(["dxberry-gateway",op,radio,"--json"],JSON.stringify(data));
  const message=m=>{id("file-status").textContent=m;};
  function buttons(){
    const v=station?.live,k=v?.keyboard,f=v?.transfers,chosen=!!id("file-selected").value;
    id("file-send").disabled=pending||!chosen||!k?.active||!v?.stats?.connected||k.stopping||v.stats.direction==="outbound mail";
    id("file-broadcast").disabled=pending||!chosen||!f?.codec||f.mode!=="DATAC3"||!v.broadcast_connected||!!k?.unavailable||!station.profile.busy_detect;
    id("file-stop").disabled=pending||!f?.running;
    id("file-live").textContent=[f?.note,f?.direct,!f?.codec?"Broadcast codec unavailable.":""].filter(Boolean).join(" ");
  }
  window.addEventListener("gateway-file-state",event=>{station=event.detail;buttons();});
  async function list(){
    const r=await api("files",{action:"list"}), select=id("file-selected"),previous=select.value;
    select.replaceChildren(...r.files.filter(f=>f.box==="outgoing").map(f=>new Option(f.name+" · "+f.bytes+" bytes",f.id)));
    if(Array.from(select.options).some(o=>o.value===previous))select.value=previous;
    id("file-accept").checked=r.accept;
    id("file-items").replaceChildren(...r.files.map(f=>{
      const row=document.createElement("p"),get=document.createElement("button"),remove=document.createElement("button");
      row.append((f.box==="received"?"Received":"Staged")+" · "+f.name+" · "+f.bytes+" bytes"+(f.peer?" · "+f.peer:"")+" ");
      get.className=remove.className="btn";get.textContent="Download";remove.textContent="Remove";
      get.onclick=async()=>{try{const file=await api("files",{action:"download",box:f.box,id:f.id});
        const blob=new Blob([Uint8Array.from(atob(file.data),c=>c.charCodeAt(0))],{type:"application/octet-stream"});
        const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=file.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
      }catch(e){message(e.message);}};
      remove.onclick=async()=>{if(!confirm("Remove "+f.name+" from this station?"))return;
        try{await api("files",{action:"remove",box:f.box,id:f.id});await list();}catch(e){message(e.message);}};
      row.append(get,remove);return row;
    }));buttons();
  }
  const refresh=()=>list().catch(e=>message(e.message));
  id("file-desk").ontoggle=()=>{if(id("file-desk").open)refresh();};id("file-refresh").onclick=refresh;
  id("file-selected").onchange=buttons;
  id("file-accept").onchange=async()=>{try{await api("files",{action:"accept",enabled:id("file-accept").checked});}
    catch(e){message(e.message);await refresh();}};
  id("file-upload").onchange=async()=>{try{const file=id("file-upload").files[0];if(!file)return;
    if(!file.size||file.size>16384)throw new Error("Select a file of 1 byte to 16 KiB.");
    const r=await api("files",{action:"stage",name:file.name,data:btoa(String.fromCharCode(...new Uint8Array(await file.arrayBuffer())))});
    await list();id("file-selected").value=r.id;buttons();message("File staged on the station.");
  }catch(e){message(e.message);}finally{id("file-upload").value="";}};
  for(const op of ["send","broadcast","stop"])id("file-"+op).onclick=async()=>{
    if(!station||pending)return;
    if(op==="broadcast"&&!confirm("Transmit one public file pass on the confirmed home frequency?"))return;
    pending=true;buttons();
    try{const v=station.live;await api("keyboard",{action:"file-"+op,visit:v.visit,session:v.keyboard.session,file:id("file-selected").value,seconds:Number(id("file-seconds").value)});
      message("Request accepted. See the live transfer status.");}catch(e){message(e.message);}finally{pending=false;buttons();}
  };
})();
