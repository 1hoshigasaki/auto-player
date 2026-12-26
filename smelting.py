"""Survival furnace banks, either watched or left alone with a load. All inputs come from the bag and every output is collected in game."""
from collections import Counter
from math import ceil
import time
from planner import BURN, FURNACE, HOMEGROWN, METALS, output_count, requirements
from runner import Blocked, Halt

BANK=6  # Furnaces that can be reached from one standing spot.
LOAD=64  # Ores per furnace and round. With 16 the bot came back four times as often.


def bank_positions(site,number):
    dx,dz={"north":(0,-1),"south":(0,1),"east":(1,0),"west":(-1,0)}[site["facing"]]
    x,y,z=site["stand"]
    return [[x+2*dx-k*dz,y+h,z+2*dz+k*dx] for h in range(2) for k in (-1,1,0)][:number]


def split_load(batches,lanes):
    if batches<1 or not 1<=lanes<=2*BANK: raise ValueError("Invalid furnace load")
    lanes=min(batches,lanes)
    return [batches//lanes+int(i<batches%lanes) for i in range(lanes)]


class Smeltery:
    """One or two banks of ordinary furnaces, each worked from its own standing spot."""
    NAMES=("smeltery","smeltery2")

    def __init__(self,progress,number):
        self.route=progress
        self.factory=progress.factory
        self.driver=progress.driver
        self.number=number
        self.busy=False
        first=len(self.saved("smeltery").get("positions",[])) or min(BANK,number)
        self.sizes=dict(zip(self.NAMES,(first,min(BANK,max(0,number-first)))))
        self.cramped=False  # No room for a second bank.

    def saved(self,name): return self.route.data.get(name) or {}

    def positions(self):
        return [p for name in self.NAMES for p in self.saved(name).get("positions",())]

    def visit(self,bank):
        """Walk to its standing spot. When something was built there, the other side of the row works as well."""
        try: return self.driver.walk(bank["stand"],recover=True)
        except Halt: raise
        except Blocked:
            x,y,z=bank["stand"]
            other=[round(2*sum(p[i] for p in bank["positions"])/len(bank["positions"]))-c for i,c in ((0,x),(2,z))]
            if abs(other[0]-x)+abs(other[1]-z)<3: raise  # A bank set around the spot has no other side.
            other=[other[0],y,other[1]]
            self.driver.walk(other,recover=True)
        bank["stand"]=other
        self.route.keep()
        print("Working this furnace bank from the other side",other,flush=True)

    def check(self,pos):
        view=self.driver.port("inspect",pos,"up")
        if view["block"]!=FURNACE: raise Halt("Furnace missing at "+str(pos))
        return view

    def cooking(self):
        """A load that was left alone. It counts as owned, or the bot would go and mine it again."""
        pot=self.route.data.get("pot")
        return Counter({pot["key"]:pot["left"]}) if pot else Counter()

    def collect(self,key=None):
        """Fetch the load that was left alone once it is done. With a key, because that metal is needed now, even if it takes some seconds."""
        pot=self.route.data.get("pot")
        if not pot or self.busy or key and key!=pot["key"]: return
        if not key and (time.time()<pot["due"] or self.factory.crowded()): return
        while 0<pot["due"]-time.time()<45:
            time.sleep(1)
            self.driver.state()
        self.recover()  # With what is not done yet. It goes in again with the next load.

    def recover(self):
        found=False
        for name in self.NAMES:
            bank=self.saved(name)
            if not bank.get("pending"): continue
            found=True
            if self.factory.crowded(): self.route.tidy(True)  # A full bag would leave everything in the furnaces.
            self.visit(bank)
            for pos in bank["positions"][:bank["built"]]:
                self.check(pos)
                self.driver.reclaim(pos,bank["pending"],None)
            self.route.keep(**{name:dict(bank,pending=None)})
        if self.route.data.get("pot"): self.route.keep(pot=None)
        if found: self.route.go_home()

    def build(self,name="smeltery"):
        bank=self.saved(name)
        if not bank:
            self.route.go_home()
            site=self.driver.do("survey").get("site")
            if not site: return None
            bank=dict(stand=site["stand"],positions=bank_positions(site,self.sizes[name]),built=0)
            self.route.keep(**{name:bank})
        if bank["built"]==len(bank["positions"]): return bank
        missing=len(bank["positions"])-bank["built"]-self.factory.stock()[FURNACE]
        if missing>1: self.factory.ensure("minecraft:cobblestone",8*missing)  # One trip for all of them.
        if missing>0: self.factory.ensure(FURNACE,len(bank["positions"])-bank["built"])
        self.visit(bank)
        for i in range(bank["built"],len(bank["positions"])):
            pos=bank["positions"][i]
            existing=next((b for b in self.driver.state()["nearby"] if b["pos"]==pos),None)
            if existing:
                if existing["block"]!=FURNACE or bank.get("placing")!=i:
                    raise Blocked(f"Furnace site occupied at {pos}")
            else:
                self.factory.ensure(FURNACE,len(bank["positions"])-i)
                self.visit(bank)
                self.route.keep(**{name:dict(bank,placing=i)})
                self.driver.do("place",item=FURNACE,**dict(zip("xyz",pos)))
            self.check(pos)
            bank=dict(bank,built=i+1,placing=None)
            self.route.keep(**{name:bank})
        return bank

    def banks(self,ores):
        """Names of the banks for this load. The second one is only worth building for a big one."""
        if self.build() is None: return []
        if not self.sizes["smeltery2"] or self.cramped or ores<8*BANK: return ["smeltery"]
        try:
            if self.build("smeltery2"): return list(self.NAMES)
        except Halt: raise
        except Blocked as e: print("Using one furnace bank.",e,flush=True)
        self.cramped=True
        return ["smeltery"]

    def process(self,r,key,shortfall,path,leave=False):
        """Smelt in all furnaces at once. When it is left alone, the load is collected on a later round."""
        if self.busy or not self.number: return False
        if self.route.data.get("pot"): self.recover()
        one=requirements(r,self.factory.stock())
        if len(one)!=1 or sum(one.values())!=1: return False
        ingredient=next(iter(one))
        yield_per=output_count(r,key)
        # A furnace holds one stack of output, so five redstone per ore needs a smaller load.
        wanted=min(min(LOAD,64//yield_per)*sum(self.sizes.values()),ceil(shortfall/yield_per))
        if wanted<6: return False
        # Consolidate expeditions for one ore. The furnaces are still free for iron tools on the way.
        if key in METALS and ingredient in self.factory.sources:
            self.factory.ensure(ingredient,wanted,path)
        self.busy=key  # What cooks right now, for side work that needs the same.
        try:
            n=min(wanted,self.route.owned()[ingredient])  # Fetched below when it is in a chest.
            if n<6: return False
            names=self.banks(n)
            if not names: return False
            slots=[(name,pos) for name in names for pos in self.saved(name)["positions"]]
            n=min(n,min(LOAD,64//yield_per)*len(slots))
            total=n
            # Avoid spending a whole coal for one item in each of six lanes on small loads.
            jobs=split_load(n,min(len(slots),ceil(n/4)))
            ticks=r.get("ticks",200)
            owned=self.route.owned()
            fuel=next((f for f in BURN if f not in (ingredient,key) and
                       owned[f]>=sum(ceil(j*ticks/BURN[f]) for j in jobs)),HOMEGROWN["wood"]+"_planks")
            required=[ceil(j*ticks/BURN[fuel]) for j in jobs]
            self.factory.ensure(fuel,sum(required),path)
            if self.factory.stock()[ingredient]<total: self.route.fetch(ingredient,total-self.factory.stock()[ingredient])
            if self.factory.stock()[ingredient]<total: return False
            work=list(zip(slots,jobs,required))
            for name in names:
                part=[(pos,load,burn) for (where,pos),load,burn in work if where==name]
                if not part: continue
                self.visit(self.saved(name))
                self.route.keep(**{name:dict(self.saved(name),pending=key)})
                for pos,load,burn in part:
                    held=lambda: self.check(pos)["items"] or any(i["extractable"] for i in self.driver.port("inspect",pos,"down")["items"])
                    if held(): self.driver.reclaim(pos,key,None)  # Left there by a run that stopped with a full bag.
                    if held():
                        raise Blocked("Unexpected furnace contents at "+str(pos))
                    self.driver.refuel(dict(pos=pos,block=FURNACE),fuel,burn)
                    self.driver.transfer("insert",pos,"up",ingredient,load)
            if key in METALS:  # Gems were counted when they were mined.
                self.factory.demand[key]-=total*yield_per
                self.factory.outlook[key]-=total*yield_per  # On its way, so nobody fetches ore for it again.
            if leave:
                self.route.keep(pot=dict(key=key,left=total*yield_per,due=round(time.time()+max(jobs)*ticks/20+2)))
                self.route.go_home()
                return True
            deadline=time.monotonic()+max(jobs)*ticks/10+30
            if self.driver.meanwhile:
                began=time.monotonic()
                self.driver.meanwhile(max(jobs)*ticks/20,key)
                deadline+=time.monotonic()-began
            for name in names:
                part=[(pos,load) for (where,pos),load,_ in work if where==name]
                if not part: continue
                self.visit(self.saved(name))
                for pos,load in part:
                    while True:
                        out=self.driver.port("inspect",pos,"down")["items"]
                        if sum(i["count"] for i in out if i["item"]==key and i["extractable"])>=load*yield_per:
                            self.driver.transfer("extract",pos,"down",key,load*yield_per)
                            break
                        if time.monotonic()>deadline: raise Blocked("Check stalled furnace at "+str(pos))
                        for _ in range(4):
                            time.sleep(1)
                            self.driver.state()
                self.route.keep(**{name:dict(self.saved(name),pending=None)})
            self.route.go_home()
            return True
        finally:
            self.busy=False
