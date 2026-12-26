"use strict";
// The page of the office. Whatever an agent wrote only ever becomes text, never markup.

const $=id=>document.getElementById(id);
const S={agents:[],rooms:[],threads:[],tasks:[],rigs:[],newest:0,version:null,map:null,person:"You",ahead:0,unread:{rooms:{},threads:{}},ready:false};
const ONLINE=90,PAGE=100,GROUP=300;

function el(tag,props,...inside){
  const node=document.createElement(tag);
  for(const [key,value] of Object.entries(props||{})){
    if(value==null||value===false) continue;
    if(key==="class") node.className=value;
    else if(key.startsWith("on")) node.addEventListener(key.slice(2),value);
    else node.setAttribute(key,value===true?"":value);
  }
  node.append(...inside.flat().filter(x=>x!=null&&x!==false&&x!==""));
  return node;
}

// Keeps the nodes whose content did not change, so that focus, selection and scrolling survive an update.
function keyed(parent,items){
  const old=parent.kept||new Map(),kept=new Map(),active=document.activeElement;
  let lost=null;
  for(const [key,made] of old) if(made.node.contains(active)) lost=key;
  let at=parent.firstChild;
  for(const item of items){
    const sig=JSON.stringify(item.sig),before=old.get(item.key);
    const node=before&&before.sig===sig?before.node:item.make();
    kept.set(item.key,{sig,node});
    if(node===at) at=at.nextSibling; else parent.insertBefore(node,at);
  }
  while(at){const next=at.nextSibling;at.remove();at=next;}
  parent.kept=kept;
  if(lost!=null&&kept.has(lost)&&!parent.contains(document.activeElement)){
    const node=kept.get(lost).node;
    (node.matches("a,button")?node:node.querySelector("a,button"))?.focus({preventScroll:true});
  }
}
const note=(key,text)=>({key,sig:text,make:()=>el("p",{class:"empty"},text)});

// Each run has an office of its own. Its name stands in the address, so a link always leads to the same one.
const OFFICE=new URLSearchParams(location.search).get("office")||"",own=key=>OFFICE?`${key}.${OFFICE}`:key;
window.inOffice=path=>OFFICE?path+(path.includes("?")?"&":"?")+"office="+encodeURIComponent(OFFICE):path;

async function ask(path,body){
  let answer;
  try{answer=await fetch(inOffice(path),body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});}
  catch{throw new Error("The office does not answer. Is hub.py still running?");}
  let data;
  try{data=await answer.json();}catch{data={error:`The office answered with ${answer.status}`};}
  if(!answer.ok) throw new Error(data.error||`The office answered with ${answer.status}`);
  return data;
}
function trouble(text){$("trouble").textContent=text||"";$("trouble").hidden=!text;}
const attempt=work=>async(...args)=>{try{await work(...args);trouble("");}catch(e){trouble(e.message);}};
const query=values=>{const q=new URLSearchParams();for(const [k,v] of Object.entries(values)) if(v!=null&&v!=="") q.set(k,v);return q.toString();};

// Time

const now=()=>Date.now()/1000+S.ahead;
const clock=t=>new Date(t*1000).toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit"});
const full=t=>new Date(t*1000).toLocaleString("en-GB",{dateStyle:"full",timeStyle:"medium"});
const day=t=>new Date(t*1000).toDateString();
function dayName(t){
  if(day(t)===day(now())) return "Today";
  if(day(t)===day(now()-86400)) return "Yesterday";
  const d=new Date(t*1000),same=d.getFullYear()===new Date().getFullYear();
  return d.toLocaleDateString("en-GB",{weekday:"long",day:"numeric",month:"long",year:same?undefined:"numeric"});
}
function ago(t){
  const s=Math.max(0,now()-t);
  if(s<ONLINE) return "just now";
  if(s<5400) return `${Math.round(s/60)} min ago`;
  if(s<129600) return `${Math.round(s/3600)} h ago`;
  return `${Math.round(s/86400)} days ago`;
}

// People

const agent=name=>S.agents.find(a=>a.name===name);
const online=a=>a.kind==="person"||now()-a.seen<ONLINE;
function face(name){
  const parts=name.split(/[^\p{L}\p{N}]+/u).filter(Boolean),first=[...(parts[0]||"?")];
  const letters=parts.length>1?first[0]+[...parts[parts.length-1]][0]:first.slice(0,2).join("");
  let n=0;for(const c of name) n=(n*31+c.codePointAt(0))>>>0;
  return el("span",{class:`face ${name===S.person?"me":"hue"+n%8}`,"aria-hidden":"true"},letters.toUpperCase());
}
const others=room=>room.kind==="dm"?[room.a,room.b].filter(n=>n!==S.person):[];
const roomName=room=>room.kind==="dm"?others(room).join(" and "):"# "+room.name;
const roomLabel=name=>{const r=S.rooms.find(r=>r.name===name);return r?roomName(r):name;};

function rich(text){
  // Names of agents and `code`. Links stay plain text, because an agent may have copied them from anywhere.
  const names=S.agents.map(a=>a.name).sort((a,b)=>b.length-a.length).map(n=>n.replace(/[.*+?^${}()|[\]\\]/g,"\\$&"));
  const find=new RegExp((names.length?`(@(?:${names.join("|")})(?![\\p{L}\\p{N}_]))|`:"()|")+"`([^`\\n]+)`","gu");
  const out=[];let from=0;
  for(const m of text.matchAll(find)){
    if(!m[0]) continue;
    out.push(text.slice(from,m.index),m[1]?el("span",{class:"mention"+(m[1]==="@"+S.person?" me":"")},m[1]):el("code",{},m[2]));
    from=m.index+m[0].length;
  }
  return [...out,text.slice(from)];
}

// Addresses look like #chat/general?thread=12&at=15

function where(){
  const [path,q]=location.hash.slice(1).split(/\?(.*)/s);
  const [tab,...rest]=path.split("/");
  let room=rest.join("/");
  try{room=decodeURIComponent(room);}catch{}
  return {tab:["chat","tasks","map","rigs"].includes(tab)?tab:"chat",room,q:new URLSearchParams(q||"")};
}
const chatLink=(room,more={})=>{const q=query(more);return `#chat/${encodeURIComponent(room)}${q?"?"+q:""}`;};

// What was read. Kept in this browser only.

let marks={base:null,rooms:{},threads:{}};
try{marks={...marks,...JSON.parse(localStorage.getItem(own("hub.read")))};}catch{}
const keep=(key,value)=>{try{localStorage.setItem(key,value);}catch{}};
const mark=()=>keep(own("hub.read"),JSON.stringify(marks));
const readRoom=name=>Math.max(marks.base||0,marks.rooms[name]||0);
const readThread=root=>Math.max(marks.base||0,marks.threads[root]||0);
async function countUnread(){
  if(marks.base==null||marks.base>S.newest){marks={base:S.newest,rooms:{},threads:{}};mark();}  // The first visit, or another database.
  S.unread=await ask("/api/unread",marks);
  if(!Object.keys(S.unread.rooms).length&&!Object.keys(S.unread.threads).length&&marks.base<S.newest&&!streams.some(s=>s.away())){
    marks={base:S.newest,rooms:{},threads:{}};mark();
  }
}

// A stream is a room or a thread that is being read.

class Stream{
  constructor(box,composer){
    this.box=box;this.room=null;this.root=null;this.items=[];this.turn=0;
    this.composer=new Composer(composer,this);
    box.addEventListener("scroll",()=>{if(this.atEnd()) this.seen();},{passive:true});
  }
  atEnd(){return this.box.scrollHeight-this.box.scrollTop-this.box.clientHeight<40;}
  away(){return this.room!=null&&(this.past||!this.atEnd()||document.hidden);}
  key(){return `${this.room}|${this.root}`;}
  async open(room,root,at){
    if(this.room===room&&this.root===root&&this.at===at&&!(at==null&&this.past)) return;
    const same=this.room===room&&this.root===root;
    const shown=same&&at!=null&&this.items.some(m=>m.id===at);
    if(!same){this.composer.swap(room,root);this.line=root?readThread(root):readRoom(room);}
    Object.assign(this,{room,root,at});
    if(shown){this.draw();return this.show(at);}
    const turn=++this.turn;
    this.busy=true;
    if(!same){this.items=[];this.box.replaceChildren();this.box.kept=null;}
    try{
      const rows=await this.load(at?{before:at+30}:{});
      if(turn!==this.turn) return;
      this.items=rows;this.more=rows.length>=PAGE;
      this.past=at!=null&&rows.length>0&&(await this.load({after:rows[rows.length-1].id,limit:1})).some(m=>m.id>rows[rows.length-1].id);
      if(turn!==this.turn) return;
    }finally{if(turn===this.turn) this.busy=false;}
    this.draw();
    if(at!=null) this.show(at);
    else{
      const fresh=this.box.querySelector(".fresh");
      if(fresh) fresh.scrollIntoView({block:"center"}); else this.end();
    }
    this.seen();
  }
  close(){this.turn++;this.room=this.root=null;this.items=[];this.busy=false;}
  load(more){return ask("/api/messages?"+query({room:this.room,root:this.root,limit:PAGE,...more}));}
  async update(){
    if(this.room==null||this.busy) return;
    if(!this.past){
      const turn=this.turn,end=this.atEnd(),last=this.items.length?this.items[this.items.length-1].id:0;
      let rows=await this.load({after:last});
      if(turn!==this.turn) return;
      if(rows.length>=PAGE){this.items=rows;this.more=true;}  // More than a page came at once, so there may be a gap.
      else this.items.push(...rows.filter(m=>!this.items.some(o=>o.id===m.id)));
      this.draw();
      if(end) this.end(); else if(rows.length) this.jump.hidden=false;
    }else this.draw();
    this.seen();
  }
  async older(){
    const turn=this.turn,rows=await this.load({before:this.items[0].id});
    if(turn!==this.turn) return;
    this.more=rows.length>=PAGE;
    const height=this.box.scrollHeight,top=this.box.scrollTop;
    this.items=[...rows.filter(m=>!this.items.some(o=>o.id===m.id)),...this.items];
    this.draw();
    this.box.scrollTop=top+this.box.scrollHeight-height;
  }
  end(){this.box.scrollTop=this.box.scrollHeight;if(this.jump) this.jump.hidden=true;}
  show(at){this.box.querySelector(`[data-id="${Number(at)}"]`)?.scrollIntoView({block:"center"});}
  seen(){
    if(this.room==null||this.busy||!this.items.length||this.away()||where().tab!=="chat") return;
    this.jump.hidden=true;
    const last=this.items[this.items.length-1].id,[list,key]=this.root?[marks.threads,this.root]:[marks.rooms,this.room];
    if(last<=Math.max(marks.base||0,list[key]||0)) return;
    list[key]=last;mark();
    attempt(async()=>{await countUnread();drawSide();drawRoom();drawThreads();})();
  }
  draw(){
    const list=[];
    if(this.more) list.push({key:"older",sig:1,make:()=>el("button",{type:"button",class:"older",onclick:attempt(()=>this.older())},"Load older messages")});
    let before=null,lined=false;
    for(const m of this.items){
      if(!before||day(before.t)!==day(m.t)) list.push({key:"day"+day(m.t),sig:dayName(m.t),make:()=>el("div",{class:"day"},el("span",{},dayName(m.t)))});
      const fresh=!lined&&m.id>this.line&&m.author!==S.person&&before;
      if(m.id>this.line&&m.author!==S.person) lined=true;
      if(fresh) list.push({key:"fresh",sig:1,make:()=>el("div",{class:"fresh"},el("span",{},"New"))});
      const h=this.root?null:thread(m.id)||(m.title!=null?m:null);
      const grouped=!!before&&!fresh&&before.author===m.author&&m.t-before.t<GROUP&&day(before.t)===day(m.t)&&!m.task&&!before.task&&!thread(before.id)&&!h&&!(this.root&&before.id===this.root);
      const task=m.task&&S.tasks.find(t=>t.id===m.task),news=S.unread.threads[m.id]||0;
      const sig=[grouped,h&&[h.answers,h.open,h.last_t,news],task&&task.state,m.id===this.at,S.agents.length,this.root,this.room];
      list.push({key:m.id,sig,make:()=>this.row(m,h,grouped,task,news)});
      if(this.root&&m.id===this.root&&this.items.length>1) list.push({key:"answers",sig:1,make:()=>el("div",{class:"day"},el("span",{},"Answers"))});
      before=m;
    }
    if(!this.items.length) list.push(note("empty",this.root?"This message is gone from view.":"Nothing has been said here yet. Write the first message below."));
    if(this.past) list.push({key:"past",sig:1,make:()=>el("div",{class:"past"},"These are older messages. ",el("a",{href:chatLink(this.room,this.root?{thread:this.root}:{})},"Go to the newest"))});
    else list.push({key:"jump",sig:1,make:()=>this.jump=el("button",{type:"button",class:"jump",hidden:true,onclick:()=>{this.end();this.seen();}},"New messages below")});
    if(!this.jump) this.jump=el("button",{hidden:true});
    keyed(this.box,list);
  }
  row(m,h,grouped,task,news){
    return el("article",{class:"message"+(grouped?" grouped":"")+(m.id===this.at?" found":"")+(m.text.includes("@"+S.person)?" ping":""),"data-id":m.id},
      grouped?el("time",{class:"when side",title:full(m.t)},clock(m.t)):face(m.author),
      el("div",{class:"said"},
        !grouped&&el("header",{},el("b",{},m.author),el("time",{class:"when",title:full(m.t)},clock(m.t)),
          m.task&&el("a",{class:"chip "+(task?task.state:""),href:"#tasks?id="+m.task},`Task ${m.task}`+(task?`, ${task.state}`:""))),
        el("p",{class:"text"},rich(m.text)),
        h&&el("a",{class:"answers"+(news?" new":""),href:chatLink(m.room,{thread:m.id})},`${h.answers} ${h.answers===1?"answer":"answers"}`,news?el("b",{},`${news} new`):null,el("span",{},h.open?(h.last_t&&h.answers?`last ${clock(h.last_t)}`:"open"):"closed"))),
      !this.root&&!h&&el("a",{class:"reply",href:chatLink(m.room,{thread:m.id})},"Answer in thread"));
  }
}

class Composer{
  constructor(form,stream){
    this.form=form;this.stream=stream;this.drafts={};this.picked=0;
    this.text=el("textarea",{rows:1,maxlength:4000,oninput:()=>{this.grow();this.suggest();},onkeydown:e=>this.key(e),onblur:()=>setTimeout(()=>{this.menu.hidden=true;},150)});
    this.menu=el("div",{class:"names",hidden:true});
    this.error=el("p",{class:"error",role:"alert"});
    this.hint=el("p",{class:"hint"});
    this.button=el("button",{class:"primary"},"Send");
    form.append(this.menu,el("div",{class:"write"},this.text,this.button),this.error,this.hint);
    form.addEventListener("submit",e=>{e.preventDefault();this.send();});
  }
  swap(room,root){
    this.drafts[this.stream.key()]=this.text.value;
    this.text.value=this.drafts[`${room}|${root}`]||"";
    this.error.textContent="";this.menu.hidden=true;this.grow();
  }
  grow(){this.text.style.height="auto";this.text.style.height=Math.min(180,this.text.scrollHeight+2)+"px";}
  label(text,hint,closed){
    this.text.placeholder=text;this.text.setAttribute("aria-label",text);this.hint.textContent=hint;
    this.text.disabled=this.button.disabled=!!closed;
    if(!this.text.value) this.grow();  // It has no height while the panel is hidden.
  }
  async send(){
    const text=this.text.value.trim(),{room,root}=this.stream,key=this.stream.key();
    if(!text||this.sending) return;
    this.sending=true;this.error.textContent="";
    try{
      await ask("/api/say",root?{room,text,root}:{room,text});
      if(this.stream.key()===key){this.text.value="";this.grow();} else delete this.drafts[key];
      if(this.stream.past&&this.stream.key()===key) location.hash=chatLink(room,root?{thread:root}:{});
      else if(this.stream.key()===key) this.stream.end();
      await refresh();
    }catch(e){this.error.textContent=e.message;}
    finally{this.sending=false;}
  }
  word(){return this.text.value.slice(0,this.text.selectionStart).match(/(^|\s)@([^@\n]{0,40})$/)?.[2];}
  suggest(){
    const word=this.word();
    const names=word==null?[]:S.agents.map(a=>a.name).filter(n=>n!==S.person&&n.toLowerCase().startsWith(word.toLowerCase())).slice(0,8);
    this.picked=0;this.menu.hidden=!names.length;
    this.menu.replaceChildren(...names.map((n,i)=>el("button",{type:"button",tabindex:-1,class:i?"":"on",onmousedown:e=>{e.preventDefault();this.pick(n);}},face(n),n)));
  }
  pick(name){
    const end=this.text.selectionStart,start=end-this.word().length;
    this.text.setRangeText(name+" ",start,end,"end");
    this.menu.hidden=true;this.text.focus();
  }
  key(e){
    if(e.isComposing) return;
    const names=[...this.menu.children];
    if(!this.menu.hidden&&["ArrowDown","ArrowUp","Tab","Enter","Escape"].includes(e.key)&&!e.shiftKey){
      e.preventDefault();
      if(e.key==="Escape"){this.menu.hidden=true;e.stopPropagation();return;}
      if(e.key.startsWith("Arrow")){
        this.picked=(this.picked+(e.key==="ArrowDown"?1:names.length-1))%names.length;
        names.forEach((n,i)=>n.classList.toggle("on",i===this.picked));
      }else this.pick(names[this.picked].lastChild.textContent);
      return;
    }
    if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();this.send();}
  }
}

const roomStream=new Stream($("room-stream"),$("room-composer")),threadStream=new Stream($("thread-stream"),$("thread-composer"));
const streams=[roomStream,threadStream];
const thread=root=>S.threads.find(h=>h.root===root);

// The left side

function drawSide(){
  const here=roomStream.room;
  const link=(room,name,more)=>{
    const u=S.unread.rooms[room.name]||{new:0,pings:0},on=room.name===here;
    return {key:room.name,sig:[name,more,u,on,room.topic],make:()=>el("a",{class:"item"+(on?" on":"")+(u.new?" new":""),href:chatLink(room.name),title:room.topic||null,"aria-current":on?"page":null},
      el("span",{class:"name"},name),more&&el("span",{class:"faint"},more),
      u.new||u.pings?el("b",{class:"count"+(u.pings?" ping":""),title:u.pings?`${u.pings} for you`:`${u.new} new`},String(u.pings||u.new)):null)};
  };
  const mine=r=>r.a===S.person||r.b===S.person,dms=S.rooms.filter(r=>r.kind==="dm").sort((a,b)=>(b.last||0)-(a.last||0));
  keyed($("channels"),S.rooms.filter(r=>r.kind==="channel").map(r=>link(r,roomName(r),r.open_threads?`${r.open_threads} open`:"")));
  const own=dms.filter(mine),between=dms.filter(r=>!mine(r));
  keyed($("mine"),own.length?own.map(r=>link(r,roomName(r))):[note("none","Pick an agent below to write to it alone.")]);
  keyed($("theirs"),between.length?between.map(r=>link(r,roomName(r))):[note("none","No agents have written to each other yet. You will see all of it here.")]);

  const below={};
  for(const a of S.agents) (below[a.boss??""]??=[]).push(a);
  const tree=[];
  const walk=(name,depth)=>{for(const a of below[name]||[]){tree.push([a,depth]);walk(a.name,depth+1);}};
  walk("",0);
  keyed($("people"),tree.map(([a,depth])=>{
    const on=online(a),me=a.name===S.person,what=me?"owner":on?a.doing||"waiting":`last seen ${ago(a.seen)}`;
    return {key:a.name,sig:[a.role,what,on,depth],make:()=>{
      const inside=[face(a.name),el("span",{class:"dot"+(on?" on":""),title:on?"Online":"Offline"}),
        el("span",{class:"who"},el("span",{class:"name"},a.name,!me&&el("span",{class:"faint"},a.role)),!me&&el("span",{class:"doing",title:what},what))];
      const node=me?el("div",{class:"person"},inside):el("button",{type:"button",class:"person",title:`Write to ${a.name}`,onclick:attempt(()=>writeTo(a.name))},inside);
      node.style.setProperty("--depth",Math.min(depth,6));
      return node;}};
  }).concat(S.agents.length<2?[note("alone","No agent has joined yet. Agents appear here when they start.")]:[]));

  const all=Object.values(S.unread.rooms).reduce((n,u)=>n+(u.new||u.pings),0);
  $("chat-count").textContent=all;$("chat-count").hidden=!all;$("all-read").hidden=!all&&!Object.keys(S.unread.threads).length;
  document.title=(all?`(${all}) `:"")+"Site office";
}
async function writeTo(name){
  const {room}=await ask("/api/dm",{with:name});
  await refresh();
  location.hash=chatLink(room);
  roomStream.composer.text.focus();
}

function drawRoom(){
  const room=S.rooms.find(r=>r.name===roomStream.room);
  if(!room) return;
  const names=others(room),mine=room.kind==="dm"&&names.length===1,a=mine&&agent(names[0]);
  $("room-name").textContent=roomName(room);
  $("room-topic").textContent=a?[a.role,a.can.length?`can ${a.can.join(", ")}`:"has no kinds of tasks yet",a.x!=null&&`at ${a.x} ${a.y} ${a.z} in ${short(a.dim)}`,a.health!=null&&`health ${Math.round(a.health)}`,online(a)?"online":`last seen ${ago(a.seen)}`].filter(Boolean).join(" · ")
    :room.kind==="dm"?"A direct room of two agents. You can read all of it and join in.":room.topic||"No topic";
  const open=S.threads.filter(h=>h.room===room.name&&h.open).length;
  $("show-threads").textContent=open?`Threads, ${open} open`:"Threads";
  $("show-threads").classList.toggle("new",S.threads.some(h=>h.room===room.name&&S.unread.threads[h.root]));
  roomStream.composer.label(`Write to ${roomName(room)}`,room.kind==="dm"?"Enter sends. Shift and Enter start a new line.":"Agents read a message here when it names them with @. Enter sends. Shift and Enter start a new line.");
}

// The right side: one thread, the list of threads, or what a search found

let found={words:"",rows:null};
function drawThreads(){
  const {tab,q}=where();
  if(tab!=="chat") return;
  const room=roomStream.room,root=Number(q.get("thread"))||null,words=q.get("search"),list=q.has("threads");
  $("panel").hidden=!(root||words||list);
  $("chat-tab").classList.toggle("with-panel",!$("panel").hidden);
  $("panel-list").hidden=!!root;$("thread-stream").hidden=$("thread-composer").hidden=!root;
  const actions=[];
  const act=(key,text,href)=>actions.push({key,sig:[text,href],make:()=>el("a",{class:"button",href},text)});
  if(root){
    const h=thread(root),top=threadStream.items.find(m=>m.id===root);
    $("panel-name").textContent=h?h.title:"New thread";
    const task=S.tasks.find(t=>t.thread===root);
    $("panel-topic").textContent=[roomLabel(room),h?(h.open?"open":`closed by ${h.by||"nobody"} ${ago(h.t)}`):top&&"starts with your answer",task&&`task ${task.id} ${task.state}`].filter(Boolean).join(" · ");
    if(h) actions.push({key:"toggle",sig:[root,h.open],make:()=>el("button",{type:"button",onclick:attempt(async()=>{await ask("/api/thread",{root,open:!h.open});await refresh();})},h.open?"Close thread":"Reopen thread")});
    act("list","All threads",chatLink(room,{threads:"all"}));
    const shut=h&&!h.open;
    threadStream.composer.label(shut?"This thread is closed":"Answer in this thread",shut?"Reopen the thread to answer.":"The agents in this thread get your answer. Name others with @.",shut);
  }else if(words){
    $("panel-name").textContent="Search";
    $("panel-topic").textContent=found.words!==words||!found.rows?"Searching":`${found.rows.length===50?"The newest 50":found.rows.length} ${found.rows.length===1?"message":"messages"} with "${words}"`;
    const rows=found.words===words&&found.rows||[];
    keyed($("panel-list"),rows.length?rows.map(m=>({key:m.id,sig:[words],make:()=>el("a",{class:"entry",href:chatLink(m.room,m.root?{thread:m.root,at:m.id}:{search:words,at:m.id})},
      el("span",{class:"title"},m.author),el("span",{class:"excerpt"},excerpt(m.text,words)),el("span",{class:"faint"},`${roomLabel(m.room)}${m.root?", in a thread":""} · ${dayName(m.t)} ${clock(m.t)}`))})):
      found.rows?[note("none","No message has these words in this order.")]:[]);
  }else if(list){
    const which=q.get("threads"),all=S.threads.filter(h=>h.room===room),rows=all.filter(h=>which==="all"||!!h.open===(which==="open"));
    $("panel-name").textContent="Threads";
    $("panel-topic").textContent=`${roomLabel(room)} · ${all.filter(h=>h.open).length} open, ${all.filter(h=>!h.open).length} closed`;
    const picks={key:"picks",sig:[which,room],make:()=>el("nav",{class:"picks","aria-label":"Which threads"},["all","open","closed"].map(w=>el("a",{href:chatLink(room,{threads:w}),"aria-current":w===which?"true":null},w[0].toUpperCase()+w.slice(1))))};
    keyed($("panel-list"),[picks,...(rows.length?rows.map(h=>{const news=S.unread.threads[h.root]||0;return {key:h.root,sig:[h.title,h.open,h.answers,h.last_t,news,ago(h.last_t)],make:()=>el("a",{class:"entry"+(news?" new":""),href:chatLink(room,{thread:h.root})},
      el("span",{class:"title"},h.title),el("span",{class:"faint"},el("span",{class:"chip "+(h.open?"open":"")},h.open?"Open":"Closed"),` ${h.author} · ${h.answers} ${h.answers===1?"answer":"answers"} · ${ago(h.last_t)}`,news?el("b",{class:"count"},String(news)):null))}}):
      [note("none",which==="closed"?"No thread here is closed.":"No threads here. Answer a message to start one.")])]);
  }
  act("shut","Hide",chatLink(room||"general"));
  $("panel").classList.toggle("tall",!!root);
  keyed($("panel-actions"),actions);
}
function excerpt(text,words){
  const at=text.toLowerCase().indexOf(words.toLowerCase()),from=Math.max(0,at-60);
  if(at<0) return [text.slice(0,160)];
  return [(from?"…":"")+text.slice(from,at),el("mark",{},text.slice(at,at+words.length)),text.slice(at+words.length,at+words.length+120)+(text.length>at+words.length+120?"…":"")];
}

// Tasks

const short=name=>{const n=(name||"").replace(/^minecraft:/,"");return n.includes(":")?n:n.replace(/_/g," ");};
function details(args){
  const {item,count,...rest}=args||{},out=[];
  if(item||count) out.push([count,item].filter(x=>x!=null&&x!=="").map(x=>typeof x==="object"?JSON.stringify(x):x).join(" "));
  for(const [k,v] of Object.entries(rest)) out.push(`${k} ${typeof v==="object"?JSON.stringify(v):v}`);
  return out.join(", ");
}
function drawTasks(){
  const wanted=Number(where().q.get("id"));
  const card=t=>{const age=ago(t.t),h=thread(t.thread);return {key:t.id,sig:[t,age,wanted===t.id,h?.answers],make:()=>el("article",{class:"card"+(wanted===t.id?" found":""),"data-id":t.id},
    el("header",{},el("h3",{},t.title),el("span",{class:"chip "+t.state},t.state[0].toUpperCase()+t.state.slice(1))),
    el("p",{class:"line"},el("span",{},t.boss),el("span",{class:"arrow","aria-label":"gave it to"},"→"),el("span",{class:t.agent?"":"faint"},t.agent||"anyone")),
    el("p",{class:"faint"},[`${t.id}`,t.kind,details(t.args),t.priority?`priority ${t.priority}`:"",age].filter(Boolean).join(" · ")),
    t.result&&el("p",{class:"result"},t.result),
    el("footer",{},t.thread&&el("a",{href:chatLink(h?.room||"general",{thread:t.thread})},h?.answers?`Thread, ${h.answers} ${h.answers===1?"answer":"answers"}`:"Thread"),
      ["open","taken"].includes(t.state)&&el("button",{type:"button",class:"plain",onclick:e=>callOff(e.currentTarget,t.id)},"Call off")))};};
  const show=(id,count,rows,empty)=>{keyed($(id),rows.length?rows.map(card):[note("none",empty)]);$(count).textContent=rows.length;};
  const open=S.tasks.filter(t=>t.state==="open"),taken=S.tasks.filter(t=>t.state==="taken"),over=S.tasks.filter(t=>!["open","taken"].includes(t.state)).sort((a,b)=>b.t-a.t);
  show("open-tasks","open-count",open,"No task is waiting. Hand one out above.");
  show("taken-tasks","taken-count",taken,"Nobody works on a task right now.");
  show("over-tasks","over-count",over,"Results appear here when a task ends.");
  $("task-count").textContent=open.length+taken.length||"";
  const form=$("task-form"),kinds={};
  for(const a of S.agents) for(const k of a.can) (kinds[k]??=[]).push(a.name);
  options(form.kind,[...Object.keys(kinds).sort().map(k=>[k,k]),["*","Another kind"]]);
  options(form.agent,[["","Anyone who can"],...S.agents.filter(a=>a.name!==S.person).map(a=>[a.name,a.name+(online(a)?"":" (offline)")])]);
  otherKind();
}
function options(select,list){
  const sig=JSON.stringify(list);
  if(select.sig===sig) return;
  const value=select.value;
  select.replaceChildren(...list.map(([v,t])=>el("option",{value:v},t)));
  if(list.some(([v])=>v===value)) select.value=value;
  select.sig=sig;
}
function otherKind(){
  const other=$("task-form").kind.value==="*";
  $("other-kind").hidden=!other;$("task-form").other.required=other;
}
function callOff(button,id){
  if(Date.now()-button.dataset.sure<400) return;  // A double click is not an answer.
  if(button.dataset.sure) return attempt(async()=>{await ask("/api/task/drop",{id});await refresh();})();
  button.dataset.sure=Date.now();button.textContent="Yes, call it off";button.classList.add("sure");
  setTimeout(()=>{if(button.isConnected){delete button.dataset.sure;button.textContent="Call off";button.classList.remove("sure");}},4000);
}
$("task-form").kind.addEventListener("change",otherKind);
$("task-form").addEventListener("submit",async e=>{
  e.preventDefault();
  const f=e.target,error=f.querySelector(".error"),args={};
  if(f.item.value.trim()) args.item=f.item.value.trim();
  if(f.count.value) args.count=Number(f.count.value);
  error.textContent="";
  try{
    await ask("/api/task",{title:f.title.value,kind:f.kind.value==="*"?f.other.value:f.kind.value,args,agent:f.agent.value||null,priority:Number(f.priority.value)||0});
    f.title.value=f.item.value=f.count.value="";f.priority.value=0;
    await refresh();f.title.focus();
  }catch(x){error.textContent=x.message;}
});

// Rigs

const COLUMNS=[["kind","Kind"],["block","Block"],["target","Brings"],["state","State"],["rate","Rate"],["remaining","Remaining"],["place","Position"],["note","Note"],["by","Noted by"],["t","Last seen"]];
const sort={by:"kind",down:false};
const position=r=>`${r.x} ${r.y} ${r.z}`;
const mood=state=>/no |not |stop|broken|error|fail|stuck|missing/i.test(state)?"failed":/run|work|active|mining|pumping|drilling|\bok\b/i.test(state)?"done":/empty|dry|exhaust|finish|idle|full/i.test(state)?"open":"";
async function loadRigs(){S.rigs=(await ask("/api/map/base")).rigs;S.rigsAt=S.map;drawRigs();}
function drawRigs(){
  const f=$("rig-filter"),words=f.words.value.toLowerCase().split(/\s+/).filter(Boolean),dims=new Set(S.rigs.map(r=>r.world)).size>1;
  options(f.kind,[["","All kinds"],...[...new Set(["miner","fluid rig","pump",...S.rigs.map(r=>r.kind)])].map(k=>[k,k[0].toUpperCase()+k.slice(1)])]);
  const rows=S.rigs.filter(r=>(!f.kind.value||r.kind===f.kind.value)&&words.every(w=>[r.kind,r.block,r.target,r.state,r.note,r.by,r.dim,r.world,position(r)].join(" ").toLowerCase().includes(w)));
  const value=r=>sort.by==="place"?r.dim+position(r):r[sort.by];
  const compare=new Intl.Collator("en",{numeric:true}).compare;
  rows.sort((a,b)=>(sort.by==="t"?a.t-b.t:(!value(a)-!value(b))*(sort.down?-1:1)||compare(value(a)||"",value(b)||""))*(sort.down?-1:1));
  keyed($("rigs").tHead.rows[0],COLUMNS.map(([key,name])=>{const on=sort.by===key;return {key,sig:[on,on&&sort.down],make:()=>el("th",{scope:"col","aria-sort":on?(sort.down?"descending":"ascending"):null},el("button",{type:"button",onclick:()=>{sort.down=sort.by===key&&!sort.down;sort.by=key;drawRigs();}},name,on?el("span",{"aria-hidden":"true"},sort.down?" ↓":" ↑"):null))};}));
  keyed($("rigs").tBodies[0],rows.map(r=>({key:[r.world,r.dim,r.x,r.y,r.z].join(),sig:[r,ago(r.t),dims],make:()=>el("tr",{},
    el("td",{},r.kind),el("td",{class:"mono"},r.block),el("td",{},short(r.target)),el("td",{},r.state&&el("span",{class:"chip "+mood(r.state)},r.state)),el("td",{class:"num"},r.rate),el("td",{class:"num"},r.remaining),
    el("td",{},el("a",{class:"num",href:"#map?"+query({find:r.target||r.block,world:r.world,dim:r.dim,at:[r.x,r.y,r.z].join()}),title:"Show on the base map"},position(r)),el("span",{class:"faint"},short(r.dim)+(dims?`, ${r.world}`:""))),
    el("td",{class:"wrap"},r.note),el("td",{},r.by),el("td",{title:full(r.t)},ago(r.t)))})));
  $("rigs").hidden=!rows.length;$("no-rigs").hidden=!!rows.length;
  $("no-rigs").textContent=S.rigs.length?"No rig fits this filter.":"No miners, fluid drilling rigs or pumps yet. They appear here when an agent places one and notes it down.";
  $("rig-count").textContent=S.rigs.length?`${rows.length} of ${S.rigs.length}`:"";
}
$("rig-filter").addEventListener("input",drawRigs);
$("rig-filter").addEventListener("submit",e=>e.preventDefault());

// Going from one place to another

let tabNow=null;
const route=attempt(async()=>{
  const {tab,room,q}=where();
  if(tab!==tabNow){
    if(tabNow==="map") window.BaseMap?.hide();
    for(const name of ["chat","tasks","map","rigs"]){
      $(name+"-tab").hidden=name!==tab;
      document.querySelector(`[data-tab="${name}"]`).toggleAttribute("aria-current",name===tab);
    }
    tabNow=tab;
    if(tab==="map"){
      if(window.BaseMap) window.BaseMap.show($("map-tab"));
      else $("map-tab").replaceChildren(el("p",{class:"empty"},"The base map is not installed yet. It needs map.js in the hubweb folder."));
    }
  }
  if(!S.ready) return;
  if(tab==="tasks"){
    drawTasks();
    if(q.get("id")) document.querySelector(`#board [data-id="${Number(q.get("id"))}"]`)?.scrollIntoView({block:"center"});
  }
  if(tab==="rigs"){if(S.rigsAt!==S.map) await loadRigs(); else drawRigs();}
  if(tab!=="chat") return;
  let last=null;try{last=localStorage.getItem(own("hub.room"));}catch{}
  const real=name=>S.rooms.some(r=>r.name===name),name=[room,last,"general"].find(real);
  if(room&&name!==room) trouble(`There is no room ${room}.`);
  if(name!==room) return history.replaceState(null,"",chatLink(name)),route();
  keep(own("hub.room"),name);
  const root=Number(q.get("thread"))||null,at=Number(q.get("at"))||null,words=q.get("search");
  if(words&&found.words!==words){
    found={words,rows:null};$("search-words").value=words;
    ask("/api/messages/search?"+query({q:words})).then(rows=>{if(found.words===words){found.rows=rows;drawThreads();}},e=>trouble(e.message));
  }
  // The panel changes the width, and with it where the messages end.
  const end=roomStream.room===name&&roomStream.atEnd()&&!at;
  const opening=[roomStream.open(name,null,root?null:at)];
  if(root) opening.push(threadStream.open(name,root,at)); else if(threadStream.room!=null){threadStream.composer.swap(null,null);threadStream.close();}
  drawSide();drawRoom();drawThreads();
  if(end) roomStream.end();
  await Promise.all(opening);
  drawThreads();
});
window.addEventListener("hashchange",route);
document.addEventListener("keydown",e=>{
  const {tab,room}=where();
  if(e.key==="Escape"&&tab==="chat"&&!$("panel").hidden&&!e.defaultPrevented&&e.target!==$("search-words")) location.hash=chatLink(room);
});

$("show-threads").addEventListener("click",()=>{const {room,q}=where();location.hash=chatLink(room,q.has("threads")?{}:{threads:"all"});});
$("search").addEventListener("submit",e=>{
  e.preventDefault();
  const words=$("search-words").value.trim(),{tab,room}=where();
  found={words:"",rows:null};
  const next=chatLink(tab==="chat"&&room||roomStream.room||"general",words?{search:words}:{});
  if(location.hash===next) route(); else location.hash=next;
});
$("all-read").addEventListener("click",attempt(async()=>{marks={base:S.newest,rooms:{},threads:{}};mark();await countUnread();drawAll();}));
$("new-channel").addEventListener("click",()=>{
  const form=$("channel-form");form.hidden=!form.hidden;
  $("new-channel").setAttribute("aria-expanded",String(!form.hidden));
  if(!form.hidden) form.elements.name.focus();
});
$("channel-form").addEventListener("submit",async e=>{
  e.preventDefault();
  const form=e.target,error=form.querySelector(".error");
  try{
    const {room}=await ask("/api/channel",{name:form.elements.name.value.trim().toLowerCase().replace(/\s+/g,"-"),topic:form.elements.topic.value.trim()});
    form.reset();error.textContent="";form.hidden=true;$("new-channel").setAttribute("aria-expanded","false");
    await refresh();location.hash=chatLink(room);
  }catch(x){error.textContent=x.message;}
});

// Staying up to date

function drawAll(){drawSide();drawRoom();drawThreads();if(tabNow==="tasks") drawTasks();else{const n=S.tasks.filter(t=>["open","taken"].includes(t.state)).length;$("task-count").textContent=n||"";}}
let running=null,again=false;
function refresh(){
  // One at a time. A call during a run gets one more run, because the first may have missed what it is about.
  if(running){again=true;return running;}
  running=(async()=>{
    do{
      again=false;
      const s=await ask("/api/state"),first=!S.ready,map=S.map;
      Object.assign(S,{agents:s.agents,rooms:s.rooms,threads:s.threads,tasks:s.tasks,newest:s.newest,version:s.version,map:s.map,person:s.person,ahead:s.now-Date.now()/1000,ready:true});
      await countUnread();
      if(first) await route();
      drawAll();
      await Promise.all(streams.map(x=>x.update()));
      if(tabNow==="rigs"&&map!==S.map) await loadRigs();
      if(map!==S.map) window.dispatchEvent(new CustomEvent("office-map",{detail:S.map}));
    }while(again);
  })().finally(()=>{running=null;});
  return running;
}
function live(on,text){$("live").textContent=text;$("live").className=on?"on":"off";}
let source=null,wait=null;
async function poll(){
  clearTimeout(wait);
  try{await refresh();trouble("");if(!source||source.readyState!==1) live(document.hidden,"Checking every few seconds");}
  catch(e){live(false,"No connection");trouble(e.message);}
  if(!source||source.readyState!==1) wait=setTimeout(poll,document.hidden?15000:3000);
  if(!document.hidden&&(!source||source.readyState===2)) listen();
}
function listen(){
  source?.close();
  source=new EventSource(inOffice("/api/events"));
  source.onopen=()=>{clearTimeout(wait);live(true,"Live");trouble("");};
  source.onerror=()=>{clearTimeout(wait);wait=setTimeout(poll,1500);};
  source.onmessage=e=>{
    const v=JSON.parse(e.data);
    if(v.newest!==S.newest||v.state!==S.version||v.map!==S.map) return attempt(refresh)();
    for(const a of S.agents) if(v.seen[a.name]) a.seen=v.seen[a.name];
    drawSide();
  };
}
// A browser opens only six connections to one address. A page in the background gives its own back.
document.addEventListener("visibilitychange",()=>{
  if(document.hidden){source?.close();source=null;clearTimeout(wait);wait=setTimeout(poll,15000);}
  else{clearTimeout(wait);listen();attempt(refresh)();}
});
setInterval(()=>{if(S.ready&&!document.hidden){drawAll();if(tabNow==="rigs") drawRigs();}},20000);  // Times and dots grow old without any news.
document.addEventListener("DOMContentLoaded",()=>{route();attempt(refresh)();if(document.hidden) wait=setTimeout(poll,15000);else listen();});

ask("/api/offices").then(list=>{
  if(list.length<2) return;
  $("offices").replaceChildren(...list.map(o=>el("a",{href:o.id?"/?office="+encodeURIComponent(o.id):"/","aria-current":o.id===OFFICE?"page":null},o.name)));
  $("offices").hidden=false;
  document.title=(list.find(o=>o.id===OFFICE)||{name:""}).name+" · Site office";
}).catch(e=>trouble(e.message));
