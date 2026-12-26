"""Liquids carried by hand in cells and drums, between any two machines.

A cell keeps its liquid when it moves, so a machine does not have to stand next to the one that feeds it. What stays
behind in a tank would block the next recipe, so it is taken out again and then kept, or emptied in the inventory.
"""
from collections import Counter
from math import ceil
import time

from planner import ASSEMBLER, DRUMS, MB, POURED, UNIVERSAL
from runner import Blocked

CELL=1000  # What a universal cell holds in mB. It also takes less, a plain cell does not.
FULL_DRUM=16000
CELLS=4  # Filled containers to carry at most. They cannot go into a chest without losing track of them.


class Liquids:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        self.driver.liquids=self
        self.reserved=set()  # What someone else looks after.
        self.factory.brewed=self.brewed

    def held(self,fluid=None):
        """Filled containers in the bag."""
        return [r for r in self.driver.state()["items"] if r.get("fluid") and r["slot"]<36 and fluid in (None,r["fluid"])]

    def empty(self,amount=CELL):
        """Slot and ID of an empty container that fits. A drum is only worth it for many cells at once."""
        rows=[r for r in self.driver.state()["items"] if r["slot"]<36 and not r.get("fluid")]
        for kinds in ((*DRUMS,UNIVERSAL) if amount>4*CELL else (UNIVERSAL,*DRUMS)),:
            for kind in kinds:
                for r in rows:
                    if r["item"]==kind: return r
        # Everything is full. The least useful one gives way.
        spare=[r for r in self.held() if self.role(r["fluid"])!="catalyst"]
        if len(self.held())>=CELLS and spare:
            self.purge(min(spare,key=lambda r: r["amount"]))
            return self.empty(amount)
        self.factory.ensure(UNIVERSAL,1)
        return self.empty(amount)

    def role(self,fluid):
        """Catalysts are never used up, so they stay in their cell for good. A liquid that comes up again may wait."""
        if fluid in self.factory.graph.catalysts or fluid in self.reserved or fluid in self.factory.graph.celled: return "catalyst"
        return "keep" if fluid in self.factory.graph.poured else "waste"

    def settle(self,row):
        """Decide what happens to a filled container that is not needed right now."""
        name,role=row["fluid"].split(":")[-1],self.role(row["fluid"])
        if role=="catalyst": return
        keep=("keep",f"keep {row['amount']} mB of {name} in its cell for the next recipe")
        waste=("waste",f"empty {row['amount']} mB of {name} so the cell is free again")
        rich=role=="keep" and row["amount"]>=100 and sum(r["fluid"]==row["fluid"] for r in self.held())<2
        if self.route.chief.pick(f"What to do with leftover {name}",[keep,waste] if rich else [waste,keep])=="waste": self.purge(row)

    def purge(self,row):
        self.driver.do("purge",item=row["item"],slot=row["slot"])

    def draw(self,station,side,amount=CELL):
        """Take liquid out of a machine. An input tank gives it back too, as it does to a player at its screen."""
        cell=self.empty(amount)
        self.driver.walk(station["stand"],recover=True)
        self.driver.port("drain",station["pos"],side,item=cell["item"],slot=cell["slot"])

    def tanks(self,station,side):
        self.driver.walk(station["stand"],recover=True)
        return {t["fluid"]:t["amount"] for t in self.driver.port("inspect",station["pos"],side)["tanks"] if t["amount"]}

    def clear(self,station,keep=None,side="up"):
        """Take every other liquid out of a machine, so that the next one finds room."""
        for _ in range(40):
            foreign={f:n for f,n in self.tanks(station,side).items() if f!=keep}
            if not foreign: return
            if side=="up" and keep in self.tanks(station,side): raise Blocked("Two liquids in one machine. Empty it by hand")
            self.draw(station,side,max(foreign.values()))
            for row in self.held(next(iter(foreign))): self.settle(row)
            for f in foreign: self.note(f,0)
        raise Blocked("A tank does not get empty")

    def ready(self,station,inputs):
        """Fill the tanks of a machine from the cells in the bag, for a recipe that is planned with its liquids. Returns the solids."""
        wanted={i[1:]:n for i,n in inputs.items() if i[0]==MB}
        for _ in range(12):  # What another recipe left goes back into a cell. The first tank gives first, so all of them may have to.
            have=self.tanks(station,"up")
            if have.keys()<=wanted.keys(): break
            self.draw(station,"up",max(have.values()))
        else: raise Blocked("A tank does not get empty")
        self.empty_out(station)
        for fluid,n in wanted.items():
            have=self.tanks(station,"up").get(fluid,0)
            while have<n:
                rows=self.held(fluid)
                if not rows: raise Blocked(f"Only {have} of {n} mB of {fluid}")
                row,before=max(rows,key=lambda r: r["amount"]),sum(r["amount"] for r in rows)
                self.driver.port("fill",station["pos"],"up",item=row["item"],slot=row["slot"])
                # Counted in the cells. With the last liquid the machine starts at once, and then its tank is empty again.
                went=before-sum(r["amount"] for r in self.held(fluid))
                if went<=0: raise Blocked(f"The machine takes no {fluid}")
                have+=went
        self.driver.walk(station["stand"],recover=True)
        return {i:n for i,n in inputs.items() if i[0]!=MB}

    def empty_out(self,station):
        """Draw everything out of the output tank."""
        for _ in range(20):
            have=self.tanks(station,"down")
            if not have: return
            self.draw(station,"down",max(have.values()))
        raise Blocked("The output tank does not get empty")

    def collect(self,recipe,station,target,batches,tend=None):
        """Wait for a liquid and take it along in cells. Returns mB."""
        fluid,wanted=target[1:],batches*next(p["count"] for p in recipe["out"] if target in p.get("items",[]))
        deadline=time.monotonic()+60+recipe.get("ticks",100)*batches/20*2.5
        while (made:=self.tanks(station,"down").get(fluid,0))<wanted:
            if time.monotonic()>deadline: raise Blocked(f"Only {made} of {wanted} mB of {fluid}")
            if tend: tend()
            self.driver.awake(station)
            time.sleep(1)
            self.driver.state()
        self.empty_out(station)
        for row in self.driver.port("inspect",station["pos"],"down")["items"]:
            if row["extractable"]: self.driver.port("extract",station["pos"],"down",item=row["item"],count=min(64,row["count"]))
        return made

    def supply(self,station,recipe,batches,tend=None):
        """Bring the liquid of a recipe, from cells first, then from the machine that makes it."""
        pour=recipe["pour"]
        fluid,need=pour["fluid"],pour["amount"]*batches
        self.clear(station,keep=fluid)
        for _ in range(60):
            have=self.tanks(station,"up").get(fluid,0)
            if have>=need: break
            rows=self.held(fluid)
            if rows:
                row=max(rows,key=lambda r: r["amount"])
                self.driver.port("fill",station["pos"],"up",item=row["item"],slot=row["slot"])
                if self.tanks(station,"up").get(fluid,0)<=have: raise Blocked(f"The machine takes no {fluid}")
                continue
            self.make(pour,need-have)
        else: raise Blocked(f"Could not bring {need} mB of {fluid}")
        self.note(fluid,have)
        self.driver.walk(station["stand"],recover=True)

    def note(self,fluid,amount):
        """Remember what waits in the machine for a load that did not start yet."""
        kept=self.route.data.get("brewed",{})
        if fluid in POURED and kept.get(fluid,0)!=amount: self.route.keep(brewed={**kept,fluid:amount})

    def used(self,recipe,batches):
        """The load is in, so its liquid is spoken for."""
        pour=recipe["pour"]
        self.note(pour["fluid"],max(0,self.route.data.get("brewed",{}).get(pour["fluid"],0)-pour["amount"]*batches))

    def brewed(self):
        """The solids that need not be fetched again, because their liquid is in the machine already."""
        found=Counter()
        for fluid,amount in self.route.data.get("brewed",{}).items():
            source=self.factory.graph.by_id.get(POURED.get(fluid))
            if source: found[source["in"][0]["items"][0]]+=amount//next(p["count"] for p in source["out"] if fluid in p.get("fluids",[]))
        return found

    def make(self,pour,amount):
        """Run the source machine until it holds this much, or a full cell, and draw it."""
        source=self.factory.graph.by_id[pour["source"]]
        if pour.get("cast"): return self.cast(pour,source,amount)
        station=self.factory.stations.get(source["type"])
        if not station: raise Blocked(f"No {source['type']} that makes {pour['fluid']}")
        want=min(amount,CELL)
        have=self.tanks(station,"down").get(pour["fluid"],0)
        if have<want:
            self.clear(station,keep=pour["fluid"],side="down")
            n=min(station.get("batch",8),ceil((amount-have)/pour["per"]))
            item=pour["item"]
            if self.factory.stock()[item]<n: self.factory.ensure(item,n)
            prepare=self.factory.prepare.get(source["type"])
            if prepare: prepare(source,n)
            self.driver.walk(station["stand"],recover=True)
            def tend():
                if prepare: prepare(source,1)
                self.driver.walk(station["stand"],recover=True)
            target=next(p["items"][0] for p in source["out"] if p.get("items") and "chance" not in p)
            self.driver.process(source,station,{item:n},target,batches=n,tend=tend)
        self.draw(station,"down",amount)

    def cast(self,pour,source,amount):
        """Melt ingots for a machine further away. The melter pushes into the assembler beside it, so the metal is drawn from there."""
        through=self.factory.stations.get(ASSEMBLER) or {}
        if not through.get("feeder"): raise Blocked("No assembler beside a melter")
        want=min(amount,CELL)
        have=self.tanks(through,"up").get(pour["fluid"],0)
        if have<want:
            self.clear(through,keep=pour["fluid"])
            n,item=ceil((amount-have)/pour["per"]),pour["item"]
            if self.factory.stock()[item]<n: self.factory.ensure(item,n)
            prepare=self.factory.prepare.get(source["type"])
            if prepare: prepare(source,n)
            self.driver.melt(through,item,n,(lambda: prepare(source,1)) if prepare else None)
            if self.tanks(through,"up").get(pour["fluid"],0)<want: raise Blocked(f"The assembler did not get {want} mB of {pour['fluid']}")
        self.draw(through,"up",amount)
