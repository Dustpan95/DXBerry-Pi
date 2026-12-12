"use strict";
(() => {
  const el = id => document.getElementById("iq-" + id);
  const scope = el("upload").closest("section");
  let rows = [], pending = false;
  const api = (action, data={}) => dxb.runJSON(["dxberry-receiver", el("kind").value+"-recordings","--json"],
    JSON.stringify({action,...data}));
  const selected = () => rows.find(r => r.id===el("files").value);
  function controls() {
    const rec = selected(), hfdl = el("kind").value==="hfdl";
    el("decode").hidden = !hfdl;
    el("read").hidden = !hfdl || !rec?.decoded;
    el("remove").disabled = !rec;
    el("decode").querySelector("button").disabled = !rec || rec.size!==rec.received;
    el("location").textContent = !rec ? "" : hfdl ? "" : "SatDump → Offline processing → Input file: ~/recordings/"+rec.id+"/"+rec.name;
  }
  async function list(id) {
    rows = [];
    el("files").replaceChildren();
    el("result").textContent="";
    const response = await api("list");
    if (!Array.isArray(response?.items)) throw new Error("Recording list unavailable. Refresh the list to try again.");
    rows = response.items;
    el("files").replaceChildren(...rows.map(r => new Option(r.name + (r.received===r.size ? "" : " · partial upload"),r.id)));
    if (id && rows.some(r=>r.id===id)) el("files").value=id;
    controls();
  }
  async function run(fn) {
    if (pending) return;
    pending=true;
    for(const input of scope.querySelectorAll("button,select,input")) input.disabled=true;
    el("status").textContent="";
    try { await fn(); }
    catch(error) { el("status").textContent=error.message; }
    finally { pending=false; for(const input of scope.querySelectorAll("button,select,input")) input.disabled=false; controls(); }
  }
  el("refresh").onclick=()=>run(()=>list(el("files").value));
  el("kind").onchange=()=>{ rows=[]; el("files").replaceChildren();el("result").textContent="";run(()=>list()); };
  el("files").onchange=()=>{ el("result").textContent=""; controls(); };
  el("upload").onsubmit=e=>{ e.preventDefault();run(async()=>{
    const file=el("input").files[0];
    const limit=(el("kind").value==="hfdl"?64:512)*1024*1024;
    if (!file || file.size>limit || file.size<1) throw new Error("Select a recording up to "+(limit/1048576)+" MiB.");
    // Only resume this browser's exact file and upload, even when several recordings share a name.
    const token="dxberry-recording-"+JSON.stringify([el("kind").value,file.name,file.size,file.lastModified]);
    let id=sessionStorage.getItem(token);
    await list(id);
    let offset=rows.find(r=>r.id===id)?.received;
    if(offset===undefined) { const rec=await api("begin",{name:file.name,size:file.size});id=rec.id;offset=0;sessionStorage.setItem(token,id); }
    while(offset<file.size) {
      const bytes=new Uint8Array(await file.slice(offset,offset+96*1024).arrayBuffer());
      let raw="";
      for(let i=0;i<bytes.length;i+=8192) raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const result=await api("chunk",{id,offset,data:btoa(raw)});
      if(result.received<=offset) throw new Error("Recording upload stalled.");
      offset=result.received;el("status").textContent="Uploaded "+Math.floor(offset/file.size*100)+"%";
    }
    sessionStorage.removeItem(token);await list(id);el("status").textContent="Recording ready.";
  });};
  async function results(id) {
    el("result").textContent="";
    const fragments=[];
    let offset=0,done=false;
    while(!done) {
      const part=await api("page",{id,offset});
      if (!part.done && (!Number.isSafeInteger(part.next) || part.next <= offset)) {
        throw new Error("Reading the decoded messages stalled. Open them again to retry.");
      }
      fragments.push(Uint8Array.from(atob(part.data),c=>c.charCodeAt(0)));
      offset=part.next;done=part.done;
    }
    const blob=new Blob(fragments,{type:"application/x-ndjson"});
    const all=await blob.text();
    el("result").textContent=all.slice(0,16384) || "No HFDL frames decoded.";
    if (all.length) {
      const a=document.createElement("a"),url=URL.createObjectURL(blob);
      a.textContent="Download all decoded frames";a.download="hfdl-messages.jsonl";a.href=url;
      el("result").prepend(a,document.createTextNode("\n"));
      // Revoke when this result is replaced or the page closes.
      const observer=new MutationObserver(()=>{if(!a.isConnected){URL.revokeObjectURL(url);observer.disconnect();}});
      observer.observe(el("result"),{childList:true});
    }
  }
  el("decode").onsubmit=e=>{e.preventDefault();run(async()=>{
    const id=selected().id;el("status").textContent="Decoding HFDL…";
    const r=await api("decode",{id,format:el("format").value,rate:Number(el("rate").value),
      center:Number(el("center").value),channel:Number(el("channel").value)});
    await list(id);await results(id);el("status").textContent=r.count+" decoded frames.";
  });};
  el("read").onclick=()=>run(()=>results(selected().id));
  el("remove").onclick=()=>{const r=selected();if(r && confirm("Delete "+r.name+" and its decoded messages?")) run(async()=>{
    await api("remove",{id:r.id});el("result").textContent="";await list();
  });};
  run(()=>list());
})();
