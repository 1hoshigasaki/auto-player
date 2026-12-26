"""Home on the platform. One storage wall with drawers and crates, a workbench and two furnace banks next to the machines.

The bot starts on the lawn and builds there while it hurries to LV. This moves everything that is used all the time,
so that only the blast furnaces and steam machines are left at the old place.
"""
from collections import Counter

from planner import BENCH, FURNACE, GEMS, METALS, refined
from runner import Blocked, Halt

CHEST,CRATE="minecraft:chest","gtceu:bronze_crate"  # A crate holds as much as a double chest, in one block that can be stacked.
DRAWERS=("gtstoragedrawers:gtceu_rubber_full_drawers_2","storagedrawers:oak_full_drawers_2")  # Two kinds of item, 1024 of each.
KINDS=2
HOME=(9,1,11)  # Everything in the wall is within reach from here.
WALL=14
CRATES=[*((x,y,WALL) for x in (12,11) for y in (1,2,3)),*((x,4,WALL) for x in (10,9,8,11,7))]  # The first ones come with the wall, the others when they are needed.
FIRST=4
BOXES=[(x,y,WALL) for x in range(6,11) for y in (1,2,3)]  # One solid block of drawers.
BANKS={"smeltery":dict(stand=(3,1,13),positions=[(1,y,z) for y in (1,2) for z in (12,13,14)]),
       "smeltery2":dict(stand=(13,1,11),positions=[(15,y,z) for y in (1,2) for z in (10,11,12)])}
BULK={"minecraft:coal","minecraft:cobblestone","minecraft:sand","minecraft:clay_ball","minecraft:gravel","minecraft:oak_log","gtceu:rubber_log",
      "gtceu:steel_ingot","gtceu:sticky_resin","gtceu:coke_gem",*METALS,*GEMS}


def layout(drawer):
    """Blocks in building order as (block, position, where to stand)."""
    feet=lambda x: (min(10,max(6,x)),1,WALL-2)
    return [*((CRATE,p,feet(p[0])) for p in CRATES[:FIRST]),*((drawer,p,feet(p[0])) for p in BOXES),
            (BENCH,(6,1,10),HOME),(FURNACE,(10,1,10),HOME)]


class Depot:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver

    @property
    def data(self): return self.route.data.get("depot") or {}
    def save(self,**values): self.route.keep(depot={**self.data,**values})
    def spot(self,at): return self.route.plant.spot(at)
    def settled(self): return bool(self.data.get("home"))
    def done(self): return self.settled() and not self.data.get("old_chests") and self.data.get("grouped",False)

    def drawer(self):
        """The first kind that needs nothing new, else the first that this pack has."""
        if "drawer" in self.data: return self.data["drawer"]
        graph=self.factory.graph
        known=[d for d in DRAWERS if d in graph.by_item]
        if not known: return CHEST
        lacks=lambda d: sum(graph.expand({d:len(BOXES)},1,self.route.owned(),self.factory.stations,limit=400)["raw"].values())
        return min(known,key=lacks)

    def wants(self):
        if self.settled(): return Counter()
        return Counter(b for b,*_ in layout(self.drawer())[self.data.get("placed",0):])+Counter({FURNACE:12})

    def build(self):
        if not self.settled():
            drawer=self.drawer()
            rows=layout(drawer)
            self.save(drawer=drawer)
            at=self.data.get("placed",0)
            if "left" in self.data and self.factory.stock()[rows[at][0]]<self.data["left"]: at+=1  # Placed just before a stop.
            goals=Counter(b for b,*_ in rows[at:])
            if goals: self.factory.batch(goals)
            for i,(block,pos,feet) in enumerate(rows[at:],at):
                if not self.factory.stock()[block]: self.factory.ensure(block)
                self.driver.walk(self.spot(feet),recover=True)
                self.save(placed=i,left=self.factory.stock()[block])
                self.driver.do("place",item=block,**dict(zip("xyz",self.spot(pos))))
            self.settle()
        self.carry()
        if not self.data.get("grouped"): self.regroup()

    def settle(self):
        """From here on this is home. The steam machines and what is in the old chests stay reachable."""
        route,lawn=self.route,self.factory.home
        stations={k:{**s,"stand":s.get("stand",lawn)} if s.get("own") else s for k,s in route.data.get("stations",{}).items()}
        for k,s in stations.items(): self.factory.stations[k]=s
        old=route.chests()
        home=self.spot(HOME)
        self.factory.home=home
        # One save, so that a stop can not leave half of it behind.
        route.keep(depot={**{k:v for k,v in self.data.items() if k!="left"},"placed":len(layout(self.data["drawer"])),"home":home,"lawn":lawn,"old_chests":old,"grouped":True,
                          "holds":{},"old_banks":[route.data.get(n) for n in BANKS if route.data.get(n)]},
            home=home,lawn=lawn,stations=stations,chest=self.spot(CRATES[0]),more_chests=[self.spot(p) for p in CRATES[1:FIRST]],stored={},uncounted=True,
            **{n:dict(stand=self.spot(b["stand"]),positions=[self.spot(p) for p in b["positions"]],built=0) for n,b in BANKS.items()})
        route.atlas.tell("storage","Moved home to the platform")

    def carry(self):
        """Bring the contents of the old chests over, a full bag at a time."""
        route=self.route
        route.recount()
        while self.data.get("old_chests"):
            taken=Counter()
            self.driver.walk(self.data["lawn"],recover=True)
            for pos in list(self.data["old_chests"]):
                view=self.driver.port("inspect",pos,"up")
                left=0
                if view["block"] in (CHEST,CRATE):
                    for row in view["items"]:
                        if not row["extractable"]: continue
                        if self.used()>=34:
                            left+=1
                            continue
                        self.driver.transfer("extract",pos,"up",row["item"],row["count"])
                        taken[row["item"]]+=row["count"]
                if left: break
                self.save(old_chests=[p for p in self.data["old_chests"] if p!=pos])
            if not taken and self.data.get("old_chests"): raise Blocked("The bag is too full to move the old chests")
            route.keep(uncounted=True)
            route.shed()
            route.store(Counter({i:min(n,self.factory.stock()[i]) for i,n in taken.items() if self.factory.stock()[i]}))
        print("Storage moved to the platform",flush=True)

    def regroup(self):
        """The first wall had single chests between the drawers. Every step looks at the world, so a stop does no harm."""
        route,there=self.route,self.route.plant.block_at
        drawer=self.data["drawer"]
        middle=self.spot((9,1,12))  # The whole wall is in sight from here.
        self.driver.walk(middle,recover=True)
        single=[p for p in route.chests() if there(p)==CHEST]
        odd=[self.spot((8,4,WALL))]
        lacking=lambda kind,spots: [self.spot(p) for p in spots if there(self.spot(p))!=kind]
        goals=+Counter({CRATE:len(lacking(CRATE,CRATES[:FIRST])),drawer:len(lacking(drawer,BOXES))-(there(odd[0])==drawer)})
        if goals: self.factory.batch(goals)
        def put(kind,at):
            x=at[0]-self.spot((0,0,0))[0]
            feet=self.spot((min(12,max(6,x)),1,WALL-2))
            self.driver.walk(feet,recover=True)  # Only blocks close by can be seen.
            if there(at)==kind: return
            if not self.factory.stock()[kind]:
                self.factory.ensure(kind)
                self.driver.walk(feet,recover=True)
            self.driver.do("place",item=kind,**dict(zip("xyz",at)))
        for p in CRATES[:FIRST-1]:
            put(CRATE,self.spot(p))
            known=[list(c) for c in route.chests()]
            if self.spot(p) not in known: route.keep(more_chests=[*known[1:],self.spot(p)])
        for old in [*odd,*single]:
            self.driver.walk(middle,recover=True)
            if there(old) not in (CHEST,drawer): continue
            rest=[c for c in route.chests() if list(c)!=list(old)]
            route.keep(chest=rest[0],more_chests=rest[1:],uncounted=True)
            while True:  # A bag at a time into the crates and drawers.
                rows=[r for r in self.driver.port("inspect",old,"up")["items"] if r["extractable"]]
                if not rows: break
                taken=Counter()
                for r in rows:
                    if self.used()>=34: break
                    n=min(64,r["count"])
                    self.driver.transfer("extract",old,"up",r["item"],n)
                    taken[r["item"]]+=n
                if not taken: raise Blocked("The bag is too full to move a chest")
                route.store(taken)
                self.driver.walk(middle,recover=True)
            self.driver.port("unbuild",old,item=there(old))
        for p in CRATES[FIRST-1:FIRST]:
            put(CRATE,self.spot(p))
            known=[list(c) for c in route.chests()]
            if self.spot(p) not in known: route.keep(more_chests=[*known[1:],self.spot(p)])
        for p in BOXES: put(drawer,self.spot(p))
        self.factory.home=self.spot(HOME)
        self.save(grouped=True,home=self.spot(HOME))
        route.keep(home=self.spot(HOME),uncounted=True)
        route.recount()

    def used(self): return sum(i["slot"]<36 for i in self.driver.state()["items"])

    # Drawers

    def boxes(self): return [self.spot(p) for p in BOXES if self.data.get("grouped") or p[0]%2==0] if self.settled() and self.data["drawer"]!=CHEST else []

    def where(self,item):
        """Drawers that hold this item."""
        holds=self.data.get("holds",{})
        return [p for p in self.boxes() if item in holds.get(self.name(p),[])]

    @staticmethod
    def name(pos): return ",".join(map(str,pos))

    def room_for(self,item,n):
        """Its own drawer, or a free one when it is something that comes in bulk."""
        own=self.where(item)
        if own or not (item in BULK or refined(item) or n>=128): return own
        holds=self.data.get("holds",{})
        return next(([p] for p in self.boxes() if len(holds.get(self.name(p),[]))<KINDS),[])

    def put(self,item,n):
        """Fill the drawers first. Returns how many went in."""
        total=0
        for pos in self.room_for(item,n):
            while n>total:
                try: moved=self.driver.port("insert",pos,"up",item=item,count=min(64,n-total))["moved"]
                except Halt: raise
                except Blocked: break
                if not moved: break
                total+=moved
                holds=self.data.get("holds",{})
                if item not in holds.get(self.name(pos),[]): self.save(holds={**holds,self.name(pos):[*holds.get(self.name(pos),[]),item]})
                self.route.booked(item,moved)
        return total

    def count(self):
        """What the drawers hold. Also corrects the list of what belongs where."""
        total,holds=Counter(),{}
        for pos in self.boxes():
            view=self.driver.port("inspect",pos,"up")
            if view["block"]!=self.data["drawer"]: raise Halt("A drawer is missing at "+str(pos))
            for row in view["items"]:
                total[row["item"]]+=row["count"]
                holds.setdefault(self.name(pos),[]).append(row["item"])
        if self.boxes(): self.save(holds=holds)
        return total

    def spare_chest(self):
        """Where the next chest goes. None when the wall is full."""
        known=[list(p) for p in self.route.chests()]
        return next((self.spot(p) for p in CRATES if self.spot(p) not in known),None)
