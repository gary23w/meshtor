"use strict";
// Only text and static page covers render here. Opaque asset packs go
// through a separate origin check in the browser after an explicit click.
let publicSession = null, publicListKey = "", subscriptionKey = "";

async function fileBytes(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 16384)
    binary += String.fromCharCode(...bytes.subarray(i,i+16384));
  return btoa(binary);
}

// An offline build artifact is data only. Never forward arbitrary JSON
// keys into the portal action, follow paths, or set consent from a file.
async function siteFiles(files, origin) {
  if (files.length === 1 && /\.mtpack$/i.test(files[0].name)) {
    if (files[0].size > 1400000) throw new Error("The site pack is too large.");
    let pack;
    try { pack = JSON.parse(await files[0].text()); }
    catch { throw new Error("Select a valid MeshTor site pack."); }
    if (pack?.format !== "meshtor-site-1" || !Array.isArray(pack.files) ||
        pack.files.length < 1 || pack.files.length > 8 ||
        !pack.files.every(file => typeof file === "string") ||
        typeof pack.token !== "string" || !/^v[12]=[a-f0-9]{64}$/.test(pack.token))
      throw new Error("Select a valid MeshTor site pack.");
    if (pack.origin !== origin.replace(/\/$/, ""))
      throw new Error("The origin must match the site pack exactly.");
    return {files:pack.files, expectedToken:pack.token};
  }
  if (!files.length || files.length > 8 || files.reduce((n,f) => n + f.size,0) > 1048576)
    throw new Error("Choose one site pack or up to eight files totaling at most 1 MiB.");
  return {files:await Promise.all(files.map(fileBytes))};
}

function syncPublish() {
  const waiting = !state?.connected || !state.board || !!state.board.current;
  $("publishWait").hidden = !waiting;
  $("apply").disabled = waiting || busy || submitting;
}

function editAssets() {
  const file = tag("input");
  modal("Share public site assets","Publish for one hour",async data => {
    const generation = editGeneration, files = Array.from(file.files);
    Object.assign(data,await siteFiles(files,data.origin));
    await change("global-publish",data,generation);
    $("publicReader").scrollIntoView({block:"nearest"});
  });
  note("For site publishers. The origin, title and files are public. Remove metadata first. Anyone can keep a copy.");
  field("Title","title","text","",80).required = true;
  field("Website origin","origin","text","",270).required = true;
  const label = tag("label","Site pack (.mtpack) or up to 1 MiB of PNG, JPEG, WebP, static AVIF and .mt- styles");
  file.type = "file";
  file.accept = ".mtpack,image/png,image/webp,image/jpeg,image/avif,text/css,.css";
  file.multiple = file.required = true;
  label.append(file);
  $("fields").append(label);
  note("The site must authorize this pack in its response headers and use its image hashes in CSS.");
  field("Offer updates. Publishing again for this origin links the two copies for up to one hour.",
    "updates","checkbox",false);
  field("I have permission to distribute these public files. They contain no private data.",
    "public","checkbox",false).required = true;
  syncPublish();
}

function editPublicPage() {
  let file;
  modal("Publish on Global","Publish for one hour",async data => {
    const generation = editGeneration, image = file.files[0];
    if (image) {
      if (image.size > 1048576) throw new Error("Choose a static PNG up to 1 MiB.");
      data.image = await fileBytes(image);
    }
    await change("global-publish",data,generation);
    $("publicReader").scrollIntoView({block:"nearest"});
  });
  note("Your title and signed page ID go to Global neighbors. Anyone can keep and reshare the text and image. Leaving Global stops your upload.");
  field("Title","title","text","",80).required = true;
  field("Public text · up to 512 KiB","body","textarea","",524288).required = true;
  const label = tag("label","Optional static PNG · up to 1 MiB");
  file = tag("input");
  file.type = "file";
  file.accept = "image/png";
  label.append(file);
  $("fields").append(label);
  note("Remove private details, links with secrets and image metadata before sharing.");
  field("I have permission to publish this material publicly and have checked it for private data.",
    "public","checkbox",false).required = true;
  syncPublish();
}

async function readPublic(session, current) {
  if (session.pending || current.invalid) return;
  session.pending = true;
  try {
    if (current.prefix > session.offset) {
      const part = await api("global-read",{id:session.id,offset:session.offset},session.generation);
      if (session !== publicSession || part.id !== session.id) return;
      $("publicText").append(document.createTextNode(part.text));
      session.offset = part.prefix;
      if (current.complete) workshop.received(current);
    }
    if (current.complete && current.image && !session.image) {
      const result = await api("global-image",{id:session.id},session.generation);
      if (session !== publicSession || result.id !== session.id) return;
      const image = tag("img");
      image.alt = "Image accompanying " + current.title;
      image.src = "data:image/png;base64," + result.image;
      $("publicImage").replaceChildren(image);
      session.image = true;
    }
  } catch (e) {
    if (session === publicSession) warn(e.message);
  } finally { session.pending = false; }
}

function subscribeAssets(item, generation) {
  if (generation !== state.generation) return;
  modal("Subscribe for one hour","Subscribe",async data => {
    await change("global-subscribe",{id:item.id,budget:Number(data.budget),consent:data.consent},generation);
  });
  note(item.origin);
  note("Providers see which pack you request. Anyone can claim an origin. MeshTor downloads this publisher’s updates even when Web is closed. Copies stay in memory and sharing stays off. Leaving Global clears them.");
  field("Download limit in MiB","budget",["1","2","4"],"2");
  note("Counts requested 16 KiB blocks, including repeats. Tor and network overhead cost extra. Opening a copy lets the site detect its use.");
  field("Allow background downloads from this publisher.","consent","checkbox",false).required = true;
}

function renderSubscriptions(board) {
  const generation = state?.generation, feeds = board?.subscriptions || [];
  const key = JSON.stringify([generation,feeds]);
  if (subscriptionKey === key) return;
  subscriptionKey = key;
  const list = $("subscriptions");
  list.replaceChildren();
  if (!feeds.length) return;
  list.append(tag("h3","Subscriptions"));
  for (const feed of feeds) {
    const remaining = Math.floor(feed.remaining / 1024);
    const sources = feed.revision ? feed.contributors +
      (feed.contributors === 1 ? " contributor · " : " contributors · ") : "";
    const line = row(feed.title,feed.origin + " · " + feed.message + " · " +
      sources + remaining + " KiB left · " + feed.minutes + " min");
    if (feed.revision && !state.tfc) {
      const open = button("Open with assets",async () => {
        const pack = await api("global-saved",{id:feed.id,revision:feed.revision},generation);
        if (generation !== state?.generation || pack.origin !== feed.origin) return;
        window.webkit.messageHandlers.mesh.postMessage(JSON.stringify({publicImages:pack,generation}));
      },"openPack");
      open.dataset.revision = feed.revision;
      open.dataset.contributors = feed.contributors;
      line.append(open);
    }
    line.append(button("Unsubscribe",() => change("global-unsubscribe",{id:feed.id},generation),"unsubscribe"));
    list.append(line);
  }
}

function renderBoard(board) {
  const panel = $("publicPages"), c = board?.current;
  renderSubscriptions(board);
  panel.hidden = !board;
  $("publishGlobal").parentElement.hidden = !!c;
  if ($("popup").open && $("popup").hasAttribute("data-publishing")) syncPublish();
  if (!c || publicSession?.id !== c.id || publicSession.generation !== state.generation || c.invalid) {
    workshop.clearReceived();
    publicSession = null;
    for (const id of ["publicTitle","publicID","publicText","publicImage","publicActions","publicStatus"])
      $(id).replaceChildren();
  }
  $("publicList").hidden = !!c;
  $("publicReader").hidden = !c;
  const origins = (board?.subscriptions || []).map(feed => feed.origin);
  const key = board && !c ? JSON.stringify([state.generation,board.items,origins]) : "";
  if (key !== publicListKey) {
    publicListKey = key;
    const list = $("publicList");
    list.replaceChildren();
    if (key) {
      const generation = state.generation;
      if (!board.items.length) list.append(tag("p",state.tfc ? "No public pages on nearby TFC peers yet." : "No public pages nearby yet. You can still browse over Tor."));
      for (const item of board.items) {
        const info = Math.ceil(item.total/1024) + " KiB · " + item.sources +
          (item.sources === 1 ? " provider" : " providers") +
          (item.origin ? " · Assets for " + item.origin : item.image ? " · With image" : "");
        const offeredPrint = workshop.offered(item);
        const line = row(item.title,info,button(item.origin ? "Get assets" : offeredPrint ? "Get print" : "Get page",async () => {
          await change("global-fetch",{id:item.id},generation);
          poll();
        }));
        if (item.updates && origins.length < 3 && !origins.includes(item.origin))
          line.append(button("Subscribe",() => subscribeAssets(item,generation),"subscribe"));
        if (offeredPrint) line.dataset.printOffer = "";
        const verify = tag("details");
        verify.append(tag("summary","Page ID"),tag("code",item.id));
        line.querySelector(".description").append(verify);
        list.append(line);
      }
    }
    workshop.filterOffers();
  }
  if (!c) return;
  if (!publicSession) {
    publicSession = {id:c.id,generation:state.generation,offset:0};
    $("publicTitle").textContent = c.title;
    $("publicID").textContent = c.id;
  }
  const session = publicSession;
  if (c.complete && session.offset === c.prefix) workshop.received(c);
  const act = async (op,fields={}) => {
    if (session !== publicSession) return;
    await change("global-" + op,{id:c.id,...fields},session.generation);
    poll();
  };
  $("clearGlobal").onclick = () => handle(() => act("clear"));
  const progress = $("publicProgress");
  progress.max = c.total;
  progress.value = c.received;
  progress.hidden = c.complete;
  const status = c.invalid ? "Invalid content. Clear this copy." :
    c.complete ? (c.sharing ? "Sharing this page with Global peers" : "Verified · Sharing off") :
    c.paused ? "Paused" : c.sources ? "Receiving verified text first" : "Waiting for a provider";
  const stats = Math.ceil(c.received/1024) + " of " + Math.ceil(c.total/1024) + " KiB · " +
    c.contributors + (c.contributors === 1 ? " contributor" : " contributors");
  const sent = c.uploaded ? " · " + Math.ceil(c.uploaded/1024) + " KiB served" : "";
  const message = status + " · " + stats + sent + (board.reduced ? " · Reduced bandwidth" : "");
  if ($("publicStatus").textContent !== message) $("publicStatus").textContent = message;
  const controls = [c.complete,c.paused,c.invalid,c.sharing].join(".");
  if (session.controls !== controls) {
    session.controls = controls;
    const actions = $("publicActions");
    actions.replaceChildren();
    if (c.complete) {
      actions.append(button(c.sharing ? "Stop sharing" : "Share this copy on Global",
        () => act("share",{enabled:!c.sharing})));
      if (c.origin && c.imageToken && !state.tfc) {
        const open = button("Open " + c.origin + " with assets",async () => {
          const pack = await api("global-images",{id:c.id},session.generation);
          if (session !== publicSession || pack.id !== c.id || pack.origin !== c.origin) return;
          window.webkit.messageHandlers.mesh.postMessage(JSON.stringify({
            publicImages:pack, generation:session.generation
          }));
        });
        open.id = "assetVisit";
        actions.append(open,tag("small","Check the address first. The site can detect use of this pack. Only a matching public response can use it. Other visits stay separate."));
        const info = tag("details");
        const header = c.imageToken.startsWith("v1=") ? "MeshTor-Images" : "MeshTor-Assets";
        info.append(tag("summary","Publisher header"),tag("code",header + ": " + c.imageToken));
        actions.append(info);
      }
      if (c.sharing) actions.append(tag("small","Closing this tab keeps sharing on. Stop here or leave Global."));
    } else if (!c.invalid) {
      actions.append(button(c.paused ? "Resume" : "Pause",() => act(c.paused ? "resume" : "pause")));
    }
  }
  readPublic(session,c);
}
