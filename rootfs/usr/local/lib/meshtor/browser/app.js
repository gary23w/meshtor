"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="request-key"]').content;
const home = "home.mesh";
const colors = ["mint","sky","amber","lilac"];
let state, current = home, last = "", busy = false, serial = 0;
let submit, editGeneration;

async function api(action, fields = {}, generation = state?.generation) {
  const response = await fetch("/api", {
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
function row(symbol, title, detail, ...buttons) {
  const line = tag("div",undefined,"row");
  const desc = tag("div",undefined,"description");
  desc.append(tag("strong",title),tag("p",detail));
  line.append(tag("span",symbol,"badge"),desc,...buttons);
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
  if (busy) return;
  busy = true;
  serial++;
  try {
    await api(action, fields, generation);
    $("popup").close();
    warn("");
    if (action === "preferences") last = "";
    await refresh();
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
    if (state.generation !== selectedGeneration) return $("destination").close();
    $("visit").disabled = !allowed() && !canWait();
    $("visit").textContent = canWait() ? "Open when Tor connects" : "Open via Tor ↗";
    $("route").textContent = allowed() || canWait() ?
      "Opens through Tor with scripts off. Signing in can identify you. MeshTor Web offers less fingerprint protection than Tor Browser." :
      $("gate").textContent;
  }
}
function showSite(site) {
  chosen = site;
  selectedGeneration = state.generation;
  $("publisher").textContent = site.name;
  $("full").textContent = site.url;
  $("source").textContent = "Address published at " + site.source;
  $("destination").showModal();
  syncLibrary();
}
function filterSites() {
  const query = $("filter").value.trim().toLowerCase();
  const set = catalogue.filter(site => (category === "All" || site.category === category)
    && [site.name,site.description,site.category,site.url].some(part => part.toLowerCase().includes(query)));
  $("total").textContent = String(set.length).padStart(2,"0");
  $("sites").replaceChildren();
  for (const item of set.slice(0,expanded ? set.length : 6)) {
    const choice = button("",() => showSite(item),"site");
    const label = tag("span");
    label.append(tag("strong",item.name),tag("small",item.description));
    choice.append(symbol(item.category),label,tag("span","↗","arrow"));
    choice.setAttribute("aria-haspopup","dialog");
    $("sites").append(choice);
  }
  if (!set.length) $("sites").append(tag("p","No matching sites. Try another name or category."));
  $("expand").hidden = set.length<=6;
  $("expand").textContent = expanded ? "Show fewer ↑" : "View all " + set.length + " sites ↓";
  for(const b of $("categories").children) b.setAttribute("aria-pressed",String(category === b.textContent));
}
async function loadSites() {
  const response = await fetch("/sites.json",{cache:"no-store", credentials:"omit"});
  if (!response.ok) throw new Error("Local library unavailable.");
  catalogue = (await response.json()).filter(site =>
    /^https?:\/\/(www\.)?[a-z2-7]{56}\.onion\/[a-z0-9/.-]*$/.test(site.url) && Object.hasOwn(icons,site.category));
  for(const key of ["All",...Object.keys(icons)]) {
    $("categories").append(button(key,() => { category=key; expanded=false; filterSites(); }));
  }
  filterSites();
}
$("dismiss").onclick = () => $("destination").close();
$("visit").onclick = () => {
  if (!chosen || (!allowed() && !canWait()) || selectedGeneration !== state.generation) return;
  const bridge = window.webkit?.messageHandlers?.mesh;
  if (bridge) bridge.postMessage(JSON.stringify({visit:chosen.url, generation:state.generation}));
  else if (allowed()) window.open(chosen.url,"_blank","noopener,noreferrer");
  $("destination").close();
};
$("filter").oninput = () => { expanded=false; filterSites(); };
$("expand").onclick = () => { expanded=!expanded; filterSites(); if(!expanded) $("library").scrollIntoView(); };
$("safety").onclick = () => {
  modal("Checking onion sites","Close");
  note("Select a site to see its complete address and source. Check the full address against a trusted publisher before signing in. A similar name can belong to someone else.");
  note("The library is bundled with the OS. Searching here stays local. Once you open a site, it can see what you send and may link to the public web.");
  note("MeshTor Web starts each site with scripts and third-party content blocked. Select Scripts off in the toolbar to allow scripts for this site or start a new private session. Either action clears this site and reloads it.");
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
function render() {
  const s = state, base = s.active === "global", offline = s.mode === "offline";
  const page = s.doc?.pages[current];
  if (!page) current = home;
  const heading = s.doc?.title || s.title;
  if (document.body.dataset.theme !== s.theme) {
    document.body.dataset.theme = s.theme;
    drawGlobe(s.theme === "Standard");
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
  $("policy").textContent = (offline ? "Local only" : s.web ? "Tor web allowed" : "Private DNS only") +
    " · " + (s.saved ? "Saved on disk" : "Session only");
  $("section").textContent = page ? heading + " › " + current : "Front page";
  $("status").textContent = base ? (offline ? "Local peers only" : s.mode === "private" ? "Unlisted only" : s.globalPeers === 0 ? "Finding peers…" :
      s.globalPeers + (s.globalPeers === 1 ? " direct peer" : " direct peers")) :
    !s.ready ? "Starting link…" : s.owner ? "Hosting · " + s.peers + " connected" :
    s.doc ? "Owner signature verified" : "Waiting for owner…";
  $("kind").textContent = page ? "Device page" : base ?
    (offline ? "Local network" : s.mode === "private" ? "Invitation only" : "MeshTor · Public network") :
    [s.owner ? "Owner" : "Visitor", s.locked ? "Passphrase" : "Invitation", s.owner ? (s.listed ? "Listed" : "Unlisted") : ""].filter(Boolean).join(" · ");
  $("title").textContent = page?.label || heading;
  document.body.toggleAttribute("data-long",$("title").textContent.length > 11);
  $("intro").textContent = page ? page.body : s.doc?.intro ?? "This Internet is waiting for a signed front page. Keep the host online and check the invitation. Tor connections can take several minutes.";
  if (document.activeElement !== $("location")) $("location").value = current;
  const tools = $("tools"), pages = $("pages");
  tools.replaceChildren();
  pages.replaceChildren();
  if (page) tools.append(button("← Front page",() => openPage(home)));
  if (s.owner) {
    if (page) tools.append(button("Edit page",() => editPage(current)));
    else tools.append(button("Edit front page",editFront),button("Invite",invite));
  }
  if (!base) tools.append(button("Leave",() => change("switch",{id:"global"})));
  if (!base && !page && s.doc) {
    pages.append(section("Pages & devices",s.owner ? button("+ Add page",() => editPage()) : null));
    if (!Object.keys(s.doc.pages).length) pages.append(row("◇","No device pages yet",
      s.owner ? "Add a named page to publish text or a sensor reading." : "Only the owner can publish pages."));
    for (const [name,data] of Object.entries(s.doc.pages)) {
      pages.append(row("◇",data.label,name,button("Open",() => openPage(name))));
    }
  }
  $("toPeers").hidden = $("directory").hidden = !base || s.mode !== "global";
  $("count").textContent = s.directory.length + " listed";
  $("list").replaceChildren();
  for (const item of s.directory) {
    $("list").append(row("◈",item.name,(item.locked ? "Passphrase" : "Open") + " · " + item.id.slice(0,12),
      button("Join",() => join(item))));
  }
  if (!s.directory.length) {
    $("list").append(row("◎",s.globalPeers ? "No listings from your peers" : s.connected ? "Looking for peers" : "Waiting for Tor",
      "Public Internets appear here when a direct peer shares one."));
  }
  $("hint").textContent = s.warning || (base ? (offline ?
    "Both devices need offline boot and a local link. No Tor connection is made." :
    s.mode === "private" ? "This boot has no Global directory." :
    "Listings come from direct peers. Verify the owner ID before joining.") :
    "Owner ID  " + s.active + (s.owner ? "  ·  Hosting stops when you leave. Closing this tab keeps it running." : ""));
}
async function refresh() {
  const id = ++serial;
  const fresh = await api("state");
  if (id !== serial) return;
  const encoded = JSON.stringify(fresh);
  if (last === encoded) return;
  if (fresh.generation !== state?.generation || !state?.doc || last === "") {
    if (state && fresh.generation !== state.generation) {
      window.scrollTo(0,0);
      $("popup").close();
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
  $("fields").replaceChildren();
  $("error").textContent = "";
  $("caption").textContent = title;
  $("apply").textContent = apply;
  $("apply").disabled = false;
  submit = fn || (() => $("popup").close());
  editGeneration = state.generation;
  $("popup").showModal();
  $("popup").scrollTop = 0;
}
function listing(enabled) {
  if (state.mode !== "global") return;
  field("List on Global","listed","checkbox",enabled);
  note("Lists your name and invitation with Global peers. Without a passphrase anyone can join. Removing a listing cannot revoke copies.");
}
function remember() {
  if (state.storage) field("Save access keys on this encrypted installation","save","checkbox");
  else note("Session only. Hosting continues after you close the browser. Leave to stop hosting. Unsaved owner keys are lost at shutdown.");
}
function create() {
  modal("Create Internet","Create & open",d => change("create",d,editGeneration));
  field("Internet name","title").required = true;
  field("Page accent","color",colors,"amber");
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
  const theme = button("Switch to " + (s.theme === "Standard" ? "0rcus" : "Standard") + " theme",async () => {
    await api("appearance",{theme:state.theme === "Standard" ? "0rcus" : "Standard"});
    await refresh();
    theme.textContent = "Switch to " + (state.theme === "Standard" ? "0rcus" : "Standard") + " theme";
  });
  $("fields").append(theme);
  note("Changes the desktop and browser now. Other open MeshTor tools pick it up next time.");
  field("Personal name · optional","alias","text",s.alias);
  if (s.active === "global") {
    field("Welcome text","intro","textarea",s.doc.intro,320);
    field("Page accent","color",colors,s.doc.color);
  } else field("Open the browser on","start",[home,...Object.keys(s.doc?.pages || {})],s.start);
  if (s.mode !== "offline") {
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
  note("Websites start with scripts off. Enabling scripts allows third-party HTTPS requests and makes fingerprinting easier. For high-risk browsing use Tor Browser.");
}
$("editor").onsubmit = async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData($("editor")));
  for (const f of $("fields").querySelectorAll("input[type=checkbox]")) data[f.name] = f.checked;
  $("apply").disabled = true;
  try {
    if (data.confirmation !== undefined && data.confirmation !== data.password) throw new Error("The passphrases differ.");
    delete data.confirmation;
    await submit(data);
  } catch (err) { $("error").textContent = err.message; }
  finally { $("apply").disabled = false; }
};
$("popup").onclose = () => { $("fields").replaceChildren(); submit = null; };
$("close").onclick = () => $("popup").close();
$("home").onclick = () => state && openPage(home);
$("address").onsubmit = event => {
  event.preventDefault();
  if (state) openPage($("location").value.trim().toLowerCase());
};
$("join").onclick = () => state && join();
$("create").onclick = () => state && create();
$("settings").onclick = () => state && preferences();
$("about").onclick = () => state && about();
let timer, polling = false;
const started = performance.now();
async function poll() {
  if (polling) return;
  clearTimeout(timer);
  polling = true;
  if (!busy) {
    try { await refresh(); }
    catch (err) {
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
  timer = setTimeout(poll, document.hidden ? 5000 : starting ? 250 : 2200);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
poll();
