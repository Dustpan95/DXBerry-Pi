// Yaesu FT-891, CAT operation reference 1909-C. Fields carry the operator's units.
// A literal occupies space on the wire but never becomes an input on the desk.
"use strict";
(() => {
  const options = (label, map) => ({label, options:Object.entries(map)});
  const list = (label, names, width=1, start=0) => options(label, Object.fromEntries(names.map((v,i)=>[String(start+i).padStart(width,"0"),v])));
  const toggle = (label="Setting",width=1) => list(label, ["Off","On"],width);
  const number = (label,width,min,max,unit="",step=1,factor=1,offset=0) =>
    ({label,width,min,max,unit,step,factor,offset});
  const text = (label,width,optional=false) => ({label,width,text:true,optional});
  const modes = {1:"LSB",2:"USB",3:"CW",4:"FM",5:"AM",6:"RTTY lower sideband",7:"Reverse CW",
    8:"Data lower sideband",9:"RTTY upper sideband",B:"Narrow FM",C:"Data upper sideband",D:"Narrow AM"};
  const memory = {};
  for (let i=1;i<=99;i++) memory[String(i).padStart(3,"0")]="Channel "+i;
  for (let i=1;i<=9;i++) for (const [k,label] of [["L","lower"],["U","upper"]]) memory["P"+i+k]="Scan range "+i+" "+label+" limit";
  const shift = list("Repeater shift",["Simplex","Positive offset","Negative offset"]);
  const tone = list("Tone squelch",["Off","Transmit and receive tone","Transmit tone only"]);
  const frequency = number("Frequency",9,0.03,56,"MHz",0.000001,0.000001);
  const offset = number("Clarifier offset",5,-9999,9999,"Hz");
  offset.signed = true;
  const channel = options("Memory channel",memory);
  const memoryFields = [frequency,offset,toggle("Clarifier"),"0",options("Mode",modes),"0",tone,"00",shift];
  const channelStatus = options("Tuning source",{0:"VFO",1:"Memory",2:"Memory tune",3:"Quick memory",4:"Quick memory tune",5:"Programmable scan",6:"Home"});
  const statusFields = [text("Channel",3),frequency,offset,toggle("Clarifier"),"0",options("Mode",modes),channelStatus,tone,"00",shift];
  const meterNames=["Compression","Automatic level control","Output power","Standing wave ratio","Final amplifier current"];
  const voiceSlots = ["Stopped",...Array.from({length:5},(_,i)=>"Voice memory "+(i+1))];
  const tones="67.0 69.3 71.9 74.4 77.0 79.7 82.5 85.4 88.5 91.5 94.8 97.4 100.0 103.5 107.2 110.9 114.8 118.8 123.0 127.3 131.8 136.5 141.3 146.2 151.4 156.7 159.8 162.2 165.5 167.9 171.3 173.8 177.3 179.9 183.5 186.2 189.9 192.8 196.6 199.5 203.5 206.5 210.7 218.1 225.7 229.1 233.6 241.8 250.3 254.1";
  const codes="023 025 026 031 032 036 043 047 051 053 054 065 071 072 073 074 114 115 116 122 125 131 132 134 143 145 152 155 156 162 165 172 174 205 212 223 225 226 243 244 245 246 251 252 255 261 263 265 266 271 274 306 311 315 325 331 332 343 346 351 356 364 365 371 411 412 413 423 431 432 445 446 452 454 455 462 464 465 466 503 506 516 523 526 532 546 565 606 612 624 627 631 632 654 662 664 703 712 723 731 732 734 743 754";
  function catalogue(commands, mode) {
    const result=[];
    let group="Tuning";
    function add(op,label,selector,...fields) {
      const spec=commands[op];
      if (!spec) return;
      const read=spec.ReadBytes>=0, write=spec.WriteMin>=0 && !spec.Route;
      const entry={id:"native/"+op+"/"+result.length,label,group,op,selector,fields,read,write,search:spec.Label};
      result.push(entry);
      return entry;
    }
    add("FA","VFO A frequency","",frequency); add("FB","VFO B frequency","",frequency);
    add("AB","Copy VFO A to VFO B",""); add("BA","Copy VFO B to VFO A",""); add("SV","Swap VFO A and B","");
    add("IF","VFO A operating status","",...statusFields); add("OI","VFO B operating status","",...statusFields);
    add("VM","Switch between VFO and memory",""); add("FS","Fast tuning","",toggle());
    add("BD","Previous band","0"); add("BU","Next band","0"); add("DN","Tune down one step",""); add("UP","Tune up one step","");
    add("BS","Select band","",options("Band",{"00":"160 m","01":"80 m","03":"40 m","04":"30 m","05":"20 m","06":"17 m","07":"15 m","08":"12 m","09":"10 m","10":"6 m","11":"General coverage","12":"Medium wave"}));
    add("MD","Operating mode","0",options("Mode",modes)); add("LK","Tuning dial lock","",toggle());
    add("CF","Clarifier","0",toggle(),"0"); add("RC","Clear clarifier offset","");
    for (const [op,dir] of [["RD","down"],["RU","up"]]) add(op,"Move clarifier "+dir,"",number("Offset change",4,0,9999,"Hz"));
    add("SC","Frequency scanning","",list("Direction",["Stopped","Scan up","Scan down"]));
    add("ST","Split operation","",list("Split",["Off","On","On, transmit 5 kHz higher"]));
    add("QS","Activate quick split",""); add("TS","Listen on transmit frequency","",toggle());
    add("ZI","Zero-beat CW signal","");
    group="Receiver";
    for(const [op,label,prefix] of [["BC","Automatic notch filter","0"],["NB","Noise blanker","0"],["NR","Noise reduction","0"],
      ["RA","RF attenuator switch","0"],["NA","Narrow filter","0"],["PA","RF preamplifier switch","0"]]) add(op,label,prefix,toggle());
    add("BP","Manual notch filter","00",toggle("Filter",3));
    add("BP","Manual notch frequency","01",number("Frequency",3,10,3200,"Hz",10,10));
    add("CO","Contour filter","00",toggle("Filter",4));
    add("CO","Contour frequency","01",number("Frequency",4,10,3200,"Hz"));
    add("CO","Audio peak filter","02",toggle("Filter",4));
    add("CO","Audio peak filter offset","03",number("Offset",4,-250,250,"Hz",10,10,-250));
    const agc=list("Response",["Off","Fast","Medium","Slow","Automatic","Automatic (medium)","Automatic (slow)"]);
    agc.writeValues={"5":"4","6":"4"};
    agc.readOnly=["5","6"];
    add("GT","AGC response","0",agc);
    const ifShift=number("Shift",5,-1200,1200,"Hz",20); ifShift.signed=true;
    add("IS","IF passband shift","0",toggle("Filter"),ifShift);
    const ssb=["USB","LSB"].includes(mode);
    const widths=ssb ? [200,400,600,850,1100,1350,1500,1650,1800,1950,2100,2200,2300,2400,2500,2600,2700,2800,2900,3000,3200] :
      [50,100,150,200,250,300,350,400,450,500,800,1200,1400,1700,2000,2400,3000];
    if (ssb || /^(CW|RTTY|PKT)/.test(mode)) add("SH","Receiver filter bandwidth","0",toggle("Width adjustment"),
      list("Bandwidth",["Mode default",...widths.map(w=>w+" Hz")],2));
    for(const [op,label,max,width] of [["AG","Speaker volume",255,3],["RG","Receiver RF gain",30,3],
      ["NL","Noise blanker strength",10,3],["RL","Noise reduction strength",15,2],["SQ","Squelch threshold",100,3]]) {
      add(op,label,"0",number("Level",width,op==="RL"?1:0,max));
    }
    add("BY","Receiver busy indication","",list("Receiver",["Idle","Receiving a signal"]),"0");
    group="FM and repeaters";
    add("OS","FM repeater shift","0",shift);
    add("CT","Repeater squelch mode","0",list("Mode",["Off","Transmit and receive tone","Transmit tone only","Digital coded squelch"]));
    add("CN","Repeater tone","00",list("Tone",tones.split(" ").map(t=>t+" Hz"),3));
    add("CN","Repeater digital squelch code","01",list("DCS code",codes.split(" "),3));
    group="CW keyer";
    add("CS","CW spotting tone","",toggle()); add("BI","CW break-in","",toggle()); add("KR","Electronic keyer","",toggle());
    add("KP","CW sidetone pitch","",number("Pitch",2,300,1050,"Hz",10,10,300));
    add("KS","CW sending speed","",number("Speed",3,4,60,"WPM"));
    add("SD","Semi break-in delay","",number("Delay",4,30,3000,"ms"));
    for(let i=1;i<=5;i++) add("KM","CW memory "+i+" text",String(i),text("Message",50));
    group="Transmitter";
    for(const [op,label] of [["MG","Microphone gain"],["VG","Voice-operated transmit gain"],["PC","Transmit power"],["PL","Speech processor level"]])
      add(op,label,"",number(op==="PC"?"Power":"Level",3,op==="PC"?5:0,100,op==="PC"?"W":"%"));
    add("VD","Voice-operated transmit delay","",number("Delay",4,30,3000,"ms",10));
    add("VX","Voice-operated transmit","",toggle());
    add("PR","Speech processor","0",toggle()); add("PR","Parametric microphone equalizer","1",toggle());
    add("ML","Transmit audio monitor","0",toggle("Monitor",3)); add("ML","Transmit monitor volume","1",number("Volume",3,0,100,"%"));
    add("MX","Manual transmit indicator","",toggle("Manual transmit"));
    add("TX","Transmit status","",list("Radio",["Receiving","Transmitting under computer control","Transmitting from the radio"]));
    add("AC","Antenna tuner status","","00",list("Tuner",["Off","On","Tuning"]));
    add("PS","Radio power status","",toggle("Power"));
    group="Memories";
    add("QI","Store quick memory",""); add("QR","Recall quick memory","");
    add("MA","Recall current memory into VFO A",""); add("AM","Store VFO A in current memory","");
    add("CH","Step through memory channels","",list("Direction",["Next channel","Previous channel"]));
    add("MC","Selected memory channel","",channel);
    add("MR","Read memory channel",options("Memory channel",{...memory,...Object.fromEntries(Array.from({length:10},(_,i)=>[501+i,"5 MHz preset "+(i+1)])),EMG:"Emergency channel"}),...statusFields.slice(1));
    add("MT","Edit named memory channel",channel,...memoryFields,toggle("Show channel name"),text("Channel name",12,true));
    add("MW","Store memory channel",channel,...memoryFields);
    add("LM","Voice memory recording","0",list("Recorder",voiceSlots)); add("PB","Voice memory playback status","0",list("Playback",voiceSlots));
    group="Meters and display";
    add("MS","Front panel transmit meter","",list("Meter",meterNames));
    const meters=["Front panel","Signal strength","Front panel alternate","Compression","Automatic level control","Output power","Standing wave ratio","Final amplifier current"];
    meters.forEach((m,i)=>add("RM",m+" meter position",String(i),number("Meter scale",3,0,255)));
    add("SM","Receiver signal meter","0",number("Meter scale",3,0,255));
    for(const [key,label] of Object.entries({0:"High SWR warning",3:"Voice recording indicator",4:"Voice playback indicator",A:"Transmit light",B:"Receive light"}))
      add("RI",label,key,toggle("Indicator"));
    add("DA","Panel lighting","",number("LCD contrast",2,1,15),number("Button backlight",2,1,15),
      number("LCD brightness",2,0,15),number("Transmit and busy indicator brightness",2,0,15));
    add("ID","Radio identification","",options("Radio",{"0650":"Yaesu FT-891"}));
    add("AI","Automatic radio status messages","",toggle());
    add("RS","Front panel screen","",list("Screen",["Operating display","Setup menu"]));
    add("UL","Frequency synthesizer lock","",list("Synthesizer",["Locked","Unlocked"]));
    group="Front panel";
    const knob=options("Knob",{0:"Main tuning dial",8:"Multifunction knob"});
    for (const [op,label] of [["ED","Turn panel knob left"],["EU","Turn panel knob right"],["EK","Press panel Enter"]]) {
      const item=add(op,label,"",...(op==="EK"?[]:[knob,number("Steps",2,1,99)]));
      if(item) { item.write=true; item.panel=true; }
    }
    if(commands.EX) result.push({id:"maintenance/reset",group:"Maintenance",label:"Reset radio settings",
      search:"factory erase memory 17-01",op:"reset",panel:true,read:false,write:true,selector:"",
      fields:[options("Erase and reset",{0:"All radio memories and settings",1:"Stored memories",2:"Function and menu settings"})]});
    return result;
  }

  function encode(field,value) {
    if(typeof field==="string") return field;
    if(field.options) {
      if(!field.options.some(([v])=>v===value)) throw Error("Choose "+field.label.toLowerCase()+".");
      return field.writeValues?.[value] || value;
    }
    if(field.text) {
      if(value.length>field.width || (!value && !field.optional) || /[^A-Za-z0-9 ./,?!:_@+-]/.test(value))
        throw Error("Check the length and characters in "+field.label.toLowerCase()+".");
      return value;
    }
    const n=Number(value), ticks=(n-field.min)/field.step;
    if(value==="" || !Number.isFinite(n) || n<field.min || n>field.max || Math.abs(ticks-Math.round(ticks))>0.00001)
      throw Error("Enter a valid "+field.label.toLowerCase()+".");
    const raw=Math.round((n-field.offset)/field.factor);
    return (field.signed?(raw<0?"-":"+"):"")+String(Math.abs(raw)).padStart(field.width-(field.signed?1:0),"0");
  }
  function decode(entry,selector,frame) {
    const prefix=entry.op+selector;
    if(!frame.startsWith(prefix) || !frame.endsWith(";")) throw Error("The radio returned an unexpected reading.");
    let data=frame.slice(prefix.length,-1);
    const values=[];
    for(const f of entry.fields) {
      const width=typeof f==="string"?f.length:f.options?f.options[0][0].length:f.width;
      const raw=data.slice(0,width);
      data=data.slice(width);
      if(typeof f==="string") {
        if(raw!==f) throw Error("The radio returned an unfamiliar setting.");
      } else if(f.options) {
        if(!f.options.some(([v])=>v===raw)) throw Error("The radio reported a choice unavailable in this mode.");
        values.push(raw);
      } else if(f.text) values.push(raw.trimEnd());
      else {
        if(raw.length!==width || !/^[+-]?\d+$/.test(raw)) throw Error("The radio returned an incomplete reading.");
        values.push(String(Number((Number(raw)*f.factor+f.offset).toFixed(8))));
      }
    }
    if(data) throw Error("The radio returned an unexpected reading.");
    return values;
  }
  window.dxbFT891={catalogue,encode,decode};
})();
