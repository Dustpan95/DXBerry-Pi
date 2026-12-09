"use strict";
(() => {
  const el = id => document.getElementById(id);
  const radio = new URLSearchParams(location.search).get("radio") || "";
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) {
    el("status").textContent = "Open received images from a registered radio.";
    el("refresh").disabled = true; return;
  }
  const api = (cmd, data) => dxb.runJSON(["dxberry-fldigi", cmd, radio, "--json"], JSON.stringify(data));
  el("radio").textContent = radio;
  el("desk").href = "/fldigi.html?radio=" + radio;
  let page = 0, selection = 0, listing = 0, url;
  function close() {
    selection++;
    el("viewer").hidden = true;
    el("image").removeAttribute("src"); el("save").removeAttribute("href");
    if (url) URL.revokeObjectURL(url);
    url = null; el("frame").classList.remove("full"); el("zoom").textContent = "View at full size";
  }
  async function open(item) {
    close(); const token = selection, chunks = [];
    try {
      for (let offset = 0; offset < item.size;) {
        el("status").textContent = "Opening " + item.name + " · " + Math.floor(offset * 100 / item.size) + "%";
        const part = await api("picture", {name:item.name, id:item.id, offset});
        if (token !== selection) return;
        const data = Uint8Array.from(atob(part.data), c => c.charCodeAt(0));
        if (part.offset !== offset || part.size !== item.size || !data.length || data.length > item.size - offset)
          throw new Error("Picture changed while loading. Refresh the gallery.");
        chunks.push(data); offset += data.length;
      }
      url = URL.createObjectURL(new Blob(chunks, {type:"image/png"}));
      el("image").src = url; el("image").alt = item.name;
      el("save").href = url; el("save").download = item.name;
      el("name").textContent = item.name; el("viewer").hidden = false;
      el("status").textContent = item.width + " × " + item.height + " pixels";
      el("viewer").scrollIntoView({block:"start"});
    } catch (e) { if (token === selection) el("status").textContent = e.message; }
  }
  async function load() {
    const token = ++listing;
    close(); el("list").replaceChildren(); el("status").textContent = "Loading received images…";
    el("next").hidden = el("previous").hidden = true;
    try {
      const data = await api("pictures", {page});
      if (token !== listing) return;
      el("detail").textContent = data.note;
      el("status").textContent = data.total ? data.total + (data.total === 1 ? " saved image" : " saved images") : "No images saved for this radio yet.";
      for (const item of data.images) {
        const b = document.createElement("button"), title = document.createElement("strong"), meta = document.createElement("small");
        b.className = "btn"; title.textContent = item.name;
        meta.textContent = new Date(item.ts*1000).toISOString().slice(0,16).replace("T"," ") + " UTC · " + item.width + " × " + item.height;
        b.append(title,meta); b.onclick = () => open(item); el("list").append(b);
      }
      el("previous").hidden = !page; el("next").hidden = (page+1)*24 >= data.total;
    } catch (e) { if (token === listing) el("status").textContent = e.message; }
  }
  el("zoom").onclick = () => { el("zoom").textContent = el("frame").classList.toggle("full") ? "Fit to screen" : "View at full size"; };
  el("close").onclick = () => { close(); el("status").textContent = ""; };
  el("next").onclick = () => { page++; load(); };
  el("previous").onclick = () => { page--; load(); };
  el("refresh").onclick = load; window.addEventListener("pagehide", close); load();
})();
