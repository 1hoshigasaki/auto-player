"""Miners that dig ore while everybody does something else. Each one stands on a small floor of its own above a vein.

    drum          naphtha, runs down into the generator
    generator  miner  crate

The lead builds them and the workers empty the crates. An LV miner takes 8 EU a tick, reaches 8 blocks to each side and
down to bedrock, and brings an ore every 8 seconds in this pack (read in the mod and its settings). It needs no drilling fluid.
"""
from collections import Counter
from math import dist
import time

import works
from planner import METALS, mineral
from runner import Blocked, Halt, put

MINER,GENERATOR,CRATE="gtceu:lv_miner","gtceu:lv_combustion","gtceu:bronze_crate"
WANT=1  # The first one dug its chunk empty in two and a half hours: 863 ores, what a worker brings in 20 minutes. Making and fuelling one takes the lead as long. Wider miners may be worth more.
SIZE=5  # Blocks of floor on each side.
REACH=4  # The miner may stand this far beside the middle of the ore it was meant for.
NEAR,FAR=40,170  # Blocks from home. Closer ones would dig below the base, and beyond that nobody passes by.
SECONDS=8  # For one ore.
BURNS=.5  # mB of clean naphtha in a second.
FUEL,LOW=4000,1500  # mB to begin with, and when to bring more.
PILE,SOON=1000,300  # Ores that make a trip worth it, and when one of them is missing.
SHORT,USEFUL,OTHER=6,1,.1  # What a seam is worth.


def raw(block):
    """What a miner brings from this ore."""
    kind=mineral(block)
    return f"{'minecraft' if kind in ('iron','copper','gold') else 'gtceu'}:raw_{kind}"


class Outposts:
    def __init__(self,route): self.route,self.factory,self.driver=route,route.factory,route.driver

    @property
    def all(self): return self.route.data.get("outposts",[])
    def keep(self,rows): self.route.keep(outposts=rows)
    def standing(self): return [o for o in self.all if o.get("done")]
    def able(self): return {"anchor","liquids"}<=set(self.driver.features) and bool(self.route.oil.data.get("clean"))

    # Where

    def columns(self):
        """Every chunk with known ore, the best first. An ore that is missing right now counts most."""
        crew,graph=self.route.crew,self.factory.graph
        from crew import forms
        lacking={t["item"] for t in crew.data.get("tasks",[])}|{k for k,n in self.factory.outlook.items() if n>0}
        useful={i for k in (*METALS,*lacking) for i in (k,*forms(graph,k))}
        urgent={i for k in lacking for i in (k,*forms(graph,k))}
        found={}
        for s in self.route.data.get("sites",[]):
            if not s["block"].endswith("_ore"): continue
            x,y,z=s["pos"]
            found.setdefault((x//16,z//16),{}).setdefault(mineral(s["block"]),set()).add(y//16)
        rows,home=[],self.factory.home
        used={tuple(o["chunk"]) for o in self.all}|{tuple(c) for c in self.route.data.get("no_miner",[])}
        dug={i for o in self.standing() if not self.told(o).get("empty") for i in o["ores"]}  # Another one of these brings little. Four iron veins came before the coal that every trip went for.
        dug|={i for k in METALS if dug&{k,*forms(graph,k)} for i in forms(graph,k)}-urgent  # Raw iron as well then, not only hematite.
        for chunk,seams in found.items():
            middle=[chunk[0]*16+8,home[1],chunk[1]*16+8]
            if chunk in used or not NEAR<=dist(middle[::2],home[::2])<=FAR: continue
            worth={raw(k):len(ys)*(OTHER if raw(k) in dug else SHORT if raw(k) in urgent else USEFUL if raw(k) in useful else OTHER) for k,ys in seams.items()}
            rows.append((sum(worth.values())-dist(middle[::2],home[::2])/100,chunk,sorted(worth,key=lambda k: -worth[k])))
        return sorted(rows,reverse=True)

    # Building

    def unproven(self):
        """See first what one brings."""
        return len(rows:=self.standing())==1 and not rows[0].get("proven") and not self.told(rows[0])
    def ready(self): return self.unproven() or not self.able() or len(self.standing())>=WANT or not self.unfinished() and not self.columns()
    def unfinished(self): return next((o for o in self.all if not o.get("done")),None)

    def build(self):
        while not self.ready():
            post=self.unfinished()
            if post and not post.get("corner"):  # Nothing is there yet, and something else can be short by now.
                self.keep([o for o in self.all if o["id"]!=post["id"]])
                post=None
            if not post:
                post=dict(id=max((o["id"] for o in self.all),default=0)+1,chunk=list(self.columns()[0][1]),ores=self.columns()[0][2])
                self.keep([*self.all,post])
            self.raise_one(post)

    def change(self,post,**values):
        post.update(values)
        self.keep([post if o["id"]==post["id"] else o for o in self.all])

    def give_up(self,post,why):
        """Nothing stands there yet, so another place can be tried."""
        self.route.log.event("note",text=f"No miner at chunk {post['chunk']}. {why}")
        self.route.keep(outposts=[o for o in self.all if o["id"]!=post["id"]],no_miner=[*self.route.data.get("no_miner",[]),post["chunk"]])

    def raise_one(self,post):
        self.pack(post)
        x,z=(c*16+8 for c in post["chunk"])
        if not post.get("corner"):
            self.driver.hop(x,z)
            self.emerge(x,z)
            found=self.driver.do("plot",count=SIZE)
            corner=found.get("corner") if found else None
            if not corner or max(abs(corner[0]+2-x),abs(corner[2]+2-z))>REACH: return self.give_up(post,"No open ground right above the ore")
            self.change(post,corner=corner)
        at=lambda dx,dy,dz: [post["corner"][0]+dx,post["corner"][1]+dy,post["corner"][2]+dz]
        feet=at(2,1,4)
        if not post.get("floor"):
            area=dict(zip("xyz",post["corner"]),count=SIZE)
            for _ in range(6):
                left=self.driver.do("gaps",**area)
                if not left["missing"] and not left["above"]: break
                self.driver.do("platform",**area)
            else: raise Blocked(f"The floor for the miner at {post['corner']} does not get done")
            self.change(post,floor=True)
        spots=dict(miner=at(2,1,2),generator=at(1,1,2),crate=at(3,1,2),drum=at(1,2,2),feet=feet)
        for name,item in (("miner",MINER),("generator",GENERATOR),("crate",CRATE),("drum",works.DRUM)):
            self.driver.walk(feet,recover=True)
            if self.route.plant.block_at(spots[name])!=item: put(self.driver,item,spots[name],feet)
        for action,name,side in (("face","miner","south"),("face","generator","east"),("output_items","miner","east"),("output_fluids","drum","down")):
            self.driver.port(action,spots[name],side)
        self.change(post,**spots)
        self.pour(post)
        result=self.driver.do("anchor",x=spots["miner"][0],z=spots["miner"][2])  # It only works while its chunk is loaded.
        if result["problem"]: self.route.log.event("note",text=f"The chunk of miner {post['id']} does not stay loaded. {result['problem']}")
        for _ in range(12):
            seen=self.driver.port("inspect",spots["miner"],"down")
            if seen.get("getStatus")=="WORKING" or seen["items"]: break
            time.sleep(5)
        else: raise Blocked(f"The miner at {spots['miner']} does not start. It says {seen.get('getStatus')} with {seen.get('getEnergyStored')} EU")
        self.change(post,done=True,born=time.time())
        self.route.log.event("note",text=f"Miner {post['id']} runs at {' '.join(map(str,spots['miner']))}. It digs "+", ".join(i.split(':')[1].removeprefix('raw_') for i in post["ores"][:5]))
        self.show()
        self.route.go_home()

    def emerge(self,x,z):
        """The way there can end in a cave below the spot, and from there no ground for the floor is in sight."""
        if self.driver.outside(): return
        self.driver.surface()
        if self.driver.outside(): return
        self.driver.walk(self.driver.do("probe",x=x,y=40,z=z)["top"],recover=True)

    def pack(self,post):
        """Everything in the bag before leaving. What stands already is not made again."""
        standing=lambda name,item: post.get(name) and self.route.plant.block_at(post[name])==item
        parts={i:1 for n,i in (("miner",MINER),("generator",GENERATOR),("crate",CRATE)) if not standing(n,i)}
        self.factory.batch(parts)
        self.factory.ensure(works.DRUM,2)  # One to place and one to carry.
        self.fetch_fuel()
        if not post.get("floor") and (short:=2*SIZE*SIZE-self.route.rock())>0: self.route.quarry(short)
        self.factory.ensure(works.TOOLS[0])  # The wrench.
        for item in parts:
            if not self.factory.stock()[item]: self.route.fetch(item,1)
        if gone:=[i for i in parts if not self.factory.stock()[i]]: raise Blocked("Not packed for the miner: "+", ".join(gone))

    # Fuel

    def fetch_fuel(self):
        """A drum with clean naphtha for the way."""
        from oil import FUEL as RAW, GAIN, NAPHTHA, WASH
        oil,fetched=self.route.oil,False
        for _ in range(40):
            oil.pick(NAPHTHA)
            if sum(r["amount"] for r in oil.drums(NAPHTHA))>=FUEL: return
            at,feet=oil.ample()
            if oil.level(at,feet)[1]>=FUEL: oil.tap(at,feet,"up")
            else:
                left=oil.feed()  # Not the whole service. That pours it all into the drum of the furnace, and the generators there drank five washes in a row.
                raw=oil.wash()
                if oil.drums(NAPHTHA): continue
                if not fetched and GAIN*(left+oil.crude())+raw+sum(r["amount"] for r in oil.drums(RAW))<WASH:
                    # Nothing more can come. The bot walked between the empty drums for ten minutes.
                    self.route.log.event("note",text="No oil is left for the fuel of a miner. Off to fetch some")
                    fetched=True
                    oil.trip()
                    continue
                if not (self.driver.meanwhile and self.driver.meanwhile(60,"naphtha")): time.sleep(5)
        raise Blocked("No naphtha for a miner")

    def pour(self,post):
        from oil import NAPHTHA
        self.driver.walk(post["feet"],recover=True)
        for row in self.route.oil.drums(NAPHTHA): self.driver.port("fill",post["drum"],"up",item=row["item"],slot=row["slot"])
        self.change(post,fuel=sum(t["amount"] for t in self.driver.port("inspect",post["drum"],"up")["tanks"]),fueled=time.time())

    def fuel(self,post): return post.get("fuel",0)-BURNS*(time.time()-post.get("fueled",0))
    def thirsty(self): return [o for o in self.standing() if not self.told(o).get("empty") and self.fuel(o)<LOW]

    def refuel(self):
        for post in self.thirsty():
            self.fetch_fuel()
            self.driver.hop(*post["feet"][::2])
            self.pour(post)
        self.route.go_home()

    # What the workers found there

    def told(self,post):
        """The latest word of any worker about this miner."""
        rows=[r for d in self.route.crew.workers().values() if (r:=d.get("posts",{}).get(str(post["id"])))]
        return max(rows,key=lambda r: r["t"],default={})

    def tasks(self,lacking):
        """For the board. Crates with enough in them, the fullest first."""
        rows=[]
        for o in self.standing():
            told=self.told(o)
            if told.get("empty") and not told.get("left"): continue
            if told and not o.get("proven"): self.change(o,proven=True)
            n=told.get("left",0)+round((time.time()-max(o["born"],told.get("t",0)))/SECONDS)
            if n<(SOON if set(o["ores"])&lacking or not o.get("proven") else PILE): continue  # The next miners wait for word from the first.
            rows.append((n,dict(kind="collect",item=o["ores"][0],count=min(n,34*64),post=o["id"],title=f"Empty the crate of miner {o['id']}")))
        return [r for _,r in sorted(rows,key=lambda r: -r[0])]

    def show(self):
        """On the website, with the pumps."""
        if not (desk:=self.route.log.desk): return
        for o in self.standing():
            told=self.told(o)
            desk.rig(o["miner"],"miner",MINER,target=", ".join(i.split(":")[1].removeprefix("raw_").replace("_"," ") for i in o["ores"][:5]),
                state="vein is empty" if told.get("empty") else "running" if self.fuel(o)>0 else "needs fuel",rate=f"{3600//SECONDS} ores an hour",note=f"Miner {o['id']}, crate at {' '.join(map(str,o['crate']))}")


def collect(worker,task):
    """The part of a worker: fill the bag from the crate and look how the miner does."""
    post=next((o for o in worker.boss().get("outposts",[]) if o["id"]==task["post"] and o.get("done")),None)
    if not post: raise Blocked(f"There is no miner {task['post']}")
    worker.driver.hop(*post["feet"][::2])
    worker.driver.walk(post["feet"],recover=True)
    full=False
    held=Counter({})
    for row in worker.driver.port("inspect",post["crate"],"up")["items"]: held[row["item"]]+=row["count"]
    for item,n in held.most_common():
        while n>0 and not full:
            full=worker.slots()>=34
            if full: break
            worker.driver.transfer("extract",post["crate"],"up",item,take:=min(64,n))
            n-=take
            held[item]-=take
    miner=worker.driver.port("inspect",post["miner"],"down")
    worker.keep(posts={**worker.data.get("posts",{}),str(post["id"]):dict(t=time.time(),left=sum(held.values()),empty=miner.get("isDone")=="true",energy=miner.get("getEnergyStored"))})
