// Only included in the standalone wireframe. No browser storage or networking.
const example = {title:"Orchard",intro:"Welcome to the community garden.",color:"amber",
                 pages:{"garden.mesh":{label:"Garden",body:"Soil moisture 42% · Next watering at dusk"}}};
const records = [{id:"local",name:"Orchard"}];
const directory = [{id:"example",name:"Workshop",locked:false}];
const localPrints = new Map();
const drawer={prints:{},people:{},badges:{},pin:"",home:null};
let desktop=null,publicDemo=null;
const localFronts = new Map(), cardsById=new Map();
const localKey=()=>demo.active+(demo.owner?"":"-visitor");
const cardPages={profile:["profile.mesh","Host profile"],front:["layout.mesh","Front page layout"],
  gallery:["gallery.mesh","Club print gallery"],challenge:["challenge.mesh","Print challenge"]};
const drawerState=()=>structuredClone({drawer,desktop,revision:demo.revision});
const demoPages = new Map([["local",example]]);
const role = $("visitorPreview");
const demo = {theme:themes[0][0],themes,generation:1,active:"global",mode:"global",globalPeers:3,peers:1,
              studio:{looks:{},collect:false,earned:[],pin:""},localLook:"",revision:0,
              ready:true,connected:true,web:true,records,directory,alias:"",start:"home.mesh"};
const edits = new Map(), offered = new Map();
demo.stacks = {active:"",items:Object.entries(designs).map(([id,v])=>({
  id,name:v.name,installed:true,parts:[...Object.keys(v.looks||{}),...(v.desktop?["desktop"]:[]),...(v.front?["front"]:[]),
    ...Object.keys(v.plugins||{}).filter(k=>Object.keys(v.plugins[k]).length)]
}))};
function resetPreview() {
  demo.mode = $("demoMode").value;
  demo.base = {global:"Global",private:"Private",offline:"Offline LAN"}[demo.mode];
  demo.doc = {title:demo.base,color:"amber",pages:{},intro:{
    global:"Start your own Internet, join friends or browse onion sites.",
    private:"Global is off. Create a private Internet or use an invitation.",
    offline:"Connect to a host on your local network. Peers can see local IP addresses."
  }[demo.mode]};
  demo.active="global";
  demo.localLook="";
  demo.board = demo.mode === "global" ? {items:[],subscriptions:[]} : null;
  demo.owner=false;
  role.hidden=true;
  demo.web=demo.mode!=="offline";
  demo.generation++;
}
resetPreview();
$("demoMode").onchange=()=>{resetPreview();refresh();};
role.onclick=()=>{
  demo.owner=!demo.owner;
  demo.localLook=localPrints.get(demo.active+(demo.owner?"":"-visitor"))||"";
  role.textContent=demo.owner?"View as visitor":"Back to owner";
  demo.generation++;
  refresh();
};
$("palette").onclick=()=>{
  demo.theme = themes[(themes.findIndex(([key])=>key===demo.theme)+1) % themes.length][0];
  refresh();
};
async function api(action,d={}) {
  switch(action) {
    case "state": {
      const pack=designs[demo.stacks.active], cards={...cardsById.get(demo.active)};
      if (pack?.front && !cards.front) cards.front=pack.front;
      for (const k of ["challenge","gallery"])
        if (pack?.plugins?.[k] && !cards[k]) cards[k]=pack.plugins[k];
      return structuredClone({...demo,cards,offered:offered.get(demo.active)||"",stamps:pack?.plugins?.stamps,
      localFront:demo.active==="global"?drawer.home:localFronts.get(localKey())||null,
      clubPin:drawer.badges[drawer.pin]||""});
    }
    case "select-stack": {
      edits.set(demo.stacks.active,{studio:demo.studio,desktop});
      demo.stacks.active=d.id;
      const pack=designs[d.id], saved=edits.get(d.id);
      demo.studio=saved?.studio||{looks:{...pack?.looks},collect:false,earned:[],pin:""};
      desktop=saved?saved.desktop:structuredClone(pack?.desktop||null);
      demo.revision++;
      break;
    }
    case "share-stack":
      offered.set(demo.active,d.design);
      if (d.design) demo.doc.pages["design.mesh"]={label:"Design stack",body:"design1-"+d.design};
      else delete demo.doc.pages["design.mesh"];
      break;
    case "open-drawer":return drawerState();
    case "desktop-print":desktop=d.item;demo.revision++;return drawerState();
    case "drawer": {
      const {slot,name,item}=d;
      if (slot==="home") drawer.home=item;
      else if(slot==="pin") drawer.pin=name;
      else if(d.remove) {
        delete drawer[slot][name];
        if(slot==="badges" && drawer.pin===name) drawer.pin="";
      } else {
        if(!Object.hasOwn(drawer[slot],name) && Object.keys(drawer[slot]).length>={prints:24,people:8,badges:32}[slot])
          throw new Error("Make room in your collection first.");
        Object.defineProperty(drawer[slot],name,{value:d.task?.art||item,configurable:true,enumerable:true});
      }
      demo.revision++;return drawerState();
    }
    case "local-front":localFronts.set(localKey(),d.item);break;
    case "share-card": {
      const [name,label]=cardPages[d.kind];
      if (!demo.owner || demo.doc.pages[name] && demo.doc.pages[name].label!==label)
        throw new Error("This page is already in use.");
      demo.doc.pages[name]={label,body:JSON.stringify(d.item)};
      cardsById.set(demo.active,{...cardsById.get(demo.active),[d.kind]:d.item});break;
    }
    case "global-publish": {
      if(!d.title.startsWith("Print · ") || !d.public) throw new Error("Publishing needs the running OS.");
      const total=new TextEncoder().encode(d.body).length;
      const offer={id:"preview-print",title:d.title,sources:1,total};
      publicDemo=d.body;
      demo.board.items=[offer];
      demo.board.current={...offer,prefix:total,received:total,complete:true,contributors:1,sharing:true};break;
    }
    case "global-read":return {id:d.id,prefix:demo.board.current.total,text:publicDemo};
    case "global-clear":demo.board.current=null;break;
    case "global-share":demo.board.current.sharing=d.enabled;break;
    case "global-fetch": {
      const item=demo.board.items[0];
      demo.board.current={...item,prefix:item.total,received:item.total,complete:true,contributors:1};break;
    }
    case "appearance": demo.theme=d.theme;break;
    case "studio": {
      const {target,code,collect,pin,source} = d;
      const book = demo.studio;
      if (target==="album") Object.assign(book,{collect,pin});
      else if (target==="clear-album") Object.assign(book,{collect:false,earned:[],pin:""});
      else {
        for (const app of target==="set" ? ["web","chat","mail","tools"] : [target]) {
          if (code) book.looks[app]=code;
          else delete book.looks[app];
        }
        if (code && book.collect) book.earned=[...new Set([...book.earned,...press.awards(target,code,source)])];
      }
      demo.revision++;
      break;
    }
    case "local-look": localPrints.set(demo.active+(demo.owner?"":"-visitor"),d.code);demo.localLook=d.code;break;
    case "share-look":
      if (demo.doc.pages["style.mesh"] && demo.doc.pages["style.mesh"].label!=="Internet style")
        throw new Error("You already have a different style.mesh page.");
      demo.doc.pages["style.mesh"]={label:"Internet style",body:d.code};break;
    case "remove":
      for(const [kind,[page]] of Object.entries(cardPages))
        if(page===d.name && cardsById.has(demo.active)) delete cardsById.get(demo.active)[kind];
      delete demo.doc.pages[d.name];break;
    case "switch":
    case "join":
    case "create":
      if (d.id==="global") {resetPreview();break;}
      demo.active=d.id||"sample-"+records.length;
      demo.board=null;
      if(action==="create") demoPages.set(demo.active,{title:d.title,color:d.color,intro:"Welcome to "+d.title+".",pages:{}});
      demo.owner=demoPages.has(demo.active);
      role.hidden=!demo.owner;
      role.textContent="View as visitor";
      demo.localLook=localPrints.get(demo.active+(demo.owner?"":"-visitor"))||"";
      demo.doc=demoPages.get(demo.active)||{...structuredClone(example),title:"Workshop"};
      if (action==="create" && d.design) await api("share-stack",d);
      if (!records.some(r=>r.id===demo.active))records.push({id:demo.active,name:demo.doc.title});
      demo.web=false;demo.generation++;break;
    case "invite":return {token:"Preview only. No invitation generated."};
    case "addresses":return {ips:[]};
    case "preferences":
      demo.web=!!d.web;
      if(d.color) Object.assign(demo.doc,{title:d.alias||demo.base,intro:d.intro,color:d.color});
      break;
    case "edit":Object.assign(demo.doc,{title:d.title,intro:d.intro,color:d.color});break;
    case "put":demo.doc.pages[d.name]={label:d.label,body:d.body};break;
    default:throw new Error("This action needs the running OS.");
  }
  return {};
}
