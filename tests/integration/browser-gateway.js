/* Exercise the shipped settings page and its actual station CLI request shape. */
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {chromium} = require("playwright");

(async () => {
  const browser = await chromium.launch({executablePath: "/usr/bin/chromium", args: ["--no-sandbox"]});
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 844}});
    const detector = {busy_detect:true,busy_threshold_db:10,busy_hysteresis_db:3,
      busy_hang_ms:1500,busy_on_debounce_ms:300,busy_reseed_on_hop:false};
    let live = {state:"Stopped"}, owner = "wsjtz", posts = [];
    let profile = {revision: 0, ...detector, rx_filter_hz:0, callsign: "", grid: "", frequency: 0, mode: "USB", bandwidth: 500,
      probes:false, scan:false, calling:[], visit_interval:900, dwell:45, jitter:60, announcements:"off", timezone: "UTC", start: "", end: "", answer: false, beacon: false, interval: 900, posts: false, monitor: false, bulletin: ""};
    let saves = 0, partial = false;
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    const keyboardActions = [];
    let reading = {connected:true,answering:true,freq:10135000,mode:"PKTUSB",optimistic:{}};
    let ranges = [{Lo:100000,Hi:60000000}];
    await page.route("http://127.0.0.1:8092/**", async route => {
      const name = new URL(route.request().url()).pathname;
      if (name === "/api/cli/dxberry-gateway") {
        const {args, stdin} = route.request().postDataJSON();
        assert.deepEqual(args.slice(1), ["bench", "--json"]);
        let data;
        if (args[0] === "set") {
          const value = JSON.parse(stdin);
          assert.equal(value.revision, profile.revision);
          profile = {...value, revision: value.revision + 1}; data = profile; saves++;
        } else if (args[0] === "set-detector") {
          const patch = JSON.parse(stdin);
          assert.deepEqual(Object.keys(patch).sort(), [...Object.keys(detector),"rx_filter_hz","revision"].sort());
          assert.equal(patch.revision,profile.revision);
          profile = {...profile,...patch,revision:profile.revision+1}; data = profile;
        } else if (args[0] === "audio-check") {
          data = {ts:Date.now()/1000,dial:10135000,rms_dbfs:-24.1,peak_dbfs:-12,clipped:0,samples:16000,
            strongest_band_hz:1425,band_spread_db:3.2};
        } else if (args[0] === "keyboard") {
          const q = JSON.parse(stdin);
          assert.equal(q.visit,live.visit);
          assert.equal(q.session,live.keyboard.session);
          keyboardActions.push(q.action);
          if (["call","mail-p2p","mail-rms"].includes(q.action)) {
            assert.equal(q.peer,"K2ABC");
            live.state=q.action === "call" ? "Keyboard connected" : "Winlink connected"; live.peer=q.peer;
            live.stats={connected:true,direction:q.action === "call" ? "outbound chat" : "outbound mail"};
            Object.assign(live.keyboard,{active:true,session:"new",unavailable:"ARQ session"});
          } else if (q.action === "send") {
            assert.match(q.id,/^[0-9a-f]{32}$/);
            live.keyboard.lines.push(["tx",q.body]);
          } else if (q.action === "end") {
            live.state="Listening"; live.peer=null; live.stats={};
            Object.assign(live.keyboard,{active:false,session:"done",unavailable:null});
          } else { assert.fail(q.action); }
          live.updated=Date.now()/1000; data={ok:true};
        } else if (args[0] === "post") {
          assert.deepEqual(JSON.parse(stdin), {body:"Station news"});
          data = {id:1,call:profile.callsign}; posts.push({...data,ts:Date.now()/1000,body:"Station news"});
        } else if (args[0] === "export") {
          data = {schema_version:1,announcements:[{utc:"2026-12-05T20:00:00Z",call:"K2ABC",advertised_hz:10141000}],
            contacts:[{stats:{connected:true,host_bps:48}}],diagnostics:[]};
        } else {
          assert.equal(args[0], "get");
          data = partial ? {live,owner} : {profile, owner, live, history: [], heard: [], posts, detector_keys:Object.keys(detector), beacon_supported:false};
        }
        await route.fulfill({json: {exit: 0, stdout: JSON.stringify(data), stderr: ""}});
      } else if (name === "/api/radio/bench") {
        assert.equal(route.request().method(), "GET");
        await route.fulfill({json:{radio:{name:"bench"},caps:{FreqRanges:ranges},
          state:{updated_at:new Date().toISOString(),...reading}}});
      } else if (/^\/(app\.js|gateway\.(html|js|css)|desk-views\.js|operating-desk\.css|dxberry\.css|automation\.css)$/.test(name)) {
        const ext=name.split(".").pop();
        await route.fulfill({contentType: {html:"text/html",js:"application/javascript",css:"text/css"}[ext],
          body: await fs.readFile(path.join("station/web", name.slice(1)))});
      } else { await route.fulfill({status: 404}); }
    });
    await page.goto("http://127.0.0.1:8092/gateway.html?radio=bench");
    await page.waitForFunction(() => !document.querySelector("#controls").disabled);
    await page.waitForFunction(()=>document.querySelector("#desk-view").value==="setup");
    assert(await page.locator("#callsign").isVisible());
    assert.equal(await page.locator("#beacon").isDisabled(), true);
    assert.equal(await page.locator("#answer").isChecked(), false);
    await page.getByLabel("View",{exact:true}).selectOption("all");
    await page.locator("#callsign").fill("W1XYZ"); await page.locator("#grid").fill("FN31");
    const dial = page.locator("#frequency");
    await dial.fill("10135");
    await page.getByText(/Add a unit to 10135/).waitFor();
    await page.locator("button[type=submit]").click();
    assert.equal(saves, 0);
    await dial.fill("10135 Hz");
    await page.getByText(/outside this radio's reported tuning ranges/).waitFor();
    await page.locator("button[type=submit]").click();
    assert.equal(saves, 0);
    for (const entry of ["10.135", "10135 kHz", "10135000 Hz"]) {
      await dial.fill(entry);
      assert.match(await page.locator("#dial-preview").innerText(), /10\.135 MHz/);
      assert.equal(await dial.evaluate(el => el.checkValidity()), true);
    }
    await page.locator("#copy-dial").click();
    await page.getByText(/Dial and radio mode copied/).waitFor();
    assert.equal(await dial.inputValue(), "10.135 MHz");
    assert.equal(await page.locator("#mode").inputValue(), "PKTUSB");
    assert.equal(saves, 0);
    reading.optimistic.freq = true;
    await dial.fill("10.135001");
    await page.locator("#copy-dial").click();
    await page.getByText(/No confirmed dial reading/).waitFor();
    assert.equal(await dial.inputValue(), "10.135001");
    await dial.fill("10.135");
    assert.equal(await page.locator("#measure-audio").isDisabled(), true);
    await page.getByText("Receiver filter and detector timing",{exact:true}).click();
    await page.locator("#busy_detect").uncheck();
    assert.equal(await page.locator("#busy_threshold_db").isDisabled(), true);
    await page.locator("#answer").check();
    assert.equal(await page.locator("#busy_detect").isChecked(), true);
    assert.equal(await page.locator("#busy_detect").isDisabled(), true);
    await page.locator("#busy_threshold_db").fill("14"); await page.locator("#rx_filter_hz").fill("2800");
    assert.equal(await page.locator("#beacon").isDisabled(), true);
    await page.locator("#scan").check(); await page.locator("#calling").fill("10140, 10141 kHz");
    await page.locator("button[type=submit]").click();
    await page.getByText(/Add a unit to 10140/).waitFor();
    assert.equal(saves, 0);
    await page.locator("#calling").fill("10.140, 10141 kHz");
    await page.locator("#visit_interval").fill("180"); await page.locator("#jitter").fill("7");
    await page.locator("button[type=submit]").click();
    await page.getByText("Settings saved.").waitFor();
    assert.equal(saves, 1); assert.equal(profile.frequency, 10135000);
    assert.deepEqual(profile.calling,[10140000,10141000]); assert.equal(profile.jitter,7);
    assert.equal(profile.announcements,"off"); assert.equal(profile.probes,false);
    assert.equal(profile.answer, true); assert.equal(profile.beacon, false);
    assert.equal(profile.busy_threshold_db,14); assert.equal(profile.rx_filter_hz,2800);
    owner = "mercurygw";
    live = {state:"Listening",visit:"one",dial:10135000,keyed:false,pending:false,busy:true,updated:Date.now()/1000,
      rx_filter_hz:2800,detector:{...detector,busy_threshold_db:14},detector_edge:{ts:Date.now()/1000,verdict:"BUSY",
      floor_db:-48.6,peak_db:-33,peak_hz:1512,excess_db:15.6,quiet_db:-51,quiet_hz:420,bands_over:2,bands:16}};
    await page.reload(); await page.waitForFunction(() => !document.querySelector("#controls").disabled);
    assert.equal(await dial.inputValue(), "10.135 MHz");
    assert.equal(await page.locator("#calling").inputValue(), "10.14 MHz, 10.141 MHz");
    assert.equal(await page.locator("#answer").isChecked(), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.equal(await page.locator("#channel-state").innerText(),"Busy");
    await page.getByText("Modem transitions and audio checks",{exact:true}).click();
    assert.ok((await page.locator("#detector-reading").innerText()).includes("-48.6 dB"));
    assert.ok((await page.locator("#filter-reading").innerText()).includes("2,800 Hz"));
    await page.locator("#measure-audio").click(); await page.getByText(/RMS -24.1 dBFS/).waitFor();
    await page.getByText("Receiver filter and detector timing",{exact:true}).click();
    await page.locator("#detector-reset").click(); assert.equal(saves,1);
    assert.equal(await page.locator("#busy_threshold_db").inputValue(),"10");
    assert.equal(await page.locator("#rx_filter_hz").inputValue(),"2800");
    await page.locator("#post-body").fill("Station news"); await page.locator("#publish-post").click();
    await page.getByText("Posted message 1 as W1XYZ.").waitFor();
    await page.locator("#posts-list").getByText("Station news").waitFor();
    for (const format of ["csv","json"]) {
      const download = page.waitForEvent("download");
      await page.locator("#"+format).click();
      const file = await download;
      const content = await fs.readFile(await file.path(),"utf8");
      assert.ok(file.suggestedFilename().endsWith("."+format));
      if (format==="json") assert.equal(JSON.parse(content).contacts[0].stats.host_bps,48);
      else { assert.ok(content.includes('"stats_host_bps"')); assert.ok(content.includes('"K2ABC"')); }
    }
    live.busy = null; live.detector_edge = null; live.updated = Date.now()/1000;
    live.meter = {ts:live.updated,floor_db:-60,peak_db:-56.8,peak_hz:1425,excess_db:3.2,history:[[Math.floor(live.updated),3.2]]};
    await page.reload(); await page.locator("#channel-state").filter({hasText:"Below busy threshold"}).waitFor();
    assert.equal(await page.locator("#meter-value").innerText(),"3.2");
    assert.match(await page.locator("#meter-margin").innerText(),/10.8 dB below/);
    await dial.fill("bad dial");
    await page.locator("#threshold-down").click();
    assert.match(await page.locator("#threshold-preview").innerText(),/9.8 dB below/);
    await page.locator("#apply-detector").click(); await page.getByText(/Saved · 13 dB/).waitFor();
    assert.equal(profile.busy_threshold_db,13); assert.equal(profile.frequency,10135000);
    assert.equal(await dial.inputValue(),"bad dial");
    live.updated = Date.now()/1000; live.meter.ts = live.updated-15;
    await page.reload(); await page.getByText("No fresh receive spectrum from Mercury.").waitFor();
    assert.equal(await page.locator("#meter-value").innerText(),"—");
    // Reload an older out-of-range profile without rescaling it. A station
    // without Hamlib ranges can still explicitly configure LF or microwave dials.
    profile.frequency = 10135; ranges = [];
    await page.reload(); await page.waitForFunction(() => !document.querySelector("#controls").disabled);
    assert.equal(await dial.inputValue(), "0.010135 MHz");
    await dial.fill("1296.123456 MHz"); await page.locator("button[type=submit]").click();
    await page.getByText("Settings saved.").waitFor();
    assert.equal(profile.frequency, 1296123456);
    live={state:"Listening",dial:10135000,visit:"host1",updated:Date.now()/1000,busy:false,keyed:false,pending:false,
      keyboard:{active:false,session:"",lines:[],unavailable:null},detector};
    await page.reload();
    await page.locator("#keyboard-peer").fill("k2abc");
    page.once("dialog", dialog=>dialog.accept());
    await page.locator("#keyboard-call").click();
    await page.locator("#keyboard-end").waitFor();
    await page.locator("#keyboard-body").fill("Hello from the bench");
    await page.locator("#keyboard-send").click();
    await page.locator("#keyboard-log").getByText("Hello from the bench",{exact:false}).waitFor();
    await page.reload();
    await page.locator("#keyboard-end").click();
    await page.waitForFunction(()=>document.querySelector("#keyboard-end").hidden);
    await page.locator("#keyboard-peer").fill("K2ABC");
    page.once("dialog", dialog=>dialog.accept());
    await page.locator("#keyboard-mail-p2p").click();
    await page.waitForFunction(()=>!document.querySelector("#keyboard-end").hidden);
    await page.locator("#keyboard-body").fill("private");
    assert.equal(await page.locator("#keyboard-send").isDisabled(),true);
    await page.locator("#keyboard-end").click();
    await page.waitForFunction(()=>document.querySelector("#keyboard-end").hidden);
    assert.deepEqual(keyboardActions,["call","send","end","mail-p2p","end"]);
    const poll=()=>page.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
    // A modem can report DISCONNECTED while the last audio frame is still keyed.
    Object.assign(live, {keyed:true, can_announce:true, updated:Date.now()/1000});
    await poll();
    await page.locator("#gateway-tx").waitFor();
    assert.equal(await page.locator("#state").innerText(), "Transmitting");
    assert.equal(await page.locator("#keyboard-status").innerText(), "Transmitting");
    assert(await page.locator("#keyboard-call").isDisabled());
    assert(await page.locator("#announce").isDisabled());
    assert(await page.locator("#measure-audio").isDisabled());
    live.keyed=false;
    await poll();
    await page.waitForFunction(()=>!document.querySelector("#announce").disabled);
    assert(await page.locator("#gateway-tx").isHidden());
    assert.equal(await page.locator("#state").innerText(), "Listening");
    partial=true;
    await poll();
    await page.locator("#report-error").waitFor();
    assert(await page.locator("#announce").isDisabled());
    assert(await page.locator("#keyboard-call").isDisabled());
    partial=false;
    live.updated=Date.now()/1000;
    await poll();
    await page.locator("#report-error").waitFor({state:"hidden"});
    assert.deepEqual(errors,[]);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
    console.log("Gateway settings and assignment status verified in a mobile viewport.");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode=1; });
