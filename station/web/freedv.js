"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const el = id => document.getElementById(id);
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) { el("status").textContent = "Select a radio from Programs."; return; }
  el("radio").textContent = radio;
  const api = (cmd, data) => dxb.runJSON(["dxberry-freedv", cmd, radio, "--json"], data && JSON.stringify(data));
  let selected, busy=false;
  function change() {
    el("save").disabled = busy || el("headset").value === selected;
    el("detail").textContent = el("headset").value ? "FreeDV will route decoded voice to this headset and use its microphone for transmit." :
      "Monitor mode shows the incoming digital signal in FreeDV. Decoded audio goes to a virtual speaker and CAT transmit is disabled.";
  }
  async function update(save=false) {
    if(busy) return;
    busy=true; el("headset").disabled=el("save").disabled=true;
    try {
      const r=await api(save?"set":"get",save?{key:el("headset").value}:null);
      selected=r.selected;
      const options=[new Option("Monitor only · no operator headset",""),...r.options.map(o=>new Option((o.label||o.card)+" · "+o.path,o.key))];
      if(selected && !r.options.some(o=>o.key===selected)) options.push(new Option("Saved headset · disconnected",selected));
      el("headset").replaceChildren(...options); el("headset").value=selected;
      el("status").textContent = save ? "Audio selection saved. Start FreeDV from Radio desk." : (r.options.length?"":"No spare duplex USB headset detected.");
    } catch(e) { el("status").textContent=e.message; }
    finally {busy=false;el("headset").disabled=selected===undefined;change();}
  }
  el("headset").onchange=change;el("refresh").onclick=()=>update();el("form").onsubmit=e=>{e.preventDefault();update(true);};
  update();
})();
