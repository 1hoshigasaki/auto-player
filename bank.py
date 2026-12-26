"""Four blast furnaces that share walls, next to the platform. They take the bricks of the old ones with them.

Two furnaces share a wall, two more stand behind them, and all four touch one column in the middle. That saves a third
of the bricks, and one spot between the machines and the furnaces is enough to look after them.
"""
from collections import Counter
import time

from foundry import BRICKS, PBF, STEEL
from planner import HAMMERS
from runner import Blocked, Halt

STRIP=((-9,0,3),9)  # Floor west of the platform.
STAND,BACK,FACING=(-1,1,9),(0,1,9),"west"
NUMBER=4


class Bank:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver

    @property
    def data(self): return self.route.data.get("quad") or {}
    def save(self,**values): self.route.keep(quad={**self.data,**values})
    def moving(self): return "old" in self.data and not self.data.get("done")
    def done(self):
        """Also when a new run built its furnaces that way in the first place."""
        return bool(self.data.get("done")) or (self.route.data.get("bank") or {}).get("built",0)>=NUMBER
    def site(self): return dict(stand=self.route.plant.spot(STAND),back=self.route.plant.spot(BACK),facing=FACING,quad=True)
    def needed(self):
        rows=[r for i in range(NUMBER) for r in self.route.unit(self.site(),i)]
        return Counter(b for _,b,_ in rows)

    def old(self):
        known=[self.route.data.get("stations",{}).get(PBF) or self.factory.stations.get(PBF),*self.route.data.get("extra_furnaces",[])]
        return [dict(pos=s["pos"],stand=s["stand"]) for s in known if s]

    @staticmethod
    def blocks(old):
        """The blocks of a furnace that stands already, in the order they were placed."""
        from progress import structure
        (x,y,z),(px,_,pz)=old["stand"],old["pos"]
        fx,fz=(px>x)-(px<x),(pz>z)-(pz<z)
        facing={(0,-1):"north",(0,1):"south",(1,0):"east",(-1,0):"west"}[fx,fz]
        return structure([x+fx,y,z+fz],[x,y,z],facing)

    def wants(self):
        """What has to be made. The old furnaces give the rest."""
        if self.done() or self.moving(): return Counter()
        return self.needed()-Counter({BRICKS:32*len(self.old()),PBF:len(self.old())})

    def build(self):
        if not self.moving():
            self.factory.batch(self.wants())
            corner,wide=STRIP
            self.route.lay(dict(zip("xyz",self.route.plant.spot(corner)),count=wide),"blast furnace floor")
            self.factory.batch(self.wants())  # Laying the floor can put some of them away.
            if not self.factory.digger(2): self.factory.ensure(self.factory.hammer)
            self.save(old=self.old(),gone=0,built=0)
        # From here on there are no furnaces, so nothing else may start before they stand again.
        foundry,other=self.route.foundry,self.driver.meanwhile
        if foundry: foundry.due=float("inf")
        self.driver.meanwhile=None
        try:
            for old in self.data["old"][self.data["gone"]:]:
                self.take_down(old)
                self.save(gone=self.data["gone"]+1)
            self.erect()
        finally: self.driver.meanwhile=other
        if foundry: foundry.due=0
        self.route.atlas.tell("steel",f"Built {NUMBER} blast furnaces with shared walls next to the platform")

    def empty(self,old):
        """Steel out, and what was not smelted yet as well. The ingot that is in work gets the time it needs."""
        pos=old["pos"]
        deadline=time.monotonic()+240
        while True:
            for side in ("up","down"):
                for row in self.driver.port("inspect",pos,side)["items"]:
                    if row["extractable"]: self.driver.transfer("extract",pos,side,row["item"],row["count"])
            view=self.driver.port("inspect",pos,"up")
            if view.get("getStatus")!="WORKING" and not view["items"] and not self.driver.port("inspect",pos,"down")["items"]: return
            if time.monotonic()>deadline: raise Blocked("The old blast furnace does not become empty")
            time.sleep(3)
            self.driver.state()

    def lighten(self):
        """What was inside the old furnaces fills the bag, and then a block has nowhere to go."""
        if not self.factory.crowded(): return False
        keep=(*HAMMERS,BRICKS,PBF)
        self.route.store({i:n for i,n in self.factory.stock().items() if i not in keep})
        if self.factory.crowded(): raise Blocked("No room in the bag for the old blast furnace")
        return True

    def take_down(self,old):
        self.driver.walk(old["stand"],recover=True)
        rows=self.blocks(old)
        left=self.data.get("left",len(rows))
        if left==len(rows):
            self.empty(old)
            self.save(left=len(rows))
        feet=None
        for i in range(left-1,-1,-1):
            pos,block,stand=rows[i]
            if self.lighten(): feet=None
            if stand!=feet: self.driver.walk(stand,recover=True)
            feet=stand
            result=self.driver.port("unbuild",pos,item=block)
            time.sleep(.6)  # About what a pickaxe needs.
            if not result["removed"] and not result["empty"]: raise Halt(f"{block} at {pos} did not break")
            self.save(left=i)
        self.save(left=len(rows))

    def erect(self):
        site=self.site()
        for i in range(self.data["built"],NUMBER):
            key=f"quad{i}"
            if not self.route.data.get(key): self.route.keep(**{key:dict(placed=0)})
            pos=self.route.erect(key,self.route.unit(site,i),PBF)
            from progress import corner
            station=dict(block=PBF,pos=pos,stand=corner(site,i)[1],own=True,clean=True,batch=8)
            self.save(built=i+1,stations=[*self.data.get("stations",[])[:i],station])
        first,*rest=self.data["stations"]
        self.factory.stations[PBF]=first
        self.route.keep(stations={**self.route.data.get("stations",{}),PBF:first},extra_furnaces=rest,expansion=None,
                        bank=dict(site=site,built=NUMBER),quad={**self.data,"done":True},**{f"quad{i}":None for i in range(NUMBER)})
