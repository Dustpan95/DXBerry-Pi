// Work from the shipped boot page and public catalog. No Pi, RF access or external site required.
"use strict";
const {chromium, webkit} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {execFileSync} = require("node:child_process");
const {pathToFileURL} = require("node:url");
const {tmpdir} = require("node:os");
const root = path.resolve(__dirname, "../..");

async function firstBoot(page) {
  const dir = await fs.mkdtemp(path.join(tmpdir(), "dxberry-first-"));
  const requests = [];
  page.on("request", r => { if (/^https?:/.test(r.url())) requests.push(r.url()); });
  try {
    const filePath = path.join(root,"boot/START-HERE.html");
    if (process.env.DXB_NO_FILE_URL) await page.setContent(await fs.readFile(filePath,"utf8"));
    else await page.goto(pathToFileURL(filePath).href);
    await page.fill("#password","Test-only-9!");
    await page.fill("#again","other-password");
    await page.click("#download");
    assert.match(await page.innerText("#error"), /differ/);
    await page.fill("#again","Test-only-9!");
    await page.fill("#call","bad/line");
    await page.click("#download");
    assert.match(await page.innerText("#error"), /digits/);
    await page.fill("#call","n0call-10");
    const [file] = await Promise.all([page.waitForEvent("download"),page.click("#download")]);
    assert.equal(file.suggestedFilename(),"dxberry.txt");
    await file.saveAs(path.join(dir,"dxberry.txt"));
    assert.equal(await page.inputValue("#password"),"");
    assert.deepEqual(requests,[]);
    const dietpi = path.join(dir,"dietpi.txt");
    execFileSync("bash", [path.join(root,"provision/bin/dxberry-preboot")], {env:{
      ...process.env, DXB_LIB:path.join(root,"provision/lib"), DXB_BOOT_DIR:dir, DXB_STATE_DIR:dir,
      DXB_DIETPI_TXT:dietpi, DXB_DIETPI_WIFI:path.join(dir,"wifi.txt")
    }});
    const result = await fs.readFile(dietpi, "utf8");
    assert.match(result,/^AUTO_SETUP_GLOBAL_PASSWORD=Test-only-9!$/m);
    assert.match(result,/^AUTO_SETUP_NET_USESTATIC=0$/m);
    assert.match(await fs.readFile(path.join(dir,"dxberry.txt"),"utf8"), /^CALLSIGN=N0CALL-10$/m);
    assert(!(await fs.readdir(dir)).includes("dxberry-ERROR.txt"));
  } finally { await fs.rm(dir,{recursive:true,force:true}); }
}

(async () => {
  const browser=process.env.DXB_BROWSER_ENGINE==="webkit" ? await webkit.launch() :
    await chromium.launch({executablePath:"/usr/bin/chromium",args:["--no-sandbox"]});
  try {
    const errors=[];
    const page=await browser.newPage({viewport:{width:360,height:760}});
    page.on("pageerror",e=>errors.push(e.message));
    await firstBoot(page);
    const catalog=(await fs.readFile(path.join(root,"provision/share/apps.tsv"),"utf8"))
      .split("\n").filter(line=>line && !line.startsWith("#")).map(line=>line.split("\t")[0]);
    const base="http://localhost:8900";
    const reads=[];
    let socket, tick=0;
    const radio = (tx,freq=14074700) => JSON.stringify({type:"rig",radio:"field",data:{
      connected:true,answering:true,updated_at:new Date(1700000000000 + ++tick).toISOString(),
      freq,mode:"USB",vfo:"VFOA",passband:2800,ptt_known:true,ptt:tx,
      meters:{SWR:1.3,RFPOWER_METER_WATTS:14,STRENGTH:-12,TEMP_METER:41,VD_METER:13.6}
    }});
    await page.routeWebSocket("**/api/events",ws=>{
      socket=ws;
      ws.onMessage(text=>{
        assert.deepEqual(JSON.parse(text),{type:"watch",radio:"field",level:"page"});
        ws.send(radio(false));ws.send(radio(false));
      });
    });
    await page.route(base+"/**",async route=>{
      const req=route.request();
      const name=new URL(req.url()).pathname;
      if (name==="/api/radio/field") {
        reads.push(req.method());
        return route.fulfill({json:{radio:{name:"field",label:"Field station",has_cat:true},
          caps:{CanGetPTT:true,CanGetVFO:true,ReadableMeters:["SWR","RFPOWER_METER_WATTS","STRENGTH","TEMP_METER","VD_METER"]}}});
      }
      if (name.startsWith("/api/cli/")) {
        const [action]=req.postDataJSON().args;
        assert(["radios","get","list","history","directory"].includes(action), action);
        const result=action==="radios" ? ["field","other"].map(name=>({name,label:name==="field" ? "Field station" : "Base",owner:"",present:true})) :
          action==="get" ? {mode:"ardop"} : {call:process.env.DXB_SCREENSHOT_CALL || "N0CALL",messages:[],total:0,rows:[],history:[]};
        return route.fulfill({json:{exit:0,stdout:JSON.stringify(result),stderr:""}});
      }
      const local=name==="/radio-monitor" ? name+".html" : name;
      const type={".html":"text/html",".js":"text/javascript",".css":"text/css",".woff2":"font/woff2",".png":"image/png"}[path.extname(local)];
      if (!type) return route.fulfill({status:404});
      await route.fulfill({contentType:type,body:await fs.readFile(path.join(root,"station/web",local))});
    });
    await page.goto(base+"/help.html");
    const ids=await page.locator("article").evaluateAll(nodes=>nodes.map(n=>n.id));
    for(const name of catalog) assert(ids.includes(name),name+" missing from help");
    assert.deepEqual(await page.locator('a[href^="#"]').evaluateAll(links=>
      links.filter(link=>!document.getElementById(link.hash.slice(1))).map(link=>link.href)),[]);
    await page.fill("#find","FT8");
    await page.locator('#topics a[href="#wsjtx"]').click();
    await page.locator("#wsjtx").waitFor();
    await page.click("#contents");
    await page.fill("#find","Winlink");
    await page.locator('#topics a[href="#pat"]').click();
    await page.locator("#pat").waitFor();
    assert.equal(await page.locator("#pat .next").last().getAttribute("href"),"/?find=pat#programs");
    for(const width of [320,390,1024,1280]) {
      await page.setViewportSize({width,height:760});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),String(width));
    }
    await page.setViewportSize({width:390,height:844});
    await page.goto(base+"/winlink.html?radio=field&modem=saved");
    await page.locator("#desk-instruments button").waitFor();
    assert.deepEqual(reads,[]);
    await page.getByRole("button",{name:"Radio status"}).click();
    const panel=page.frameLocator("#desk-meters iframe");
    await panel.getByText("S7",{exact:true}).waitFor();
    await panel.getByText("13.6 V",{exact:true}).waitFor();
    assert.equal(await panel.locator("#last-burst").isVisible(),false);
    if(process.env.DXB_PROOF) {
      await page.locator("#radio-route").evaluate(node=>node.scrollIntoView({block:"start"}));
      await page.screenshot({path:path.join(process.env.DXB_PROOF,"after-monitor.png")});
    }
    socket.send(radio(true));
    await panel.getByText("14.0 W",{exact:true}).waitFor();
    socket.send(radio(false));
    await panel.locator("#last-burst").waitFor();
    assert.match(await panel.locator("#last-burst").innerText(), /1.30:1.*14.0 W/);
    assert(await panel.getByText("14.0 W",{exact:true}).isHidden());
    socket.send(radio(false,7100000));
    await panel.locator("#last-burst").waitFor({state:"hidden"});
    await page.selectOption("#modem-radio","other");
    assert.equal(await page.locator("#desk-meters iframe").count(),0);
    assert.deepEqual(reads,["GET"]);
    assert.deepEqual(errors,[]);
    console.log("Offline boot file, preboot, catalog help, display sizes, read-only radio dock and TX history passed.");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
