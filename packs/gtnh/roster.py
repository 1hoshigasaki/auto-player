"""Who does what. Gives the tasks on a board to one to five workers and notices when one of them gets nowhere.

    python packs/gtnh/roster.py             play the sample board with 1, 2, 3 and 5 workers and print how they do
    python packs/gtnh/roster.py trips 3     also show every trip of 3 workers

Nothing in here knows a pack. Kinds of tasks come from a catalogue (tasks.json beside this file), and a kind says which tools,
skills and machines it needs, how much it fills the storage, and with what it goes together on one trip.

The lead calls add, storage and assign. Every worker calls beat all the time, with a count of what it made so far, and deliver
when goods are in storage. The lead calls check now and then and acts on the events. All times are minutes and come from
the caller, so tests and the simulation need no clock. Nothing is locked: what is reserved follows from the tasks that are taken.
"""
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from itertools import count as numbers
from math import dist
from pathlib import Path
import json
import sys

URGENT=9  # From this priority on a task goes before everything, also before those that waited long.
SPEED=250  # Blocks in a minute on foot, with some climbing.
GATE=3  # Minutes to change the dimension.
AGE=30  # Minutes of waiting that count like one more priority.
STARVED=240  # After this long a task goes before all that are not urgent.
SILENT=5  # Minutes without a sign of life until the tasks go to somebody else.
AGAIN=30  # Minutes before the same worker gets a task back that it gave up.
TRIP=60  # Minutes of work that go into one trip.
DETOUR=2  # Extra minutes on the way that one more task may cost.
TIGHT,EASY=.1,.25  # Below the first share of free storage nothing that fills it goes out, until the second is reached.
QUICK=10  # Minutes of work that may still go along when others wait for what the trip brings.
OVERRUN=3  # Times the expected minutes until the lead hears of it.
LADDER=("retry","other way","give back")  # Then the lead is told.
CELL=6  # Blocks. Positions closer than this are the same place.
STILL=10  # Minutes without progress, when the kind does not say it.


class Refused(ValueError): pass


def number(v): return v["value"] if isinstance(v,dict) and "value" in v else v


@dataclass
class Task:
    id:str
    kind:str
    item:str=""
    count:int=1
    priority:float=0
    place:tuple=None
    dim:str="home"
    minutes:float=10  # Work for the whole count, without the way.
    after:tuple=()
    needs:dict=field(default_factory=dict)  # Machines or places that are taken as long as somebody works on this.
    tools:tuple=()
    skills:tuple=()
    slots:int=0  # Room in the bag.
    fills:int=0  # Room in the storage.
    ready:float=0  # Not before this time.
    wait:float=0  # Minutes after the work before it, for example until crops are ripe or a furnace is empty.
    finished:float=None
    order:str=""  # Parts of one order carry its name.
    left:int=None
    state:str="open"  # open, taken, done or parked. Only the lead takes a parked one up again.
    by:str=None
    started:float=None
    since:float=None  # When somebody could have started it for the first time.
    blocked:dict=field(default_factory=dict)
    told:bool=False
    who:str=None  # Who had it last and since when. Stays after the end, to learn how long work takes.
    began:float=None
    only:str=None  # The one worker that can do it, for example because it is about its own armor.
    info:dict=field(default_factory=dict)  # For whoever put it there. Nothing in here reads it.

    def __post_init__(self):
        self.left=self.count if self.left is None else self.left
        self.place=tuple(self.place) if self.place else None
    @property
    def work(self): return self.minutes*self.left/self.count


@dataclass
class Worker:
    name:str
    pos:tuple=(0,0,0)
    dim:str="home"
    tools:tuple=()
    skills:tuple=()
    slots:int=36
    seen:float=0
    trip:list=field(default_factory=list)
    orders:list=field(default_factory=list)
    mark:float=0  # Last progress.
    made:float=0
    near:dict=field(default_factory=dict)  # Closest it came to each spot it walked to.
    step:int=0
    trail:deque=field(default_factory=lambda: deque(maxlen=400))
    idle:float=None


class Roster:
    def __init__(self,kinds=None,capacity=None,home=(0,0,0),ages=(),age=None,batching=True):
        self.kinds,self.capacity,self.home=kinds or {},dict(capacity or {}),tuple(home)
        self.ages,self.age,self.batching=list(ages),age,batching
        self.tasks,self.workers={},{}
        self.free=self.total=None
        self.tight=False
        self.next=1
        self.ended={}  # When work that is off the board was finished, by order and by part.
        self.learned={}  # What that work took: {kind: {item: [minutes for one]}}.
        self.owner,self.turn={},{}  # Who does the standing jobs of a kind, and the last task of each job.
        self.hold=None  # Asked last, with the task and the worker. Gives a reason to wait, such as a trip into space without air.

    # The board

    def add(self,kind,item="",count=1,id=None,**more):
        """Put work on the board. The same work asked for twice only adds what is not on the way yet, and a parked
        one stays parked, or a board that is written again and again would bring it back. Large orders are cut into bags."""
        known=self.kinds.get(kind)
        if self.kinds and known is None: raise Refused(f"No task of the kind {kind}")
        known=known or {}
        if count<1: raise Refused("Ask for at least one")
        base={k:known[k] for k in ("tools","skills","needs","slots","fills") if k in known}
        base={**{k:number(v) for k,v in base.items()},**more}
        unknown=[k for k in base.get("needs",{}) if base["needs"][k]>self.capacity.get(k,1)]
        if unknown: raise Refused(f"There is not that much of {unknown[0]}")
        size=number((known.get("batch") or {}).get("size",count))
        minutes=base.pop("minutes",None)
        each=minutes/count if minutes is not None else number(known.get("minutes",10))/size
        place=tuple(base["place"]) if base.get("place") else None
        same=[t for t in self.tasks.values() if t.state!="done" and (t.kind,t.item,t.place,t.dim)==(kind,item,place,base.get("dim","home"))]
        if same and id is None:
            for t in same: t.priority=max(t.priority,base.get("priority",0))
            count-=sum(t.left for t in same)
            if count<1: return [t.id for t in same]
        name=id or f"{kind}-{self.next}"
        if name in self.ended or any(t.order==name for t in self.tasks.values()): raise Refused(f"{name} is on the board already")
        self.next+=1
        made=[]
        for n in numbers(1):
            part=min(size,count)
            t=Task(name if count<=size and n==1 else f"{name}/{n}",kind,item,part,minutes=each*part,order=name,**base)
            self.tasks[t.id]=t
            made.append(t.id)
            count-=part
            if count<1: return [t.id for t in same if id is None]+made

    def done(self,name):
        """Whether an order or one part of it is finished."""
        parts=[t for t in self.tasks.values() if name in (t.order,t.id)]
        return all(t.state=="done" for t in parts) if parts else name in self.ended

    def finished(self,name):
        """When an order or one part of it ended, or nothing."""
        parts=[t.finished for t in self.tasks.values() if name in (t.order,t.id)]
        return self.ended.get(name) if not parts else None if None in parts else max(parts)

    def prune(self,now,keep=(),after=60,most=5000):
        """Take finished orders off the board, or it grows for weeks. When they ended and what they took stays known. keep are names that somebody still asks about."""
        orders,trips={},{}
        for t in self.tasks.values():
            orders.setdefault(t.order,[]).append(t)
            if t.began is not None: trips.setdefault((t.who,t.began),[]).append(t)
        old=lambda t: t.state=="done" and now-t.finished>=after
        gone=[t for parts in orders.values() if all(old(t) and all(map(old,trips.get((t.who,t.began),[t]))) for t in parts) for t in parts]
        ids={t.id for t in gone}
        for (kind,item),found in self.measured([t for t in gone if t.began is not None]).items():
            row=self.learned.setdefault(kind,{}).setdefault(item,[])
            row+=found
            del row[:-5]
        for t in gone:
            self.ended[t.id]=t.finished
            self.ended[t.order]=max(self.ended.get(t.order,0),t.finished)
            del self.tasks[t.id]
        if len(self.ended)>most:
            asked={*keep,*(a for t in self.tasks.values() for a in t.after)}
            for name in sorted(self.ended,key=self.ended.get)[:len(self.ended)-most]:
                if name not in asked: del self.ended[name]
        return ids

    def behind(self,task):
        """Minutes of work that cannot start before this is done."""
        found,edge={},[task]
        while edge:
            t=edge.pop()
            for o in self.tasks.values():
                if o.id not in found and o.state!="done" and (t.order in o.after or t.id in o.after):
                    found[o.id]=o.work
                    edge.append(o)
        return sum(found.values())

    def reopen(self,id):
        t=self.tasks[id]
        if t.state=="parked": t.state,t.blocked,t.told="open",{},False

    def cancel(self,id,now):
        """Take a task off the board, also out of the hands of a worker."""
        t=self.tasks[id]
        if t.state=="done": return
        if t.by: self.release(t,now,tell=True)
        t.state="parked"

    def storage(self,free,total):
        """Free and all slots. Between the two limits it stays as it was, or the workers would be sent back and forth."""
        self.free,self.total=free,total
        share=free/total if total else 0
        self.tight=share<TIGHT or self.tight and share<EASY

    def background(self,task):
        """Work that only goes to somebody with nothing else to do. It has its own trip."""
        return bool(self.kinds.get(task.kind,{}).get("background"))

    # Who may do what

    def join(self,name,now=0,**more):
        self.workers[name]=Worker(name,seen=now,mark=now,**more)
        return self.workers[name]

    def used(self,without=None):
        held=Counter()
        for t in self.tasks.values():
            if t.state=="taken" and t.by!=without:
                held.update(t.needs)
                if t.place: held[t.dim,t.place]+=1
        return held

    def due(self,t):
        """When it can start as far as time goes. Only makes sense after the work before it is done."""
        return max([t.ready]+[o.finished+t.wait for o in self.tasks.values() if o.finished is not None and (o.id in t.after or o.order in t.after)]+[self.ended[a]+t.wait for a in t.after if a in self.ended])

    def available(self,t,now): return t.state=="open" and all(map(self.done,t.after)) and now>=self.due(t)

    def why_not(self,t,w,now):
        """Why this worker cannot take it now, or nothing."""
        if t.state!="open": return t.state
        if t.only and t.only!=w.name: return "belongs to somebody else"
        if not all(map(self.done,t.after)): return "waits for other work"
        if now<self.due(t): return "not ready yet"
        ages=self.kinds.get(t.kind,{}).get("ages")
        if ages and self.ages and self.age and not self.ages.index(ages[0])<=self.ages.index(self.age)<=self.ages.index(ages[-1]): return "wrong age"
        if set(t.tools)-set(w.tools): return "no "+", ".join(sorted(set(t.tools)-set(w.tools)))
        if set(t.skills)-set(w.skills): return "cannot "+", ".join(sorted(set(t.skills)-set(w.skills)))
        if t.blocked.get(w.name,0)>now: return "just gave it back"
        if t.slots>w.slots: return "bag too small"
        if t.fills and self.free is not None and (self.tight or t.fills>self.free-sum(o.fills for o in self.tasks.values() if o.state=="taken")): return "storage is full"
        used=self.used(w.name)  # Two jobs at one machine are one after the other in the same trip.
        if any(used[k]+n>self.capacity.get(k,1) for k,n in t.needs.items()): return "machine in use"
        if t.place and used[t.dim,t.place]: return "somebody is there"
        return self.hold(t,w) or "" if self.hold else ""

    def way(self,a,b):
        """Minutes between two spots, each a dimension and a position. Gates to other dimensions are at home."""
        if a[0]==b[0]: return dist(a[1],b[1])/SPEED
        return GATE+(dist(a[1],self.home) if a[0]=="home" else dist(b[1],self.home) if b[0]=="home" else 0)/SPEED

    def spot(self,t): return (t.dim,t.place or self.home) if t.place or t.dim!="home" else ("home",self.home)

    def score(self,t,w,now):
        waited=now-(t.since if t.since is not None else now)
        points=10*(t.priority+min(waited/AGE,8))
        if t.priority>=URGENT: points+=1000
        elif waited>=STARVED: points=300+min(waited,600)
        if self.tight and self.kinds.get(t.kind,{}).get("frees"): points+=500
        return points+min(15,self.behind(t)/10)-self.way((w.dim,w.pos),self.spot(t))

    # Handing out

    def assign(self,now):
        """Give work to everybody who is free. Returns the new trips as {name: [task ids]}."""
        for t in self.tasks.values():
            if t.since is None and self.available(t,now): t.since=now
        given={}
        while True:
            free=[w for w in self.workers.values() if not w.trip and now-w.seen<SILENT]
            lists={w.name:sorted(((self.score(t,w,now),t.id) for t in self.tasks.values() if t.state=="open" and not self.background(t) and not self.why_not(t,w,now)),reverse=True)[:6] for w in free}
            chosen=self.match([w for w in free if lists[w.name]],lists)
            if not chosen: break
            for name,id in chosen.items(): given[name]=[self.take(self.workers[name],self.tasks[id],now)]
        if self.batching:
            for name in given: given[name]+=self.along(self.workers[name],now)
        for w in self.workers.values():  # What is left over gets the background work.
            if w.trip or now-w.seen>=SILENT: continue
            spare=[(self.score(t,w,now),t.id) for t in self.tasks.values() if self.background(t) and not self.why_not(t,w,now)]
            if spare: given[w.name]=[self.take(w,self.tasks[max(spare)[1]],now)]
        for w in self.workers.values(): w.idle=None if w.trip else now if w.idle is None else w.idle
        return given

    def match(self,free,lists):
        """The best way to spread the tasks. One after the other would give the only task of a specialist to somebody else."""
        best=(0,{})
        def go(i,total,picked,used):
            nonlocal best
            if i==len(free):
                if total>best[0]: best=(total,dict(picked))
                return
            for points,id in lists[free[i].name]:
                t=self.tasks[id]
                more=Counter({**t.needs,**({(t.dim,t.place):1} if t.place else {})})
                if id in picked.values() or any(used[k]+n>(self.capacity.get(k,1) if k in t.needs else 1) for k,n in more.items()): continue
                if t.fills and self.free is not None and used["fills"]+t.fills>self.free: continue
                # Somebody at work is always worth more than nobody.
                go(i+1,total+10000+points,{**picked,free[i].name:id},used+more+Counter(fills=t.fills))
            go(i+1,total,picked,used)
        go(0,0,{},self.used()+Counter(fills=sum(t.fills for t in self.tasks.values() if t.state=="taken")))
        return best[1]

    def take(self,w,t,now):
        t.state,t.by,t.started=("taken",w.name,now)
        t.who,t.began=w.name,now
        w.trip.append(t.id)
        if len(w.trip)==1: self.fresh(w,now)
        return t.id

    def fresh(self,w,now):
        w.mark,w.near,w.step,w.made=now,{},0,0
        w.trail.clear()

    def friends(self,a,b):
        return a==b and bool(self.kinds.get(a,{}).get("batch")) or b in self.kinds.get(a,{}).get("goes_with",()) or a in self.kinds.get(b,{}).get("goes_with",())

    def along(self,w,now):
        """More tasks for the same trip, those that cost the shortest detour first."""
        added=[]
        first=self.tasks[w.trip[0]]
        if first.priority>=URGENT: return added
        while True:
            trip=[self.tasks[i] for i in w.trip]
            last,base=self.spot(trip[-1]),("home",self.home)
            room=w.slots-sum(t.slots for t in trip)
            time=TRIP-sum(t.work for t in trip)
            # Goods arrive when the trip ends. With more than one worker somebody else does the longer work meanwhile.
            if len(self.workers)>1 and any(map(self.behind,trip)): time=min(time,QUICK)
            fits=[]
            for t in self.tasks.values():
                if t.state!="open" or self.background(t) or t.dim!=first.dim or t.slots>room or t.work>time or not self.friends(first.kind,t.kind): continue
                extra=self.way(last,self.spot(t))+self.way(self.spot(t),base)-self.way(last,base)
                if extra<=DETOUR and not self.why_not(t,w,now): fits.append((extra,-self.score(t,w,now),t.id))
            if not fits: return added
            added.append(self.take(w,self.tasks[min(fits)[2]],now))

    def why_idle(self,name,now):
        """What keeps every open task from this worker, with how many tasks each reason holds back."""
        w=self.workers[name]
        return Counter(self.why_not(t,w,now) or "nothing" for t in self.tasks.values() if t.state!="done")

    # What the workers say

    def beat(self,name,now,pos=None,dim=None,made=None,action="",to=None):
        """A sign of life. Made is what it gained since the trip began, or how often a machine finished. Only a new
        high counts, because goods that go in and out of a chest are no progress. To is where it walks now, else its first task counts.
        Returns what the worker has to do differently."""
        w=self.workers[name]
        w.seen=now
        if pos: w.pos=tuple(pos)
        if dim: w.dim=dim
        w.trail.append((now,w.dim,tuple(int(v//CELL) for v in w.pos),action))
        if made is not None and made>w.made: w.mark,w.step,w.made=now,0,made
        if w.trip:
            # Walking counts as progress only while it comes closer than ever to a spot. Going to and fro between two does not.
            to=(w.dim,tuple(to)) if to else self.spot(self.tasks[w.trip[0]])
            far=self.way((w.dim,w.pos),to)*SPEED
            if far<=w.near.setdefault(str(to),far)-CELL: w.near[str(to)],w.mark=far,now
        orders,w.orders=w.orders,[]
        return orders

    def deliver(self,name,id,now,n=None):
        """Goods that are in storage. They count no matter who has the task now. Without a number all of it is done, and only the holder may say that."""
        t=self.tasks[id]
        if n is None and t.by!=name or t.state=="done": return False
        t.left=max(0,t.left-(t.left if n is None else n))
        if t.left: return True
        if t.by: self.release(t,now,tell=t.by!=name)
        t.state,t.finished="done",now
        return True

    def release(self,t,now,tell=False):
        w=self.workers[t.by]
        w.trip.remove(t.id)
        if tell: w.orders.append(dict(do="drop",task=t.id))
        self.fresh(w,now)
        t.state,t.by,t.started="open",None,None

    def give_back(self,name,id,now,why=""):
        """The worker cannot do it. Somebody else tries, and after that the lead has to think. Returns the event."""
        t=self.tasks[id]
        if t.by!=name: raise Refused(f"{name} does not have {id}")
        self.release(t,now,tell=True)
        t.blocked[name]=now+AGAIN
        others=[w for w in self.workers.values() if w.name not in t.blocked and t.only in (None,w.name) and now-w.seen<SILENT and not set(t.tools)-set(w.tools) and not set(t.skills)-set(w.skills)]
        if others and len(t.blocked)<2: return dict(event="given back",worker=name,task=id,why=why)
        t.state="parked"
        return dict(event="tell the lead",worker=name,task=id,why=why,tried=sorted(t.blocked),behind=round(self.behind(t)))

    def times(self,last=5):
        """Minutes that one of each (kind, item) really took, the way included: the middle of the last few. Work that was brought home together shares the time."""
        found=self.measured(self.tasks.values())
        for kind,items in self.learned.items():
            for item,v in items.items(): found[kind,item]=v+found.get((kind,item),[])
        return {k:sorted(v[-last:])[len(v[-last:])//2] for k,v in found.items()}

    def rounds(self,jobs,now,kind,item,able=None,alarm=False,never=()):
        """Standing jobs of one owner, for example of the worker who looks after power. every_h: so many hours after it was done last. on: only while there is an alarm.
        The owner stays the same as long as it is there, because it knows the place. Returns the new tasks."""
        known=self.kinds.get(kind,{})
        here=[w for w in self.workers.values() if now-w.seen<SILENT and (able is None or w.name in able) and not set(known.get("tools",()))-set(w.tools)]
        if not here: return []
        if self.owner.get(kind) not in [w.name for w in here]:
            self.owner[kind]=max(here,key=lambda w: (sum(t.kind==kind and t.who==w.name for t in self.tasks.values()),not w.trip)).name
        new=[]
        for n,job in enumerate(jobs):
            key=f"{item} {n}"
            last=self.tasks.get(self.turn.get(key))
            if last and last.state!="done":
                if last.state=="open": last.only=self.owner[kind]
                elif last.state=="parked": self.reopen(last.id)
                continue
            ended,urgent=self.finished(self.turn.get(key)),"on" in job
            if urgent and not alarm or ended is not None and now<ended+(10 if urgent else 60*job["every_h"]): continue
            often=urgent or job["every_h"]<6
            new+=self.add(kind,f"{item}: {job['do']}",id=f"round-{self.next}",only=self.owner[kind],priority=URGENT if urgent else 7,minutes=5 if often else number(known.get("minutes",10)),info=dict(text=job["do"]+"".join(f". Never {x}" for x in never)))
            self.turn[key]=new[-1]
        return new

    def measured(self,tasks):
        trips,found={},{}
        for t in tasks:
            if t.state=="done" and t.began is not None: trips.setdefault((t.who,t.began),{}).setdefault(t.finished,[]).append(t)
        for (_,at),ends in sorted(trips.items(),key=lambda x: x[0][1]):
            for end,tasks in sorted(ends.items()):
                whole=sum(t.minutes for t in tasks) or 1
                for t in tasks: found.setdefault((t.kind,t.item),[]).append((end-at)*t.minutes/whole/t.count)
                at=end
        return found

    # Looking after them

    def stuck(self,w,now):
        """What is wrong with this worker, or nothing. The first task of the trip is the one it works on."""
        t=self.tasks[w.trip[0]]
        kind=self.kinds.get(t.kind,{})
        limit,idle=number(kind.get("still",STILL)),now-w.mark
        if idle<limit/2: return ""
        if not kind.get("waits"):  # Whoever waits at a machine stands still and that is right.
            seen=[(d,cell) for at,d,cell,_ in w.trail if at>=w.mark]
            does=[a for at,*_,a in w.trail if at>=w.mark and a]
            if len(seen)>=8:
                if len(set(seen))==1: return "stands in the same place"
                if len(set(seen))<=len(seen)/3: return "walks in circles"
                if len(does)>=8 and len(set(does))<=len(does)/4: return "repeats the same actions"
        return "nothing gained" if idle>=limit else ""

    def check(self,now):
        """Look at everybody. Returns events for the lead, and puts orders for the workers into their next beat."""
        events=[]
        for w in self.workers.values():
            if w.trip and now-w.seen>=SILENT:
                lost=list(w.trip)
                for id in lost: self.release(self.tasks[id],now,tell=True)
                events.append(dict(event="handed over",worker=w.name,tasks=lost,last=(w.dim,w.pos),why="silent"))
            if not w.trip:
                if w.idle is not None and now-w.idle>=SILENT and now-w.seen<SILENT:
                    events.append(dict(event="idle",worker=w.name,why=dict(self.why_idle(w.name,now))))
                    w.idle=now  # Again after a while, not on every look.
                continue
            for id in w.trip:
                t=self.tasks[id]
                if not t.told and now-t.started>OVERRUN*(sum(self.tasks[i].work for i in w.trip)+2*self.way(("home",self.home),self.spot(t)))+STILL:
                    t.told=True
                    events.append(dict(event="takes too long",worker=w.name,task=id,minutes=round(now-t.started)))
            if not (why:=self.stuck(w,now)): continue
            step,id=LADDER[w.step],w.trip[0]
            if step=="give back":
                events.append(self.give_back(w.name,id,now,why))
                continue
            w.orders.append(dict(do=step,task=id,why=why))
            events.append(dict(event=step,worker=w.name,task=id,why=why))
            w.step,w.mark,w.near=w.step+1,now,{}
        if self.tight and not any(t.state in ("open","taken") and self.kinds.get(t.kind,{}).get("frees") for t in self.tasks.values()):
            events.append(dict(event="storage is full",why="nothing on the board makes room"))
        return events

    # Surviving a restart

    def dump(self):
        workers=[{**asdict(w),"trail":[]} for w in self.workers.values()]
        return json.dumps(dict(tasks=[asdict(t) for t in self.tasks.values()],workers=workers,free=self.free,total=self.total,tight=self.tight,next=self.next,age=self.age,ended=self.ended,learned=self.learned,owner=self.owner,turn=self.turn))

    def load(self,text):
        d=json.loads(text)
        self.tasks={t["id"]:Task(**t) for t in d["tasks"]}
        self.workers={w["name"]:Worker(**{**w,"pos":tuple(w["pos"]),"trail":deque(maxlen=400)}) for w in d["workers"]}
        for k in ("free","total","tight","next","age"): setattr(self,k,d[k])
        self.ended,self.learned=d.get("ended",{}),d.get("learned",{})
        self.owner,self.turn=d.get("owner",{}),d.get("turn",{})


def simulate(roster,step=.5,most=6000,silent=None,drain=0,log=None,world=None):
    """Play the board. Workers walk, work and bring everything home. Silent maps a name to the minute it disappears.
    Drain is how many slots of storage the machines empty in a minute. World is what runs beside the workers: it is called with the time and
    the step before work is handed out, may put work on the board, and returns True when the order it makes is finished."""
    r,silent=roster,silent or {}
    home,plans,busy,walked,trips=("home",r.home),{},Counter(),Counter(),0
    idle,wasted=0,0  # Minutes without work, and those of them with work on the board that this worker could do.
    events,now=[],0.
    alive=lambda n: now<silent.get(n,most+1)
    while now<most:
        if world(now,step) if world else not any(t.state in ("open","taken") for t in r.tasks.values()): break
        events+=[dict(e,at=now) for e in r.check(now)]
        for name,ids in r.assign(now).items():
            trips+=1
            if log: log(f"{now:6.1f} {name} {', '.join(f'{i} {r.tasks[i].item}'.strip() for i in ids)}")
            at,legs=(r.workers[name].dim,r.workers[name].pos),[]
            for id in ids:
                to=r.spot(r.tasks[id])
                legs+=[["walk",r.way(at,to),to,None],["work",r.tasks[id].work,to,id]]
                at=to
            plans[name]=legs+[["walk",r.way(at,home),home,None]]
        for name,w in r.workers.items():
            if w.trip or plans.get(name) or not alive(name): continue
            idle+=step
            wasted+=step*any(not r.why_not(t,w,now) for t in r.tasks.values() if t.state=="open")
        for name,w in r.workers.items():
            if not alive(name): continue
            left,legs=step,plans.get(name,[])
            while left>0 and legs:
                spent=min(left,legs[0][1])
                left-=spent
                if w.dim==legs[0][2][0]: w.pos=tuple(a+(b-a)*spent/legs[0][1] if legs[0][1] else b for a,b in zip(w.pos,legs[0][2][1]))
                legs[0][1]-=spent
                (busy if legs[0][0]=="work" else walked)[name]+=spent
                if legs[0][1]<=1e-9: w.dim,w.pos=legs.pop(0)[2]
            for o in r.beat(name,now+step,made=busy[name],action=legs[0][0] if legs else "",to=legs[0][2][1] if legs else None):
                if o["do"]=="drop": plans[name]=[l for l in legs if l[3]!=o["task"]]
            if not legs:
                for id in list(w.trip):
                    if r.free is not None: r.storage(r.free-r.tasks[id].fills,r.total)
                    r.deliver(name,id,now+step)
        if r.free is not None and drain: r.storage(min(r.total,r.free+drain*step),r.total)
        now+=step
    n=len(r.workers)
    return dict(workers=n,minutes=now,trips=trips,working=sum(busy.values())/n/now,walking=sum(walked.values())/n/now,idle=idle,wasted=wasted,
                left=sum(t.state!="done" for t in r.tasks.values()),events=events)


def sample(data,n,batching=True):
    """The sample board of a catalogue with so many workers."""
    s=data["sample"]
    r=Roster(data["kinds"],s["capacity"],s["home"],data["ages"],s["age"],batching)
    for t in s["tasks"]: r.add(**t)
    for i in range(n): r.join(f"worker-{i+1}",tools=tuple(s["tools"]),skills=tuple(s["skills"]),pos=tuple(s["home"]))
    return r


def table(data,sizes=(1,2,3,5)):
    rows=[(n,simulate(sample(data,n)),simulate(sample(data,n,False))) for n in sizes]
    return [dict(workers=n,hours=round(a["minutes"]/60,1),faster=round(rows[0][1]["minutes"]/a["minutes"],2),working=round(100*a["working"]),trips=a["trips"],
                 single_hours=round(b["minutes"]/60,1),single_trips=b["trips"]) for n,a,b in rows]


def main(args):
    data=json.loads(Path(__file__).with_name("tasks.json").read_text(encoding="utf-8"))
    print("| Workers | Hours | Faster | At work | Trips | Hours, one task a trip | Trips |\n|---|---|---|---|---|---|---|")
    for r in table(data): print(f"| {r['workers']} | {r['hours']} | {r['faster']} | {r['working']}% | {r['trips']} | {r['single_hours']} | {r['single_trips']} |")
    if args[:1]==["trips"]: simulate(sample(data,int(args[1])),log=print)


if __name__=="__main__": sys.exit(main(sys.argv[1:]))
