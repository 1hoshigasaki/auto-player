"""Oil for the electric blast furnace.

An electric pump empties a whole pool of oil into drums. On site it runs on one small boiler, because a bucket takes
only 64 EU. At home a distillery turns the oil into naphtha, which gives eight times the power of raw oil and burns in
gas turbines. The three drums of the turbine house stay where they are. Five more carry the oil home and pour it in.
"""
from collections import Counter
from math import ceil, dist
import json
import time

from planner import LADDER
from runner import Blocked, Halt, put
import lines
import works

# Facts of this pack.
CRUDE,FUEL="gtceu:oil_medium","gtceu:sulfuric_naphtha"
PUMP="gtceu:lv_pump"
GAIN,EU=1.5,40  # mB of naphtha from one of oil, and EU of naphtha for each mB.
REFINE=dict(ticks=20,tickIn=[dict(eu=24)],oil=50)  # One batch of the distillery.
WHOLE=64000  # mB in a steel drum.
CARRIED=5  # Drums for a trip.
COAL_WELL=40  # Heat for 25 minutes on site.
SITE_WATER=2
WELL_LADDERS=8  # To spare.
HILL=10  # The ground above a pool can be this much higher than home.
RACK=tuple((x,1,-1) for x in range(CARRIED+2))  # Where the drums for carrying stand, at the south edge of the strip.
NAPHTHA,HYDROGEN,OXYGEN,ACID="gtceu:naphtha","gtceu:hydrogen","gtceu:oxygen","gtceu:hydrogen_sulfide"
WASH,GAS,CLEAN_EU=12000,2000,320  # mB of sulfuric naphtha and hydrogen for one wash, and EU of the clean naphtha for each mB.
SPLITS=4  # Buckets of water at a time. Each one is the hydrogen for a wash.
STILL_FEET,WASH_FEET,SPLIT_FEET,HOUSE=(0,1,-5),(1,1,-5),(1,1,-9),(2,1,-4)
ROW_FEET,ROW_LOW,ROW_LOOK=(1,1,4),{NAPHTHA:12000,FUEL:24000},600  # The drum of the machine row, when to refill it, and seconds between two looks.
WASHES=8  # Three fill the tanks of the four strong generators.
FIRST=4000  # mB of naphtha to start with, made on steam power. From there on the distillery runs on six times less than it makes.
WAY=dict(north=(0,-1),south=(0,1),west=(-1,0),east=(1,0))
BACK=dict(north="south",south="north",west="east",east="west")


class Oil:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        self.filling,self.looked=False,None
        self.seen={}  # When other drums were looked at last.
        self.busy,self.kept=False,set()  # What must stay in the bag until the trip is over.
        route.liquids.reserved|={CRUDE,FUEL,NAPHTHA,HYDROGEN,OXYGEN,ACID}
        if self.done(): self.factory.prepare[works.EBF]=self.fuel
        self.factory.suppliers.update({"~"+NAPHTHA:self.some_naphtha,"~"+OXYGEN:self.some_oxygen,"~gtceu:steam":self.some_steam})

    @property
    def data(self): return self.route.data.get("oil",{})
    def save(self,**values): self.route.keep(oil={**self.data,**values})
    def done(self): return self.data.get("running",False)
    def spot(self,at): return self.route.plant.spot(at)

    # Drums

    def drums(self,fluid=None):
        """Drums in the bag that hold this, or the empty ones."""
        return [r for r in self.driver.state()["items"] if r["slot"]<36 and r["item"]==works.DRUM and r.get("fluid")==fluid]

    def level(self,at,feet,pos=False,side="up"):
        """What a drum or tank holds."""
        self.driver.walk(feet if pos else self.spot(feet),recover=True)
        view=self.driver.port("inspect",at if pos else self.spot(at),side)
        tank=next((t for t in view["tanks"] if t["amount"]),None)
        return (tank["fluid"],tank["amount"]) if tank else (None,0)

    def rack(self):
        """Put down every drum in the bag, then write down what is in each. An empty one always goes first, so look afterwards."""
        kept=dict(self.data.get("rack",{}))
        free=[c for c in RACK if str(c) not in kept]
        for cell in free:
            if not sum(r["count"] for r in self.driver.state()["items"] if r["slot"]<36 and r["item"]==works.DRUM): break
            feet=(cell[0],1,cell[2]-1)
            self.driver.walk(self.spot(feet),recover=True)
            if self.route.plant.block_at(self.spot(cell))!=works.DRUM:
                put(self.driver,works.DRUM,self.spot(cell),self.spot(feet))
            kept[str(cell)]=list(self.level(cell,feet))
            self.save(rack=kept)

    def lift(self,cell):
        """Take one drum off the rack. It keeps what is in it."""
        at=self.spot(cell)
        self.driver.walk(self.spot((cell[0],1,cell[2]-1)),recover=True)
        self.driver.port("unbuild",at,"up",item=works.DRUM)
        self.save(rack={k:v for k,v in self.data["rack"].items() if k!=str(cell)})

    def pick(self,fluid=None):
        """A drum with this liquid, or an empty one, from the bag or the rack. None when there is none."""
        if not self.drums(fluid):
            cell=next((c for c in RACK if (row:=self.data.get("rack",{}).get(str(c))) and row[0]==fluid),None)
            if cell is None:
                if fluid is not None or not self.spare(): return None
            else: self.lift(cell)
        return max(self.drums(fluid),key=lambda r: r.get("amount",0),default=None)

    def spare(self):
        """Empty a drum of oil from the rack into that of the distillery. For want of one the bot walked to a full gas tank ten times over."""
        for cell in RACK:
            fluid,amount=self.data.get("rack",{}).get(str(cell),(None,0))
            if fluid!=CRUDE or self.level(works.OIL_DRUM,STILL_FEET)[1]+amount>WHOLE: continue
            self.lift(cell)
            self.pour(max(self.drums(CRUDE),key=lambda r: r["amount"]),works.OIL_DRUM,STILL_FEET)
            return bool(self.drums())
        return False

    def won(self):
        """Naphtha in the drum that took it back out of the old steam pipes. It feeds the same generators."""
        return self.level(works.WON,works.WON_FEET)[1] if self.route.works.done("old steam line") else 0

    def inside(self):
        """Naphtha in the tanks of the four strong generators. That is a whole drum, and the bot once waited ten minutes beside it."""
        if not self.data.get("clean") or not self.route.works.done("strong furnace"): return 0
        return sum(n for x in works.STRONG_ROW if (row:=self.level((x,1,-8),(x,1,-9)))[0]==NAPHTHA for n in row[1:])

    def ample(self):
        """Where to draw naphtha, the fuller one of both drums."""
        here=self.level(works.BURNER,HOUSE)[1]
        return (works.WON,works.WON_FEET) if here<WHOLE//4 and self.won()>here else (works.BURNER,HOUSE)

    def pour(self,row,at,feet):
        self.driver.walk(self.spot(feet),recover=True)
        self.driver.port("fill",self.spot(at),"up",item=row["item"],slot=row["slot"])

    def crude(self):
        """mB of oil that is left to refine."""
        return sum(n for f,n in self.data.get("rack",{}).values() if f==CRUDE)+sum(r["amount"]*r["count"] for r in self.drums(CRUDE))

    def feed(self):
        """Oil for the distillery. Returns what is left in its drum."""
        oil=self.level(works.OIL_DRUM,STILL_FEET)[1]
        if oil<=WHOLE//4 and self.crude():
            self.pour(self.pick(CRUDE),works.OIL_DRUM,STILL_FEET)
            oil=self.level(works.OIL_DRUM,STILL_FEET)[1]
        return oil

    # Naphtha without sulfur

    def wet(self,at,feet):
        """All liquids in a machine."""
        self.driver.walk(self.spot(feet),recover=True)
        found={}
        for side in ("up","down"):
            for t in self.driver.port("inspect",self.spot(at),side)["tanks"]:
                if t["amount"]: found[t["fluid"]]=max(found.get(t["fluid"],0),t["amount"])
        return found

    def tap(self,at,feet,side="down"):
        """Draw a liquid into an empty drum. Returns what came out."""
        if not (row:=self.pick()):
            self.factory.ensure(works.DRUM,1)
            row=self.pick()
        before={r["slot"] for r in self.driver.state()["items"] if r.get("fluid")}
        self.driver.walk(self.spot(feet),recover=True)
        self.driver.port("drain",self.spot(at),side,item=works.DRUM,slot=row["slot"])
        got=[r for r in self.driver.state()["items"] if r["item"]==works.DRUM and r.get("fluid") and r["slot"] not in before]
        return got[0]["fluid"] if got else None

    def dump(self,fluid):
        for row in self.drums(fluid): self.driver.do("purge",item=row["item"],slot=row["slot"])

    def split(self):
        """Fetch the hydrogen of the electrolyzer and give it water for more."""
        inside=self.wet(works.SPLITTER,SPLIT_FEET)
        if inside.get(HYDROGEN,0)>=GAS:
            self.tap(works.SPLITTER,SPLIT_FEET)
            inside=self.wet(works.SPLITTER,SPLIT_FEET)
        if inside.get(OXYGEN,0)>=8000 and not inside.get(HYDROGEN):  # It fills up too, and then nothing runs any more.
            self.tap(works.SPLITTER,SPLIT_FEET)
            self.dump(OXYGEN)
        if inside.get("minecraft:water",0)<1000:
            for _ in range(SPLITS//SITE_WATER):
                self.factory.ensure(lines.FULL,SITE_WATER)
                self.driver.walk(self.spot(SPLIT_FEET),recover=True)
                for _ in range(SITE_WATER): self.driver.port("fill",self.spot(works.SPLITTER),"up",item=lines.FULL)

    def vent(self):
        """Empty the drum behind the washer before it is full, or the washer stops. Only sulfide is ever thrown away.
        Should naphtha have got in there first, the drum goes to the others and an empty one takes its place."""
        fluid,n=self.level(works.ACID_DRUM,SPLIT_FEET)
        if fluid==ACID and n<.75*WHOLE or fluid not in (ACID,NAPHTHA): return
        at,feet=self.spot(works.ACID_DRUM),self.spot(SPLIT_FEET)
        if fluid==NAPHTHA and not self.drums():  # Not one that holds something.
            self.factory.ensure(works.DRUM,1)
            self.driver.walk(feet,recover=True)
        self.driver.port("unbuild",at,"up",item=works.DRUM)
        self.dump(ACID)
        put(self.driver,works.DRUM,at,feet,side="north")

    def cells(self,fluid,at,feet,count,more,side="up"):
        """Fill cells from a drum or machine. When it is empty, something has to make more."""
        station=dict(pos=self.spot(at),stand=self.spot(feet))
        for _ in range(40):
            have=self.factory.stock()["~"+fluid]
            if have>=count: return
            there,n=self.level(at,feet,side=side)
            if there==fluid and n>=min(1000,count-have): self.route.liquids.draw(station,side)
            else: more(count-have)
        raise Blocked(f"Not enough {fluid}")

    def some_naphtha(self,count):
        """For chemistry, out of a drum. What is in the generators does not help here: with 16000 mB in those
        the bot walked from one empty drum to the other for eight minutes, and the drum of the machine row was half full."""
        at=self.ample()
        if self.level(*at)[1]<count:
            fluid,n=self.level(works.ROW_DRUM,ROW_FEET)
            if fluid==NAPHTHA and n>=count: at=(works.ROW_DRUM,ROW_FEET)
        self.cells(NAPHTHA,*at,count,lambda n: self.gather(max(FIRST,n),tanks=False))

    def some_oxygen(self,count):
        """The splitter gives four buckets off with each piece of silicon."""
        x=works.TALL_X+works.TALL["gtceu:electrolyzer"][1]
        self.cells(OXYGEN,(x,1,works.TALL_Z-1),(x,1,works.TALL_Z-3),count,
                   lambda n: self.factory.ensure("gtceu:silicon_dust",self.factory.stock()["gtceu:silicon_dust"]+max(3,ceil(n/4000))),"down")

    def some_steam(self,count):
        kettle=self.route.works.kettles()[0]
        def more(n):
            self.route.plant.tend(kettle,8)
            if not (self.driver.meanwhile and self.driver.meanwhile(60,"steam")): time.sleep(10)
        self.cells("gtceu:steam",works.STEAM_DRUM,works.STEAM_FEET,count,more)

    def vacate(self,at,feet,recipe,batches):
        """Room for the gas of a load in the tank of its machine. A full one stops it. A drum on top never got any of it, because
        the bottom of a drum only gives. Oxygen is of no use yet, but nothing that burns is ever thrown away."""
        gas=Counter()
        for p in recipe["out"]:
            if p.get("fluids"): gas[p["fluids"][0]]+=p.get("count",0)*batches
        for _ in range(6):
            self.driver.walk(self.spot(feet),recover=True)
            tanks=[t for t in self.driver.port("inspect",self.spot(at),"down")["tanks"] if t["amount"]]
            if not any(t["amount"]+gas[t["fluid"]]>t.get("capacity",WHOLE) for t in tanks if t["fluid"] in gas): return
            top=(at[0],at[1]+1,at[2])
            if not self.pick() and self.route.plant.block_at(self.spot(top))==works.DRUM:
                self.driver.port("unbuild",self.spot(top),"up",item=works.DRUM)
            there=self.tap(at,feet)
            if there and there not in (NAPHTHA,FUEL,CRUDE): self.dump(there)
        raise Blocked(f"The gas tank at {self.spot(at)} does not get empty")

    def wash(self):
        """Take the clean naphtha out of the washer and give it what the next wash needs. Returns mB of sulfuric naphtha that wait."""
        self.vent()
        inside=self.wet(works.WASHER,WASH_FEET)
        for _ in range(3):  # Whatever came first is in the drum. The sulfur normally leaves through the back by itself.
            if not inside.get(NAPHTHA): break
            if self.tap(works.WASHER,WASH_FEET)==ACID: self.dump(ACID)
            inside=self.wet(works.WASHER,WASH_FEET)
        if inside.get(HYDROGEN,0)<GAS:
            if not self.pick(HYDROGEN): self.split()
            if row:=self.pick(HYDROGEN): self.pour(row,works.WASHER,WASH_FEET)
        raw=self.level(works.NAPHTHA_DRUM,STILL_FEET)[1]
        if inside.get(FUEL,0)<WASH:
            if not self.pick(FUEL) and inside.get(FUEL,0)+raw>=WASH: self.tap(works.NAPHTHA_DRUM,STILL_FEET,"up")
            if row:=self.pick(FUEL): self.pour(row,works.WASHER,WASH_FEET)
        for row in self.drums(FUEL):  # The rest goes back.
            if self.level(works.NAPHTHA_DRUM,STILL_FEET)[1]<WHOLE: self.pour(row,works.NAPHTHA_DRUM,STILL_FEET)
        return self.level(works.NAPHTHA_DRUM,STILL_FEET)[1]+self.wet(works.WASHER,WASH_FEET).get(FUEL,0)

    def power(self,on,machines=((works.STILL,STILL_FEET),(works.SPLITTER,SPLIT_FEET))):
        """The generators carry the furnace or these machines, not both. Naphtha is made before a load."""
        off=self.data.get("off",[])
        for at,feet in machines:
            if (str(at) in off)==on:
                self.route.switch(self.spot(at),self.spot(feet),on)
                off=[k for k in off if k!=str(at)]+([] if on else [str(at)])
                self.save(off=off)

    def smelting(self):
        furnace=self.factory.stations.get(works.EBF)
        if not furnace: return False
        self.driver.walk(furnace["stand"],recover=True)
        return self.driver.port("inspect",furnace["control"],"up").get("getStatus")=="WORKING"

    def row(self,drum=works.ROW_DRUM,feet=ROW_FEET):
        """Naphtha for the machine row, or for another drum. Never out of the drum of the blast furnace while that works."""
        main=drum==works.ROW_DRUM
        looked=self.looked if main else self.seen.get(drum)
        if self.filling or looked is not None and time.monotonic()-looked<ROW_LOOK: return
        self.filling=True
        try:
            fluid=NAPHTHA if not main or self.route.works.done("row generators") else FUEL
            low,level=ROW_LOW[fluid],self.level(drum,feet)[1]
            while level<low or level<WHOLE//2 and self.store(fluid):
                if not self.store(fluid) and fluid==FUEL:
                    if level>=low//3 and self.smelting(): break
                    self.refined()
                elif not self.store(fluid):
                    if level>=low//3 and self.smelting(): break
                    # An empty row takes what the furnace has, because the work during a wait needs the row's machines.
                    if level>=low//3 or self.level(works.BURNER,HOUSE)[1]+self.won()<low//3 or self.smelting(): self.gather(low if level>=low//3 else low//3)
                    for _ in range(WASHES):
                        if self.store(fluid) or self.level(*(at:=self.ample()))[1]: break
                        self.gather(low//3,tanks=False)  # Out of the tank of a generator nothing comes back, and empty ones swallow a whole wash.
                    else: raise Blocked("No naphtha in the drums for the machine row")
                    if not self.store(fluid): self.tap(*at,"up")
                row=self.pick(fluid)
                if not row: raise Blocked("No naphtha for the machine row")
                self.pour(row,drum,feet)
                before,level=level,self.level(drum,feet)[1]
                if level<=before: break  # The generators took it.
            self.rack()
            if main: self.looked=time.monotonic()
            else: self.seen[drum]=time.monotonic()
        finally: self.filling=False

    def refined(self):
        """A drum of what the distillery makes. The furnace may burn something else by then."""
        deadline=time.monotonic()+3600
        while self.level(works.NAPHTHA_DRUM,STILL_FEET)[1]<FIRST:
            if not self.feed(): self.trip()
            if self.data.get("clean"): self.power(True,((works.STILL,STILL_FEET),))
            if time.monotonic()>deadline: raise Blocked("The distillery made no naphtha for an hour")
            if not (self.driver.meanwhile and self.driver.meanwhile(60,"naphtha")): time.sleep(5)
        self.feed()
        self.tap(works.NAPHTHA_DRUM,STILL_FEET,"up")

    def store(self,fluid=NAPHTHA):
        """mB of a liquid in the bag and on the rack."""
        return sum(n for f,n in self.data.get("rack",{}).values() if f==fluid)+sum(r["amount"]*r["count"] for r in self.drums(fluid))

    def purify(self):
        """The machines first. The old turbines give the power for the first wash, and only then make room for the new generators."""
        build=self.route.works
        if not build.done("naphtha washer"): build.build("naphtha washer")
        if not build.done("naphtha cables"): build.build("naphtha cables")
        if not build.done("naphtha generators"):
            deadline=time.monotonic()+3600
            while not build.data.get("naphtha generators") and self.store()<WASH:
                self.feed()
                raw=self.wash()
                self.rack()
                # The thin cable carries two of the three machines.
                self.power(raw<WASH,((works.STILL,STILL_FEET),))
                self.power(raw>=WASH,((works.SPLITTER,SPLIT_FEET),))
                if time.monotonic()>deadline: raise Blocked("No clean naphtha after an hour")
                if self.store()<WASH and not (self.driver.meanwhile and self.driver.meanwhile(60,"clean naphtha")): time.sleep(5)
            build.build("naphtha generators")
        if not build.done("furnace cables"): build.build("furnace cables")
        self.save(clean=True)
        self.gather(FIRST)
        self.route.log.event("note",text="The generators run on clean naphtha")

    def serve_clean(self):
        oil=self.feed()
        raw=self.wash()
        ready=self.level(works.BURNER,HOUSE)[1]
        while ready<.8*WHOLE and (row:=self.pick(NAPHTHA)):
            self.pour(row,works.BURNER,HOUSE)
            before,ready=ready,self.level(works.BURNER,HOUSE)[1]
            if ready<=before: break  # The generators took it.
        self.rack()
        self.save(oil=oil+self.crude(),fuel=ready,raw=raw+self.store())
        return ready

    def serve(self,want=WHOLE//2):
        """Refill the distillery and the turbines from what is there, up to what is wanted. Returns mB of naphtha ready to burn."""
        if self.data.get("clean"): return self.serve_clean()
        still,house=STILL_FEET,HOUSE
        oil=self.feed()
        made=self.level(works.NAPHTHA_DRUM,still)[1]
        ready=self.level(works.BURNER,house)[1]
        # The bag or the rack may still hold naphtha from before.
        if ready<want and not self.pick(FUEL) and (made>=8000 or made and ready+made>=want) and (row:=self.pick()):
            self.driver.walk(self.spot(still),recover=True)
            self.driver.port("drain",self.spot(works.NAPHTHA_DRUM),"up",item=works.DRUM,slot=row["slot"])
        for row in self.drums(FUEL):
            if ready<WHOLE:
                self.pour(row,works.BURNER,house)
                self.save(primed=True)
            ready=self.level(works.BURNER,house)[1]
        self.rack()
        self.save(oil=oil+self.crude(),fuel=ready)
        return ready

    def fuel(self,recipe,batches):
        """Naphtha for one load of the furnace, before it starts. For more than a drum the bot comes by again."""
        eu=max((e.get("eu",0) for e in recipe.get("tickIn",[])),default=0)*recipe["ticks"]*batches
        clean=self.data.get("clean")
        strong=self.route.works.done("strong furnace")
        if strong and eu/recipe["ticks"]/batches<=works.STRONG/4: eu*=2  # With more volts it is done in half the time, for four times the power.
        self.gather(min(ceil(1.1*eu/(CLEAN_EU if clean else EU)),.8*WHOLE))
        if clean: self.power(strong)  # By then the distillery has generators of its own.

    def gather(self,need,tanks=True):
        """Wait until so much naphtha is ready, and fetch more oil when there is too little of it."""
        deadline,clean=time.monotonic()+3600,self.data.get("clean")
        inside=self.inside if tanks else lambda: 0
        if clean:
            if (here:=self.level(works.BURNER,HOUSE)[1])>=need or tanks and here+self.won()>=need or here+inside()>=need: return
            need=min(2*need,.8*WHOLE)  # Then the next load need not wait.
        while (ready:=self.serve(need)+inside())<need:
            if clean: self.power(True)
            coming=GAIN*self.data["oil"]+(self.data["raw"] if clean else self.level(works.NAPHTHA_DRUM,STILL_FEET)[1])
            if ready+coming<need: self.trip()
            if time.monotonic()>deadline: raise Blocked(f"Only {ready} mB of naphtha after an hour")
            seconds=max(60,(WASH-self.data["raw"])/75) if clean else max(20,(need-ready)/150)  # The distillery makes 150 mB a second.
            if not (self.driver.meanwhile and self.driver.meanwhile(min(seconds,300),"naphtha")): time.sleep(5)

    def work(self):
        """The first drums, and enough naphtha made with steam that the turbines can run the distillery themselves."""
        if self.drums(CRUDE): self.rack()  # Interrupted on the way home. Full drums lie in one stack, and only single ones can be poured.
        if not self.data.get("rack") and not self.crude(): self.trip()
        ready=self.serve()
        # Naphtha that is there already means full gas turbines, and they run the distillery without steam.
        if ready<FIRST and not self.data.get("primed") and not self.level(works.NAPHTHA_DRUM,(0,1,-5))[1]:
            batches=ceil(FIRST/GAIN/REFINE["oil"])
            self.route.works.fire(REFINE,batches)
        self.gather(FIRST)
        self.save(running=True)
        self.factory.prepare[works.EBF]=self.fuel
        self.route.log.event("note",text="The blast furnace runs on oil")

    # The trip

    def pools(self):
        """Where oil was seen, the nearest first, without the pools that are empty.
        A well that still gives oil counts even when its pool is no longer among the sights. The bot walked 375 blocks past one like that."""
        home=self.factory.home or [0,64,0]
        dry=self.data.get("dry",[])
        spots=[r["pos"] for r in self.route.data.get("sites",[]) if r["block"]==CRUDE and r["pos"] not in dry]
        spots+=[p for p in map(json.loads,self.data.get("wells",{})) if p not in dry and p not in spots]
        return sorted(spots,key=lambda p: dist(p[::2],home[::2]))

    def kit(self,pools=()):
        for cell in RACK:  # Full ones stay at home.
            if self.data.get("rack",{}).get(str(cell),[CRUDE])[0] is None: self.lift(cell)
        owned=self.route.owned()  # After an interruption, what is missing here still stands at the pool.
        parts=[i for i in (PUMP,lines.TURBINE,lines.HP_BOILER) if not self.data.get("site") or owned[i]]
        self.factory.batch(dict.fromkeys(parts,1))
        spare=min(CARRIED,len(RACK)-len(self.data.get("rack",{})))
        if (n:=sum(r["count"] for r in self.drums()))<spare: self.factory.ensure(works.DRUM,spare)
        # The boilers at home burn 100 coal in five minutes. With them and the machines on hold, the pump gets its share.
        before,self.route.rounding=self.route.rounding,True
        try:
            with self.route.plant.off_grid():
                self.route.coal(COAL_WELL)
                self.route.fetch(lines.COALS[0],COAL_WELL-self.factory.stock()[lines.COALS[0]])
        finally: self.route.rounding=before
        self.factory.ensure(lines.FULL,SITE_WATER)
        if not self.factory.stock()[lines.WRENCH]: self.factory.ensure(lines.WRENCH)
        # For the way down to the nearest pool. Without them the bot came home again to make some.
        if pools: self.factory.ensure(LADDER,max(0,(self.factory.home or [0,64,0])[1]+HILL-pools[0][1])+WELL_LADDERS)
        # All the errands above may have filled the bag and sent something back into the chests.
        needs={**dict.fromkeys(parts,1),works.DRUM:spare,lines.COALS[0]:COAL_WELL,lines.FULL:SITE_WATER,lines.WRENCH:1}
        for item,n in needs.items():
            if (short:=n-self.factory.stock()[item])>0: self.route.fetch(item,short)
        if gone:=[i for i,n in needs.items() if self.factory.stock()[i]<n]: raise Blocked("Not packed for the oil trip: "+", ".join(gone))
        return n

    def packed(self):
        """Everything for the trip is made, and only coal may be missing."""
        owned=self.route.owned()
        return self.route.stage=="oil power" and all(owned[i] for i in (PUMP,lines.TURBINE,lines.HP_BOILER,works.DRUM))

    def trip(self):
        if self.busy: raise Blocked("Already on the way for oil")
        pools=self.pools()
        if not pools: raise Blocked("No pool of oil known. Look around further away")
        self.busy=True
        self.kept={PUMP,lines.TURBINE,lines.HP_BOILER,works.DRUM,lines.COALS[0],lines.FULL,lines.WRENCH,LADDER}
        try:
            self.kit(pools)
            for pool in pools[:3]:
                try:
                    if self.well(pool): break
                except Halt: raise
                except Blocked as e:
                    if self.data.get("site"): raise  # The pump still stands there.
                    print("No oil from",pool,"·",e,flush=True)
                    self.route.log.event("note",text=f"No oil from {pool}. {e}")
                    self.save(dry=[*self.data.get("dry",[]),pool])
            else: raise Blocked("None of the pools can be reached")
            self.route.go_home()
            self.rack()
        finally: self.busy,self.kept=False,set()

    def well(self,pool):
        """Shaft, tunnel, pump. Every step may be repeated after an interruption. True when a drum is full."""
        site=self.data.get("site")
        if not site or site["pool"]!=pool:
            wells=self.data.get("wells",{})  # A pool that was not empty has its shaft and tunnel already.
            self.driver.hop(pool[0],pool[2])
            found=wells.get(str(pool)) or self.driver.do("well",block=CRUDE,x=pool[0],z=pool[2])
            self.save(wells={**wells,str(pool):found})
            self.factory.ensure(LADDER,found["top"][1]-found["bottom"][1]+WELL_LADDERS)
            site=dict(found,pool=pool)
        x,y,z=site["pump"]
        dx,dz=WAY[site["side"]]
        cell=lambda n,h=0: [x+n*dx,y+h,z+n*dz]
        if self.driver.state()["pos"]!=site["bottom"]: self.route.sink(site["top"],site["bottom"])
        self.save(site=site)
        for n in range(-2,3):  # From the ladder on. The bot stands two cells before the one it digs.
            for h in (1,0):
                self.driver.do("dig",**dict(zip("xyz",cell(n,h))))
            if n<1: self.step(cell(max(-3,n-1)))  # Not above the hole of the pump, which is open when the well is used again.
        self.put(lines.HP_BOILER,cell(2),cell(-1),site["side"])
        if not any(t["amount"] for t in self.driver.port("inspect",cell(2),"up")["tanks"]):
            for _ in range(SITE_WATER): self.driver.port("fill",cell(2),"up",item=lines.FULL)
        have=self.factory.stock()[lines.COALS[0]]
        if have: self.driver.port("insert",cell(2),"up",item=lines.COALS[0],count=min(COAL_WELL,have))
        self.put(lines.TURBINE,cell(1),cell(-1),BACK[site["side"]])
        for h in (-1,-2):
            self.driver.walk(cell(-1))
            self.driver.do("dig",**dict(zip("xyz",cell(0,h))))
        self.put(PUMP,cell(0),cell(-1),BACK[site["side"]],hang=BACK[site["side"]])
        full,empty=self.drain(cell)
        self.leave(cell,empty)
        return full

    def step(self,to):
        """One step on in the tunnel. A hole in its floor is closed first."""
        try: return self.driver.walk(to)
        except Halt: raise
        except Blocked:
            stock=self.factory.stock()
            rock=next((i for i in ("minecraft:cobblestone","minecraft:cobbled_deepslate","minecraft:dirt") if stock[i]),None)
            if not rock: raise
            self.driver.do("place",item=rock,x=to[0],y=to[1]-1,z=to[2])
        self.driver.walk(to)

    def put(self,item,at,feet,front,hang=None):
        self.driver.walk(feet)
        if self.route.plant.block_at(at)!=item:
            put(self.driver,item,at,feet,**(dict(side=hang) if hang else {}))
        self.driver.port("face",at,front)

    def drain(self,cell):
        """One drum after the other before the pump. Returns how many got full and whether the pool is empty."""
        full,at,feet=0,cell(-1),cell(-2)
        self.driver.walk(feet)
        while True:
            if self.route.plant.block_at(at)!=works.DRUM:
                if full>=CARRIED or not self.drums(): return full,False  # Seven were in the bag once, four minutes of standing there for each.
                put(self.driver,works.DRUM,at,feet)
            last,since=-1,time.monotonic()
            while True:
                amount=self.level(at,feet,pos=True)[1]
                if amount>=WHOLE: break
                if amount>last: last,since=amount,time.monotonic()
                # Until the first bucket the boiler has to get warm.
                if time.monotonic()-since>(90 if amount or full else 900): break
                time.sleep(3)
            self.driver.port("unbuild",at,"up",item=works.DRUM)
            if amount<WHOLE:
                if not amount and not full: raise Blocked("The pump brings up no oil")
                return full+bool(amount),True
            full+=1

    def leave(self,cell,empty):
        """Take everything along again. The coal comes out first, or the boiler cannot be moved."""
        self.driver.walk(cell(-1))
        self.driver.port("unbuild",cell(0),"up",item=PUMP)
        self.driver.port("unbuild",cell(1),"up",item=lines.TURBINE)
        left=sum(s["count"] for s in self.driver.port("inspect",cell(2),"up")["items"] if s["item"] in lines.COALS and s["extractable"])
        if left: self.driver.port("extract",cell(2),"up",item=lines.COALS[0],count=left)
        self.driver.port("unbuild",cell(2),"up",item=lines.HP_BOILER)
        pool=self.data["site"]["pool"]
        self.save(site=None,**(dict(dry=[*self.data.get("dry",[]),pool]) if empty else {}))
