"""The desk of one bot in the office. It says there what the bot does, answers questions and picks up tasks from people.

The office only informs and hands out work. A problem with it never stops a run, so every call from the outside is guarded.
There is no language model in here: the bot follows its rules, and it says so when it does not understand something.
"""
from collections import Counter
import functools
import re
import time

from office import GENERAL, Office, PERSON, Refused

LEAD="Lead"
PROGRESS="progress"
MINE=re.compile(r"\bmine\s+(?:(\d+)\s*x?\s+)?([a-z0-9_:. ]+?)(?:\s+(\d+))?(?:\s+please)?\s*[.!?]*$",re.I)
TRACE=re.compile(r"\w+:\d+ [<>]")  # Notes for whoever repairs the code.
BEAT=3  # Seconds between two signs of life.
TRIES=3  # Trips without any of it, before a task of a person counts as failed.
PLAIN=re.compile(r"(pipe|cable|wire|casing|coil_block|torch|hatch|_bus|frame|slab|planks|dirt|sapling|bricks|deck|glass|ladder)s?$|torch")  # Too many of them for a label each.
FEW_BLOCKS=3  # A chunk with less than this of the base in it does not count as base.


def guarded(work):
    @functools.wraps(work)
    def go(self,*args,**named):
        if not self.office: return None
        try: return work(self,*args,**named)
        except Exception as e:  # A locked file or a full disk is no reason to stop mining.
            if str(e)!=self.last: print("The office did not work.",type(e).__name__,e,flush=True)
            self.last=str(e)
    return go


def said(name): return name.split(":")[-1].replace("_"," ")


def groups(places):
    """Machines of one kind side by side as one label. Places are (position, block, area, purpose)."""
    spots={tuple(p[0]):p for p in places if not PLAIN.search(p[1])}
    left,out=dict(spots),[]
    while left:
        first,row=left.popitem()
        cells,edge=[first],[first]
        while edge:
            x,y,z=edge.pop()
            for near in ((x+1,y,z),(x-1,y,z),(x,y+1,z),(x,y-1,z),(x,y,z+1),(x,y,z-1)):
                if near in left and left[near][1:3]==row[1:3]:
                    left.pop(near)
                    cells.append(near)
                    edge.append(near)
        why=next((spots[c][3] for c in sorted(cells) if spots[c][3]),"") if len(cells)==1 else ""
        out.append((said(row[1])+(f" ({len(cells)})" if len(cells)>1 else ""),"machine",[min(p) for p in zip(*cells)],[max(p) for p in zip(*cells)],why))
    return sorted(out)


def areas(places):
    boxes={}
    for pos,_,area,_ in places:
        if area: boxes.setdefault(area,[]).append(pos)
    return [(area.capitalize() if area.islower() else area,"area",[min(p) for p in zip(*cells)],[max(p) for p in zip(*cells)],"") for area,cells in sorted(boxes.items())]


class Desk:
    def __init__(self,name,boss=PERSON,role="worker",can=(),office=None,clock=time):
        self.name,self.clock,self.last,self.office=name,clock,"",None
        self.thread=self.task=None  # What is being worked on, as (title, thread) and as the number in the office.
        self.beaten=0
        self.can=can
        try:
            self.office=office or Office()
            if boss!=PERSON and not self.office.one("SELECT 1 FROM agent WHERE name=?",boss): self.office.join(boss,role="lead")
            self.office.join(name,boss,role,can)
            self.office.channel(PROGRESS,"What is being built")
            for h in self.office.threads(PROGRESS,True):  # A program that was stopped from outside could not close its own.
                if h["author"]!=name: continue
                self.office.say(name,PROGRESS,"Interrupted. I start again from here.",h["root"])
                self.office.set_thread(h["root"],name,False)
        except Exception as e:
            print("No office today.",type(e).__name__,e,flush=True)
            self.office=None

    # Being seen

    def attach(self,driver,world,log,called=lambda word: None):
        """Follow a run from now on. Called turns the word of a person into an item."""
        log.desk,look,self.called=self,driver.state,called
        self.world=world
        def state(*args,**named):
            s=look(*args,**named)
            if self.clock.time()-self.beaten>=BEAT: self.beat(s)
            return s
        driver.state=state

    @guarded
    def beat(self,s):
        self.beaten=self.clock.time()
        x,y,z=s["pos"]
        self.office.beat(self.name,world=self.world,dim=s.get("dimension",""),x=x,y=y,z=z,health=s.get("health"))
        self.answer(self.called)  # Also in the middle of a trip, because nobody waits ten minutes for a hello.

    @guarded
    def event(self,kind,data):
        """The run log hears about everything first."""
        o=self.office
        if kind=="start": return
        if kind=="stage":
            self.over("Left it for now")
            if self.task: return  # Has a thread of its own.
            title=f"Working on {said(data['name'])}"
            o.beat(self.name,doing=title)
            self.thread=(data["name"],o.open_thread(self.name,PROGRESS,title))
        elif kind=="done":
            if self.thread and self.thread[0]==data["name"]: self.over("Finished")
        elif kind=="note" and TRACE.search(data["text"]): return
        elif kind=="note" and self.thread: o.say(self.name,PROGRESS,data["text"],self.thread[1])
        elif kind=="note" and self.task: self.reply(data["text"])
        elif kind=="retry": o.say(self.name,GENERAL,f"Problem with {said(self.thread[0]) if self.thread else 'my task'}, trying again ({data['attempt']}). {data['reason']}")
        elif kind=="pause": o.say(self.name,GENERAL,"Waiting. "+data["reason"])
        elif kind=="end":
            self.over("Stopped")
            o.beat(self.name,doing="Not running")
            o.say(self.name,GENERAL,data["result"])

    def over(self,text):
        if self.thread:
            self.office.say(self.name,PROGRESS,text,self.thread[1])
            self.office.set_thread(self.thread[1],self.name,False)
        self.thread=None

    # Tasks

    @guarded
    def begin(self,task):
        """Take a task. One from the board of the lead gets its entry here now, on behalf of the lead who wrote that board."""
        number=task.get("office") or self.office.assign(LEAD,task.get("title") or f"Mine {said(task['item'])}, about {task['count']}",task["kind"],dict(item=task["item"],count=task["count"]),self.name)
        self.office.take(self.name,number)
        self.task=number
        self.office.beat(self.name,doing=self.office.task(number)["title"])

    def reply(self,text):
        root=self.office.task(self.task)["thread"]
        self.office.say(self.name,self.office.one("SELECT room FROM message WHERE id=?",root)["room"],text,root,self.task)

    @guarded
    def end(self,task,useful,trip,done=0):
        """After one trip. A person asked for a certain amount, so that task stays until it is all there. Done is what earlier trips brought."""
        if not self.task: return
        brought=", ".join(f"{n} {said(i)}" for i,n in Counter(trip).most_common(6)) or "nothing"
        count=task.get("asked",0)
        if not task.get("office"): self.office.finish(self.name,self.task,f"Brought {brought}.","done" if useful else "failed")
        elif done+useful>=count: self.office.finish(self.name,self.task,f"All {count} are here. The last trip brought {brought}.")
        elif task.get("empty",0)>=TRIES: self.office.finish(self.name,self.task,f"{TRIES} trips in a row brought none of it. {done} of {count} are here.","failed")
        else: self.reply(f"This trip brought {brought}. That makes {done+useful} of {count}.")
        self.task=None
        self.office.beat(self.name,doing="Between two tasks")

    @guarded
    def asked(self,called):
        """Open tasks from people that this bot may do, in the form of the board. Called turns a word into an item."""
        rows=[]
        for t in self.office.tasks("open")+self.office.tasks("taken",self.name):
            if t["boss"]==LEAD or t["kind"] not in self.can or t["agent"] not in (None,self.name): continue
            if t["kind"]!="mine":
                self.office.finish(PERSON if t["agent"] is None else self.name,t["id"],"The lead has the miners emptied by itself. Ask for mining instead.","failed")
                continue
            item,count=called(str(t["args"].get("item",""))),t["args"].get("count")
            if not item or not isinstance(count,int) or not 0<count<=100000:
                self.office.finish(PERSON if t["agent"] is None else self.name,t["id"],"A mining task needs an ore that is found in the overworld, and a count from 1 to 100000.","failed")
                continue
            rows.append(dict(kind=t["kind"],item=item,count=count,asked=count,office=t["id"],priority=t["priority"]))
        return sorted(rows,key=lambda t: (-t["priority"],t["office"]))

    # Being asked

    @guarded
    def answer(self,called,doing=""):
        """Reply to people. Bots never answer bots, or two of them would talk forever."""
        for m in self.office.inbox(self.name):
            if m["author"]!=PERSON or m["task"]: continue
            words=m["text"].replace("@"+self.name,"").strip()
            found=MINE.search(words)
            if found and (n:=found[1] or found[3]):
                item=called(found[2].strip())
                if not item: text=f"I know no ore called {found[2].strip()} in the overworld."
                else:
                    mine="mine" in self.can
                    self.office.assign(PERSON,f"Mine {n} {said(item)}","mine",dict(item=item,count=int(n)),self.name if mine else None)
                    text="It is on the board."+(" I start it after this trip." if mine else " The next free worker takes it.")
            elif re.search(r"\b(status|doing|progress|how)\b",words,re.I): text=doing or self.office.one("SELECT doing FROM agent WHERE name=?",self.name)["doing"] or "Nothing right now."
            else: text="I follow fixed rules and have no language model yet. I understand: mine 640 coal, and status."
            self.office.say(self.name,m["room"],text,m["root"] or (m["id"] if m["room_kind"]=="channel" else None))

    @guarded
    def tell(self,other,text): self.office.say(self.name,self.office.dm(self.name,other),text)

    # The map

    @guarded
    def survey(self,places,dim="minecraft:overworld"):
        """Bring the map up to date. Labels that a person removed stay away, and those a person made are never touched."""
        o,here=self.office,Counter((p[0][0]//16,p[0][2]//16) for p in places)
        known={(c["cx"],c["cz"]) for c in o.chunks(self.world) if c["dim"]==dim}
        for (cx,cz),n in here.items():
            if n>=FEW_BLOCKS and (cx,cz) not in known: o.add_chunk(self.world,dim,cx,cz,self.name)
        def key(text,kind,at): return (text,kind,*at)
        removed={key(r["text"],r["kind"],(r["x"],r["y"],r["z"])) for r in o.rows("SELECT * FROM label WHERE world=? AND dim=? AND gone_by=?",self.world,dim,PERSON)}
        rows=[r for r in areas(places)+groups(places) if key(r[0],r[1],r[2]) not in removed]
        wanted={key(*r[:3]) for r in rows}
        mine={key(r["text"],r["kind"],(r["x"],r["y"],r["z"])):r for r in o.labels(self.world) if r["by"]==self.name and r["dim"]==dim}
        for k,r in mine.items():
            if k not in wanted: o.unlabel(r["id"],self.name)
        for text,kind,at,to,note in rows:
            old=mine.get(key(text,kind,at))
            if not old or ([old["x2"],old["y2"],old["z2"]],old["note"])!=([*to],note): o.label(self.world,dim,text,kind,at,to,note,self.name)

    @guarded
    def rig(self,at,kind,block,dim="minecraft:overworld",**now): self.office.rig(self.world,dim,at,kind,block,self.name,**now)
