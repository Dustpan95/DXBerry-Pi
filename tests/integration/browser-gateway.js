/* Exercise the shipped settings page and its actual station CLI request shape. */
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {chromium} = require("playwright");

(async () => {
  const browser = await chromium.launch({executablePath: "/usr/bin/chromium", args: ["--no-sandbox"]});
  try {
    const page = await browser.newPage({viewport: {width: 390, height: 844}});
    let profile = {revision: 0, callsign: "", grid: "", frequency: 0, mode: "USB", bandwidth: 500,
      probes:false, scan:false, calling:[], visit_interval:900, dwell:45, jitter:60, announcements:"off", timezone: "UTC", start: "", end: "", answer: false, beacon: false, interval: 900, posts: false, monitor: false, bulletin: ""};
    let saves = 0;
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
        } else {
          assert.equal(args[0], "get");
          data = {profile, owner: "wsjtz", live: {state: "Stopped"}, history: [], heard: [], posts: [], beacon_supported: false};
        }
        await route.fulfill({json: {exit: 0, stdout: JSON.stringify(data), stderr: ""}});
      } else if (/^\/(app\.js|gateway\.(html|js|css)|dxberry\.css|automation\.css)$/.test(name)) {
        const ext=name.split(".").pop();
        await route.fulfill({contentType: {html:"text/html",js:"application/javascript",css:"text/css"}[ext],
          body: await fs.readFile(path.join("station/web", name.slice(1)))});
      } else { await route.fulfill({status: 404}); }
    });
    await page.goto("http://127.0.0.1:8092/gateway.html?radio=bench");
    await page.waitForFunction(() => !document.querySelector("#controls").disabled);
    assert.equal(await page.locator("#beacon").isDisabled(), true);
    assert.equal(await page.locator("#answer").isChecked(), false);
    await page.locator("#callsign").fill("W1XYZ"); await page.locator("#grid").fill("FN31");
    await page.locator("#frequency").fill("10135000"); await page.locator("#answer").check();
    assert.equal(await page.locator("#beacon").isDisabled(), true);
    await page.locator("button[type=submit]").click();
    await page.getByText("Settings saved.").waitFor();
    assert.equal(saves, 1); assert.equal(profile.frequency, 10135000);
    assert.equal(profile.answer, true); assert.equal(profile.beacon, false);
    await page.reload(); await page.waitForFunction(() => !document.querySelector("#controls").disabled);
    assert.equal(await page.locator("#frequency").inputValue(), "10135000");
    assert.equal(await page.locator("#answer").isChecked(), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    console.log("Gateway settings and assignment status verified in a mobile viewport.");
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode=1; });
