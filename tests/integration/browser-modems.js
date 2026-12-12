const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

(async () => {
  const browser = await chromium.launch({executablePath:"/usr/bin/chromium",args:["--no-sandbox"]});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const writes = [], errors = [];
    const programs = ["mercurygw","mercury","pat","hfpacket","varac","xara","hfrelay"].map(name =>
      ({name,label:name,kind:"radio",installed:true,version:"1",sessions:[],kept:[]}));
    const radios = {
      home:{present:true,label:"Main receiver",owner:"mercurygw",audio:{},cat:{},wiring:"full",varac_modem:"auto"},
      portable:{present:true,label:"Portable",owner:"",audio:{},cat:{},wiring:"full",varac_modem:"manual"}
    };
    programs[0].sessions.push({radio:"home",state:"running"});
    const report = {generated:new Date().toISOString(), radios:{ok:true,radios,apps:programs,candidates:[]},
      apps:{ok:true,programs},settings:{ok:false},updates:{ok:false},network:{},release:{},pi:{},time:{},services:{},station:{},graywolf:{}};
    page.on("pageerror", e => errors.push(e.stack));
    await page.route("http://localhost:8900/**", async route => {
      let p = new URL(route.request().url()).pathname;
      if (p.startsWith("/api/cli/")) {
        const name=p.split("/").pop(), a = route.request().postDataJSON().args;
        let output = {};
        if(name==="dxberry-status") output=report;
        if(name==="dxberry-config") output={failed:"No fixture settings"};
        if(name==="dxberry-radio" && a[0]==="models") output=[];
        if(name==="dxberry-app" && a[0]==="modems") output=["mercury","ardop","xara","packet"].map(id=>({id,version:"1.2",installed:true}));
        if(name==="dxberry-radio" && a[0]==="claim-free") {writes.push(a);radios.portable.owner=a[2];}
        if (["claim","release","power","start","stop","start-expected","install","update","tune"].includes(a[0])) writes.push(a);
        return route.fulfill({json:{exit:0,stdout:JSON.stringify(output),stderr:""}});
      }
      if(p==="/") p="/index.html";
      const type={".js":"text/javascript",".css":"text/css",".html":"text/html"}[path.extname(p)];
      if(!type) return route.fulfill({status:404,body:""});
      return route.fulfill({contentType:type,body:await fs.readFile(path.join(__dirname,"../../station/web",p.slice(1)))});
    });
    const base="http://localhost:8900/";
    report.radios.radios={};
    await page.goto(base);
    await page.getByText("Connect your first radio").waitFor();
    await page.locator("#first-run").getByRole("link",{name:"Open Station"}).click();
    await page.getByText("Radios",{exact:true}).waitFor();
    report.radios.radios=radios;
    await page.goto(base+"?find=mercury#programs");
    await page.getByText("2 of 7 programs").waitFor();
    await page.selectOption("#program-filter","running");
    await page.getByText("1 of 7 programs").waitFor();
    const active = page.locator("#program-list .prog-row[data-search]:visible");
    assert.equal(await active.getAttribute("data-program"),"mercurygw");
    assert.equal(await active.getByRole("link",{name:/Open gateway/}).getAttribute("href"),"/gateway.html?radio=home");
    assert.equal(await active.locator(".prog-guide").getAttribute("href"),"/help.html#mercurygw");
    await page.fill("#program-search","does not exist");
    await page.getByText(/No matching programs/).waitFor();
    for (const width of [320,390,1000,1211,1440]) {
      await page.setViewportSize({width,height:844});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"Overflow at "+width);
    }
    assert.deepEqual(writes,[]);
    await page.setViewportSize({width:390,height:844});
    await page.goto("http://localhost:8900/#modems");
    const desk=page.locator("#modems");
    await desk.getByRole("link",{name:"Gateway desk"}).waitFor();
    assert.equal(await desk.getByRole("button",{name:"Assign and start"}).count(),0);
    assert.equal(await desk.getByRole("link",{name:"Gateway desk"}).getAttribute("href"),"/gateway.html?radio=home");
    assert.equal(await desk.locator("article header span").first().innerText(),"1.2");
    assert.equal(await desk.getByRole("link",{name:"Relay desk"}).getAttribute("href"),"/hfrelay.html?radio=home");
    const monitor = desk.getByRole("link",{name:"Radio status"});
    assert.equal(await monitor.getAttribute("href"),"/radio-monitor#home");
    await desk.getByLabel("Radio",{exact:true}).selectOption("portable");
    assert.equal(await monitor.getAttribute("href"),"/radio-monitor#portable");
    await desk.getByText("This profile uses its own VarAC modem settings").waitFor();
    const ar = desk.locator("article").filter({has:page.getByRole("heading",{name:"ARDOP",exact:true})});
    assert.match(await ar.getByRole("link",{name:"Set up Winlink"}).getAttribute("href"), /radio=portable&modem=ardop/);
    const mercury=desk.locator("article").filter({has:page.getByRole("heading",{name:"Mercury HF",exact:true})});
    await mercury.getByRole("button",{name:"Assign and start"}).first().click();
    await page.locator("#confirm").getByRole("button",{name:"Cancel"}).click();
    assert.deepEqual(writes,[]);
    await mercury.getByRole("button",{name:"Assign and start"}).first().click();
    await page.locator("#confirm").getByRole("button",{name:"Assign and start"}).click();
    await page.waitForFunction(()=>document.querySelector(".modem-profile")?.innerText.includes("mercurygw"));
    assert.deepEqual(writes,[["claim-free","portable","mercurygw","--json"]]);
    assert(Number(await page.evaluate(()=>document.documentElement.scrollWidth))<=390);
    assert.deepEqual(errors,[]);
    console.log("Modem inventory, mobile layout, busy radio, cancel and guarded claim passed.");
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
