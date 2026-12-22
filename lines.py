"""Machine lines as data, and the plant that builds them on the stone platform.

A line is a list of live recipe IDs from the last step to the first. A new line needs no new code.
"""
from collections import Counter
from contextlib import contextmanager
from math import ceil
import time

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
TORCH="minecraft:torch"
BUCKET,FULL="minecraft:bucket","minecraft:water_bucket"
COALS=("minecraft:coal","minecraft:charcoal")
VOLTS,SUPPLY=32,22.5  # Three high pressure boilers give 15 mB of steam a tick each. A turbine turns 2 mB into 1 EU.
RESERVE,WATER=4600,5000  # Cooling from 1000 degrees takes 4140 mB. A dry hot boiler explodes when it is refilled.
STEAM_TANKS=30000
PAILS=4
SIZE,SLOTS=16,9
ROW=4
# The extractor stands right before the assembler and pushes molten metal into it.
MACHINES={"gtceu:bender":"gtceu:lv_bender","gtceu:macerator":"gtceu:lv_macerator","gtceu:wiremill":"gtceu:lv_wiremill",
          "gtceu:extractor":"gtceu:lv_extractor","gtceu:assembler":"gtceu:lv_assembler"}
FEEDS={"gtceu:assembler":"gtceu:extractor"}
WRENCH="gtceu:iron_wrench"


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


def torches(size):
    """Corners and middle, clear of the machine row. Every part of the floor is lit, so no monsters appear."""
    far,mid=size-1,size//2
    return [part(x,z,TORCH,stand=(x,z+(1 if z<mid else -1))) for x,z in ((0,0),(far,0),(0,far),(far,far),(mid,mid+1))]


def slot(n,block,front="north"):
    """Machine number n beside the cable, and the cable blocks that reach it."""
    if not 0<=n<SLOTS: raise Blocked("The machine row is full. Expand the platform first")
    x=6+n
    return ([part(i,ROW,CABLE,stand=(i,ROW+2)) for i in range(5,x+1)],part(x,ROW-1,block,front) if front else
            part(x,ROW-1,block,stand=(x,ROW-3)))


class Plant:
    """Builds and runs the powered base. Everything it places is written down before and after."""
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        for kind in self.data.get("machines",{}): self.register(kind)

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
            self.driver.do("place",item=plan["block"],**dict(zip("xyz",pos)))
        if plan["front"]:
            front=self.driver.port("inspect",pos,"up").get("getFrontFacing")
            if front!=plan["front"]: raise Halt(f"{plan['block']} at {pos} faces {front} instead of {plan['front']}")
        self.save(placed={**self.data.get("placed",{}),name:pos})
        return pos

    def stockpile(self,parts):
        """Make everything that is still to be placed as one plan. One by one, each cable and circuit is a separate errand."""
        for name,p in parts:  # Stopped between placing and saving. From the base this block is out of sight.
            if name==self.data.get("placing") and name not in self.data.get("placed",{}): self.driver.walk(self.spot(p["stand"]),recover=True)
        goals=Counter(p["block"] for name,p in parts if name not in self.data.get("placed",{}) and not self.block_at(self.spot(p["at"])))
        if goals and self.factory.unpack: self.factory.batch(goals)

    def link(self,cable,side):
        """Open a cable towards a neighbour. This pack leaves new cables closed."""
        name=f"{cable['at'][0]} {side}"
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

    def boilers(self): return [p for n,p in power_house().items() if n.startswith("boiler")]

    def look(self,boiler):
        self.driver.walk(self.spot(boiler["stand"]),recover=True)
        view=self.driver.port("inspect",self.spot(boiler["at"]),"up")
        if view["block"]!=HP_BOILER: raise Halt("Boiler missing at "+str(self.spot(boiler["at"])))
        water=sum(t["amount"] for t in view["tanks"] if t["fluid"]=="minecraft:water")
        fuel=sum(i["count"] for i in view["items"] if i["item"] in COALS)
        return water,fuel,int(view.get("getCurrentTemperature",9999)),view.get("steam",0),view.get("getStatus")=="WORKING"

    @contextmanager
    def off_grid(self):
        """Hide the powered machines. What the boilers need must not wait for a machine that waits for the boilers."""
        stations=self.factory.stations
        hidden={k:s for k,s in stations.items() if s.get("electric")}
        for k in hidden: del stations[k]
        try: yield
        finally: stations.update(hidden)

    def pails(self):
        """Fill all buckets at the nearest shore. Those in the chests come first, a new one is made by hand."""
        for item in (FULL,BUCKET):
            stock=self.factory.stock()
            short=PAILS-stock[FULL]-stock[BUCKET]
            if short>0 and self.factory.restock: self.factory.restock(item,stock[item]+short)
        stock=self.factory.stock()
        if stock[FULL]+stock[BUCKET]<PAILS:
            with self.off_grid(): self.factory.ensure(BUCKET,PAILS-stock[FULL])
        self.route.go_home()
        shore=self.driver.do("survey").get("water")
        if not shore: raise Blocked("No open water within 64 blocks of the base")
        self.driver.walk(shore,recover=True)
        for _ in range(self.factory.stock()[BUCKET]): self.driver.do("bucket")

    def tend(self,boiler):
        """Water before fire, always. Returns the steam in the tank."""
        water,fuel,heat,steam,burning=self.look(boiler)
        while water<RESERVE or water<WATER and self.factory.stock()[FULL]:
            if not self.factory.stock()[FULL]: self.pails()
            water,fuel,heat,steam,burning=self.look(boiler)
            if not water and heat>=90: raise Blocked("A boiler is dry and hot. Water would make it explode. Wait until it cools down")
            if water<WATER: self.driver.port("fill",self.spot(boiler["at"]),"up",item=FULL)
            water,fuel,heat,steam,burning=self.look(boiler)
        if fuel<1 and steam<15000:
            stock=self.factory.stock()
            coal=next((f for f in COALS if stock[f]),None)
            if not coal:
                with self.off_grid(): self.route.coal(12)
                return self.tend(boiler)
            self.driver.port("insert",self.spot(boiler["at"]),"up",item=coal,count=min(2,stock[coal]))
        return steam

    def raise_power(self,recipe,batches):
        """Collect enough steam for the whole load before it starts. A machine that runs dry loses its progress."""
        eu=max((e.get("eu",0) for e in recipe.get("tickIn",[])),default=0)
        melt=recipe.get("melt",dict(eu=0,ticks=0,count=0))
        need=min(STEAM_TANKS,ceil(2.2*(eu*recipe["ticks"]+melt["eu"]*melt["ticks"]*melt["count"])*batches))
        deadline=time.monotonic()+2400
        while (have:=sum(self.tend(b) for b in self.boilers()))<need:
            if time.monotonic()>deadline: raise Blocked(f"Only {have} of {need} mB steam after 40 minutes")
            if self.driver.meanwhile:
                began=time.monotonic()
                worked=self.route.meanwhile(60,"steam")
                deadline+=time.monotonic()-began
                if worked: continue
            for _ in range(8):
                time.sleep(2)
                self.driver.state()

    # Machines

    def register(self,kind):
        row=self.data["machines"][kind]
        self.factory.stations[kind]=dict(block=row["block"],pos=self.spot(row["at"]),stand=self.spot(row["stand"]),own=True,
                                         mixed=True,batch=8,electric=True,volts=VOLTS)
        self.factory.prepare[kind]=self.raise_power
        if FEEDS.get(kind) in self.data.get("pushes",[]):
            self.factory.stations[kind]["feeder"]=self.factory.stations[FEEDS[kind]]

    def ready(self,kind):
        return kind in self.data.get("machines",{}) and (kind not in FEEDS or FEEDS[kind] in self.data.get("pushes",[]))

    def add_machine(self,kind,block):
        """Put a powered machine in the next free place of the row and let the planner use it."""
        self.need_power()
        if kind in self.data.get("machines",{}): return self.join(kind)  # Placed, but stopped before the last step.
        n=len(self.data.get("machines",{}))
        cables,plan=slot(n,block)
        self.stockpile([(f"cable {c['at'][0]}",c) for c in cables]+[(block,plan)])
        self.wire(cables)
        self.put(block,plan)
        self.link(cables[-1],"north")
        self.save(machines={**self.data.get("machines",{}),kind:dict(block=block,at=plan["at"],stand=plan["stand"])})
        self.register(kind)
        if kind in FEEDS: self.join(kind)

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
        n=max(len(self.data.get("machines",{})),SLOTS-3)
        cables,acceptor=slot(n,"ae2:energy_acceptor",front=None)
        self.wire(cables)
        self.put("acceptor",acceptor)
        self.link(cables[-1],"north")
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
        self.save(network=dict(controller=controller,drive=drive))
