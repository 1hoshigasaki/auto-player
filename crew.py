"""Several Auto Players in one world. One leads and hands out tasks, the others are workers that take whatever is on the board.

    python crew.py                      the board and what each worker does
    python crew.py add mine coal 1280   put a task on the board by hand. These come before the lead's own ones
    python crew.py drop 2               take one of those off again

The lead follows the technology as before and keeps its board up to date on the way. A worker is the same program with
another name (python progress.py run --port 8789 --worker 1 --wait). It only needs a method for each kind of task,
and those use what the lead can do already. A person or a model can add tasks in the same way.

Each player writes only its own save file and reads the others. All amounts in them are totals since the beginning, so
nothing is counted twice after a stop. Workers bring everything to crates of their own beside the storage wall, and the
lead takes things straight out of these.
"""
import argparse
import json
from collections import Counter
from math import ceil
from pathlib import Path
import sys
import time

import fieldbook
import outpost
from nether import ITEMS as NETHER_ITEMS
from planner import FEW, GEMS, HAMMERS, HARVEST, HAUL, LADDER, METALS, PICKS, SHOVEL, SMELT, TOOLS, output_count, refined
from progress import RUBBLE, Progress
from runner import Blocked, Halt, Left

CRATE="gtceu:bronze_crate"
SPOTS=[(10,2,10),(6,2,10),(10,3,10),(6,3,10)]  # On the furnace and the workbench beside the storage wall, within reach of where the lead stands.
LEVELS=(1,2,4)  # With nothing else to do the stock grows to this many times its size. The next tier needs it, and an idle worker brings nothing.
FIRST=2  # So many crates to begin with. The others when these fill up.
STAND=(8,1,11)  # Next to the lead.
FRESH=2700  # Seconds without a word from a worker before the lead does everything itself again.
AGAIN=600  # Before trying once more what did not work.
REST=30  # Between two looks at an empty board.
FULL=30  # Slots in use that end a trip.
STOCK={**dict.fromkeys(METALS,FEW),**dict.fromkeys(("minecraft:iron_ingot","minecraft:copper_ingot","gtceu:tin_ingot","minecraft:coal"),HAUL),
       "minecraft:redstone":FEW}  # What should always be there. Every tier needs a lot of it.
SPARE=2  # Hammers and shovels the lead keeps for itself.
KIT={"hammer":(4,2),"shovel":(1,0)}  # What a worker takes along, and without how many it does not leave. A long trip uses up all four hammers.


def read(path):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError): return {}


def write(path,data):
    temporary=path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data,indent=2),encoding="utf-8")
    fieldbook.swap(temporary,path)


def saves(lead):
    """The save files of all workers, by name."""
    return {p.name[len(lead.stem)+8:-5]:p for p in sorted(lead.parent.glob(lead.stem+".worker-*.json"))}


def orders(lead): return lead.with_name(lead.stem+".orders.json")  # What was added by hand.


def tool(item):
    return "hammer" if item in HAMMERS else "shovel" if item==SHOVEL or item.endswith("_spade") else None


def forms(graph,key):
    """Everything that smelts into this straight from the mine, with how much of it each gives."""
    return {raw:output_count(r,key) for r in graph.by_item.get(key,[]) if r["type"]==SMELT and len(r["in"])==1
            for raw in r["in"][0].get("items",[]) if refined(raw)}


def ore_named(word):
    """The item that a person means by coal or minecraft:coal. None when no worker can mine it."""
    word=word.strip().lower().replace(" ","_")
    names=[word] if ":" in word else ["minecraft:"+word,f"minecraft:{word}_ingot",f"gtceu:{word}_ingot","gtceu:raw_"+word,"gtceu:"+word]
    return next((i for i in names if mineable(i)),None)


def mineable(key):
    """Whether this comes out of ore in the overworld."""
    if key in NETHER_ITEMS: return False
    return key in METALS or key in GEMS or HARVEST.get(key,("",0))[0].endswith("_ore")


class Crew:
    """The side of the lead. Without any worker this does nothing."""
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        self.again=0

    @property
    def data(self): return self.route.data.get("crew") or {}
    def save(self,**values): self.route.keep(crew={**self.data,**values})
    def crates(self): return self.data.get("crates",[])
    def workers(self):
        world=self.route.data.get("world")
        return {name:d for name,p in saves(self.route.path).items() if (d:=read(p)).get("world")==world}

    def active(self): return any(time.time()-d.get("seen",0)<FRESH for d in self.workers().values())

    def digs(self,key):
        """Whether a worker brings this, so that the lead only fetches what it needs at once."""
        now=time.time()
        return any(now-d.get("seen",0)<FRESH and now-at<FRESH and (key==item or key in forms(self.factory.graph,item))
                   for d in self.workers().values() for item,at in d.get("lately",{}).items())

    def sync(self):
        """Add what the workers brought since the last look to the list of what is in storage."""
        credited={k:dict(v) for k,v in self.data.get("credited",{}).items()}
        stored,changed=dict(self.route.data.get("stored",{})),False
        for name,d in self.workers().items():
            mine=credited.setdefault(name,{})
            for item,n in d.get("delivered",{}).items():
                if n<=mine.get(item,0): continue
                stored[item]=stored.get(item,0)+n-mine.get(item,0)
                for key,each in {item:1,**{k:f[item] for k in (*METALS,*GEMS) if item in (f:=forms(self.factory.graph,k))}}.items():
                    self.factory.outlook[key]-=(n-mine.get(item,0))*each
                mine[item],changed=n,True
        if not changed: return
        self.route.keep(stored=stored,crew={**self.data,"credited":credited})
        if "at" in self.data: self.board()  # The worker who brought it stands there and waits for the next task.

    def counted(self):
        """The crates were just looked into, so everything delivered until now is on the list."""
        self.save(credited={name:d.get("delivered",{}) for name,d in self.workers().items()})

    def have(self,key,owned):
        """This with everything that smelts into it."""
        return owned[key]+sum(owned[raw]*n for raw,n in forms(self.factory.graph,key).items())

    def board(self):
        """What the workers should do, the most urgent first. First what the coming stages lack, then the stock."""
        owned,rows=self.route.owned(),[]
        for level in LEVELS:
            for key in {*self.factory.outlook,*STOCK}:
                if not mineable(key): continue
                have=self.have(key,owned)
                lack=self.factory.outlook[key]  # Already without what is there.
                short=max(lack,level*STOCK.get(key,0)-have)
                if short<8: continue
                rows.append((lack<=0,have/(have+short),-short,dict(kind="mine",item=key,count=ceil(max(short,min(FEW,HAUL))))))
            if rows: break
        mines=[r[-1] for r in sorted(rows,key=lambda r: r[:3])]
        lacking={i for t in mines for i in (t["item"],*forms(self.factory.graph,t["item"]))}
        self.save(at=time.time(),tasks=[*self.route.outposts.tasks(lacking),*mines])

    def serve(self):
        """Look after the workers between two parts of a job."""
        if not self.route.depot.settled() or not self.active(): return
        self.sync()
        if time.monotonic()<self.again: return self.board()
        try:
            self.crate(1)  # Tools before the second one, so that a worker starts sooner.
            for name,asked in self.waiting(): self.equip(name,asked)
            self.board()
            tight=max((d.get("tight",0) for d in self.workers().values()),default=0)
            self.crate(min(len(SPOTS),max(FIRST,tight+1)))
        except Halt: raise
        except Blocked as e:
            print("The workers have to wait.",e,flush=True)
            self.route.log.event("note",text=f"The workers have to wait. {e}")
            self.again=time.monotonic()+AGAIN
        self.board()

    def waiting(self):
        """Workers whose tools are not made yet, with what they asked for."""
        if not self.crates() or not self.active(): return []
        given=self.data.get("given",{})
        return [(name,asked) for name,d in self.workers().items() if (asked:=d.get("wants")) and asked["id"]!=given.get(name)]

    def between(self):
        """Make the tools while the lead waits at a machine. Only from what is at the base."""
        local,self.factory.local=self.factory.local,True
        try:
            for name,asked in self.waiting(): self.equip(name,asked)
        except Left: pass  # The plates are collected later, and then the rest is made.
        finally: self.factory.local=local
        return True

    def crate(self,number):
        """Place crates for deliveries until there are this many."""
        while (short:=number-len(self.crates()))>0:
            self.factory.ensure(CRATE,short)
            self.route.go_home()
            spot=self.route.depot.spot(SPOTS[len(self.crates())])
            pos=self.driver.do("place",item=CRATE,**dict(zip("xyz",spot))).get("pos",spot)
            self.save(crates=[*self.crates(),pos])

    def equip(self,name,asked):
        """Make the tools a worker asked for and put them into the crates."""
        items=Counter({self.factory.hammer if kind=="hammer" else self.factory.shovel:n for kind,n in asked["items"].items()})
        aims=self.data.get("aims",{})
        if (aim:=aims.get(name) or {}).get("id")!=asked["id"]:
            # Kept, for a wait may end this halfway. Counting anew would ask for a whole set on top of what is made.
            before=self.factory.stock()
            aim=dict(id=asked["id"],items={item:min(before[item],SPARE)+n for item,n in items.items()})  # What the lead has too many of goes along. Counting all of it once left seven hammers in its bag.
            self.save(aims={**aims,name:aim})
        for item,n in items.items(): self.factory.ensure(item,aim["items"].get(item,n))
        self.route.go_home()
        self.save(given={**self.data.get("given",{}),name:asked["id"]})  # First, or a stop in between makes everything twice.
        for item,n in items.items():
            for _ in range(n): self.stow(item)
        self.route.log.event("note",text=f"Tools for worker {name}. {dict(items)}")
        if self.route.log.desk: self.route.log.desk.tell(f"Worker-{name}","Your tools are in the crate: "+", ".join(f"{n} {i.split(':')[1].replace('_',' ')}" for i,n in items.items()))

    def stow(self,item):
        """One tool into the first crate with room. The first of all was full of ore and the worker left with one hammer less."""
        for pos in (crates:=self.crates()):
            try: return self.driver.transfer("insert",pos,"up",item,1)
            except Halt: raise
            except Blocked:
                if pos==crates[-1]: raise


class Worker(Progress):
    """Takes a task, does it with what every Auto Player can do, brings the result home and takes the next one."""
    def __init__(self,factory,lead,name,**options):
        self.lead,self.name=Path(lead),name
        super().__init__(factory,self.lead.with_name(f"{self.lead.stem}.worker-{name}.json"),**options)
        base=self.boss()
        corner=base["platform"]["corner"]
        factory.home=[c+s for c,s in zip(corner,STAND)]
        self.allowance=self.driver.remaining
        self.tried={}  # When to try a task again that did not work.
        # Nothing here is made or stored by the worker itself.
        factory.had_hammer=True
        factory.ensure=self.missing
        factory.outfit=lambda blocks,trail: factory.reason(blocks)
        factory.spare=lambda *a: None
        factory.retool=lambda: None
        factory.tidy=lambda *a,**k: self.shed()
        factory.restock=factory.pack=factory.unpack=factory.claim=factory.farm=factory.quarry=factory.between=factory.parallel_smelts=None
        self.driver.meanwhile=None
        self.no_shaft.add("shaft")  # Ladders take wood. With mining hammers a tunnel is quicker anyway.
        for key,table in (("drained",factory.drained),("dry",factory.failed_ores)):
            for ore,spots in base.get(key,{}).items(): table[ore]=[*table.get(ore,[]),*(s for s in spots if s not in table.get(ore,[]))]
        self.keep(home=factory.home,sites=[*self.data.get("sites",[]),*(s for s in base.get("sites",[]) if s not in self.data.get("sites",[]))])
        factory.looked[:]=[*factory.looked,*(p for p in base.get("looked",[]) if p not in factory.looked)]

    def missing(self,key,count=1,trail=()): raise Blocked(f"A worker does not make {key}")

    def boss(self):
        for _ in range(5):
            d=read(self.lead)
            if d: break
            time.sleep(1)
        if d.get("world")!=self.data["world"] or not (d.get("depot") or {}).get("home"): raise Halt("Workers need a lead with a finished storage wall in this world")
        return d

    def standing(self): return [self.factory.home]

    def run(self):
        kinds={"mine":self.mine,"collect":lambda task: outpost.collect(self,task)}
        while True:
            self.driver.remaining=self.allowance  # The limit is for one task, because a worker never finishes.
            self.keep(seen=time.time(),task=None)
            try: self.turn(kinds)
            except Halt: raise
            except Blocked as e: self.rest(f"Held up. {e}")

    def turn(self,kinds):
        self.deliver()  # A stop may have left something in the bag.
        if not self.equipped(): return self.rest("Waiting for tools")
        self.exhume()  # With tools. By hand it takes longer to dig through mud under water than the air lasts.
        task=self.choose(kinds)
        if not task: return self.rest("Nothing on the board")
        self.idle_note=""
        kind,item=task["kind"],task["item"]
        self.keep(task=task,lately={**self.data.get("lately",{}),item:time.time()})
        print("Task",task,flush=True)
        if self.log.desk: self.log.desk.begin(task)
        self.log.event("stage",name=f"{kind} {item} {task['count']}")
        before=Counter(self.data.get("delivered",{}))
        try: kinds[kind](task)
        except Halt: raise
        except Blocked as e:
            print("Task not finished.",e,flush=True)
            self.log.event("note",text=f"Task not finished. {e}")
        self.deliver()
        gained=Counter(self.data["delivered"])-before if "delivered" in self.data else Counter()
        useful=sum(gained.values()) if kind=="collect" else gained[item]+sum(gained[raw]*n for raw,n in forms(self.factory.graph,item).items())
        lately={k:v for k,v in self.data["lately"].items() if k!=item}
        if useful: self.keep(lately={**lately,item:time.time()},brought={**self.data.get("brought",{}),item:time.time()})
        else:  # The lead has to look for it after all.
            self.keep(lately=lately)
            self.tried[kind,item]=time.monotonic()+AGAIN
        if "id" in task: self.report(task,useful)
        if self.log.desk: self.settle(task,useful,gained)
        self.log.event("done",name=f"{kind} {item} gave {useful}")

    def settle(self,task,useful,gained):
        """Tell the office what the trip brought. A task from a person goes on until everything is there."""
        n=str(task.get("office",""))
        known=self.data.get("asked",{})
        so_far=known.get(n,dict(done=0,empty=0))
        now=dict(done=so_far["done"]+useful,empty=0 if useful else so_far["empty"]+1)
        self.log.desk.end({**task,"empty":now["empty"]},useful,gained,so_far["done"])
        if n: self.keep(asked={**{k:v for k,v in known.items() if int(k)>int(n)-50},n:now})

    def requested(self):
        """Tasks that people put into the office, less what earlier trips brought."""
        if not self.log.desk: return []
        done=self.data.get("asked",{})
        return [{**t,"count":max(1,t["count"]-done.get(str(t["office"]),{}).get("done",0))} for t in self.log.desk.asked(ore_named) or []]

    def rest(self,why):
        if self.idle_note!=why: self.log.event("note",text=why)
        self.idle_note=why
        self.driver.state()  # F8 has to work here as well.
        time.sleep(REST)

    # The board

    def others(self): return [t for name,p in saves(self.lead).items() if name!=self.name and time.time()-(d:=read(p)).get("seen",0)<FRESH and (t:=d.get("task"))]

    def choose(self,kinds):
        """The first task that nobody else has and that did not just fail."""
        taken={(t["kind"],t["item"]) for t in self.others()}
        crew=self.boss().get("crew") or {}
        rows=[*self.requested(),*read(orders(self.lead)).get("tasks",[]),*crew.get("tasks",[])]
        fits=[t for t in rows if t["kind"] in kinds and (t["kind"],t["item"]) not in taken and time.monotonic()>=self.tried.get((t["kind"],t["item"]),0)]
        # The board is only written now and then. What went home since then comes last.
        lately=self.data.get("brought",{})  # Not what was only begun. A stop right after the choice once sent the worker for more of what it had just unloaded.
        # For the first minutes not at all: the new board is on its way, and a trip for coal that was just unloaded takes half an hour.
        stale=lambda t: "office" not in t and "id" not in t and lately.get(t["item"],0)>crew.get("at",0)
        fits=[t for t in fits if not stale(t) or time.time()-lately[t["item"]]>180]
        return min(fits,key=lambda t: ("office" not in t,"id" not in t,"id" not in t and lately.get(t["item"],0)>crew.get("at",0)),default=None)

    def report(self,task,useful):
        """Take off what was done of a task that someone added by hand."""
        board=read(orders(self.lead))
        for t in board.get("tasks",[]):
            if t["id"]==task["id"]: t["count"]-=useful
        board["tasks"]=[t for t in board.get("tasks",[]) if t["count"]>0]
        write(orders(self.lead),board)

    # The crates

    def equipped(self):
        """Take tools out of the crates, and ask for the next set early enough that it lies there after this trip."""
        def held(): return Counter(kind for r in self.driver.state()["items"] if (kind:=tool(r["item"])))
        crew,left=self.boss().get("crew") or {},Counter()
        self.go_home()
        for pos in crew.get("crates",[]):
            for row in self.driver.port("inspect",pos,"up")["items"]:
                if not (kind:=tool(row["item"])): continue
                take=max(0,min(row["count"],KIT[kind][0]-held()[kind]))
                for _ in range(take): self.driver.transfer("extract",pos,"up",row["item"],1)
                left[kind]+=row["count"]-take
        have,asked=held()+left,self.data.get("wants") or {}
        lacks={k:min(n,2*n-have[k]) for k,(n,_) in KIT.items() if have[k]<2*n}
        if lacks and (not asked or asked["id"]==crew.get("given",{}).get(self.name)):
            self.keep(wants=dict(id=asked.get("id",0)+1,items=lacks))
            if self.log.desk: self.log.desk.tell("Lead","I need "+" and ".join(f"{n} {k}{'s' if n>1 else ''}" for k,n in lacks.items())+" for the next trips.")
        return all(held()[k]>=n for k,(_,n) in KIT.items())

    def deliver(self):
        """Everything but the tools goes into the crates."""
        self.shed()
        keep={LADDER,*RUBBLE,*PICKS}
        load={i:n for i,n in self.factory.stock().items() if i not in keep and not i.endswith(TOOLS) and not tool(i) and i[0]!="~"}
        if not load: return
        self.go_home()
        if spare:=[i for i,n in load.items() if n>=64 and i in self.presses()]:
            # 4000 graphite from the coal veins lay in the crates, a quarter of all the room, and nobody could unload anything.
            presses=self.presses()
            for raw in spare:
                while (k:=self.factory.stock()[raw]//9): self.driver.do("craft",recipe=presses[raw],count=min(7,k))
                load[raw+"_block"]=self.factory.stock()[raw+"_block"]
                load[raw]=self.factory.stock()[raw]
        while not (crates:=(self.boss().get("crew") or {}).get("crates",[])):
            self.keep(seen=time.time())
            self.rest("Waiting for a crate")
        for item,n in load.items():
            while n>0:
                moved=0
                for pos in crates:
                    try: moved=self.driver.port("insert",pos,"up",item=item,count=min(64,n))["moved"]
                    except Halt: raise
                    except Blocked: continue  # Full.
                    if moved: break
                # The last crate has to be used, so the lead places another one before that is full as well.
                self.keep(seen=time.time(),**(dict(tight=len(crates)) if pos==crates[-1] and len(crates)>=FIRST else {}))
                if not moved:
                    self.rest("The crates are full")
                    continue
                n-=moved
                delivered=self.data.get("delivered",{})
                self.keep(delivered={**delivered,item:delivered.get(item,0)+moved})

    # Kinds of tasks

    def mine(self,task):
        """One full bag. When the vein ends early, whatever else is on the board and close comes along."""
        factory,key=self.factory,task["item"]
        rows={t["item"]:t["count"] for t in (self.boss().get("crew") or {}).get("tasks",[]) if t["kind"]=="mine"}
        rows[key]=task["count"]
        factory.outlook=Counter(rows)
        raw=key
        if key in METALS:
            found=factory.search(lambda survey: [r for r in factory.graph.ore_routes(key,survey,3) if not factory.useless(survey,r[3])])
            if not found: raise Blocked("No ore found for "+key)
            _,minimum,raw,ore,recipe=found[0]
            factory.sources[raw]=(ore,minimum)
            factory.outlook[raw]=ceil(task["count"]/output_count(recipe,key))
        factory.weary=False
        factory.gather(raw,1,())
        for _ in range(4):
            if self.slots()>=FULL or factory.fragile(): return
            near=[r for r in factory.in_sight(factory.look(),factory.stock()) if r[0]<=96]
            if not near: return
            before=self.slots()
            self.keep(seen=time.time())
            factory.outlook[near[0][1]]=max(factory.outlook[near[0][1]],near[0][2])
            factory.gather(near[0][1],1,())
            if self.slots()<=before: return


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action",nargs="?",choices=("show","add","drop"),default="show")
    p.add_argument("words",nargs="*",help="For add: kind, item and count. For drop: the number of the task")
    p.add_argument("--save",type=Path,default=Path(__file__).with_name("runtime")/"server-progress.json")
    args=p.parse_args()
    board=read(orders(args.save))
    tasks=board.get("tasks",[])
    if args.action=="add":
        if len(args.words)!=3 or args.words[0]!="mine" or not args.words[2].isdigit() or not int(args.words[2]): p.error("Give kind, item and count, for example mine coal 640")
        kind,item,count=args.words
        item=ore_named(item)
        if not item: p.error("Workers cannot mine that")
        board=dict(next=board.get("next",0)+1,tasks=[*tasks,dict(id=board.get("next",0)+1,kind=kind,item=item,count=int(count))])
        write(orders(args.save),board)
    if args.action=="drop":
        if len(args.words)!=1 or args.words[0] not in [str(t["id"]) for t in tasks]: p.error("Name the number of a task that was added by hand")
        board["tasks"]=[t for t in tasks if str(t["id"])!=args.words[0]]
        write(orders(args.save),board)
    for t in board.get("tasks",[]): print(f"{t['id']:3}",t["kind"],t["item"],t["count"])
    for t in (read(args.save).get("crew") or {}).get("tasks",[]): print("  ·",t["kind"],t["item"],t["count"])
    for name,path in saves(args.save).items():
        d=read(path)
        t=d.get("task")
        print("Worker",name,"·",f"{t['kind']} {t['item']} {t['count']}" if t else "no task","· last seen",round((time.time()-d.get("seen",0))/60),"minutes ago")


if __name__=="__main__": sys.exit(main())
