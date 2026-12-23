"""The line of the electric blast furnace, on a strip north of the platform, with its own boiler, turbines and pump.

It is a line of its own because every block of cable costs voltage. The machine row and its turbine stay as they are.

Every structure is a list of steps, so a stop can go on where it was. Positions are relative to the platform corner,
with y 1 standing on the floor. The turbines stand against the cables of the furnace, so hardly any power is lost.
"""
from collections import Counter
from math import ceil
import time

import lines
from runner import Blocked, Halt

YARD=((0,0,-9),(0,0,-16))  # Two squares that overlap a little, 9 wide and 16 long.
WIDE=9
DECK,PUMP,PUMP_HATCH,FRAME="gtceu:pump_deck","gtceu:primitive_pump","gtceu:pump_hatch","gtceu:treated_wood_frame"
WATER_PIPE,STEAM_PIPE,CABLE="gtceu:wood_normal_fluid_pipe","gtceu:bronze_normal_fluid_pipe","gtceu:tin_double_cable"
FIREBOX,BRONZE,CORE,BOILER="gtceu:bronze_firebox_casing","gtceu:steam_machine_casing","gtceu:bronze_pipe_casing","gtceu:bronze_large_boiler"
FLUID_IN,FLUID_OUT="gtceu:lv_input_hatch","gtceu:lv_output_hatch"
BUS_IN,BUS_OUT="gtceu:lv_input_bus","gtceu:lv_output_bus"
MUFFLER,UPKEEP,ENERGY="gtceu:lv_muffler_hatch","gtceu:maintenance_hatch","gtceu:lv_energy_input_hatch"
STEAM_HATCH,STEAM_IN,STEAM_OUT="gtceu:steam_input_hatch","gtceu:steam_input_bus","gtceu:steam_output_bus"
GRINDER,OVEN="gtceu:steam_grinder","gtceu:steam_oven"
MACERATOR="gtceu:macerator"
PARALLEL,SLOWER=8,1.5  # A steam multiblock does eight at once and takes half as long again.
BULK=16  # Below this the electric macerator is just as quick.
CASING,COIL,EBF="gtceu:heatproof_machine_casing","gtceu:cupronickel_coil_block","gtceu:electric_blast_furnace"
TOOLS=["gtceu:iron_wrench","gtceu:iron_screwdriver","gtceu:rubber_mallet","gtceu:iron_hammer","gtceu:iron_wire_cutter","gtceu:iron_crowbar"]
BURN=400  # Ticks that one coal lasts in the large boiler.
HOT=400  # Degrees at which it makes enough steam for four turbines.
POWER=128  # EU per tick from four turbines.
COAL="minecraft:coal"


def place(at,item,feet,side="up",front=None):
    steps=[dict(do="place",at=at,item=item,feet=feet,side=side)]
    if front: steps.append(dict(do="face",at=at,feet=feet,side=front))
    return steps
def link(at,side,feet,do="connect"): return [dict(do=do,at=at,side=side,feet=feet)]


def block(x,z,cells):
    """A 3 by 3 structure seen from the south, back row first. Cells are {(column, height, row): (item, front)}, row 3 at the back."""
    steps=[]
    for row in (3,2,1):
        feet=(x+1,1,z+3 if row>1 else z+4)
        for column in (0,2,1):
            for y in range(4):
                if (column,y,row) not in cells: continue
                item,front=cells[column,y,row]
                hangs=y and (column,y-1,row) not in cells
                steps+=place((x+column,1+y,z+3-row),item,feet,"south" if hangs else "up",front)
    return steps


def pump():
    """The controller looks north. A pipe leaves the hatch upwards, crosses the deck and comes down behind it."""
    steps=[]
    def column(x,z,items,feet,front=None):
        out=[]
        for y,item in enumerate(items): out+=place((x,1+y,z),item,feet,front=front if item in (PUMP,PUMP_HATCH) else None)
        return out
    north=lambda x: (x,1,-15)
    steps+=column(3,-13,[DECK,FRAME,FRAME],north(3))+column(2,-13,[DECK],north(2))
    steps+=column(1,-13,[PUMP_HATCH],north(1),"up")+column(0,-13,[DECK,FRAME,FRAME],north(0))
    steps+=place((1,2,-13),WATER_PIPE,north(1))+link((1,2,-13),"down",north(1))
    steps+=place((2,2,-13),WATER_PIPE,north(2))+link((2,2,-13),"west",north(2))
    steps+=place((2,3,-13),FRAME,north(2),"west")+place((1,3,-13),FRAME,north(1),"west")
    south=lambda x: (x,1,-10)
    for x in (3,2,0): steps+=column(x,-12,[DECK],south(x))
    steps+=column(1,-12,[DECK,FRAME,FRAME],south(1))
    steps+=place((2,2,-12),WATER_PIPE,south(2))+link((2,2,-12),"north",south(2))
    edge=lambda x: (x,1,-16)
    for x in (2,0): steps+=column(x,-14,[DECK],edge(x))
    steps+=column(1,-14,[DECK,FRAME,FRAME],edge(1))+column(3,-14,[PUMP],edge(3),"north")
    side=(4,1,-11)
    steps+=place((2,1,-11),WATER_PIPE,side)+place((2,2,-11),WATER_PIPE,side)
    steps+=link((2,2,-11),"north",side)+link((2,2,-11),"down",side)
    return steps+[dict(do="formed",at=(3,1,-14),item=PUMP,feet=edge(3))]


def boiler():
    """Water comes in at the back, coal at the front, steam leaves to the east at the height of the turbine tops."""
    cells={}
    for column in range(3):
        for row in (1,2,3):
            cells[column,0,row]=(FIREBOX,None)
            for y in (1,2,3): cells[column,y,row]=(CORE if (column,row)==(1,2) and y<3 else BRONZE,None)
    cells.update({(1,0,3):(FLUID_IN,"north"),(0,0,2):(MUFFLER,"west"),(2,1,2):(FLUID_OUT,"east"),
                  (0,0,1):(BUS_IN,"south"),(2,0,1):(UPKEEP,"south"),(1,1,1):(BOILER,"south")})
    side=(4,1,-10)
    water=place((2,1,-10),WATER_PIPE,side)+link((2,1,-10),"north",side)+link((2,1,-10),"south",side)
    # One way only. What is in the boiler's hatch must never run back into the main.
    water+=link((2,1,-10),"south",side,"shutter")
    return block(1,-9,cells)+water+[dict(do="maintain",at=(3,1,-7),feet=(3,1,-5)),
                                    dict(do="formed",at=(2,2,-7),item=BOILER,feet=(2,1,-5))]


def turbines():
    steps=[]
    for x in range(4,8):
        feet=(x,1,-6)
        steps+=place((x,1,-8),lines.TURBINE,feet,front="south")
        steps+=place((x,2,-8),STEAM_PIPE,feet)+link((x,2,-8),"down",feet)+link((x,2,-8),"west",feet)
    for x in range(4,8):
        feet=(x,1,-5)
        steps+=place((x,1,-7),CABLE,feet)+link((x,1,-7),"north",feet)
        if x in (5,7): steps+=link((x,1,-7),"west",feet)
    return steps


def furnace():
    """Two energy hatches at the back, each right behind the cable of two turbines."""
    cells={}
    for column in range(3):
        for row in (1,2,3):
            for y in (0,3): cells[column,y,row]=(CASING,None)
            if (column,row)!=(1,2):
                for y in (1,2): cells[column,y,row]=(COIL,None)
    cells.update({(1,3,2):(MUFFLER,"up"),(0,0,2):(UPKEEP,"west"),(0,0,1):(BUS_IN,"south"),
                  (1,0,1):(EBF,"south"),(2,0,1):(BUS_OUT,"south")})
    hatches=[]
    for column in (0,1):
        del cells[column,0,3]
        hatches+=place((5+column,1,-6),ENERGY,(5+column,1,-4),front="north")
    hatches+=link((5,1,-7),"south",(4,1,-6))+link((6,1,-7),"south",(8,1,-6))
    rest=block(5,-6,cells)
    for s in rest:  # These stand on the hatches that are already there.
        if s["do"]=="place" and s["at"] in ((5,2,-6),(6,2,-6)): s["side"]="up"
    return hatches+rest+[dict(do="maintain",at=(5,1,-5),feet=(3,1,-5)),dict(do="formed",at=(6,1,-4),item=EBF,feet=(6,1,-2))]


def steam_works(z,item,cells,drop):
    """A 3 by 3 steam multiblock whose front looks east, worked from the free column at the edge of the strip.
    Cells are {(depth from the front, height, column to the north): block}. The hatch looks at the pipe in the gap."""
    steps=[]
    hatch=(5,1,drop[1])
    for depth in (2,1,0):
        for column in (0,2,1):
            for y in range(3):
                at=(7-depth,1+y,z+1-(column-1))
                kind=STEAM_HATCH if at==hatch else cells.get((depth,y,column))
                if not kind: continue
                hangs=y and (depth,y-1,column) not in cells
                front="east" if kind in (item,STEAM_IN,STEAM_OUT) else None
                steps+=place(at,kind,(8,1,z+1),"east" if hangs else "up",front)
    return steps+[dict(do="face",at=hatch,feet=(4,1,drop[1]),side=drop[0])]


def grinder():
    """Eight at a time, for what has to be ground. A steam main runs over the walkway and comes down between both machines."""
    cells={(d,y,c):BRONZE for d in range(3) for y in range(3) for c in range(3) if (d,y,c)!=(1,1,1)}
    cells.update({(0,1,1):GRINDER,(0,1,2):STEAM_IN,(0,1,0):STEAM_OUT})
    steps=steam_works(-16,GRINDER,cells,("south",-14))
    under=lambda z: (4,1,z)
    steps+=place((4,3,-8),STEAM_PIPE,under(-9))+link((4,3,-8),"down",under(-9))
    for z in range(-9,-14,-1): steps+=place((4,3,z),STEAM_PIPE,under(z-1),"north")+link((4,3,z),"south",under(z-1))
    side=under(-13)
    steps+=place((5,3,-13),STEAM_PIPE,side,"east")+link((5,3,-13),"west",side)
    steps+=place((5,1,-13),STEAM_PIPE,side)+place((5,2,-13),STEAM_PIPE,side)
    steps+=link((5,2,-13),"up",side)+link((5,2,-13),"down",side)+link((5,1,-13),"north",side)
    return steps+[dict(do="formed",at=(7,2,-15),item=GRINDER,feet=(8,1,-15))]


def oven():
    """Eight at a time without fuel of its own. A firebox below, casings around the core and one row of them on top."""
    cells={(d,0,c):FIREBOX for d in range(3) for c in range(3)}
    cells.update({(d,1,c):BRONZE for d in range(3) for c in range(3) if (d,c)!=(1,1)})
    cells.update({(d,2,1):BRONZE for d in range(3)})
    cells.update({(0,1,1):OVEN,(0,1,2):STEAM_IN,(0,1,0):STEAM_OUT})
    steps=steam_works(-12,OVEN,cells,("north",-12))
    return steps+link((5,1,-13),"south",(4,1,-13))+[dict(do="formed",at=(7,2,-11),item=OVEN,feet=(8,1,-11))]


PLANS={"pump":pump,"large boiler":boiler,"turbines":turbines,"blast furnace power":furnace,"steam grinder":grinder,"steam oven":oven}


def parts(name): return Counter(s["item"] for s in PLANS[name]() if s["do"]=="place")


class Works:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        if self.done("blast furnace power"): self.register()
        if self.done("steam grinder"): self.factory.larger=self.larger

    @property
    def data(self): return self.route.data.get("works",{})
    def save(self,**values): self.route.keep(works={**self.data,**values})
    def done(self,name): return self.data.get(name,{}).get("done",False)
    def spot(self,at): return self.route.plant.spot(at)

    def stages(self):
        yield "blast furnace strip",lambda: self.done("yard"),self.yard
        for name in PLANS: yield name,lambda n=name: self.done(n),lambda n=name: self.build(n)

    def wants(self,name):
        """Blocks of a structure that are still to be placed."""
        return Counter(s["item"] for s in PLANS[name]()[self.data.get(name,{}).get("step",0):] if s["do"]=="place")

    def blocks(self):
        """Everything placed so far, for the map of the base."""
        for name,plan in PLANS.items():
            state=self.data.get(name)
            if not state: continue
            for s in plan()[:None if state.get("done") else state.get("step",0)]:
                if s["do"]=="place": yield s["item"],self.spot(s["at"]),"blast furnace line"

    # Building

    def yard(self):
        if not self.data.get("yard",{}).get("laid"):
            for corner in YARD: self.route.lay(dict(zip("xyz",self.spot(corner)),count=WIDE),"blast furnace strip")
            self.save(yard=dict(laid=True))
        lamps=[((x,1,z),(x,1,z+1)) for x,z in ((8,-16),(8,-9),(8,-2),(0,-3),(0,-10),(4,-16))]
        left=lamps[self.data["yard"].get("lamps",0):]
        if left: self.factory.ensure(lines.TORCH,len(left))
        for at,feet in left:
            self.driver.walk(self.spot(feet),recover=True)
            if self.route.plant.block_at(self.spot(at))!=lines.TORCH:
                self.driver.do("place",item=lines.TORCH,**dict(zip("xyz",self.spot(at))))
            self.save(yard=dict(self.data["yard"],lamps=self.data["yard"].get("lamps",0)+1))
        self.save(yard=dict(laid=True,done=True))

    def build(self,name):
        steps=PLANS[name]()
        state=self.data.get(name,{})
        at=state.get("step",0)
        goals=Counter(s["item"] for s in steps[at:] if s["do"]=="place")
        if "left" in state and self.factory.stock()[steps[at]["item"]]<state["left"]:
            at+=1  # Placed just before an interruption, but not saved.
            goals=Counter(s["item"] for s in steps[at:] if s["do"]=="place")
        if goals: self.factory.batch(goals)
        kinds={s["do"] for s in steps[at:]}
        for tool in TOOLS if "maintain" in kinds else [TOOLS[0],TOOLS[4]]:
            if not self.factory.stock()[tool]: self.factory.ensure(tool)
        for i,s in enumerate(steps[at:],at):
            self.step(name,i,s)
            self.save(**{name:dict(step=i+1)})
        self.save(**{name:dict(step=len(steps),done=True)})
        if name=="blast furnace power": self.register()
        if name=="steam grinder": self.factory.larger=self.larger
        self.route.log.event("note",text=f"Built the {name}")

    def step(self,name,i,s):
        pos,feet=self.spot(s["at"]),self.spot(s["feet"])
        if s["do"]=="place" and not self.factory.stock()[s["item"]]: self.factory.ensure(s["item"])
        self.driver.walk(feet,recover=True)
        if s["do"]=="place":
            self.save(**{name:dict(step=i,left=self.factory.stock()[s["item"]])})
            self.driver.do("place",item=s["item"],**dict(zip("xyz",pos)),**({} if s["side"]=="up" else dict(side=s["side"])))
        elif s["do"]=="maintain": self.maintain(pos)
        elif s["do"]=="formed": self.formed(pos,s["item"])
        else: self.driver.port(s["do"],pos,s["side"])

    def maintain(self,pos):
        for _ in range(len(TOOLS)):
            result=self.driver.port("maintain",pos)
            if not result["left"]: return
            for kind in result["missing"]:
                tool=next((t for t in TOOLS if t.endswith(kind)),None)
                if not tool: raise Blocked("No tool for maintenance "+kind)
                self.factory.ensure(tool)
            self.driver.walk(self.driver.state()["pos"])
        raise Blocked("The maintenance hatch still has problems")

    def formed(self,pos,item):
        for _ in range(20):
            view=self.driver.port("inspect",pos,"up")
            if view["block"]!=item: raise Halt(f"{item} missing at {pos}")
            if view.get("isFormed")=="true": return
            time.sleep(1)
        raise Blocked(f"{item} at {pos} did not form. Front faces {view.get('getFrontFacing')}")

    # Steam multiblocks

    def steamy(self,front):
        """A steam multiblock as a station. The main feeds it from the large boiler."""
        ready=lambda recipe,n: self.fire(dict(ticks=recipe["ticks"]*SLOWER/PARALLEL),n)
        return dict(block=STEAM_IN,pos=self.spot((7,2,front-1)),out=self.spot((7,2,front+1)),control=self.spot((7,2,front)),stand=self.spot((8,1,front)),
                    own=True,electric=True,volts=32,batch=64,mixed=True,ready=ready)

    def larger(self,recipe,batches):
        """The grinder for a large load. Never for ore, because a furnace turns that into metal much faster."""
        if recipe["type"]!=MACERATOR or batches<BULK: return None
        if any(k in i for p in recipe["in"] for i in p.get("items",[])[:1] for k in ("_ore",":raw_","crushed_")): return None
        return self.steamy(-15)

    def oven_share(self,n,lanes):
        """How many of a big smelt go into the oven, so that it ends together with the furnaces."""
        if not self.done("steam oven") or n<8*PARALLEL: return 0
        speed=PARALLEL/SLOWER
        return int(min(64,n*speed/(speed+lanes)))//PARALLEL*PARALLEL

    # The electric blast furnace

    def register(self):
        station=dict(block=BUS_IN,pos=self.spot((5,1,-4)),stand=self.spot((6,1,-2)),own=True,electric=True,volts=POWER,batch=8,mixed=True,molds=True,
                     out=self.spot((7,1,-4)),control=self.spot((6,1,-4)))
        self.factory.stations[EBF]=station
        self.factory.prepare[EBF]=self.fire

    def fire(self,recipe,batches):
        """Coal for the whole load, and a hot boiler before the furnace starts. Without power it would lose its progress."""
        bus,feet,control=self.spot((1,1,-7)),self.spot((2,1,-5)),self.spot((2,2,-7))
        need=ceil(recipe["ticks"]*batches/BURN)+4
        self.driver.walk(feet,recover=True)
        held=sum(i["count"] for i in self.driver.port("inspect",bus,"up")["items"] if i["item"]==COAL)
        if held<need:
            self.factory.ensure(COAL,need-held)
            self.driver.walk(feet,recover=True)
            self.driver.transfer("insert",bus,"up",COAL,need-held)
        deadline=time.monotonic()+900
        while int(self.driver.port("inspect",control,"up").get("getCurrentTemperature",0))<HOT:
            if time.monotonic()>deadline: raise Blocked("The large boiler does not get hot. Check its water and coal")
            for _ in range(5):
                time.sleep(2)
                self.driver.state()
