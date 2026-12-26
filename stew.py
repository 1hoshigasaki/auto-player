"""Six furnaces on top of the two banks, and the steam oven. They cook ore from storage by the stack while the bot does other things."""
from collections import Counter
from math import ceil
import time

from planner import BURN, FURNACE, GEMS, HOMEGROWN, METALS, SMELT, output_count, refined
from runner import Blocked, Halt
import works

STACK=64
LEAST=48  # Ore of one kind that is worth the walk.
PLENTY=256  # Coal in stock below which it goes before any metal. Waiting for it took a sixth of all idle time.
SPARE_COAL=32  # Stays for the boilers.
COAL="minecraft:coal"
PLENTY_GEMS=128  # Of the other gems. The coal vein gives diamonds with every trip, and 233 lay there while more were cooked.


def on_top(positions):
    """The row above a bank. It is reached from the same spot."""
    top=max((p[1] for p in positions),default=0)
    return [[x,y+1,z] for x,y,z in positions if y==top]


class Stew:
    KEY="stew"  # Where the save keeps it.
    LEAST=LEAST
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        self.busy=False
        self.off=False  # No room for them, so do not walk there again in this run.

    @property
    def data(self): return self.route.data.get(self.KEY) or {}
    def save(self,**values): self.route.keep(**{self.KEY:{**self.data,**values}})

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
            if key in GEMS and key!=COAL and owned[key]>=PLENTY_GEMS: continue
            for r in self.factory.graph.options(key,owned,self.factory.stations):
                if r["type"]!=SMELT or len(r["in"])!=1: continue
                for raw in r["in"][0].get("items",[]):
                    if refined(raw) and owned[raw]>=self.LEAST: rows.append((key!=COAL or owned[COAL]>=PLENTY,owned[key],key,raw,r))
        return min(rows,key=lambda row: row[:4])[2:] if rows else None

    def tend(self):
        """Called between two parts of a job. Takes out what is done and loads the next ore."""
        if self.route.smeltery.busy or not self.route.plant.powered() or self.factory.crowded(): return
        if self.data.get("key"):
            if time.time()<self.data["due"]: return
            key=self.data["key"]
            self.collect()
            self.pack(key)
            if self.data.get("key"): return
            if self.factory.stock()[key]>=STACK: self.route.store({key:self.factory.stock()[key]})
        if not self.build(): return
        found=self.choose()
        if found: self.load(*found)

    def pack(self,key): pass

    @staticmethod
    def fire(key,loads,per,owned):
        """Fuel for these loads, or None. The boilers keep their coal, but coal that cooks coal comes back many times over."""
        burns=[ceil(n*per/BURN[COAL]) for n in loads]
        if owned[COAL]>=sum(burns)+(0 if key==COAL else SPARE_COAL): return COAL,burns
        if key==COAL:
            wood=HOMEGROWN["wood"]
            burns=[ceil(n*per/BURN[wood+"_planks"]) for n in loads]
            if owned[wood+"_planks"]+2*owned[wood+"_log"]>=sum(burns): return wood+"_planks",burns  # Two planks a log is the least of any pack.
        return None,[]

    def load(self,key,raw,r):
        lanes=[(bank,p) for bank,row in self.banks() for p in row if p in self.data["built"]]
        each,per=output_count(r,key),r.get("ticks",200)
        free=36-sum(i["slot"]<36 for i in self.driver.state()["items"])-3
        owned=self.route.owned()
        total=min(owned[raw],len(lanes)*(STACK//each),STACK*max(0,free))
        while total>=LEAST:
            loads=[total//len(lanes)+(i<total%len(lanes)) for i in range(len(lanes))]
            fuel,burns=self.fire(key,loads,per,owned)
            if fuel: break
            total-=16
        else: return
        self.route.fetch(raw,total-self.factory.stock()[raw])
        self.route.fetch(fuel,sum(burns)-self.factory.stock()[fuel])
        if fuel!=COAL: self.factory.ensure(fuel,sum(burns))
        if self.factory.stock()[raw]<total or self.factory.stock()[fuel]<sum(burns): return
        print("Cooking",total,raw,"while other work goes on",flush=True)
        self.save(key=key,raw=raw,left=total*each,due=round(time.time()+max(loads)*per/20))
        feet=None
        for (bank,pos),n,burn in zip(lanes,loads,burns):
            if feet is not bank: self.route.smeltery.visit(bank)
            feet=bank
            if self.route.smeltery.check(pos)["items"] or self.driver.port("inspect",pos,"down")["items"]: continue  # Not empty. It is collected next time.
            self.driver.refuel(dict(pos=pos,block=FURNACE),fuel,burn)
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


class Roast(Stew):
    """The steam oven with a crate on each side. It gets hundreds of one kind, once the furnaces above the banks are full.
    Its boilers need ten minutes to heat up and are only lit for such a load."""
    KEY="roast"
    LEAST=256
    MOST=768
    EXTRA={"gtceu:wrought_iron_nugget":("minecraft:iron_nugget",0,576),"gtceu:bronze_ingot":("gtceu:bronze_dust",0,1024)}  # Source, what stays of it, and enough of the product.
    CUT={"minecraft:iron_nugget":("minecraft:iron_ingot",9,256)}  # Made by hand from this, so many each, and what stays of it.
    PACK={"gtceu:wrought_iron_nugget":("gtceu:wrought_iron_ingot",9)}  # What the product is put together to, and from how many.
    HEAT=12000  # Ticks until the boilers give all their steam.
    READY=12000  # mB of steam in each boiler before the oven starts.
    COAL_TICKS=800  # One coal in a high pressure boiler.

    def build(self): return self.route.works.done("steam oven")

    def choose(self):
        found=super().choose()
        if found: return found
        owned=self.route.owned()
        for key,(raw,keep,enough) in self.EXTRA.items():
            whole,per=self.PACK.get(key,(key,0))
            if owned[key]+owned[whole]*per>=enough or self.spare(key,raw,owned)<self.LEAST: continue
            for r in self.factory.graph.options(key,owned,self.factory.stations):
                if r["type"]==SMELT and len(r["in"])==1 and raw in r["in"][0].get("items",[]): return key,raw,r
        return None

    def spare(self,key,raw,owned):
        """How much of it may go in, with what can be cut for it."""
        source,each,keep=self.CUT.get(raw,(raw,0,0))
        return owned[raw]-self.EXTRA.get(key,(0,0))[1]+max(0,owned[source]-keep)*each

    def pack(self,key):
        """Nuggets take nine times the room. Do it at once, also when the bag was too full for all of them."""
        whole,per=self.PACK.get(key,(None,1))
        n=self.factory.stock()[key]//per
        if not whole or not n: return
        self.route.go_home()
        self.factory.bring(whole)
        self.factory.ensure(whole,self.factory.stock()[whole]+n)
        self.route.store({whole:self.factory.stock()[whole]})

    def ticks(self,n,r):
        """The oven does eight at once and takes half as long again."""
        return ceil(n/works.PARALLEL)*r.get("ticks",200)*works.SLOWER

    def coal(self,ticks): return min(STACK,ceil(ticks/self.COAL_TICKS)+1)  # For each boiler.

    def load(self,key,raw,r):
        owned,boilers=self.route.owned(),self.route.works.kettles()
        free=36-sum(i["slot"]<36 for i in self.driver.state()["items"])-6  # Coal and buckets come along.
        trip=STACK*max(0,free)
        # What is cut by hand comes in several trips, because the bag never holds a load of it.
        total=min(self.spare(key,raw,owned),self.MOST,self.MOST if raw in self.CUT else trip)//works.PARALLEL*works.PARALLEL
        while total>=self.LEAST and owned[COAL]<SPARE_COAL+len(boilers)*self.coal(self.HEAT+self.ticks(total,r)): total-=STACK
        if total<self.LEAST or not trip: return
        self.fuel(self.HEAT+self.ticks(total,r))
        crate,_,stand=self.route.works.crates()
        first=min(total,trip)
        self.supply(raw,first)
        if self.factory.stock()[raw]<first: return
        self.driver.walk(stand,recover=True)
        if self.driver.port("inspect",self.route.works.steamy(works.OVEN_AT)["control"],"up").get("isFormed")!="true": raise Blocked("The steam oven is not complete")
        print("Baking",total,raw,"while other work goes on",flush=True)
        self.save(key=key,raw=raw,left=total*output_count(r,key),ticks=r.get("ticks",200),each=output_count(r,key),
                  due=round(time.time()+self.HEAT/20))  # Then it has to be switched on.
        for start in range(0,total,trip):
            part=min(trip,total-start)
            if start:
                self.supply(raw,part)
                self.driver.walk(stand,recover=True)
            for n in range(0,part,STACK): self.driver.transfer("insert",crate,"up",raw,min(STACK,part-n))
        self.route.log.event("note",text=f"Baking {total} {raw} in the steam oven")
        self.route.go_home()

    def start(self,oven,stand,ticks):
        """Switch the oven on once its boilers carry it. Cold ones made it give up for good and burned their coal for nothing."""
        steam=self.fuel(ticks)
        if min(steam)<self.READY: return False
        self.route.switch(oven["control"],stand)
        self.route.log.event("note",text=f"Started the steam oven with {sum(steam)} mB of steam")
        return True

    def supply(self,raw,n):
        if raw in self.CUT:
            self.route.go_home()  # The workbench is there.
            self.factory.ensure(raw,n)
        else: self.route.fetch(raw,n-self.factory.stock()[raw])

    def fuel(self,ticks):
        """Water and coal in all four boilers for this long."""
        coal,boilers=self.coal(ticks),self.route.works.kettles()
        self.route.fetch(COAL,coal*len(boilers)-self.factory.stock()[COAL])
        return [self.route.plant.tend(b,coal) for b in boilers]

    def collect(self,need=0):
        """Take out what is done. With a number, wait for that many. What is left in the crate goes on baking."""
        if self.busy: return
        self.busy=True
        try:
            key,oven=self.data["key"],self.route.works.steamy(works.OVEN_AT)
            crate,out,stand=self.route.works.crates()
            deadline=time.monotonic()+3600
            while True:
                self.driver.walk(stand,recover=True)
                count=lambda pos,item: sum(i["count"] for i in self.driver.port("inspect",pos,"up")["items"] if i["item"]==item)
                # The hatches are hidden behind the crates. What is in them follows from what has come out so far.
                waiting=count(crate,self.data["raw"])
                view=self.driver.port("inspect",oven["control"],"up")
                working,on=view.get("getStatus")=="WORKING",view.get("isWorkingEnabled")!="false"
                n=taken=count(out,key)
                while n>0 and not self.factory.crowded():
                    moved=min(STACK,n)
                    self.driver.transfer("extract",out,"up",key,moved)
                    n-=moved
                    self.save(left=max(0,self.data["left"]-moved))
                if n>0:  # The bag is full. Come back for the rest.
                    self.save(due=round(time.time()))
                    return
                left=max(waiting,ceil(self.data["left"]/self.data.get("each",1)))
                # Standing still with nothing new twice in a row means that the rest is not there any more.
                quiet=0 if taken or working or waiting or not on else self.data.get("quiet",0)+1
                self.save(quiet=quiet)
                if not waiting and not working and (left<works.PARALLEL or quiet>1):
                    self.save(key=None,raw=None,left=0,due=0,quiet=0)
                    break
                more=self.ticks(left,dict(ticks=self.data["ticks"]))
                running=on or self.start(oven,stand,more)
                self.save(due=round(time.time()+(more/20+20 if running else 120)))
                if self.factory.stock()[key]>=need: break
                if time.monotonic()>deadline: raise Blocked("The steam oven does not finish. Check its boilers")
                if on and not working: self.fuel(more)  # Out of coal.
                if self.driver.meanwhile and self.driver.meanwhile(60,key): continue
                for _ in range(10):
                    time.sleep(2)
                    self.driver.state()
            self.route.go_home()
        finally: self.busy=False
