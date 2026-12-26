"""The strip north of the platform, with the steam oven and its boilers, and later the electric blast furnace with its turbines.

It is a line of its own because every block of cable costs voltage. The machine row and its turbine stay as they are.

Every structure is a list of steps, so a stop can go on where it was. Positions are relative to the platform corner,
with y 1 standing on the floor. The turbines stand against the cables of the furnace, so hardly any power is lost.
"""
from collections import Counter
from contextlib import nullcontext
from math import ceil
import time

import lines
from planner import DEEP, METALS
from runner import Blocked, Halt, put

YARD=((0,0,-9),(0,0,-16))  # Two squares that overlap a little, 9 wide and 16 long.
WIDE=9
FIELD=(0,0,-25)  # A third square, north of the other two, with the boilers of the electric blast furnace.
WELL=(-9,0,-25)  # And one west of it for the pump.
EAST,EAST2=(9,0,-9),(18,0,-9)  # East of the first, with the machines that take more than 32 volts.
PUMP,PUMP_HATCH,DECK,FRAME="gtceu:primitive_pump","gtceu:pump_hatch","gtceu:pump_deck","gtceu:treated_wood_frame"
WATER_PIPE="gtceu:wood_normal_fluid_pipe"
MAIN,ROWS=-21,((-22,"north"),(-20,"south"))  # Their steam pipe, and a row of boilers on each side of it.
STEAM_EU=2  # mB for one EU in a turbine.
STEAM_PIPE,CABLE="gtceu:bronze_normal_fluid_pipe","gtceu:tin_double_cable"
FIREBOX,BRONZE="gtceu:bronze_firebox_casing","gtceu:steam_machine_casing"
KETTLE,KETTLES=lines.HP_BOILER,(7,6,5,3)  # The oven takes 57 mB of steam a tick and each of these makes 15.
BUS_IN,BUS_OUT="gtceu:lv_input_bus","gtceu:lv_output_bus"
MUFFLER,UPKEEP,ENERGY="gtceu:lv_muffler_hatch","gtceu:maintenance_hatch","gtceu:lv_energy_input_hatch"
STEAM_HATCH,STEAM_IN,STEAM_OUT="gtceu:steam_input_hatch","gtceu:steam_input_bus","gtceu:steam_output_bus"
GRINDER,OVEN="gtceu:steam_grinder","gtceu:steam_oven"
CRATE="gtceu:bronze_crate"
OVEN_AT,GRINDER_AT=(5,-12),(2,-12)  # Front column and northern row.
MACERATOR="gtceu:macerator"
PARALLEL,SLOWER=8,1.5  # A steam multiblock does eight at once and takes half as long again.
BULK=16  # Below this the electric macerator is just as quick.
HOT_COIL="gtceu:kanthal_coil_block"
DEGREES={"cupronickel":1800,"kanthal":2700}
CASING,COIL,EBF="gtceu:heatproof_machine_casing","gtceu:cupronickel_coil_block","gtceu:electric_blast_furnace"
GAS_TURBINE,DISTILLERY,DRUM,THICK="gtceu:lv_gas_turbine","gtceu:lv_distillery","gtceu:steel_drum","gtceu:tin_quadruple_cable"
STILL=(0,2,-7)  # The distillery. A drum of oil stands on it and one for the naphtha below.
OIL_DRUM,NAPHTHA_DRUM,BURNER=(0,3,-7),(0,1,-7),(2,3,-7)  # The last one feeds the turbines through their pipe.
ELECTROLYZER,REACTOR,GENERATOR="gtceu:lv_electrolyzer","gtceu:lv_chemical_reactor","gtceu:lv_combustion"
SPLITTER,WASHER,ACID_DRUM=(1,1,-8),(1,3,-7),(1,3,-8)  # Hydrogen from water, naphtha without sulfur, and what is left of the sulfur.
TOOLS=["gtceu:iron_wrench","gtceu:iron_screwdriver","gtceu:rubber_mallet","gtceu:iron_hammer","gtceu:iron_wire_cutter","gtceu:iron_crowbar"]
POWER=128  # EU per tick from four turbines.
COAL="minecraft:coal"
HEAT,COAL_TICKS=12000,800  # Ticks until a boiler gives all its steam, and what one coal lasts for.
TANK,START,HOT=16000,16000,950  # mB of steam in a boiler, what has to be there before a load, and degrees of a hot one.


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


def boiler_field():
    """Sixteen high pressure boilers, eight on each side of a pipe, because one furnace load takes 240 mB of steam a tick.
    The pipe to the turbines runs overhead along the eastern edge, so the way below it stays open."""
    steps=[]
    for x in range(8):
        steps+=place((x,1,MAIN),STEAM_PIPE,(x,1,MAIN+2))
        if x: steps+=link((x,1,MAIN),"west",(x,1,MAIN+2))
    for y in (2,3): steps+=place((7,y,MAIN),STEAM_PIPE,(7,1,MAIN+2))+link((7,y,MAIN),"down",(7,1,MAIN+2))
    before,south="west",MAIN+1
    steps+=place((8,3,MAIN),STEAM_PIPE,(8,1,south),"east")+link((8,3,MAIN),"west",(8,1,south))
    for z in range(south,-7): steps+=place((8,3,z),STEAM_PIPE,(8,1,z+1),"south")+link((8,3,z),"north",(8,1,z+1))
    steps+=place((7,3,-8),STEAM_PIPE,(6,1,-9),"west")+link((7,3,-8),"east",(6,1,-9))
    for z,front in ROWS:
        for x in range(8):
            steps+=place((x,1,z),KETTLE,(x,1,z+2*(z-MAIN)),front=front)
            # The pipe is still in sight from the other side, or past the end of a row that is not finished.
            steps+=link((x,1,MAIN),"north" if z<MAIN else "south",(x,1,MAIN+2) if z<MAIN else (x+1,1,z))
    return steps


def water_line():
    """A primitive pump and a pipe to all boilers of the field. It makes at least 100 mB a second in any biome and 1000 on a river.
    Sixteen boilers use 32. It makes water from nothing, so it needs no shore.
    Boilers push steam out everywhere but in front and below, so the water comes to their fronts. The hatch gives it upwards."""
    steps=[]
    for x in range(-7,-3): steps+=place((x,1,-23),DECK,(x,1,-21))
    for y in (2,3): steps+=place((-5,y,-23),FRAME,(-5,1,-21))
    for x in range(-7,-3): steps+=place((x,1,-22),PUMP_HATCH if x==-5 else DECK,(x,1,-20),front="up" if x==-5 else None)
    feet=(-5,1,-20)
    steps+=place((-5,2,-22),WATER_PIPE,feet)+link((-5,2,-22),"down",feet)
    feet=(-7,1,-20)  # The west side of that thin pipe is hidden from straight ahead.
    steps+=place((-6,2,-22),WATER_PIPE,feet,"west")+link((-6,2,-22),"east",feet)
    for y in (2,3):
        for x in (-7,-4): steps+=place((x,y,-22),FRAME,(x,1,-20))
    for x in (-6,-5): steps+=place((x,3,-22),FRAME,(x+1,1,-20),"east")
    for x in range(-7,-3): steps+=place((x,1,-21),PUMP if x==-7 else DECK,(x,1,-19),front="south" if x==-7 else None)
    for y in (2,3): steps+=place((-5,y,-21),FRAME,(-5,1,-19))
    steps.append(dict(do="formed",at=(-7,1,-21),item=PUMP,feet=(-7,1,-19)))
    feet=(-8,1,-25)
    steps+=place((-6,2,-23),WATER_PIPE,feet)+link((-6,2,-23),"south",feet)
    steps+=place((-6,1,-24),WATER_PIPE,feet)+place((-6,2,-24),WATER_PIPE,feet)+link((-6,2,-24),"down",feet)+link((-6,2,-24),"south",feet)
    for x in range(-5,0): steps+=place((x,1,-24),WATER_PIPE,(x+2,1,-25))+link((x,1,-24),"west",(x+2,1,-25))
    for z in range(-23,-18): steps+=place((-1,1,z),WATER_PIPE,(-3,1,z))+link((-1,1,z),"north",(-3,1,z))
    for z,_ in ROWS:
        out=1 if z>MAIN else -1
        for x in range(8):
            at,feet=(x,1,z+out),(x,1,z+3*out)
            steps+=place(at,WATER_PIPE,feet)+link(at,"west",feet)+link(at,"north" if out>0 else "south",feet)
    return steps


def turbines():
    steps=[]
    for x in range(4,8):
        feet=(x,1,-6)
        steps+=place((x,1,-8),lines.TURBINE,feet,front="south")
        steps+=place((x,2,-8),STEAM_PIPE,feet)+link((x,2,-8),"down",feet)
        if x>4: steps+=link((x,2,-8),"west",feet)
    for x in range(4,8):
        feet=(x,1,-5)
        steps+=place((x,1,-7),CABLE,feet)+link((x,1,-7),"north",feet)
        if x in (5,7): steps+=link((x,1,-7),"west",feet)
    return steps+link((7,2,-8),"up",(7,1,-6))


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


def steam_works(x,z,item,cells,hatch,feet):
    """A 3 by 3 steam multiblock, its front in column x. The oven looks west and the grinder east, at the aisle between them.
    Cells are {(depth from the front, height, column to the north): block}. The hatch looks north at a pipe."""
    back,front=(1,"west") if x==OVEN_AT[0] else (-1,"east")
    steps=[]
    for depth in (2,1,0):
        for column in (0,2,1):
            for y in range(3):
                at=(x+back*depth,1+y,z+1-(column-1))
                kind=STEAM_HATCH if at==hatch else cells.get((depth,y,column))
                if not kind: continue
                hangs=y and (depth,y-1,column) not in cells
                steps+=place(at,kind,(x-back,1,z+1),front if hangs else "up",front if kind in (item,STEAM_IN,STEAM_OUT) else None)
    return steps+[dict(do="face",at=hatch,feet=feet,side="north")]


def main():
    """Four high pressure boilers on one pipe that runs behind the oven. They push steam into it from their backs."""
    steps=[]
    for x in range(7,2,-1):
        steps+=place((x,1,-13),STEAM_PIPE,(x,1,-15))
        if x<7: steps+=link((x,1,-13),"east",(x,1,-15))
    for x in KETTLES:
        steps+=place((x,1,-14),KETTLE,(x,1,-16),front="north")+link((x,1,-13),"north",(8,1,-13) if x>5 else (4,1,-14))
    return steps+link((7,1,-13),"south",(8,1,-13))


def oven():
    """Eight at a time, for loads that would keep the furnaces busy for long. A firebox below, casings around the core and one row
    of them on top. A crate before each bus, which takes from it and gives to it on its own, so a full crate is hours of work."""
    x,z=OVEN_AT
    cells={(d,0,c):FIREBOX for d in range(3) for c in range(3)}
    cells.update({(d,1,c):BRONZE for d in range(3) for c in range(3) if (d,c)!=(1,1)})
    cells.update({(d,2,1):BRONZE for d in range(3)})
    cells.update({(0,1,1):OVEN,(0,1,2):STEAM_IN,(0,1,0):STEAM_OUT})
    steps=steam_works(x,z,OVEN,cells,(7,1,-12),(8,1,-12))+main()
    steps+=[dict(do="formed",at=(x,2,z+1),item=OVEN,feet=(x-1,1,z+1))]
    return steps+[s for n in (z,z+2) for s in place((x-1,2,n),CRATE,(x-1,1,z+1),"west")]


def grinder():
    """Eight at a time, for what has to be ground. Its pipe goes on from the one of the oven."""
    x,z=GRINDER_AT
    cells={(d,y,c):BRONZE for d in range(3) for y in range(3) for c in range(3) if (d,y,c)!=(1,1,1)}
    cells.update({(0,1,1):GRINDER,(0,1,2):STEAM_IN,(0,1,0):STEAM_OUT})
    steps=steam_works(x,z,GRINDER,cells,(0,1,-12),(0,1,-14))
    for n in (2,1,0): steps+=place((n,1,-13),STEAM_PIPE,(n,1,-15))+link((n,1,-13),"east",(n,1,-15))
    return steps+link((0,1,-13),"south",(0,1,-15))+[dict(do="formed",at=(x,2,z+1),item=GRINDER,feet=(x+1,1,z+1))]


def oil_turbines():
    """Four gas turbines west of the furnace, two on each side of a cable that carries all of their current, and a distillery at its end.
    The steam turbines stay as a reserve. Liquid runs down by itself: oil into the distillery, naphtha out of it and into the turbines."""
    steps=[dict(do="take",at=(4,1,-7),item=CABLE,feet=(4,1,-5),side="up")]  # Two amperes are not enough here any more.
    for x in (4,3,2,1):
        steps+=place((x,1,-7),THICK if x>2 else CABLE,(x,1,-5))+link((x,1,-7),"east",(x,1,-5))
    steps+=link((4,1,-7),"north",(4,1,-5))
    for x in (2,3): steps+=place((x,1,-8),GAS_TURBINE,(x,1,-9),front="south")+link((x,1,-7),"north",(x,1,-5))
    for x in (2,3): steps+=place((x,1,-6),GAS_TURBINE,(x,1,-4),front="north")
    steps+=fuel_pipes()
    feet=(0,1,-5)
    steps+=place(NAPHTHA_DRUM,DRUM,feet)+place(STILL,DISTILLERY,feet,front="south")
    steps+=[dict(do="output_fluids",at=STILL,feet=feet,side="down"),dict(do="circuit",at=STILL,feet=feet,count=3)]
    steps+=place(OIL_DRUM,DRUM,feet)+[dict(do="output_fluids",at=OIL_DRUM,feet=feet,side="down")]
    return steps+place((1,2,-7),lines.CABLE,(1,1,-5),"east")+link((1,2,-7),"down",(1,1,-5))+link((1,2,-7),"west",(1,1,-5))


def naphtha_washer():
    """Takes the sulfur out of the naphtha, which then gives eight times the power. The hydrogen for it comes from water.
    The washer hangs beside the drum of oil over the cable of the distillery. What it makes besides naphtha goes into its own
    drum by itself, and all other liquids are carried, because one wash lasts the furnace for half an hour."""
    near,north=(1,1,-5),(1,1,-9)
    steps=place(SPLITTER,ELECTROLYZER,north,front="north")+link((1,1,-7),"north",near)
    steps+=place(WASHER,REACTOR,near,"east",front="south")+link((1,2,-7),"up",near)
    steps+=place(ACID_DRUM,DRUM,north,"north")
    return steps+[dict(do="output_fluids",at=WASHER,feet=near,side="north")]


def naphtha_cables():
    """Washer and distillery together burned the thin cable between them, and the two before it lost their insulation.
    Three thick ones carry what four generators give. What is left of the old ones goes first."""
    near=(1,1,-5)
    spots=((1,2,-7),(2,1,-7),(1,1,-7))
    steps=[dict(do="clear",at=at,feet=near,side="up") for at in spots]
    for x in (2,1): steps+=place((x,1,-7),THICK,near)+link((x,1,-7),"east",near)+link((x,1,-7),"north",near)
    steps+=place((1,2,-7),THICK,near,"east")
    for side in ("down","west","up"): steps+=link((1,2,-7),side,near)
    return steps


def furnace_cables():
    """Each energy hatch once had two steam turbines of its own. The generators only reached the first hatch, and with half
    of its power the furnace never got past the first tick. Their current for the second hatch goes through the first cable."""
    near=(4,1,-6)
    steps=[dict(do="clear",at=(x,1,-7),feet=near,side="up") for x in (4,5)]
    for x in (5,4): steps+=place((x,1,-7),THICK,near)
    for side in ("south","east","west"): steps+=link((5,1,-7),side,near)
    return steps+link((4,1,-7),"west",near)


def naphtha_generators():
    """Clean naphtha only burns in combustion generators. They take the places of the gas turbines. The pipes are new as well,
    because the old fuel in them would clog the generators."""
    south,north=lambda x: (x,1,-4),lambda x: (x,1,-9)
    out=lambda at,item,feet: [dict(do="take",at=at,item=item,feet=feet,side="up")]
    steps=out(BURNER,DRUM,south(2))
    for x in (3,2): steps+=out((x,2,-6),STEAM_PIPE,south(x))+out((x,2,-8),STEAM_PIPE,north(x))
    steps+=out((2,2,-7),STEAM_PIPE,north(2))
    for x in (2,3): steps+=out((x,1,-8),GAS_TURBINE,north(x))  # The southern ones went to the machine row.
    for x in (2,3): steps+=place((x,1,-8),GENERATOR,north(x),front="south")+link((x,1,-7),"north",(x,1,-5))
    for x in (2,3): steps+=place((x,1,-6),GENERATOR,south(x),front="north")+link((x,1,-7),"south",south(x))
    return steps+fuel_pipes()


def fuel_pipes():
    """From the drum over the cable down into the four generators around it."""
    steps=[]
    for x in (3,2): steps+=place((x,2,-6),STEAM_PIPE,(x,1,-4))+link((x,2,-6),"down",(x,1,-4))
    steps+=link((2,2,-6),"east",(2,1,-4))
    steps+=place((2,2,-7),STEAM_PIPE,(2,1,-9),"north")+link((2,2,-7),"south",(2,1,-9))
    for x in (2,3): steps+=place((x,2,-8),STEAM_PIPE,(x,1,-9))+link((x,2,-8),"down",(x,1,-9))
    steps+=link((2,2,-8),"south",(2,1,-9))+link((2,2,-8),"east",(2,1,-9))
    return steps+place(BURNER,DRUM,(2,1,-4))+[dict(do="output_fluids",at=BURNER,feet=(2,1,-4),side="down")]


def closer_generators():
    """Every block of tin cable costs a volt, and beside the distillery four generators only gave 112 EU of the 120 that most
    recipes take. Right behind the hatches, where the old steam turbines stood, they give 122. Their naphtha moves in drums."""
    behind,steps=lambda x: (x,1,-9),[]
    for x in (6,4,5,7): steps+=[dict(do="take",at=(x,2,-8),item=STEAM_PIPE,feet=behind(x),side="up"),
                                dict(do="take",at=(x,1,-8),item=lines.TURBINE,feet=behind(x),side="up")]
    steps[2:2]=link((6,1,-7),"north",behind(6))  # Nobody sees this cable later. Should it have closed without the turbine, all of this stops early.
    for old,feet,new in (((2,1,-6),(2,1,-4),4),((3,1,-6),(3,1,-4),5),((2,1,-8),behind(2),6),((3,1,-8),behind(3),7)):
        steps+=[dict(do="tap",at=old,feet=feet,side="up"),dict(do="take",at=old,item=GENERATOR,feet=feet,side="up")]
        steps+=place((new,1,-8),GENERATOR,behind(new+1),front="south")  # From the next spot, because in this narrow aisle the bot is in its own way.
    for x in (4,5,6,7): steps+=place((x,2,-8),STEAM_PIPE,behind(x+1))+link((x,2,-8),"down",behind(x+1))+link((x,2,-8),"west",behind(x+1))
    for x,feet in ((4,(4,1,-5)),(5,(4,1,-6)),(7,(8,1,-6))): steps+=link((x,1,-7),"north",feet)
    return steps


def hatch_cables():
    """With the generators behind the hatches, up to four amps cross the first hatch's neighbour. It was made for two and burned,
    and the second hatch was dead again. The spot is only seen from the east end, once the last cable is out of the way."""
    end=(8,1,-7)
    steps=[dict(do="clear",at=(x,1,-7),feet=end,side="up") for x in (7,6)]
    for x,sides in ((6,("north","south","west")),(7,("north","west"))):
        steps+=place((x,1,-7),THICK,end)
        for side in sides: steps+=link((x,1,-7),side,end)
    return steps


ROW_DRUM,ROW=(3,2,4),("row turbines","row generators")


def row_house(kind):
    """Two generators where the steam turbines of the machine row were. A drum west of them feeds both through a pipe around the corner."""
    west,steps=(1,1,4),[]
    for y in (1,2): steps+=place((4,y,4),kind,west,front="east")+link((5,y,4),"west",(5,1,6))
    steps+=place((3,1,4),STEAM_PIPE,west)+link((3,1,4),"east",west)
    steps+=place((3,1,3),STEAM_PIPE,(3,1,1))+link((3,1,3),"south",(3,1,1))
    steps+=place((4,1,3),STEAM_PIPE,(4,1,1))+link((4,1,3),"west",(4,1,1))
    steps+=place((4,2,3),STEAM_PIPE,(4,1,1))+link((4,2,3),"down",(4,1,1))+link((4,2,3),"south",(4,1,1))
    return steps+place(ROW_DRUM,DRUM,west)+[dict(do="output_fluids",at=ROW_DRUM,feet=west,side="down")]


def row_turbines():
    """The machine row on naphtha. Its six boilers burned 420 coal an hour, until no vein near the base had any left.
    The two gas turbines south of the cable at the blast furnace were never linked to it, so they move here."""
    rows={**lines.second_house(),**lines.power_house()}  # The upper ones go first.
    steps=[dict(do="take",at=(x,1,-6),item=GAS_TURBINE,feet=(x,1,-4),side="up") for x in (2,3)]
    for name,p in rows.items():
        if "boiler" not in name: continue
        for do in ("empty","take"): steps.append(dict(do=do,at=p["at"],item=KETTLE,feet=p["stand"],side="up"))
    for y in (2,1): steps.append(dict(do="take",at=(4,y,lines.ROW),item=lines.TURBINE,feet=(1,1,4),side="up"))
    return steps+row_house(GAS_TURBINE)


def row_generators():
    """The machine row on clean naphtha, with new pipes and an empty drum."""
    west,steps=(1,1,4),[]
    for at,item,feet in ((ROW_DRUM,DRUM,west),((4,2,3),STEAM_PIPE,(4,1,1)),((4,1,3),STEAM_PIPE,(4,1,1)),((3,1,3),STEAM_PIPE,(3,1,1)),
                         ((3,1,4),STEAM_PIPE,west),((4,2,4),GAS_TURBINE,west),((4,1,4),GAS_TURBINE,west)):
        steps.append(dict(do="take",at=at,item=item,feet=feet,side="up"))
    return steps+row_house(GENERATOR)


# The machine row for 128 volts. It has a line of its own, because the machines of the other row would explode on it.
TALL_CABLE,TALL_GENERATOR,TALL_VOLTS="gtceu:copper_double_cable","gtceu:mv_combustion",128
TALL_Z,TALL_X=-5,12  # Its cable, and where the first machine stands. Every block of cable costs two volts, so the strongest come first.
TALL_DRUM,TALL_FEET=(TALL_X-2,2,TALL_Z),(TALL_X-4,1,TALL_Z)
TALL={"gtceu:mixer":("gtceu:mv_mixer",0),"gtceu:cutter":("gtceu:mv_cutter",1),"gtceu:laser_engraver":("gtceu:mv_laser_engraver",2),
      "gtceu:assembler":("gtceu:mv_assembler",3),"gtceu:electrolyzer":("gtceu:mv_electrolyzer",4),"gtceu:lathe":("gtceu:mv_lathe",5),
      "gtceu:sifter":("gtceu:mv_sifter",6),"gtceu:ore_washer":("gtceu:mv_ore_washer",7),"gtceu:chemical_reactor":("gtceu:mv_chemical_reactor",8),
      "gtceu:distillery":("gtceu:mv_distillery",9),"gtceu:chemical_bath":("gtceu:mv_chemical_bath",10),
      "gtceu:arc_furnace":("gtceu:mv_arc_furnace",11)}
FIRST_CABLES,MORE_CABLES=5,7  # What the first floor has room for, and what the second one adds.
TALL_THICK,TALL_HATCH,STRONG="gtceu:copper_quadruple_cable","gtceu:mv_energy_input_hatch",480  # EU per tick from four generators, after the cable.
TALL_ROOM=48000  # mB in each tank of a 128 V machine.
GASSY={"gtceu:electrolyzer"}  # Their own tank takes what they give off.


def tall_row():
    """One generator, a drum of naphtha beside it and the cable for five machines."""
    steps,x=[],TALL_X
    for i in range(FIRST_CABLES):
        steps+=place((x+i,1,TALL_Z),TALL_CABLE,(x+i,1,TALL_Z+2))
        if i: steps+=link((x+i,1,TALL_Z),"west",(x+i,1,TALL_Z+2))
    steps+=place((x-1,1,TALL_Z),TALL_GENERATOR,TALL_FEET,front="east")+link((x,1,TALL_Z),"west",(x,1,TALL_Z+2))
    steps+=place((x-2,1,TALL_Z),STEAM_PIPE,TALL_FEET)+link((x-2,1,TALL_Z),"east",TALL_FEET)
    return steps+place(TALL_DRUM,DRUM,TALL_FEET)+[dict(do="output_fluids",at=TALL_DRUM,feet=TALL_FEET,side="down")]


def tall_cables():
    """The same cable further east, for machines that need less."""
    steps=[]
    for x in range(TALL_X+FIRST_CABLES,TALL_X+FIRST_CABLES+MORE_CABLES):
        steps+=place((x,1,TALL_Z),TALL_CABLE,(x,1,TALL_Z+2))+link((x,1,TALL_Z),"west",(x,1,TALL_Z+2))
    return steps


WON,WON_FEET=(7,3,-8),(6,1,-9)


def old_steam_line():
    """The generators took over the pipe of the steam turbines, and with it 26 pipes back to sixteen cold boilers. Each of them holds
    2400 mB, so 60 buckets of naphtha lay there. A drum in the first of these pipes takes it all back and gives it to the generators.
    From below, nothing gets into a drum."""
    at,feet=WON,WON_FEET
    return [dict(do="take",at=at,item=STEAM_PIPE,feet=feet,side="up")]+place(at,DRUM,feet,"west")+[
        dict(do="output_fluids",at=at,feet=feet,side="down")]+link((8,3,-8),"west",(8,1,-9))+link((7,2,-8),"up",feet)


STRONG_ROW=(4,5,6,7)  # Where its generators stand.


def strong_furnace():
    """Four times the power for the blast furnace. Two of the old generators go back to the distillery and the washer, which get
    a line of their own: at 128 volts they would explode. The cable between both lines goes first and nothing takes its place."""
    behind,steps=lambda x: (x,1,-9),[]
    steps+=[dict(do="clear",at=(3,1,-7),feet=(3,1,-5),side="up")]
    for x in (4,5,6,7): steps+=[dict(do="tap",at=(x,1,-8),feet=behind(x),side="up"),dict(do="take",at=(x,1,-8),item=GENERATOR,feet=behind(x),side="up")]
    for x in (7,6,5,4): steps.append(dict(do="clear",at=(x,1,-7),feet=behind(x),side="up"))
    # From right in front, where the old cables were. A pipe at the height of the eyes hides them from further north, the casing from the corner.
    for x,feet in ((5,(5,1,-7)),(6,(6,1,-7))): steps+=[dict(do="take",at=(x,1,-6),item=ENERGY,feet=feet,side="up")]+place((x,1,-6),TALL_HATCH,feet,front="north")
    for x in (4,5,6,7):
        # From the next cell of the same row. With a cable or a wrench in the hand, the pipe further north is a whole block to the game.
        steps+=place((x,1,-7),TALL_THICK,(x+1,1,-7))
        if x>4: steps+=link((x,1,-7),"west",(x+1,1,-7))
        if x in (5,6): steps+=link((x,1,-7),"south",(x+1,1,-7))
    for x in (4,5,6,7): steps+=place((x,1,-8),TALL_GENERATOR,behind(x+1),front="south")
    for x,feet in ((4,(4,1,-5)),(5,(4,1,-6)),(6,(8,1,-7)),(7,(8,1,-6))): steps+=link((x,1,-7),"north",feet)
    steps+=place((2,1,-8),GENERATOR,behind(2),front="south")+link((2,1,-7),"north",(3,1,-7))
    # The cell between both lines can be dropped into, but pipes at the height of the head close every way out but up. The dirt stays in it.
    steps+=link((2,1,-7),"south",(3,1,-7))+[dict(do="climb",at=(3,2,-7),feet=(3,1,-7),side="up")]
    steps+=place((2,1,-6),GENERATOR,(2,1,-4),front="north")
    return steps+[dict(do="formed",at=(6,1,-4),item=EBF,feet=(6,1,-2))]


def hot_coils():
    """Kanthal instead of cupronickel. That takes the blast furnace from 1800 to 2700 degrees, and silicon needs 2273. The bottom, the top
    and all hatches stay. Nobody sees the middle of the back from outside, so it is changed through the hole in the front."""
    steps=[]
    swap=lambda at,feet: [dict(do="take",at=at,item=COIL,feet=feet,side="up")]+place(at,HOT_COIL,feet)
    inside=(6,1,-3)
    for y in (2,3): steps.append(dict(do="take",at=(6,y,-4),item=COIL,feet=inside,side="up"))
    for y in (2,3): steps+=swap((6,y,-6),inside)
    for y in (2,3): steps+=place((6,y,-4),HOT_COIL,inside)
    for x,side in ((5,4),(7,8)):
        for z in (-4,-5,-6):
            for y in (2,3): steps+=swap((x,y,z),(side,1,z))
    return steps+[dict(do="formed",at=(6,1,-4),item=EBF,feet=(6,1,-2))]


STEAM_DRUM,STEAM_FEET=(8,1,-14),(8,1,-12)


def steam_drum():
    """Steam for chemistry. The last boiler of the oven pushes it into a drum at its side."""
    return place(STEAM_DRUM,DRUM,STEAM_FEET)


def tall_machine(kind):
    """One machine on the north side of that cable, worked from the north."""
    item,n=TALL[kind]
    x,feet=TALL_X+n,(TALL_X+n,1,TALL_Z-3)
    steps=place((x,1,TALL_Z-1),item,feet,front="north")+link((x,1,TALL_Z),"north",(x,1,TALL_Z+2))
    return steps


TOGETHER=4  # Machines of the 128 volt row whose parts are made as one job.
LATE={"tall row":None,"mv_mixer":0,"mv_electrolyzer":0,"tall cables":None,"mv_lathe":0,"mv_cutter":0,"mv_sifter":0,"mv_ore_washer":0,
      "mv_laser_engraver":0,"mv_assembler":0,"strong furnace":None,"steam drum":None,"mv_chemical_reactor":0,"mv_distillery":0,
      "mv_chemical_bath":0,"mv_arc_furnace":0,"hot coils":None}
LATE.update({item.split(":")[1]:kind for kind,(item,_) in TALL.items()})  # What comes after MV, with the machine that each brings.
PLANS={"boiler field":boiler_field,"water line":water_line,"turbines":turbines,"blast furnace power":furnace,"steam oven":oven,"steam grinder":grinder,"oil turbines":oil_turbines,
       "row turbines":row_turbines,"naphtha washer":naphtha_washer,"naphtha cables":naphtha_cables,"naphtha generators":naphtha_generators,"furnace cables":furnace_cables,"closer generators":closer_generators,"hatch cables":hatch_cables,"old steam line":old_steam_line,"row generators":row_generators,
       **{name:(lambda k=kind: tall_machine(k)) if kind else {"tall row":tall_row,"tall cables":tall_cables,"strong furnace":strong_furnace,"steam drum":steam_drum,"hot coils":hot_coils}[name] for name,kind in LATE.items()}}


def needed(steps):
    """Blocks to have before the work begins. A turbine that is taken down on the way is placed again."""
    goals=Counter(s["item"] for s in steps if s["do"]=="place")
    for item in (GAS_TURBINE,GENERATOR): goals[item]-=sum(s["do"]=="take" and s["item"]==item for s in steps)
    return +goals


def parts(name): return needed(PLANS[name]())


class Works:
    def __init__(self,route):
        self.route,self.factory,self.driver=route,route.factory,route.driver
        if self.done("blast furnace power"): self.register()
        for name,kind in LATE.items():
            if kind and self.done(name): self.register_tall(kind)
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
        stand={}
        for name,state in self.data.items():  # In the order they were begun, because later ones take parts of earlier ones away.
            if name not in PLANS: continue
            area="machine row" if name in ROW else "128 volt row" if name.startswith("tall ") or LATE.get(name) else "blast furnace line"
            for s in PLANS[name]()[:None if state.get("done") else state.get("step",0)]:
                if s["do"]=="place": stand[s["at"]]=s["item"],area
                elif s["do"] in ("take","clear"): stand.pop(s["at"],None)
        for at,(item,area) in stand.items(): yield item,self.spot(at),area

    # Building

    def yard(self):
        if not self.data.get("yard",{}).get("laid"):
            self.route.pave([dict(zip("xyz",self.spot(corner)),count=WIDE) for corner in YARD],"blast furnace strip")
            self.save(yard=dict(laid=True))
        lamps=[((x,1,z),(x,1,z+1)) for x,z in ((8,-16),(8,-9),(8,-2),(0,-3),(0,-9),(4,-16))]
        left=lamps[self.data["yard"].get("lamps",0):]
        if left: self.factory.ensure(lines.TORCH,len(left))
        for at,feet in left:
            self.driver.walk(self.spot(feet),recover=True)
            if self.route.plant.block_at(self.spot(at))!=lines.TORCH:
                self.driver.do("place",item=lines.TORCH,**dict(zip("xyz",self.spot(at))))
            self.save(yard=dict(self.data["yard"],lamps=self.data["yard"].get("lamps",0)+1))
        self.save(yard=dict(laid=True,done=True))

    def field(self):
        """The boilers of the electric blast furnace, in the order of a walk around them."""
        north,south=[[lines.part(x,z,KETTLE,front) for x in range(8)] for z,front in ROWS]
        return south+north[::-1]

    def clear_well(self):
        """Floor and light for the pump."""
        if self.data.get("well"): return
        self.route.lay(dict(zip("xyz",self.spot(WELL)),count=WIDE),"pump floor")
        lamps=[((-9,1,-17),(-7,1,-17)),((-2,1,-17),(-4,1,-17)),((-9,1,-25),(-7,1,-25))]  # Right beside it the bot is in the way.
        self.factory.ensure(lines.TORCH,len(lamps))
        for at,feet in lamps:
            self.driver.walk(self.spot(feet),recover=True)
            if self.route.plant.block_at(self.spot(at))!=lines.TORCH:
                self.driver.do("place",item=lines.TORCH,**dict(zip("xyz",self.spot(at))))
        self.save(well=True)

    def clear_east(self,key,corner):
        """Floor and light for the 128 volt row."""
        if self.data.get(key): return
        self.route.pave([dict(zip("xyz",self.spot(corner)),count=WIDE)],"128 volt floor")
        a,_,b=corner
        lamps=[((a,1,b),(a+2,1,b)),((a+8,1,b),(a+6,1,b)),((a+8,1,b+8),(a+6,1,b+8)),((a,1,b+8),(a+2,1,b+8))]
        self.factory.ensure(lines.TORCH,len(lamps))
        for at,feet in lamps:
            self.driver.walk(self.spot(feet),recover=True)
            if self.route.plant.block_at(self.spot(at))!=lines.TORCH:
                self.driver.do("place",item=lines.TORCH,**dict(zip("xyz",self.spot(at))))
        self.save(**{key:True})

    def clear_field(self):
        """Floor and light for the boilers, before the first of them."""
        if self.data.get("ground"): return
        self.route.lay(dict(zip("xyz",self.spot(FIELD)),count=WIDE),"boiler field")
        lamps=[((0,1,-17),(1,1,-17)),((0,1,-25),(1,1,-25))]
        self.factory.ensure(lines.TORCH,len(lamps))
        for at,feet in lamps:
            self.driver.walk(self.spot(feet),recover=True)
            if self.route.plant.block_at(self.spot(at))!=lines.TORCH:
                self.driver.do("place",item=lines.TORCH,**dict(zip("xyz",self.spot(at))))
        self.save(ground=True)

    def build(self,name):
        if name=="boiler field": self.clear_field()
        if name=="water line": self.clear_well()
        if name=="tall row": self.clear_east("east",EAST)
        if name=="tall cables": self.clear_east("east2",EAST2)
        if name in (*ROW,"closer generators","strong furnace","hot coils"): self.factory.collect_left(lambda job: True)  # Without power, a machine would lose its progress.
        steps=PLANS[name]()
        state=self.data.get(name,{})
        at=state.get("step",0)
        goals=needed(steps[at:])
        if "left" in state:  # Placed just before an interruption, but not saved? The bag does not tell, because its content may be in a chest by now.
            self.driver.walk(self.spot(steps[at]["feet"]),recover=True)
            if self.route.plant.block_at(self.spot(steps[at]["at"]))==steps[at]["item"]:
                at+=1
                goals=needed(steps[at:])
        # Pressed plates would need the very boilers that this gets rid of.
        with self.route.plant.off_grid() if name=="row turbines" else nullcontext():
            if goals: self.factory.batch(self.together(name,goals))
        kinds={s["do"] for s in steps[at:]}
        for tool in TOOLS if "maintain" in kinds else [TOOLS[0],TOOLS[4]]:
            if not self.factory.stock()[tool]: self.factory.ensure(tool)
        for i,s in enumerate(steps[at:],at):
            self.step(name,i,s)
            self.save(**{name:dict(step=i+1)})
        self.save(**{name:dict(step=len(steps),done=True)})
        if name in ("blast furnace power","strong furnace","hot coils"): self.register()
        if name in ("closer generators","strong furnace"): self.route.oil.rack()
        if LATE.get(name): self.register_tall(LATE[name])
        if name in ROW:
            self.route.plant.start_engines()
            self.route.oil.looked=None  # The drum is new and empty, whatever the last look at the old one said.
            self.route.oil.row()
        if name=="steam grinder": self.factory.larger=self.larger
        self.route.log.event("note",text=f"Built the {name}")

    def together(self,name,goals):
        """Parts for the next machines of the same line as well. Their hulls, motors and circuits are the same, and one at a time
        each of them cost as many walks between the machines as four."""
        if not LATE.get(name): return goals
        order=self.route.agenda.order
        for later in order[order.index(name)+1:][:TOGETHER-1] if name in order else ():
            if not LATE.get(later) or self.done(later): break
            more=Counter(goals)+needed(PLANS[later]())
            stations=self.factory.stations
            plan=self.factory.graph.expand(more,1,self.route.owned(),stations,limit=DEEP)
            odd=[k for k in plan["unresolved"] if k not in METALS and k not in self.factory.suppliers and not k.split(":")[-1].startswith("raw_")]
            # What one of them has to make first cannot be planned before it stands.
            odd+=[s for s in plan["stations"] if s not in stations and not s.startswith("minecraft:")]
            if odd:
                self.route.log.event("note",text=f"{later} comes later. Nothing yet for {', '.join(odd)[:150]}")
                break
            goals=dict(more)
        if len(goals)>1: self.route.log.event("note",text="One job for "+", ".join(f"{n} {k.split(':')[1]}" for k,n in goals.items()))
        return goals

    def step(self,name,i,s):
        pos,feet=self.spot(s["at"]),self.spot(s["feet"])
        if s["do"]=="place" and not self.factory.stock()[s["item"]]:
            if self.factory.restock:  # All of this kind in one walk, not one for each block.
                self.factory.restock(s["item"],min(64,sum(t.get("item")==s["item"] and t["do"]=="place" for t in PLANS[name]()[i:])))
            if not self.factory.stock()[s["item"]]: self.factory.ensure(s["item"])
        self.driver.walk(feet,recover=True)
        if s["do"]=="place":
            self.save(**{name:dict(step=i,left=self.factory.stock()[s["item"]])})
            put(self.driver,s["item"],pos,feet,**({} if s["side"]=="up" else dict(side=s["side"])))
        elif s["do"]=="take": self.driver.port("unbuild",pos,"up",item=s["item"])
        elif s["do"]=="clear":
            there=self.route.plant.block_at(pos)
            if there and there.startswith("gtceu:"): self.driver.port("unbuild",pos,"up",item=there)  # A burned cable leaves nothing.
        elif s["do"]=="climb": self.driver.do("climb",y=pos[1])
        elif s["do"]=="tap":
            if self.route.oil.level(s["at"],s["feet"])[1]: self.route.oil.tap(s["at"],s["feet"],"up")
        elif s["do"]=="empty":
            view=self.driver.port("inspect",pos,"up")
            left=Counter(r["item"] for r in view["items"] for _ in range(r["count"]) if r["extractable"])
            for item,n in left.items(): self.driver.port("extract",pos,"up",item=item,count=n)
        elif s["do"]=="circuit": self.driver.do("circuit",**dict(zip("xyz",pos)),count=s["count"])
        elif s["do"]=="maintain": self.maintain(pos,feet)
        elif s["do"]=="formed": self.formed(pos,s["item"])
        else: self.driver.port(s["do"],pos,s["side"])

    def maintain(self,pos,feet):
        for _ in range(len(TOOLS)):
            result=self.driver.do("maintain",**dict(zip("xyz",pos)))  # It has no side.
            if not result["left"]: return
            for kind in result["missing"]:
                tool=next((t for t in TOOLS if t.endswith(kind)),None)
                if not tool: raise Blocked("No tool for maintenance "+kind)
                self.factory.ensure(tool)
            self.driver.walk(feet,recover=True)
        raise Blocked("The maintenance hatch still has problems")

    def formed(self,pos,item):
        for _ in range(20):
            view=self.driver.port("inspect",pos,"up")
            if view["block"]!=item: raise Halt(f"{item} missing at {pos}")
            if view.get("isFormed")=="true": return
            time.sleep(1)
        raise Blocked(f"{item} at {pos} did not form. Front faces {view.get('getFrontFacing')}")

    # Steam multiblocks

    def kettles(self):
        """The boilers of the oven, in the form that the plant looks after."""
        return [lines.part(x,-14,KETTLE,"north") for x in KETTLES]

    def steamy(self,at):
        """A steam multiblock as a station."""
        x,z=at
        aisle=-1 if at==OVEN_AT else 1
        return dict(block=STEAM_IN,pos=self.spot((x,2,z)),out=self.spot((x,2,z+2)),control=self.spot((x,2,z+1)),stand=self.spot((x+aisle,1,z+1)),
                    own=True,electric=True,volts=32,batch=64,mixed=True)

    def crates(self):
        """Where the oven takes from and gives to, and where to stand for both."""
        x,z=OVEN_AT
        return self.spot((x-1,2,z)),self.spot((x-1,2,z+2)),self.spot((x-1,1,z+1))

    def larger(self,recipe,batches):
        """The grinder for a large load. Never for ore, because a furnace turns that into metal much faster."""
        if recipe["type"]!=MACERATOR or batches<BULK: return None
        if any(k in i for p in recipe["in"] for i in p.get("items",[])[:1] for k in ("_ore",":raw_","crushed_")): return None
        return self.steamy(GRINDER_AT)

    # The electric blast furnace

    def register(self):
        station=dict(block=BUS_IN,pos=self.spot((5,1,-4)),stand=self.spot((6,1,-2)),own=True,electric=True,volts=STRONG if self.done("strong furnace") else POWER,batch=64,mixed=True,molds=True,
                     out=self.spot((7,1,-4)),control=self.spot((6,1,-4)),clean=True,apart=True,heat=DEGREES["kanthal" if self.done("hot coils") else "cupronickel"])
        self.factory.stations[EBF]=station
        if self.done("boiler field"): self.factory.prepare[EBF]=self.fire

    def register_tall(self,kind):
        """A machine for 128 volts. Where one for 32 stands as well, that keeps all it is strong enough for."""
        item,n=TALL[kind]
        x=TALL_X+n
        station=dict(block=item,pos=self.spot((x,1,TALL_Z-1)),stand=self.spot((x,1,TALL_Z-3)),own=True,electric=True,volts=TALL_VOLTS,batch=64,
                     mixed=True,molds=True,clean=True,grid="tall",both=TALL_VOLTS)
        if kind in GASSY: station.update(gas=(x,1,TALL_Z-1),room=TALL_ROOM)
        station["ready"]=lambda recipe,batches: self.feed_tall(station,recipe,batches)
        weak=self.factory.stations.get(kind)
        if isinstance(weak,dict) and weak.get("electric") and weak["volts"]<TALL_VOLTS: weak["tall"]=station
        else: self.factory.stations[kind]=station

    def feed_tall(self,station,recipe,batches):
        """Naphtha for the generator, and room for the gas."""
        self.route.oil.row(TALL_DRUM,TALL_FEET)
        if "gas" in station: self.route.oil.vacate(station["gas"],(station["gas"][0],1,TALL_Z-3),recipe,batches)

    def fire(self,recipe,batches):
        """Light the field for one load and wait until it lasts. A furnace that runs dry loses its progress, so all boilers
        have to be hot, or the steam for the whole load has to be there already."""
        plant,boilers=self.route.plant,self.field()
        ticks=recipe["ticks"]*batches
        takes=1.05*STEAM_EU*max((e.get("eu",0) for e in recipe.get("tickIn",[])),default=0)
        boilers=boilers[:ceil(takes/15)+2]  # Heating one alone burns 15 coal.
        makes=15*len(boilers)
        cold=plant.look(boilers[0])[2]<lines.COZY
        coal=min(64,ceil((ticks+(HEAT if cold else 0))/COAL_TICKS)+1)
        # All of it first. A trip with half of the boilers lit burns their coal for nothing.
        inside=sum(plant.look(b)[1] for b in boilers)
        if (short:=coal*len(boilers)-inside)>0: self.route.coal(min(short,64*11))
        have=self.factory.stock()[COAL]
        if have<coal*len(boilers): self.route.fetch(COAL,min(coal*len(boilers)-have,64*12))
        carry,plant.carry=plant.carry,12
        try:
            for b in boilers: plant.tend(b,coal)
        finally: plant.carry=carry
        reserve=min(.9*TANK*len(boilers),START+max(0,takes-makes)*ticks)
        deadline=time.monotonic()+2400
        while True:
            seen=[plant.look(b) for b in boilers]
            steam=sum(row[3] for row in seen)
            if steam>=takes*ticks or steam>=reserve and min(row[2] for row in seen)>=HOT: return
            if time.monotonic()>deadline: raise Blocked(f"The boiler field has only {steam} mB of steam after 40 minutes")
            if self.driver.meanwhile and self.driver.meanwhile(60,"furnace steam"): continue
            for _ in range(8):
                time.sleep(2)
                self.driver.state()
