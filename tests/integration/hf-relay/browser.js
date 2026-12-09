const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs/promises"), path=require("node:path");
(async()=>{
  const browser=await chromium.launch({executablePath:"/usr/bin/chromium",args:["--no-sandbox"]});
  try {
    const page=await browser.newPage({viewport:{width:375,height:812}});
    const actions=[], errors=[];
    const state={running:false,packet_running:true,owner:"hfpacket",heard:[],messages:[],trust:{stations:[]}};
    let allow=false;
    page.on("pageerror",e=>errors.push(e.message));
    page.on("dialog",dlg=>allow?dlg.accept():dlg.dismiss());
    await page.route("http://localhost:8900/**",async route=>{
      const p=new URL(route.request().url()).pathname;
      if (p==="/api/cli/dxberry-relay") {
        const req=route.request().postDataJSON(), action=req.args[0], data=JSON.parse(req.stdin||"{}");
        let result=state;
        if(action!=="status") actions.push([action,data]);
        if(action==="start") Object.assign(state,{running:true,active:true,connected:true,identity:"N0LAB-1 "+"a".repeat(64),...data});
        if(action==="stop") Object.assign(state,{running:false,active:false});
        if(action==="send") {state.messages=[{direction:"out",kind:"Chat",to:[data.to],state:"InTransit",text:data.text}];result={id:"abc"};}
        return route.fulfill({json:{exit:0,stderr:"",stdout:JSON.stringify(result)}});
      }
      const type={".html":"text/html",".js":"text/javascript",".css":"text/css"}[path.extname(p)];
      if(!type)return route.fulfill({status:404,body:""});
      return route.fulfill({contentType:type,body:await fs.readFile(path.join(__dirname,"../../../station/web",p.slice(1)))});
    });
    await page.goto("http://localhost:8900/hfrelay.html?radio=bench");
    await page.getByText("Relay stopped",{exact:true}).waitFor();
    assert.deepEqual(actions,[]);
    await page.locator("#start").click();await page.getByRole("heading",{name:"Receive monitor"}).waitFor();
    assert.equal(await page.locator("#send").isEnabled(),false);
    await page.locator("#stop").click();await page.getByRole("heading",{name:"Relay stopped"}).waitFor();
    await page.locator("#access").selectOption("tx");await page.locator("#start").click();
    assert.deepEqual(actions.map(a=>a[0]),["start","stop"]);
    allow=true;
    await page.locator("#start").click();await page.getByText("Two-way packet link").waitFor();
    await page.locator("#peer").fill("N0LAB-2");await page.locator("#message").fill("Portable station test");
    await page.locator("#send").click();await page.getByText("To N0LAB-2 · In relay custody").waitFor();
    assert.deepEqual(actions.at(-1),["send",{to:"N0LAB-2",text:"Portable station test"}]);
    assert.deepEqual(errors,[]);
    console.log("HF relay phone interface, receive-only start and transmission confirmation passed.");
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
