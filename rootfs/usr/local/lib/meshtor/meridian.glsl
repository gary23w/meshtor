// Meridian · four stages compiled from one GL 3.3 source.
uniform vec2 view; // scene seconds and aspect
#ifdef STORM
uniform int mirrorPass;
#endif
#ifdef ARCADE
uniform vec4 pilot; // world x, altitude, bank, distance
#endif
float hash(float v) {
    vec3 q = fract(vec3(v, v+7.1, v)*vec3(.1031,.1030,.0973));
    q += dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}
float roll(float t) { return .086*sin(t*.78)+.037*sin(t*1.41); }
mat2 rotate(float a) {
    float c=cos(a), s=sin(a);
    return mat2(c,s,-s,c);
}
#ifdef DROP_VERTEX
// Only this pass reads the dynamic instance buffer.
layout(location=0) in vec2 point;
layout(location=3) in vec4 drop;
layout(location=4) in vec4 drift;
uniform float aspect;
out vec3 pigment, streak;
flat out float strength;
void main() {
    vec3 p=drop.xyz;
    p.xy+=point.y*drop.w*(vec2(drift.x,1.)-.38*p.xy/max(p.z,2.));
    p.x+=point.x*max(.005,p.z*.0012);
    pigment=mix(vec3(.33,.72,1.),vec3(1.,.62,.28),smoothstep(.78,1.,drift.z));
    strength=drift.y*(.65+.35*drift.w);
    streak=vec3(point,p.z);
    gl_Position=vec4(p.x*1.72/aspect,p.y*1.72,p.z*1.00025-.26,p.z);
}
#endif
#ifdef DROP_SURFACE
in vec3 pigment, streak;
flat in float strength;
out vec4 color;
void main() {
    float z=max(streak.z,.1);
    float tail=(1.-abs(streak.x))*(1.-streak.y);
    float alpha=tail*strength*(.12+.33*exp(-.09*z))*smoothstep(.65,2.,z);
    color=vec4(pigment,alpha);
}
#endif
#ifdef VERTEX
layout(location=0) in vec3 point;
layout(location=1) in vec3 normal;
layout(location=2) in vec4 surface;
uniform int groupID;
#ifdef ARCADE
uniform vec4 objects[48]; // position in player space, spin
#endif
out vec3 pigment, eye, uvw;
flat out vec3 norm;
flat out float key;
flat out int mat;

void main() {
    float t=view.x;
    float distanceRun = 54.*t + 44.*sin(t*.23);
#ifdef ARCADE
    distanceRun = pilot.w;
#endif
    float id=float(gl_InstanceID);
    float block=floor(distanceRun/48.)+id-1.;
    float lane=3.7*sin(t*.86)+.78*sin(2.1*t);
    float lean=cos(.86*t);
    vec3 p=point, n=normal;
    pigment=surface.rgb;
    mat=int(surface.a+.5);
    key=id;
#ifdef STORM
    // Clip the reflected solids before shading so both views are opaque.
    gl_ClipDistance[0]=1.;
#endif
    if(groupID==0) {
        // All vertices of one building use the same block seed.
        float row=floor((abs(p.x)-10.)/23.);
        key=block*117.+row*9.+floor(p.z/16.)+4.*sign(p.x);
        if(mat==3 || mat==4) {
            float h=hash(key);
            // Break out of the high-rise canyon into a lower harbour.
            // Use world blocks, so the skyline never changes as it passes.
            float skyline=smoothstep(-.7,.44,cos(block*.263+row*.37));
            float tower=mix(6.5+row*1.4,11.+(h*h)*41.+row*12.,skyline);
            p.y=p.y*tower-17.;
            if(mat==3) pigment*=.64+.55*h;
            else if(hash(key+62.)>.65) pigment=vec3(.91,.17,.6);
        }
        p.z+=block*48.-distanceRun;
        uvw=vec3(p.xy,p.z+distanceRun);
    } else {
#ifdef ARCADE
        if(groupID==1) {
            mat2 turn=rotate(pilot.z);
            p.xy=turn*p.xy;
            n.xy=turn*n.xy;
            p*=.72;
            p+=vec3(pilot.xy,8.4);
            if(mat==2) pigment*=.94+.06*cos(38.*t);
            if(mat==0) mat=5;
        } else {
            vec4 obj=objects[gl_InstanceID];
            mat2 turn=rotate(obj.w);
            p.xy=turn*p.xy;
            n.xy=turn*n.xy;
            p+=obj.xyz+vec3(0.,0.,8.4);
        }
#else
        if(groupID==1) {
            // The camera follows the glider with a small phase lag.
            float bank=-.32*lean-.095*cos(t*2.1);
            p.xy=rotate(bank)*p.xy;
            n.xy=rotate(bank)*n.xy;
            p.xz=rotate(-lean*.095)*p.xz;
            p+=vec3(lane,1.47+.16*sin(t*3.3),8.4+.7*sin(t*.85));
            if(mat==2) pigment*=.91+.09*cos(38.*t);
            if(mat==0) mat=5;
        } else {
            float r=hash(id);
            float side=mod(id,2.)<1.?-1.:1.;
            bool racing=mod(id,6.)<1.;
            float z=mod(id*59.+r*121.-(racing?21.:37.+r*45.)*t,910.)-16.;
            p*=racing?.80:.54;
            float x=side*(racing?6.6:13.8+r*32.);
            float y=racing?1.1:4.+hash(id+8.)*28.;
#ifdef STORM
            // Separate the additional fleets into upper express lanes.
            float tier=floor(id/96.);
            y+=tier*(racing?5.4:9.);
            x+=side*tier*(racing?3.:6.);
#endif
            p+=vec3(x,y+.3*sin(id+t*2.),z);
            if(mat==2 && r>.35) pigment=vec3(1.,.15,.09);
        }
#endif
        uvw=p;
    }
#ifdef STORM
    if(mirrorPass!=0) {
        gl_ClipDistance[0]=(mat==1) ? -1. : uvw.y;
        p.y=-p.y;
    }
#endif
#ifdef PATROL
    // Aim down the flight path. Translation only, so both lasers converge
    // on the same vanishing point independently of lateral movement.
    p-=vec3(pilot.x,pilot.y+1.85,0.);
#else
    // A continuous curved route, with the eye looking into each turn.
    float bend=sin(p.z*.011+distanceRun*.011)-sin(distanceRun*.011);
    p.x+=12.*bend-p.z*.075*cos(distanceRun*.011);
    p.y+=2.5*(sin(p.z*.014+t*.79)-sin(t*.79));
#ifdef ARCADE
    p-=vec3(pilot.x*.72,3.84,0.);
    p.xy=rotate(-pilot.z*.14)*p.xy;
#else
    p-=vec3(3.3*sin((t-.22)*.86),3.32+.34*cos(.61*t),0.);
    p.xy=rotate(roll(t))*p.xy;
#endif
#endif
    eye=p;
    norm=n;
#ifdef ARCADE
    float focal=1.68;
#else
    float focal=1.68+.095*sin(.62*t);
#endif
    gl_Position=vec4(p.x*focal/view.y, p.y*focal+.065*p.z, p.z*1.00025-.26, p.z);
}
#endif
#ifdef SURFACE
#ifdef STORM
uniform sampler2D wetRoad;
#endif
in vec3 pigment, eye, uvw;
flat in vec3 norm;
flat in float key;
flat in int mat;
out vec4 color;
float stripe(float d, float width) {
    float aa=max(.002,fwidth(d)*.65);
    return 1.-smoothstep(width-aa,width+aa,abs(d));
}
void main() {
    float z=max(eye.z,.1);
    vec3 dir=normalize(eye);
    vec3 n=faceforward(norm,dir,norm);
    vec3 result=pigment;
    vec3 sun=normalize(vec3(.44,.24,1.));
    float rim=pow(max(0.,1.+dot(dir,n)),3.);
    float light=max(dot(n,sun),0.);
    if(mat==2 || mat==4) {
        result*=1.28;
    } else if(mat==1) {
        float x=abs(uvw.x);
        float v=uvw.z;
        float night=.55+.45*sin(v*.021);
        float ridge=hash(floor(v*2.))*hash(floor(x*6.)+floor(v*2.)*8.);
        float blue=pow(clamp(x/9.,0.,1.),5.)*(.32+.35*night);
        float line=stripe(x-7.9,.08)+.75*stripe(x-3.05,.06)*step(5.,mod(v,8.));
        float slot=stripe(mod(v+4.,8.)-4.,.035);
        result=vec3(.067,.09,.145)+blue*vec3(.04,.75,1.);
        result+=vec3(.51,.17,.13)*exp(-.17*abs(uvw.x-2.8))*(.3+.55*ridge);
        result+=vec3(.17,.49,.68)*line+vec3(.04,.07,.08)*slot;
        float lightBar=mod(v-19.,48.)/48.;
        result+=vec3(.74,.20,.04)*pow(max(1.-lightBar,0.),8.)*(.3+ridge);
#ifdef ARCADE
        float shadow=length(vec2(uvw.x-pilot.x,(eye.z-8.4)*.76));
#else
        float shadow=length((uvw.xy*vec2(1.,0.)-vec2(3.7*sin(view.x*.86)+.78*sin(2.1*view.x),0.))
                            +vec2(0.,(eye.z-8.4-.7*sin(view.x*.85))*.76));
#endif
        result*=.28+.72*smoothstep(.3,2.7,shadow);
        result+=vec3(.03,.55,.98)*exp(-abs(x-8.6)*3.);
#ifdef STORM
        // The second camera shares the bank and road curvature. Break up
        // its projection with world-space ripples and a rough reflection.
        vec2 pixel=1./vec2(textureSize(wetRoad,0));
        float surfaceWave=sin(v*12.+sin(x*7.3)+view.x*6.)+sin(x*17.-v*4.5+view.x*4.);
        vec2 pos=gl_FragCoord.xy*pixel+pixel*vec2(.9*surfaceWave,2.4*surfaceWave+ridge);
        vec3 glossy=vec3(0.);
        for(int j=-3;j<=3;j++)
            glossy+=texture(wetRoad,pos+pixel*vec2(.45,float(j)*(1.+ridge))).rgb;
        float grazing=pow(1.-abs(dir.y),2.);
        result=result*.82+glossy*(.045+.087*grazing);
        result+=vec3(.08,.19,.32)*ridge*stripe(surfaceWave,.06);
#endif
    } else if(mat==3) {
        vec2 p=vec2(abs(n.z)>.5?uvw.x:uvw.z,uvw.y);
        vec2 grid=p*vec2(.81,.63);
        vec2 cell=abs(fract(grid)-.5);
        float id=dot(floor(grid),vec2(1.,41.))+key*120.;
        float signal=hash(id);
        vec3 lamp=mix(vec3(.09,.73,1.),vec3(1.,.55,.26),step(.57,hash(key+20.)));
        float winding=step(.65,signal)*step(cell.x,.34)*step(cell.y,.24);
        winding*=1.-smoothstep(.24,1.3,fwidth(grid.x));
        result=pigment+vec3(.04,.055,.11)+light*vec3(.39,.18,.16);
        result+=vec3(.14,.05,.085)*rim;
        result+=lamp*winding*(.37+.55*hash(id+3.))*step(abs(n.y),.1);
        result+=vec3(.045,.03,.07)*step(.455,cell.x);
    } else {
        vec3 reflection=reflect(dir,n);
        float shine=pow(max(0.,dot(reflection,sun)),18.);
        result=pigment*(.39+.37*max(n.y,0.)+light*.46);
        result+=vec3(.94,.28,.09)*light*.45+rim*vec3(.17,.22,.42);
        result+=shine*vec3(.95,.63,.28);
        if(mat==5) result+=vec3(.09,.27,.36)*(.25+.75*rim);
    }
    float mist=1.-exp(-z*.0036);
    vec3 haze=mix(vec3(.48,.20,.36),vec3(.97,.42,.24),.5+.5*dir.x);
#ifdef STORM
    haze=mix(vec3(.07,.18,.34),vec3(.59,.18,.23),smoothstep(-.15,.9,dir.x));
    result*=vec3(.86,.93,1.);
#endif
#ifdef PATROL
    haze=vec3(.07,.12,.34);
#endif
    color=vec4(mix(result,haze,mist),1.);
}
#endif
#ifdef SCREEN
out vec2 uv;
void main() {
    uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position=vec4(2.*uv-1.,0.,1.);
}
#endif
#ifdef COMPOSITE
in vec2 uv;
uniform sampler2D city;
out vec4 color;
#ifdef STORM
float clouds(vec2 q) {
    vec2 i=floor(q), f=fract(q);
    f=f*f*(3.-2.*f);
    float h=i.x+137.*i.y;
    return mix(mix(hash(h),hash(h+1.),f.x),mix(hash(h+137.),hash(h+138.),f.x),f.y);
}
vec3 front(vec2 ray) {
    // Fractal storm fronts move at distinct speeds over a crescent moon.
    vec2 p=ray-vec2(.26+.18*sin(view.x*.2),.50);
    float d=length(p);
    vec3 sky=mix(vec3(.23,.33,.51),vec3(.013,.02,.087),smoothstep(0.,.84,ray.y));
    vec2 star=ray*156.;
    sky+=vec3(.51,.79,1.)*step(.985,hash(dot(floor(star),vec2(143.,1.))))*
         (1.-smoothstep(.02,.2,length(fract(star)-.5)));
    float halo=exp(-12.*abs(d-.35));
    float edge=smoothstep(.328,.35,length(p-vec2(.074,.044)));
    vec3 disk=vec3(.065,.09,.19)+vec3(.55,.83,.96)*edge;
    sky=mix(sky,disk,1.-smoothstep(.347,.352,d))+halo*vec3(.16,.35,.61);
    vec2 q=ray*vec2(2.8,6.7)+vec2(view.x*.16,.13*sin(view.x*.48));
    float w=.54, mass=0.;
    for(int i=0;i<6;i++) {
        mass+=w*clouds(q);
        q=mat2(1.68,-1.14,1.14,1.68)*q+vec2(4.,.08*view.x);
        w*=.51;
    }
    float backlight=pow(max(0.,sin(view.x*.94+ray.x*.96)),8.);
    vec3 cloud=mix(vec3(.23,.42,.56),vec3(.019,.039,.114),smoothstep(.54,.93,mass));
    cloud+=vec3(.26,.18,.47)*backlight*(.2+.8*halo);
    return mix(sky,cloud,smoothstep(.45,.68,mass));
}
#endif
vec3 sky(vec2 ray) {
#ifdef STORM
    return front(ray);
#elif defined(PATROL)
    // A tilted belt passes behind the planet on the upper half of its orbit.
    vec2 p=ray-vec2(.95,.69)+pilot.xy*.012;
    float d=length(p);
    vec3 base=vec3(.012,.018,.064);
    vec2 field=ray+pilot.xy*.006;
    float dust=field.y-.29*field.x+.16*sin(field.x*3.+field.y*2.);
    base+=vec3(.16,.046,.24)*exp(-3.*abs(dust));
    for(int i=0;i<2;i++) {
        vec2 s=(field+float(i)*.007*pilot.xy)*(i==0?112.:53.);
        float star=hash(dot(floor(s),vec2(137.,401.)));
        base+=vec3(.7,.88,1.)*step(.975,star)*
            (1.-smoothstep(.025,.23,length(fract(s)-.5)));
    }
    vec2 q=rotate(.36)*p;
    float r=length(q*vec2(1.,5.4));
    float ring=smoothstep(1.04,1.08,r)*(1.-smoothstep(1.52,1.56,r));
    vec3 belt=vec3(.50,.58,1.)*(.72+.13*sin(100.*r)+.09*sin(42.*r));
    vec3 planet=vec3(.016,.027,.10)+vec3(.13,.26,.57)*
        max(0.,.51+.56*p.x+.7*p.y+.16*sin(q.y*62.+p.x*p.x*3.));
    base=mix(base,planet,1.-smoothstep(.856,.862,d));
    base+=vec3(.17,.53,1.)*exp(-25.*abs(d-.86))*(.68+.45*p.y);
    return mix(base,belt,ring*(q.y<0.?1.:smoothstep(.856,.862,d)));
#else
    float h=max(ray.y,0.);
    vec3 base=mix(vec3(.96,.36,.24),vec3(.29,.105,.37),smoothstep(-.05,.43,h));
    base=mix(base,vec3(.008,.023,.092),smoothstep(.20,.91,h));
    vec2 sun=ray-vec2(.15+.19*sin(view.x*.24),.42);
    float radius=length(sun);
    base+=vec3(.57,.29,.095)*exp(-radius*3.);
    float disk=1.-smoothstep(.302,.305,radius);
    float band=step(.17,fract((sun.y+.23)*22.))+step(-.055,sun.y);
    base=mix(base,mix(vec3(1.,.30,.16),vec3(1.,.98,.65),smoothstep(-.29,.2,sun.y)),
             disk*min(1.,band));
    vec2 a=ray*196.;
    base+=vec3(.58,.68,1.)*step(.997,hash(dot(floor(a),vec2(171.,2.))))*
        (1.-smoothstep(.04,.27,length(fract(a)-.5)))*smoothstep(.37,.7,h);
    return base;
#endif
}
vec3 bright(vec2 at) {
    vec3 v=texture(city,at).rgb;
    return v*smoothstep(.69,1.,max(v.r,max(v.g,v.b)));
}
void main() {
    vec4 image=texture(city,uv);
    vec2 v=uv*2.-1.;
#ifdef ARCADE
    vec2 ray=vec2(v.x*view.y,v.y-.065);
#else
    vec2 ray=rotate(-roll(view.x))*vec2(v.x*view.y,v.y-.065);
#endif
    vec3 rgb=image.rgb;
    if(image.a<1.) rgb+=sky(ray)*(1.-image.a);
    vec2 texel=1./vec2(textureSize(city,0));
    // Cross-shaped lens streak. The high-contrast emitters drive the glow.
    vec3 halo=bright(uv+texel*vec2(2.,1.))+bright(uv-texel*vec2(2.,1.))
             +bright(uv+texel*vec2(-2.,1.))+bright(uv-texel*vec2(-2.,1.));
    halo+=.5*(bright(uv+vec2(6.,0.)*texel)+bright(uv-vec2(6.,0.)*texel));
    rgb+=.094*halo;
#ifdef STORM
    // Longer flares follow horizontal banks of lamps under the canopy.
    for(int i=1;i<=6;i++) {
        vec2 stepUV=vec2(float(i*i)*1.65*texel.x,0.);
        rgb+=.024*(bright(uv-stepUV)+bright(uv+stepUV));
    }
    rgb=pow(max(vec3(0.),rgb),vec3(.97,.98,.95));
#endif
    rgb*=1.-.18*dot(v,v);
    color=vec4(rgb,1.);
}
#endif
