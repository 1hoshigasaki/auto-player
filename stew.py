"""Six furnaces on top of the two banks that cook ore from storage by the stack, while the bot does other things."""
from collections import Counter
from math import ceil
import time

from planner import BURN, FURNACE, GEMS, METALS, SMELT, output_count, refined
from runner import Blocked, Halt

STACK=64
LEAST=48  # Ore of one kind that is worth the walk.
SPARE_COAL=32  # Stays for the boilers.
COAL="minecraft:coal"


def on_top(positions):
    """The row above a bank. It is reached from the same spot."""
    top=max((p[1] for p in positions),default=0)
    return [[x,y+1,z] for x,y,z in positions if y==top]


class Stew:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        self.off=False  # No room for them, so do not walk there again in this run.

    @property
    def data(self): return self.route.data.get("stew") or {}
    def save(self,**values): self.route.keep(stew={**self.data,**values})

    def banks(self):
        """Each bank with its furnaces of this kind. Only complete banks with two rows can carry a third."""
        rows=[]
        for name in self.route.smeltery.NAMES:
            bank=self.route.smeltery.saved(name)
            if bank and bank["built"]==len(bank["positions"])==6: rows.append((bank,on_top(bank["positions"])))
        return rows

    def build(self):
        """Eight cobblestone each, and only from what is there."""
        built=self.data.get("built",[])
        if self.off: return bool(built)
        missing=[(bank,p) for bank,row in self.banks() for p in row if p not in built]
        if not missing: return bool(built)
        owned=self.factory.holdings()
        missing=missing[:owned[FURNACE]+owned["minecraft:cobblestone"]//8]
        if not missing: return bool(built)
        self.factory.ensure(FURNACE,len(missing))
        feet=None
        for bank,pos in missing:
            if feet is not bank: self.route.smeltery.visit(bank)
            feet=bank
            there=next((b["block"] for b in self.driver.state()["nearby"] if b["pos"]==pos),None)
            try:
                if there and there!=FURNACE: raise Blocked(f"{there} stands there")
                if not there: self.driver.do("place",item=FURNACE,**dict(zip("xyz",pos)))
            except Halt: raise
            except Blocked as e:
                self.off=True
                print("No furnace above the bank at",pos,e,flush=True)
                break
            built=[*built,pos]
            self.save(built=built)
        return bool(built)

    def cooking(self):
        """What comes out for certain. It counts as owned, or the bot would go and mine it again."""
        return Counter({self.data["key"]:self.data["left"]}) if self.data.get("key") else Counter()

    def choose(self):
        """The ore to cook next as (product, ore, recipe). Coal first when it runs low, then the scarcest metal."""
        owned,rows=self.route.owned(),[]
        for key in (*METALS,*GEMS):
            for r in self.factory.graph.options(key,owned,self.factory.stations):
                if r["type"]!=SMELT or len(r["in"])!=1: continue
                for raw in r["in"][0].get("items",[]):
                    if refined(raw) and owned[raw]>=LEAST: rows.append((key!=COAL or owned[COAL]>=2*STACK,owned[key],key,raw,r))
        return min(rows,key=lambda row: row[:4])[2:] if rows else None

    def tend(self):
        """Called between two parts of a job. Takes out what is done and loads the next ore."""
        if self.route.smeltery.busy or not self.route.plant.powered() or self.factory.crowded(): return
        if self.data.get("key"):
            if time.time()<self.data["due"]: return
            key=self.data["key"]
            self.collect()
            if self.data.get("key"): return
            if self.factory.stock()[key]>=STACK: self.route.store({key:self.factory.stock()[key]})
        if not self.build(): return
        found=self.choose()
        if found: self.load(*found)

    def load(self,key,raw,r):
        lanes=[(bank,p) for bank,row in self.banks() for p in row if p in self.data["built"]]
        each,per=output_count(r,key),r.get("ticks",200)
        free=36-sum(i["slot"]<36 for i in self.driver.state()["items"])-3
        owned=self.route.owned()
        total=min(owned[raw],len(lanes)*(STACK//each),STACK*max(0,free))
        # One coal burns for 1600 ticks. Never use up what the boilers need.
        while total>=LEAST and owned[COAL]<SPARE_COAL+len(lanes)+ceil(total*per/BURN[COAL]): total-=16
        if total<LEAST: return
        self.route.fetch(raw,total-self.factory.stock()[raw])
        loads=[total//len(lanes)+(i<total%len(lanes)) for i in range(len(lanes))]
        coal=[ceil(n*per/BURN[COAL]) for n in loads]
        self.route.fetch(COAL,sum(coal)-self.factory.stock()[COAL])
        if self.factory.stock()[raw]<total or self.factory.stock()[COAL]<sum(coal): return
        print("Cooking",total,raw,"while other work goes on",flush=True)
        self.save(key=key,raw=raw,left=total*each,due=round(time.time()+max(loads)*per/20))
        feet=None
        for (bank,pos),n,burn in zip(lanes,loads,coal):
            if feet is not bank: self.route.smeltery.visit(bank)
            feet=bank
            if self.route.smeltery.check(pos)["items"] or self.driver.port("inspect",pos,"down")["items"]: continue  # Not empty. It is collected next time.
            self.driver.refuel(dict(pos=pos,block=FURNACE),COAL,burn)
            self.driver.transfer("insert",pos,"up",raw,n)
        self.route.log.event("note",text=f"Cooking {total} {raw} on the side")
        self.route.go_home()

    def collect(self,need=0):
        """Take out what is done. With a number, wait until the bag holds that many or nothing is left."""
        key=self.data["key"]
        deadline=time.monotonic()+900
        while True:
            left=0
            for bank,row in self.banks():
                row=[p for p in row if p in self.data["built"]]
                if not row: continue
                self.route.smeltery.visit(bank)
                for pos in row:
                    left+=sum(i["count"] for i in self.route.smeltery.check(pos)["items"] if i["item"]==self.data["raw"])
                    done=sum(i["count"] for i in self.driver.port("inspect",pos,"down")["items"] if i["item"]==key and i["extractable"])
                    if done:
                        self.driver.transfer("extract",pos,"down",key,done)
                        self.save(left=max(0,self.data["left"]-done))
            if not left:
                self.save(key=None,raw=None,left=0,due=0)
                break
            self.save(due=round(time.time()+left/6*10+5))
            if self.factory.stock()[key]>=need: break
            if time.monotonic()>deadline: raise Blocked("The furnaces above the banks do not finish. Check their fuel")
            for _ in range(10):
                time.sleep(1)
                self.driver.state()
        self.route.go_home()
