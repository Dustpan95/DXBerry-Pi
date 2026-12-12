"use strict";
(() => {
  const names = {openwebrx: [8084,"Open HF receiver"], satdump: [8085,"Open satellite desktop"]};
  const get = id => document.getElementById(id);
  let pending = false;
  async function run(action, name, password) {
    if (pending) return;
    pending = true;
    try {
      document.querySelectorAll("#admin button,#openwebrx button,#satdump button").forEach(b => { b.disabled = true; });
      const result = await dxb.runJSON(["dxberry-receiver",action,"--json"], name ? JSON.stringify({name,password}) : undefined);
      if (!Object.keys(names).every(key => typeof result?.[key]?.installed === "boolean")) {
        throw new Error("Receiver status unavailable. Refresh to retry.");
      }
      for (const [key, [port, caption]] of Object.entries(names)) {
        const view = get(key), item = result[key];
        view.replaceChildren();
        const p = document.createElement("p");
        p.textContent = item.installed ? (item.running ? "Running" : "Stopped") + (item.autostart ? " · starts at boot" : " · manual start") : "Install from Programs to use this receiver.";
        view.append(p);
        if (key === "openwebrx") get("admin").hidden = !item.installed;
        if (!item.installed) continue;
        if (item.running) {
          const link = document.createElement("a");
          link.href = "https://" + location.hostname + ":" + port + "/";
          link.className = "btn primary"; link.textContent = caption; view.append(link);
        }
        for (const [command,label] of [[item.running?"stop":"start",item.running?"Stop receiver":"Start receiver"],
                                       [item.autostart?"disable":"enable",item.autostart?"Disable start at boot":"Start at boot"]]) {
          const btn = document.createElement("button");
          btn.className = "btn"; btn.textContent = label;
          btn.onclick = () => run(command,key); view.append(" ",btn);
        }
      }
      get("message").textContent = action === "password" ? "Receiver administrator password saved." : "";
    } catch (error) {
      get("message").textContent = error.message;
      if (action === "status") {
        for (const key of Object.keys(names)) get(key).replaceChildren();
        get("admin").hidden = true;
      }
    }
    finally { pending = false; document.querySelectorAll("#admin button,#openwebrx button,#satdump button").forEach(b => { b.disabled = false; }); }
  }
  get("admin").onsubmit = e => {e.preventDefault();const input=get("password");run("password","openwebrx",input.value);input.value="";};
  get("refresh-service").onclick = () => run("status");
  dxb.onVisible(() => run("status")); run("status");
})();
