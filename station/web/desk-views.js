"use strict";
// Task views only change what's on screen. Forms, running sessions and drafts stay mounted.
(() => {
  const picker = document.getElementById("desk-view");
  if (!picker) return;
  const panels = [...document.querySelectorAll("[data-desk-view]")];
  const views = [...picker.options].map(option => option.value);
  function select(view) {
    picker.value = views.includes(view) ? view : views[0];
    for (const panel of panels) {
      panel.classList.toggle("desk-inactive", picker.value !== "all" &&
        !panel.dataset.deskView.split(" ").includes(picker.value));
    }
  }
  function fromAddress() {
    const anchor = location.hash.slice(1);
    const target = document.getElementById(anchor);
    const panel = target?.closest("[data-desk-view]");
    select(views.includes(anchor) ? anchor : panel?.dataset.deskView.split(" ")[0]);
  }
  picker.onchange = () => {
    select(picker.value);
    history.pushState(null, "", "#" + picker.value);
  };
  // A constraint in another part of a shared form must be visible for native validation.
  document.addEventListener("invalid", event => {
    const panel = event.target.closest(".desk-inactive");
    if (panel) select("all");
  }, true);
  window.addEventListener("hashchange", fromAddress);
  fromAddress();
})();
