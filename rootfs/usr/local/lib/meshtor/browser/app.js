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
    warn("No such page in this Internet. Use a name like garden.mesh here. For websites use Firefox’s address bar.");
    return;
  }
  current = name;
  warn("");
  $("location").blur();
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
function nav(key, name) {
  const b = button(name, () => key === state.active ? openPage(home) : change("switch",{id:key}));
  b.setAttribute("aria-current",String(key === state.active));
  $("switcher").append(b);
}
function render() {
  const s = state, base = s.active === "global", offline = s.mode === "offline";
  const page = s.doc?.pages[current];
  if (!page) current = home;
  const heading = s.doc?.title || s.title;
  document.body.dataset.color = s.doc?.color || "sky";
  $("switcher").replaceChildren();
  nav("global",s.base);
  for (const r of s.records) nav(r.id,r.name);
  $("transport").textContent = !s.connected ? (offline ? "Starting LAN…" : "Connecting to Tor…") :
    offline ? "Offline LAN" : s.mode === "private" ? "Private Tor" :
    s.globalPeers + " Global peer" + (s.globalPeers === 1 ? "" : "s");
  $("transport").dataset.ready = String(s.connected);
  $("policy").textContent = (s.web ? "Tor web allowed" : "Private DNS only") +
    " · " + (s.saved ? "Saved on disk" : "Session only");
  $("section").textContent = page ? heading + " › " + current : "Front page";
  $("status").textContent = base ? (offline ? "Local peers only" : s.mode === "private" ? "Unlisted only" : "Global mesh") :
    !s.ready ? "Starting link…" : s.owner ? "Hosting · " + s.peers + " connected" :
    s.doc ? "Owner signature verified" : "Waiting for owner…";
  $("kind").textContent = page ? "Device page" : base ?
    (offline ? "Local network" : s.mode === "private" ? "Invitation only" : "Public network") :
    [s.owner ? "Owner" : "Visitor", s.locked ? "Passphrase" : "Invitation", s.owner ? (s.listed ? "Listed" : "Unlisted") : ""].filter(Boolean).join(" · ");
  $("title").textContent = page?.label || heading;
  $("intro").textContent = page ? page.body : s.doc?.intro ?? "This Internet is waiting for a signed front page. Keep the host online and check the invitation. Tor connections can take several minutes.";
  if (document.activeElement !== $("location")) $("location").value = current;
  const tools = $("tools"), pages = $("pages");
  tools.replaceChildren();
  pages.replaceChildren();
  if (page) tools.append(button("← Front page",() => openPage(home)));
  if (s.owner) {
    if (page) tools.append(button("Edit page",() => editPage(current)));
    else tools.append(button("Edit front page",editFront),button("Invite",invite));
  } else if (base) tools.append(button("Personalize",preferences));
  if (!base) tools.append(button("Leave",() => change("switch",{id:"global"})));
  if (!base && !page && s.doc) {
    pages.append(section("Pages & devices",s.owner ? button("+ Add page",() => editPage()) : null));
    if (!Object.keys(s.doc.pages).length) pages.append(row("◇","No device pages yet",
      s.owner ? "Add a named page to publish text or a sensor reading." : "Only the owner can publish pages."));
    for (const [name,data] of Object.entries(s.doc.pages)) {
      pages.append(row("◇",data.label,name,button("Open",() => openPage(name))));
    }
  }
  $("directory").hidden = !base || s.mode !== "global";
  $("count").textContent = s.directory.length + " listed";
  $("list").replaceChildren();
  for (const item of s.directory) {
    $("list").append(row("◈",item.name,(item.locked ? "Passphrase" : "Open") + " · " + item.id.slice(0,12),
      button("Join",() => join(item))));
  }
  if (!s.directory.length) {
    $("list").append(row("◎",s.globalPeers ? "No listings from your peers" : s.connected ? "Looking for peers" : "Waiting for Tor",
      "Listings appear when a connected peer hosts a public Internet. You can create one now."));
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
      $("popup").close();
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
  else note("Session only. Hosting continues after you close Firefox. Leave to stop hosting. Unsaved owner keys are lost at shutdown.");
}
function create() {
  modal("Create Internet","Create & open",d => change("create",d,editGeneration));
  field("Internet name","title").required = true;
  field("Theme","color",colors,"mint");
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
  field("Theme","color",colors,state.doc.color);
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
  field("Personal name · optional","alias","text",s.alias);
  if (s.active === "global") {
    field("Welcome text","intro","textarea",s.doc.intro,320);
    field("Theme","color",colors,s.doc.color);
  } else field("Open Firefox on","start",[home,...Object.keys(s.doc?.pages || {})],s.start);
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
  note("Offline mode connects over the LAN. Local addresses and traffic timing are visible. Tor and Firefox cannot guarantee anonymity.");
  note("Use the .mesh bar here for device pages. Firefox’s address bar is for websites. Close other tabs before switching. Websites can link visits through browser state.");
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
async function poll() {
  if (!busy) await handle(refresh);
  setTimeout(poll,2200);
}
poll();
