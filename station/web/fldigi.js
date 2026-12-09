"use strict";
(() => {
  const radio = new URLSearchParams(location.search).get("radio") || "";
  const el = id => document.getElementById(id);
  const names = {RTTY: "RTTY", WEFAX576: "Weatherfax • IOC 576", WEFAX288: "Weatherfax • IOC 288",
    MFSK16: "MFSK16", MFSK32: "MFSK32", MFSK64: "MFSK64", MFSK128: "MFSK128"};
  const call = (action, data) => dxb.runJSON(["dxberry-fldigi", action, radio, "--json"], data && JSON.stringify(data));
  let last, loading = false;
  if (!/^[a-z][a-z0-9]{0,11}$/.test(radio)) {
    el("reading").textContent = "Open the digital operating desk from a radio running fldigi.";
    return;
  }
  el("radio").textContent = radio;
  el("desktop").href = "/screen#fldigi-" + radio;
  el("desktop").hidden = false;
  el("archive").href = "/fldigi-images.html?radio=" + radio;
  el("archive").hidden = false;

  function buttons() {
    el("mode").disabled = !last || last.state !== "RX";
    el("apply").disabled = loading || el("mode").disabled || !el("mode").value || el("mode").value === last?.mode;
  }
  function render(result) {
    const selector = el("mode"), choices = result.choices;
    const previous = last && last.mode === result.mode ? selector.value : result.mode;
    if (JSON.stringify(choices) !== JSON.stringify(last?.choices)) {
      selector.replaceChildren(...choices.map(m => new Option(names[m] || m, m)));
    }
    selector.value = choices.includes(previous) ? previous : (choices.includes(result.mode) ? result.mode : "");
    last = result;
    el("reading").textContent = [result.state, names[result.mode] || result.mode, result.carrier_hz + " Hz audio", "fldigi " + result.version].join(" · ");
    el("detail").textContent = result.mode.startsWith("WEFAX") ? "Open the waterfall to see the chart build and save it." :
      "Use the waterfall to tune a signal. The native keyboard provides transmit, macros, logging, and MFSK pictures.";
    el("output-heading").textContent = result.mode.startsWith("WEFAX") ? "Chart reception" : "Received text";
    el("decoded").textContent = result.mode.startsWith("WEFAX") ? (result.fax || "Waiting for chart synchronisation…") : (result.text || "Waiting for decoded text…");
  }
  async function refresh() {
    if (loading || document.hidden) return;
    loading = true;
    try { render(await call("status")); }
    catch (e) {
      last = null;
      el("reading").textContent = e.message;
      el("decoded").textContent = "Receiver unavailable.";
      el("detail").textContent = "";
    } finally { loading = false; buttons(); }
  }
  el("mode").addEventListener("change", buttons);
  el("mode-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (loading || el("apply").disabled || !last) return;
    loading = true;
    buttons();
    try {
      render(await call("mode", {mode: el("mode").value, current: last.mode}));
      el("feedback").textContent = last.mode.startsWith("WEFAX") ? "Weatherfax selected with transmit disabled in fldigi." : "Mode confirmed. Manage transmit permissions in fldigi.";
    } catch (e) { el("feedback").textContent = e.message; last = null; }
    finally { loading = false; buttons(); }
  });
  refresh();
  setInterval(refresh, 4000);
  document.addEventListener("visibilitychange", refresh);
})();
