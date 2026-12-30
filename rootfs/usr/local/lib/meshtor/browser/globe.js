// Static orthographic illustration. No location, network or peer data.
function drawGlobe(standard) {
  const c = document.getElementById("globe").getContext("2d");
  const ink = standard ? "#6de4c0" : "#ff6a1f";
  const light = standard ? "#dbfff6" : "#ffd699";
  const deep = standard ? "#103945" : "#49170c";
  const rad = Math.PI / 180;
  const circle = (x,y,r,fill) => {
    c.beginPath(); c.arc(x,y,r,0,2*Math.PI); c.fillStyle=fill; c.fill();
  };
  const stroke = (points, color, width=1) => {
    c.beginPath();
    for (const point of points) c.lineTo(...point);
    c.strokeStyle=color; c.lineWidth=width; c.stroke();
  };
  c.clearRect(0,0,1080,620);
  c.save();
  c.translate(540,308);
  c.rotate(-14*rad);
  let seed=3541;
  const random=() => (seed=seed*16807%2147483647)/2147483647;
  for(let i=0;i<260;i++){
    const x=random()*1040-520, y=random()*660-330;
    c.globalAlpha=random()*.74;
    stroke([[x,y],[x+random()*7,y-2]],ink,random()*3+.5);
  }
  c.globalAlpha=1;
  const halo=c.createRadialGradient(0,0,195,0,0,306);
  halo.addColorStop(0,ink+"6a"); halo.addColorStop(1,ink+"00");
  circle(0,0,306,halo);
  for(const [r,alpha,dash] of [[249,"55",[2,6]],[234,"42",[]],[267,"7a",[1,18]]]){
    c.setLineDash(dash);
    c.beginPath(); c.arc(0,0,r,0,Math.PI*2);
    c.strokeStyle=ink+alpha; c.lineWidth=2; c.stroke();
  }
  c.setLineDash([]);
  const ball=c.createRadialGradient(60,-45,6,0,0,221);
  ball.addColorStop(0,standard?"#071920":"#10090a"); ball.addColorStop(.86,deep);
  ball.addColorStop(.98,standard?"#195658":"#832907"); ball.addColorStop(1,ink);
  circle(0,0,221,ball);
  const project=(lon,lat)=>{
    const a=(lon-16)*rad, b=lat*rad;
    const x=Math.sin(a)*Math.cos(b), z=Math.cos(a)*Math.cos(b), y=Math.sin(b);
    return [220*x,220*(z*.31-y*.951),.951*z+.31*y];
  };
  // Simplified outlines sampled into a dot matrix, clipped to the visible hemisphere.
  const land=[
    [[-17,15],[-10,32],[10,37],[25,32],[34,30],[44,12],[51,12],[43,0],[40,-14],[31,-31],[19,-35],[12,-19],[9,3],[-4,4],[-15,10]],
    [[-9,36],[-10,43],[0,44],[-5,48],[10,54],[25,55],[27,62],[16,57],[8,58],[17,68],[30,71],[44,66],[66,72],[102,79],[145,71],[155,55],[126,37],[120,20],[104,6],[91,21],[76,7],[66,24],[52,26],[55,16],[45,13],[35,31],[26,37],[21,36],[13,45],[17,39],[9,43],[3,42]],
    [[-10,50],[-6,59],[-1,58],[1,51]],[[-54,59],[-71,74],[-51,83],[-19,81],[-20,69]],
    [[-81,10],[-65,12],[-48,1],[-35,-6],[-48,-24],[-68,-54],[-73,-31],[-79,-5]],
    [[-117,67],[-63,76],[-51,47],[-66,44],[-81,25],[-89,21],[-103,31]],
    [[45,-25],[44,-16],[50,-12],[49,-23]],[[128,-12],[140,-14],[154,-31],[119,-37],[114,-21]]
  ];
  function contains(poly,x,y) {
    let hit=false;
    for(let i=0,j=poly.length-1;i<poly.length;j=i++){
      const [a,b]=poly[i], [d,e]=poly[j];
      if ((b>y)!==(e>y) && x<(d-a)*(y-b)/(e-b)+a) hit=!hit;
    }
    return hit;
  }
  for (let k=-90;k<=90;k+=15) {
    for (const meridian of [true,false]) {
      let path=[];
      for(let i=-180;i<=180;i+=2){
        if(meridian && Math.abs(i)>90) continue;
        const [x,y,z]=meridian?project(k+16,i):project(i+16,k);
        if(z>0) path.push([x,y]);
        else if(path.length){stroke(path,ink+"45");path=[];}
      }
      stroke(path,ink+"45");
    }
  }
  for(let lat=-80;lat<86;lat+=1.9){
    for(let lon=-130;lon<160;lon+=1.9/Math.cos(lat*rad)){
      const [x,y,z]=project(lon,lat);
      if(z<.08 || !land.some(poly=>contains(poly,lon,lat))) continue;
      c.globalAlpha=.48+.51*random();
      circle(x,y,1.2+z*1.15,random()>.76?light:ink);
    }
  }
  c.globalAlpha=1;
  for(const [a,b,height] of [
    [[-72,41],[-1,51],105],[[-1,51],[78,21],87],[[-1,51],[8,9],51],
    [[-43,-18],[8,9],76],[[8,9],[78,21],80],[[78,21],[103,50],55],
    [[8,9],[31,-23],46],[[78,21],[31,-23],105]
  ]) {
    const [x,y]=project(...a), [u,v]=project(...b);
    c.beginPath();c.moveTo(x,y);c.quadraticCurveTo((x+u)/2,(y+v)/2-height,u,v);
    c.strokeStyle=light+"b0";c.lineWidth=1.6;c.stroke();
    for(const [i,j] of [[x,y],[u,v]]){
      circle(i,j,14,ink+"33");circle(i,j,7,ink);circle(i,j,3.6,"#fff9e7");
    }
  }
  c.beginPath();c.ellipse(0,5,399,66,-.12,-1,4.11);
  c.strokeStyle=ink+"bb";c.lineWidth=2;c.stroke();
  circle(365,-12,6,ink);circle(365,-12,3,light);
  c.restore();
}
