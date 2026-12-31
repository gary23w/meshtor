"use strict";
// The portal receives only inert structures. Never give a publisher a DOM,
// remote resource fetch, script, form action or URL-based CSS primitive.
let bookKey = "", bookFiles = [], bookActive = "", bookRequest = 0, bookControls = "";

function chooseFiles() {
  let input;
  modal("Publish a collection","Share for one hour",async data => {
    const gen = editGeneration, files = Array.from(input.files);
    if (!data.public || !files.length) throw new Error("Choose public files and confirm sharing.");
    if (files.length > 64 || files.reduce((s,f) => s + f.size,0) > 8388608) throw new Error("Choose up to 64 files totalling 8 MiB.");
    const contents = [];
    for (const file of files) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let value = "";
      for (let i = 0; i < bytes.length; i += 16384) value += String.fromCharCode(...bytes.subarray(i,i+16384));
      contents.push({name:file.name, data:btoa(value)});
    }
    if (!$("popup").open || gen !== state.generation || !input.isConnected) return;
    await change("library-publish",{...data,files:contents},gen);
  });
  field("Collection title","title","text","",80).required = true;
  note("Choose up to 24 public files, 8 MiB total. Use simple filenames. Static pages can refer to images and other documents by filename.");
  const wrapper = tag("label","HTML, CSS, PNG, Markdown, plain text or Debian packages");
  input = tag("input");
  input.type = "file";
  input.multiple = true;
  input.required = true;
  input.accept = ".html,.css,.png,.md,.txt,.deb";
  wrapper.append(input);
  $("fields").append(wrapper);
  note("All members can save these files, including image metadata and source code. Websites open in a restricted reader. Software needs independent Debian verification.");
  field("I have permission to share these files publicly and have checked them for private data.","public","checkbox",false).required = true;
}
function bookImage(file,alt) {
  const image = tag("img");
  image.src = "data:image/png;base64," + file.image;
  image.alt = alt || file.name;
  return image;
}
function bookOpen(name, focus=true) {
  const file = bookFiles.find(f => f.name === name);
  if (!file) return;
  bookActive = name;
  const view = $("bundleView");
  view.replaceChildren();
  view.scrollTop = 0;
  for (const item of $("bundleFiles").children) item.setAttribute("aria-pressed",String(item.dataset.file === name));
  view.append(tag("h3",name),tag("small",Math.ceil(file.size/1024) + " KiB · " + file.kind.toUpperCase()));
  if (file.kind === "png") view.append(bookImage(file));
  else if (file.kind === "deb") {
    view.append(tag("h4","Verify before installing"),
      tag("p","Open Shared apps in Software, or run apps --shared in Terminal. Choose " + file.package + ". The owner must approve and Debian must list exactly these bytes."),
      tag("p","Installing software can change the system. A shared copy by itself does not grant installation rights."));
  } else if (file.kind === "html") {
    view.append(tag("small","Reader view · External links, scripts, forms and site styling disabled"));
    for (const [kind,content,ref] of file.nodes) {
      if (kind === "img") {
        const image = bookFiles.find(f => f.name === ref && f.kind === "png");
        if (image) view.append(bookImage(image,content));
      } else if (ref) view.append(button(content,() => bookOpen(ref),"link"));
      else if (["p","h1","h2","h3","li","code","pre","strong"].includes(kind))
        view.append(tag(kind === "h1" ? "h3" : kind,content));
    }
  } else if (file.kind === "md") {
    for (const line of file.text.split("\n").slice(0,3000)) {
      const h = /^#{1,6} +(.+)/.exec(line);
      view.append(tag(h ? "h4" : "div",h ? h[1] : line));
    }
    if (file.text.split("\n",3001).length > 3000) view.append(tag("pre",file.text.split("\n").slice(3000).join("\n")));
  } else view.append(tag("pre",file.text));
  const details = tag("details");
  details.append(tag("summary","SHA-256"),tag("code",file.sha256));
  view.append(details);
  if (focus) view.focus();
}
function filterBook() {
  const q = $("bundleFind").value.trim().toLowerCase(), list = $("bundleFiles");
  list.replaceChildren();
  let first = "";
  for (const file of bookFiles) {
    if (q && !file.search.includes(q)) continue;
    if (!first) first = file.name;
    const item = button(file.name,() => bookOpen(file.name));
    item.dataset.file = file.name;
    item.setAttribute("aria-pressed",String(bookActive === file.name));
    list.append(item);
  }
  if (!first) list.append(tag("p","No matches"));
  else if (![...list.children].some(el => el.dataset.file === bookActive)) bookOpen(first,false);
}
function renderCollection(visible) {
  const c = state.collection, generation = state.generation, owner = state.owner;
  const key = visible && c ? generation + "." + c.id : "";
  const zone = $("bundle");
  zone.hidden = !visible || !(owner || c);
  $("publishBundle").hidden = !owner;
  $("bundleContent").hidden = !key;
  if (key !== bookKey || !c?.complete) {
    bookKey = key;
    bookRequest++;
    bookFiles = [];
    bookActive = "";
    $("bundleFind").value = "";
    $("bundleView").replaceChildren();
    $("bundleFiles").replaceChildren();
    $("bundleReader").hidden = true;
  }
  if (!key) {
    $("bundleTitle").textContent = $("bundleStatus").textContent = "";
    $("bundleButtons").replaceChildren();
    bookControls = "";
    return;
  }
  const act = (op,params={}) => change("library-" + op,{id:c.id,...params},generation);
  $("bundleTitle").textContent = c.title;
  const size = Math.ceil(c.total/1024) + " KiB";
  $("bundleProgress").max = c.total;
  $("bundleProgress").value = c.received;
  $("bundleStatus").textContent = c.count + (c.count === 1 ? " file · " : " files · ") + size + " · " +
    (c.invalid ? "Invalid collection" : c.complete ? (c.sharing ? "Verified · Sharing" : "Verified in memory") :
    c.paused ? "Paused" : (c.sync ? Math.floor(c.received*100/c.total) + "% · " : "") + c.sources + (c.sources === 1 ? " provider" : " providers"));
  if (c.reusable || c.reused) $("bundleStatus").textContent += " · " +
    Math.floor((c.reusable || c.reused)/1024) + (c.reusable ? " KiB ready to reuse" : " KiB reused");
  const signature = JSON.stringify([key,!!c.reusable,c.complete,c.sync,c.paused,c.invalid,c.sharing,owner]);
  if (signature !== bookControls) {
    bookControls = signature;
    const buttons = $("bundleButtons");
    buttons.replaceChildren();
    if (owner) buttons.append(button("Withdraw",() => act("withdraw")));
    else {
      if (!c.sync && !c.invalid && !c.complete) buttons.append(button(c.paused ? "Resume" : c.reusable ? "Update changed blocks" : "Get verified files",
        async () => { await act("sync"); poll(); },"primary"));
      if (c.complete) buttons.append(button(c.sharing ? "Stop sharing" : "Share verified files",() => act("share",{enabled:!c.sharing})));
      if (c.sync || c.complete || c.paused || c.reusable) buttons.append(button(c.complete ? "Clear files" : "Stop and clear",() => act("discard")));
    }
  }
  if (c.complete && !bookFiles.length) {
    const request = ++bookRequest;
    handle(async () => {
      const result = await api("library-view",{id:c.id},generation);
      if (request !== bookRequest || bookKey !== key || result.id !== c.id) return;
      bookFiles = result.files;
      for (const file of bookFiles) file.search = [file.name,file.text || "",...(file.nodes || []).map(node => node[1])].join(" ").toLowerCase();
      $("bundleReader").hidden = false;
      filterBook();
      bookOpen(bookFiles.find(f => f.name === "index.html")?.name || bookFiles[0].name,false);
    });
  }
}
document.getElementById("publishBundle").onclick = chooseFiles;
document.getElementById("bundleFind").oninput = filterBook;
