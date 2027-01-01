"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="request-key"]').content;
const home = "home.mesh";
const colors = ["mint","sky","amber","lilac"];
let state, current = home, last = "", busy = false, serial = 0;
let submit, editGeneration, drawnTheme, submitting = false;

// WebKit restores focus to the opener after closing a dialog. Keep that
// keyboard position, but don't paint it like a second mouse selection.
const inputMode = document.documentElement.classList;
function clearHover() {
  inputMode.add("no-hover");
  document.addEventListener("pointermove", restoreHover, {once:true, passive:true});
}
function restoreHover() { inputMode.remove("no-hover"); }
document.addEventListener("pointerdown", () => inputMode.add("pointer"), true);
document.addEventListener("keydown", () => inputMode.remove("pointer"), true);
document.addEventListener("pointerleave", clearHover);
document.addEventListener("visibilitychange", clearHover);
document.addEventListener("close", clearHover, true);
window.addEventListener("blur", clearHover);

async function api(action, fields = {}, generation = state?.generation) {
  const response = await fetch(action === "global-publish" ? "/public-page" :
    action === "library-publish" ? "/collection" : action === "publish" ? "/publish" : "/api", {
    method:"POST", cache:"no-store", credentials:"omit",
    headers:{"Content-Type":"application/json","X-MeshTor":token},
    body:JSON.stringify({...fields,action,generation})
  });
  if (response.status === 403) throw new Error("The local service restarted. Reload this tab.");
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Local request failed.");
  return result;
}
function tag(name, content, cls) {
  const el = document.createElement(name);
  if (cls) el.className = cls;
  if (content !== undefined) el.textContent = content;
  return el;
}
function warn(message) {
  $("notice").removeAttribute("data-success");
  $("notice").textContent = message;
  $("notice").hidden = !message;
}
function button(label, fn, cls) {
  const b = tag("button",label,cls);
  b.type = "button";
  b.onclick = () => handle(fn);
  return b;
}
async function handle(fn) {
  try { await fn(); } catch (err) { warn(err.message); }
}
function row(title, detail, ...buttons) {
  const line = tag("div",undefined,"row");
  const desc = tag("div",undefined,"description");
  desc.append(tag("strong",title),tag("p",detail));
  line.append(desc,...buttons);
  return line;
}
function section(title, control) {
  const head = tag("div",undefined,"heading");
  head.append(tag("h2",title));
  if (control) head.append(control);
  return head;
}
function openPage(name) {
  if (name !== home && !Object.hasOwn(state.doc?.pages || {}, name)) {
    warn("No such page in this Internet. Use a name like garden.mesh here. Use the browser address bar for websites.");
    return;
  }
  current = name;
  warn("");
  $("location").blur();
  window.scrollTo(0,0);
  render();
}
async function change(action, fields, generation = state.generation) {
  if (busy) throw new Error("Another request is in progress. Try again in a moment.");
  busy = true;
  serial++;
  try {
    await api(action, fields, generation);
    $("popup").close();
    warn("");
    if (action === "preferences") last = "";
    await refresh();
    if (action === "global-subscribe") {
      // The hub starts the worker after accepting the subscription. Check
      // once after its next tick, instead of waiting for the idle timer.
      clearTimeout(timer);
      timer = setTimeout(poll, 260);
    }
  } finally { busy = false; }
}
function nav(key,name) {
  $("switcher").append(new Option(name,key,false,key === state.active));
}
let catalogue = [], category = "All", expanded = false, chosen, selectedGeneration;
const icons = {
  Search:"M16 16l5 5M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0",
  News:"M3 4h15v16H5a2 2 0 0 1-2-2ZM18 8h3v10a2 2 0 0 1-2 2h-1M7 9h7M7 13h7M7 16h4",
  Mail:"M2 5h20v14H2ZM2 6l10 8L22 6",
  Software:"M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
  Guides:"M2 5q5-2 10 1 5-3 10-1v14q-5-2-10 1-5-3-10-1ZM12 6v14"
};
function symbol(category) {
  const el = document.createElementNS("http://www.w3.org/2000/svg","svg");
  el.setAttribute("viewBox","0 0 24 24");
  el.setAttribute("aria-hidden","true");
  const path = document.createElementNS(el.namespaceURI,"path");
  path.setAttribute("d",icons[category]);
  el.append(path);
  return el;
}
function allowed() {
  return state && state.mode !== "offline" && state.web && state.connected;
}
function canWait() {
  return !!window.webkit?.messageHandlers?.mesh && state && state.mode !== "offline" &&
    state.web && !state.connected;
}
function syncLibrary() {
  $("library").hidden = $("toSites").hidden = state.mode === "offline" || current !== home;
  $("gate").textContent = allowed() ? "" : !state.web ?
    "Web access is off for this Internet. You can search this local list without connecting." :
    "Waiting for Tor. You can search this local list while it connects.";
  if ($("destination").open) {
    if (state.generation !== selectedGeneration || (chosen?.edition && chosen.edition !== state.edition?.id)) return $("destination").close();
    $("visit").disabled = !allowed() && !canWait();
    $("visit").textContent = canWait() ? "Open when Tor connects" : "Open via Tor";
    $("route").textContent = allowed() || canWait() ?
      "Opens through Tor using this tab’s page settings. Signing in can identify you. Web offers less fingerprint protection than Tor Browser." :
      $("gate").textContent;
  }
}
function showSite(site) {
  chosen = site;
  selectedGeneration = state.generation;
  $("publisher").textContent = site.name;
  $("siteType").textContent = /^https?:\/\/[^/]+\.onion\//.test(site.url)
    ? "Onion address" : "Public HTTPS site over Tor";
  $("full").textContent = site.url;
  $("source").textContent = site.edition ? site.source : "Address published at " + site.source;
  $("destination").showModal();
  syncLibrary();
}
// These cards come only from the bundled catalogue. Reuse their SVGs and
// handlers as the user narrows or clears the search.
const siteCards = new WeakMap();
function siteCard(item) {
  if (siteCards.has(item)) return siteCards.get(item);
  const choice = button("",() => showSite(item),"site");
  const label = tag("span");
  label.append(tag("strong",item.name),tag("small",item.description));
  choice.append(symbol(item.category),label);
  choice.setAttribute("aria-haspopup","dialog");
  siteCards.set(item,choice);
  return choice;
}
function filterSites() {
  const query = $("filter").value.trim().toLowerCase();
  const set = catalogue.filter(site => (category === "All" || site.category === category)
    && site.keywords.some(part => part.includes(query)));
  $("total").textContent = String(set.length).padStart(2,"0");
  const visible = set.slice(0,expanded ? set.length : 6).map(siteCard);
  if (!visible.length) visible.push(tag("p","No matching sites. Try another name or category."));
  const sites = $("sites");
  if (visible.length !== sites.childElementCount || visible.some((node,i) => sites.children[i] !== node)) {
    sites.replaceChildren(...visible);
  }
  $("expand").hidden = set.length<=6;
  $("expand").textContent = expanded ? "Show fewer" : "View all " + set.length + " sites";
  for(const b of $("categories").children) b.setAttribute("aria-pressed",String(category === b.textContent));
}
async function loadSites() {
  const response = await fetch("/sites.json",{cache:"no-store", credentials:"omit"});
  if (!response.ok) throw new Error("Local library unavailable.");
  catalogue = (await response.json()).filter(site =>
    Object.hasOwn(icons,site.category) &&
    (/^https?:\/\/(www\.)?[a-z2-7]{56}\.onion\/[a-z0-9/.-]*$/.test(site.url) ||
     (site.url === "https://news.ycombinator.com/" && site.name === "Hacker News" && site.category === "News")));
  for (const site of catalogue) {
    site.keywords = [site.name,site.description,site.category,site.url].map(part => part.toLowerCase());
  }
  for(const key of ["All",...Object.keys(icons)]) {
    $("categories").append(button(key,() => { category=key; expanded=false; filterSites(); }));
  }
  filterSites();
}
$("dismiss").onclick = () => $("destination").close();
$("visit").onclick = () => {
  if (!chosen || (!allowed() && !canWait()) || selectedGeneration !== state.generation) return;
  const bridge = window.webkit?.messageHandlers?.mesh;
  if (chosen.edition && chosen.edition !== state.edition?.id) return;
  const excerpt = chosen.edition && !$("copyText").hidden ?
    Array.from($("copyText").textContent.slice(0, 504)).slice(0,500).join("") : "";
  if (bridge) bridge.postMessage(JSON.stringify({visit:chosen.url, generation:state.generation, excerpt}));
  else if (allowed()) window.open(chosen.url,"_blank","noopener,noreferrer");
  $("destination").close();
};
$("filter").oninput = () => { expanded=false; filterSites(); };
$("expand").onclick = () => { expanded=!expanded; filterSites(); if(!expanded) $("library").scrollIntoView(); };
$("safety").onclick = () => {
  modal("Checking onion sites","Close");
  note("Select a site to see its complete address and source. Check the full address against a trusted publisher before signing in. A similar name can belong to someone else.");
  note("The library is bundled with the OS. Searching here stays local. Once you open a site, it can see what you send and may link to the public web.");
  note("Regular tabs allow images, scripts and third-party HTTPS resources by default. Use Page (F10) to limit this tab, switch to Text only or start a new site session.");
  note("Scripts can reveal details about your device. WebKitGTK cannot match Tor Browser’s fingerprinting protections. Use Tor Browser for high-risk browsing.");
};
document.addEventListener("keydown",e => {
  if (e.key === "/" && !e.ctrlKey && !e.altKey && !e.metaKey && !$("library").hidden &&
      !$("popup").open && !$("destination").open && !e.target.matches("input,textarea,select")) {
    e.preventDefault(); $("filter").focus();
  }
});
$("switcher").onchange = () => handle(async () => {
  const value = $("switcher").value;
  $("switcher").value = state.active;
  if (value !== state.active) await change("switch",{id:value});
});
handle(loadSites);
function publishCopy() {
  modal("Publish a reading copy","Publish for one hour",data => change("publish",data,editGeneration));
  note("Everyone in this Internet can read, save and redistribute the text and link. Leaving stops hosting. Copies other people save can outlast this session.");
  field("Title","title","text","",80).required = true;
  field("Public HTTPS or onion link (optional)","source","text","",512);
  const body = field("Public text · up to 256 KiB","body","textarea","",262144);
  body.required = true;
  body.spellcheck = false;
  field("I have permission to share this publicly. It contains no personal data, tokens or private links.","public","checkbox",false).required = true;
}
let readingRequest = 0, readingScope = "", readingControls = "";
function renderCopy(visible) {
  const box = $("reading"), e = state.edition, owner = state.owner, generation = state.generation;
  const scope = visible && e ? generation + "." + e.id : "";
  const article = $("copyText"), controls = $("copyActions");
  if (chosen?.edition && (!scope || chosen.edition !== e.id || selectedGeneration !== generation)) {
    $("destination").close();
    chosen = null;
    for (const name of ["publisher","source","full","route"]) $(name).textContent = "";
  }
  if (readingScope !== scope || !e?.prefix) {
    readingRequest++;
    article.replaceChildren();
    article.dataset.length = "0";
    article.hidden = true;
    article.scrollTop = 0;
    readingScope = scope;
  }
  box.hidden = !visible || (!e && !owner);
  $("copyDetails").hidden = !scope;
  $("publishCopy").hidden = !owner;
  if (!scope) {
    $("copyTitle").textContent = $("copyNote").textContent = $("copyStatus").textContent = "";
    controls.replaceChildren();
    readingControls = "";
    return;
  }
  const id = e.id, act = (action, opts={}) => change(action, {id,...opts}, generation);
  $("copyTitle").textContent = e.title;
  $("copyNote").textContent = owner ? "Published to this Internet for up to one hour. Withdrawing cannot erase saved copies." :
    "Signed by this Internet’s owner. Each block is verified before display. Providers can see requests for this copy. Sharing is optional.";
  const progress = $("copyProgress");
  progress.max = e.total;
  progress.value = e.received;
  const size = Math.ceil(e.total / 1024) + " KiB";
  $("copyStatus").textContent = e.invalid ? "This copy contains invalid text." :
    e.paused ? "Transfer paused. Try again or open the live site if available." :
    e.sync && !e.sources ? "Waiting for a provider…" :
    e.complete ? size + " · Verified in memory" + (e.sharing ? " · Sharing" : "") :
    (e.sync ? "Receiving " + Math.floor(100 * e.received / e.total) + "% of " : "") +
    size + " · " + e.sources + (e.sources === 1 ? " provider" : " providers");
  const signature = JSON.stringify([scope,e.complete,e.sync,e.sharing,e.paused,e.invalid,!!e.received,allowed(),canWait()]);
  if (readingControls !== signature) {
    readingControls = signature;
    controls.replaceChildren();
    if (owner) controls.append(button("Withdraw",() => act("withdraw")));
    else {
      if (!e.sync && !e.complete && !e.invalid)
        controls.append(button(e.received ? "Resume" : "Read from peers",async () => {
          await act("sync");
          poll();
        },"primary"));
      if (e.complete) controls.append(button(e.sharing ? "Stop sharing" : "Share verified copy",
        () => act("share",{enabled:!e.sharing})));
      if (e.received || e.sync || e.paused) controls.append(button(e.complete ? "Clear copy" : "Stop and clear",() => act("discard")));
    }
    if (e.source && (allowed() || canWait())) {
      controls.append(button("Open live site",() => {
        if (state.generation !== generation || state.edition?.id !== id) return;
        showSite({edition:id, name:e.title, url:e.source, source:"Provided by this Internet’s owner. Check the address independently. This copy is separate from the live site."});
      }));
    }
  }
  if (e.prefix && (article.dataset.length !== String(e.prefix) || article.hidden)) {
    const request = ++readingRequest;
    handle(async () => {
      const offset = Number(article.dataset.length || 0);
      const copy = await api("read-copy",{id,offset},generation);
      if (request !== readingRequest || copy.id !== id || readingScope !== scope) return;
      article.append(document.createTextNode(copy.text));
      article.dataset.length = String(copy.prefix);
      article.hidden = !copy.prefix;
    });
  }
}
$("publishCopy").onclick = publishCopy;
function render() {
  const s = state, base = s.active === "global", offline = s.mode === "offline";
  const page = s.doc?.pages[current];
  if (!page) current = home;
  const heading = s.doc?.title || s.title;
  if (drawnTheme !== s.theme) {
    document.body.dataset.theme = s.theme;
    drawnTheme = s.theme;
    const picker = $("desktopTheme");
    if (picker) picker.value = s.theme;
  }
  document.body.dataset.color = s.doc?.color || "amber";
  document.body.dataset.page = page ? "device" : base ? "home" : "private";
  $("privateNav").hidden = base;
  $("create").hidden = $("join").hidden = !base;
  $("networks").hidden = !s.records.length;
  syncLibrary();
  window.webkit?.messageHandlers?.mesh?.postMessage(JSON.stringify({
    web:!!allowed(), waiting:!offline && s.web && !s.connected, generation:s.generation, theme:s.theme
  }));
  $("switcher").replaceChildren();
  nav("global",s.base);
  for (const r of s.records) nav(r.id,r.name);
  $("transport").textContent = !s.connected ? (offline ? "Starting LAN…" : "Connecting to Tor…") :
    offline ? "Offline LAN" : "Tor connected";
  $("transport").dataset.ready = String(s.connected);
  $("policy").textContent = (s.tfc ? "TFC · Mesh only" : offline ? "Local only" : s.web ? "Tor web allowed" : "Private DNS only") +
    " · " + (s.saved ? "Saved on disk" : "Session only");
  $("section").textContent = page ? heading + " · " + current : "Front page";
  $("status").textContent = base ? (offline ? "Local peers only" : s.mode === "private" ? "Unlisted only" : s.globalPeers === 0 ? "Finding peers…" :
      s.globalPeers + (s.globalPeers === 1 ? " direct peer" : " direct peers")) :
    !s.ready ? "Starting link…" : s.owner ? "Hosting · " + s.peers + " connected" :
    s.doc ? "Owner signature verified" : "Waiting for owner…";
  $("kind").textContent = page ? "Device page" : base ?
    (offline ? "Local network" : s.mode === "private" ? "Invitation only" : "Public network") :
    [s.owner ? "Owner" : "Visitor", s.locked ? "Passphrase" : "Invitation", s.owner ? (s.listed ? "Listed" : "Unlisted") : ""].filter(Boolean).join(" · ");
  $("title").textContent = page?.label || heading;
  document.body.toggleAttribute("data-long",$("title").textContent.length > 11);
  $("intro").textContent = page ? page.body : s.doc?.intro ?? "This Internet is waiting for a signed front page. Keep the host online and check the invitation. Tor connections can take several minutes.";
  press.render(s, !!page);
  if (document.activeElement !== $("location")) $("location").value = current;
  const tools = $("tools"), pages = $("pages");
  tools.replaceChildren();
  pages.replaceChildren();
  if (page) tools.append(button("Front page",() => openPage(home)));
  if (s.owner) {
    if (page) tools.append(button("Edit page",() => editPage(current)));
    else tools.append(button("Edit front page",editFront),button("Invite",invite));
  }
  if (!page && s.owner && (s.stacks?.items.length || s.offered))
    tools.append(button(s.offered ? "Shared design" : "Share design",shareDesign));
  if (!base) tools.append(button("Leave",() => change("switch",{id:"global"})));
  renderCopy(!base && !offline && !page);
  renderCollection(!base && !offline && !page);
  renderBoard(s.board);
  if (!base && !page && s.doc) {
    pages.append(section("Pages & devices",s.owner ? button("Add page",() => editPage()) : null));
    if (!Object.keys(s.doc.pages).length) pages.append(row("No device pages yet",
      s.owner ? "Add a named page to publish text or a sensor reading." : "Only the owner can publish pages."));
    for (const [name,data] of Object.entries(s.doc.pages)) {
      if (name === "design.mesh" && s.offered) {
        const design = s.stacks.items.find(item => item.id === s.offered);
        const status = s.owner ? "Shared with visitors" : s.designNote || "Downloading design…";
        pages.append(row(design?.name || "Design stack", status,
          button(s.owner ? "Change" : "Settings",s.owner ? shareDesign : preferences)));
        continue;
      }
      pages.append(row(data.label,name,button("Open",() => openPage(name))));
    }
  }
  $("toPeers").hidden = $("directory").hidden = !base || s.mode !== "global";
  $("count").textContent = s.directory.length + " listed";
  $("list").replaceChildren();
  for (const item of s.directory) {
    $("list").append(row(item.name,(item.locked ? "Passphrase" : "Open") + (item.via ? " · Via mesh" : "") + " · " + item.id.slice(0,12),
      button("Join",() => join(item))));
  }
  if (!s.directory.length) {
    $("list").append(row(s.globalPeers ? "No listings from your peers" : s.connected ? "Looking for peers" : "Waiting for Tor",
      "Public Internets arrive through connected peers."));
  }
  $("hint").textContent = s.warning || (base ? (offline ?
    "Both devices need offline boot and a local link. No Tor connection is made." :
    s.mode === "private" ? "This boot has no Global directory." :
    "Listings can travel through several peers. Verify the owner ID before joining.") :
    "Owner ID  " + s.active + (s.owner ? "  ·  Hosting stops when you leave. Closing this tab keeps it running." : ""));
  workshop.render(s,!!page);
}
async function refresh() {
  const id = ++serial;
  const fresh = await api("state");
  if (id !== serial) return;
  // A new block only changes the public reader. Do not rebuild navigation,
  // the network switcher or the onion library at transfer speed.
  const encoded = JSON.stringify({...fresh,board:undefined});
  if (last === encoded) {
    state.board = fresh.board;
    renderBoard(fresh.board);
    return;
  }
  if (state && state.stacks?.active !== fresh.stacks?.active) {
    $("postcard").close();
    $("studio").close();
  }
  if (fresh.generation !== state?.generation || !state?.doc || last === "") {
    if (state && fresh.generation !== state.generation) {
      window.scrollTo(0,0);
      $("popup").close();
      $("postcard").close();
      $("studio").close();
      $("filter").value = "";
      category = "All";
      expanded = false;
      filterSites();
      warn("");
    }
    current = fresh.start;
  }
  last = encoded;
  state = fresh;
  render();
}
function note(content) { $("fields").append(tag("p",content)); }
function field(label,name,type = "text",value = "",limit = 48) {
  const wrapper = tag("label",label);
  const el = tag(type === "textarea" ? "textarea" : Array.isArray(type) ? "select" : "input");
  el.name = name;
  if (Array.isArray(type)) {
    for (const option of type) el.append(new Option(option,option));
  } else if (type !== "textarea") el.type = type;
  if (type === "checkbox") {
    wrapper.className = "check";
    wrapper.prepend(el);
    el.checked = !!value;
  } else {
    wrapper.append(el);
    el.value = value;
    if (el.tagName !== "SELECT") el.maxLength = limit;
    el.autocomplete = type === "password" ? "new-password" : "off";
  }
  $("fields").append(wrapper);
  return el;
}
function modal(title,apply,fn) {
  $("popup").removeAttribute("data-publishing");
  $("publishWait").hidden = true;
  $("fields").replaceChildren();
  $("error").textContent = "";
  $("caption").textContent = title;
  $("apply").textContent = apply;
  $("apply").disabled = false;
  submit = fn || (() => $("popup").close());
  editGeneration = state.generation;
  $("popup").showModal();
  $("popup").scrollTop = 0;
  requestAnimationFrame(() => {
    if ($("popup").open) $("fields").querySelector('input:not([type="checkbox"]),textarea')?.focus({preventScroll:true});
  });
}
function listing(enabled) {
  if (state.mode !== "global") return;
  field("List on Global","listed","checkbox",enabled);
  if (enabled && !state.mesh) {
    field("Let peers pass this listing across the mesh","mesh","checkbox",false);
    note("Your saved listing stays with direct peers unless you enable forwarding.");
  } else {
    note("Global peers can pass your name and invitation across the mesh.");
  }
  note("Without a passphrase anyone can join. Removing a listing cannot revoke copies.");
}
function remember() {
  if (state.storage) field("Save access keys on this encrypted installation","save","checkbox");
  else note("Session only. Hosting continues after you close the browser. Leave to stop hosting. Unsaved owner keys are lost at shutdown.");
}
function designPicker(sharing) {
  const menu = state.stacks;
  const selected = sharing ? state.offered : menu.active;
  const picker = field(sharing ? "Design to share" : "Design stack",sharing ? "design" : "",[]);
  picker.id = sharing ? "shareDesign" : "designStack";
  if (!sharing) picker.removeAttribute("name");
  picker.append(new Option(sharing ? "None" : "My settings",""));
  for (const item of menu.items) {
    const source = item.installed ? "built in" : "downloaded";
    picker.append(new Option(item.name+" · "+source+" · "+item.id.slice(0,8),item.id,false,item.id===selected));
  }
  if (sharing) {
    note("Visitors download a copy automatically. Share the original design and artwork only. Your edits, messages and stamps stay private.");
    return;
  }
  const detail = tag("p");
  const remove = button("Manage downloads",() => {
    const downloads = state.stacks.items.filter(x=>!x.installed);
    modal("Downloaded designs","Remove download",async d => {
      await change("forget-stack",{id:d.id,previous:state.stacks.active},editGeneration);
    });
    const choice = field("Choose a design","id",[]);
    for (const item of downloads)
      choice.append(new Option(item.name+" · "+item.id.slice(0,8),item.id));
    note("Switch away from a design and stop sharing it before removing it. Your own edits stay on this device.");
  },"link");
  remove.hidden = !menu.items.some(item=>!item.installed);
  function describe() {
    const item = state.stacks.items.find(x=>x.id===picker.value);
    const labels = {web:"Web",chat:"Chat",mail:"Mail",tools:"Games & Tools",desktop:"desktop",front:"front page",
      challenge:"print challenge",gallery:"gallery",stamps:"stamp book"};
    detail.textContent = item ? "Includes "+item.parts.map(k=>labels[k]).join(", ")+". Reopen apps to see changes." :
      "Use your own prints and desktop. Switching keeps each design’s edits separate.";
  }
  picker.onchange = async () => {
    const previous = state.stacks.active;
    picker.disabled = remove.disabled = true;
    $("error").textContent = "";
    try {
      await api("select-stack",{id:picker.value,previous},editGeneration);
      await refresh();
    } catch (err) {
      picker.value = previous;
      $("error").textContent = err.message;
    } finally {
      picker.disabled = remove.disabled = false;
      describe();
    }
  };
  describe();
  $("fields").append(detail,remove);
}
function shareDesign() {
  const version = state.doc.version;
  modal("Shared design","Publish choice",d => {
    if (d.design === state.offered) return $("popup").close();
    return change("share-stack",{design:d.design,version},editGeneration);
  });
  designPicker(true);
  note("Uses one page named design.mesh. Choosing None stops sharing. Visitors keep their copies.");
}
function create() {
  modal("Create Internet","Create & open",d => change("create",d,editGeneration));
  field("Internet name","title").required = true;
  field("Page accent","color",colors,"amber");
  if (state.stacks?.items.length) designPicker(true);
  field("Passphrase · optional, 14+ characters","password","password","",256).minLength = 14;
  field("Repeat passphrase","confirmation","password","",256);
  listing(false);
  if (state.mode === "offline") note("The host listens on the local LAN. Peers can see local addresses.");
  remember();
}
function join(item) {
  modal(item ? "Join " + item.name : "Join an Internet","Join Internet",d => change("join",{...d,id:item?.id},editGeneration));
  if (item) note("Owner ID  " + item.id);
  else field("Private invitation","token","password","",115).required = true;
  if (state.mode === "offline") field("Host's local IPv4 address","address","text","",15).required = true;
  if (!item || item.locked) field(item ? "Passphrase" : "Passphrase if required","password","password","",256).required = !!item;
  note("Verify the invitation with its owner. Opening this Internet stops hosting your current one. External web access starts off.");
  note("The owner’s design, up to 8 KiB, is saved in Settings. You choose when to use it.");
  remember();
}
function editFront() {
  modal("Edit front page","Publish changes",d => change("edit",d,editGeneration));
  field("Internet name","title","text",state.doc.title).required = true;
  field("Welcome text","intro","textarea",state.doc.intro,320);
  field("Page accent","color",colors,state.doc.color);
  listing(state.listed);
}
function editPage(name) {
  const p = state.doc.pages[name];
  modal(name ? "Edit page" : "Add device page","Publish",d => change("put",d,editGeneration));
  const f = field("Name in this Internet","name","text",name || "",37);
  f.placeholder = "garden.mesh";
  f.required = true;
  f.readOnly = !!name;
  field("Label","label","text",p?.label,60).required = true;
  field("Text or reading","body","textarea",p?.body,640);
  note("All members can read this page. For automatic updates, use mesh-page in Terminal.");
  if (name) $("fields").append(button("Remove page", () => {
    if (confirm("Remove this page for everyone?")) return change("remove",{name},editGeneration);
  },"danger"));
}
function preferences() {
  const s = state;
  modal("Personal settings","Apply settings",d => change("preferences",d,editGeneration));
  if (s.stacks?.items.length) designPicker(false);
  // Leave this control unnamed so it never travels with network preferences.
  const label = tag("label","Desktop theme");
  const picker = tag("select");
  picker.id = "desktopTheme";
  for (const [key,title] of s.themes) picker.append(new Option(title,key,false,key === s.theme));
  picker.onchange = async () => {
    picker.disabled = true;
    $("error").textContent = "";
    try {
      await api("appearance",{theme:picker.value});
      await refresh();
    } catch (err) {
      picker.value = state.theme;
      $("error").textContent = err.message;
    } finally { picker.disabled = false; }
  };
  label.append(picker);
  $("fields").append(label);
  note("Applies immediately. Reopen other apps to see the new colors.");
  field("Personal name · optional","alias","text",s.alias);
  if (s.active === "global") {
    field("Welcome text","intro","textarea",s.doc.intro,320);
    field("Page accent","color",colors,s.doc.color);
  } else field("Open the browser on","start",[home,...Object.keys(s.doc?.pages || {})],s.start);
  if (s.tfc) {
    note("TFC uses timed cover traffic. Only peers on the same TFC boot can connect. External web, Mail and public DNS stay off.");
  } else if (s.mode !== "offline") {
    field("Allow web and public DNS through Tor","web","checkbox",s.web);
    note("Changing this affects all apps using the local gateways. Existing connections close. Chat and other mesh tools run separately.");
  }
  if (s.storage) $("fields").append(button(s.saved ? "Remove saved copy" : "Save current profile & keys",() =>
    change("save",{save:!s.saved},editGeneration)));
  if (s.active !== "global") $("fields").append(button("Forget this Internet", () => {
    if (confirm("Leave and delete this local profile? An owner key cannot be recovered.")) {
      return change("forget",{id:s.active},editGeneration);
    }
  },"danger"));
}
async function invite() {
  const gen = state.generation;
  const {token} = await api("invite");
  const ips = state.mode === "offline" ? (await api("addresses")).ips : null;
  if (gen !== state.generation) return;
  modal("Invite a visitor","Hide invitation");
  note("Share privately. Anyone with this invitation" + (state.locked ? " and passphrase" : "") + " can access your pages.");
  if (ips) note("Share a reachable LAN address too. " + (ips.join(" or ") || "Check Wi-Fi or Ethernet."));
  const f = field("Invitation","token","textarea",token,115);
  f.readOnly = true;
  f.select();
  if (state.locked) note("Send the passphrase separately. It never travels in the invitation.");
}
function about() {
  modal("Privacy & connections","Close");
  note("Global advertises your session to other peers. Switching pages keeps Global discovery running. Choose Private networks only at boot to stay out of Global.");
  note("Each new Internet has its own membership key. Owner signatures protect the page contents. Verify the full owner ID separately. Visitors can save what they see.");
  note("Offline mode connects over the LAN. Local addresses and traffic timing are visible. Using Tor cannot guarantee anonymity.");
  note("Use the .mesh bar here for device pages. Use the top bar for websites. Each new hostname gets a separate private session and Tor isolation group. Home closes it.");
  note("By default regular tabs allow scripts and third-party HTTPS requests. Both can make fingerprinting easier. Turn them off in Page (F10). For high-risk browsing use Tor Browser.");
}
$("editor").onsubmit = async event => {
  event.preventDefault();
  if (submitting || $("apply").disabled) return;
  submitting = true;
  const data = Object.fromEntries(new FormData($("editor")));
  for (const f of $("fields").querySelectorAll("input[type=checkbox]")) data[f.name] = f.checked;
  $("apply").disabled = true;
  try {
    if (data.confirmation !== undefined && data.confirmation !== data.password) throw new Error("The passphrases differ.");
    delete data.confirmation;
    await submit(data);
  } catch (err) {
    $("error").textContent = err.message;
    $("error").scrollIntoView({block:"nearest"});
  } finally {
    submitting = false;
    $("apply").disabled = false;
    if ($("popup").hasAttribute("data-publishing")) syncPublish();
  }
};
$("popup").onclose = () => {
  if ($("popup").open) return;
  $("fields").replaceChildren();
  submit = null;
};
$("close").onclick = () => $("popup").close();
$("home").onclick = () => state && openPage(home);
$("address").onsubmit = event => {
  event.preventDefault();
  if (state) openPage($("location").value.trim().toLowerCase());
};
$("join").onclick = () => state && join();
$("create").onclick = () => state && create();
for (const [id, edit] of [["publishGlobal",editPublicPage],["publishAssets",editAssets]]) {
  $(id).onclick = () => handle(() => {
    if (!state?.board || state.board.current) return;
    edit();
    $("popup").setAttribute("data-publishing","");
  });
}
$("settings").onclick = () => state && preferences();
$("about").onclick = () => state && about();
let timer, polling = false;
const started = performance.now();
async function pollStatus() {
  // A site has its own isolated WebKit context. While Internets is hidden,
  // check access and appearance without fetching the directory or reader.
  if (document.hidden && state && window.webkit?.messageHandlers?.mesh) {
    const id = serial;
    const gate = await api("browser-gate", {appearance:true});
    if (id !== serial || busy) return;
    if (document.hidden && gate.generation === state.generation &&
        gate.web === !!allowed() && gate.waiting === !!canWait() &&
        gate.theme === state.theme && JSON.stringify(gate.loom) === JSON.stringify(state.loom) &&
        gate.revision === state.revision &&
        gate.design === state.stacks?.active && gate.access?.every((v,i) => v === state.access[i])) return;
  }
  await refresh();
}
async function poll() {
  if (polling) return;
  clearTimeout(timer);
  polling = true;
  if (!busy) {
    try { await pollStatus(); }
    catch (err) {
      if (state) {
        state.board = state.edition = state.collection = null;
        renderBoard(null);
        renderCollection(false);
      }
      if (state) renderCopy(false);
      if (state?.connected) {
        state.connected = false;
        last = "";
        render();
      }
      warn(err.message);
    }
  }
  polling = false;
  // Match the local hub's 250 ms tick briefly at startup. The gateway itself
  // revokes browser access, independently of this status refresh.
  const starting = !state?.connected && performance.now() - started < 45000;
  const downloading = state?.board?.current;
  const updating = state?.board?.subscriptions?.some(feed => feed.sync);
  timer = setTimeout(poll, document.hidden ? 5000 :
    updating || (downloading?.sync && !downloading.complete) ? 120 :
    [state?.edition,state?.collection].some(item => item?.sync && !item.complete) ? 90 : starting ? 250 : 2200);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
poll();
