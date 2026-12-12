// Test the embedded pages with station responses and no access to RF equipment.
const {chromium, webkit} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

(async () => {
  const browser = process.env.DXB_BROWSER_ENGINE === "webkit" ? await webkit.launch() :
    await chromium.launch({executablePath:"/usr/bin/chromium",args:["--no-sandbox"]});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844},hasTouch:true});
    const errors = [], writes = [], profiles = {field:{mode:"ardop"},base:{mode:"xara"},aprs:{mode:"packet1200"}};
    const radios = [
      {name:"aprs",label:"Packet station",owner:"graywolf",present:true,pat_state:"inactive"},
      {name:"field",label:"Field radio",owner:"",present:true,pat_state:"inactive"},
      {name:"base",label:"Base radio",owner:"",present:false,pat_state:"inactive"}
    ];
    let holdField, delayField = false, failProfile = false, internetStarted = false;
    page.on("pageerror",e => errors.push(e.message));
    await page.route("http://localhost:8900/**", async route => {
      const file = new URL(route.request().url()).pathname;
      if (!file.startsWith("/api/cli/")) {
        const type = {".css":"text/css",".html":"text/html",".js":"text/javascript",".woff2":"font/woff2"}[path.extname(file)];
        if (!type) return route.fulfill({status:404,body:""});
        return route.fulfill({contentType:type,body:await fs.readFile(path.join(__dirname,"../../station/web",file.slice(1)))});
      }
      const {args:[action,radio],stdin} = route.request().postDataJSON();
      const data = JSON.parse(stdin || "{}");
      let result;
      if (file.endsWith("dxberry-mail") && action === "list") {
        result={call:process.env.DXB_SCREENSHOT_CALL || "N0CALL",messages:[],total:0,radio:""};
      } else if (file.endsWith("dxberry-mail") && action === "account") {
        result={call:"N0CALL",revision:"1",has_password:true};
      } else if (file.endsWith("dxberry-mail") && action === "set-account") {
        return route.fulfill({json:{exit:6,stdout:"",stderr:"Account changed. Reopen it."}});
      } else if (file.endsWith("dxberry-winlink")) {
        if (action === "radios") result=radios;
        if (action === "get") {
          if (delayField && radio === "field") { delayField=false; await new Promise(resolve=>{holdField=resolve;}); }
          if (failProfile) return route.fulfill({json:{exit:6,stdout:"",stderr:"Radio settings unavailable."}});
          result=profiles[radio];
        }
        if (action === "save") { writes.push([action,radio,data.mode]); result=profiles[radio]=data; }
      } else if (action === "claim-free") {
        writes.push([action,radio]); radios[1].owner="pat"; radios[1].pat_state="active"; result={};
      } else if (file.endsWith("dxberry-netmail")) {
        if (action === "directory") result={rows:[{call:"N0LAB-10",mode:"ARDOP",dial:14100000,center:14101500,service:"PUBLIC"}],
          checked:{PUBLIC:1000000},failed:[],total:1};
        if (action === "start") {internetStarted=true;writes.push([action,"internet"]);}
        if (["start","history"].includes(action)) result={running:false,history:internetStarted?[{started:1000000,result:"Complete",sent:1,received:0}]:[]};
      }
      assert.notEqual(result,undefined,"Unexpected fixture operation "+file+" "+action);
      return route.fulfill({json:{exit:0,stdout:JSON.stringify(result),stderr:""}});
    });
    const named = name => page.getByRole("button",{name,exact:true});
    const choose = id => page.locator("#"+id);
    async function capture(name) {
      if (process.env.DXB_DESK_EVIDENCE) await page.screenshot({path:path.join(process.env.DXB_DESK_EVIDENCE,name+".png")});
    }
    await page.goto("http://localhost:8900/winlink.html");
    await page.getByText("Your inbox is empty").waitFor();
    await page.evaluate(()=>document.fonts.ready); await capture("03-mailbox");
    await named("Account").click();
    await named("Save account").click();
    await page.locator("#account-dialog #account-error").getByText("Account changed. Reopen it.").waitFor();
    await named("Close").click();
    await named("Send & receive").click(); await capture("04-exchange");
    await choose("open-modem").click();
    await page.waitForFunction(()=>document.querySelector("#modem-type").value==="ardop" && !document.querySelector("#pat-start").hidden);
    assert.equal(await choose("modem-radio").inputValue(),"field");
    await choose("open-modem").evaluate(node=>node.scrollIntoView({block:"start"}));
    await capture("05-radio");
    await choose("modem-radio").selectOption("aprs");
    await page.getByText(/Assigned to graywolf/).waitFor(); assert(await choose("pat-start").isHidden());
    delayField = true;
    await choose("modem-radio").selectOption("field");
    while (!holdField) await page.waitForTimeout(10);
    await choose("modem-radio").selectOption("base");
    await page.waitForFunction(()=>document.querySelector("#modem-type").value==="xara");
    holdField();
    await page.getByText(/interface disconnected/).waitFor();
    assert(await choose("pat-start").isHidden());
    await choose("modem-radio").selectOption("field");
    await page.waitForFunction(()=>!document.querySelector("#pat-start").hidden);
    await choose("modem-type").selectOption("varafm");
    assert(await choose("pat-start").isDisabled());
    assert(await choose("modem-endpoint").isVisible()); assert(await choose("modem-path").isDisabled());
    await choose("modem-endpoint").fill("modem.example:8300");
    for (const move of [()=>choose("modem-radio").selectOption("aprs"),()=>choose("radio-refresh").click()]) {
      page.once("dialog",dialog=>dialog.dismiss());
      await move();
      assert.equal(await choose("modem-radio").inputValue(),"field");
      assert.equal(await choose("modem-endpoint").inputValue(),"modem.example:8300");
      assert(await choose("modem-save").isEnabled());
    }
    await named("Save modem settings").click();
    await page.getByText(/Saved for the next Pat session/).waitFor();
    page.once("dialog",dialog=>dialog.dismiss());
    await choose("pat-start").click();
    assert.deepEqual(writes,[["save","field","varafm"]]);
    page.once("dialog",dialog=>dialog.accept()); await choose("pat-start").click();
    await choose("pat-open").waitFor();
    assert.equal(await choose("pat-open").getAttribute("href"),"https://localhost:8081/");
    assert.equal(await choose("pat-transport").innerText(),"VARA FM");
    assert(await choose("modem-type").isDisabled());
    await page.locator("#directory summary").click(); await page.getByRole("button",{name:/Use N0LAB-10/}).click();
    await page.getByText(/N0LAB-10 · ARDOP · 14.100000 MHz dial/).waitFor();
    assert.deepEqual(writes,[["save","field","varafm"],["claim-free","field"]]);
    await page.locator("#netmail summary").click(); await named("Send and receive via Internet").click();
    await page.getByText(/1 sent, 0 received/).waitFor();
    failProfile=true;
    await choose("radio-refresh").click(); await page.getByText("Radio settings unavailable.").waitFor();
    assert(await choose("modem-save").isDisabled()); assert(await choose("pat-start").isHidden());
    failProfile=false;
    await page.goto("http://localhost:8900/winlink.html?radio=field&modem=ardop");
    await choose("pat-open").waitFor();
    assert.equal(await choose("pat-transport").innerText(),"VARA FM");
    await page.goto("http://localhost:8900/winlink.html?radio=removed&modem=ardop");
    await page.getByText(/no longer registered/).waitFor();
    assert.equal(await choose("modem-radio").inputValue(),"");
    assert(await choose("pat-start").isHidden());
    radios[0].owner="mercurygw";
    await page.goto("http://localhost:8900/winlink.html?radio=aprs&modem=ardop");
    await page.getByRole("link",{name:"Open Mercury mail exchange"}).waitFor();
    assert.equal(await choose("modem-radio").inputValue(),"aprs");
    assert(await choose("pat-start").isHidden());
    await page.setViewportSize({width:320,height:690});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.emulateMedia({colorScheme:"dark"}); await capture("06-radio-dark");
    await page.setViewportSize({width:1280,height:850});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(writes,[["save","field","varafm"],["claim-free","field"],["start","internet"]]);
    assert.deepEqual(errors,[]);
    console.log("Winlink mailbox, radio setup, ownership, stale reads, gateway handoff and explicit exchanges passed.");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
