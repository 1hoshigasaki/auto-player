"""Plan against the live pack, including ingredient alternatives, machine inputs and byproducts."""
from collections import Counter, defaultdict
from math import ceil, dist
from runner import Blocked, Depleted, Halt, bag

CRAFT="minecraft:crafting"
SMELT="minecraft:smelting"
BENCH="minecraft:crafting_table"
FURNACE="minecraft:furnace"
PICKS=["minecraft:"+tier+"_pickaxe" for tier in ("wooden","stone","iron","diamond")]
WOOD=["minecraft:"+wood for wood in ("oak","spruce","birch","acacia","jungle","dark_oak","cherry","mangrove")]
HARVEST={wood+"_log":(wood+"_log",0) for wood in WOOD}
HARVEST.update({
    "minecraft:cobblestone":("minecraft:stone",1),
    "minecraft:coal":("minecraft:coal_ore",1),
    "minecraft:flint":("minecraft:gravel",0),
    "minecraft:clay_ball":("minecraft:clay",0),
    "minecraft:sand":("minecraft:sand",0),
    "minecraft:gravel":("minecraft:gravel",0),
    "minecraft:dirt":("minecraft:dirt",0),
    "minecraft:sugar_cane":("minecraft:sugar_cane",0),
    "gtceu:sticky_resin":("gtceu:rubber_log",0),
    "gtceu:raw_sulfur":("gtceu:sulfur_ore",1),
    "minecraft:redstone":("minecraft:redstone_ore",3),
    "minecraft:diamond":("minecraft:diamond_ore",3),
    "minecraft:raw_gold":("minecraft:gold_ore",3),
    "minecraft:raw_iron":("minecraft:iron_ore",2),
    "minecraft:raw_copper":("minecraft:copper_ore",2),
})
for mineral in ("tin","cassiterite","cassiterite_sand","magnetite","chalcopyrite","malachite","tetrahedrite",
                "hematite","limonite","galena","sphalerite","silver","nickel","bauxite","pyrite","cinnabar"):
    HARVEST["gtceu:raw_"+mineral]=("gtceu:"+mineral+"_ore",3)

MILESTONES={
    "tools":[PICKS[0],PICKS[1],FURNACE,PICKS[2]],
    "bronze":["gtceu:bronze_ingot"],
    "steam":["gtceu:lp_steam_solid_boiler","gtceu:lp_steam_compressor","gtceu:primitive_blast_furnace",
             "gtceu:steel_ingot","gtceu:lp_steam_alloy_smelter","gtceu:lp_steam_macerator"],
    "lv":["gtceu:basic_electronic_circuit","gtceu:lv_machine_hull","gtceu:lv_steam_turbine",
          "gtceu:lv_macerator","gtceu:electric_blast_furnace"],
    "mv":["gtceu:aluminium_ingot","gtceu:good_electronic_circuit","gtceu:mv_machine_hull","gtceu:mv_macerator"],
    "hv":["gtceu:stainless_steel_ingot","gtceu:advanced_integrated_circuit","gtceu:hv_machine_hull","gtceu:hv_macerator"],
    "ae2":["ae2:energy_acceptor","ae2:controller","ae2:drive","ae2:item_storage_cell_1k","ae2:crafting_terminal"],
}
PREFERRED={
    "minecraft:iron_ingot":"minecraft:iron_ingot_from_smelting_raw_iron",
    "minecraft:copper_ingot":"minecraft:copper_ingot_from_smelting_raw_copper",
    "gtceu:tin_ingot":"gtceu:smelting/smelt_raw_tin_ore_to_ingot",
    "gtceu:bronze_ingot":"gtceu:smelting/smelt_dust_bronze_to_ingot",
    "gtceu:bronze_dust":"gtceu:shapeless/dust_bronze",
    "gtceu:tin_dust":"gtceu:shaped/mortar_grind_tin",
    "gtceu:copper_dust":"gtceu:shaped/mortar_grind_copper",
    "minecraft:stick":"minecraft:stick",
    "gtceu:steel_ingot":"gtceu:primitive_blast_furnace/steel_from_coal_gem",
    "gtceu:firebrick":"gtceu:smelting/fireclay_brick",
    "gtceu:fireclay_dust":"gtceu:shapeless/fireclay_dust",
    "gtceu:brick_dust":"gtceu:shapeless/brick_block_to_dust",
    "gtceu:clay_dust":"gtceu:shapeless/clay_block_to_dust",
    "gtceu:aluminium_ingot":"gtceu:electric_blast_furnace/blast_aluminium",
    "gtceu:stainless_steel_ingot":"gtceu:electric_blast_furnace/blast_stainless_steel",
    "gtceu:resistor":"gtceu:shaped/resistor_wire",
    "gtceu:coal_dust":"gtceu:shaped/gem_to_dust_coal_gem",
    "gtceu:glass_dust":"gtceu:shapeless/glass_dust_flint",
    "gtceu:quartz_sand_dust":"gtceu:shaped/quartz_sand",
    "gtceu:paper_dust":"gtceu:shaped/paper_dust",
    "gtceu:invar_ingot":"gtceu:alloy_smelter/iron_ingot_and_nickel_ingot_into_invar",
    "gtceu:nickel_ingot":"gtceu:smelting/smelt_raw_nickel_ore_to_ingot",
    "gtceu:cupronickel_ingot":"gtceu:alloy_smelter/copper_ingot_and_nickel_ingot_into_cupronickel",
    "gtceu:tin_alloy_ingot":"gtceu:alloy_smelter/iron_ingot_and_tin_ingot_into_tin_alloy",
    "gtceu:maintenance_hatch":"gtceu:assembler/maintenance_hatch",
    "gtceu:tiny_flint_dust":"gtceu:shaped/tiny_dust_disassembling_flint",
    "gtceu:wood_dust":"gtceu:macerator/macerate_oak_planks",
    "gtceu:raw_rubber_dust":"gtceu:extractor/raw_rubber_from_resin",
    "gtceu:rubber_ingot":"gtceu:alloy_smelter/rubber_bar",
    "gtceu:rubber_plate":"gtceu:alloy_smelter/rubber_sheet",
    "gtceu:red_alloy_ingot":"gtceu:alloy_smelter/copper_ingot_and_redstone_dust_into_red_alloy",
    "gtceu:sulfur_dust":"gtceu:smelting/smelt_raw_sulfur_ore_to_ingot",
    "gtceu:steel_rod":"gtceu:shaped/stick_steel",
    "gtceu:iron_rod":"gtceu:shaped/stick_iron",
    "gtceu:steel_plate":"gtceu:shaped/plate_steel",
    "gtceu:tin_rod":"gtceu:shaped/stick_tin",
    "gtceu:iron_bolt":"gtceu:shaped/bolt_saw_iron",
    "gtceu:wrought_iron_ingot":"gtceu:shaped/nugget_assembling_wrought_iron",
    "gtceu:wrought_iron_nugget":"gtceu:smelting/wrought_iron_nugget",
    "minecraft:iron_nugget":"minecraft:iron_nugget",
    "gtceu:lv_electric_motor":"gtceu:shaped/electric_motor_lv_iron",
    "gtceu:basic_electronic_circuit":"gtceu:shaped/electronic_circuit_lv",
    "gtceu:good_electronic_circuit":"gtceu:shaped/electronic_circuit_mv",
    "gtceu:advanced_integrated_circuit":"gtceu:circuit_assembler/integrated_circuit_hv",
}
BURN={"minecraft:coal":1600,"minecraft:charcoal":1600,**{w+"_planks":300 for w in WOOD}}
SMELT_BATCH=8
MINE_BATCH=16  # Older bridges stop a trip after two minutes.
HANDFUL=4
WORN=130  # Uses a long trip can take out of a pickaxe, digging there and back included.
TRIP=64  # Blocks per mining command when the bridge allows long ones.
HAUL=256  # Blocks per expedition. Several commands in a row before going home.
HAMMER_USES,PER_BLOCK=768,10  # An iron mining hammer loses one use for each block in its 3 by 3, travel included.
HAMMER,SHOVEL,LADDER="gtceu:iron_mining_hammer","minecraft:iron_shovel","minecraft:ladder"
SPADE="gtceu:iron_spade"  # Digs 3 by 3 like the hammer. Both break one block while sneaking.
AXE="gtceu:iron_axe"  # Fells a whole tree. The plain iron axe does not.
GROVE=16  # Rubber logs per trip at least.
FLOODS=3  # New tries at a clay patch by the river.
SURFACE=("minecraft:clay","minecraft:sand","minecraft:gravel","minecraft:oak_log","minecraft:sugar_cane","gtceu:rubber_log")
# GregTech ore blocks drop a raw form of these. Vanilla ore blocks drop the item itself.
GEMS={"minecraft:"+n:"gtceu:raw_"+n for n in ("coal","redstone","diamond")}
YIELD={"minecraft:clay_ball":4}
METALS=("minecraft:iron_ingot","minecraft:copper_ingot","gtceu:tin_ingot","minecraft:gold_ingot","gtceu:nickel_ingot")
ROCKS=("deepslate","andesite","granite","diorite","tuff","gravel","sand","basalt","blackstone",
       "red_granite","black_granite","marble","red_sand","netherrack","endstone")
# Rings of scouting points around the base. Each hop stays inside the bridge's 256 block limit.
SPOTS=[(r*x,r*z) for r in (96,192) for x,z in ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))]
FAR=[(r*x,r*z) for r in (288,384) for x,z in ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))]
TOOLS=("_mortar","_hammer","_file","_wrench","_screwdriver","_wire_cutter","_saw","_mallet","_knife")


def refined(item):
    """Raw ore, or the crushed form that some hammers leave. Both smelt into the same metal."""
    return item.split(":")[-1].startswith(("raw_","crushed_"))


def trip_cost(survey,block):
    """Seconds per ore for a trip to the best known vein. Older bridges only report a distance."""
    distance,amount=survey["ores"][block],survey.get("amounts",{}).get(block)
    return distance if amount is None else round((40+12*distance)/min(64,max(1,amount)),2)


def is_ore(block,mineral):
    host=block.split(":")[-1].removesuffix("_ore")
    return block.endswith("_ore") and (host==mineral or any(host==rock+"_"+mineral for rock in ROCKS))


def powered(stations,kind):
    """The electric station of this kind, or None. Steam machines and plain names do not count."""
    station=stations.get(kind) if isinstance(stations,dict) else None
    return station if isinstance(station,dict) and station.get("electric") else None


def needs_table(recipe):
    return recipe["type"]==CRAFT and (len(recipe["in"])>4 or max(recipe.get("width",0),recipe.get("height",0))>2)


def output_count(recipe,target):
    return sum(p.get("count",0) for p in recipe["out"] if target in p.get("items",[]) and "chance" not in p)


def choose(part,stocks):
    ids=part.get("items",[])
    if not ids:
        raise Blocked("Unknown ingredient "+str(part))
    def score(key):
        cheap=key in ("gtceu:iron_mortar","gtceu:iron_hammer","gtceu:iron_file","gtceu:iron_wrench",
                      "gtceu:iron_wire_cutter","gtceu:iron_saw","gtceu:iron_knife","gtceu:iron_screwdriver","minecraft:stick",
                      "minecraft:cobblestone","minecraft:stone","minecraft:iron_ingot","gtceu:wood_mallet")
        wood=key.replace("_planks","_log")
        return (not bool(stocks[key]), -stocks[key], not cheap, not bool(stocks[wood]),
                key!="minecraft:oak_planks",key!="minecraft:oak_log",not key.startswith("minecraft:"))
    return min(ids,key=score)


def requirements(recipe,stocks):
    result=Counter()
    for part in recipe["in"]:
        if part.get("empty") or part.get("chance")==0 or "fluids" in part:
            continue
        item=choose(part,stocks)
        result[item]+=part.get("count",1)
    return result


MELTER,ASSEMBLER="gtceu:extractor","gtceu:assembler"
MELT=144  # One ingot in mB. Whole ingots leave nothing in the tank that would block the next liquid.


def melted(recipe,by_id):
    """The same recipe with its liquid metal as ingots, which the extractor next door melts. None when that does not work out."""
    liquid=[p for p in recipe["in"] if p.get("fluids")]
    if recipe["type"]!=ASSEMBLER or len(liquid)!=1: return None
    name,amount=liquid[0]["fluids"][0].split(":")[-1],liquid[0]["count"]
    source=by_id.get(f"{MELTER}/extract_{name}_ingot")
    if not source or amount%MELT or source["out"][0].get("count")!=MELT: return None
    item,count=source["in"][0]["items"][0],amount//MELT
    if any(item in p.get("items",[]) for p in recipe["in"]): return None
    return {**recipe,"in":[dict(items=[item],count=count) if p is liquid[0] else p for p in recipe["in"]],
            "melt":dict(item=item,count=count,eu=max((e.get("eu",0) for e in source.get("tickIn",[])),default=0),ticks=source["ticks"])}


class Graph:
    def __init__(self,data):
        self.by_item=defaultdict(list)
        self.by_fluid=defaultdict(list)
        self.by_id={}
        source={r["id"]:r for r in data["recipes"]}
        for recipe in data["recipes"]:
            recipe=melted(recipe,source) or recipe
            self.by_id[recipe["id"]]=recipe
            for output in recipe["out"]:
                for fluid in output.get("fluids",[]):
                    if "chance" not in output:
                        self.by_fluid[fluid].append(recipe)
                for item in output.get("items",[]):
                    if output_count(recipe,item)>0:
                        self.by_item[item].append(recipe)

    def favourite(self,key,stations=()):
        """The usual recipe. A powered bender or wiremill needs half the metal that hand tools do."""
        for kind,made,name in (("gtceu:bender","_plate","bend_{}_to_plate"),("gtceu:wiremill","_single_wire","mill_{}_wire")):
            if powered(stations,kind) and key.endswith(made):
                better=f"{kind}/"+name.format(key.split(":")[-1].removesuffix(made))
                if better in self.by_id: return better
        return PREFERRED.get(key)

    def options(self,key,stocks,stations=(),excluded=()):
        favourite=self.favourite(key,stations)
        def score(r):
            req=requirements(r,stocks)
            known=r["type"] in (CRAFT,SMELT) or r["type"] in stations
            preferred=r["id"]==(favourite or key)
            missing=sum((req-stocks).values())
            # Do not smelt an equipped pick for a nugget or recycle the next milestone for its parts.
            pinned=key in PREFERRED and key not in METALS
            return (not known and not preferred,pinned and not preferred,missing>0,not preferred,r["type"] not in stations,
                    any(k in r["id"] for k in ("_splitting","demagnetize_","_from_nuggets","_from_iron_block")),
                    r["type"]!=CRAFT,missing,len(req),r["id"])
        choices=[]
        by_hand=any(r["type"]==CRAFT and key in r["out"][0].get("items",[]) for r in self.by_item.get(key,[]))
        for r in self.by_item.get(key,[]):
            # The assembler is only for what a workbench cannot make.
            if r["type"]==ASSEMBLER and by_hand and powered(stations,ASSEMBLER) and r["id"]!=favourite: continue
            if r.get("melt") and powered(stations,ASSEMBLER) and not stations[ASSEMBLER].get("feeder"): continue
            if r["id"] in excluded or not r["in"] or key not in r["out"][0].get("items",[]): continue
            if any("unknown" in i or ("items" in i and not i["items"]) for i in r["in"]): continue
            if any(k in r["id"] for k in ("recycl","decompress","nugget_assembling","tiny_dust_assembling",
                                            "small_dust_assembling","disassembling")) and r["id"]!=favourite and requirements(r,stocks)-stocks:
                continue
            if any(key in i.get("items",[]) for i in r["in"]): continue
            station=powered(stations,r["type"])
            if station and (any("fluids" in i for i in r["in"]) or  # Nobody pipes fluids in yet.
                            any(e.get("eu",0)>station["volts"] for e in r.get("tickIn",[]))): continue
            choices.append(r)
        return sorted(choices,key=score)

    def ore_routes(self,target,survey,tier):
        """Join loaded block types against real raw-material smelting inputs, including host rock variants."""
        matches=[]
        for r in self.by_item.get(target,[]):
            if r["type"]!=SMELT or len(r["in"])!=1: continue
            for raw in r["in"][0].get("items",[]):
                name=raw.split(":")[-1]
                if not name.startswith("raw_"): continue
                mineral=name[4:]
                for ore in survey["ores"]:
                    if not is_ore(ore,mineral): continue
                    distance=trip_cost(survey,ore)
                    minimum=survey["tiers"].get(ore,5)
                    if minimum<=tier:
                        matches.append((distance,minimum,raw,ore,r))
        return sorted(matches,key=lambda row:row[:4])

    def expand(self,key,count,stocks,stations=(),limit=120):
        """Bounded bill of materials for one item or a dict of goals. Report infrastructure separately."""
        inventory=stocks.copy()
        raw=Counter()
        unresolved=Counter()
        jobs=[]
        tools=set()
        reusable=set()
        fluids=Counter()
        fixtures=set()
        catalysts=[]
        visited=0
        def visit(item,qty,trail):
            nonlocal visited
            held=min(inventory[item],qty)
            inventory[item]-=held
            qty-=held
            if qty<=0: return
            # Count the actual smelting yield of raw stock before planning another mining trip.
            if item in (*METALS,*GEMS):
                for r in self.by_item.get(item,()):
                    if r["type"]!=SMELT or len(r["in"])!=1: continue
                    ingredient=next((k for k in r["in"][0].get("items",())
                                     if inventory[k]>0 and refined(k)),None)
                    if not ingredient: continue
                    produced=output_count(r,item)
                    size=r["in"][0].get("count",1)
                    n=min(inventory[ingredient]//size,ceil(qty/produced))
                    if not n: continue
                    inventory[ingredient]-=size*n
                    qty-=produced*n
                    fixtures.add(FURNACE)
                    jobs.append(dict(item=item,recipe=r["id"],batches=n,made=produced*n,type=SMELT,
                                     station=FURNACE,process=[],power=[],ticks=r.get("ticks"),conditions=[]))
                    if qty<=0:
                        inventory[item]-=qty
                        return
            if item in HARVEST or item=="minecraft:water_bucket":
                raw[item]+=qty
                return
            if item in trail or visited>=limit or len(trail)>=24:
                unresolved[item]+=qty
                return
            visited+=1
            options=self.options(item,inventory,stations)
            if not options:
                unresolved[item]+=qty
                return
            recipe=options[0]
            produced=output_count(recipe,item)
            batches=ceil(qty/produced)
            if needs_table(recipe):
                fixtures.add(BENCH)
            elif recipe["type"]==SMELT:
                fixtures.add(FURNACE)
            elif recipe["type"]!=CRAFT:
                fixtures.add(recipe["type"])
            for part in recipe["in"]:
                if part.get("chance")==0:
                    catalysts.append(dict(station=recipe["type"],required=part))
                    for mold in part.get("items",[])[:1]:
                        if mold.endswith("_casting_mold") and mold not in reusable:
                            reusable.add(mold)
                            visit(mold,1,trail+(item,))
                elif part.get("fluids"):
                    fluids[part["fluids"][0]]+=part["count"]*batches
            for ingredient,n in requirements(recipe,inventory).items():
                if ingredient.endswith(TOOLS) and recipe["type"]==CRAFT:
                    if ingredient in tools: continue
                    tools.add(ingredient)
                    visit(ingredient,1,trail+(item,))
                else:
                    visit(ingredient,n*batches,trail+(item,))
            inventory[item]+=produced*batches-qty
            jobs.append(dict(item=item,recipe=recipe["id"],batches=batches,made=produced*batches,type=recipe["type"],
                station=BENCH if needs_table(recipe) else FURNACE if recipe["type"]==SMELT else recipe["type"],
                process=[i for i in recipe["in"] if i.get("fluids") or i.get("chance")==0],
                power=recipe.get("tickIn",[]),ticks=recipe.get("ticks"),conditions=recipe.get("conditions",[])))
        for goal,qty in (key.items() if isinstance(key,dict) else [(key,count)]):
            if goal.endswith("_casting_mold"):
                if goal in reusable: qty=max(0,qty-1)
                reusable.add(goal)
            if goal.endswith(TOOLS):
                if goal in tools: qty=max(0,qty-1)
                tools.add(goal)
            visit(goal,qty,())
        return dict(raw=raw,unresolved=unresolved,jobs=jobs,tool_estimate=sorted(tools),
                    stations=sorted(fixtures),catalysts=catalysts,fluid_demand_mb=fluids,
                    fluid_sources={f:[r["id"] for r in self.by_fluid[f][:12]] for f in fluids})


class Factory:
    def __init__(self,graph,driver,stations=None,book=None,advisor=None):
        self.graph=graph
        self.driver=driver
        self.stations=stations or {}
        self.book=book
        self.advisor=advisor
        self.home=None
        self.placed={}
        self.failed_sources=set()
        self.failed_ores={}  # Where each block gave nothing, by block ID.
        self.recovered=set()
        self.sources={}
        self.owned=False  # The base belongs to this run, so anything in its furnace is ours.
        # With a bridge that can sneak, hammers and spades do everything after the first iron.
        self.single="single" in getattr(driver,"features",())
        self.shovel=SPADE if self.single else SHOVEL
        self.scooped=[]  # River beds that gave nothing.
        self.barren={}  # Places without any usable clay, sand and so on, by block ID. These do not grow back.
        self.forget=lambda: None  # Saves both lists.
        self.finds=[]  # Scouted spots that paid off, latest first.
        self.tidy=None  # Called at the base to keep the bag from filling up.
        self.prepare={}  # Station type to a check that runs before each batch.
        self.suppliers={}
        self.restock=None
        self.parallel_smelts=None
        self.demand=Counter()
        self.outlook=Counter()  # Raw materials for the coming stages. Only used to size a trip.
        self.need=Counter()  # Amounts being collected right now, so they are not thrown out.
        self.claim=None  # Collects finished quest rewards.
        self.dry_drops=Counter()
        self.had_hammer=False
        self.spots={}  # Middle of the nearest chunk section that holds each ore.
        self.errand=False  # True while a machine runs for someone else. Its furnace is taken.
        self.remember=None  # Writes a survey into the notebook.
        self.recall=None  # Known places that match, nearest first.
        self.descend=None  # Takes a ladder shaft towards deep ore.
        self.pack=None  # Leaves crafting tools and clutter at the base before a haul.
        self.unpack=None  # Brings the crafting tools back.
        self.shed=None  # Throws out plain rock on the way.
        self.holdings=self.stock  # Everything owned, including what is in chests.
        self.hauling=self.outfitting=False

    def stock(self):
        return bag(self.driver.state())

    def workstation(self,block,trail):
        # The furnace bank also holds furnaces. Only look for the base's own ones.
        if self.home: self.driver.walk(self.home,recover=True)
        pos=self.driver.station(block)
        if not pos:
            self.ensure(block,1,trail)
            if self.home: self.driver.walk(self.home,recover=True)
            pos=self.driver.build(block)
        self.placed[block]=pos
        if not self.home:
            self.home=self.driver.state()["pos"]
        if self.tidy: self.tidy(trail=trail)
        return pos

    def trip(self,key,count,ahead=None):
        """How much to bring back. One long trip is cheaper than many short ones, as long as the bag has room."""
        if ahead is None: ahead=max(self.demand[key],self.outlook[key])
        if "longmine" not in self.driver.features: return max(count,min(8,ahead))
        free=36-sum(i["slot"]<36 for i in self.driver.state()["items"])
        if free<3: raise Blocked("Bag is full. Empty it at the base first.")
        if key in GEMS or refined(key): ahead=max(ahead,8)  # Never go down a mine for one or two.
        if key=="minecraft:coal": ahead=max(ahead,32)  # Everything burns it, and the plan does not count that.
        if key.endswith("_log"): ahead=max(ahead,32 if self.stock()[AXE] else 16)  # Plank fuel is not in the material plan.
        room=64*max(1,(free-4)//2)  # Rubble and byproducts need the other half.
        return max(count,min(ahead,room,(HAUL if self.hauls(key) else TRIP)*YIELD.get(key,1)))

    def hauls(self,key):
        """Whether a trip may take several mining commands. A short errand during a smelt must come back sooner."""
        return ({"longmine","loadout"}<=self.driver.features and not self.errand and
                not key.endswith("_log") and key not in ("minecraft:flint","gtceu:sticky_resin"))

    def outfit(self,blocks,trail):
        """Carry enough mining hammers for a long haul, as far as the iron already at the base allows."""
        if self.outfitting or not self.had_hammer or any(k=="minecraft:iron_ingot" or k in (HAMMER,*PICKS) for k in trail): return
        held=[row.get("left",HAMMER_USES) for row in self.driver.state()["items"] if row["item"]==HAMMER]
        more=min(4-len(held),ceil((blocks*PER_BLOCK-sum(held))/HAMMER_USES))
        owned=self.holdings()
        iron=owned["minecraft:iron_ingot"]+sum(owned[raw]*n for raw,n in self.iron_ores().items())
        # Keep some for a pickaxe, and for the crafting hammer in case it is worn out.
        more=min(more,(iron-3-6*(not owned["gtceu:iron_hammer"]))//12)
        if more<1: return
        print("Making",more,"spare mining hammers for",blocks,"blocks",flush=True)
        self.outfitting=True
        try: self.ensure(HAMMER,len(held)+more,trail)
        except Halt: raise
        except Blocked as e: print("Leaving with fewer hammers.",e,flush=True)
        finally: self.outfitting=False

    def gather(self,key,count,trail):
        before,self.hauling=self.hauling,self.hauling
        try: self.collect(key,count,trail)
        finally: self.hauling=before

    def collect(self,key,count,trail):
        ore,tier=self.sources.get(key,HARVEST.get(key,(None,0)))
        if not ore: raise Blocked("No harvest route for "+key)
        if self.claim:
            held=self.stock()[key]
            self.claim()
            if self.stock()[key]>held: return  # A quest just paid for it.
        if self.tidy: self.tidy(True,(*trail,key))
        blocks=min(HAUL,ceil(max(count,self.demand[key],self.outlook[key])/YIELD.get(key,1)))
        haul=self.hauls(key) and not self.hauling and blocks>=HAUL//8
        if ore.endswith("_ore"):  # Before choosing a place, because either can lead back to the base.
            self.spare(trail,WORN+blocks if haul else WORN)
            if "loadout" in self.driver.features: self.retool()
        if haul:
            if ore.endswith("_ore"): self.outfit(blocks,(*trail,key))
            if self.pack: self.pack((*trail,key))
            self.hauling=True  # The tools stay at the base until this trip is over.
        if ore=="minecraft:clay" and self.scoop(key,ore,count): return
        surveyed=ore.endswith("_ore") or self.driver.updated and ore in SURFACE
        if surveyed: ore,tier=self.locate(key,ore,tier)
        each=self.per_ore(key,ore)
        if self.descend and ore.endswith("_ore"):
            self.descend(ore,self.trip(key,ceil(count/each),ceil(max(self.demand[key],self.outlook[key])/each)),(*trail,key))
        if surveyed and self.astray(ore): ore,tier=self.locate(key,ore,tier)
        if tier:
            pick=self.digger(tier)
            if not pick:
                self.ensure(PICKS[tier-1],1,trail)
                return  # Making a pick may have led away from the ore.
            if "loadout" in self.driver.features: self.driver.do("loadout")
            else: self.driver.do("equip",item=pick)
        elif (self.stock()[self.shovel] or self.stock()[AXE]) and "loadout" in self.driver.features: self.driver.do("loadout")
        self.approach(ore)
        kinds={key,GEMS.get(key,key)}
        if key not in ("minecraft:flint","gtceu:sticky_resin"):
            count=self.trip(key,ceil(count/each),ceil(max(self.demand[key],self.outlook[key])/each))
        elif key=="gtceu:sticky_resin" and "longmine" in self.driver.features and not self.errand:
            # The walk to the trees takes a minute, a log one second. All of LV needs over 170 resin.
            count=max(count,GROVE,min(TRIP,ceil(max(self.demand[key],self.outlook[key]))))
        before=sum(self.stock()[k] for k in kinds)
        self.dig(ore,ceil(count/YIELD.get(key,1)),kinds,self.hauls(key))
        gain=sum(self.stock()[k] for k in kinds)-before
        if self.shed: self.shed()
        if gain>0:
            self.demand[key]-=gain*each
            self.outlook[key]-=gain*each
            self.dry_drops[key]=0
            return
        if key in ("minecraft:flint","gtceu:sticky_resin") and self.dry_drops[key]<5:
            self.dry_drops[key]+=1
            return
        if surveyed:
            self.failed_ores.setdefault(ore,[]).append(self.spots.get(ore) or self.driver.state()["pos"])
            self.forget()
            print(f"No {key} gained from {ore}. Looking for another source.",flush=True)
            return
        self.failed_sources.add(key)
        raise Depleted(key,f"No {key} gained from {ore}. Check tool, path and drops.")

    def scoop(self,key,ore,count):
        """Dig clay from a river bed nearby. False when there is none."""
        if "scoop" not in self.driver.features: return False
        river=self.look().get("river")
        if not river or any(dist(river["pos"][::2],p[::2])<=24 for p in self.scooped): return False
        x,_,z=river["pos"]
        before=self.stock()[key]
        try:
            self.driver.hop(x,z)
            self.driver.do("loadout")
            self.driver.do("scoop",block=ore,count=min(64,ceil(self.trip(key,count)/YIELD.get(key,1))))
        except Halt: raise
        except Blocked as e: print("Could not dig the river bed.",e,flush=True)
        gain=self.stock()[key]-before
        if self.shed: self.shed()
        if gain<=0:
            self.scooped.append(river["pos"])
            return False
        self.demand[key]-=gain
        self.outlook[key]-=gain
        return True

    def dig(self,ore,blocks,kinds,haul):
        """Stay at the vein for several mining commands. Stop when it runs dry or the bag fills up."""
        start=self.driver.state()["pos"]
        while True:
            leg=min(blocks,TRIP if "longmine" in self.driver.features else MINE_BATCH)
            before=sum(self.stock()[k] for k in kinds)
            self.driver.do("mine",block=ore,count=leg)
            # A river running into the hole stops Baritone for good. The clay is still there, so start again from the top.
            for _ in range(FLOODS if ore in SURFACE and "climb" in self.driver.features else 0):
                if sum(self.stock()[k] for k in kinds)>before or dist(self.driver.state()["pos"],start)<4: break
                if not self.driver.climb_out(start[0],start[2]): break
                self.driver.hop(start[0],start[2])
                print("The hole filled with water. Digging again.",flush=True)
                self.driver.do("mine",block=ore,count=leg)
            blocks-=leg
            if not haul or blocks<8: return
            try:
                if self.shed: self.shed()
                state=self.driver.state()
                if (sum(self.stock()[k] for k in kinds)-before<leg/4 or sum(i["slot"]<36 for i in state["items"])>28
                        or dist(state["pos"],start)>96 or self.fragile() or not self.digger(2)): return
                self.driver.do("loadout")  # The next hammer moves up when one breaks.
            except Halt: raise
            except Blocked as e:
                print("Ending the haul here.",e,flush=True)
                return

    def crowded(self):
        """Too few free slots to craft or fetch anything."""
        return sum(i["slot"]<36 for i in self.driver.state()["items"])>=33

    def fragile(self,uses=WORN):
        """True when one more long trip could break the only pickaxe."""
        if "patient" not in self.driver.features: return False
        stock=self.stock()
        if self.single and self.had_hammer:
            if stock[HAMMER]>1: return False
            backup=next((p for p in (PICKS[3],PICKS[2]) if stock[p]),None)
            if backup: return (self.driver.left(backup) or uses)<uses
            left=self.driver.left(HAMMER) if stock[HAMMER] else 0
            return left is not None and left<3*uses  # It takes nine blocks at a time.
        pick=next((p for p in reversed(PICKS) if stock[p]),None)
        left=pick and self.driver.left(pick)
        return left is not None and left<uses and stock[pick]<2

    def digger(self,tier=1):
        """The best held tool for ore of this tier, or None."""
        stock=self.stock()
        if self.single and stock[HAMMER] and tier<=3: return HAMMER
        return next((p for p in reversed(PICKS[tier-1:]) if stock[p]),None)

    def tier(self,stock):
        return max([3 if self.single and stock[HAMMER] else 0,*(i+1 for i,p in enumerate(PICKS) if stock[p])])

    def spare(self,trail,uses=WORN):
        """A pickaxe that breaks far below leaves the bot digging home by hand."""
        if not self.fragile(uses): return
        stock=self.stock()
        if self.single and self.had_hammer and self.digger(2):
            # Never another pickaxe. Without the iron for a hammer, go on with what is left.
            if HAMMER in trail or self.outfitting or (self.errand or "minecraft:iron_ingot" in trail) and stock["minecraft:iron_ingot"]<12: return
            if self.holdings()["minecraft:iron_ingot"]<12: return
            self.outfitting=True
            try: self.ensure(HAMMER,2,trail)
            except Halt: raise
            except Blocked as e: print("No spare hammer.",e,flush=True)
            finally: self.outfitting=False
            return
        pick=next(p for p in reversed(PICKS) if stock[p])
        if pick in trail or pick not in PICKS[1:3]: return
        material="minecraft:iron_ingot" if pick==PICKS[2] else "minecraft:cobblestone"
        if stock[material]<3 and self.errand: return  # Its furnace is taken.
        if stock[material]<3 and material in trail:
            # A trip for iron. Turn some of the ore in the bag into a pickaxe before going down again.
            if self.outfitting or sum(stock[i] for i in self.iron_ores())<3: return
            trail=()
        outfitting,self.outfitting=self.outfitting,True
        try: self.ensure(pick,2,trail)
        except Halt: raise
        except Blocked as e: print("No spare pickaxe.",e,flush=True)
        finally: self.outfitting=outfitting

    def iron_ores(self):
        """Raw and crushed ores that smelt into iron, with the yield of each."""
        return {raw:output_count(r,"minecraft:iron_ingot") for r in self.graph.by_item.get("minecraft:iron_ingot",[])
                if r["type"]==SMELT for raw in r["in"][0].get("items",[]) if refined(raw)}

    def astray(self,ore):
        """Did fetching ladders lead away from the ore that was just found?"""
        spot=self.spots.get(ore)
        return bool(spot) and dist(self.driver.state()["pos"][::2],spot[::2])>90

    def approach(self,ore):
        """Dig straight to the rich part of a vein. Baritone alone goes after the nearest scattered block."""
        spot=self.spots.get(ore)
        if spot and ore in SURFACE and self.driver.updated and dist(self.driver.state()["pos"][::2],spot[::2])>24:
            # The survey sees further than Baritone's search for blocks to mine.
            try: self.driver.hop(spot[0],spot[2])
            except Halt: raise
            except Blocked as e: print("Mining from here instead.",e,flush=True)
            return
        if "tunnel" not in self.driver.features or not spot or not ore.endswith("_ore"): return
        if not 20<dist(self.driver.state()["pos"],spot)<200: return
        try: self.driver.do("tunnel",**dict(zip("xyz",spot)))
        except Halt: raise
        except Blocked as e: print("Mining from here instead.",e,flush=True)

    def retool(self):
        """Replace a worn out hammer or shovel when the iron is already in the bag. Never start a trip for it."""
        if not self.had_hammer: return
        for tool,iron in ((HAMMER,12),(self.shovel,6 if self.single else 1),*(((AXE,5),) if "axe" in self.driver.features else ())):
            stock=self.stock()  # The tool before this one used some iron.
            if stock[tool]: continue
            # The crafting hammer and file wear out too. A plate takes two ingots.
            if tool!=SHOVEL: iron+=6*(not stock["gtceu:iron_hammer"])+4*(not stock["gtceu:iron_file"])
            wood=stock["minecraft:stick"]+2*stock["minecraft:oak_planks"]+8*stock["minecraft:oak_log"]
            if stock["minecraft:iron_ingot"]>=iron and wood>=4: self.ensure(tool)

    def look(self):
        survey=self.driver.do("survey")
        self.spots=survey.get("spots",{})
        if self.remember: self.remember(survey)
        return survey

    def search(self,match,surface=None):
        """Survey here, then walk a ring around the base until something matches. Rows are nearest first.
        For a surface block, skip places already searched and look further out in the end."""
        rows=match(self.look())
        if rows or not self.driver.updated or not self.home: return rows
        print("Nothing suitable loaded here. Scouting.",flush=True)
        known=self.recall(match) if self.recall else []
        if known: print("Known from before",known,flush=True)
        spots=[*known,*(f for f in self.finds if f not in known),*((self.home[0]+dx,self.home[2]+dz) for dx,dz in (SPOTS+FAR if surface else SPOTS))]
        barren=self.barren.setdefault(surface,[]) if surface else []
        for x,z in spots:
            if any(dist((x,z),b)<=24 for b in barren): continue
            try: self.driver.hop(x,z)
            except Halt: raise
            except Blocked as e: print("Scouting detour.",e,flush=True)
            rows=match(self.look())
            if rows:
                if (x,z) in self.finds: self.finds.remove((x,z))
                self.finds.insert(0,(x,z))
                return rows
            if surface and dist(self.driver.state()["pos"][::2],(x,z))<=16:
                barren.append([x,z])
                self.forget()
        self.driver.walk(self.home,recover=True)
        return []

    def per_ore(self,key,ore):
        """GregTech ore of a gem drops a raw form that smelts into several. Two coal, five redstone."""
        if key not in GEMS or not ore.startswith("gtceu:"): return 1
        return next((output_count(r,key) for r in self.graph.by_item.get(key,[])
                     if r["type"]==SMELT and GEMS[key] in r["in"][0].get("items",[])),1)

    def useless(self,survey,ore):
        """True where this block gave nothing before. The same block in another place is worth a try."""
        failed=self.failed_ores.get(ore)
        spot=survey.get("spots",{}).get(ore)
        return bool(failed) and (not spot or any(dist(spot[::2],f[::2])<=40 for f in failed))

    def visible(self,survey,base,mineral):
        """Loaded blocks that give this mineral as (distance, block, tier), nearest first."""
        return sorted((trip_cost(survey,block),block,survey["tiers"].get(block,5)) for block in survey["ores"]
                      if not self.useless(survey,block) and (base in SURFACE or survey["tiers"].get(block,5)<=4) and
                      (is_ore(block,mineral) if base.endswith("_ore") else block==base))

    def in_sight(self,survey,stock):
        """Raw materials the coming stages need that are loaded here, as (distance, key, amount), nearest first."""
        rows=[]
        tier=self.tier(stock)
        for key,n in self.outlook.items():
            if key in METALS:
                for distance,minimum,raw,ore,r in self.graph.ore_routes(key,survey,tier):
                    if self.useless(survey,ore): continue
                    self.sources.setdefault(raw,(ore,minimum))
                    rows.append((distance,raw,ceil(n/output_count(r,key))-stock[raw]))
                    break
            elif key in HARVEST and key not in ("minecraft:flint","gtceu:sticky_resin","minecraft:cobblestone"):
                base=HARVEST[key][0]
                found=[row for row in self.visible(survey,base,base.split(":")[-1].removesuffix("_ore")) if row[2]<=tier or base in SURFACE]
                if found: rows.append((found[0][0],key,ceil(n/self.per_ore(key,found[0][1]))-stock[GEMS.get(key,"")]))
        return sorted(row for row in rows if row[2]>=6)

    def locate(self,key,base,tier):
        """Pick a loaded block for this resource. Never send Baritone after something it cannot see."""
        name=key.split(":")[-1]
        mineral=name[4:] if name.startswith("raw_") else base.split(":")[-1].removesuffix("_ore")
        rows=self.search(lambda survey: self.visible(survey,base,mineral),base if base in SURFACE else None)
        if not rows:
            if not self.sources.pop(key,None): self.failed_sources.add(key)
            raise Depleted(key,f"No loaded source of {key}. Move the base or scout by hand.")
        return rows[0][1],max(tier,rows[0][2]) if tier else 0

    @staticmethod
    def fuel(ticks,spare,product=None):
        """Pick a held fuel that covers the whole load, else plan on planks."""
        ticks+=20  # An exact fit can lose a tick to an earlier interruption. Spare fuel is counted next time.
        for item,burn in BURN.items():
            if item!=product and spare[item]*burn>=ticks: return item,ceil(ticks/burn)
        item="minecraft:oak_planks"
        return item,ceil(ticks/BURN[item])

    def ensure(self,key,count=1,trail=()):
        if key in trail or len(trail)>24:
            raise Blocked("Dependency cycle or depth limit at "+key)
        path=trail+(key,)
        self.need[key]=max(self.need[key],count)
        if self.restock and self.stock()[key]<count:
            self.restock(key,count)
        if key in (*METALS,"gtceu:steel_ingot") and self.stock()[key]<count:
            count=max(count,min(self.demand[key],SMELT_BATCH))
        while (have:=self.stock()[key])<count:
            if self.restock:
                before=self.stock()
                self.restock(key,count)
                if self.stock()!=before: continue
                if self.unpack and self.home and self.crowded() and self.holdings()[key]>have:
                    self.tidy(True,path)  # It lies in a chest, but the bag had no room for it.
                    if not self.crowded(): self.restock(key,count)
                    if self.stock()[key]>have: continue
            if key in self.suppliers:
                self.suppliers[key](count)
                if self.stock()[key]<=have: raise Blocked("No gain from supplier for "+key)
                continue
            inputs={i for r in self.graph.by_item.get(key,[]) if r["type"]==SMELT
                    for part in r["in"] for i in part.get("items",[])}
            if inputs and key not in self.recovered:
                # An earlier run may have stopped mid-smelt. Count that before looking for more ore.
                self.recovered.add(key)
                furnace=self.driver.station(FURNACE)
                if furnace:
                    self.driver.reclaim(furnace,key,None if self.owned else inputs)
                    continue
            if (key in HARVEST or key in self.sources) and not self.stock()[GEMS.get(key,"")]:
                self.gather(key,count-have,path)
                continue
            if self.unpack and not self.hauling and key not in METALS and key not in GEMS: self.unpack()
            inv=self.stock()
            routed=set()
            # Heating three boilers for a few plates takes longer than hammering them.
            by_hand=count-have<HANDFUL and key.endswith(("_plate","_single_wire"))
            stations={k:s for k,s in self.stations.items() if not (by_hand and powered(self.stations,k))}
            candidates=self.graph.options(key,inv,stations)
            preferred=self.graph.by_id.get(self.graph.favourite(key,stations))
            if preferred and preferred["type"] not in (CRAFT,SMELT,*self.stations) and not any(
                    r["type"] in (CRAFT,SMELT,*self.stations) and not (requirements(r,inv)-inv) for r in candidates):
                raise Blocked(f"Need a working {preferred['type']} station for {key}. Check --layout and its inputs.")
            candidates=[r for r in candidates if r["type"] in (CRAFT,SMELT) or r["type"] in stations]
            candidates=[r for r in candidates if not (set(requirements(r,inv)) & (set(path)|self.failed_sources))]
            if key in METALS and not any(
                    not (requirements(r,inv)-inv) for r in candidates):
                if self.tier(inv)<2:
                    self.ensure(PICKS[1],1,path)
                inv=self.stock()
                tier=self.tier(inv)
                routes=self.search(lambda survey: [row for row in self.graph.ore_routes(key,survey,tier)
                                                   if not self.useless(survey,row[3])])
                if not routes:
                    raise Blocked(f"No suitable loaded ore for {key} with pick tier {tier}. Scout another area.")
                candidates=[]
                for _,minimum,raw,ore,recipe in routes:
                    routed.add(raw)
                    if raw not in self.sources:
                        self.sources[raw]=(ore,minimum)
                    if recipe not in candidates: candidates.append(recipe)
            if not candidates:
                options=self.graph.options(key,inv,self.stations)
                station=options[0]["type"] if options else "no supported recipe"
                raise Blocked(f"Missing production route for {key} ({station})")
            if self.advisor and self.advisor.mode=="recipes":
                hints=self.book.search(key,2) if self.book else []
                candidates=self.advisor.rank(key,candidates,inv,hints)
            r=candidates[0]
            station=self.stations.get(r["type"])
            def tend():
                self.prepare[r["type"]](r,1)
                if station.get("electric"): self.driver.walk(station["stand"],recover=True)  # Out of reach from the boilers.
            if r["type"] not in self.prepare: tend=None
            molds=[p["items"][0] for p in r["in"] if p.get("chance")==0 and p.get("items")
                   and p["items"][0].endswith("_casting_mold")]
            if needs_table(r):
                self.workstation(BENCH,path)
            if r["type"]==SMELT:
                station={"block":FURNACE,"pos":self.workstation(FURNACE,path)}
                self.driver.reclaim(station["pos"],key,None if self.owned else inputs)
                if self.stock()[key]>=count: continue
                have=self.stock()[key]
                if self.parallel_smelts and self.parallel_smelts(r,key,count-have,path):
                    if self.stock()[key]<=have: raise Blocked("Parallel smelt returned no "+key)
                    continue
            elif station and station.get("own"):
                if self.home: self.driver.walk(station.get("stand",self.home),recover=True)
                self.driver.settle(station["pos"],tend)
                self.driver.reclaim(station["pos"],key,{i for p in r["in"] for i in p.get("items",[])})
                if self.stock()[key]>=count: continue
                have=self.stock()[key]
                if station.get("molds"):
                    for entry in self.driver.port("inspect",station["pos"],"up")["items"]:
                        if entry["item"].endswith("_casting_mold") and entry["extractable"]:
                            self.driver.transfer("extract",station["pos"],"up",entry["item"],entry["count"])
                    for mold in molds: self.ensure(mold,1,path)
            one=requirements(r,self.stock())
            batches,fuel,fuel_count=1,None,0
            crafts=ceil((count-have)/output_count(r,key))
            if r["type"]==CRAFT and crafts>1 and self.restock and not self.crowded():
                # Opening the chest takes three seconds, a craft half a second. So bring enough for the whole row.
                away=self.holdings()
                for item,n in one.items():
                    short=self.stock()[item]<n
                    if short and not item.endswith(TOOLS): self.restock(item,min(64,n*crafts,away[item]))
            # Recheck after every dependency. A shared intermediate may consume an earlier input.
            try:
                for _ in range(12):
                    req=one.copy()
                    size=SMELT_BATCH if r["type"]==SMELT else (station or {}).get("batch",1)
                    if size>1:
                        # Load what is already owned together. Never demand a full batch. Chests count too,
                        # or a stock put away before a haul would go in one piece at a time.
                        inv=self.holdings() if (station or {}).get("own") or r["type"]==SMELT else self.stock()
                        batches=max(1,min(size,ceil((count-have)/output_count(r,key)),
                                          *(inv[i]//n for i,n in one.items())))
                        # Steam for one large load costs no more than for two small ones.
                        if batches<size and (station or {}).get("own"):
                            batches=max(batches,self.makeable(one,min(size,ceil((count-have)/output_count(r,key)))))
                        if key=="gtceu:steel_ingot" and self.demand[key]>0 or (station or {}).get("electric"):
                            batches=min(size,ceil((count-have)/output_count(r,key)))
                        req=Counter({i:n*batches for i,n in one.items()})
                    if r["type"]==SMELT:
                        fuel,fuel_count=self.fuel(batches*r.get("ticks",200),inv-req,key)
                        req[fuel]+=fuel_count
                    missing=req-self.stock()
                    if not missing: break
                    row=1  # How many crafts to order parts for. A machine should not run once for each of them.
                    if r["type"]==CRAFT and crafts>1 and self.restock and not self.crowded():
                        row=self.makeable({i:n for i,n in one.items() if not i.endswith(TOOLS)},min(crafts,16))
                    # Build circuits before accumulating the other machine parts in the 36-slot bag.
                    for item in sorted(missing,key=lambda k:k!="gtceu:basic_electronic_circuit"):
                        needed=req[item]
                        if not item.endswith(TOOLS): needed=max(needed,min(64,needed*row))
                        if item in self.sources:
                            # Fetch ore for every ingot still to come, not only for this load.
                            ahead=ceil(max(count-have,self.demand[key],self.outlook[key])/output_count(r,key))
                            needed=self.trip(item,needed,ahead)
                            self.outlook[item]=max(self.outlook[item],needed)
                        self.ensure(item,needed,path)
            except Depleted as failure:
                if failure.key not in routed: raise
                print("Trying another source.",failure,flush=True)
                continue
            if req-self.stock(): raise Blocked("Ingredients competing for the same stock")
            if r["type"]==CRAFT:
                if needs_table(r): self.workstation(BENCH,(*path,*req))
                if self.unpack and self.home and not self.errand and self.crowded():
                    self.tidy(True,(*path,*req))
                if req-self.stock(): continue
                have=self.stock()[key]  # Fetching a part can put some of this in a chest.
                self.driver.do("craft",recipe=r["id"])
                self.outlook[key]-=output_count(r,key)
            else:
                if fuel: req[fuel]-=fuel_count
                if station.get("molds") and any(not self.stock()[m] for m in molds):
                    for mold in molds: self.ensure(mold,1,path)  # Put away while the ingredients came in.
                    if +req-self.stock(): continue
                if self.home and r["type"]==SMELT: self.driver.walk(self.home,recover=True)
                if "stand" in station: self.driver.walk(station["stand"],recover=bool(station.get("own")))
                if r["type"] in self.prepare:
                    self.prepare[r["type"]](r,batches)
                    if +req-self.stock(): continue  # Work done while steam built up used an ingredient.
                    if "stand" in station: self.driver.walk(station["stand"],recover=bool(station.get("own")))
                if station.get("molds"):
                    for mold in molds: self.driver.transfer("insert",station["pos"],"up",mold,1)
                if key not in GEMS: self.outlook[key]-=batches*output_count(r,key)  # On its way.
                made=self.driver.process(r,station,+req,key,fuel,batches,fuel_count,tend)
                if station.get("molds"):
                    for mold in molds: self.driver.transfer("extract",station["pos"],"up",mold,1)
            # Work done while the machine ran may have used some of this, so count what came out.
            gain=self.stock()[key]-have if r["type"]==CRAFT else made
            if key not in GEMS: self.demand[key]-=gain
            if gain<=0:
                raise Blocked("No net inventory gain from "+r["id"])

    def makeable(self,one,most):
        """Batches covered by what is owned, counting parts that can still be made from it without a trip."""
        owned=self.holdings()
        low,high=1,most
        while low<high:
            n=(low+high+1)//2
            plan=self.graph.expand({i:k*n for i,k in one.items()},1,owned,self.stations)
            if plan["unresolved"] or plan["raw"]: high=n-1
            else: low=n
        return low

    def bulk(self,goals):
        """Make goals from the bottom up. Gather whole totals first instead of one ingredient per trip."""
        if self.unpack: self.unpack()  # Or the plan would make every tool again.
        plan=self.graph.expand(goals,1,self.stock(),self.stations,limit=600)
        blocked={k:n for k,n in plan["unresolved"].items() if k not in METALS and not k.split(":")[-1].startswith("raw_")}
        if blocked: raise Blocked("No route yet for "+", ".join(f"{n} {k}" for k,n in blocked.items()))
        metals=Counter()
        for job in plan["jobs"]:
            if job["item"] in METALS: metals[job["item"]]+=job["made"]
        burn=sum(j["batches"]*200 for j in plan["jobs"] if j["type"]==SMELT)
        raw=Counter({k:n for k,n in plan["raw"].items() if not k.split(":")[-1].startswith("raw_")})
        held=sum(self.stock()[k]*n for k,n in BURN.items())
        if burn>held: self.stoke(burn-held,raw)
        # Fix the targets now. Work done while a furnace runs may already cover part of a later one.
        start=self.stock()
        for key,n in raw.items(): self.ensure(key,start[key]+n)
        for key,n in metals.items(): self.ensure(key,start[key]+n)
        for job in plan["jobs"]:
            if job["item"] not in metals: self.ensure(job["item"],self.stock()[job["item"]]+job["made"])
        for key,n in goals.items(): self.ensure(key,n)

    def batch(self,goals):
        """Like bulk, but counts what is in the chests, brings each metal in one go and makes every part once."""
        if self.unpack: self.unpack()
        plan=self.graph.expand(goals,1,self.holdings(),self.stations,limit=600)
        blocked={k:n for k,n in plan["unresolved"].items() if k not in METALS and not k.split(":")[-1].startswith("raw_")}
        if blocked: raise Blocked("No route yet for "+", ".join(f"{n} {k}" for k,n in blocked.items()))
        made,used=Counter(),Counter()
        for job in plan["jobs"]:
            if job["item"] in METALS: continue  # Getting metal has its own logic.
            made[job["item"]]+=job["made"]
            for item,n in requirements(self.graph.by_id[job["recipe"]],self.holdings()+made).items():
                if not item.endswith(TOOLS): used[item]+=n*job["batches"]
        # Trips first. Metal taken out before one only goes back into the chests.
        used.pop("minecraft:water_bucket",None)  # Fetched two at a time, when needed.
        for item,n in sorted(used.items(),key=lambda row: self.holdings()[row[0]]>=row[1]):
            if item not in made: self.ensure(item,n)
        # A part comes after everything it is made of, so making the whole total at its first turn is safe.
        for item,n in made.items():
            if self.unpack and self.home and self.crowded():
                self.tidy(True,(item,*(i for job in plan["jobs"] if job["item"]==item
                                       for i in requirements(self.graph.by_id[job["recipe"]],self.stock()))))
            self.ensure(item,self.stock()[item]+n)
        for item,n in goals.items(): self.ensure(item,n)

    def stoke(self,ticks,raw):
        """Bring coal for a long smelt when some is known nearby, otherwise plan on oak planks."""
        try:
            if "minecraft:coal" in self.failed_sources: raise Depleted("minecraft:coal","Already looked for coal.")
            self.ensure("minecraft:coal",self.stock()["minecraft:coal"]+ceil(ticks/1600))
        except Halt: raise
        except Blocked as e:
            print("No coal, using planks.",e,flush=True)
            raw["minecraft:oak_log"]+=ceil(ticks/1200)

    def campaign(self,through):
        for stage,goals in MILESTONES.items():
            for goal in goals:
                print("Milestone",stage,goal,flush=True)
                if goal in self.placed or self.driver.station(goal): continue
                self.ensure(goal)
                if goal in (FURNACE,"gtceu:lp_steam_solid_boiler","gtceu:lp_steam_alloy_smelter",
                            "gtceu:lp_steam_macerator","gtceu:lv_macerator","gtceu:mv_macerator","gtceu:hv_macerator"):
                    self.workstation(goal,())
            if stage==through: return
