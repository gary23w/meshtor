"use strict";
// Views share the Studio editor. The drawer is fetched only when the user opens it.
const workshop = (() => {
  const el = id => document.getElementById(id);
  const area = el("workArea"), dialog = el("studio");
  const sections = {club:"Club & feature",pages:"Pages & devices",library:"Site library",reading:"Reading copy",bundle:"Shared files",
    directory:"Discover Internets",publicPages:"Global pages"};
  const patterns = {
    Cat:"01000010/12100121/12222221/12222221/12122121/12233221/01222210/00111100",
    Finch:"00011100/00123110/00122333/11222210/12211210/01122100/00011000/00100100",
    Bloom:"00300300/03333330/33311333/03311330/00333300/20022002/02222220/00022000",
    Star:"00011000/03011030/00122100/11233211/11233211/00122100/03011030/00011000"
  };
  const views = {
    Harbor:"000000000000000000000000/000000000000003330000000/000000000000033333000000/000001000000033333000000/000011100000033333000000/000010100000003330000000/000011100000000000001000/001110100000000000011000/111111111000000000111000/222222222222222222333322/000022200002222000022222/222222222200000222222222",
    Rooftops:"000000000000000000000000/000003330000000010000000/000033333000000010000000/000033333000000111000000/000003330001100121000000/010000000012210111000110/111000110011110121001111/131101111112212111101131/111101131111112231101111/131111111112211111111131/111111111111111111111111/222222222222222222222222"
  };
  const unpack = s => s.replaceAll("/","");
  const fallback = "print1-000110-aa381b";
  let active = "", tick = 0, data, gen, version, previous, selected, left, right, actions, message;
  let last = "", sending = false, filter = false;
  const validName = s => s.trim() && new TextEncoder().encode(s.trim()).length <= 28;
  const codes = () => Object.entries(data.drawer.prints);
  const current = () => press.decode(press.encode()) ? press.encode() : state.localLook || state.studio.looks.web || fallback;
  const elem = (type,cls,content) => tag(type,content,cls);
  function add(parent,...items) { parent.append(...items); return items.at(-1); }
  function action(parent,text,run,cls="",id="") {
    const item = elem("button",cls,text);
    item.type = "button";
    if (id) item.id = id;
    item.onclick = async () => {
      if (sending) return;
      try { await run(); } catch(e) {
        if (dialog.open && active) tell(e.message);
        else warn(e.message);
      }
    };
    return add(parent,item);
  }
  function field(parent,title,id,value="",length=28) {
    const label = add(parent,elem("label","",title));
    const input = add(label,elem("input"));
    input.id=id; input.value=value; input.maxLength=length; input.autocomplete="off";
    return input;
  }
  function pick(parent,title,id,options,value,update=()=>{}) {
    const box = add(parent,elem("label","",title));
    const select = add(box,elem("select"));
    select.id=id;
    for (const [key,label] of Object.entries(options)) select.add(new Option(label,key));
    select.value = String(value);
    select.onchange = () => update(select.value);
    return select;
  }
  function check(parent,title,id,checked) {
    const label = add(parent,elem("label","workCheck"));
    const input = add(label,elem("input"));
    input.type="checkbox"; input.id=id; input.checked=checked;
    label.append(title);
    return input;
  }
  function tell(text) { message.textContent=text; }
  function leave() {
    tick++; active="";
    area.hidden=true;
    area.replaceChildren();
    for (const key of Object.keys(panels)) el(key+"Tab").setAttribute("aria-pressed","false");
    dialog.removeAttribute("data-work");
  }
  dialog.addEventListener("close",()=>{ if (!dialog.open) { leave(); data=null; } });
  function stage(title,caption) {
    area.replaceChildren();
    const columns = add(area,elem("div","workColumns"));
    left = add(columns,elem("div","workLeft"));
    right = add(columns,elem("div","workRight"));
    add(right,elem("h3","",title),elem("p","",caption));
    const footer=add(area,elem("div","workFoot"));
    message=add(footer,elem("div","workMessage"));
    message.setAttribute("role","status");
    actions=add(footer,elem("div","workActions"));
    if (selected) press.paint(left,press.decode(selected));
  }
  function draw() { panels[active](); }
  async function open(id) {
    if (sending) return;
    if (!dialog.open) press.open();
    if (!dialog.open) return;
    press.show("work");
    gen=state.generation; version=state.doc?.version; previous=state.localFront;
    const request=++tick;
    active=id; selected=current();
    el(id+"Tab").setAttribute("aria-pressed","true");
    dialog.dataset.work=id;
    area.hidden=false;
    area.textContent="Opening…";
    try {
      const result=await api("open-drawer",{},gen);
      if (request!==tick || !dialog.open || gen!==state.generation) return;
      data=result;
      draw();
    } catch(e) { if (request===tick) area.textContent=e.message; }
  }
  async function commit(op,fields,done) {
    if (sending || busy || gen!==state.generation || !dialog.open) return;
    const request=tick;
    sending=true; busy=true; serial++;
    area.inert=true;
    try {
      const result=await api(op,{...fields,revision:data.revision},gen);
      if (request!==tick || !dialog.open) return;
      await refresh();
      if (request!==tick || gen!==state.generation || !dialog.open) return;
      if (result.drawer) {
        data=result;
        press.revision(data.revision);
      }
      version=state.doc?.version;
      previous=state.localFront;
      done();
    } finally { area.inert=false; busy=false; sending=false; }
  }
  function storeItem(slot,name,item,done) {
    const replace=Object.hasOwn(data.drawer[slot],name);
    if (replace && !confirm("Replace the saved "+name+"?")) return;
    return commit("drawer",{slot,name,item,replace},done);
  }
  function removeItem(slot,name) {
    if (!confirm("Remove "+name+" from this device?")) return;
    return commit("drawer",{slot,name,remove:true},draw);
  }
  function share(kind,item) {
    const page={front:"layout",profile:"profile",gallery:"gallery",challenge:"challenge"}[kind]+".mesh";
    if (!state.owner || !confirm("Publish "+page+" to everyone in this Internet? This replaces the earlier "+page+" card if present. Members can keep a copy.")) return;
    return commit("share-card",{version,kind,item},()=>{
      dialog.close();
      press.success("Published "+page+". Remove the page to withdraw your offer.");
    });
  }

  // Four printable inks. Only digit grids are accepted from other devices.
  function tiles(parent,grid,width=8) {
    if (!grid || !/^[0-3]+$/.test(grid) || grid.length!==(width===8?64:288)) return;
    const ns="http://www.w3.org/2000/svg", svg=document.createElementNS(ns,"svg");
    svg.setAttribute("viewBox","0 0 "+width+" "+grid.length/width);
    svg.setAttribute("class",width===8?"woodcut seal":"woodcut panorama");
    svg.setAttribute("aria-hidden","true");
    for (const ink of "0123") {
      const path=document.createElementNS(ns,"path");
      let d="";
      for (let i=0;i<grid.length;i++) if (grid[i]===ink) d+="M"+i%width+" "+Math.floor(i/width)+"h1v1h-1z";
      path.setAttribute("d",d);path.dataset.ink=ink;svg.append(path);
    }
    parent.append(svg);
    return svg;
  }
  function painter(parent,width,initial,onPaint) {
    const board=add(parent,elem("div","pixelBoard")), size=width===8?64:288;
    const toolbar=add(board,elem("div","brushes"));
    const grid=add(board,elem("div",width===8?"pixels small":"pixels wide"));
    const presets=add(board,elem("div","brushes models"));
    let paint=1, value=initial || "0".repeat(size), previousGrid=value;
    function display(next) {
      value=next;
      for(const [i,cell] of [...grid.children].entries()) cell.dataset.ink=value[i];
      onPaint(value);
    }
    for (const [i,label] of ["Eraser","Line","Shade","Color"].entries()) {
      const b=action(toolbar,"",()=>{
        paint=i;
        for (const other of toolbar.querySelectorAll("[data-ink]"))
          other.setAttribute("aria-pressed",String(other===b));
      });
      b.dataset.ink=i;
      b.setAttribute("aria-label",label);
      b.title=label;
      b.setAttribute("aria-pressed",String(i===paint));
    }
    action(toolbar,"Undo",()=>{const old=value;display(previousGrid);previousGrid=old;},"link");
    action(toolbar,"Clear",()=>{previousGrid=value;display("0".repeat(size));},"link");
    function dot(i) {
      if (i<0 || i>=size || value[i]===String(paint)) return;
      value=value.slice(0,i)+paint+value.slice(i+1);
      grid.children[i].dataset.ink=paint;
      onPaint(value);
    }
    for (let i=0;i<size;i++) {
      const cell=elem("button");
      cell.type="button";cell.dataset.ink=value[i];
      cell.setAttribute("aria-label","Row "+(1+Math.floor(i/width))+", column "+(1+i%width));
      cell.tabIndex=i===0?0:-1;
      cell.onclick=e=>{if (!e.detail) {previousGrid=value;dot(i);}};
      cell.onkeydown=e=>{
        const delta={ArrowDown:width,ArrowUp:-width,ArrowLeft:-1,ArrowRight:1}[e.key];
        if (!delta) return;
        e.preventDefault();
        const neighbor=grid.children[i+delta];
        if (neighbor) {cell.tabIndex=-1;neighbor.tabIndex=0;neighbor.focus();}
      };
      grid.append(cell);
    }
    function stroke(e) {
      const r=grid.getBoundingClientRect();
      const x=Math.floor((e.clientX-r.left)*width/r.width),y=Math.floor((e.clientY-r.top)*(size/width)/r.height);
      if (x>=0 && x<width) dot(y*width+x);
    }
    grid.onpointerdown=e=>{
      if (e.button!==0) return;
      previousGrid=value;grid.setPointerCapture(e.pointerId);stroke(e);
    };
    grid.onpointermove=e=>{if (grid.hasPointerCapture(e.pointerId)) stroke(e);};
    for (const [label,art] of Object.entries(width===8?patterns:views))
      action(presets,label,()=>{previousGrid=value;display(unpack(art));},"link");
    return ()=>value;
  }
  function preview(parent,code) {
    const pic=elem("img");pic.alt="";
    const look=press.decode(code);
    press.paint(parent,look);
    press.art(pic,look);
    parent.append(pic);
    return pic;
  }
  function printPicker(parent,update) {
    const known = [...codes().map(([n,c])=>[c,n]),[selected,"Current design"],
      [fallback,"Breakwater"],["print1-112001-ffc270","Last train"],["print1-220210-d5e87f","Glasshouse"]];
    return pick(parent,"Print","choosePrint",Object.fromEntries(known.reverse()),selected,code=>{
      selected=code; press.paint(left,press.decode(code));update(code);
    });
  }
  function titleRow(parent,title,detail) {
    const line=add(parent,elem("div","workLine"));
    const label=add(line,elem("div"));
    add(label,elem("strong","",title),elem("small","",detail));
    return line;
  }
  function orderRow(parent,list,key,label,redraw,optional=false) {
    const i=list.indexOf(key);
    const line=add(parent,elem("div","orderLine"));
    add(line,elem("span","",label));
    for (const step of [-1,1]) {
      const b=action(line,step<0?"↑":"↓",()=>{
        list.splice(i,1);list.splice(i+step,0,key);redraw();
      });
      b.disabled=i+step<0 || i+step>=list.length;
      b.setAttribute("aria-label","Move "+label+(step<0?" up":" down"));
    }
    if (optional) action(line,"Remove",()=>{list.splice(i,1);redraw();},"link");
    return line;
  }


  function shelf() {
    stage("Print drawer","Keep up to 24 prints on this device. Use a saved print for your next design or your desktop.");
    const proof=add(left,elem("div","framed"));
    preview(proof,selected);
    add(proof,elem("h3","",press.titles[press.decode(selected).indices[1]]),elem("code","",selected));
    const name=field(right,"Name this print","saveName");
    action(right,"Keep this print",()=>{
      if (!validName(name.value)) return tell("Choose a name up to 28 bytes.");
      return storeItem("prints",name.value.trim(),selected,()=>{draw();tell("Print saved.");});
    },"primary","keepPrint");
    add(right,elem("h4","",codes().length+" / 24 prints"));
    for (const [title,code] of codes()) {
      const line=titleRow(right,title,press.titles[press.decode(code).indices[1]]);
      const swatch=elem("span","swatch");
      press.paint(swatch,press.decode(code));line.prepend(swatch);
      action(line,"Use",()=>press.use(code));
      action(line,"Remove",()=>removeItem("prints",title),"link");
    }
    const badges=Object.entries(data.drawer.badges);
    add(right,elem("h4","",badges.length+" / 32 club stamps"));
    if (!badges.length) add(right,elem("p","","Complete a challenge on a club’s front page to add its stamp here."));
    for (const [name,art] of badges) {
      const line=titleRow(right,name,"Club stamp"), image=elem("span");
      tiles(image,art);line.prepend(image);
      const worn=data.drawer.pin===name;
      action(line,worn?"Unpin":"Pin",()=>commit("drawer",{slot:"pin",name:worn?"":name},draw));
      action(line,"Remove",()=>removeItem("badges",name),"link");
    }
    action(actions,"Back to design",()=>press.show("design"));
  }

  function desktop() {
    stage("Desktop","Use this design on Start, Home, the taskbar, window frames, Web controls and Garrett. Individual app prints stay independent.");
    const saved=data.desktop;
    const choice=structuredClone(saved || {edge:"bottom",wall:"keep",title:"left",clock:"24",
      pins:["web","mail","garrett","files","terminal","editor"],home:["web","chat","games","friends","files","tools"]});
    if (saved && !press.edited()) selected=saved.code;
    const options={web:"Web",mail:"Mail",garrett:"Garrett",files:"Files",terminal:"Terminal",
      editor:"Editor",chat:"Chat",games:"Games",tools:"Tools"};
    const offline=state.mode==="offline";
    const homeNames={...options,friends:offline?"Network":"Friends",chat:offline?"Notes":"Chat"};
    const mini=add(left,elem("div","deskSample"));
    const example=()=>{
      press.paint(left,press.decode(selected));
      mini.replaceChildren();mini.dataset.edge=choice.edge;
      const wall=add(mini,elem("div","deskWall"));
      if (choice.wall==="plate") preview(wall,selected);
      if (choice.wall==="keep") add(wall,elem("small","","Your current background"));
      const frame=add(wall,elem("div","deskWindow"));
      const title=add(frame,elem("strong","","Home"));
      title.style.textAlign=choice.title;
      add(frame,elem("span","","Agent Garrett"),elem("span","quickSample",choice.home.map(k=>homeNames[k]).join("   ")));
      const bar=add(mini,elem("div","deskBar"));
      add(bar,elem("strong","","Start"),elem("span","",choice.pins.filter(k=>!offline || k!=="chat").map(k=>options[k]).join("    ")),
        elem("b","",choice.clock==="12"?"04:26 PM":"16:26"));
    };
    example();
    printPicker(right,example);
    const pairs=add(right,elem("div","workPair"));
    for (const [key,label,names] of [
      ["wall","Wallpaper",{keep:"Keep current",plate:"Print illustration",solid:"Solid paper"}],
      ["title","Window title",{left:"Left",center:"Center",right:"Right"}],
      ["edge","Taskbar",{bottom:"Bottom",top:"Top"}],["clock","Clock",{12:"12 hour",24:"24 hour"}]])
      pick(pairs,label,"desk"+key,names,choice[key],val=>{choice[key]=val;example();});
    add(right,elem("h4","","Pinned apps · Start stays first"));
    const pins=add(right,elem("div","pinned"));
    function arrange() {
      pins.replaceChildren();
      for(const k of choice.pins) orderRow(pins,choice.pins,k,options[k],arrange,true);
      if(choice.pins.length<7) {
        const addPin={"":"Choose an app…"};
        for(const k in options) if(!choice.pins.includes(k) && (!offline || k!=="chat")) addPin[k]=options[k];
        pick(pins,"Add shortcut","newShortcut",addPin,"",key=>{if (key) {choice.pins.push(key);arrange();}});
      }
      example();
    }
    arrange();
    add(right,elem("h4","","Home · Quick launch keys 1–6"));
    const keys=add(right,elem("div"));
    function reorder() {
      keys.replaceChildren();
      for (const [i,k] of choice.home.entries()) orderRow(keys,choice.home,k,(i+1)+"   "+homeNames[k],reorder);
      example();
    }
    reorder();
    function apply(item) {
      return commit("desktop-print",{item},()=>{
        dialog.close();
        press.success(el("preview")?"Desktop simulated in the preview.":item?
          "Desktop updated. Reopen other applications to pick up the new colors.":"Desktop defaults restored.");
      });
    }
    action(actions,"Restore desktop",()=>apply(null),"","resetDesk");
    action(actions,"Apply desktop",()=>apply({...choice,code:selected}),"primary","applyDesk");
    tell("Choose a photo in Start → Settings → Desktop background. High contrast takes priority.");
  }

  function people() {
    stage("Profiles","Draw an avatar and choose a pen name. Profiles stay here until you choose one in Chat or publish a host card.");
    const saved=data.drawer.people;
    const menu=pick(right,"Local profiles · "+Object.keys(saved).length+" / 8","profileSelect",
      Object.fromEntries([["","New profile"],...Object.keys(saved).map(k=>[k,k])]),"",edit);
    const details=add(right,elem("div","formStack"));
    function edit(key) {
      const person=Object.hasOwn(saved,key) ? saved[key] : null;
      if (person) selected=person.code;
      details.replaceChildren(); actions.replaceChildren(); left.replaceChildren();tell("");
      const card=add(left,elem("div","profileProof"));
      const user=field(details,"Pen name · letters, digits or _","handle",person?.name||"",16);
      const status=field(details,"Status","profileStatus",person?.status||"",36);
      const bio=field(details,"About","bio",person?.bio||"",104);
      let pixels=person?.avatar || unpack(patterns.Cat);
      function paint() {
        press.paint(left,press.decode(selected));
        card.replaceChildren();tiles(card,pixels);
        add(card,elem("h3","","@"+(user.value||"your_name")),elem("strong","",status.value),elem("p","",bio.value));
      }
      for (const input of [user,status,bio]) input.oninput=paint;
      printPicker(details,paint);
      painter(left,8,pixels,v=>{pixels=v;paint();});paint();
      add(details,elem("p","","Chat uses a chosen name for this session only. You can share a profile as a separate, visible message. A name doesn’t identify a device."));
      const cardData=()=>{
        if (!/^[A-Za-z0-9_]{1,16}$/.test(user.value)) throw new Error("Use 1–16 letters, digits or underscores.");
        return {name:user.value,bio:bio.value.trim(),status:status.value.trim(),avatar:pixels,code:selected};
      };
      if (key) action(actions,"Remove",()=>removeItem("people",key),"link");
      if (state.owner) action(actions,"Publish host card",()=>share("profile",cardData()),"","shareProfile");
      action(actions,"Save profile",()=>{
        const value=cardData();
        return storeItem("people",value.name,value,()=>{draw();el("profileSelect").value=value.name;el("profileSelect").onchange();tell("Saved on this device.");});
      },"primary","saveProfile");
    }
    edit("");
  }

  function front() {
    const base=state.active==="global";
    stage("Front page",base?"Arrange your start page. The layout stays on this device.":
      "Arrange the Internet you’re visiting. A personal layout takes priority over the owner’s.");
    const blank={template:"classic",order:Object.keys(sections),links:[],hide:[],banner:"",emblem:"",navigation:"links",feature:""};
    const item=structuredClone(previous || state.cards?.front || blank);
    const mock=add(left,elem("div","layoutProof"));
    const arrange=add(right,elem("div","formStack"));
    const names=Object.keys(state.doc?.pages||{});
    if (!names.includes(item.feature)) item.feature="";
    item.links=item.links.filter(n=>names.includes(n));
    const list=()=>item.order.filter(k=>base?["library","directory","publicPages"].includes(k):["club","pages","bundle","reading","library"].includes(k));
    const refreshPreview=()=>{
      mock.replaceChildren();mock.dataset.template=item.template;
      const row=add(mock,elem("div","mockTitle"));
      tiles(row,item.emblem);add(row,elem("h3","",state.doc?.title || state.title));
      tiles(mock,item.banner,24);
      for (const k of list()) if(!item.hide.includes(k)) {
        if (k==="club" && item.links.length) add(mock,elem("strong","",
          item.links.map(n=>state.doc.pages[n].label).join({tabs:"    |    ",index:"\n",links:"   /   "}[item.navigation])));
        const title=k==="club" && item.feature ? state.doc.pages[item.feature].label : sections[k];
        add(mock,elem("div","mockSection",title));
      }
    };
    pick(arrange,"Template","frontTemplate",{classic:"Classic",gazette:"Gazette",poster:"Poster",plain:"Reading room"},
      item.template,v=>{item.template=v;refreshPreview();});
    const order=add(arrange,elem("div","formStack"));
    function arrangeSections() {
      order.replaceChildren();
      for (const key of list()) {
        const visible=list();
        const line=orderRow(order,visible,key,sections[key],()=>{
          item.order=[...visible,...item.order.filter(k=>!visible.includes(k))];arrangeSections();
        });
        if (["club","library","directory","publicPages"].includes(key)) {
          const hidden=item.hide.includes(key);
          action(line,hidden?"Show":"Hide",()=>{
            item.hide=hidden?item.hide.filter(k=>k!==key):[...item.hide,key];
            arrangeSections();
          },"link");
        }
      }
      refreshPreview();
    }
    arrangeSections();
    if (names.length) {
      pick(arrange,"Featured story","featureStory",Object.fromEntries([["","None"],...names.map(n=>[n,n])]),
        item.feature,n=>{item.feature=n;refreshPreview();});
      pick(arrange,"Navigation","navStyle",{links:"Text links",tabs:"Tabs",index:"Index"},
        item.navigation,n=>{item.navigation=n;refreshPreview();});
      add(arrange,elem("h4","","Navigation · up to five pages"));
      const nav=add(arrange,elem("div","formStack"));
      function links() {
        nav.replaceChildren();
        for (const n of item.links) orderRow(nav,item.links,n,n,links,true);
        const more=names.filter(n=>!item.links.includes(n));
        if (more.length && item.links.length<5) pick(nav,"Add a page","addNav",
          Object.fromEntries([["","Choose a page…"],...more.map(n=>[n,n])]),"",n=>{if(n){item.links.push(n);links();}});
        refreshPreview();
      }
      links();
    }
    for(const [key,w,label] of [["banner",24,"Draw a banner"],["emblem",8,"Draw an emblem"]]) {
      const panel=add(arrange,elem("details","artEditor"));
      add(panel,elem("summary","",label));
      painter(panel,w,item[key],v=>{item[key]=/^0+$/.test(v)?"":v;refreshPreview();});
    }
    function local(value) {
      return commit(base?"drawer":"local-front",{slot:"home",previous,item:value},()=>{
        dialog.close();press.success(value?"Your front page is ready.":"Personal layout removed.");
      });
    }
    if(previous) action(actions,"Remove override",()=>local(null),"","inheritFront");
    if(state.owner) action(actions,"Publish layout",()=>share("front",item),"","shareFront");
    action(actions,"Use here",()=>local(item),"primary","useFront");
    tell("Page text and addresses stay in Pages & devices. Hiding a section doesn’t turn off its service.");
  }


  function mountPrint(parent,[title,credit,code],remix=true) {
    const panel=add(parent,elem("article","samplePrint"));
    if (!remix || !state.access?.[1]) preview(panel,code);
    add(panel,elem("h3","",title),elem("small","","by "+credit));
    if(remix) action(panel,"Try & remix",()=>press.use(code,true),"link");
  }

  function gallery() {
    stage("Club gallery","Hang up to six prints on your front page. Ask the artists first. Anyone in this Internet can keep or remix them.");
    const entries=structuredClone(state.cards?.gallery || []);
    const name=field(right,"Title","galleryTitle"), credit=field(right,"Made by","galleryCredit","",22);
    const proof=add(left,elem("div","framed"));
    const show=()=>{
      proof.replaceChildren();
      mountPrint(proof,[name.value||"Untitled",credit.value||"Artist",selected],false);
    };
    name.oninput=credit.oninput=show;
    printPicker(right,show);
    const append=action(right,"Hang this print",()=>{
      if (!validName(name.value) || !credit.value.trim()) return tell("Give this print a title and artist.");
      if (entries.length>=6) return;
      entries.push([name.value.trim(),credit.value.trim(),selected]);
      name.value=credit.value="";arrange();show();
    },"","addGallery");
    const list=add(right,elem("div","formStack"));
    const publish=action(actions,"Publish gallery",()=>share("gallery",entries),"primary","shareGallery");
    function arrange() {
      list.replaceChildren();
      for (const entry of entries) orderRow(list,entries,entry,entry[0]+" / "+entry[1],arrange,true);
      publish.disabled=!entries.length;
      append.disabled=entries.length===6;
      tell(entries.length+" of 6 spaces filled. Remove gallery.mesh to take down the entire show.");
    }
    show();arrange();
  }

  const rules=["Paper","Illustration","Type"];
  const choices=()=>[press.inks.map(p=>p[0]),press.titles,["Book","Sans","Mono"]];
  const brief=task=>rules[task.rule]+" · "+choices()[task.rule][task.choice];
  function challenge() {
    stage("Print challenge","Give your club a design prompt, one rule and a stamp to earn. Each member keeps their own copy.");
    const task=structuredClone(state.cards?.challenge || {art:unpack(patterns.Finch),rule:1,choice:2});
    const name=field(right,"Stamp name","taskName",task.title);
    const prompt=field(right,"Design prompt","taskPrompt",task.prompt,140);
    const stamp=add(left,elem("div","stampProof"));
    const paint=()=>{
      stamp.replaceChildren();tiles(stamp,task.art);
      add(stamp,elem("h3","",name.value || "Club stamp"),elem("small","",brief(task)));
    };
    name.oninput=paint;
    painter(left,8,task.art,v=>{task.art=v;paint();});
    const line=add(right,elem("div","workPair"));
    pick(line,"Rule","taskRule",rules,task.rule,val=>{task.rule=+val;task.choice=0;next();});
    function next() {
      if (line.childElementCount===2) line.lastChild.remove();
      pick(line,"Must use","taskChoice",choices()[task.rule],task.choice,v=>{task.choice=+v;paint();});paint();
    }
    next();
    tell("No membership list or activity tracking. Removing challenge.mesh leaves collected stamps intact.");
    action(actions,"Publish challenge",()=>{
      if (!validName(name.value) || !prompt.value.trim() || /^0+$/.test(task.art)) return tell("Add a name, a prompt and your drawing.");
      return share("challenge",{...task,title:name.value.trim(),prompt:prompt.value.trim()});
    },"primary","shareChallenge");
  }
  function claim() {
    const task=state.cards?.challenge;
    if (!task) return press.show("design");
    stage(task.title,task.prompt);
    const proof=add(left,elem("div","stampProof"));
    tiles(proof,task.art);add(proof,elem("h3","",task.title));
    const look=press.decode(press.encode());
    const matched=look && look.indices[task.rule]===task.choice;
    add(right,elem("strong","",brief(task)),elem("p","",matched?"Your design fits. Keep the stamp in your collection.":
      "Adjust your design to match the rule, then check again."));
    action(actions,"Back to design",()=>press.show("design"));
    if (matched) action(actions,"Keep stamp",()=>{
      const replace=Object.hasOwn(data.drawer.badges,task.title);
      if (replace && !confirm("Replace your saved "+task.title+" stamp?")) return;
      return commit("drawer",{slot:"badges",name:task.title,task,item:press.encode(),replace},()=>{
        press.show("design");queueMicrotask(()=>open("shelf"));
      });
    },"primary","claimBadge");
    tell("Only you see your progress. You can keep designing without applying this print.");
  }

  const prefix="Print · ";
  function globalOffer() {
    stage("Offer on Global","Public for one hour. Neighbors see the title and signed page ID. Anyone can download, keep and remix this print.");
    const name=field(right,"Print title","globalName"), credit=field(right,"Made by","globalCredit","",22);
    const proof=add(left,elem("div","framed"));
    const show=()=>{
      proof.replaceChildren();
      mountPrint(proof,[name.value||"Untitled",credit.value||"Artist",selected],false);
      add(proof,elem("code","",selected));
    };
    printPicker(right,show);name.oninput=credit.oninput=show;show();
    const consent=check(right,"I can publish this design publicly and have checked the title and credit for private details.","globalConsent",false);
    tell("Only the title, print code and credit are included. Credit the original artist when remixing. Stop sharing from Global.");
    action(actions,"Publish for one hour",()=>{
      if (!state.connected || !state.board || state.board.current) return tell("Connect to Global and clear your open page first.");
      if (!consent.checked || !validName(name.value) || !credit.value.trim()) return tell("Check the title, artist and permission to publish.");
      return commit("global-publish",{title:prefix+name.value.trim(),body:"MeshTor print 1\n"+selected+"\n"+credit.value.trim(),public:true},()=>{
        dialog.close();el("publicReader").scrollIntoView({block:"nearest"});
      });
    },"primary","publishPrint");
  }
  function offered(item) {
    return item.title.startsWith(prefix) && item.total<=256 && !item.origin && !item.image;
  }
  function filterOffers() {
    const rows=[...el("publicList").children], toggle=el("onlyPrints");
    toggle.hidden=!rows.some(r=>r.hasAttribute("data-print-offer"));
    if (toggle.hidden) filter=false;
    for(const row of rows) row.hidden=filter && !row.hasAttribute("data-print-offer");
    toggle.textContent=filter?"Show all pages":"Show prints only";
    toggle.setAttribute("aria-pressed",String(filter));
  }
  el("onlyPrints").onclick=()=>{filter=!filter;filterOffers();};
  function clearReceived() {
    const box=el("receivedPrint");box.replaceChildren();box.hidden=true;
  }
  function received(item) {
    const box=el("receivedPrint");
    if (!box.hidden || !item.complete || item.invalid || !offered(item)) return;
    const lines=el("publicText").textContent.split("\n");
    if (lines.length!==3 || lines[0]!=="MeshTor print 1" || !press.decode(lines[1]) ||
        !lines[2].trim() || lines[2].length>22 || /[\u0000-\u001f\u202a-\u202e\u2066-\u2069]/.test(lines[2])) return;
    mountPrint(box,[item.title.slice(prefix.length),lines[2],lines[1]]);
    box.hidden=false;
  }

  function render(s,device) {
    const pin=el("openStudio");
    if (!s.clubPin || s.access?.[1]) pin.querySelector(".seal")?.remove();
    else if (pin.dataset.stamp!==s.clubPin || !pin.querySelector(".seal")) {
      pin.querySelector(".seal")?.remove();tiles(pin,s.clubPin);pin.dataset.stamp=s.clubPin;
    }
    const cards=device?{}:s.cards||{}, layout=device?null:s.localFront||cards.front;
    const key=JSON.stringify([device,s.generation,s.doc?.version,s.access,layout,cards,
      layout?.links.map(n=>s.doc?.pages[n]?.label),s.doc?.pages[layout?.feature]]);
    if (key===last) return;
    last=key;
    const host=el("club"), banner=el("handBanner"), emblem=el("houseMark");
    host.replaceChildren();banner.replaceChildren();emblem.replaceChildren();
    const art=!s.access?.[1] && layout?.template!=="plain";
    banner.hidden=!art || !tiles(banner,layout?.banner,24);
    emblem.hidden=!art || !tiles(emblem,layout?.emblem);
    if (layout) document.body.dataset.template=layout.template;
    else delete document.body.dataset.template;
    for (const k in sections) {
      el(k).style.order=layout ? layout.order.indexOf(k)+1 : "";
      el(k).classList.toggle("tucked",!!layout?.hide.includes(k) && ["club","library","directory","publicPages"].includes(k));
    }
    for (const [id,key] of [["toSites","library"],["toPeers","directory"]])
      el(id).classList.toggle("tucked",el(key).classList.contains("tucked"));
    if (layout?.links.length) {
      const nav=elem("nav","clubNav");
      nav.dataset.navigation=layout.navigation;
      for(const name of layout.links) {
        const page=s.doc?.pages[name];
        if(page) action(nav,page.label,()=>openPage(name),"link");
      }
      if(nav.children.length) host.append(nav);
    }
    const story=s.doc?.pages[layout?.feature];
    if (story) {
      const article=add(host,elem("article","clubStory"));
      add(article,elem("h2","",story.label),elem("p","",story.body));
      action(article,layout.feature,()=>openPage(layout.feature),"link");
    }
    if (cards.profile) {
      const card=cards.profile;
      const block=add(host,elem("div","hostCard"));
      const portrait=add(block,elem("div","portrait"));tiles(portrait,card.avatar);
      if (!s.access?.[1]) press.paint(portrait,press.decode(card.code));
      const about=add(block,elem("div"));
      add(about,elem("strong","","Host · @"+card.name),elem("span","",card.status),elem("p","",card.bio));
      action(block,"Try print",()=>press.use(card.code,true),"link");
    }
    if (cards.challenge) {
      const task=cards.challenge;
      const block=add(host,elem("div","clubTask"));
      tiles(block,task.art);
      const text=add(block,elem("div"));
      add(text,elem("strong","","Print challenge · "+task.title),elem("p","",task.prompt),elem("small","",brief(task)));
      action(block,"Try challenge",()=>{press.open();open("claim");},"","tryChallenge");
    }
    if (cards.gallery) {
      add(host,elem("h2","","Club prints"));
      const wall=add(host,elem("div","printWall"));
      for(const entry of cards.gallery) mountPrint(wall,entry);
    }
    host.hidden=!host.children.length;
  }
  const panels={shelf,desktop,people,front,gallery,challenge,claim,global:globalOffer};
  for(const id in panels) el(id+"Tab").onclick=()=>open(id);
  return {render,leave,offered,filterOffers,received,clearReceived,brief};
})();
