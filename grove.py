"""A rubber tree farm near the base. It gives resin and logs, and saplings for the next round."""
import time

from planner import HOMEGROWN
from runner import Blocked, Halt

SIZE=12  # Trees.
FEWEST=2  # Saplings worth a walk.
RIPE=4  # Logs worth a visit.
REST=300  # Seconds before looking again at a farm that gave nothing.
LOG,SAPLING="gtceu:rubber_log","gtceu:rubber_sapling"
GIVES=(LOG,"gtceu:sticky_resin")
SAPLINGS={SAPLING:16}  # How many to keep.


class Grove:
    def __init__(self,route):
        self.route=route
        self.driver=route.driver
        self.resting=0
        self.busy=False
        self.settle()

    def settle(self):
        """From the first planted tree on, planks and sticks are made of rubber wood."""
        HOMEGROWN["wood"]="gtceu:rubber" if self.route.data.get("grove") else "minecraft:oak"

    def able(self):
        return ("grove" in self.driver.features and self.route.data.get("home") and not self.busy
                and self.driver.state().get("dimension","minecraft:overworld")=="minecraft:overworld")

    def look(self,centre):
        return self.driver.do("grove",**dict(zip("xyz",centre)),count=SIZE)

    def harvest(self,key,count):
        """Cut grown trees of the farm. True when that gave some of what is needed."""
        site=self.route.data.get("grove")
        if key not in GIVES or not site or time.monotonic()<self.resting or not self.able(): return False
        self.busy=True
        try:
            before=self.route.factory.stock()[key]
            self.driver.walk(site,recover=True)
            grown=self.look(site)["logs"].get(LOG,0)
            if grown>=RIPE:
                if "loadout" in self.driver.features: self.driver.do("loadout")
                self.driver.do("mine",block=LOG,count=min(64,grown,max(count,grown)))
            gain=self.route.factory.stock()[key]-before
            if gain<=0: self.resting=time.monotonic()+REST
            if grown>=RIPE: self.sow()  # Walks over the ground where the leaves have dropped more saplings.
            return gain>0
        except Halt: raise
        except Blocked as e:
            print("The tree farm has to wait.",e,flush=True)
            self.resting=time.monotonic()+REST
            return False
        finally: self.busy=False

    def tend(self):
        """Plant what the trips have brought home."""
        owned=self.route.owned()
        if not self.able() or owned[SAPLING]<FEWEST or time.monotonic()<self.resting: return
        self.busy=True
        try:
            self.route.go_home()
            self.route.fetch(SAPLING,min(SIZE,owned[SAPLING])-self.route.factory.stock()[SAPLING])
            self.sow()
        except Halt: raise
        except Blocked as e: print("No trees planted.",e,flush=True)
        finally:
            self.resting=time.monotonic()+REST
            self.busy=False

    def scout(self):
        """No farm yet and no saplings. One trip to wild rubber trees brings the first ones, with resin and logs that LV needs anyway."""
        if self.route.data.get("grove") or not self.able() or self.route.owned()[SAPLING]>=FEWEST: return
        self.busy=True
        try:
            print("Fetching the first rubber saplings",flush=True)
            for _ in range(3):
                self.route.factory.collect("gtceu:sticky_resin",16,())
                if self.route.owned()[SAPLING]>=FEWEST: break
        except Halt: raise
        except Blocked as e: print("No rubber saplings yet.",e,flush=True)
        finally: self.busy=False

    def sow(self):
        site=self.route.data.get("grove")
        if site:
            self.driver.walk(site,recover=True)
            view=self.look(site)
            spots=view["spots"]
        else:
            view=self.look(self.route.factory.home)
            spots=view["site"]
            if len(spots)<FEWEST: raise Blocked("No open soil near the base")
            site=spots[0]["stand"]
            self.route.keep(grove=site)
            self.settle()
            view=dict(saplings={},logs={})
        growing=view["saplings"].get(SAPLING,0)+(view["logs"].get(LOG,0)+3)//5
        planted=0
        for spot in spots[:max(0,SIZE-growing)]:
            if not self.route.factory.stock()[SAPLING]: break
            try:
                self.driver.walk(spot["stand"],recover=True)
                self.driver.do("place",item=SAPLING,**dict(zip("xyz",spot["pos"])))
                planted+=1
            except Halt: raise
            except Blocked as e: print("Skipping one spot.",e,flush=True)
        if planted:
            print("Planted",planted,"rubber trees",flush=True)
            self.route.log.event("note",text=f"Planted {planted} rubber trees at {site}. {growing+planted} grow there now")
