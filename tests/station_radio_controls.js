// Exercise the same field codecs the signed-in radio desk uses, without hardware.
"use strict";
const assert = require("node:assert/strict");
global.window = {};
require("../station/web/ft891-controls.js");
require("../station/web/radio-controls.js");
const specs={};
for(const op of ["BP","FA","MT","GT","KM","DA"]) specs[op]={ReadBytes:0,WriteMin:0};
const {catalogue,encode,decode}=window.dxbFT891;
const entries=catalogue(specs,"USB");
const by=label=>entries.find(e=>e.label===label);
function roundtrip(label,selector,frame) {
  const e=by(label),values=decode(e,selector,frame);
  let i=0;
  const payload=e.fields.map(f=>typeof f==="string"?f:encode(f,values[i++])).join("");
  assert.equal(e.op+selector+payload+";",frame);
  return values;
}
assert.deepEqual(roundtrip("Manual notch frequency","01","BP01030;"),["300"]);
assert.deepEqual(roundtrip("VFO A frequency","","FA014074000;"),["14.074"]);
assert.deepEqual(roundtrip("Panel lighting","","DA01021500;"),["1","2","15","0"]);
assert.equal(roundtrip("Edit named memory channel","001","MT001014074000-001010C000001FT8;").at(-1),"FT8");
assert.deepEqual(roundtrip("CW memory 2 text","2","KM2CQ TEST;"),["CQ TEST"]);
assert.equal(encode(by("AGC response").fields[0],"6"),"4");
assert.throws(()=>decode(by("CW memory 2 text"),"2","KM3OTHER;"));
assert.throws(()=>encode(by("CW memory 2 text").fields[0],"CQ;"));
assert.deepEqual(catalogue({},"USB"),[]);
const {setting,choice}=window.dxbRadioControls;
const input=setting("menu/0809",{Name:"0809",Family:"menu",Label:"08-09 DATA IN SELECT"});
assert.equal(input.label,"Digital audio input");
assert.equal(choice("REAR"),"Rear DATA jack");
assert.equal(setting("level/RF",{Name:"RF",Family:"level",Min:0,Max:1}).scale,100);
assert.equal(setting("level/NB",{Name:"NB",Family:"level",Min:0,Max:10}).scale,1);
