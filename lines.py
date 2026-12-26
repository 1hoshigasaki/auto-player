"""Machine lines as data, and the plant that builds them on the stone platform.

A line is a list of live recipe IDs from the last step to the first. A new line needs no new code.
"""
from collections import Counter
from contextlib import contextmanager
from math import ceil
import time

from planner import BOTH
from runner import Blocked, Halt

SIDES={"north":(0,0,-1),"south":(0,0,1),"west":(-1,0,0),"east":(1,0,0),"up":(0,1,0),"down":(0,-1,0)}
TIERS=("ulv","lv","mv","hv","ev","iv","luv","zpm","uv")
# These are built from many blocks. Everything else in a line is one machine block.
MULTIBLOCKS={"gtceu:"+n for n in ("electric_blast_furnace","vacuum_freezer","distillation_tower","large_chemical_reactor",
             "implosion_compressor","pyrolyse_oven","cracker","large_boiler","assembly_line")}
LINES={
    "aluminium":dict(product="gtceu:aluminium_ingot",steps=[
        "gtceu:electric_blast_furnace/blast_aluminium","gtceu:electrolyzer/bauxite_electrolysis"]),
    "titanium":dict(product="gtceu:titanium_ingot",steps=[
        "gtceu:vacuum_freezer/cool_hot_titanium_ingot","gtceu:electric_blast_furnace/titanium_from_tetrachloride",
        "gtceu:chemical_reactor/titanium_tetrachloride","gtceu:electrolyzer/bauxite_electrolysis",
        "gtceu:chemical_reactor/salt_from_magnesium_chloride","gtceu:electrolyzer/salt_water_electrolysis"]),
    "polybenzimidazole":dict(product="gtceu:polybenzimidazole",steps=[
        "gtceu:chemical_reactor/polybenzimidazole","gtceu:large_chemical_reactor/diphenyl_isophtalate",
        "gtceu:large_chemical_reactor/diaminobenzidine","gtceu:chemical_reactor/dichlorobenzidine",
        "gtceu:chemical_reactor/nitrochlorobenzene","gtceu:chemical_reactor/chlorobenzene",
        "gtceu:mixer/nitration_mixture","gtceu:chemical_reactor/nitric_acid_from_dioxide_2",
        "gtceu:chemical_reactor/nitrogen_dioxide_from_oxide","gtceu:chemical_reactor/nitric_oxide_from_ammonia",
        "gtceu:chemical_reactor/ammonia_from_elements"]),
}


def tier(eu):
    """Lowest voltage tier that runs a recipe of this many EU per tick."""
    return next(i for i in range(len(TIERS)) if eu<=8*4**i)


def flows(recipe,side):
    """What a recipe uses or makes for certain, by item or fluid ID. Molds and circuits are not used up."""
    total=Counter()
    for part in recipe[side]:
        if "chance" in part or part.get("empty"): continue
        ids=part.get("items") or part.get("fluids")
        if ids: total[ids[0]]+=part.get("count",1)
    return total


def design(graph,name,per_minute=1):
    """Machines, power and feedstock for a line at a rate. Byproducts used further down the line count."""
    if name not in LINES: raise ValueError(f"No line called {name}. Known lines are {', '.join(LINES)}")
    line=LINES[name]
    need,rows,fluids=Counter({line["product"]:per_minute}),[],set()
    for recipe_id in line["steps"]:
        recipe=graph.by_id.get(recipe_id)
        if not recipe: raise Blocked(f"This pack has no recipe {recipe_id}. Update the {name} line")
        made,used=flows(recipe,"out"),flows(recipe,"in")
        fluids.update(p["fluids"][0] for p in (*recipe["in"],*recipe["out"]) if p.get("fluids"))
        runs=max((need[k]/n for k,n in made.items() if need[k]>1e-9),default=0)
        if not runs: raise Blocked(f"{recipe_id} makes nothing that the {name} line still needs")
        for k,n in made.items(): need[k]-=n*runs
        for k,n in used.items(): need[k]+=n*runs
        eu=max((e.get("eu",0) for e in recipe.get("tickIn",[])),default=0)
        rows.append(dict(recipe=recipe_id,machine=recipe["type"],tier=TIERS[max(1,tier(eu))],eu=eu,runs=runs,
            count=ceil(runs*recipe["ticks"]/1200-1e-9),multiblock=recipe["type"] in MULTIBLOCKS,
            makes=[k for k in made],uses=[k for k in used]))
    rows.reverse()  # In the order that material moves through the line.
    for i,row in enumerate(rows):
        later=[r for r in rows[i+1:] if set(row["makes"])&set(r["uses"])]
        # A machine can push straight into its neighbour. Anything else needs a pipe or a carrier.
        row["feeds"]=[r["recipe"] for r in later]
        row["direct"]=bool(later) and i+1<len(rows) and later[0] is rows[i+1]
    return dict(name=name,product=line["product"],rate=per_minute,steps=rows,
        inputs={k:round(n,2) for k,n in need.items() if n>1e-6},left={k:round(-n,2) for k,n in need.items() if n<-1e-6},
        power=sum(r["eu"]*r["runs"]*graph.by_id[r["recipe"]]["ticks"]/1200 for r in rows),
        peak=max(r["eu"] for r in rows),fluids=fluids)


def obstacles(plan,volts,supply):
    """Why this bot cannot build the line yet. Empty when it can."""
    found=[]
    blocks=sorted({r["machine"].split(":")[1] for r in plan["steps"] if r["multiblock"]})
    if blocks: found.append("no builder yet for "+", ".join(blocks))
    if plan["peak"]>volts: found.append(f"needs {plan['peak']} EU/t machines, the plant runs {volts}")
    if plan["power"]>supply: found.append(f"needs {plan['power']:.0f} EU/t on average, the plant makes {supply:g}")
    if fluids:=sorted(k.split(":")[1] for k in plan["inputs"] if k in plan["fluids"]): found.append("no supply yet for "+", ".join(fluids))
    if any(r["feeds"] and not r["direct"] for r in plan["steps"]): found.append("needs pipes between machines that are not neighbours")
    return found


def describe(plan,volts,supply):
    print(f"{plan['name']} line for {plan['rate']:g} {plan['product']} per minute")
    for r in plan["steps"]:
        print(f"  {r['count']} x {r['tier']} {r['machine'].split(':')[1]:24} {r['eu']:6} EU/t  {r['recipe'].split('/')[-1]}"
              +(" -> next machine" if r["direct"] else ""))
    print(f"Average power {plan['power']:.0f} EU/t, highest voltage {TIERS[tier(plan['peak'])]}")
    print("Bring in per minute",plan["inputs"])
    if plan["left"]: print("Left over per minute",plan["left"])
    for reason in obstacles(plan,volts,supply): print("Not yet ·",reason)


# The plant. Positions are relative to the platform corner, with y 1 standing on its floor.

TURBINE,HP_BOILER="gtceu:lv_steam_turbine","gtceu:hp_steam_solid_boiler"
CABLE,CUTTER="gtceu:tin_single_cable","gtceu:iron_wire_cutter"
WIDE="gtceu:tin_double_cable"  # Carries two amperes. A single one burns behind two turbines.
TORCH="minecraft:torch"
BUCKET,FULL,WATER_ID="minecraft:bucket","minecraft:water_bucket","minecraft:water"
COALS=("minecraft:coal","minecraft:charcoal")
VOLTS,SUPPLY=32,22.5  # Three high pressure boilers give 15 mB of steam a tick each. A turbine turns 2 mB into 1 EU.
TRUST=120  # Seconds that a look at the boilers counts for.
COZY=600  # Degrees to hold while electric work is waiting.
LOAD=16  # Coal for a boiler at a time, 10 minutes of heat.
COOLING,PER_COAL=4140,80
COAL_LASTS=800  # Ticks.
RESERVE,WATER=4860,5000  # Cooling from 1000 degrees takes 4140 mB and every coal 80. A dry hot boiler explodes when it is refilled.
STEAM_TANKS=40000  # Of the 48000 mB that three boilers hold.
ENGINES=3  # Two generators give 64 EU a tick, as much as three times three boilers, and never have to heat up.
STEADY=38  # mB per tick that three hot boilers make for certain, of 45.
PAILS=4
SIZE,SLOTS=16,9
NETWORK=3  # Acceptor, controller and drive.
ROW=4
# The extractor stands right before the assembler and pushes molten metal into it.
MACHINES={"gtceu:bender":"gtceu:lv_bender","gtceu:macerator":"gtceu:lv_macerator","gtceu:wiremill":"gtceu:lv_wiremill",
          "gtceu:extractor":"gtceu:lv_extractor","gtceu:assembler":"gtceu:lv_assembler",
          "gtceu:centrifuge":"gtceu:lv_centrifuge",  # Glue for the hatches of the electric blast furnace.
          "gtceu:compressor":"gtceu:lv_compressor",  # Forty walks to the lawn in two hours went to the steam one.
          "gtceu:polarizer":"gtceu:lv_polarizer",
          "gtceu:chemical_bath":"gtceu:lv_chemical_bath",  # Paper from the logs of the farm. The next sugar cane is minutes away.
          "gtceu:lathe":"gtceu:lv_lathe"}
LATER={"gtceu:circuit_assembler":"gtceu:lv_circuit_assembler",  # Needs parts that LV cannot make at first.
       "gtceu:alloy_smelter":"gtceu:lv_alloy_smelter"}  # Until the end of LV most alloys come from dust in furnaces, which is faster.
FOR_MV={"gtceu:thermal_centrifuge":"gtceu:lv_thermal_centrifuge","gtceu:mixer":"gtceu:lv_mixer"}  # Gallium arsenide for diodes.
FEEDS={"gtceu:assembler":"gtceu:extractor"}
WRENCH="gtceu:iron_wrench"
CRATE,CONVEYOR="gtceu:bronze_crate","gtceu:lv_conveyor_module"
CRATED={"gtceu:alloy_smelter"}  # Machines for bulk. A crate on top feeds them through a conveyor, one below takes what they push out.
CRATE_LOAD=256  # Of one ingredient at a time.


def steam_for(recipe):
    """Steam in mB for one batch, with a tenth to spare. A turbine turns 2 mB into 1 EU."""
    eu=max((e.get("eu",0) for e in recipe.get("tickIn",[])),default=0)
    melt=recipe.get("melt",dict(eu=0,ticks=0,count=0))
    return 2.2*(eu*recipe["ticks"]+melt["eu"]*melt["ticks"]*melt["count"])


def shortfall(recipe,sets=1):
    """Steam that one batch takes out of the tanks while hot boilers, three to a set, keep refilling them."""
    melt=recipe.get("melt",dict(ticks=0,count=0))
    return max(0,steam_for(recipe)-STEADY*sets*(recipe["ticks"]+melt["ticks"]*melt["count"]))


def batches_on_steam(recipe,sets=1):
    """How many batches full tanks can carry."""
    return max(1,int(.9*STEAM_TANKS*sets//max(1,shortfall(recipe,sets))))


def part(x,z,block,front=None,stand=None):
    """A block and where to stand for it. Its front turns towards the player, so stand in front."""
    if front:
        dx,_,dz=SIDES[front]
        stand=(x+2*dx,z+2*dz)
    return dict(at=(x,1,z),block=block,front=front,stand=(stand[0],1,stand[1]))


def power_house():
    """A turbine facing the cable, with a boiler on each other side. Boilers push steam sideways, never out of the front."""
    return {"turbine":part(4,ROW,TURBINE,"east"),
            "boiler 1":part(3,ROW,HP_BOILER,"west"),
            "boiler 2":part(4,ROW-1,HP_BOILER,"north"),
            "boiler 3":part(4,ROW+1,HP_BOILER,"south")}


def second_house():
    """The same again on top of the first, worked from the same spots. Its turbine is turned with a wrench, because machines stand where one would have to look from."""
    up={n:dict(p,at=(p["at"][0],2,p["at"][2])) for n,p in power_house().items()}
    return {"upper turbine":dict(up.pop("turbine"),front=None,stand=(5,1,ROW-3)),**{"upper "+n:p for n,p in up.items()},
            "upper cable":dict(at=(5,2,ROW),block=WIDE,front=None,side="east",stand=(5,1,ROW+2),name="upper cable")}


def torches(size):
    """Corners and middle, clear of the machine row. Every part of the floor is lit, so no monsters appear."""
    far,mid=size-1,size//2
    return [part(x,z,TORCH,stand=(x,z+(1 if z<mid else -1))) for x,z in ((0,0),(far,0),(0,far),(far,far),(mid,mid+1))]


def slot(n,block,front="north"):
    """Machine number n beside the cable, and the cable blocks that reach it. A second row faces south on the other side of the cable."""
    if not 0<=n<2*SLOTS: raise Blocked("Both machine rows are full. Expand the platform first")
    x,back=6+n%SLOTS,n>=SLOTS
    z=ROW+(1 if back else -1)
    return ([part(i,ROW,CABLE,stand=(i,ROW+2)) for i in range(5,x+1)],part(x,z,block,"south" if back else front) if front else
            part(x,z,block,stand=(x,ROW+3 if back else ROW-3)))


def crated(n,block):
    """The same place with the machine one block up, between two crates. All of it is worked from the usual spot in front."""
    _,plan=slot(n,block)
    x,_,z=plan["at"]
    crate=dict(plan,block=CRATE,front=None)
    side="south" if z<ROW else "north"
    riser=dict(part(x,ROW,CABLE,stand=(x,ROW+2*SIDES[side][2])),at=(x,2,ROW),side=side,name=f"riser {x}")
    return dict(low=dict(crate,at=(x,1,z)),machine=dict(plan,at=(x,2,z)),riser=riser,top=dict(crate,at=(x,3,z)))


def place_for(count):
    """The next machine's place when this many stand. The second row starts with the three blocks of the ME network."""
    return count if count<SLOTS else count+NETWORK


def in_order(placed):
    """Machines to build next. The extractor pushes into the assembler, so nothing may come between them."""
    names=list(MACHINES)
    if "gtceu:extractor" in placed and "gtceu:assembler" not in placed: names.insert(0,names.pop(names.index("gtceu:assembler")))
    return names


class Plant:
    """Builds and runs the powered base. Everything it places is written down before and after."""
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        self.readings,self.waited={},0  # Last look at each boiler, and seconds spent waiting for steam.
        self.carry=PAILS  # Buckets for one walk to the water.
        self.heat={}  # Degrees of each boiler at the last look.
        self.looked={}  # And when that was.
        for kind in self.data.get("machines",{}): self.register(kind)
        if self.engines(): self.start_engines()

    @property
    def data(self): return self.route.data.get("plant",{})

    def save(self,**values): self.route.keep(plant={**self.data,**values})

    def spot(self,at):
        corner=self.route.data["platform"]["corner"]
        return [c+d for c,d in zip(corner,at)]

    def block_at(self,pos):
        return next((r["block"] for r in self.driver.state()["nearby"] if list(r["pos"])==list(pos)),None)

    def put(self,name,plan):
        """Place one block, or adopt it when an interruption came between placing and saving."""
        pos,feet=self.spot(plan["at"]),self.spot(plan["stand"])
        if name in self.data.get("placed",{}): return pos
        self.driver.walk(feet,recover=True)
        there=self.block_at(pos)
        if there and there!=plan["block"]: raise Halt(f"{there} stands where {plan['block']} belongs at {pos}")
        if not there:
            self.factory.ensure(plan["block"])
            self.driver.walk(feet,recover=True)
            self.save(placing=name)
            self.driver.do("place",item=plan["block"],**dict(zip("xyz",pos)),**(dict(side=plan["side"]) if "side" in plan else {}))
        if plan["front"]:
            front=self.driver.port("inspect",pos,"up").get("getFrontFacing")
            if front!=plan["front"]: raise Halt(f"{plan['block']} at {pos} faces {front} instead of {plan['front']}")
        self.save(placed={**self.data.get("placed",{}),name:pos})
        return pos

    def stockpile(self,parts,extra=()):
        """Make everything that is still to be placed as one plan. One by one, each cable and circuit is a separate errand."""
        for name,p in parts:  # Stopped between placing and saving. From the base this block is out of sight.
            if name==self.data.get("placing") and name not in self.data.get("placed",{}): self.driver.walk(self.spot(p["stand"]),recover=True)
        goals=Counter(p["block"] for name,p in parts if name not in self.data.get("placed",{}) and not self.block_at(self.spot(p["at"])))
        goals.update(extra)
        if goals and self.factory.unpack: self.factory.batch(goals)

    def link(self,cable,side):
        """Open a cable towards a neighbour. This pack leaves new cables closed."""
        name=f"{cable.get('name',cable['at'][0])} {side}"
        if name in self.data.get("links",[]): return
        if not self.factory.stock()[CUTTER]: self.factory.ensure(CUTTER)
        self.driver.walk(self.spot(cable["stand"]),recover=True)
        self.driver.port("connect",self.spot(cable["at"]),side)
        self.save(links=[*self.data.get("links",[]),name])

    def wire(self,cables):
        for i,cable in enumerate(cables):
            self.put(f"cable {cable['at'][0]}",cable)
            self.link(cable,"west")

    def light(self,size):
        lamps=[(f"torch {i}",p) for i,p in enumerate(torches(size)) if f"torch {i}" not in self.data.get("placed",{})]
        if lamps: self.factory.ensure(TORCH,len(lamps))
        for name,lamp in lamps: self.put(name,lamp)

    # Power

    def powered(self): return bool(self.data.get("power"))

    def build_power(self):
        self.stockpile([*power_house().items(),("cable 5",slot(0,CABLE)[0][0])])
        for name,plan in power_house().items(): self.put(name,plan)
        self.wire(slot(0,CABLE)[0][:1])
        self.save(power=True)

    def engines(self): return bool(self.data.get("engines"))

    def start_engines(self):
        """The row runs on naphtha now. No boiler is looked after any more."""
        if not self.engines(): self.save(engines=True)
        for kept in (self.readings,self.heat,self.looked): kept.clear()
        self.factory.both=BOTH*ENGINES

    def boilers(self):
        if self.engines(): return []
        rows={**power_house(),**(second_house() if self.data.get("second") else {})}
        return [p for n,p in rows.items() if "boiler" in n]

    def sets(self):
        """How many times three hot boilers there are. New ones need ten minutes before they carry anything."""
        if self.engines(): return ENGINES
        return max(1,sum(h>=COZY for h in self.heat.values())//3)

    def beside(self,plan):
        """Where to stand for a cable. A machine of the second row hides the floor behind it, so look past it at an angle."""
        x,y,z=plan["at"]
        behind={m["at"][0] for m in self.data.get("machines",{}).values() if m["at"][2]==ROW+1}
        if z!=ROW or y>1 or x not in behind: return plan["stand"]
        free=[d for d in (-1,1) if not {x+d,x+2*d}&behind]  # The view crosses both of these.
        if not free: raise Blocked("Machines on both sides hide a cable")
        return (x+3*free[0],1,ROW+2)

    def still_missing(self):
        """What the second turbine takes, for the forecast."""
        rows=[n for n in self.cables() if n not in self.data.get("wide",[])]
        return Counter([WIDE]*len(rows)+[p["block"] for n,p in second_house().items() if n not in self.data.get("placed",{})])

    def cables(self):
        """Every cable of the machine row with the sides it is open to."""
        links=self.data.get("links",[])
        rows={f"cable {c['at'][0]}":(c,[l.split()[-1] for l in links if l.startswith(f"{c['at'][0]} ")])
              for c in slot(SLOTS-1,CABLE)[0] if f"cable {c['at'][0]}" in self.data.get("placed",{})}
        for row in self.data.get("machines",{}).values():
            if "crate" not in row: continue
            x,_,z=row["at"]
            riser=crated(x-6+(SLOTS if z>ROW else 0),row["block"])["riser"]
            rows[riser["name"]]=riser,["down","north" if z<ROW else "south"]
        return rows

    def build_second(self):
        """Another turbine with three boilers, so that bender, wiremill and extractor run at the same time.

        All cables get twice as thick before the second turbine is joined to them. Every step may be repeated after an interruption."""
        self.need_power()
        house=second_house()
        self.stockpile(house.items(),{WIDE:sum(n not in self.data.get("wide",[]) for n in self.cables())})
        for tool in (CUTTER,WRENCH):
            if not self.factory.stock()[tool]: self.factory.ensure(tool)
        self.factory.collect_left(lambda job: True)  # Without power for a minute, a machine would lose its progress.
        joint=house.pop("upper cable")
        for name,plan in house.items():
            self.put(name,plan)
            if plan["block"]==TURBINE and not self.data.get("turned"):
                self.driver.walk(self.spot(plan["stand"]),recover=True)
                self.driver.port("face",self.spot(plan["at"]),"east")
                self.save(turned=True)
        for name,(plan,sides) in self.cables().items():
            if name in self.data.get("wide",[]): continue
            pos=self.spot(plan["at"])
            self.driver.walk(self.spot(self.beside(plan)),recover=True)
            there=self.block_at(pos)
            if there==CABLE: self.driver.port("unbuild",pos,item=CABLE)
            if there!=WIDE: self.driver.do("place",item=WIDE,**dict(zip("xyz",pos)),**(dict(side=plan["side"]) if "side" in plan else {}))
            for side in sides: self.driver.port("connect",pos,side)
            self.save(wide=[*self.data.get("wide",[]),name])
        self.put("upper cable",joint)
        for side in ("west","down"): self.link(joint,side)
        self.save(second=True)

    def look(self,boiler):
        self.driver.walk(self.spot(boiler["stand"]),recover=True)
        view=self.driver.port("inspect",self.spot(boiler["at"]),"up")
        if view["block"]!=HP_BOILER: raise Halt("Boiler missing at "+str(self.spot(boiler["at"])))
        water=sum(t["amount"] for t in view["tanks"] if t["fluid"]=="minecraft:water")
        fuel=sum(i["count"] for i in view["items"] if i["item"] in COALS)
        if boiler in self.boilers():  # Those of the oven do not feed the turbine.
            self.readings[boiler["at"]]=(view.get("steam",0),fuel,water)
            self.heat[boiler["at"]]=int(view.get("getCurrentTemperature",9999))
            self.looked[boiler["at"]]=time.monotonic()
            self.factory.both=BOTH*self.sets()
        return water,fuel,int(view.get("getCurrentTemperature",9999)),view.get("steam",0),view.get("getStatus")=="WORKING"

    @contextmanager
    def off_grid(self):
        """Hide the powered machines. What the boilers need must not wait for a machine that waits for the boilers."""
        stations=self.factory.stations
        hidden={k:s for k,s in stations.items() if s.get("electric")}
        for k in hidden: del stations[k]
        before=self.factory.hidden
        self.factory.hidden={**before,**hidden}
        try: yield
        finally:
            stations.update(hidden)
            self.factory.hidden=before

    def pails(self):
        """Fill all buckets at the nearest shore. Those in the chests come first, a new one is made by hand."""
        for item in (FULL,BUCKET):
            stock=self.factory.stock()
            short=self.carry-stock[FULL]-stock[BUCKET]
            if short>0 and self.factory.restock: self.factory.restock(item,stock[item]+short)
        stock=self.factory.stock()
        if stock[FULL]+stock[BUCKET]<self.carry:
            with self.off_grid(): self.factory.ensure(BUCKET,self.carry-stock[FULL])
        self.route.go_home()
        self.driver.draw(self.factory.stock()[BUCKET])

    def wash(self,station,amount):
        """Water by the bucket for a machine that uses some."""
        if self.route.liquids: self.route.liquids.clear(station,keep=WATER_ID)
        for _ in range(60):
            self.driver.walk(station["stand"],recover=True)
            if sum(t["amount"] for t in self.driver.port("inspect",station["pos"],"up")["tanks"] if t["fluid"]==WATER_ID)>=amount: return
            if not self.factory.stock()[FULL]:
                self.pails()
                continue
            self.driver.port("fill",station["pos"],"up",item=FULL)
        raise Blocked(f"Could not bring {amount} mB of water")

    def tend(self,boiler,coal=0):
        """Water before fire, always. Returns the steam in the tank. With a number, that much coal goes in, and water for all of it."""
        low=max(RESERVE,COOLING+PER_COAL*coal)
        top=max(WATER,low)
        water,fuel,heat,steam,burning=self.look(boiler)
        while water<low or water<top and self.factory.stock()[FULL]:
            if not self.factory.stock()[FULL]: self.pails()
            water,fuel,heat,steam,burning=self.look(boiler)
            if not water and heat>=90: raise Blocked("A boiler is dry and hot. Water would make it explode. Wait until it cools down")
            if water<top: self.driver.port("fill",self.spot(boiler["at"]),"up",item=FULL)
            water,fuel,heat,steam,burning=self.look(boiler)
        # The fire never goes out. With full tanks it only has to stay warm, because steam that finds no room is lost.
        want=coal or (LOAD if steam<15000 else 4)
        if fuel<want if coal else fuel<want/2 and (steam<15000 or heat<COZY):
            stock=self.factory.stock()
            kind=next((f for f in COALS if stock[f]),None)
            if not kind:
                with self.off_grid(): self.route.coal(3*want)
                return self.tend(boiler,coal)
            self.driver.port("insert",self.spot(boiler["at"]),"up",item=kind,count=min(want-fuel,stock[kind]))
        return steam

    def keep_warm(self):
        """Heating a cold boiler takes 10 minutes. While electric work is waiting, none of them may go out."""
        for b in self.boilers(): self.tend(b)

    def fits(self,recipe):
        """Batches for one load. While the boilers heat up, what the steam in them carries is better than waiting for full tanks."""
        if self.engines(): return 64
        full=batches_on_steam(recipe,self.sets())
        if not self.heat or not self.cold(): return full
        now=int(.9*sum(r[0] for r in self.readings.values())//max(1,steam_for(recipe)))
        return min(full,max(4,now))

    def cold(self):
        """By the last look at each boiler. Three hot ones are enough to work with."""
        if self.engines(): return False
        hottest=sorted(self.heat.values())[-3:]
        return not hottest or hottest[0]<COZY

    def raise_power(self,recipe,batches):
        """Collect the steam that a load uses beyond what the boilers make meanwhile. A machine that runs dry loses its progress."""
        if self.engines(): return self.route.oil.row()
        n=self.sets()
        need=min(STEAM_TANKS*n,ceil(max(min(4,batches)*steam_for(recipe),batches*shortfall(recipe,n))))
        coal=ceil(recipe["ticks"]*batches/COAL_LASTS)+1
        if coal<=LOAD//2: coal=0  # What is always in there is enough.
        if self.enough(need,coal): return self.spend(recipe,batches)
        deadline=time.monotonic()+2400
        asked=time.monotonic()
        while (have:=sum(self.tend(b,coal) for b in self.boilers()))<need:
            coal=0  # They have it all now. One piece at a time is not worth a walk.
            self.waited+=max(0,time.monotonic()-asked)
            asked=time.monotonic()
            if time.monotonic()>deadline: raise Blocked(f"Only {have} of {need} mB steam after 40 minutes")
            if self.driver.meanwhile:
                began=time.monotonic()
                worked=self.route.meanwhile(60,"steam")
                deadline+=time.monotonic()-began
                if worked: continue
            for _ in range(8):
                time.sleep(2)
                self.driver.state()
        self.spend(recipe,batches)

    def enough(self,need,coal=0):
        """Is there steam for this load by the last look? Not counting what the boilers have made since."""
        spots=[b["at"] for b in self.boilers()]
        if any(time.monotonic()-self.looked.get(at,-TRUST)>=TRUST or self.heat[at]<COZY for at in spots): return False
        return all(fuel>=max(3,coal) and water>=RESERVE for _,fuel,water in (self.readings[at] for at in spots)) and sum(self.readings[at][0] for at in spots)>=need

    def spend(self,recipe,batches):
        """Take the steam of a load off the last readings, a third from each boiler."""
        for at in self.looked:
            steam,fuel,water=self.readings[at]
            self.readings[at]=(max(0,steam-steam_for(recipe)*batches/len(self.looked)),fuel,water)

    # Machines

    def register(self,kind):
        row=self.data["machines"][kind]
        self.factory.stations[kind]=dict(block=row["block"],pos=self.spot(row["at"]),stand=self.spot(row["stand"]),own=True,
                                         mixed=True,batch=64,electric=True,volts=VOLTS,molds=True)
        self.factory.prepare[kind],self.factory.fits,self.factory.cold=self.raise_power,self.fits,self.cold
        if "crate" in row: self.factory.stations[kind].update(crate=self.spot(row["crate"]),out=self.spot(row["low"]),batch=CRATE_LOAD)
        if FEEDS.get(kind) in self.data.get("pushes",[]):
            self.factory.stations[kind]["feeder"]=self.factory.stations[FEEDS[kind]]

    def ready(self,kind):
        return kind in self.data.get("machines",{}) and (kind not in FEEDS or FEEDS[kind] in self.data.get("pushes",[]))

    def add_machine(self,kind,block):
        """Put a powered machine in the next free place of the row and let the planner use it."""
        self.need_power()
        if kind in self.data.get("machines",{}): return self.join(kind)  # Placed, but stopped before the last step.
        n=place_for(len(self.data.get("machines",{})))
        cables,plan=slot(n,block)
        if kind in CRATED and "covers" in self.driver.features: return self.add_crated(kind,block,n,cables)
        self.stockpile([(f"cable {c['at'][0]}",c) for c in cables]+[(block,plan)])
        self.wire(cables)
        self.put(block,plan)
        self.link(cables[-1],"south" if n>=SLOTS else "north")
        self.save(machines={**self.data.get("machines",{}),kind:dict(block=block,at=plan["at"],stand=plan["stand"])})
        self.register(kind)
        if kind in FEEDS: self.join(kind)

    def add_crated(self,kind,block,n,cables):
        """A machine between two crates, for loads that run for minutes. Every step may be repeated after an interruption."""
        plan=crated(n,block)
        names=dict(low=f"{kind} crate below",machine=block,riser=plan["riser"]["name"],top=f"{kind} crate above")
        x=plan["machine"]["at"][0]
        covered=kind in self.data.get("covers",[])
        self.stockpile([(f"cable {c['at'][0]}",c) for c in cables]+[(names[k],p) for k,p in plan.items()],{} if covered else {CONVEYOR:1})
        self.wire(cables)
        for k,p in plan.items(): self.put(names[k],p)
        self.link(dict(cables[-1],name=f"{x} up"),"up")
        self.link(plan["riser"],"north" if n<SLOTS else "south")
        if not covered:
            self.factory.ensure(CONVEYOR)
            if not self.factory.stock()[WRENCH]: self.factory.ensure(WRENCH)
            self.driver.walk(self.spot(plan["machine"]["stand"]),recover=True)
            self.driver.port("output_items",self.spot(plan["machine"]["at"]),"down")
            mode=self.driver.port("cover",self.spot(plan["top"]["at"]),"down",item=CONVEYOR)["mode"]
            if mode!="OUT": raise Halt(f"The conveyor above the {block} is set to {mode}")
            self.save(covers=[*self.data.get("covers",[]),kind])
        self.save(machines={**self.data.get("machines",{}),kind:dict(block=block,at=plan["machine"]["at"],stand=plan["machine"]["stand"],
                                                                     crate=plan["top"]["at"],low=plan["low"]["at"])})
        self.register(kind)

    def join(self,kind):
        """Turn the liquid output of the machine before this one towards it."""
        feeder=FEEDS[kind]
        rows=self.data["machines"]
        if rows[feeder]["at"][0]!=rows[kind]["at"][0]-1: raise Blocked(f"The {feeder} does not stand next to the {kind}")
        if not self.factory.stock()[WRENCH]: self.factory.ensure(WRENCH)
        self.driver.walk(self.spot(rows[feeder]["stand"]),recover=True)
        self.driver.port("output_fluids",self.spot(rows[feeder]["at"]),"east")
        self.save(pushes=[*self.data.get("pushes",[]),feeder])
        self.register(kind)

    def need_power(self):
        if not self.powered(): raise Blocked("Build the power house first")

    # AE2

    def network(self,cells=1):
        """A small ME network at the end of the row. AE2 blocks join by touching. The cable feeds the acceptor with FE."""
        self.need_power()
        n=SLOTS  # The second row starts with it. Its cable is there once the first row has three machines.
        cables,acceptor=slot(n,"ae2:energy_acceptor",front=None)
        self.wire(cables)
        self.put("acceptor",acceptor)
        self.link(cables[-1],"south")
        controller=self.put("controller",slot(n+1,"ae2:controller",front=None)[1])
        drive=self.put("drive",slot(n+2,"ae2:drive",front=None)[1])
        cell="ae2:item_storage_cell_1k"
        held=sum(i["count"] for i in self.driver.port("inspect",drive,"up")["items"] if i["item"]==cell)
        if held<cells:
            self.factory.ensure(cell,cells-held)
            self.driver.walk(self.spot(slot(n+2,cell,front=None)[1]["stand"]),recover=True)
            self.driver.transfer("insert",drive,"up",cell,cells-held)
        for _ in range(30):
            info=self.driver.port("ae_info",controller,"up",item="minecraft:cobblestone")
            if info["active"] and info["powered"]: break
            for boiler in self.boilers(): self.tend(boiler)
            self.driver.walk(self.spot(slot(n+1,cell,front=None)[1]["stand"]),recover=True)
            time.sleep(2)
        else: raise Blocked("The ME network has no power. Check the acceptor and its cable")
        self.save(network=dict(controller=controller,drive=drive,cells=cells))
        self.measure()

    def measure(self):
        """Used and free storage, item types and channels of the ME network."""
        net=self.data["network"]
        self.driver.walk([net["controller"][0],net["controller"][1],net["controller"][2]+2],recover=True)
        info=self.driver.port("ae_info",net["controller"],"up",item="minecraft:cobblestone")
        self.route.keep(me={k:(info[v],u) for k,v,u in (("bytes used","usedBytes","bytes"),("bytes total","totalBytes","bytes"),("types used","usedTypes",""),
            ("types total","totalTypes",""),("channels used","channels",""),("channels total","maxChannels",""),("energy stored","storedAE","AE")) if v in info})

    def storage_left(self):
        """Share of the ME storage that is free, by bytes or by types, whichever is scarcer. None without a network."""
        me=self.route.data.get("me") or {}
        shares=[1-me[f"{k} used"][0]/me[f"{k} total"][0] for k in ("bytes","types") if me.get(f"{k} total",(0,))[0]]
        return min(shares) if shares else None

    def more_storage(self):
        """One more cell for the drive, which has room for ten."""
        net=self.data["network"]
        if net.get("cells",1)>=10: raise Blocked("The drive is full. It needs a second one")
        cell="ae2:item_storage_cell_1k"
        self.factory.batch({cell:1})
        self.driver.walk([net["drive"][0],net["drive"][1],net["drive"][2]+2],recover=True)
        self.driver.transfer("insert",net["drive"],"up",cell,1)
        self.save(network=dict(net,cells=net.get("cells",1)+1))
        self.measure()
