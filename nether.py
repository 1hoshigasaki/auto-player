"""A portal beside the base and trips through it. Sulfur for rubber only exists in the Nether of this pack.

The world is peaceful, so lava and falls are the only dangers. Baritone never breaks a block that touches a
liquid. Obsidian is cast from lava and water on open ground, dug up with a steel pickaxe and built into a frame.
"""
from collections import Counter
from math import dist
import time
from planner import WORN
from runner import Blocked, Halt

SULFUR,OBSIDIAN,LAVA="gtceu:raw_sulfur","minecraft:obsidian","minecraft:lava_bucket"
WATER,BUCKET,ROCK="minecraft:water_bucket","minecraft:bucket","minecraft:cobblestone"
LIGHTER,PICK="minecraft:flint_and_steel","gtceu:steel_pickaxe"  # Steel digs obsidian as well as diamond does.
OVERWORLD,NETHER="minecraft:overworld","minecraft:the_nether"
ZINC="gtceu:raw_sphalerite"  # Lies in the same veins as sulfur.
QUARTZITE,EMERALD="gtceu:raw_quartzite","gtceu:raw_emerald"
ITEMS={ZINC,SULFUR,QUARTZITE,EMERALD,OBSIDIAN,LAVA,LIGHTER,PICK}
SIDES={"east":(1,0),"west":(-1,0),"south":(0,1),"north":(0,-1)}
BACK={"east":"west","west":"east","south":"north","north":"south"}
FRAME=10  # Obsidian blocks. The corners are ordinary rock.
LOAD=128  # Raw sulfur per trip. All of LV needs less than this.
NEAR=6  # Blocks from a vein. Further away nothing of it may be in reach.
LEVEL=20  # Middle of the heights where sulfur veins lie, below the lava sea.
STRIDE,RINGS=120,2  # Blocks between two places to look from. Ore is seen for about 96 blocks to every side.
LEVELS={SULFUR:LEVEL,ZINC:LEVEL-8,QUARTZITE:60,EMERALD:14}  # Ores that only the Nether has, and where to tunnel while none is in sight.


def frame(gate):
    """Every block of the frame as position, item and the side it hangs from, in building order."""
    x,y,z=gate["corner"]
    dx,dz=SIDES[gate["right"]]
    def at(lat,h): return [x+lat*dx,y+h,z+lat*dz]
    # The far corner first. From where the bot stands its neighbour would hide the ground.
    rows=[(at(3,0),ROCK,None),(at(2,0),OBSIDIAN,None),(at(1,0),OBSIDIAN,None),(at(0,0),ROCK,None)]
    for lat in (0,3):
        rows+=[(at(lat,h),OBSIDIAN,None) for h in (1,2,3)]
        rows.append((at(lat,4),ROCK,None))
    return rows+[(at(1,4),OBSIDIAN,gate["right"]),(at(2,4),OBSIDIAN,BACK[gate["right"]])]


def inside(gate):
    """The lower left cell of the portal itself."""
    (x,y,z),(dx,dz)=gate["corner"],SIDES[gate["right"]]
    return [x+dx,y+1,z+dz]


class Nether:
    goal=SULFUR  # What this trip is for.

    def __init__(self,route):
        self.route,self.driver=route,route.driver
        route.factory.suppliers.update({**{k:lambda count,key=k: self.trip(key,count) for k in LEVELS},ZINC:self.zinc,OBSIDIAN:self.obsidian,LAVA:self.lava})
        self.shafts=None

    def abroad(self): return self.driver.state().get("dimension")==NETHER

    def keep(self,**values): self.route.keep(gate={**self.route.data.get("gate",{}),**values})

    # The portal

    def lava(self,count):
        """Fill buckets at the nearest open pool."""
        factory,driver=self.route.factory,self.driver
        factory.ensure(BUCKET,count-factory.stock()[LAVA])
        known=self.route.data.get("lava")
        if known: driver.hop(known[0],known[2])
        def match(survey): return [survey["lava"]] if survey.get("lava") else []
        rows=match(driver.do("survey")) or factory.search(match)
        if not rows: raise Blocked("No open lava near the base")
        self.route.keep(lava=rows[0])
        misses=0
        while factory.stock()[LAVA]<count:
            try:
                driver.walk(rows[0],recover=True)
                driver.do("lava")
                misses=0
                continue
            except Halt: raise
            except Blocked as e:
                misses+=1
                if misses>2: raise
                print("Moving along the lava.",e,flush=True)
            last,rows=rows,match(driver.do("survey"))
            if not rows or rows==last: raise Blocked("No more lava within reach of the shore")

    def site(self):
        """Flat ground near the base. Look a little further out when it is built up."""
        x,_,z=self.route.factory.home
        for dx,dz in ((0,0),(0,-24),(24,0),(0,24),(-24,0),(48,0),(0,-48)):
            try:
                if dx or dz: self.driver.hop(x+dx,z+dz)
                found=self.driver.do("gate")
            except Halt: raise
            except Blocked: continue
            if not self.on_floor(found["corner"]): return found
        raise Blocked("No flat open ground for a portal near the base")

    def on_floor(self,pos):
        """The stone floor is for machines."""
        plan=self.route.data.get("platform")
        return bool(plan) and all(c-6<=p<=c+plan["size"]+6 for p,c in zip(pos[::2],plan["corner"][::2]))

    def gate(self):
        gate=self.route.data.get("gate")
        if not gate:
            self.route.go_home()
            self.keep(**self.site(),placed=0,lit=False)
        return self.route.data["gate"]

    def obsidian(self,count):
        """Cast blocks on the ground where the portal will stand, and dig each one up."""
        factory,driver=self.route.factory,self.driver
        gate=self.gate()
        if gate["placed"]: raise Blocked("The frame is started, so its own obsidian would be dug up")
        pick="minecraft:diamond_pickaxe"
        if not factory.stock()[pick]: pick=PICK
        while (short:=count-factory.stock()[OBSIDIAN])>0:
            if not factory.stock()[LAVA] and factory.pack: self.route.pack((OBSIDIAN,pick,WATER,LAVA))
            for _ in range(3):
                # Lava comes last, from the chests or the pool. Fetching one thing can put another away.
                for item in (pick,WATER): factory.ensure(item,1,(OBSIDIAN,LAVA))
                if not factory.stock()[LAVA]: factory.ensure(LAVA,min(short,FRAME),(OBSIDIAN,))
                if all(factory.stock()[i] for i in (pick,WATER,LAVA)): break
            else: raise Blocked("Could not hold the pickaxe, water and lava together")
            before=factory.stock()[OBSIDIAN]
            if driver.state()["pos"]==gate["stand"]:
                # Picking up the last block left the feet over the edge. A step aside and back centres them.
                dx,dz=SIDES[gate["right"]]
                x,y,z=gate["stand"]
                driver.walk([x+dx,y,z+dz],recover=True)
            driver.walk(gate["stand"],recover=True)
            driver.do("loadout")
            try: driver.do("cast",**dict(zip("xyz",gate["cast"])))
            except Halt: raise
            except Blocked as e:
                # The block may lie there from before, or the water may still be out. Clean up and go on.
                if not any(t in str(e) for t in ("still there","No open ground")): raise
                print("Cleaning up the casting spot.",e,flush=True)
                if not factory.stock()[WATER]: driver.do("bucket")
            driver.do("mine",block=OBSIDIAN,count=1)
            if factory.stock()[OBSIDIAN]<=before: raise Blocked("The obsidian was not picked up")

    def build(self):
        factory,driver=self.route.factory,self.driver
        gate=self.gate()
        rows=frame(gate)
        if gate["placed"]<len(rows):
            left=Counter(item for _,item,_ in rows[gate["placed"]:])
            for _ in range(3):
                for item in (OBSIDIAN,ROCK):
                    if left[item]: factory.ensure(item,left[item],(LIGHTER,))
                if not left-factory.stock(): break
            else: raise Blocked("Could not hold all blocks for the frame together")
            driver.walk(gate["stand"],recover=True)
        while gate["placed"]<len(rows):
            pos,item,side=rows[gate["placed"]]
            if "left" in gate and factory.stock()[item]<gate["left"]:  # Placed just before an interruption.
                self.keep(placed=gate["placed"]+1,left=0)
            else:
                self.keep(left=factory.stock()[item])
                driver.do("place",item=item,**dict(zip("xyz",pos)),**(dict(side=side) if side else {}))
                self.keep(placed=gate["placed"]+1,left=0)
            gate=self.route.data["gate"]
        factory.ensure(LIGHTER)
        driver.walk(gate["stand"],recover=True)
        driver.do("ignite",**dict(zip("xyz",inside(gate))))
        self.keep(lit=True)

    def cross(self,cell,world):
        """Walk into the portal and stand still. The bridge says when a new session is only the other side."""
        driver=self.driver
        for _ in range(3):
            old=driver.session
            if driver.bridge.state().get("pos")!=list(cell) and driver.bridge.state().get("crossed")!=old:
                try: driver.command("walk",**dict(zip("xyz",cell)))
                except (Halt,Blocked) as e:
                    if driver.bridge.state().get("crossed")!=old: print("Not in the portal yet.",e,flush=True)
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                time.sleep(.5)
                s=driver.bridge.state()
                if s.get("session")==old: continue
                if s.get("crossed")!=old: raise Halt("Stopped or changed world")
                if s.get("status")!="ready": continue
                driver.session=s["session"]
                if s["dimension"]!=world: raise Halt("Came out in "+s["dimension"])
                driver.log.event("note",text="Crossed into "+world)
                print("Crossed into",world,flush=True)
                self.shelve(world)
                time.sleep(3)  # The chunks around still have to arrive.
                return driver.state()
            self.step_out(cell)  # A portal only works again after leaving it.
        raise Blocked("The portal did not take the player")

    def step_out(self,cell):
        x,y,z=cell
        for d in (2,-2,3,-3):
            for to in ([x+d,y,z],[x,y,z+d],[x+d,y-1,z],[x,y-1,z+d]):
                try: return self.driver.do("walk",**dict(zip("xyz",to)))
                except Halt: raise
                except Blocked: pass

    def shelve(self,world):
        """Ladder shafts at the base mean nothing on the other side."""
        if world==NETHER and self.driver.shafts: self.shafts,self.driver.shafts=self.driver.shafts,[]
        elif world!=NETHER and self.shafts: self.shafts,self.driver.shafts=None,self.shafts

    def homeward(self):
        """Back to the portal and through it, also when a run starts on the other side."""
        if not self.abroad(): return
        self.shelve(NETHER)
        far=self.route.data.get("gate",{}).get("far")
        if not far: raise Halt("In the Nether without a known portal")
        for attempt in range(4):
            if dist(self.driver.state()["pos"],far)<=3: break
            try: self.driver.walk(far,recover=True)
            except Halt:
                # The portal can take the player before the walk has ended. cross() tells that from a real stop.
                s=self.driver.bridge.state()
                if s.get("crossed")!=self.driver.session and (s.get("dimension")!=NETHER or dist(s.get("pos",(0,-999,0)),far)>3): raise
                break
            except Blocked as e:
                if attempt==3: raise
                print("Trying the way back again.",e,flush=True)
        self.cross(far,OVERWORLD)

    # The trip

    def zinc(self,count):
        """Its own ore first, there is little of it in a sulfur vein. 252 raw sulfur once came without a single piece. Otherwise a
        hammer brings some along with sulfur, so mine more of that until there is enough."""
        try: return self.trip(ZINC,count)
        except Halt: raise
        except Blocked as e: print("No sphalerite of its own.",e,flush=True)
        for _ in range(3):
            if self.route.factory.stock()[ZINC]>=count: return
            self.trip(SULFUR,self.route.factory.stock()[SULFUR]+64)
        raise Blocked("Not enough sphalerite in the sulfur veins")

    @property
    def name(self): return self.goal.split("raw_")[-1]

    def trip(self,goal,count):
        factory,driver=self.route.factory,self.driver
        self.goal=goal
        if "nether" not in driver.features: raise Blocked(f"{self.name.capitalize()} is only in the Nether. That needs the updated bridge")
        want=max(count,min(192,max(LOAD if goal==SULFUR else 16 if goal==ZINC else LOAD//2,factory.outlook[goal])))
        if not self.gate()["lit"]: self.build()
        factory.spare((),WORN+want)
        if factory.pack: self.route.pack((goal,ROCK))
        factory.ensure(ROCK,64)  # To bridge gaps on the way back.
        gate=self.gate()
        driver.walk(gate["stand"],recover=True)
        driver.do("loadout")
        arrived=self.cross(inside(gate),NETHER)["pos"]
        self.keep(far=arrived)
        reason=""
        try: self.search(want)
        except Halt: raise
        except Blocked as e:
            reason=str(e)
            print("Leaving the Nether.",e,flush=True)
        self.homeward()
        self.route.go_home()
        if factory.stock()[goal]<count: raise Blocked(f"Not enough {self.name} found. "+reason)

    def veins(self):
        """The wanted ore in loaded chunks as ore, place and amount. Big and near first."""
        s=self.driver.do("survey")
        here=self.driver.state()["pos"]
        rows=[(ore,s["spots"][ore],s["amounts"].get(ore,1)) for ore in s["ores"] if ore.endswith(self.name+"_ore") and ore in s.get("spots",{})]
        rows=[r for r in rows if r[2]>=(2 if self.goal==ZINC else 8) or dist(r[1],here)<=32]  # Two ores are not worth a tunnel of 100 blocks.
        return sorted(rows,key=lambda r: dist(r[1],here)/min(64,r[2]))

    def search(self,want):
        """Dig straight to a vein that is loaded. Otherwise tunnel out and look again."""
        factory,driver=self.route.factory,self.driver
        start=driver.state()["pos"]
        failed,tried=[],[]
        while factory.stock()[self.goal]<want:
            rows=[r for r in self.veins() if r[1] not in failed]
            if not rows:
                here=driver.state()["pos"]
                looked={**self.route.data["gate"].get("looked",{})}
                looked[self.goal]=[*looked.get(self.goal,[]),[here[0],here[2]]]
                self.keep(looked=looked)  # The next trip does not search the same places again.
                to=self.onward(start,here,looked[self.goal]+tried)
                if not to: raise Blocked(f"No {self.name} vein found around the portal")
                tried.append(to)
                print("No",self.name,"in sight. Digging towards",to,flush=True)
                self.approach([to[0],LEVELS[self.goal],to[1]])
                if factory.shed: factory.shed()
                continue
            ore,spot,amount=rows[0]
            print(self.name.capitalize(),"at",spot,"·",amount,flush=True)
            before=factory.stock()[self.goal]
            self.approach(spot)
            if factory.shed: factory.shed()  # Tunnelling fills the bag with netherrack.
            driver.do("loadout")
            try: factory.dig(ore,min(64,want-before),{self.goal},True)
            except Halt: raise
            except Blocked as e: print("Could not dig it.",e,flush=True)
            if factory.stock()[self.goal]<=before: failed.append(spot)

    @staticmethod
    def onward(start,here,looked):
        """The nearest place on a grid around the portal from which enough is new. Six fixed ways of 80 blocks ended just before the
        first emeralds, and the next trip would have dug the same six again."""
        steps=[STRIDE*n for n in range(-RINGS,RINGS+1)]
        spots=[(start[0]+dx,start[2]+dz) for dx in steps for dz in steps]
        spots=[s for s in spots if all(max(abs(s[0]-u),abs(s[1]-v))>.6*STRIDE for u,v in looked)]
        return min(spots,key=lambda s: (dist(s,(here[0],here[2])),dist(s,(start[0],start[2]))),default=None)

    def approach(self,to):
        """Tunnelling is quick. Over a gap or beside lava the slower way that also places blocks can help."""
        for action in ("tunnel","trek"):
            try: done=self.driver.do(action,**(dict(zip("xyz",to)) if action=="tunnel" else dict(x=to[0],z=to[2])))
            except Halt: raise
            except Blocked as e:
                print("No way with",action+".",e,flush=True)
                continue
            # The slower way only ends in the right column. From there it is straight down, with the rock around it closed.
            if action=="trek" and to[1]!=LEVELS[self.goal] and dist(self.driver.state()["pos"],to)>NEAR:
                try: return self.driver.do("tunnel",**dict(zip("xyz",to)))
                except Halt: raise
                except Blocked as e: print("No way down.",e,flush=True)
            return done
        return None
