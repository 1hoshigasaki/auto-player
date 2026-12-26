"use strict";
// The base as a small model: only its chunks, drawn block by block from what scan.py sends. Everything from the server is data and only ever becomes text.
// Sprites are worked out pixel by pixel with a depth buffer, so blocks meet without seams and pipes inside machines sort themselves.
window.BaseMap=(()=>{

const LEVELS=[4,8,12,16,24,32,48,64,96,128];      // Width of a block in screen pixels. Whole steps keep the pixels crisp.
const LAYERED=32;                                 // Up to this size every chunk is kept as one picture.
const SIDES=["down","up","north","south","west","east"],STEP=[[0,-1,0],[0,1,0],[0,0,-1],[0,0,1],[-1,0,0],[1,0,0]];
const RIGHT=[5,3,4,2],LEFT=[3,4,2,5];             // Which side of a block looks to the lower right and the lower left at each turn.
const AREAS=/area|room|zone|floor|hall|field|farm/i,HUES=6;
const S={section:null,base:null,world:"",dim:"",chunks:new Map(),turn:0,flat:false,level:5,focus:null,cut:null,low:0,high:0,mode:"look",off:new Set(),picked:null,over:null,
  box:null,pulse:null,tags:[],shown:false,busy:0,asked:0,turned:false,drawn:null};
const looks=new Map(),lookList=[],pictures=new Map(),atlases=new Map();
let ui=null,frame=0,timers=[],colours=null,run=0;

// Small helpers

function h(tag,more={},...inside){
  const e=document.createElement(tag);
  for(const [k,v] of Object.entries(more)){
    if(v==null||v===false) continue;
    if(k.startsWith("on")) e.addEventListener(k.slice(2),v); else if(k==="class") e.className=v; else e.setAttribute(k,v===true?"":v);
  }
  e.append(...inside.filter(x=>x!=null)); return e;
}
const pretty=name=>String(name).replace(/^.*:/,"").replace(/^(ulv|lv|mv|hv|ev|iv|luv|zpm|uv|uhv|lp|hp)_/,m=>m.toUpperCase()).replace(/[_.]+/g," ").replace(/^./,c=>c.toUpperCase());
const place=dim=>pretty(dim);
const mod=(a,b)=>(a%b+b)%b;
const spot=o=>`${o.x}, ${o.y}, ${o.z}`;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
async function ask(path,body){
  const answer=await fetch(inOffice(path),body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{}).catch(()=>{throw new Error("The office does not answer");});
  const data=await answer.json().catch(()=>null);
  if(!answer.ok) throw new Error(data&&typeof data.error==="string"?data.error:`The office answered with ${answer.status}`);
  return data;
}
function say(text,undo){
  ui.word.replaceChildren(text||"");ui.word.hidden=!text;clearTimeout(say.t);
  if(undo) ui.word.append(h("button",{type:"button",onclick:()=>{say("");undo();}},"Undo"));
  if(text) say.t=setTimeout(()=>say(""),undo?9000:5000);
}

// Space to screen. Turns go in quarter steps around the origin of the world.

const turned=(x,z,t=S.turn)=>t===0?[x,z]:t===1?[z,-x]:t===2?[-x,-z]:[-z,x];
const back=(a,b,t=S.turn)=>t===0?[a,b]:t===1?[-b,a]:t===2?[-a,-b]:[b,-a];
const size=()=>LEVELS[S.level],rise=w=>Math.round(w*.6),plan=w=>w*3/4;
function project(x,y,z){
  const [a,b]=turned(x,z),w=size();
  return S.flat?[a*plan(w),b*plan(w)]:[(a-b)*w/2,(a+b)*w/4-y*rise(w)];
}
function unproject(sx,sy,y){
  const w=size();
  if(S.flat) return back(sx/plan(w),sy/plan(w));
  const d=sx/(w/2),s=(sy+y*rise(w))/(w/4);
  return back((s+d)/2,(s-d)/2);
}
function origin(){
  const c=ui.canvas,[x,y]=project(S.focus[0],S.focus[1],S.focus[2]);
  return [Math.round(c.width/2-x),Math.round(c.height/2-y)];
}

// Textures and sprites

function picture(name){
  let p=pictures.get(name);
  if(p) return p;
  p={ready:false,levels:null};pictures.set(name,p);
  const [ns,...rest]=name.split(":"),img=new Image();
  p.done=new Promise(resolve=>{
    img.onload=()=>{
      const n=img.width,m=img.height>n&&img.height%n===0?n:img.height,c=document.createElement("canvas");c.width=n;c.height=m;   // Animated ones hold their frames below each other.
      const g=c.getContext("2d",{willReadFrequently:true});g.drawImage(img,0,0);
      p.levels=[{w:n,h:m,d:g.getImageData(0,0,n,m).data}];
      while(p.levels.at(-1).w>4&&p.levels.at(-1).h>4) p.levels.push(half(p.levels.at(-1)));
      p.ready=true;resolve();
    };
    img.onerror=()=>{p.ready=true;resolve();};
    img.src=`/texture/${encodeURIComponent(ns)}/${rest.join(":").split("/").map(encodeURIComponent).join("/")}.png`;
  });
  return p;
}
function half(t){
  const w=t.w>>1,h2=t.h>>1,d=new Uint8ClampedArray(w*h2*4);
  for(let y=0;y<h2;y++) for(let x=0;x<w;x++){
    let r=0,g=0,b=0,a=0;
    for(const i of [0,4,t.w*4,t.w*4+4]){const k=(y*2*t.w+x*2)*4+i,q=t.d[k+3];r+=t.d[k]*q;g+=t.d[k+1]*q;b+=t.d[k+2]*q;a+=q;}
    const o=(y*w+x)*4;if(a){d[o]=r/a;d[o+1]=g/a;d[o+2]=b/a;} d[o+3]=a/4;
  }
  return {w,h:h2,d};
}

/** The look of a block, shared by all chunks. */
function look(entry,textures){
  const quads=(Array.isArray(entry.quads)?entry.quads:[]).filter(q=>Array.isArray(q)&&q.length===16&&q.every(Number.isFinite)).map(q=>({tex:q[0]<0?null:textures[q[0]],tint:q[1],o:q.slice(2,5),r:q.slice(5,8),d:q.slice(8,11),uv:q.slice(11,15),side:q[15]}));
  const key=JSON.stringify([entry.name,entry.facing,entry.connections,entry.mID,quads]);
  if(looks.has(key)) return looks.get(key);
  const lo=[16,16,16],hi=[0,0,0];
  for(const q of quads) for(let k=0;k<3;k++) for(const v of [q.o[k],q.o[k]+q.r[k],q.o[k]+q.d[k],q.o[k]+q.r[k]+q.d[k]]){lo[k]=Math.min(lo[k],v);hi[k]=Math.max(hi[k],v);}
  const id=lookList.length;looks.set(key,id);
  lookList.push({id,name:String(entry.name),title:pretty(entry.name),shape:entry.shape,facing:entry.facing,connections:entry.connections,mID:entry.mID,full:!!entry.full,guess:!!entry.guess,family:entry.family||"",quads,lo,hi});
  return id;
}

/** One block as pixels. mask tells which sides are free, shade which neighbours of the top stand higher. */
function raster(e,mask,shade,w,flat,turn){
  const H=rise(w),cw=flat?plan(w):w,ch=flat?plan(w):w/2+H,data=new Uint8ClampedArray(cw*ch*4),depth=new Float32Array(cw*ch).fill(-1e9);
  const spin=(x,z)=>turn===0?[x,z]:turn===1?[z,16-x]:turn===2?[16-x,16-z]:[16-z,x];
  const flatly=(x,z)=>turn===0?[x,z]:turn===1?[z,-x]:turn===2?[-x,-z]:[-z,x];
  const at=flat?(a,y,b)=>[a/16*cw,b/16*cw]:(a,y,b)=>[(a-b)/32*w+w/2,(a+b)/64*w+(16-y)/16*H];
  const way=flat?(a,y,b)=>[a/16*cw,b/16*cw]:(a,y,b)=>[(a-b)/32*w,(a+b)/64*w-y/16*H];
  const wet=e.family==="water",leafy=e.full&&e.name.includes("leaves");
  for(const q of e.quads){
    if(q.side>=0&&!(mask>>q.side&1)) continue;
    const [oa,ob]=spin(q.o[0],q.o[2]),[ra,rb]=flatly(q.r[0],q.r[2]),[da,db]=flatly(q.d[0],q.d[2]);
    const [ox,oy]=at(oa,q.o[1],ob),[ux,uy]=way(ra,q.r[1],rb),[vx,vy]=way(da,q.d[1],db),det=ux*vy-uy*vx;
    if(det<=1e-6) continue;
    const p=q.tex&&picture(q.tex),steps=p&&p.levels;
    const na=q.d[1]*rb-db*q.r[1],ny=db*ra-da*rb,nb=da*q.r[1]-q.d[1]*ra,top=Math.abs(ny)>Math.max(Math.abs(na),Math.abs(nb));
    const cross=q.side<0&&Math.abs(Math.abs(na)-Math.abs(nb))<Math.abs(na)*.4;
    let light=flat||top?1:cross?.95:Math.abs(na)>Math.abs(nb)?.58:.8;
    if(q.tex&&q.tex.endsWith("_emissive")) light=Math.max(light,.95);
    let pic=steps&&steps[0];
    if(pic){let n=0,dense=Math.max(Math.abs(q.uv[2]-q.uv[0])/16*pic.w/Math.max(1,Math.hypot(ux,uy)),Math.abs(q.uv[3]-q.uv[1])/16*pic.h/Math.max(1,Math.hypot(vx,vy)));while(dense>1.7&&n+1<steps.length){dense/=2;n++;} pic=steps[n];}
    const tr=q.tint<0?1:(q.tint>>16&255)/255,tg=q.tint<0?1:(q.tint>>8&255)/255,tb=q.tint<0?1:(q.tint&255)/255;
    const xs=[ox,ox+ux,ox+vx,ox+ux+vx],ys=[oy,oy+uy,oy+vy,oy+uy+vy];
    const x0=Math.max(0,Math.floor(Math.min(...xs))),x1=Math.min(cw,Math.ceil(Math.max(...xs))),y0=Math.max(0,Math.floor(Math.min(...ys))),y1=Math.min(ch,Math.ceil(Math.max(...ys)));
    const crown=q.side===1,edge=1.3/(flat?cw:w/2);
    for(let y=y0;y<y1;y++) for(let x=x0;x<x1;x++){
      const px=x+.5-ox,py=y+.5-oy,s=(px*vy-py*vx)/det,t=(py*ux-px*uy)/det;
      if(s<-1e-4||t<-1e-4||s>=1.0001||t>=1.0001) continue;
      const far=flat?q.o[1]+s*q.r[1]+t*q.d[1]:oa+ob+q.o[1]+s*(ra+rb+q.r[1])+t*(da+db+q.d[1]),i=y*cw+x;
      if(far<depth[i]-.05) continue;
      let r,g,b,a=255;
      if(pic){
        const u=clamp(Math.floor((q.uv[0]+(q.uv[2]-q.uv[0])*s)/16*pic.w),0,pic.w-1),v=clamp(Math.floor((q.uv[1]+(q.uv[3]-q.uv[1])*t)/16*pic.h),0,pic.h-1),k=(v*pic.w+u)*4;
        r=pic.d[k];g=pic.d[k+1];b=pic.d[k+2];a=pic.d[k+3];
        if(leafy){const q=a/255;r=r*q+50*(1-q);g=g*q+50*(1-q);b=b*q+50*(1-q);a=255;}
        if(a<13) continue;
      }else if(q.tex) r=g=b=150; else r=g=b=255;
      let m=light;
      if(crown){
        const wx=(q.o[0]+s*q.r[0]+t*q.d[0])/16,wz=(q.o[2]+s*q.r[2]+t*q.d[2])/16;
        let dark=0;                                             // Soft shadow at the foot of whatever stands higher next to it.
        if(shade&1) dark=Math.max(dark,1-wz/.45);if(shade&2) dark=Math.max(dark,1-(1-wz)/.45);
        if(shade&4) dark=Math.max(dark,1-wx/.45);if(shade&8) dark=Math.max(dark,1-(1-wx)/.45);
        m*=1-.42*Math.max(0,dark);
        if(e.full){                                             // A light rim where the block falls away, so that steps in the same material stay visible.
          const rim=(mask&4&&wz<edge)||(mask&8&&1-wz<edge)||(mask&16&&wx<edge)||(mask&32&&1-wx<edge);
          if(rim) m*=flat?.72:1.16;
        }
      }
      r*=tr*m;g*=tg*m;b*=tb*m;
      if(wet) a=Math.min(255,a*1.1);
      const k=i*4,A=a/255,B=data[k+3]/255,out=A+B*(1-A);
      data[k]=(r*A+data[k]*B*(1-A))/out;data[k+1]=(g*A+data[k+1]*B*(1-A))/out;data[k+2]=(b*A+data[k+2]*B*(1-A))/out;data[k+3]=out*255;
      if(a>128) depth[i]=far;
    }
  }
  return new ImageData(data,cw,ch);
}

/** All sprites of one view and size share big pictures, which is much faster to draw from. */
function atlas(){
  const w=size(),key=`${S.flat}|${S.turn}|${w}`;let a=atlases.get(key);
  if(a){atlases.delete(key);atlases.set(key,a);return a;}
  const cw=S.flat?plan(w):w,ch=S.flat?plan(w):w/2+rise(w),across=Math.max(1,Math.floor(1024/cw)),down=Math.max(1,Math.floor(1024/ch));
  a={w,cw,ch,across,per:across*down,flat:S.flat,turn:S.turn,at:new Map(),pages:[],count:0};atlases.set(key,a);
  while(atlases.size>4) atlases.delete(atlases.keys().next().value);
  return a;
}
function sprite(a,key){
  let n=a.at.get(key);
  if(n!==undefined) return n;
  n=a.count++;a.at.set(key,n);
  const page=Math.floor(n/a.per);
  if(!a.pages[page]){const c=document.createElement("canvas");c.width=a.across*a.cw;c.height=a.per/a.across*a.ch;a.pages[page]={c,g:c.getContext("2d")};}
  const i=n%a.per;
  a.pages[page].g.putImageData(raster(lookList[Math.floor(key/1024)],key%1024>>4,key%16,a.w,a.flat,a.turn),i%a.across*a.cw,Math.floor(i/a.across)*a.ch);
  return n;
}

// Chunks

const chunkKey=(cx,cz)=>`${cx},${cz}`;
function takeChunk(data){
  const y=data.y|0,cells=data.blocks||[],buried=data.buried||[];let most=0;
  for(let i=0;i<cells.length;i+=3) most=Math.max(most,cells[i]);
  for(let i=0;i<buried.length;i+=3) most=Math.max(most,buried[i]+buried[i+1]-1);
  const tall=Math.min(400,(most>>8)+1),block=new Int32Array(tall*256).fill(-1),free=new Uint8Array(tall*256),ids=(data.palette||[]).map(e=>look(e,data.textures||[]));
  for(let i=0;i+2<cells.length;i+=3) if(cells[i]>=0&&ids[cells[i+1]]!==undefined){block[cells[i]]=ids[cells[i+1]];free[cells[i]]=cells[i+2];}
  for(let i=0;i+2<buried.length;i+=3) if(ids[buried[i+2]]!==undefined) block.fill(ids[buried[i+2]],Math.max(0,buried[i]),buried[i]+buried[i+1]);
  return {cx:data.cx,cz:data.cz,version:data.version,y,tall,block,free,info:data.info||{},ids:new Set(ids),list:null,layers:new Map()};
}
function cell(x,y,z){
  const c=S.chunks.get(chunkKey(x>>4,z>>4));
  if(!c||y<c.y||y>=c.y+c.tall) return -1;
  return c.block[(x&15)+(z&15)*16+(y-c.y)*256];
}
const solid=(x,y,z)=>{const b=cell(x,y,z);return b>=0&&lookList[b].full;};

/** What to draw of a chunk in this view, from the back to the front: sprite keys with their places. */
function listOf(c){
  const view=`${S.flat}|${S.turn}|${S.cut}`;
  if(c.list&&c.list.view===view) return c.list;
  const order=[];
  for(let z=0;z<16;z++) for(let x=0;x<16;x++){const [a,b]=turned(x,z);order.push([a+b,x,z]);}
  order.sort((p,q)=>p[0]-q[0]);
  const keys=[],spots=[],top=Math.min(c.tall-1,S.cut-c.y),seen=S.flat?2:2|1<<RIGHT[S.turn]|1<<LEFT[S.turn],bx=c.cx*16,bz=c.cz*16;
  for(let y=0;y<=top;y++) for(const [,x,z] of order){
    const i=x+z*16+y*256,b=c.block[i];
    if(b<0) continue;
    let m=c.free[i];const e=lookList[b];
    if(y+c.y===S.cut) m|=2;
    if(!m||e.full&&!(m&seen)||e.family&&!(m&seen)) continue;
    let shade=0;
    if(m&2&&y+c.y<S.cut) for(let k=0;k<4;k++){const s=STEP[k+2];if(solid(bx+x+s[0],c.y+y+1,bz+z+s[2])) shade|=1<<k;}
    keys.push((b*64+(m&62))*16+shade);spots.push(bx+x,c.y+y,bz+z);
  }
  c.layers.clear();
  return c.list={view,keys,spots};
}
/** Paints the chunk so that the point 0,0,0 of the world lands on ox,oy. */
function paint(g,c,ox,oy,W,H){
  const a=atlas(),{keys,spots}=listOf(c),w=a.w,up=rise(w),p=plan(w);
  for(let i=0;i<keys.length;i++){
    const x=spots[i*3],y=spots[i*3+1],z=spots[i*3+2];let r,b;
    switch(S.turn){case 0:r=x;b=z;break;case 1:r=z;b=-x-1;break;case 2:r=-x-1;b=-z-1;break;default:r=-z-1;b=x;}
    const sx=ox+(S.flat?r*p:(r-b)*w/2-w/2),sy=oy+(S.flat?b*p:(r+b)*w/4-(y+1)*up);
    if(sx>W||sy>H||sx+a.cw<0||sy+a.ch<0) continue;
    const n=sprite(a,keys[i]),k=n%a.per;
    g.drawImage(a.pages[Math.floor(n/a.per)].c,k%a.across*a.cw,Math.floor(k/a.across)*a.ch,a.cw,a.ch,sx,sy,a.cw,a.ch);
  }
}
/** The place of a chunk's picture on the screen, relative to the world's origin. */
function extent(c,low=c.y,high=c.y+c.tall){
  const xs=[],ys=[];
  for(const x of [c.cx*16,c.cx*16+16]) for(const z of [c.cz*16,c.cz*16+16]) for(const y of [low,high]){const [a,b]=project(x,y,z);xs.push(a);ys.push(b);}
  const x=Math.floor(Math.min(...xs)),y=Math.floor(Math.min(...ys));
  return {x,y,w:Math.ceil(Math.max(...xs))-x,h:Math.ceil(Math.max(...ys))-y};
}
function drawChunk(g,c,ox,oy){
  const {width:W,height:H}=ui.canvas,b=extent(c,c.y,Math.min(c.y+c.tall,S.cut+1)),w=size();
  if(ox+b.x>W||oy+b.y>H||ox+b.x+b.w<0||oy+b.y+b.h<0||b.h<=0) return;
  if(w>LAYERED) return paint(g,c,ox,oy,W,H);
  listOf(c);
  let layer=c.layers.get(w);
  if(!layer){layer=document.createElement("canvas");layer.width=b.w;layer.height=b.h;paint(layer.getContext("2d"),c,-b.x,-b.y,b.w,b.h);if(c.layers.size>2) c.layers.clear();c.layers.set(w,layer);}
  g.drawImage(layer,ox+b.x,oy+b.y);
}
const sorted=()=>[...S.chunks.values()].sort((p,q)=>{const a=turned(p.cx*2+1,p.cz*2+1),b=turned(q.cx*2+1,q.cz*2+1);return a[0]+a[1]-b[0]-b[1];});

// The picture as a whole

function draw(){if(!frame&&S.shown) frame=requestAnimationFrame(()=>{frame=0;render();});}
function readColours(){
  const s=getComputedStyle(ui.root),v=n=>s.getPropertyValue(n).trim();
  colours={plate:v("--map-plate"),side:v("--map-side"),shadow:v("--map-shadow"),mark:v("--map-mark"),tag:v("--map-tag"),ink:v("--map-ink"),soft:v("--map-soft"),line:v("--map-line"),on:v("--map-on"),hue:Array.from({length:HUES},(_,i)=>v(`--map-hue${i}`)),font:s.fontFamily};
}
function path(g,points,ox,oy){g.beginPath();points.forEach((p,i)=>{const [x,y]=project(...p);g[i?"lineTo":"moveTo"](ox+x,oy+y);});}
function plate(g,ox,oy){
  // A board under the model, a little wider than the base.
  const y=S.low,e=.7;g.save();
  const rows=(S.base.chunks||[]).filter(here).map(c=>({c,t:turned(c.cx*2+1,c.cz*2+1)})).sort((p,q)=>p.t[0]+p.t[1]-q.t[0]-q.t[1]);
  const floor=(c,down,wide)=>[[c.cx*16-wide,y-down,c.cz*16-wide],[c.cx*16+16+wide,y-down,c.cz*16-wide],[c.cx*16+16+wide,y-down,c.cz*16+16+wide],[c.cx*16-wide,y-down,c.cz*16+16+wide]];
  g.fillStyle=colours.shadow;g.beginPath();                  // All at once, or the shadows of neighbours would add up.
  for(const {c} of rows){floor(c,S.flat?0:3,S.flat?1.6:1.4).forEach((p,i)=>{const [x,z]=project(...p);g[i?"lineTo":"moveTo"](ox+x,oy+z);});g.closePath();}
  g.fill();
  if(!S.flat) for(let k=1.2;k>0;k-=1/Math.max(1,rise(size()))){g.fillStyle=colours.side;for(const {c} of rows){path(g,floor(c,k,e),ox,oy);g.fill();}}
  g.fillStyle=colours.plate;for(const {c} of rows){path(g,floor(c,0,e),ox,oy);g.fill();}
  g.restore();
}
const here=o=>o.world===S.world&&o.dim===S.dim;
const inBase=(x,z)=>(S.base?.chunks||[]).some(c=>here(c)&&c.cx===x>>4&&c.cz===z>>4);
function prism(g,a,b,ox,oy,colour,fill){
  const [x,y,z]=a.map((v,i)=>Math.min(v,b[i])),[X,Y,Z]=a.map((v,i)=>Math.max(v,b[i])+1),line=ps=>{path(g,ps,ox,oy);g.closePath();g.stroke();};
  g.strokeStyle=colour;g.lineWidth=Math.max(1.5,devicePixelRatio*1.5);
  if(fill){g.fillStyle=colour;g.globalAlpha=.16;path(g,[[x,Y,z],[X,Y,z],[X,Y,Z],[x,Y,Z]],ox,oy);g.fill();g.globalAlpha=1;}
  line([[x,Y,z],[X,Y,z],[X,Y,Z],[x,Y,Z]]);
  if(!S.flat){line([[x,y,z],[X,y,z],[X,y,Z],[x,y,Z]]);for(const [p,q] of [[x,z],[X,z],[X,Z],[x,Z]]) line([[p,y,q],[p,Y,q]]);}
}
function render(){
  const c=ui.canvas,g=c.getContext("2d");
  if(!c.width||!S.base) return;
  if(!colours) readColours();
  g.clearRect(0,0,c.width,c.height);g.imageSmoothingEnabled=false;
  if(!S.focus) return;
  const [ox,oy]=origin();
  if(!S.off.has(" board")) plate(g,ox,oy);
  for(const k of sorted()) drawChunk(g,k,ox,oy);
  if(S.mode==="chunks") grid(g,ox,oy);
  if(S.box) prism(g,S.box[0],S.box[1],ox,oy,colours.mark,true);
  else if(S.over&&S.mode!=="chunks") prism(g,S.over,S.over,ox,oy,colours.mark,S.mode==="label");
  if(S.picked) prism(g,S.picked.a,S.picked.b,ox,oy,colours.on,true);
  if(S.pulse){
    const t=(performance.now()-S.pulse.t)/1000;
    if(t>4) S.pulse=null;
    else{for(const p of S.pulse.places){const [x,y]=project(p[0],p[1],p[2]),still=ui.calm.matches;g.strokeStyle=colours.mark;g.lineWidth=3*devicePixelRatio;g.globalAlpha=still?1:1-t%1;g.beginPath();g.arc(ox+x,oy+y,(still?18:10+t%1*34)*devicePixelRatio,0,7);g.stroke();g.globalAlpha=1;} draw();}
  }
  if(S.mode==="chunks") S.tags=[]; else tags(g,ox,oy);
  ui.compass.style.setProperty("--turn",`${(S.flat?0:45)-S.turn*90}deg`);
}
function grid(g,ox,oy){
  const y=Math.min(S.cut+1,S.ground),mine=new Set((S.base.chunks||[]).filter(here).map(c=>chunkKey(c.cx,c.cz))),near=new Set();
  for(const k of mine){const [x,z]=k.split(",").map(Number);for(const [a,b] of [[0,1],[1,0],[0,-1],[-1,0]]) if(!mine.has(chunkKey(x+a,z+b))) near.add(chunkKey(x+a,z+b));}
  const tile=(k,on)=>{const [x,z]=k.split(",").map(Number);path(g,[[x*16,y,z*16],[x*16+16,y,z*16],[x*16+16,y,z*16+16],[x*16,y,z*16+16]],ox,oy);g.closePath();
    const over=S.tile===k;g.globalAlpha=over?.3:on?.1:.05;g.fillStyle=over&&on?colours.mark:colours.on;g.fill();g.globalAlpha=1;g.strokeStyle=on?colours.on:colours.soft;g.setLineDash(on?[]:[6,6]);g.lineWidth=devicePixelRatio*(over?2.5:1.25);g.stroke();
    const [a,b]=project(x*16+8,y,z*16+8);if(size()>=12||over){g.font=`600 ${12*devicePixelRatio}px ${colours.font}`;g.textAlign="center";const text=on?over?`Remove ${x}, ${z}`:`${x}, ${z}`:over?`Add ${x}, ${z}`:"+";g.lineWidth=4*devicePixelRatio;g.setLineDash([]);g.strokeStyle=colours.tag;g.strokeText(text,ox+a,oy+b);g.fillStyle=colours.ink;g.fillText(text,ox+a,oy+b);g.textAlign="left";}};
  for(const k of near) if(k!==S.tile) tile(k,false);
  for(const k of mine) if(k!==S.tile) tile(k,true);
  if(S.tile) tile(S.tile,mine.has(S.tile));
  g.setLineDash([]);
}

// Labels, agents and rigs as tags with a line to their place

const hue=kind=>{                                // The usual kinds first, others in the order they turn up.
  let n=hues.indexOf(kind);if(n<0) n=hues.push(kind)-1;return n%HUES;
},hues=["machine","area","line","power","storage"];
function marks(){
  const out=[];
  for(const l of S.base.labels||[]) if(here(l)&&!S.off.has(l.kind)&&l.x2>=l.x){
    const wide=Math.max(l.x2-l.x,l.z2-l.z)+1,area=AREAS.test(l.kind)||(l.x2-l.x+1)*(l.z2-l.z+1)>=48;
    out.push({type:"label",it:l,text:String(l.text),kind:l.kind,wide,rank:area?3:wide>2?2:1,area,x:(l.x+l.x2+1)/2,y:l.y2+1,z:(l.z+l.z2+1)/2});
  }
  if(!S.off.has(" rigs")) for(const r of S.base.rigs||[]) if(here(r)&&inBase(r.x,r.z)) out.push({type:"rig",it:r,text:[pretty(r.kind),r.target].filter(Boolean).join(": "),kind:"rig",wide:1,rank:2,x:r.x+.5,y:r.y+1,z:r.z+.5});
  if(!S.off.has(" agents")) for(const a of S.base.agents||[]) if(here(a)&&a.x!=null&&inBase(a.x,a.z)) out.push({type:"agent",it:a,text:String(a.name),kind:"agent",wide:1,rank:4,x:a.x+.5,y:a.y+1.8,z:a.z+.5});
  return out;
}
function tags(g,ox,oy){
  const d=devicePixelRatio,W=ui.canvas.width,H=ui.canvas.height,w=size()/d,taken=[],shown=[],rest=[];
  const list=marks().map(m=>{const [x,y]=project(m.x,m.y,m.z);return {...m,sx:ox+x,sy:oy+y};}).filter(m=>m.sx>-40&&m.sx<W+40&&m.sy>-20&&m.sy<H+60);
  const areas=list.some(m=>m.area),blocked=[ui.bar,ui.cutBox].map(e=>({x:e.offsetLeft*d,y:e.offsetTop*d,w:e.offsetWidth*d,h:(e.offsetHeight+4)*d}));
  // From afar only areas have a name of their own; a line needs some length on the screen, a machine a readable size.
  const big=m=>m.type!=="label"||m.area||(m.rank===2?m.wide*w>=70||w>=20:w>=20)||!areas&&w>=12;
  list.sort((a,b)=>b.rank-a.rank||a.sy-b.sy);
  const pad=7*d,tall=20*d,font=m=>`${m.rank>=3?650:500} ${(m.area?13:12)*d}px ${colours.font}`;
  for(const m of list){
    if(!big(m)&&S.picked?.id!==m.it.id){rest.push(m);continue;}
    g.font=font(m);m.short=m.text.length>34?m.text.slice(0,33)+"…":m.text;m.w=Math.ceil(g.measureText(m.short).width)+pad*2+10*d;m.h=tall+(m.area?3*d:0);
    let put=null;
    for(const lift of [16,42,68,96,126,156]){
      for(const shift of [0,-.55,.55,-1.05,1.05]){
        const x=clamp(Math.round(m.sx-m.w/2+shift*m.w),4,W-m.w-4),y=Math.round(m.sy-lift*d-m.h),box={x,y,w:m.w,h:m.h};
        if(y>4&&!blocked.some(t=>t.x<x+box.w&&t.x+t.w>x&&t.y<y+box.h&&t.y+t.h>y)&&!taken.some(t=>t.x<x+box.w+4*d&&t.x+t.w+4*d>x&&t.y<y+box.h+3*d&&t.y+t.h+3*d>y)){put=box;break;}
      }
      if(put) break;
    }
    if(!put){rest.push(m);continue;}
    taken.push(put);shown.push({...m,...put});
  }
  // Whatever found no room is counted on the nearest tag, first of all on the area around it.
  for(const m of rest) if(m.type==="label"){
    const holder=shown.filter(s=>s.type==="label").map(s=>({s,d:s.area&&m.x>=s.it.x&&m.x<=s.it.x2+1&&m.z>=s.it.z&&m.z<=s.it.z2+1?-1:Math.hypot(s.sx-m.sx,s.sy-m.sy)})).sort((a,b)=>a.d-b.d)[0];
    if(holder&&holder.d<260*d) (holder.s.more||=[]).push(m); else if(!holder||holder.d>=260*d) shown.push({...m,dot:true,x:m.sx-5*d,y:m.sy-5*d,w:10*d,h:10*d});
  }
  for(const m of shown){if(m.dot) continue;
    const tint=m.type==="label"?colours.hue[hue(m.kind)]:m.type==="agent"?colours.on:colours.mark,cx=clamp(m.sx,m.x+8*d,m.x+m.w-8*d);
    g.lineWidth=3*d;g.strokeStyle=colours.tag;g.beginPath();g.moveTo(cx,m.y+m.h);g.lineTo(m.sx,m.sy);g.stroke();
    g.lineWidth=1.25*d;g.strokeStyle=tint;g.stroke();g.fillStyle=tint;g.beginPath();g.arc(m.sx,m.sy,(m.type==="agent"?5:3)*d,0,7);g.fill();if(m.type==="agent"){g.strokeStyle=colours.tag;g.lineWidth=1.5*d;g.stroke();}
  }
  for(const m of shown){
    const tint=m.type==="label"?colours.hue[hue(m.kind)]:m.type==="agent"?colours.on:colours.mark;
    if(m.dot){g.fillStyle=tint;g.strokeStyle=colours.tag;g.lineWidth=2*d;g.beginPath();g.arc(m.sx,m.sy,4*d,0,7);g.fill();g.stroke();continue;}
    g.font=font(m);const extra=m.more?`+${m.more.length}`:"";let more=0;
    if(extra){g.font=`500 ${11*d}px ${colours.font}`;more=g.measureText(extra).width+7*d;g.font=font(m);}
    m.w+=more;g.beginPath();g.roundRect(m.x,m.y,m.w,m.h,3*d);g.fillStyle=colours.tag;g.fill();g.lineWidth=d;g.strokeStyle=S.hot===m.it||S.picked?.id&&S.picked.id===m.it.id?colours.ink:colours.line;g.stroke();
    g.fillStyle=tint;if(m.area) g.fillRect(m.x+6*d,m.y+5*d,4*d,m.h-10*d); else if(m.type==="agent"){g.beginPath();g.arc(m.x+9*d,m.y+m.h/2,4*d,0,7);g.fill();} else g.fillRect(m.x+6*d,m.y+m.h/2-3*d,6*d,6*d);
    g.fillStyle=colours.ink;g.textBaseline="middle";g.fillText(m.short,m.x+pad+9*d,m.y+m.h/2+.5*d);
    if(extra){g.fillStyle=colours.soft;g.font=`500 ${11*d}px ${colours.font}`;g.fillText(extra,m.x+m.w-more,m.y+m.h/2+.5*d);}
    g.textBaseline="alphabetic";
  }
  S.tags=shown;
}

// What is under the pointer

function pick(px,py){
  const [ox,oy]=origin(),top=Math.min(S.cut,S.high);let last="";
  for(let y=top+1-1e-3;y>=S.low;y-=S.flat?.25:.0625){
    const [x,z]=unproject(px-ox,py-oy,y),X=Math.floor(x),Y=Math.floor(y),Z=Math.floor(z),b=cell(X,Y,Z);
    if(b<0) continue;
    const e=lookList[b];
    if(!e.full){const q=[(x-X)*16,(y-Y)*16,(z-Z)*16],k=[0,2];if(k.some(i=>q[i]<e.lo[i]-1||q[i]>e.hi[i]+1)||!S.flat&&(q[1]<e.lo[1]-1||q[1]>e.hi[1]+1)) continue;}
    return [X,Y,Z];
  }
  return null;
}
function under(px,py){return [...S.tags].reverse().find(t=>px>=t.x&&px<=t.x+t.w&&py>=t.y&&py<=t.y+t.h);}
function infoAt([x,y,z]){const c=S.chunks.get(chunkKey(x>>4,z>>4));return c&&c.info[(x&15)+(z&15)*16+(y-c.y)*256]||null;}

// Moving about

function zoom(step,px=ui.canvas.width/2,py=ui.canvas.height/2){
  const to=clamp(S.level+step,0,LEVELS.length-1);if(to===S.level||!S.focus) return;
  const y=S.focus[1],[ox,oy]=origin(),[x,z]=unproject(px-ox,py-oy,y);
  S.level=to;
  const [ax,ay]=project(x,y,z),[nx,nz]=unproject(ax-px+ui.canvas.width/2,ay-py+ui.canvas.height/2,y);
  S.focus=[nx,y,nz];S.over=null;moved();
}
function turn(by){S.turn=mod(S.turn+by,4);S.over=null;moved();}
function flat(on){                                 // From above north is up, as on any map. The model comes back the way it stood.
  if(on===S.flat) return;
  if(on){S.stood=S.turn;S.turn=0;}else S.turn=S.stood||0;
  S.flat=on;S.over=null;moved();
}
function pan(dx,dy){
  const [x,y]=project(...S.focus),[nx,nz]=unproject(x-dx,y-dy,S.focus[1]);S.focus=[nx,S.focus[1],nz];draw();
}
function moved(){ui.tip.hidden=true;ui.zoomIn.disabled=S.level===LEVELS.length-1;ui.zoomOut.disabled=!S.level;ui.iso.setAttribute("aria-pressed",String(!S.flat));ui.top.setAttribute("aria-pressed",String(S.flat));draw();}
function fit(){
  const rows=(S.base.chunks||[]).filter(here);if(!rows.length||!ui.canvas.width) return;
  const keep=S.level;S.focus=[0,S.ground,0];
  for(S.level=LEVELS.length-1;S.level>=0;S.level--){
    const boxes=rows.map(c=>extent(c,S.low,S.ground+4)),x=Math.min(...boxes.map(b=>b.x)),y=Math.min(...boxes.map(b=>b.y)),X=Math.max(...boxes.map(b=>b.x+b.w)),Y=Math.max(...boxes.map(b=>b.y+b.h));
    if(!S.level||X-x<ui.canvas.width*.96&&Y-y<ui.canvas.height*.9){const [a,b]=unproject((x+X)/2,(y+Y)/2,S.ground);S.focus=[a,S.ground,b];break;}
  }
  if(S.level<0) S.level=keep;moved();
}
function go(places,box){
  // Jump to the first place and let all of them pulse. The cut opens far enough to see it.
  const [x,y,z]=places[0];
  if(S.cut<Math.floor(y)) setCut(Math.floor(y));
  if(size()<24) S.level=LEVELS.indexOf(32);
  const [a,b]=project(x,y,z),[nx,nz]=unproject(a,b,S.ground);S.focus=[nx,S.ground,nz];
  S.pulse={places:places.slice(0,200),t:performance.now()};if(box) S.picked=box;moved();
}
function setCut(y){S.cut=clamp(y,S.low,S.high);ui.cut.min=S.low;ui.cut.max=S.high;ui.cut.value=S.cut;ui.cutText.textContent=S.cut>=S.high?"All":`Up to ${S.cut}`;S.over=null;draw();}

// Search

function hits(words){
  const parts=words.toLowerCase().split(/\s+/).filter(Boolean),fits=(...t)=>{const s=t.join(" ").toLowerCase();return parts.every(p=>s.includes(p));},out=[];
  if(!parts.length) return out;
  for(const l of S.all.labels||[]) if(fits(l.text,l.kind,l.note)) out.push({key:"l"+l.id,title:l.text,more:`${l.kind} at ${spot(l)}`,it:l,go:()=>showLabel(l)});
  for(const r of S.all.rigs||[]) if(fits(r.kind,r.block,r.target,r.note,pretty(r.block))) out.push({key:"r"+[r.world,r.dim,spot(r)],title:[pretty(r.kind),r.target].filter(Boolean).join(": "),more:`${inBase(r.x,r.z)&&here(r)?"rig":"rig outside the base"} at ${spot(r)}`,it:r,go:()=>showRig(r)});
  for(const a of S.all.agents||[]) if(fits(a.name)&&a.x!=null) out.push({key:"a"+a.name,title:a.name,more:`agent at ${spot(a)}`,it:a,go:()=>showAgent(a)});
  const groups=new Map();
  for(const c of S.chunks.values()){
    const wanted=new Set([...c.ids].filter(i=>fits(lookList[i].name,lookList[i].title)));
    if(!wanted.size) continue;
    for(let i=0;i<c.block.length;i++) if(wanted.has(c.block[i])){const e=lookList[c.block[i]],g=groups.get(e.name)||{e,at:[]};if(!groups.has(e.name)) groups.set(e.name,g);if(c.free[i]) g.at.push([c.cx*16+(i&15),c.y+(i>>8),c.cz*16+(i>>4&15)]);}
  }
  for(const {e,at} of [...groups.values()].sort((p,q)=>p.at.length-q.at.length)) if(at.length){
    let n=0;const near=[...at].sort((p,q)=>Math.hypot(p[0]-S.focus[0],p[2]-S.focus[2])-Math.hypot(q[0]-S.focus[0],q[2]-S.focus[2]));
    out.push({key:"b"+e.name,title:e.title,more:at.length===1?`block at ${at[0].join(", ")}`:`${at.length} blocks`,go:()=>{const p=near[n++%near.length];go([p,...near.filter(q=>q!==p)].map(q=>[q[0]+.5,q[1]+.5,q[2]+.5]));showBlock(p);}});
  }
  return out;
}
function search(open){
  const words=ui.find.value.trim(),list=words?hits(words):[];
  ui.found.replaceChildren(...list.slice(0,40).map(r=>h("li",{},h("button",{type:"button",onclick:()=>{r.go();}},h("b",{},String(r.title)),h("span",{},r.more)))));
  if(words&&!list.length) ui.found.append(h("li",{class:"map-none"},S.busy?"Still reading the base":"Nothing in the base has that name"));
  ui.found.hidden=!words;
  if(open&&list[0]) list[0].go();
}
async function to(world,dim){if(world===S.world&&dim===S.dim) return;S.world=world;S.dim=dim;await enter();}
async function showLabel(l){await to(l.world,l.dim);go([[(l.x+l.x2+1)/2,l.y2+1,(l.z+l.z2+1)/2]],{a:[l.x,l.y,l.z],b:[l.x2,l.y2,l.z2],id:l.id});details(l,"label");}
async function showRig(r){
  if((S.all.chunks||[]).some(c=>c.world===r.world&&c.dim===r.dim&&c.cx===r.x>>4&&c.cz===r.z>>4)){await to(r.world,r.dim);go([[r.x+.5,r.y+1,r.z+.5]],{a:[r.x,r.y,r.z],b:[r.x,r.y,r.z]});}
  else say("This rig stands outside the base, so it is only in the list.");
  details(r,"rig");
}
async function showAgent(a){
  if((S.all.chunks||[]).some(c=>c.world===a.world&&c.dim===a.dim&&c.cx===a.x>>4&&c.cz===a.z>>4)){await to(a.world,a.dim);go([[a.x+.5,a.y+1,a.z+.5]]);} else say(`${a.name} is outside the base.`);
  details(a,"agent");
}
function showBlock(p){S.picked={a:p,b:p};details(p,"block");draw();}

// The panel on the right

function rows(...list){return h("dl",{},...list.filter(r=>r[1]!=null&&r[1]!=="").flatMap(([k,v])=>[h("dt",{},k),h("dd",{},String(v))]));}
function details(it,type){
  const box=ui.details,list=[];S.detail=[it,type];
  if(type==="block"){
    const b=cell(...it);if(b<0){box.replaceChildren(h("p",{class:"map-none"},"There is no block any more."));return;}
    const e=lookList[b],i=infoAt(it)||{};
    list.push(h("h3",{},e.title),rows(["Block",e.name],["Place",it.join(", ")],["Faces",e.facing],["Connected",Array.isArray(e.connections)?e.connections.join(", ")||"nothing":null],["State",i.status],["Built up",i.formed==null?null:i.formed?"complete":"not complete"],["mID",e.mID]));
    if(Array.isArray(i.holds)&&i.holds.length) list.push(h("h4",{},"Holds"),h("ul",{class:"map-holds"},...i.holds.map(([n,c])=>{const wet=String(n).endsWith(" mB");return h("li",{},h("span",{},pretty(String(n).replace(/ mB$/,""))),h("span",{class:"map-num"},Number(c).toLocaleString("en")+(wet?" mB":"")));})));
    if(e.guess) list.push(h("p",{class:"map-none"},"No texture known for this block."));
    const names=(S.base.labels||[]).filter(l=>here(l)&&it[0]>=l.x&&it[0]<=l.x2&&it[2]>=l.z&&it[2]<=l.z2&&(it[1]>=l.y&&it[1]<=l.y2||AREAS.test(l.kind)));
    if(names.length) list.push(h("h4",{},"Part of"),h("ul",{class:"map-links"},...names.map(l=>h("li",{},h("button",{type:"button",onclick:()=>showLabel(l)},l.text)))));
    list.push(h("div",{class:"map-row"},h("button",{type:"button",onclick:()=>form(it,it)},"Label this")));
  }else if(type==="label"){
    const same=it.x===it.x2&&it.y===it.y2&&it.z===it.z2;
    list.push(h("h3",{},it.text),rows(["Kind",it.kind],[same?"Place":"From",spot(it)],["To",same?null:`${it.x2}, ${it.y2}, ${it.z2}`],["By",it.by]));
    if(it.note) list.push(h("p",{},it.note));
    list.push(h("div",{class:"map-row"},h("button",{type:"button",onclick:()=>unlabel(it)},"Remove label")));
  }else if(type==="rig") list.push(h("h3",{},[pretty(it.kind),it.target].filter(Boolean).join(": ")),rows(["Block",it.block],["Place",spot(it)],["Dimension",place(it.dim)],["State",it.state],["Rate",it.rate],["Remaining",it.remaining],["Note",it.note]));
  else list.push(h("h3",{},it.name),rows(["Place",spot(it)],["Dimension",place(it.dim)],["Doing",it.doing],["Health",it.health]));
  box.replaceChildren(h("div",{class:"map-close"},h("button",{type:"button","aria-label":"Close details",onclick:()=>{S.picked=null;S.detail=null;box.replaceChildren();box.hidden=true;draw();}},"Close")),...list);box.hidden=false;
}
async function unlabel(l){
  try{await ask("/api/map/unlabel",{id:l.id});S.picked=null;S.detail=null;ui.details.hidden=true;await loadBase();say(`Removed ${l.text}.`,()=>saveLabel({world:l.world,dim:l.dim,text:l.text,kind:l.kind,at:[l.x,l.y,l.z],to:[l.x2,l.y2,l.z2],note:l.note||""}));}catch(e){say(e.message);}
}
async function saveLabel(body){const r=await ask("/api/map/label",body);await loadBase();return r;}
function form(a,b){
  const lo=a.map((v,i)=>Math.min(v,b[i])),hi=a.map((v,i)=>Math.max(v,b[i])),one=lo.every((v,i)=>v===hi[i]),wide=(hi[0]-lo[0]+1)*(hi[2]-lo[2]+1),here0=cell(...lo);
  S.box=[lo,hi];S.detail=null;S.picked=null;
  const kinds=[...new Set(["machine","line","storage","power","area",...(S.base.labels||[]).map(l=>String(l.kind))])];
  const text=h("input",{name:"text",required:true,maxlength:80,autocomplete:"off",value:one&&here0>=0?lookList[here0].title:""}),kind=h("input",{name:"kind",required:true,maxlength:30,list:"map-kinds",value:one?"machine":wide>=48?"area":"line"}),note=h("textarea",{name:"note",rows:2,maxlength:400});
  const bad=h("p",{class:"map-bad",role:"alert"}),end=()=>{S.box=null;ui.details.hidden=true;setMode("look");};
  ui.details.replaceChildren(h("h3",{},"New label"),h("form",{onsubmit:async ev=>{ev.preventDefault();
      try{const world=S.world,dim=S.dim,r=await saveLabel({world,dim,text:text.value,kind:kind.value.trim(),at:lo,to:hi,note:note.value});end();const l=(S.base.labels||[]).find(x=>x.id===r?.id);if(l) showLabel(l);}catch(e){bad.textContent=e.message;}}},
    h("label",{},"Name",text),h("label",{},"Kind",kind,h("datalist",{id:"map-kinds"},...kinds.map(k=>h("option",{value:k})))),h("label",{},"Note",note),
    h("p",{class:"map-num map-none"},one?`At ${lo.join(", ")}`:`From ${lo.join(", ")} to ${hi.join(", ")}`),bad,
    h("div",{class:"map-row"},h("button",{type:"submit",class:"primary"},"Save label"),h("button",{type:"button",onclick:end},"Cancel"))));
  ui.details.hidden=false;text.focus();text.select();draw();
}
function side(){
  const kinds=new Map();for(const l of (S.base.labels||[]).filter(here)) kinds.set(l.kind,(kinds.get(l.kind)||0)+1);
  const rigs=S.all.rigs||[],agents=(S.all.agents||[]).filter(a=>a.x!=null);
  const toggle=(key,text,count,tint)=>h("label",{class:"map-check"},h("input",{type:"checkbox",...(S.off.has(key)?{}:{checked:true}),onchange:e=>{e.target.checked?S.off.delete(key):S.off.add(key);draw();}}),tint==null?null:h("i",{class:`map-hue${tint}`}),h("span",{},text),count==null?null:h("span",{class:"map-num"},String(count)));
  ui.toggles.replaceChildren(...[...kinds].sort().map(([k,n])=>toggle(k,pretty(k),n,hue(k))),toggle(" agents","Agents",agents.filter(a=>here(a)&&inBase(a.x,a.z)).length,"-agent"),toggle(" rigs","Rigs",rigs.filter(r=>here(r)&&inBase(r.x,r.z)).length,"-rig"),toggle(" board","Board under the base"));
  const entry=(title,more,fn)=>h("li",{},h("button",{type:"button",onclick:fn},h("b",{},title),h("span",{},more)));
  ui.rigs.replaceChildren(...rigs.map(r=>entry([pretty(r.kind),r.target].filter(Boolean).join(": "),`${spot(r)}${r.dim===S.dim?"":" in "+place(r.dim)}${r.state?", "+r.state:""}${here(r)&&inBase(r.x,r.z)?"":", outside the base"}`,()=>showRig(r))));
  if(!rigs.length) ui.rigs.append(h("li",{class:"map-none"},"No miners or drilling rigs yet."));
  ui.agents.replaceChildren(...agents.map(a=>entry(String(a.name),`${spot(a)}${a.dim===S.dim?"":" in "+place(a.dim)}${a.doing?", "+a.doing:""}`,()=>showAgent(a))));
  if(!agents.length) ui.agents.append(h("li",{class:"map-none"},"No agent has told its place yet."));
  const places=[...new Map((S.all.chunks||[]).map(c=>[JSON.stringify([c.world,c.dim]),c])).values()],one=new Set(places.map(c=>c.world)).size<2,now=JSON.stringify([S.world,S.dim]);
  ui.where.replaceChildren(...places.map(c=>{const v=JSON.stringify([c.world,c.dim]);return h("option",{value:v,...(v===now?{selected:true}:{})},one?place(c.dim):`${c.world}: ${place(c.dim)}`);}));
  ui.where.hidden=places.length<2;
}

// Data

async function loadBase(){
  const all=await ask("/api/map/base");S.all=all;S.base=all;
  const list=all.chunks||[];
  if(!list.some(here)){const first=list.reduce((n,c)=>{const k=JSON.stringify([c.world,c.dim]);n.set(k,(n.get(k)||0)+1);return n;},new Map()),best=[...first].sort((a,b)=>b[1]-a[1])[0];if(best) [S.world,S.dim]=JSON.parse(best[0]);}
  ui.empty.hidden=list.length>0;side();
  if(S.detail){const [it,type]=S.detail,now=type==="label"?(all.labels||[]).find(l=>l.id===it.id):type==="agent"?(all.agents||[]).find(a=>a.name===it.name):null;if(now) details(now,type);}
  draw();return list;
}
async function loadChunks(){
  // Several at a time, the ones near the middle first. The browser sends the tag of what it has, so an unchanged chunk costs almost nothing.
  const mine=++run,world=S.world,dim=S.dim,want=(S.base.chunks||[]).filter(here),keep=new Set(want.map(c=>chunkKey(c.cx,c.cz)));
  for(const k of [...S.chunks.keys()]) if(!keep.has(k)){S.chunks.delete(k);fresh(k);}
  const first=!S.chunks.size;let left=want.length,done=0,failed="";S.busy=left;
  const queue=[...want],work=async()=>{
    for(let c;c=queue.shift();){
      try{
        const data=await ask("/api/map/chunk?"+new URLSearchParams({world,dim,cx:c.cx,cz:c.cz}));
        if(mine!==run) return;
        const k=chunkKey(c.cx,c.cz),old=S.chunks.get(k);
        if(!old||old.version!==data.version){
          const chunk=takeChunk(data);
          await Promise.all([...new Set([...chunk.ids].flatMap(i=>lookList[i].quads.map(q=>q.tex).filter(Boolean)))].map(t=>picture(t).done));
          if(mine!==run) return;
          S.chunks.set(k,chunk);fresh(k);measure(first);
        }else old.info=data.info||{};
      }catch(e){if(mine!==run) return;failed=e.message;}
      S.busy=--left;done++;ui.load.textContent=first&&left?`Reading chunk ${done} of ${want.length}`:"";ui.load.hidden=!(first&&left);
    }
  };
  await Promise.all([work(),work(),work(),work()]);
  if(mine!==run) return;
  S.busy=0;ui.load.hidden=true;if(failed) say(failed);
  if(S.detail?.[1]==="block"&&S.picked) details(...S.detail);
  if(ui.find.value.trim()) search();
}
function fresh(k){const [x,z]=k.split(",").map(Number);for(const [a,b] of [[0,0],[0,1],[1,0],[0,-1],[-1,0]]){const c=S.chunks.get(chunkKey(x+a,z+b));if(c) c.list=null;} draw();}
function measure(first){
  const all=[...S.chunks.values()],before=S.high,open=S.cut==null||S.cut>=before;
  S.low=Math.min(...all.map(c=>c.y));S.high=Math.max(...all.map(c=>c.y+c.tall-1));S.ground=S.low+5;
  setCut(open?S.high:S.cut);
  if(first&&!S.turned){                                         // Look at the side where most machines have their front.
    const n=[0,0,0,0,0,0];for(const c of all) for(const k of Object.keys(c.info)){const e=lookList[c.block[k]];if(e&&SIDES.includes(e.facing)) n[SIDES.indexOf(e.facing)]++;}
    const best=[0,1,2,3].map(t=>[n[RIGHT[t]]+n[LEFT[t]]*1.01,t]).sort((a,b)=>b[0]-a[0])[0][1];if(best!==S.turn) S.turn=best;
  }
  if(first||!S.focus) fit();
}
async function enter(){S.chunks.clear();S.focus=null;S.cut=null;S.high=0;S.picked=S.over=S.box=S.pulse=null;S.turned=false;side();await loadChunks();S.turned=true;}
async function refresh(chunks){
  if(!S.shown||S.opening||document.hidden) return;
  try{const before=(S.base?.chunks||[]).length;await loadBase();if(chunks||before!==S.base.chunks.length) await loadChunks();ui.root.classList.remove("map-old");}catch(e){ui.root.classList.add("map-old");say(e.message);}
}

// Pointer and keys

function setMode(m){S.mode=m;S.box=null;S.tile=null;S.over=null;ui.root.dataset.mode=m;ui.add.setAttribute("aria-pressed",String(m==="label"));ui.edit.setAttribute("aria-pressed",String(m==="chunks"));ui.hint.textContent=m==="label"?"Click a block, or drag from one corner to the other.":m==="chunks"?"Click a chunk to add it to the base or take it out.":"";ui.hint.hidden=m==="look";draw();}
function point(e){const r=ui.canvas.getBoundingClientRect();return [(e.clientX-r.left)*ui.canvas.width/r.width,(e.clientY-r.top)*ui.canvas.height/r.height];}
function tileAt(px,py){const [ox,oy]=origin(),[x,z]=unproject(px-ox,py-oy,Math.min(S.cut+1,S.ground)),cx=Math.floor(x)>>4,cz=Math.floor(z)>>4,k=chunkKey(cx,cz);
  return (S.base.chunks||[]).some(c=>here(c)&&Math.abs(c.cx-cx)+Math.abs(c.cz-cz)<=1)?k:null;}
async function toggleChunk(k){
  const [cx,cz]=k.split(",").map(Number),add=!(S.base.chunks||[]).some(c=>here(c)&&c.cx===cx&&c.cz===cz),body={world:S.world,dim:S.dim,cx,cz,add};
  try{await ask("/api/map/chunk",body);await loadBase();await loadChunks();say(add?`Chunk ${cx}, ${cz} is now part of the base.`:`Took chunk ${cx}, ${cz} out of the base.`,()=>toggleChunk(k));}catch(e){say(e.message);}
}
function pointers(c){
  let down=null,wheel=0;
  c.addEventListener("pointerdown",e=>{if(e.button>1||!S.focus) return;c.focus({preventScroll:true});const p=point(e);down={p,last:p,far:false,block:S.mode==="label"&&e.button===0?pick(...p):null};c.setPointerCapture(e.pointerId);});
  c.addEventListener("pointermove",e=>{
    if(!S.focus) return;const p=point(e);
    if(down){
      if(Math.hypot(p[0]-down.p[0],p[1]-down.p[1])>4*devicePixelRatio) down.far=true;
      if(down.block){const b=pick(...p);if(b){S.box=[down.block,b];draw();}} else if(down.far){pan(p[0]-down.last[0],p[1]-down.last[1]);ui.tip.hidden=true;c.classList.add("map-drag");}
      down.last=p;return;
    }
    hover(p);
  });
  const up=e=>{
    if(!down) return;const d=down;down=null;c.classList.remove("map-drag");if(e.type==="pointercancel"){S.box=null;return draw();}
    if(d.block) return form(...(S.box||[d.block,d.block]));
    if(d.far||e.button) return;
    if(S.mode==="chunks"){const k=tileAt(...d.p);if(k) toggleChunk(k);return;}
    const t=under(...d.p);
    if(t){if(t.type==="label"){S.picked={a:[t.it.x,t.it.y,t.it.z],b:[t.it.x2,t.it.y2,t.it.z2],id:t.it.id};} else S.picked=null;details(t.it,t.type);return draw();}
    const b=pick(...d.p);if(b) showBlock(b); else{S.picked=null;S.detail=null;ui.details.hidden=true;draw();}
  };
  c.addEventListener("pointerup",up);c.addEventListener("pointercancel",up);
  c.addEventListener("pointerleave",()=>{if(!down){S.over=null;S.tile=null;S.hot=null;ui.tip.hidden=true;draw();}});
  c.addEventListener("wheel",e=>{e.preventDefault();wheel+=e.deltaMode?e.deltaY*30:e.deltaY;if(Math.abs(wheel)>=50){const n=wheel<0?1:-1;wheel=0;zoom(n,...point(e));}},{passive:false});
  c.addEventListener("keydown",e=>{
    const far=80*devicePixelRatio,act={ArrowLeft:()=>pan(far,0),ArrowRight:()=>pan(-far,0),ArrowUp:()=>pan(0,far),ArrowDown:()=>pan(0,-far),"+":()=>zoom(1),"=":()=>zoom(1),"-":()=>zoom(-1),q:()=>turn(-1),e:()=>turn(1),t:()=>flat(!S.flat),f:fit,Escape:()=>{ui.details.hidden=true;S.picked=null;setMode("look");}}[e.key];
    if(act&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&S.focus){e.preventDefault();act();}
  });
}
function hover(p){
  if(S.mode==="chunks"){const k=tileAt(...p);if(k!==S.tile){S.tile=k;draw();} ui.tip.hidden=true;return;}
  const t=S.mode==="look"?under(...p):null,b=t?null:pick(...p),was=S.over;
  if(S.hot!==(t?.it||null)){S.hot=t?.it||null;draw();}
  ui.canvas.classList.toggle("map-hand",!!t);
  if(String(was)!==String(b)){S.over=b;draw();}
  if(!t&&!b){ui.tip.hidden=true;return;}
  if(t) ui.tip.replaceChildren(h("b",{},t.text),h("span",{},t.more?`and ${t.more.slice(0,8).map(m=>m.text).join(", ")}${t.more.length>8?" …":""}`:t.it.note||`${t.type==="label"?t.kind+" at ":""}${spot(t.it)}`));
  else{const e=lookList[cell(...b)],i=infoAt(b);ui.tip.replaceChildren(h("b",{},e.title),h("span",{},b.join(", ")+(i?.status?`, ${i.status}`:"")));}
  ui.tip.hidden=false;
  const r=ui.canvas.getBoundingClientRect(),x=p[0]*r.width/ui.canvas.width,y=p[1]*r.height/ui.canvas.height;
  ui.tip.style.setProperty("--x",`${Math.min(x+14,r.width-ui.tip.offsetWidth-6)}px`);ui.tip.style.setProperty("--y",`${Math.min(y+16,r.height-ui.tip.offsetHeight-6)}px`);
}

// Page

function build(){
  const b=(text,fn,more={})=>h("button",{type:"button",onclick:fn,...more},text);
  ui={calm:matchMedia("(prefers-reduced-motion: reduce)")};
  ui.canvas=h("canvas",{tabindex:0,role:"img","aria-label":"Model of the base. Arrow keys move, plus and minus zoom, Q and E turn, T looks from above, F shows everything."});
  ui.find=h("input",{type:"search",placeholder:"Find a machine, label or rig","aria-label":"Find in the base",oninput:()=>search(),onkeydown:e=>{if(e.key==="Enter"){e.preventDefault();search(true);}if(e.key==="Escape"){ui.find.value="";search();}}});
  ui.found=h("ul",{class:"map-list map-found",hidden:true});ui.where=h("select",{"aria-label":"World and dimension",onchange:()=>{[S.world,S.dim]=JSON.parse(ui.where.value);enter();}});
  ui.iso=b("Model",()=>flat(false),{"aria-pressed":"true"});ui.top=b("From above",()=>flat(true),{"aria-pressed":"false"});
  ui.zoomIn=b("+",()=>zoom(1),{"aria-label":"Zoom in"});ui.zoomOut=b("−",()=>zoom(-1),{"aria-label":"Zoom out"});
  ui.add=b("Add label",()=>{ui.details.hidden=true;setMode(S.mode==="label"?"look":"label");},{"aria-pressed":"false"});ui.edit=b("Edit chunks",()=>setMode(S.mode==="chunks"?"look":"chunks"),{"aria-pressed":"false"});
  ui.cut=h("input",{type:"range",step:1,"aria-label":"Cut off everything above this height",oninput:()=>setCut(Number(ui.cut.value))});ui.cutText=h("output",{});
  ui.tip=h("div",{class:"map-tip",hidden:true});ui.word=h("div",{class:"map-word",role:"status",hidden:true});ui.load=h("div",{class:"map-load",hidden:true});ui.hint=h("div",{class:"map-hint",hidden:true});
  ui.empty=h("p",{class:"map-empty",hidden:true},"No chunk is marked as base yet. Agents add chunks as they build, and then the base appears here.");
  ui.compass=h("div",{class:"map-compass",title:"North"},h("i",{}),h("span",{},"N"));
  ui.details=h("section",{class:"map-details",hidden:true,"aria-label":"Details"});ui.toggles=h("div",{});ui.rigs=h("ul",{class:"map-list"});ui.agents=h("ul",{class:"map-list"});
  ui.stage=h("div",{class:"map-stage"},ui.canvas,ui.bar=h("div",{class:"map-bar"},h("div",{class:"map-group"},ui.iso,ui.top),h("div",{class:"map-group"},b("Turn left",()=>turn(-1)),b("Turn right",()=>turn(1))),h("div",{class:"map-group"},ui.zoomOut,ui.zoomIn,b("Show all",()=>fit())),h("div",{class:"map-group"},ui.add,ui.edit)),
    ui.cutBox=h("div",{class:"map-cut"},ui.cutText,ui.cut,h("span",{},"Height")),ui.compass,ui.hint,ui.load,ui.word,ui.empty,ui.tip);
  ui.root=h("div",{class:"map-root","data-mode":"look"},ui.stage,h("aside",{class:"map-side"},ui.where,ui.find,ui.found,ui.details,h("section",{},h("h2",{},"Show"),ui.toggles),h("section",{},h("h2",{},"Miners and drilling rigs"),ui.rigs),h("section",{},h("h2",{},"Agents"),ui.agents)));
  pointers(ui.canvas);
  new ResizeObserver(resize).observe(ui.stage);
  const theme=()=>{colours=null;draw();};matchMedia("(prefers-color-scheme: dark)").addEventListener("change",theme);new MutationObserver(theme).observe(document.documentElement,{attributes:true});
  addEventListener("hashchange",()=>{if(S.shown&&!S.opening) fromAddress();});addEventListener("office-map",()=>refresh(false));document.addEventListener("visibilitychange",()=>{if(!document.hidden) refresh(true);});
}
function resize(){
  const r=ui.stage.getBoundingClientRect(),W=Math.round(r.width*devicePixelRatio),H=Math.round(r.height*devicePixelRatio);
  if(!W||W===ui.canvas.width&&H===ui.canvas.height) return;
  ui.canvas.width=W;ui.canvas.height=H;draw();
}
function fromAddress(){
  if(!location.hash.startsWith("#map")) return;
  const q=new URLSearchParams(location.hash.split("?")[1]||""),words=q.get("find");if(!words&&!q.get("at")) return;
  const at=(q.get("at")||"").split(",").map(Number);ui.find.value=words||"";
  const rig=at.length===3&&(S.all.rigs||[]).find(r=>r.x===at[0]&&r.y===at[1]&&r.z===at[2]&&(!q.get("dim")||r.dim===q.get("dim"))&&(!q.get("world")||r.world===q.get("world")));
  if(rig){search();showRig(rig);} else search(true);
}
async function show(section){
  if(!ui) build();
  if(ui.root.parentNode!==section) section.replaceChildren(ui.root);
  resize();                                                      // A page in the background gets no resize events, but its first fit needs the size.
  S.shown=true;colours=null;timers.forEach(clearInterval);timers=[setInterval(()=>refresh(false),5000),setInterval(()=>refresh(true),30000)];
  S.opening=true;                                               // News that arrives now would start the same work twice.
  try{await loadBase();if(S.base.chunks.length) S.chunks.size?await loadChunks():await enter();fromAddress();}catch(e){say(e.message);}finally{S.opening=false;}
  draw();
}
function hide(){S.shown=false;timers.forEach(clearInterval);timers=[];if(ui) ui.tip.hidden=true;}
return {show,hide};
})();
