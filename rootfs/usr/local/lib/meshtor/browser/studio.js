"use strict";
// Only the bundled plates and typefaces are rendered. A pasted code is six
// indices and a contrast-checked RGB value, never CSS, a URL or artwork.
const press = (() => {
  const {inks, scenes, stamps:defaults} = __PRINT_CATALOG__;
  let stamps = defaults;
  const el = id => document.getElementById(id);
  const print = el("studio"), target = el("destinationLook");
  const fields = ["paper","scene","face","leading","letter","layout"];
  const faces = ["'DejaVu Serif', Georgia, serif","'DejaVu Sans', sans-serif","'DejaVu Sans Mono', monospace"];
  const variables = ["bg","panel","raised","line","ink","mut","accent","secondary","caution","danger"];
  const titles = ["Breakwater","Last train","Glasshouse","Type only"];
  const presets = ["000110","112001","220210"];
  const destinations = {web:"All Internets",chat:"Chat",mail:"Mail",tools:"Games & Tools",set:"All four together"};
  let gen, version, revision, source, previous, pressed = false, drawn = null, sheet, edited;
  const ready = () => !pressed && gen === state.generation;
  const say = message => el("pressStatus").textContent = message;
  function success(message) {
    warn(message);
    el("notice").setAttribute("data-success","");
    setTimeout(() => {
      if (el("notice").hasAttribute("data-success") && el("notice").textContent === message) warn("");
    },6500);
  }
  const number = id => Number(el(id).value);
  const encode = () => "print1-" + fields.map(id => el(id).value).join("") + "-" + el("ink").value.toLowerCase().replace(/^#/,"");
  const choose = (field, choices) => choices.forEach((label,i) => el(field).add(new Option(label,i)));
  choose("paper", inks.map(p => p[0]));
  choose("scene", titles);
  choose("face", ["Book","Sans","Mono"]);
  choose("letter", ["Small","Regular","Large"]);
  choose("leading", ["Close","Regular","Open"]);
  choose("layout", ["Columns","Reading list"]);

  function light(rgb) {
    return [.2126,.7152,.0722].reduce((sum,weight,i) => {
      const c = parseInt(rgb.slice(2*i+1,2*i+3),16) / 255;
      return sum + weight * (c <= .04045 ? c/12.92 : ((c+.055)/1.055)**2.4);
    }, 0);
  }
  function decode(code) {
    if (typeof code !== "string" || code.length !== 20 ||
        !/^print1-[0-5][0-3][0-2][0-2][0-2][01]-[a-f0-9]{6}$/.test(code)) return null;
    const indices = [...code.slice(7,13)].map(Number);
    const colors = inks[indices[0]].slice(1);
    const accent = "#" + code.slice(-6), l = light(accent);
    if (colors.slice(0,3).some(bg => (Math.max(l,light(bg))+.05)/(Math.min(l,light(bg))+.05) < 4.5)) return null;
    colors[6] = accent;
    return {indices,colors};
  }
  function art(img, look) {
    const plate = look && scenes[look.indices[1]];
    img.hidden = !plate;
    if (!plate) return img.removeAttribute("src");
    const c = look.colors;
    const svg = plate.replaceAll("#fffffe",c[1]).replaceAll("#111111",c[4]).replaceAll("#bf462b",c[6]);
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }
  function paint(node, look, large=false) {
    node.toggleAttribute("data-print",!!look);
    for (const [index,prop] of variables.entries()) node.style.setProperty("--"+prop,look?.colors[index] || "");
    const parts = look?.indices;
    node.style.setProperty("--page",look?.colors[6] || "");
    node.style.setProperty("--heading",look ? faces[parts[2]] : "");
    node.style.setProperty("--letter",look ? [13,15,18][large ? 2 : parts[4]]+"px" : "");
    node.style.setProperty("--gap",look ? [7,14,20][parts[3]]+"px" : "");
    node.toggleAttribute("data-rows",!!parts?.[5]);
  }
  function hostCode(s) {
    const page = s.active !== "global" && s.doc?.pages["style.mesh"];
    return page?.label === "Internet style" && decode(page.body) ? page.body : "";
  }
  function pin(s) {
    return s.studio.collect && stamps[s.studio.pin]?.[2] || "";
  }
  function awards(dest, code, original) {
    if (!decode(code)) return [];
    const [, , , i, value] = stamps[dest] || [];
    const won = stamps[dest] && (i === null || Number(code[7+i]) === value) ? [dest] : [];
    if (stamps.remix && original && original !== code && decode(original)) won.push("remix");
    return won;
  }
  function render(s, device) {
    stamps = s.stamps ?? defaults;
    el("albumTab").hidden = !Object.keys(stamps).length;
    const host = hostCode(s);
    el("hostPrint").hidden = !host || device || s.owner;
    const code = s.access?.[1] ? "" : s.localLook || s.studio.looks.web;
    const mark = code ? pin(s) : "";
    const key = [code,device,mark,s.access?.[0],JSON.stringify(s.loom)].join("/");
    if (drawn !== key) {
      drawn = key;
      const look = decode(code);
      paint(document.body,look,s.access?.[0]);
      const base = !look && s.loom;
      document.body.style.fontFamily = base ? '"'+base.face+'",sans-serif' : "";
      document.body.style.fontSize = base ? base.pixels+"px" : "";
      if (base) {
        variables.forEach((prop,i) => document.body.style.setProperty("--"+prop,base.colors[i]));
        document.body.style.setProperty("--heading",'"'+base.face+'",sans-serif');
        document.body.style.colorScheme = light(base.colors[0]) > .5 ? "light" : "dark";
      } else document.body.style.colorScheme = "";
      art(el("frontPrint"),!device && look);
      el("openStudio").textContent = mark ? mark+"  Studio" : "Studio";
    }
  }

  function preview() {
    const code = encode(), look = decode(code);
    const destination = target.value, web = ["web","local","set"].includes(destination);
    const local = destination === "local";
    el("arrange").hidden = !web;
    el("saveLook").disabled = pressed || !look;
    el("sharePrint").disabled = pressed || !look;
    el("showPostcard").disabled = el("copyPrint").disabled = !look;
    el("savedPrint").hidden = sheet !== "design" || !edited;
    el("restoreLook").textContent = local ? "Use default" : "Use original";
    el("exportCode").value = look ? code : "";
    el("ink").setAttribute("aria-invalid",String(!look));
    if (!look) {
      say("Use six hex digits and more contrast. Changing paper restores its original ink.");
      return;
    }
    el("mix").value = "#"+code.slice(-6);
    paint(el("proof"),look,state.access?.[0]);
    art(el("proofArt"),look);
    el("proofPin").textContent = pin(state);
    const [kind,heading,body,items] = {
      chat:["Chat","Garden club","Mika  ·  16:10\nI’ve got a crate of pears. Who wants some?","You  ·  16:12|Save me two for the train."],
      mail:["Mail","Meet at the pier","From  ·  Rowan\nI’ll be by the red boat at six. Bring the little radio.","Inbox|Reply"],
      tools:["Games & Tools","Games","Pick up a game where you left off.","Orbit|Tools"]
    }[destination] || [local ? "Your Internet" : "Internets",local ? state.doc?.title || state.title : "Saturday club",
      local ? state.doc?.intro || "Front page" : "We trade records, walk the coast and put out a little paper.","Field notes|The record shelf"];
    el("proofKind").textContent = kind;
    el("proofTitle").textContent = heading;
    el("proofText").textContent = body;
    el("proofList").replaceChildren(...items.split("|").map(item => tag("span",item)));
    el("proofList").classList.toggle("stack",destination === "chat" || (web && !!look.indices[5]));
    el("pressName").textContent = titles[number("scene")]+"  /  "+inks[number("paper")][0];
    for (const [i,b] of [...el("printSets").children].entries())
      b.setAttribute("aria-pressed",String(code === preset(i)));
    el("pressScope").textContent = (state.access?.[1] ? "High contrast is on. Prints will stay hidden. " : "") +
      (local ? (state.saved ? "Saved with this Internet on this device." : "For this Internet until the session ends.")+" Visitors keep their own settings." :
      destination === "web" ? "Applies here and to Internets without their own print." :
      destination === "set" ? "Replaces all four personal looks. Individual Internet overrides stay in place. Reopen native apps to see changes." :
      destination === "mail" ? "Return to Mail to see changes. Your mail and drafts stay plain text." :
      "Reopen "+destinations[destination]+" to see changes. "+(destination === "tools" ? "Games keep their own playfields." :
      "Only you see your print. Chat messages stay plain text."));
    if (state.studio.collect && sheet === "design") {
      const next = awards(destination,code,source).filter(id => !state.studio.earned.includes(id));
      if (next.length) say("Earn on apply · "+next.map(id => stamps[id][0]).join(", "));
    }
  }
  function load(code) {
    const look = decode(code);
    if (!look) return false;
    fields.forEach((id,i) => el(id).value = look.indices[i]);
    el("ink").value = look.colors[6];
    preview();
    return true;
  }
  function preset(i) {
    return "print1-" + presets[i] + "-" + inks[i][7].slice(1);
  }
  presets.forEach((_,i) => {
    const b = document.createElement("button");
    b.textContent = titles[i];
    b.onclick = () => { edited = true; say(""); load(preset(i)); };
    el("printSets").append(b);
  });
  for (const id of [...fields,"ink","mix"]) {
    el(id).oninput = () => {
      edited = true;
      if (id === "mix") el("ink").value = el("mix").value;
      if (id === "paper") el("ink").value = inks[number("paper")][7];
      say("");
      preview();
    };
  }
  el("shuffle").onclick = () => {
    const pick = n => Math.floor(Math.random()*n);
    edited = true;
    for (const id of fields) el(id).selectedIndex = pick(el(id).length);
    el("ink").value = inks[number("paper")][7];
    say("");
    preview();
  };
  function switchTarget() {
    edited = false;
    source = "";
    const looks = state.studio.looks;
    const current = target.value === "local" ? state.localLook : looks[target.value];
    const fallback = target.value === "local" || target.value === "set" ? looks.web : "";
    say("");
    load(current || fallback || preset(0));
  }
  target.onchange = () => {
    if (!edited) return switchTarget();
    say("Keeping your draft. Reload saved to see the existing design.");
    preview();
  };
  el("savedPrint").onclick = switchTarget;

  function album() {
    const data = state.studio;
    el("bookCount").textContent = "Stamp book  ·  "+data.earned.length+" / "+Object.keys(stamps).length;
    el("collect").checked = data.collect;
    el("clearAlbum").hidden = !data.earned.length;
    el("albumList").replaceChildren();
    for (const [id,[name,task,mark]] of Object.entries(stamps)) {
      const earned = data.earned.includes(id), wearing = data.pin === id;
      const b = tag("button");
      b.disabled = !data.collect;
      b.setAttribute("aria-pressed",String(wearing && data.collect));
      b.className = earned ? "earned" : "";
      const label = tag("span");
      label.append(tag("strong",name),tag("small",!earned ? task : !data.collect ? "Collected" : wearing ? "Unpin" : "Pin to prints"));
      b.append(tag("b",mark),label);
      b.onclick = () => {
        if (earned) return saveAlbum({target:"album",pin:wearing ? "" : id,collect:true});
        if (id !== "remix") {
          target.value = id;
          if (edited) preview();
          else switchTarget();
        }
        show(id === "remix" ? "exchange" : "design");
        say(name+" · "+task);
      };
      el("albumList").append(b);
    }
  }
  function show(id) {
    sheet = id;
    workshop.leave();
    for (const tab of ["design","album","exchange"]) {
      el(tab+"Sheet").hidden = id !== tab;
      el(tab+"Tab").setAttribute("aria-pressed",String(id === tab));
    }
    el("saveLook").hidden = el("restoreLook").hidden = id !== "design";
    el("savedPrint").hidden = id !== "design" || !edited;
    el("shuffle").hidden = id !== "design";
    if (id === "album") album();
    el("plateEditor").scrollTop = 0;
    print.querySelector(".pressBody").scrollTop = 0;
    print.dataset.sheet = id;
    say("");
  }
  for (const tab of ["design","album","exchange"]) el(tab+"Tab").onclick = () => show(tab);

  function open(host="") {
    if (!state || pressed) return;
    gen = state.generation;
    revision = state.revision;
    version = state.doc?.version;
    previous = state.localLook;
    target.replaceChildren();
    if (state.active !== "global") target.add(new Option("This Internet only","local"));
    for (const [key,title] of Object.entries(destinations)) target.add(new Option(title,key));
    el("sharePanel").hidden = !state.owner;
    el("galleryTab").hidden = el("challengeTab").hidden = !state.owner;
    el("globalTab").hidden = !state.board;
    el("claimTab").hidden = !state.cards?.challenge;
    if (state.cards?.challenge) el("claimTab").textContent="Check stamp · "+workshop.brief(state.cards.challenge);
    el("shareNote").textContent = (hostCode(state) ? "Replace the current style.mesh print. " :
      "Uses one of your 16 pages for style.mesh. ")+
      "Everyone in this Internet can read and copy the code. Visitors choose whether to use it.";
    el("importCode").value = "";
    show("design");
    switchTarget();
    if (host && load(host)) {
      edited = true;
      source = host;
      preview();
      say("Owner’s print. Apply to keep it here or close to leave things as they are.");
    }
    print.showModal();
    print.scrollTop = 0;
  }
  el("openStudio").onclick = () => open();
  el("hostPrint").onclick = () => open(hostCode(state));
  el("closeStudio").onclick = () => print.close();
  print.oncancel = e => { if (pressed) e.preventDefault(); };
  el("tryPrint").onclick = () => {
    const code = el("importCode").value.trim().toLowerCase();
    if (!load(code)) return say("That print is invalid or too hard to read. Check the code.");
    source = code;
    edited = true;
    show("design");
    say("Preview only. Apply to keep it or adjust the design first.");
  };
  el("showPostcard").onclick = () => {
    const code = encode(), look = decode(code);
    if (!look) return;
    // Render from the code alone. Never capture the window, Internet name,
    // proof text, collection, open accounts or other local data.
    paint(el("postcardFace"),look);
    art(el("cardArt"),look);
    el("printNo").textContent = inks[look.indices[0]][0]+" paper";
    el("printTitle").textContent = titles[look.indices[1]];
    el("printCode").textContent = code;
    el("postcard").showModal();
  };
  el("backToPrint").onclick = () => el("postcard").close();
  el("copyPrint").onclick = async () => {
    const field = el("exportCode");
    field.select();
    try {
      await navigator.clipboard.writeText(field.value);
      say("Print copied.");
    } catch {
      say(document.execCommand("copy") ? "Print copied." : "Press Ctrl+C to copy the selected code.");
    }
  };
  async function commit(action, data, done) {
    if (!ready()) return;
    pressed = true;
    el("closeStudio").disabled = true;
    el("plateEditor").inert = true;
    try {
      await change(action,data,gen);
      if (state.generation !== gen || !print.open) return;
      revision = state.revision;
      done();
    } catch (e) {
      if (sheet === "album") album();
      say(e.message);
    } finally {
      pressed = false;
      el("closeStudio").disabled = false;
      el("plateEditor").inert = false;
    }
  }
  function saveAlbum(fields) {
    commit("studio",{...fields,revision},() => {
      album();
      preview();
      say(state.studio.collect ? state.studio.earned.length+" of "+Object.keys(stamps).length+" stamps collected." : "Collecting off.");
    });
  }
  el("collect").onchange = () => saveAlbum({target:"album",collect:el("collect").checked,pin:state.studio.pin});
  el("clearAlbum").onclick = () => {
    if (confirm("Erase all local stamps and stop collecting? Your prints will stay.")) saveAlbum({target:"clear-album"});
  };
  function save(reset) {
    const dest = target.value, code = reset ? "" : encode();
    if (code && !decode(code)) return;
    const earned = state.studio.earned;
    const local = dest === "local";
    commit(local ? "local-look" : "studio",local ? {code,previous} : {target:dest,code,revision,source},() => {
      const won = state.studio.earned.filter(id => !earned.includes(id));
      print.close();
      const note = won.length ? " New stamps in Studio · "+won.map(id => stamps[id][0]).join(", ")+"."
        : dest === "mail" ? " Return to Mail to see changes." : !local && dest !== "web" ? " Reopen Chat, Games or Tools to see changes." : "";
      success((reset ? local ? "Using your default print." : "Original style restored." : "Print applied.")+note);
    });
  }
  el("saveLook").onclick = () => save(false);
  el("restoreLook").onclick = () => save(true);
  el("sharePrint").onclick = () => {
    if (!state.owner || !decode(encode()) || !confirm("Publish this print to everyone in this Internet as style.mesh? This may replace your previous print.")) return;
    commit("share-look",{version,code:encode()},() => {
      print.close();
      success("Print published. Remove style.mesh from Pages & devices to stop offering it.");
    });
  };
  function use(code, remix=false) {
    if (!decode(code)) return;
    if (!print.open) open();
    edited = true;
    source = remix ? code : "";
    show("design");
    load(code);
  }
  return {render,awards,open,show,use,encode,decode,art,paint,inks,titles,gen:()=>gen,
          revision:n=>{revision=n;},edited:()=>edited,success};
})();
