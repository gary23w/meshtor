// Only included in the standalone wireframe. No browser storage or networking.
const example = {title:"Orchard",intro:"Welcome to the community garden.",color:"amber",
                 pages:{"garden.mesh":{label:"Garden",body:"Soil moisture 42% · Next watering at dusk"}}};
const records = [{id:"local",name:"Orchard"}];
const directory = [{id:"example",name:"Workshop",locked:false}];
const demo = {theme:themes[0][0],themes,generation:1,active:"global",mode:"global",globalPeers:3,peers:1,
              ready:true,connected:true,web:true,records,directory,alias:"",start:"home.mesh"};
function resetPreview() {
  demo.mode = $("demoMode").value;
  demo.base = {global:"Global",private:"Private",offline:"Offline LAN"}[demo.mode];
  demo.doc = {title:demo.base,color:"amber",pages:{},intro:{
    global:"Start your own Internet, join friends or browse onion sites.",
    private:"Global is off. Create a private Internet or use an invitation.",
    offline:"Connect to a host on your local network. Peers can see local IP addresses."
  }[demo.mode]};
  demo.active="global";
  demo.board = demo.mode === "global" ? {items:[],subscriptions:[]} : null;
  demo.owner=false;
  demo.web=demo.mode!=="offline";
  demo.generation++;
}
resetPreview();
$("demoMode").onchange=()=>{resetPreview();refresh();};
$("palette").onclick=()=>{
  demo.theme = themes[(themes.findIndex(([key])=>key===demo.theme)+1) % themes.length][0];
  refresh();
};
async function api(action,d={}) {
  switch(action) {
    case "state": return structuredClone(demo);
    case "appearance": demo.theme=d.theme;break;
    case "switch":
    case "join":
    case "create":
      if (d.id==="global") {resetPreview();break;}
      demo.active=d.id||"sample";
      demo.board=null;
      demo.owner=action!=="join";
      demo.doc=structuredClone(example);
      if(action==="create")demo.doc={title:d.title,color:d.color,intro:"Welcome to "+d.title+".",pages:{}};
      if(action==="join")demo.doc.title="Workshop";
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
