// A playable example, embedded only in the separate, offline club preview.
{
  const harbor="print1-000110-aa381b", night="print1-112001-ffc270", leaves="print1-220210-d5e87f";
  const flag="0111111001333310013331000133331001111110010000000100000011100000";
  const bird="0001110000123110001223331122221012211210011221000001100000100100";
  const ticket="0000000011111111133333310313113013333331133313311111111100000000";
  const club={
    front:{template:"gazette",banner:"",emblem:flag,navigation:"links",feature:"",hide:[],
           links:["wharf.mesh","press.mesh","swap.mesh"],
           order:["club","pages","library","bundle","reading","directory","publicPages"]},
    profile:{name:"Mara",status:"At the letterpress",bio:"I keep the keys to the print room. Come by after the six o’clock boat.",
             code:harbor,avatar:bird},
    gallery:[["First crossing","Mara",harbor],["Platform nine","Kit",night],["Under glass","Cleo",leaves]],
    challenge:{title:"Night passage",prompt:"Make a ticket for the last ferry. Pick Midnight paper and an ink you can read in the dark.",
               art:ticket,rule:0,choice:1}
  };
  const pages={
    "wharf.mesh":{label:"At the wharf",body:"We meet on the steps by the red railing. If it rains, try the old ticket office under the clock."},
    "press.mesh":{label:"Print room",body:"The press takes a sheet the size of a postcard. Bring a sketch, a clean apron and an idea for next month’s stamp."},
    "swap.mesh":{label:"Saturday swap",body:"Bring two copies. Leave one on the table for the next person. If you borrow a design, put the artist’s name next to yours."}
  };
  for(const [kind,item] of Object.entries(club)) {
    const [name,label]=cardPages[kind];
    pages[name]={label,body:JSON.stringify(item)};
  }
  const doc={title:"Ferry Club",intro:"A little print room in the old ticket office. Issue 07  /  The night boats",color:"amber",pages};
  records.push({id:"ferry",name:doc.title});
  demoPages.set("ferry",doc);
  cardsById.set("ferry",club);
  demo.studio.looks.web=harbor;
  drawer.prints={"Red sail":harbor,"Night train":night};
  Object.assign(demo,{active:"ferry",doc,board:null,web:false,owner:false});
  role.hidden=false;
  role.textContent="Edit as owner";
}
