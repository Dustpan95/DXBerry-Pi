"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const topics = byId("topics"), search = byId("find");
  const groups = Array.from(document.querySelectorAll("#reading section"), section => {
    const heading = section.querySelector("h2").textContent;
    const group = document.createElement("div");
    const title = document.createElement("h2");
    title.textContent = heading;
    group.append(title);
    topics.append(group);
    const entries = Array.from(section.querySelectorAll("article"), article => {
      const link = document.createElement("a");
      const name = article.querySelector("h3").textContent;
      link.textContent = name;
      link.href = "#" + article.id;
      group.append(link);
      if (!["start","radio","operate","meters","planner","sound","access","updates"].includes(article.id)) {
        const open = document.createElement("a");
        open.textContent = "Find in Programs";
        open.className = "next";
        open.href = "/?find=" + article.id + "#programs";
        article.append(open);
      }
      return {article, link, name, text:(heading + " " + name + " " + article.id + " " + article.textContent).toLowerCase()};
    });
    return {section, group, entries};
  });
  const all = groups.flatMap(g => g.entries);
  function filter() {
    const words = search.value.trim().toLowerCase().split(/\s+/);
    let count = 0;
    for (const {group, entries} of groups) {
      group.hidden = true;
      for (const entry of entries) {
        entry.link.hidden = !words.every(w => entry.text.includes(w));
        if (!entry.link.hidden) { count++; group.hidden = false; }
      }
    }
    byId("matches").textContent = !count ? "No matches. Try a mode or a shorter name." :
      search.value ? count + (count === 1 ? " topic" : " topics") : "";
  }
  function read() {
    const selected = all.find(e => e.article.id === location.hash.slice(1));
    const current = selected || all[0];
    document.body.classList.toggle("reading-topic", !!selected);
    document.title = current.name + " · DXBerry Help";
    for (const {section,entries} of groups) {
      section.hidden = !entries.includes(current);
      for (const e of entries) {
        e.article.hidden = e !== current;
        if (e === current) e.link.setAttribute("aria-current", "page");
        else e.link.removeAttribute("aria-current");
      }
    }
    if (selected) {
      search.value = ""; filter();
      current.link.scrollIntoView({block:"nearest"});
      const heading = current.article.querySelector("h3");
      heading.tabIndex = -1;
      heading.focus({preventScroll:true});
    } else if (location.hash === "#topics") {
      search.focus({preventScroll:true});
    }
    window.scrollTo(0,0);
  }
  search.oninput = filter;
  window.addEventListener("hashchange", read);
  read();
})();
