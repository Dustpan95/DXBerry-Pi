const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { extname, join } = require("node:path");
(async () => {
  const browser = await chromium.launch({executablePath:"/usr/bin/chromium",args:["--no-sandbox"]});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const errors=[], calls=[], messages=[];
    let mode="RTTY", draft={revision:"",to:"",subject:"",body:""};
    let queued = null, iq = null, decoded = false, badList = false;
    const png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6NWsAAAAASUVORK5CYII=";
    const chart = {id:"0".repeat(64),name:"Received chart.png",size:Buffer.from(png,"base64").length,width:1,height:1,ts:5000};
    page.on("pageerror",e=>errors.push(e.message));
    await page.route("http://localhost:8900/**", async route => {
      const url=new URL(route.request().url()), p=url.pathname;
      if (p.startsWith("/api/cli/")) {
        const q=route.request().postDataJSON(), args=q.args, d=JSON.parse(q.stdin||"{}"); calls.push({args,d});
        let result;
        if(p.endsWith("/dxberry-planner")) {
          if (args[0]==="queue") {
            assert.deepEqual(d,{app:"fldigi",minutes:60,policy:"resume"});
            queued={app:"fldigi",state:"waiting",note:"Waiting for current session."};
          }
          if(args[0]==="cancel") queued=null;
          if(args[0]==="schedule") assert.deepEqual(d,{transport:"mail-p2p",peer:"K1XYZ",clock:"22:45",zone:"America/Chicago",window:15,enabled:true});
          result={request:queued,schedule:null,mail_note:""};
        } else if(p.endsWith("/dxberry-app") && args[0]==="list") {
          result=[{kind:"radio",name:"fldigi",label:"fldigi",installed:true}];
        } else if(p.endsWith("/dxberry-receiver")) {
          if(args[0]==="status") result={openwebrx:{installed:true,running:false},satdump:{installed:true,running:false}};
          else switch(d.action) {
            case "list": result=badList ? {} : {items:iq?[{...iq,decoded}]:[]};break;
            case "begin": iq={name:d.name,size:d.size,id:"abcd",received:0};result={id:iq.id,received:0};break;
            case "chunk": assert.equal(d.id,iq.id);assert.equal(d.offset,iq.received);iq.received+=Buffer.from(d.data,"base64").length;result={received:iq.received};break;
            case "decode": assert.equal(d.center,10000);assert.equal(d.channel,10002);decoded=true;result={count:1};break;
            case "page": result={data:Buffer.from('{"type":"sample"}\n').toString("base64"),next:18,done:true};break;
            case "remove": iq=null;result={removed:true};break;
            default:throw Error("Unexpected recording request");
          }
        } else if (p.endsWith("/dxberry-mail")) {
          if(args[0]==="account") result={call:"N0CALL",has_password:true,revision:"4"};
          if(args[0]==="set-account") { assert.equal(d.revision,"4");assert.equal(d.password,"testvalue");result={call:"N0CALL",has_password:true,revision:"5"};}
          if(args[0]==="upload"){assert.equal(d.file.name,"test.bin");result={ready:true,offset:d.file.size};}
          if(args[0]==="attachment"){assert.equal(d.index,0);result={name:"test.bin",size:4,offset:0,data:"AAoN/w=="};}
          if(args[0]==="draft") result=draft;
          if(args[0]==="save") {assert.equal(d.revision,draft.revision);draft={...d,revision:"a".repeat(32)};result=draft;}
          if(args[0]==="list") result={call:"N0CALL",radio:"",messages:d.folder==="out"?messages:[],total:d.folder==="out"?messages.length:0};
          if(args[0]==="queue") {assert.equal(d.attachment.name,"test.bin");assert.equal(d.p2p_only,true);assert.equal(d.id,draft.revision);assert.match(d.id,/^[0-9a-f]{32}$/);messages.push({mid:"ABC",sender:"N0CALL",subject:d.subject,body:d.body,to:[d.to],date:"2026/12/09 04:30",files:["4 test.bin"],attachments:[{name:"test.bin",size:4}]});result={queued:true,mid:"ABC"};}
          if(args[0]==="read")result=messages.find(m=>m.mid===d.mid);
        } else if (args[0] === "get") {
          result={tx:true,mycall:"N0CALL",presets:{"Amateur RTTY":{baud:45.45,shift:170,stop:1.5}},
                  savedProfile:{baud:45,shift:170,stop:1.5},pendingProfile:null,
                  options:{baud:[45,45.45,50],shift:[170,425],stop:[1,1.5,2]},
                  fax:{enabled:false,start:"00:00",end:"00:30",center:8503900},faxStatus:"No chart yet.",macros:{CQ:"CQ DE {MYCALL}"},schedule:{enabled:false,mode:"RTTY",start:"00:00",end:"00:00"}};
        } else if (args[0] === "log") {
          assert.equal(d.call,"K1XYZ"); assert.equal(d.khz,"7040.000"); result={status:"Contact saved for the station logbook."};
        } else if (args[0] === "profile") {
          assert.equal(d.baud,50); assert.equal(d.shift,170); result={status:"Profile saved for the next fldigi start."};
        } else if (args[0] === "fax") {
          assert.equal(d.center,8503900); assert.equal(d.enabled,true); result={status:"Daily weatherfax receive window saved."};
        } else if (args[0] === "bulletins") {
          result={entries:[]};
        } else if (args[0] === "send") {
          assert.equal(d.text,"CQ DE N0CALL"); assert.match(d.id,/^[a-f0-9]{32}$/);
          result={status:"Message handed to fldigi."};
        } else if (args[0] === "pictures") {
          result = {total:1,images:[chart],note:""};
        } else if (args[0] === "picture") {
          assert.equal(d.id,chart.id); result = {size:chart.size,offset:d.offset,data:png};
        } else {
          if(args[0]==="mode"){assert.equal(d.current,mode);mode=d.mode;}
          const values = {afc:false,reverse:false,squelch:false,level:35,carrier:1500};
          if (args[0]==="adjust"){
            assert.deepEqual(d,{key:"level",value:40,previous:35}); values.level=d.value;
          }
          result={rtty:mode==="RTTY"?{quality:72.5,bandwidth:170,sideband:"USB",status:"",values}:null,mode,choices:["RTTY","WEFAX576","MFSK16","NAVTEX","SITORB"],carrier_hz:mode==="NAVTEX"?1000:1500,version:"4.2",state:"RX",fax:"Waiting for sync",text:"RYRY TEST"};
        }
        return route.fulfill({json:{exit:0,stdout:JSON.stringify(result),stderr:""}});
      }
      const ext=extname(p), contentType={".html":"text/html",".js":"text/javascript",".css":"text/css"}[ext];
      if(!contentType) return route.fulfill({status:404,body:""});
      return route.fulfill({contentType,body:await fs.readFile(join(__dirname, "../../station/web", p.slice(1)))});
    });
    await page.goto("http://localhost:8900/fldigi.html?radio=bench");
    await page.getByText("RYRY TEST").waitFor();
    await page.getByLabel("View",{exact:true}).selectOption("all");
    await page.getByText("No matching bulletins.").waitFor();
    assert.deepEqual([...new Set(calls.map(c=>c.args[0]))].sort(),["bulletins","get","status"]);
    await page.locator("#rtty-peer").fill("K1XYZ");
    await page.locator("#contact-khz").fill("7040.000");
    await page.getByText("Save QSO to station logbook").click();
    await page.getByText("Contact saved for the station logbook.").waitFor();
    await page.getByText("Modem profile",{exact:true}).click();
    await page.locator("#profile-baud").selectOption("50");
    await page.getByText("Apply at next fldigi start").click();
    await page.getByText("Profile saved for the next fldigi start.").waitFor();
    await page.locator("#fax-enabled").check();
    await page.getByText("Save chart window").click();
    await page.getByText("Daily weatherfax receive window saved.").waitFor();
    await page.getByRole("button",{name:"CQ",exact:true}).click();
    assert.equal(await page.locator("#rtty-message").inputValue(),"CQ DE N0CALL");
    assert.equal(calls.filter(c=>c.args[0]==="send").length,0);
    await page.getByRole("button",{name:"Transmit text",exact:true}).click();
    await page.getByText("Message handed to fldigi.").waitFor();
    await page.getByText(/Signal quality 73/).waitFor();
    await page.locator("#rtty-level").fill("40"); await page.getByRole("button",{name:"Apply threshold"}).click();
    await page.getByText("Confirmed by fldigi.").waitFor();
    await page.locator("#mode").selectOption("WEFAX576"); await page.locator("#apply").click();
    await page.getByText("Waiting for sync").waitFor();
    assert.equal(await page.locator("#desktop").getAttribute("href"),"/screen#fldigi-bench");
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator("#mode").selectOption("NAVTEX"); await page.locator("#apply").click();
    await page.getByText(/4208.500 kHz USB/).waitFor();
    const commands = calls.filter(c=>c.args[0]!=="status").length;
    await page.locator("#marine-side").selectOption("LSB");
    await page.getByText(/4210.500 kHz LSB/).waitFor();
    assert.equal(calls.filter(c=>c.args[0]!=="status").length,commands);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator("#archive").click();
    await page.getByRole("button",{name:/Received chart.png/}).click();
    await page.locator("#viewer").waitFor();
    assert.equal(await page.locator("#save").getAttribute("download"),chart.name);
    await page.locator("#zoom").click(); assert.equal(await page.locator("#zoom").textContent(),"Fit to screen");
    await page.goto("http://localhost:8900/winlink.html");
    await page.getByText("Your inbox is empty").waitFor();
    await page.locator("#open-account").click();
    await page.getByText(/Password saved/).waitFor(); assert.equal(await page.locator("#account-password").inputValue(),"");
    await page.locator("#account-password").fill("testvalue"); await page.getByText("Save account",{exact:true}).click();
    await page.getByText("Winlink account saved.").waitFor();
    await page.getByText("Compose",{exact:true}).click();
    await page.getByText("Delivery options and attachment",{exact:true}).click();
    await page.locator("#delivery").selectOption("peer");
    await page.locator("#to").fill("K2ABC");await page.locator("#topic").fill("Hello");await page.locator("#body").fill("Copy from Kansas");
    await page.locator("#attach-file").setInputFiles({name:"test.bin",mimeType:"application/octet-stream",buffer:Buffer.from([0,10,13,255])});
    await page.getByText("Attachment saved with the draft.").waitFor();
    await page.locator("#save").click();await page.getByText("Draft saved on the station.").waitFor();
    await page.reload();await page.getByText("Compose",{exact:true}).click();
    await page.locator("#form").waitFor(); assert.equal(await page.locator("#body").inputValue(),"Copy from Kansas");
    await page.locator("#queue").click();await page.getByRole("button",{name:/Hello/}).click();await page.getByText("Copy from Kansas").waitFor();
    const download=page.waitForEvent("download");
    await page.getByRole("button",{name:/Download test.bin/}).click();
    assert.deepEqual(await fs.readFile(await (await download).path()),Buffer.from([0,10,13,255]));
    assert.equal(await page.locator("#transport").getAttribute("href"),"/#dashboard");
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);
    await page.goto("http://localhost:8900/station-planner.html?radio=bench");
    await page.getByText("No pending assignment.").waitFor();
    await page.locator("#policy").selectOption("resume");
    page.once("dialog",dialog=>dialog.accept());
    await page.getByRole("button",{name:"Queue assignment"}).click();
    await page.getByText("Assignment queued.").waitFor();
    await page.locator("#clear").click();await page.getByText("Request cleared.").waitFor();
    await page.getByLabel("View",{exact:true}).selectOption("mail");
    await page.locator("#transport").selectOption("mail-p2p");await page.locator("#clock").fill("22:45");
    await page.locator("#peer").fill("K1XYZ");await page.locator("#zone").fill("America/Chicago");await page.locator("#enabled").check();
    page.once("dialog",dialog=>dialog.accept());
    await page.getByRole("button",{name:"Save mail schedule"}).click();
    await page.getByText("Mail schedule saved.").waitFor();
    await page.goto("http://localhost:8900/receivers.html");
    await page.getByLabel("View",{exact:true}).selectOption("recordings");
    await page.locator("#iq-input").setInputFiles({name:"air.cs16",mimeType:"application/octet-stream",buffer:Buffer.alloc(120000)});
    await page.getByRole("button",{name:"Upload recording"}).click();await page.getByText("Recording ready.").waitFor();
    assert.equal(iq.received,120000);
    await page.locator("#iq-center").fill("10000");await page.locator("#iq-channel").fill("10002");
    await page.getByRole("button",{name:"Decode recording"}).click();await page.getByText("1 decoded frames.").waitFor();
    assert.match(await page.locator("#iq-result").innerText(),/sample/);
    badList=true;
    await page.locator("#iq-refresh").click();
    await page.getByText(/Recording list unavailable/).waitFor();
    assert.equal(await page.locator("#iq-result").innerText(),"");
    assert(await page.locator("#iq-remove").isDisabled());
    badList=false;
    await page.locator("#iq-refresh").click();
    await page.locator("#iq-read").waitFor();
    assert.equal(await page.locator("#iq-files").inputValue(),"abcd");
    page.once("dialog",dialog=>dialog.accept());
    await page.getByRole("button",{name:"Delete selected recording"}).click();await page.waitForFunction(()=>document.querySelector("#iq-files").options.length===0);
    const overflowing=await page.locator("body *").evaluateAll(nodes=>nodes.filter(n=>n.getBoundingClientRect().right>innerWidth+1).map(n=>[n.tagName,n.id,Math.ceil(n.getBoundingClientRect().right)]));
    assert.deepEqual(overflowing,[],"Receiver controls overflow the phone viewport");
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);
    console.log("390px mobile browser verified fldigi, Winlink, radio handoff, timed mail and I/Q upload and decode controls.");
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
