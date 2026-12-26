"""Plan against the live pack, including ingredient alternatives, machine inputs and byproducts."""
from collections import Counter, defaultdict
from math import ceil, dist, inf, log
import sys
import time
from runner import Astray, Blocked, Depleted, Halt, Left, bag, burns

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
    "gtceu:sticky_resin":("gtceu:rubber_log",0),"gtceu:rubber_log":("gtceu:rubber_log",0),
    "gtceu:raw_sulfur":("gtceu:sulfur_ore",1),
    "gtceu:raw_sapphire":("gtceu:sapphire_ore",2),
    "gtceu:raw_bauxite":("gtceu:bauxite_ore",1),
    "gtceu:raw_realgar":("gtceu:realgar_ore",2),
    "gtceu:raw_quartzite":("gtceu:quartzite_ore",3),"gtceu:raw_emerald":("gtceu:emerald_ore",3),
    "minecraft:redstone":("minecraft:redstone_ore",3),
    "minecraft:diamond":("minecraft:diamond_ore",3),
    "minecraft:raw_gold":("minecraft:gold_ore",3),
    "minecraft:raw_iron":("minecraft:iron_ore",2),
    "minecraft:raw_copper":("minecraft:copper_ore",2),
})
for mineral in ("tin","cassiterite","cassiterite_sand","magnetite","chalcopyrite","malachite","tetrahedrite",
                "hematite","limonite","galena","lead","sphalerite","silver","nickel","bauxite","pyrite","cinnabar","ruby","pyrolusite","almandine","vanadium_magnetite"):
    HARVEST["gtceu:raw_"+mineral]=("gtceu:"+mineral+"_ore",3)

MILESTONES={
    "tools":[PICKS[0],PICKS[1],FURNACE,PICKS[2]],
    "bronze":["gtceu:bronze_ingot"],
    "steam":["gtceu:lp_steam_solid_boiler","gtceu:lp_steam_compressor","gtceu:primitive_blast_furnace",
             "gtceu:steel_ingot","gtceu:lp_steam_alloy_smelter","gtceu:lp_steam_macerator"],
    "lv":["gtceu:basic_electronic_circuit","gtceu:lv_machine_hull","gtceu:lv_steam_turbine",
          "gtceu:lv_macerator","gtceu:electric_blast_furnace"],
    "mv":["gtceu:good_electronic_circuit","gtceu:aluminium_ingot","gtceu:mv_machine_hull","gtceu:mv_macerator"],
    "hv":["gtceu:stainless_steel_ingot","gtceu:advanced_integrated_circuit"],  # The Survival run ends here.
    "hv machines":["gtceu:hv_machine_hull","gtceu:hv_macerator"],
    "ae2":["ae2:energy_acceptor","ae2:controller","ae2:drive","ae2:item_storage_cell_1k","ae2:crafting_terminal"],
}
# By-products that are worth running a machine for. Everything else that only comes with some chance does not count.
RARE={"gtceu:gallium_dust":"gtceu:thermal_centrifuge/centrifuge_sphalerite_crushed_ore_to_refined_ore",
      "gtceu:flawless_emerald_gem":"gtceu:sifter/sift_emerald_purified_ore_to_gems"}  # A low macerator has no slot for them.
PREFERRED={
    **{f"gtceu:{m}_rod":f"gtceu:shaped/stick_{m}" for m in ("bronze","invar")},
    "gtceu:lv_input_hatch":"gtceu:assembler/fluid_hatch_lv_glue",
    "gtceu:lv_output_hatch":"gtceu:shaped/fluid_hatch_input_to_output_1",
    "gtceu:steam_input_bus":"gtceu:shaped/steam_input_bus",
    "gtceu:steam_output_bus":"gtceu:shaped/steam_output_bus",
    "gtceu:potin_dust":"gtceu:shapeless/potin_dust",
    "gtceu:potin_ingot":"gtceu:smelting/smelt_dust_potin_to_ingot",
    "gtceu:lv_input_bus":"gtceu:assembler/item_import_bus_lv_glue",
    "gtceu:lv_output_bus":"gtceu:shaped/item_bus_input_to_output_1",
    "minecraft:iron_ingot":"minecraft:iron_ingot_from_smelting_raw_iron",
    "minecraft:copper_ingot":"minecraft:copper_ingot_from_smelting_raw_copper",
    "gtceu:tin_ingot":"gtceu:smelting/smelt_raw_tin_ore_to_ingot",
    "gtceu:bronze_ingot":"gtceu:smelting/smelt_dust_bronze_to_ingot",
    "gtceu:bronze_dust":"gtceu:shapeless/dust_bronze",
    "gtceu:tin_dust":"gtceu:shaped/mortar_grind_tin",
    "gtceu:lead_dust":"gtceu:shaped/mortar_grind_lead",
    "gtceu:lead_ingot":"gtceu:smelting/smelt_raw_lead_ore_to_ingot",
    "gtceu:copper_dust":"gtceu:shaped/mortar_grind_copper",
    "minecraft:stick":"minecraft:stick",
    "gtceu:steel_ingot":"gtceu:primitive_blast_furnace/steel_from_coal_gem",
    "gtceu:firebrick":"gtceu:smelting/fireclay_brick",
    "gtceu:coke_oven_brick":"gtceu:alloy_smelter/coke_oven_brick",
    "gtceu:fireclay_dust":"gtceu:shapeless/fireclay_dust",
    "gtceu:brick_dust":"gtceu:shapeless/brick_block_to_dust",
    "gtceu:clay_dust":"gtceu:shapeless/clay_block_to_dust",
    # Three nuggets from a sapphire for 100 EU/t. That needs no electrolyzer, no oxygen and less power than blasting the dust.
    "gtceu:aluminium_ingot":"gtceu:shaped/nugget_assembling_aluminium",
    "gtceu:aluminium_nugget":"gtceu:electric_blast_furnace/aluminium_from_sapphire_gem",
    "gtceu:sapphire_gem":"gtceu:smelting/smelt_raw_sapphire_ore_to_ingot",
    # Diodes for MV circuits. All of MV needs a single dust of gallium.
    **RARE,
    "gtceu:crushed_sphalerite_ore":"gtceu:macerator/macerate_raw_sphalerite_ore_to_crushed_ore",
    "gtceu:realgar_gem":"gtceu:smelting/smelt_raw_realgar_ore_to_ingot",
    "gtceu:realgar_dust":"gtceu:macerator/macerate_realgar_gem",
    "gtceu:arsenic_dust":"gtceu:centrifuge/decomposition_centrifuging__realgar",
    "gtceu:gallium_arsenide_dust":"gtceu:mixer/gallium_arsenide",
    "gtceu:small_gallium_arsenide_dust":"gtceu:shaped/small_dust_disassembling_gallium_arsenide",
    "gtceu:diode":"gtceu:assembler/diode_glass",
    "gtceu:phenolic_circuit_board":"gtceu:assembler/phenolic_board",
    "gtceu:phenolic_printed_circuit_board":"gtceu:shaped/good_circuit_board",
    "gtceu:silver_ingot":"gtceu:smelting/smelt_raw_silver_ore_to_ingot",
    # The emitter of the circuit assembler. Other ways to these go through a laser engraver or grind up covers.
    "gtceu:quartzite_gem":"gtceu:smelting/smelt_raw_quartzite_ore_to_ingot",
    "gtceu:zinc_ingot":"gtceu:smelting/smelt_raw_sphalerite_ore_to_ingot",
    "gtceu:brass_ingot":"gtceu:alloy_smelter/copper_ingot_and_zinc_ingot_into_brass",
    "gtceu:brass_rod":"gtceu:shaped/stick_brass",
    "gtceu:stainless_steel_ingot":"gtceu:electric_blast_furnace/blast_stainless_steel",
    # The first chips. Silicon comes from garnets, and one emerald of the laser engraver out of a sieve.
    "gtceu:silicon_dust":"gtceu:electrolyzer/decomposition_electrolyzing_almandine",
    "gtceu:almandine_dust":"gtceu:macerator/macerate_almandine_gem",
    "gtceu:sapphire_dust":"gtceu:macerator/macerate_sapphire_gem",
    "gtceu:aluminium_dust":"gtceu:electrolyzer/decomposition_electrolyzing_almandine",
    "gtceu:almandine_gem":"gtceu:smelting/smelt_raw_almandine_ore_to_ingot",
    "gtceu:silicon_boule":"gtceu:electric_blast_furnace/silicon_boule",
    "gtceu:silicon_wafer":"gtceu:cutter/cut_silicon_boule_water",
    "gtceu:ulpic_wafer":"gtceu:laser_engraver/engrave_ulpic_silicon",
    "gtceu:ulpic_chip":"gtceu:cutter/cut_ulpic_water",
    "gtceu:ilc_wafer":"gtceu:laser_engraver/engrave_ilc_silicon",
    "gtceu:ilc_chip":"gtceu:cutter/cut_ilc_water",
    "gtceu:ram_wafer":"gtceu:laser_engraver/engrave_ram_silicon",
    "gtceu:ram_chip":"gtceu:cutter/cut_ram_water",
    "gtceu:sapphire_lens":"gtceu:lathe/lathe_sapphire_plate_to_lens",
    "gtceu:sapphire_plate":"gtceu:cutter/cut_sapphire_block_to_plate_water",
    "gtceu:ruby_lens":"gtceu:lathe/lathe_ruby_plate_to_lens",
    "gtceu:ruby_plate":"gtceu:cutter/cut_ruby_block_to_plate_water",
    "gtceu:emerald_lens":"gtceu:lathe/lathe_emerald_plate_to_lens",
    "gtceu:emerald_plate":"gtceu:cutter/cut_emerald_block_to_plate_water",
    "minecraft:emerald":"gtceu:smelting/smelt_raw_emerald_ore_to_ingot",
    "gtceu:purified_emerald_ore":"gtceu:ore_washer/wash_emerald_crushed_ore_to_purified_ore_fast",
    "gtceu:crushed_emerald_ore":"gtceu:macerator/macerate_raw_emerald_ore_to_crushed_ore",
    "gtceu:electrum_ingot":"gtceu:alloy_smelter/gold_ingot_and_silver_ingot_into_electrum",
    "gtceu:mv_emitter":"gtceu:shaped/emitter_mv",
    "gtceu:mv_voltage_coil":"gtceu:assembler/voltage_coil_mv",
    "gtceu:mv_energy_input_hatch":"gtceu:shaped/energy_hatch_mv",
    "gtceu:vanadium_steel_ingot":"gtceu:electric_blast_furnace/blast_vanadium_steel",
    "gtceu:vanadium_steel_dust":"gtceu:mixer/vanadiumsteel",
    "gtceu:vanadium_dust":"gtceu:centrifuge/decomposition_centrifuging__vanadium_magnetite",
    "gtceu:vanadium_magnetite_dust":"gtceu:smelting/smelt_raw_vanadium_magnetite_ore_to_ingot",
    "gtceu:vanadium_steel_buzz_saw_blade":"gtceu:shaped/buzzsaw_blade_vanadium_steel",
    "gtceu:steel_dust":"gtceu:macerator/macerate_steel_ingot",
    # Stainless steel. Raw pyrolusite smelts straight into manganese, but chromium has to be split off rubies.
    "gtceu:stainless_steel_dust":"gtceu:mixer/stainless_steel_from_elements",
    "gtceu:chromium_dust":"gtceu:electrolyzer/decomposition_electrolyzing_ruby",
    "gtceu:manganese_dust":"gtceu:macerator/macerate_manganese_ingot",
    "gtceu:manganese_ingot":"gtceu:smelting/smelt_raw_pyrolusite_ore_to_ingot",
    "gtceu:nickel_dust":"gtceu:macerator/macerate_nickel_ingot",
    "gtceu:ruby_dust":"gtceu:macerator/macerate_ruby_gem",
    "gtceu:ruby_gem":"gtceu:smelting/smelt_raw_ruby_ore_to_ingot",
    # Plastic and annealed copper, for the circuits and hulls of HV.
    "~gtceu:polyethylene":"gtceu:chemical_reactor/polyethylene_from_oxygen",
    "~gtceu:ethylene":"gtceu:distillery/distill_severely_steam_cracked_naphtha_to_ethylene",
    "~gtceu:severely_steam_cracked_naphtha":"gtceu:chemical_reactor/severely_steam_crack_naphtha",
    "gtceu:graphite_dust":"gtceu:smelting/smelt_raw_graphite_ore_to_ingot",
    "gtceu:annealed_copper_ingot":"gtceu:arc_furnace/arc_copper_ingot",
    "gtceu:transistor":"gtceu:assembler/transistor",
    "gtceu:silicon_ingot":"gtceu:chemical_bath/silicon_cool_down",
    "gtceu:hot_silicon_ingot":"gtceu:electric_blast_furnace/blast_silicon",
    # Hotter coils for the blast furnace. Silicon needs 2273 degrees and cupronickel ends at 1800.
    "gtceu:kanthal_coil_block":"gtceu:assembler/coil_kanthal",
    "gtceu:kanthal_double_wire":"gtceu:wiremill/mill_kanthal_wire_2",
    "gtceu:kanthal_ingot":"gtceu:chemical_bath/kanthal_cool_down",
    "gtceu:hot_kanthal_ingot":"gtceu:electric_blast_furnace/blast_kanthal",
    "gtceu:kanthal_dust":"gtceu:mixer/kanthal",
    "gtceu:hv_machine_hull":"gtceu:assembler/hull_hv",
    "gtceu:resistor":"gtceu:shaped/resistor_wire",
    "gtceu:coal_dust":"gtceu:shaped/gem_to_dust_coal_gem",
    "gtceu:glass_dust":"gtceu:shapeless/glass_dust_flint",
    "gtceu:quartz_sand_dust":"gtceu:shaped/quartz_sand",
    "gtceu:paper_dust":"gtceu:shaped/paper_dust",
    "gtceu:invar_ingot":"gtceu:alloy_smelter/iron_ingot_and_nickel_ingot_into_invar",
    "gtceu:nickel_ingot":"gtceu:smelting/smelt_raw_nickel_ore_to_ingot",
    "gtceu:cupronickel_ingot":"gtceu:alloy_smelter/copper_ingot_and_nickel_ingot_into_cupronickel",
    "gtceu:tin_alloy_ingot":"gtceu:alloy_smelter/iron_ingot_and_tin_ingot_into_tin_alloy",
    "gtceu:fluid_cell":"gtceu:bender/fluid_cell_steel",  # Two of the others take plastics that come much later.
    "gtceu:maintenance_hatch":"gtceu:assembler/maintenance_hatch",
    "gtceu:tiny_flint_dust":"gtceu:shaped/tiny_dust_disassembling_flint",
    "gtceu:wood_dust":"gtceu:macerator/macerate_logs",  # Six from a log in 7.5 s. Planks take 5 s for each one.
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
BURN={"minecraft:coal":1600,"minecraft:charcoal":1600,**{w+"_planks":300 for w in WOOD}}  # Graph adds the other woods of the pack.
SMELT_BATCH=8
METAL_LOT,METAL_ROOM=64,20  # Of a metal that the stage needs more of, and in how many used slots of the bag it is still taken.
PATROL=45  # Seconds between two looks at the boilers while a machine runs.
AGAIN=600  # Seconds until a load that failed is tried again.
PORTION=8  # Batches that are worth heating the blast furnace for.
PILE=32  # Pieces of coal that should always be there.
DEEP=2400  # Parts that a plan for a whole job may look at. Four machines at once are about 600 jobs.
MINE_BATCH=16  # Older bridges stop a trip after two minutes.
HANDFUL=4
LIGHT=2.4  # EU per tick that may always run beside a stronger machine. The steam for a load has a tenth to spare, and that is a tenth of the bender.
HEAT_UP=600  # Seconds that cold boilers need.
RESERVED={"gtceu:raw_rubber_dust":{"gtceu:sticky_resin":24}}  # What a product must leave over while another recipe can make it. Circuits need the resin.
PARTIAL=8  # Batches of the better recipe that are worth a load of their own.
AT_HAND=320  # More of one thing than this stays in the chests.
PATIENCE=12000  # Ticks that one load of a machine with crates may take.
BOTH=19  # EU per tick that three hot boilers carry through the turbine without emptying their tanks.
WORN=130  # Uses a long trip can take out of a pickaxe, digging there and back included.
TRIP=64  # Blocks per mining command when the bridge allows long ones.
HAUL=640  # Blocks per expedition, ten stacks. Several commands in a row before going home.
SLOW=1.2  # Seconds for each ore. A good vein gives one in half of that.
FEW=192  # Lead and the like. Three stacks last a long time, but one recipe's worth is never worth the walk.
LOOK=300  # Seconds between two looks at a furnace that bakes on its own.
REMOTE=48  # Blocks from home. An errand that goes this far brings several stacks.
FARMED=("gtceu:sticky_resin","gtceu:rubber_log")  # What the tree farm gives.
PATCHES,PATCH=4,16  # More patches of one ore on the same trip, and how much has to be missing for that.
LOADED=256  # Most to wait for before the work goes on. A trip may bring more.
VEIN=40  # Blocks around a used up spot that belong to the same vein.
FIRE=32  # Less coal than this for the furnaces is no reason to go out. Trees grow at the base.
MARKS={True:(200,500),False:(24,96)}  # Below the first number, metal is made up to the second one. True for staples.
STAPLE=128  # Raw material that the whole tier needs this much of is worth a full bag every time.
HAMMER_USES,PER_BLOCK=768,10  # An iron mining hammer loses one use for each block in its 3 by 3, travel included.
HAMMER,SHOVEL,LADDER="gtceu:iron_mining_hammer","minecraft:iron_shovel","minecraft:ladder"
STEEL_HAMMER="gtceu:steel_mining_hammer"  # Twice the uses for half of the ingots, once a bender makes the plates.
HAMMERS=(STEEL_HAMMER,HAMMER)  # Best first.
METAL={HAMMER:("minecraft:iron_ingot",12),STEEL_HAMMER:("gtceu:steel_ingot",6)}  # What one takes. By hand a plate is two ingots.
SPADE="gtceu:iron_spade"  # Digs 3 by 3 like the hammer. Both break one block while sneaking.
AXE="gtceu:iron_axe"  # Fells a whole tree. The plain iron axe does not.
GROVE=16  # Rubber logs per trip at least.
FLOODS=3  # New tries at a clay patch by the river.
SURFACE=("minecraft:clay","minecraft:sand","minecraft:gravel","minecraft:oak_log","minecraft:sugar_cane","gtceu:rubber_log")
# GregTech ore blocks drop a raw form of these. Vanilla ore blocks drop the item itself.
GEMS={"minecraft:"+n:"gtceu:raw_"+n for n in ("coal","redstone","diamond")}
YIELD={"minecraft:clay_ball":4}
# Other ways to the same thing, each from the product back to what a mine brings along. Only for what lies in the chests already.
SPARE={
    "gtceu:aluminium_ingot":(
        ("gtceu:shaped/nugget_assembling_aluminium",),
        # Ruby gives the chromium for stainless steel on the way, and a third of the grinding that almandine takes.
        ("gtceu:electric_blast_furnace/blast_aluminium","gtceu:electrolyzer/decomposition_electrolyzing_ruby","gtceu:macerator/macerate_ruby_gem","gtceu:smelting/smelt_raw_ruby_ore_to_ingot"),
        # As dust a sapphire gives a fifth more than as nuggets, and an electrolyzer needs a tenth of the time that almandine takes.
        ("gtceu:electric_blast_furnace/blast_aluminium","gtceu:electrolyzer/decomposition_electrolyzing_sapphire","gtceu:macerator/macerate_sapphire_gem","gtceu:smelting/smelt_raw_sapphire_ore_to_ingot"),
        ("gtceu:electric_blast_furnace/blast_aluminium","gtceu:electrolyzer/decomposition_electrolyzing_almandine",
         "gtceu:macerator/macerate_almandine_gem","gtceu:smelting/smelt_raw_almandine_ore_to_ingot")),
    "gtceu:aluminium_dust":(
        ("gtceu:shaped/small_dust_assembling_aluminium",),  # Hundreds of small ones lie there from sapphires.
        ("gtceu:electrolyzer/decomposition_electrolyzing_ruby","gtceu:macerator/macerate_ruby_gem","gtceu:smelting/smelt_raw_ruby_ore_to_ingot"),
        ("gtceu:electrolyzer/decomposition_electrolyzing_sapphire","gtceu:macerator/macerate_sapphire_gem","gtceu:smelting/smelt_raw_sapphire_ore_to_ingot"),
        ("gtceu:electrolyzer/decomposition_electrolyzing_almandine","gtceu:macerator/macerate_almandine_gem",
         "gtceu:smelting/smelt_raw_almandine_ore_to_ingot"),),
    "gtceu:aluminium_nugget":tuple((f"gtceu:electric_blast_furnace/aluminium_from_{k}_gem",f"gtceu:smelting/smelt_raw_{k}_ore_to_ingot")
                                   for k in ("green_sapphire",)),  # As a nugget the chromium of a ruby is lost.
}
METALS=("minecraft:iron_ingot","minecraft:copper_ingot","gtceu:tin_ingot","minecraft:gold_ingot","gtceu:nickel_ingot","gtceu:lead_ingot")
ROCKS=("deepslate","andesite","granite","diorite","tuff","gravel","sand","basalt","blackstone",
       "red_granite","black_granite","marble","red_sand","netherrack","endstone")
# Rings of scouting points around the base. Each hop stays inside the bridge's 256 block limit.
SPOTS=[(r*x,r*z) for r in (96,192) for x,z in ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))]
SIGHT=96  # Blocks a survey reaches to every side.
FAR=[(r*x,r*z) for r in (288,384) for x,z in ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))]
TOOLS=("_mortar","_hammer","_file","_wrench","_screwdriver","_wire_cutter","_saw","_mallet","_knife")


def refined(item):
    """Raw ore, or the crushed form that some hammers leave. Both smelt into the same metal."""
    return item.split(":")[-1].startswith(("raw_","crushed_"))


def uses(hammer): return HAMMER_USES*(2 if hammer==STEEL_HAMMER else 1)


def trip_cost(survey,block):
    """Seconds per ore for a trip to the best known vein. Older bridges only report a distance."""
    distance,amount=survey["ores"][block],survey.get("amounts",{}).get(block)
    return distance if amount is None else round((40+12*distance)/min(64,max(1,amount)),2)


def is_ore(block,mineral):
    host=block.split(":")[-1].removesuffix("_ore")
    return block.endswith("_ore") and (host==mineral or any(host==rock+"_"+mineral for rock in ROCKS))


def mineral(block):
    """The ore in it, whatever rock is around it."""
    name=block.split(":")[-1].removesuffix("_ore")
    host=max((r for r in ROCKS if name.startswith(r+"_")),key=len,default="")
    return name[len(host)+1:] if host else name


def powered(stations,kind):
    """The electric station of this kind, or None. Steam machines and plain names do not count."""
    station=stations.get(kind) if isinstance(stations,dict) else None
    return station if isinstance(station,dict) and station.get("electric") else None


def force(recipe):
    """EU per tick."""
    return max((e.get("eu",0) for e in recipe.get("tickIn",[])),default=0)


def too_hot(station,recipe):
    """Whether a recipe needs more degrees than the coils of this furnace reach. It would just lie there."""
    return isinstance(station,dict) and recipe.get("heat",0)>station.get("heat",float("inf"))


def strong(station,eu):
    """The machine for more volts that stands somewhere else, when this one is too weak for a recipe."""
    return station["tall"] if isinstance(station,dict) and station.get("tall") and eu>station["volts"] else station


def needs_table(recipe):
    return recipe["type"]==CRAFT and (len(recipe["in"])>4 or max(recipe.get("width",0),recipe.get("height",0))>2)


CAUTION=.6  # Part of the average that is planned with, so that one load is usually enough.


def by_luck(recipe,target): return RARE.get(target)==recipe["id"]


def output_count(recipe,target):
    """What a recipe makes for certain. For a rare by-product a careful average, which can be less than one."""
    if target in RARE and by_luck(recipe,target):
        return CAUTION*sum(p.get("count",0)*p["chance"]/p.get("maxChance",10000) for p in recipe["out"] if target in p.get("items",[]) and "chance" in p)
    return sum(p.get("count",0) for p in recipe["out"] if target in p.get("items",[]) and "chance" not in p)


# The wood that is asked for when none is in stock. Rubber once a farm of it grows, because it gives resin too.
HOMEGROWN={"wood":"minecraft:oak"}


def choose(part,stocks):
    ids=part.get("items",[])
    if not ids:
        raise Blocked("Unknown ingredient "+str(part))
    if len(ids)==1: return ids[0]
    def score(key):
        cheap=key in ("gtceu:iron_mortar","gtceu:iron_hammer","gtceu:iron_file","gtceu:iron_wrench",
                      "gtceu:iron_wire_cutter","gtceu:iron_saw","gtceu:iron_knife","gtceu:iron_screwdriver","minecraft:stick",
                      "minecraft:cobblestone","minecraft:stone","minecraft:iron_ingot","gtceu:wood_mallet")
        wood=key.replace("_planks","_log")
        return (not bool(stocks[key]), -stocks[key], not cheap, not bool(stocks[wood]),
                key!=HOMEGROWN["wood"]+"_planks",key!=HOMEGROWN["wood"]+"_log",key!="minecraft:oak_planks",key!="minecraft:oak_log",
                key not in PREFERRED,not key.startswith("minecraft:"))
    return min(ids,key=score)


def lacking(need,stocks):
    """How many are missing. Subtracting Counters would go through everything in storage each time."""
    return sum(n-have for i,n in need.items() if (have:=stocks.get(i,0))<n)


def requirements(recipe,stocks):
    result=Counter()
    for part in recipe["in"]:
        if part.get("empty") or part.get("chance")==0 or "fluids" in part:
            continue
        item=choose(part,stocks)
        result[item]+=part.get("count",1)
    return result


MELTER,ASSEMBLER="gtceu:extractor","gtceu:assembler"
CENTRIFUGE="gtceu:centrifuge"
FINE={ASSEMBLER,"gtceu:cutter","gtceu:laser_engraver","gtceu:sifter","gtceu:ore_washer"}  # Only for what a workbench cannot make. A cutter would turn long rods into the rods they are made from.
# Liquids that a machine makes from one solid. They travel in cells, so the machines can stand anywhere.
POURED={"gtceu:glue":CENTRIFUGE+"/sticky_resin_separation"}
PORTION=16  # Hot ingots for one round of the bath. It cools faster than the furnace bakes.
WATER,TANK="minecraft:water",8000  # And what the tank of an LV machine holds in mB.
# Better ways to make something once this machine stands.
UPGRADES={"gtceu:iron_dust":("gtceu:macerator","gtceu:macerator/macerate_iron_ingot"),
          "minecraft:paper":("gtceu:chemical_bath","gtceu:chemical_bath/paper_from_wood_dust"),  # The next sugar cane is minutes away.
          "gtceu:basic_electronic_circuit":("gtceu:circuit_assembler","gtceu:circuit_assembler/electronic_circuit_lv"),  # Two from the parts of one.
          "gtceu:good_electronic_circuit":("gtceu:circuit_assembler","gtceu:circuit_assembler/electronic_circuit_mv")}
CASTS={"gtceu:circuit_assembler","gtceu:assembler/coil_kanthal"}  # Machines and recipes. Takes liquid metal, but the melter does not stand next to it. So that comes in cells.
UNIVERSAL="gtceu:universal_fluid_cell"
DRUMS=("gtceu:steel_drum","gtceu:bronze_drum")
MELTS={"glass":MELTER+"/extract_glass"}  # What is no metal has no ingot.
RUBBER="gtceu:rubber_ingot"
MELT=144  # One ingot in mB. Whole ingots leave nothing in the tank that would block the next liquid.


# Recipes with liquids and gases that are carried in cells. The planner counts these in mB, under a name of their own.
MB="~"
CELLED={"gtceu:chemical_reactor/polyethylene_from_oxygen","gtceu:chemical_reactor/severely_steam_crack_naphtha",
        "gtceu:distillery/distill_severely_steam_cracked_naphtha_to_ethylene",
        "gtceu:assembler/transistor","gtceu:assembler/hull_hv",  # The machine that melts ingots only feeds the weak assembler.
        "gtceu:arc_furnace/arc_copper_ingot"}


def celled(recipe):
    """The same recipe with every liquid as something that can be planned, held and used up. None for all others."""
    if recipe["id"] not in CELLED: return None
    solid=lambda parts: [dict(items=[MB+p["fluids"][0]],count=p["count"]) if p.get("fluids") else p for p in parts]
    return {**recipe,"in":solid(recipe["in"]),"out":solid(recipe["out"]),"cells":True}


def melted(recipe,by_id):
    """The same recipe with its liquid metal as ingots, which the extractor next door melts. None when that does not work out."""
    liquid=[p for p in recipe["in"] if p.get("fluids")]
    if recipe["type"]!=ASSEMBLER or len(liquid)!=1 or recipe["id"] in CASTS: return None
    name,amount=liquid[0]["fluids"][0].split(":")[-1],liquid[0]["count"]
    source=by_id.get(f"{MELTER}/extract_{name}_ingot") or by_id.get(MELTS.get(name))
    if not source or amount%MELT or source["out"][0].get("count")!=MELT: return None
    item,count=source["in"][0]["items"][0],amount//MELT
    if any(item in p.get("items",[]) for p in recipe["in"]): return None
    return {**recipe,"in":[dict(items=[item],count=count) if p is liquid[0] else p for p in recipe["in"]],
            "melt":dict(item=item,fluid=liquid[0]["fluids"][0],count=count,eu=max((e.get("eu",0) for e in source.get("tickIn",[])),default=0),ticks=source["ticks"])}


def poured(recipe,by_id):
    """The same recipe with its liquid as the solid that a machine makes it from. None when no such machine is known."""
    liquid=[p for p in recipe["in"] if p.get("fluids") and p.get("chance")!=0]
    if recipe["type"] in (CRAFT,SMELT) or len(liquid)!=1: return None
    fluid,amount=next((f for f in liquid[0]["fluids"] if f in POURED),None),liquid[0]["count"]
    source=by_id.get(POURED.get(fluid))
    if not fluid and CASTS&{recipe["type"],recipe["id"]}:
        name=liquid[0]["fluids"][0]
        source=by_id.get(f"{MELTER}/extract_{name.split(':')[-1]}_ingot")
        if source and not amount%MELT and source["out"][0].get("count")==MELT: fluid=name
        else: return None
    if not source or source is recipe: return None
    per=next(p["count"] for p in source["out"] if fluid in p.get("fluids",[]))
    item=source["in"][0]["items"][0]
    if any(item in p.get("items",[]) for p in recipe["in"]): return None
    return {**recipe,"in":[dict(items=[item],count=ceil(amount/per)) if p is liquid[0] else p for p in recipe["in"]],
            "pour":dict(fluid=fluid,amount=amount,source=source["id"],item=item,per=per,**({} if fluid in POURED else {"cast":True}))}


def washed(recipe):
    """The same recipe with its water kept apart, because buckets carry that. None for anything else."""
    liquid=[p for p in recipe["in"] if p.get("fluids")]
    if recipe["type"] in (CRAFT,SMELT) or len(liquid)!=1 or len(recipe["in"])<2: return None
    if WATER not in liquid[0]["fluids"] or liquid[0].get("chance")==0: return None
    return {**recipe,"in":[p for p in recipe["in"] if p is not liquid[0]],"wash":liquid[0]["count"]}


def lasting(recipe):
    """Molds, lenses and catalysts of a recipe. It needs them but does not use them up. A circuit is only a setting."""
    return [p["items"][0] for p in recipe["in"] if p.get("chance")==0 and p.get("items") and not p.get("nbt")
            and p["items"][0]!="gtceu:programmed_circuit"]


def planks(recipes):
    """Every plank of the pack, read from its tags. Recipes list all items that a tag allows.
    The tag also holds wood plates, which are too good to burn, so only what is cut from a log counts."""
    tagged={i for r in recipes for p in r["in"] if "minecraft:oak_planks" in p.get("items",[]) for i in p["items"]}
    return {i for r in recipes if r["type"]==CRAFT and len(r["in"])==1 and any(k.endswith("_log") for k in r["in"][0].get("items",[]))
            for p in r["out"] for i in p.get("items",[]) if i in tagged}


class Graph:
    def __init__(self,data):
        self.by_item=defaultdict(list)
        self.by_fluid=defaultdict(list)
        self.by_id={}
        self.sound={}
        self.catalysts=set()  # Liquids that some recipe needs but never uses up.
        self.poured=set(POURED)
        self.celled=set()  # Liquids that are planned with.
        self.reusable=defaultdict(set)  # The same for items, with the machines that take them.
        source={r["id"]:r for r in data["recipes"]}
        for wood in planks(data["recipes"]): BURN.setdefault(wood,300)
        for recipe in data["recipes"]:
            for part in recipe["in"]:
                if part.get("chance")==0: self.catalysts.update(part.get("fluids",[]))
            for item in lasting(recipe): self.reusable[item].add(recipe["type"])
            recipe=celled(recipe) or melted(recipe,source) or poured(recipe,source) or washed(recipe) or recipe
            self.by_id[recipe["id"]]=recipe
            if "cells" in recipe: self.celled|={i[1:] for p in (*recipe["in"],*recipe["out"]) for i in p.get("items",[]) if i[0]==MB}
            if "pour" in recipe: self.poured.add(recipe["pour"]["fluid"])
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
        if key.endswith("_cable") and stations and stations.get(ASSEMBLER,{}).get("feeder"):
            better=next((r["id"] for r in self.by_item.get(key,[]) if r.get("melt",{}).get("item")==RUBBER),None)
            if better: return better  # Molten rubber takes one ingot for each wire, a plate takes two.
        kind,better=UPGRADES.get(key,(None,None))
        if powered(stations,kind) and better in self.by_id: return better
        usual=PREFERRED.get(key)
        if usual and "oak_planks" in usual: return usual.replace("oak",HOMEGROWN["wood"].split(":")[-1])
        return usual

    def candidates(self,key):
        """Recipes with this as their main product and known ingredients, whatever machines stand. Found once."""
        if key not in self.sound:
            self.sound[key]=[r for r in self.by_item.get(key,[]) if r["in"] and (key in r["out"][0].get("items",[]) or r["id"]==PREFERRED.get(key) and output_count(r,key) or by_luck(r,key))
                and not any("unknown" in i or ("items" in i and not i["items"]) or key in i.get("items",[]) for i in r["in"])]
        return self.sound[key]

    def options(self,key,stocks,stations=(),excluded=()):
        favourite=self.favourite(key,stations)
        def score(r):
            req=requirements(r,stocks)
            known=r["type"] in (CRAFT,SMELT) or r["type"] in stations
            preferred=r["id"]==(favourite or key)
            missing=lacking(req,stocks)
            # Do not smelt an equipped pick for a nugget or recycle the next milestone for its parts.
            pinned=key in PREFERRED and key not in METALS
            return (not known and not preferred,pinned and not preferred,missing>0,not preferred,r["type"] not in stations,
                    any(k in r["id"] for k in ("_splitting","demagnetize_","_from_nuggets","_from_iron_block")),
                    r["type"]!=CRAFT,missing,len(req),r["id"])
        choices=[]
        by_hand=any(r["type"]==CRAFT and key in r["out"][0].get("items",[]) for r in self.by_item.get(key,[]))
        for r in self.candidates(key):
            # The assembler is only for what a workbench cannot make.
            if r["type"] in FINE and by_hand and powered(stations,r["type"]) and r["id"]!=favourite: continue
            if r["type"]==CENTRIFUGE and r["id"]!=favourite: continue  # It would fill up with a liquid that nobody asked for.
            if r.get("pour") and stations and powered(stations,r["type"]) and r["pour"]["source"].split("/")[0] not in stations: continue
            if r.get("pour",{}).get("cast") and not stations.get(ASSEMBLER,{}).get("feeder"): continue
            if r.get("melt") and powered(stations,ASSEMBLER) and not stations[ASSEMBLER].get("feeder"): continue
            if r["id"] in excluded: continue
            if r["type"]!=CRAFT and any(i.endswith(TOOLS) for p in r["in"] if p.get("chance")!=0 for i in p.get("items",[])[:1]): continue  # Aluminium dust from a ground screwdriver.
            if any(k in r["id"] for k in ("recycl","decompress","nugget_assembling","tiny_dust_assembling",
                                            "small_dust_assembling","disassembling")) and r["id"]!=favourite and lacking(requirements(r,stocks),stocks):
                continue
            station=powered(stations,r["type"])
            if too_hot(station,r): continue
            if station and (any("fluids" in i for i in r["in"]) or  # Nobody pipes fluids in yet.
                            force(r)>strong(station,force(r))["volts"] or force(r)>station["volts"] and r.get("melt")): continue
            choices.append(r)
        return sorted(choices,key=score) if len(choices)>1 else choices

    def reach(self,item,chain,stocks,stations):
        """How many of this the chests hold or give by this chain of recipes with one ingredient each."""
        if not chain or not (r:=self.by_id.get(chain[0])): return stocks[item]
        station=powered(stations,r["type"])
        if r["type"] not in (CRAFT,SMELT) and (not station or force(r)>strong(station,force(r))["volts"]): return stocks[item]
        needs=requirements(r,stocks)
        if len(needs)!=1: return stocks[item]
        (part,size),=needs.items()
        return stocks[item]+self.reach(part,chain[1:],stocks,stations)//size*output_count(r,item)

    def unmined(self,options,item,qty,stocks):
        """The best recipe, or one for the same machine that ore in the chests is enough for when the best one needs a mining trip.
        95 raw green sapphires lay at home, and the plan sent the bot out for two blue ones."""
        def ores(i): return {k for r in self.by_item.get(i,()) if r["type"]==SMELT and len(r["in"])==1 for k in r["in"][0].get("items",()) if k.split(":")[-1].startswith("raw_")}
        def short(r):
            """0 when all is there, 1 when a mineral has to be mined, 2 for anything else."""
            n,worst=ceil(qty/output_count(r,item)),0
            for i,k in requirements(r,stocks).items():
                if (left:=k*n-stocks[i])>0:
                    if not (kinds:=ores(i)): return 2
                    if sum(stocks[o] for o in kinds)<left: worst=1
            return worst
        if len(options)<2 or options[0]["type"] in (CRAFT,SMELT) or short(options[0])!=1: return options[0]
        return next((r for r in options[1:] if r["type"]==options[0]["type"] and not short(r)),options[0])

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
            for chain in SPARE.get(item,()):
                n=min(self.reach(item,chain,inventory,stations)-inventory[item],qty)
                if n<=0: continue
                make(self.by_id[chain[0]],item,n,trail)
                qty-=n
                if qty<=0: return
            make(self.unmined(options,item,qty,inventory),item,qty,trail)
        def make(recipe,item,qty,trail):
            produced=output_count(recipe,item)
            batches=ceil(qty/produced)
            if by_luck(recipe,item): produced=qty/batches  # A lucky surplus is nothing to plan with.
            if needs_table(recipe):
                fixtures.add(BENCH)
            elif recipe["type"]==SMELT:
                fixtures.add(FURNACE)
            elif recipe["type"]!=CRAFT:
                fixtures.add(recipe["type"])
            for part in recipe["in"]:
                if part.get("chance")==0:
                    catalysts.append(dict(station=recipe["type"],required=part))
                    for mold in lasting(dict(**{"in":[part]})):
                        if mold not in reusable:
                            reusable.add(mold)
                            visit(mold,1,trail+(item,))
                elif part.get("fluids"):
                    fluids[part["fluids"][0]]+=part["count"]*batches
            if recipe.get("pour") and UNIVERSAL not in reusable:
                reusable.add(UNIVERSAL)
                visit(UNIVERSAL,1,trail+(item,))
            for ingredient,n in requirements(recipe,inventory).items():
                if ingredient.endswith(TOOLS) and recipe["type"]==CRAFT:
                    if ingredient in tools: continue
                    tools.add(ingredient)
                    visit(ingredient,1,trail+(item,))
                else:
                    visit(ingredient,n*batches,trail+(item,))
            inventory[item]+=round(produced*batches)-qty
            jobs.append(dict(item=item,recipe=recipe["id"],batches=batches,made=round(produced*batches),type=recipe["type"],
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
        self.larger=None  # Offers a bigger machine for a large load.
        self.placed={}
        self.failed_sources=set()
        self.drained={}  # Where a vein gave next to nothing, by mineral. The rock around the ore does not matter.
        self.failed_ores={}  # Where each block gave nothing, by block ID.
        self.todo,self.jobs,self.making,self.running,self.spares={},[],set(),{},{}  # The job at hand, what is being made of it, and the machines at work.
        self.brewed=Counter  # Solids whose liquid is in its machine already.
        self.both=BOTH  # More with a second turbine.
        self.hidden={}  # Electric machines that may not be used right now, because their boilers wait for this.
        self.left={}  # Loads of side work that stayed in their machines, by position.
        self.idle={}
        self.waking=False
        self.recalled,self.checked=set(),{}  # Machines with their own power that were looked into since the start.
        self.inputs,self.rank={},{}  # What each part of the job is made of, and its place in the order.
        self.coming={}  # Machine parts for the stages after this one, the busiest machine first. Made when nothing else is left to do.
        self.extra={}  # The one load of them that was chosen last.
        self.recovered=set()
        self.sources={}
        self.owned=False  # The base belongs to this run, so anything in its furnace is ours.
        # With a bridge that can sneak, hammers and spades do everything after the first iron.
        self.single="single" in getattr(driver,"features",())
        self.shovel=SPADE if self.single else SHOVEL
        self.scooped=[]  # River beds that gave nothing.
        self.part={}  # How much of a part to make early, when what it is made of is still being made.
        self.taken=Counter()  # What that used up of the part being made. It is not made again.
        self.looked=[]  # Where a survey was taken. Ore does not grow, so fresh ground is the only place for one never seen.
        self.barren={}  # Places without any usable clay, sand and so on, by block ID. These do not grow back.
        self.forget=lambda: None  # Saves both lists.
        self.finds=[]  # Scouted spots that paid off, latest first.
        self.tidy=None  # Called at the base to keep the bag from filling up.
        self.prepare={}  # Station type to a check that runs before each batch.
        self.suppliers={}
        self.onward=False  # Digging the next patch on the same trip.
        self.restock=None
        self.parallel_smelts=None
        self.farm=None  # Called with (item, count) before a trip for wood or resin.
        self.demand=Counter()
        self.planned=Counter()  # Everything that the coming stages make on the way, for machines that are costly to start.
        self.scarce=set()  # What could not be made in one large load.
        self.outlook=Counter()  # Raw materials for the coming stages. Only used to size a trip.
        self.gross=Counter()  # The same for the whole tier from nothing. Tells a staple from something barely used.
        self.fits=None  # How many batches of a recipe an electric machine can do on the steam there is.
        self.need=Counter()  # Amounts being collected right now, so they are not thrown out.
        self.claim=None  # Collects finished quest rewards.
        self.dry_drops=Counter()
        self.had_hammer=False
        self.quarry=None  # Fetches stone away from the base. True when it did.
        self.spots={}  # Middle of the nearest chunk section that holds each ore.
        self.cold=None  # Tells whether the boilers behind the electric machines are cold.
        self.unbaked={}  # Loads that failed, and when to try them again.
        self.local=False  # True while something is made only to fill a wait. Nobody goes looking for ore or trees for that.
        self.errand=False  # True while a machine runs for someone else. Its furnace is taken.
        self.remember=None  # Writes a survey into the notebook.
        self.recall=None  # Known places that match, nearest first.
        self.descend=None  # Takes a ladder shaft towards deep ore.
        self.pack=None  # Leaves crafting tools and clutter at the base before a haul.
        self.unpack=None  # Brings the crafting tools back.
        self.amounts=None  # Parts to make more of than one job needs.
        self.between=None  # Called between two parts of a job, when nothing is running or half collected.
        self.shed=None  # Throws out plain rock on the way.
        self.holdings=self.stock  # Everything owned, including what is in chests.
        self.hauling=self.outfitting=False
        self.helped=None  # Tells whether another player brings this in bulk.

    def stock(self):
        state=self.driver.state()
        found=bag(state)
        if self.graph.celled:
            for r in state.get("items",[]):
                if r.get("fluid") in self.graph.celled and r["slot"]<36: found[MB+r["fluid"]]+=r["amount"]*r["count"]
        for (_,_,item),rest in getattr(self.driver,"resting",{}).items(): found[item]+=rest["count"]  # Hot ingots stay in the furnace until something cools them.
        return found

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
        if self.tidy:
            self.tidy(trail=trail)
            if self.home: self.driver.walk(self.home,recover=True)  # The drawers are out of reach from here, and the table from there.
        return pos

    most=inf  # Batches for the blast furnace, when not everything for a full load can be made.
    weary=False  # Ten stacks are in the bag, and what is left of the vein comes slowly.

    def trip(self,key,count,ahead=None):
        """How much to bring back. One long trip is cheaper than many short ones, as long as the bag has room."""
        if ahead is None: ahead=max(self.demand[key],self.outlook[key])
        if "longmine" not in self.driver.features: return max(count,min(8,ahead))
        free=36-sum(i["slot"]<36 for i in self.driver.state()["items"])
        if free<3: raise Blocked("Bag is full. Empty it at the base first.")
        if key in GEMS or refined(key): ahead=max(ahead,8)  # Never go down a mine for one or two.
        if key=="minecraft:coal": ahead=max(ahead,32)  # Everything burns it, and the plan does not count that.
        if key.endswith("_log"): ahead=max(ahead,32 if self.stock()[AXE] else 16)  # Plank fuel is not in the material plan.
        # Rubble and byproducts need the other half, unless they are thrown away on the spot.
        room=64*max(1,free-6 if "trash" in self.driver.features and self.hauling else (free-4)//2)
        return max(count,min(ahead,room,(HAUL if self.hauls(key) else LOADED if self.remote(key) else TRIP)*YIELD.get(key,1)))

    def ahead(self,key):
        """What a trip should aim for. Copper, tin, iron and coal fill the bag, of lead a few stacks are enough."""
        if self.helped and self.helped(key): return self.demand[key]
        planned=max(self.demand[key],self.outlook[key])
        if not (self.single and self.had_hammer and self.hauls(key)): return planned
        if self.staple(key): return max(planned,HAUL)
        return max(planned,FEW) if refined(key) or key=="minecraft:redstone" else planned

    def staple(self,key):
        """Coal burns in everything and goes into steel, and the plan only counts part of that."""
        return key=="minecraft:coal" or refined(key) and self.gross[key]>=STAPLE

    def refill(self,key,owned,raws):
        """How much of a metal to smelt for the stock. Nothing until it is below its low mark, then all the way up to the high one."""
        if not any(self.gross[i] for i in raws): return 0  # The whole tier does without it.
        low,high=MARKS[any(self.staple(i) for i in raws)]
        return high-owned if owned<low else 0

    def hauls(self,key):
        """Whether a trip may take several mining commands. A short errand during a smelt must come back sooner."""
        return ({"longmine","loadout"}<=self.driver.features and not self.errand and
                not key.endswith("_log") and key not in ("minecraft:flint","gtceu:sticky_resin"))

    def remote(self,key):
        """Is this an errand to a vein far from home? Three trips of 190 seconds brought one stack each, with 45 seconds of mining."""
        ore=self.sources.get(key,HARVEST.get(key,("",0)))[0]
        spot=self.spots.get(ore)
        return bool(self.errand and self.home and spot and ore.endswith("_ore") and "loadout" in self.driver.features and dist(self.home,spot)>=REMOTE)

    def reason(self,blocks):
        """Write down what a trip is for. Three times in one night the bot went for coal, and nobody could tell why."""
        rows,frame=[],sys._getframe(2)
        while frame:
            name,seen=frame.f_code.co_name,frame.f_locals
            if name=="ensure" and "key" in seen: rows.append(f"{seen.get('count')} {str(seen['key']).split(':')[-1]}")
            elif name not in ("<module>","main","play","run","go"): rows.append(f"{name}:{frame.f_lineno}")
            frame=frame.f_back
        self.driver.log.event("note",text=f"Off to mine {blocks} blocks for "+" < ".join(rows)[:400])

    def outfit(self,blocks,trail):
        """Carry enough mining hammers for a long haul, as far as the iron already at the base allows."""
        self.reason(blocks)
        if self.outfitting or not self.had_hammer or any(k=="minecraft:iron_ingot" or k in (*HAMMERS,*PICKS) for k in trail): return
        held=[row.get("left",uses(row["item"])) for row in self.driver.state()["items"] if row["item"] in HAMMERS]
        tool=self.hammer
        more=min(6-len(held),ceil((blocks*PER_BLOCK-sum(held))/uses(tool)))
        owned=self.holdings()
        iron=owned["minecraft:iron_ingot"]+sum(owned[raw]*n for raw,n in self.iron_ores().items())
        # Keep some for a pickaxe, and for the crafting hammer in case it is worn out.
        spare=(iron-3-6*(not owned["gtceu:iron_hammer"]))//12 if tool==HAMMER else 6
        more=min(more,max(min(spare,2-len(held)),spare//2))  # Half of the iron is for everything else.
        if more<1: return
        print("Making",more,"spare mining hammers for",blocks,"blocks",flush=True)
        self.outfitting=True
        try: self.ensure(tool,self.stock()[tool]+more,trail)
        except Halt: raise
        except Blocked as e: print("Leaving with fewer hammers.",e,flush=True)
        finally: self.outfitting=False

    def dug(self,key):
        """What of this is in the bag, with the raw form that some ores give instead. Coal trips ended after one patch without that."""
        stock=self.stock()
        return stock[key]+stock[GEMS.get(key,"")]

    def at_base(self,key):
        """The same with what is in storage. The bot once left for 190 coal beside 277 raw coal, because its bag was full."""
        owned=self.holdings()
        return owned[key]+owned[GEMS.get(key,"")]

    def gather(self,key,count,trail):
        if self.local and not self.errand: raise Blocked(f"{key} is not at hand")
        before,self.hauling=self.hauling,self.hauling
        try:
            had=self.dug(key)
            self.collect(key,count,trail)
            if self.dug(key)>had: self.go_on(key,trail)  # Also when some is still missing. For three sapphires the bot went home and back.
        finally: self.hauling=before

    def go_on(self,key,trail):
        """Dig the next patch as well when it is close and more will be needed. The way here and back costs minutes, a patch half of one."""
        ore=self.sources.get(key,HARVEST.get(key,("",0)))[0]
        if not self.home or not ore.endswith("_ore") or not self.hauls(key): return
        for _ in range(PATCHES):
            state=self.driver.state()
            if (self.weary or self.ahead(key)<PATCH or dist(state["pos"],self.home)<REMOTE or self.fragile()
                    or sum(i["slot"]<36 for i in state["items"])>=30): return
            mineral=key.split(":")[-1].removeprefix("raw_")
            survey=self.look()
            rows=self.visible(survey,ore,mineral)
            if not rows or survey["ores"][rows[0][1]]>REMOTE: return
            had=self.dug(key)
            print("More",key,"nearby",flush=True)
            self.onward=True  # Tidying at a third free sent the bot home and straight back, two minutes for five stacks.
            try: self.collect(key,1,trail)
            except Halt: raise
            except Blocked as e:
                print("Going home with what is here.",e,flush=True)
                return
            finally: self.onward=False
            if self.dug(key)-had<4: return

    def collect(self,key,count,trail):
        ore,tier=self.sources.get(key,HARVEST.get(key,(None,0)))
        if not ore: raise Blocked("No harvest route for "+key)
        if self.claim:
            held=self.stock()[key]
            self.claim()
            if self.stock()[key]>held: return  # A quest just paid for it.
        if self.tidy and not self.onward: self.tidy(True,(*trail,key))
        blocks=min(HAUL,ceil(max(count,self.ahead(key))/YIELD.get(key,1)))
        haul=self.hauls(key) and not self.hauling and blocks>=HAUL//8
        if ore.endswith("_ore"):  # Before choosing a place, because either can lead back to the base.
            self.spare(trail,WORN+blocks if haul else WORN)
            if "loadout" in self.driver.features: self.retool()
        if haul:
            if ore.endswith("_ore"): self.outfit(blocks,(*trail,key))
            if self.pack: self.pack((*trail,key))
            self.hauling=True  # The tools stay at the base until this trip is over.
        if key.endswith("_log") or key=="gtceu:sticky_resin": self.lumber((*trail,key))
        if self.farm and self.farm(key,count):
            if self.shed: self.shed()
            return
        if ore=="minecraft:clay" and self.scoop(key,ore,count): return
        if ore=="minecraft:stone" and self.quarry and self.quarry(count): return
        surveyed=ore.endswith("_ore") or self.driver.updated and ore in SURFACE
        if surveyed: ore,tier=self.locate(key,ore,tier)
        each=self.per_ore(key,ore)
        if self.descend and ore.endswith("_ore"):
            self.descend(ore,self.trip(key,ceil(count/each),ceil(self.ahead(key)/each)),(*trail,key))
        if surveyed and self.astray(ore): ore,tier=self.locate(key,ore,tier)
        if tier:
            pick=self.digger(tier)
            if not pick:
                # After the first iron a hammer replaces a broken hammer, as long as there is iron for it.
                hammer=self.single and self.had_hammer and not {*HAMMERS,"minecraft:iron_ingot"}&set(trail)
                tool=self.hammer
                self.ensure(tool if hammer and self.affords(tool) else PICKS[tier-1],1,trail)
                return  # Making a pick may have led away from the ore.
            if "loadout" in self.driver.features: self.driver.do("loadout")
            else: self.driver.do("equip",item=pick)
        elif (self.stock()[self.shovel] or self.stock()[AXE]) and "loadout" in self.driver.features: self.driver.do("loadout")
        self.approach(ore)
        kinds={key,GEMS.get(key,key)}
        if key not in ("minecraft:flint","gtceu:sticky_resin"):
            count=self.trip(key,ceil(count/each),ceil(self.ahead(key)/each))
        elif key=="gtceu:sticky_resin" and "longmine" in self.driver.features and not self.errand:
            # The walk to the trees takes minutes, a log one second. All of LV needs over 170 resin, MV 240.
            far=self.home and dist(self.driver.state()["pos"],self.home)>3*REMOTE  # Never come this far for a handful.
            count=max(count,GROVE,min(LOADED,ceil(max(self.demand[key],self.outlook[key],FEW*bool(far)))))
        before,spot=sum(self.stock()[k] for k in kinds),self.spots.get(ore)
        try: self.dig(ore,ceil(count/YIELD.get(key,1)),kinds,self.hauls(key) or self.remote(key) or key=="gtceu:sticky_resin" and not self.errand)
        except Astray:
            # What the survey saw here is out of reach, such as the top of a tree without its trunk. Go elsewhere next time.
            if surveyed and sum(self.stock()[k] for k in kinds)<=before: self.shun(ore,spot)
            raise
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
        if tier and not self.digger(tier): return  # The tool broke. The ore is still there.
        if surveyed:
            self.shun(ore,self.spots.get(ore))
            print(f"No {key} gained from {ore}. Looking for another source.",flush=True)
            return
        self.failed_sources.add(key)
        raise Depleted(key,f"No {key} gained from {ore}. Check tool, path and drops.")

    def shun(self,ore,spot=None):
        """Leave this block alone around a place that gave none of it."""
        self.failed_ores.setdefault(ore,[]).append(spot or self.driver.state()["pos"])
        self.forget()

    def lumber(self,trail):
        """The GregTech axe comes along to every tree. By hand only the lower logs go and the rest stays in the air."""
        if "axe" not in self.driver.features or self.stock()[AXE] or AXE in trail: return
        if self.holdings()[AXE]:
            if self.restock: self.restock(AXE,1)
        elif self.had_hammer and self.holdings()["minecraft:iron_ingot"]>=5:
            try: self.ensure(AXE,1,trail)
            except Halt: raise
            except Blocked as e: print("No axe for the trees.",e,flush=True)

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
            began=time.monotonic()
            self.driver.do("mine",block=ore,count=leg)
            gain=sum(self.stock()[k] for k in kinds)-before
            pace=(time.monotonic()-began)/max(1,gain)
            self.weary=pace>SLOW and sum(self.stock()[k] for k in kinds)>=HAUL
            # A river running into the hole stops Baritone for good. The clay is still there, so start again from the top.
            for _ in range(FLOODS if ore in SURFACE and "climb" in self.driver.features else 0):
                if sum(self.stock()[k] for k in kinds)>before or dist(self.driver.state()["pos"],start)<4: break
                if not self.driver.climb_out(start[0],start[2]): break
                self.driver.hop(start[0],start[2])
                print("The hole filled with water. Digging again.",flush=True)
                self.driver.do("mine",block=ore,count=leg)
            blocks-=leg
            state=self.driver.state()
            # At 28 of 64 in four minutes a worker went back to the same rest of a vein three times.
            if (ore.endswith("_ore") and leg>=16 and sum(self.stock()[k] for k in kinds)-before<leg*(5/8 if pace>3*SLOW else 3/8) and self.digger(1)
                    and sum(i["slot"]<36 for i in state["items"])<34):
                print("Hardly anything left of",ore,"here. The next trip goes elsewhere.",flush=True)
                self.drained.setdefault(mineral(ore),[]).extend(p for p in (self.spots.get(ore),state["pos"]) if p)  # Digging can end far from where it began.
                self.forget()
            if not haul or blocks<8 or self.weary: return
            try:
                if self.shed: self.shed()
                state=self.driver.state()
                if (sum(self.stock()[k] for k in kinds)-before<leg*5/8 or sum(i["slot"]<36 for i in state["items"])>30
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
            if sum(stock[h] for h in HAMMERS)>1: return False
            backup=next((p for p in (PICKS[3],PICKS[2]) if stock[p]),None)
            if backup: return (self.driver.left(backup) or uses)<uses
            held=self.striker(stock)
            left=self.driver.left(held) if held else 0
            return left is not None and left<3*uses  # It takes nine blocks at a time.
        pick=next((p for p in reversed(PICKS) if stock[p]),None)
        left=pick and self.driver.left(pick)
        return left is not None and left<uses and stock[pick]<2

    @staticmethod
    def striker(stock): return next((h for h in HAMMERS if stock[h]),None)

    @property
    def hammer(self):
        """The mining hammer to make from now on."""
        bender=self.stations.get("gtceu:bender") or {}
        steel=self.single and STEEL_HAMMER in self.graph.by_item and bender.get("electric") and self.holdings()[METAL[STEEL_HAMMER][0]]>=64
        return STEEL_HAMMER if steel else HAMMER

    def affords(self,tool):
        metal,n=METAL[tool]
        return self.holdings()[metal]>=n

    def digger(self,tier=1):
        """The best held tool for ore of this tier, or None."""
        stock=self.stock()
        if self.single and tier<=3 and (held:=self.striker(stock)): return held
        return next((p for p in reversed(PICKS[tier-1:]) if stock[p]),None)

    def tier(self,stock):
        return max([3 if self.single and self.striker(stock) else 0,*(i+1 for i,p in enumerate(PICKS) if stock[p])])

    def spare(self,trail,uses=WORN):
        """A pickaxe that breaks far below leaves the bot digging home by hand."""
        if not self.fragile(uses): return
        stock=self.stock()
        tool=self.hammer
        if self.single and self.had_hammer and (self.digger(2) or self.affords(tool)):
            # Never another pickaxe. Without the iron for a hammer, go on with what is left.
            if set(HAMMERS)&set(trail) or self.outfitting or (self.errand or "minecraft:iron_ingot" in trail) and stock[METAL[tool][0]]<METAL[tool][1]: return
            if not self.affords(tool): return
            self.outfitting=True
            try: self.ensure(tool,stock[tool]+1,trail)
            except Halt: raise
            except Blocked as e: print("No spare hammer.",e,flush=True)
            finally: self.outfitting=False
            return
        pick=next((p for p in reversed(PICKS) if stock[p]),None)  # None when the last hammer has just broken.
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

    def ore_for(self,metal):
        """How much of a metal the raw ore at the base gives."""
        owned=self.holdings()
        return sum(owned[raw]*output_count(r,metal) for r in self.graph.by_item.get(metal,[]) if r["type"]==SMELT and len(r["in"])==1
                   for raw in r["in"][0].get("items",[]) if refined(raw))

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
        here=self.driver.state()["pos"]
        tunnel=lambda: self.driver.do("tunnel",**dict(zip("xyz",spot)))
        try:
            # On the surface a river below a bank can hold up a tunnel for good. From above the vein it is straight down.
            if above:=here[1]>=60 and dist(here[::2],spot[::2])>24: self.driver.hop(spot[0],spot[2])
            try: tunnel()
            except Halt: raise
            except Blocked as e:
                if above or "Stuck" not in str(e): raise
                self.driver.hop(spot[0],spot[2])
                tunnel()
        except Halt: raise
        except Blocked as e: print("Mining from here instead.",e,flush=True)

    def retool(self):
        """Replace a worn out hammer or shovel when the iron is already in the bag. Never start a trip for it."""
        if not self.had_hammer: return
        if (tool:=self.hammer)!=HAMMER and not self.outfitting and not self.striker(self.stock()) and not self.errand and dist(self.driver.state()["pos"],self.home)<REMOTE:
            self.ensure(tool)  # Steel lies at the base.
        for tool,iron in ((HAMMER,12),(self.shovel,6 if self.single else 1),*(((AXE,5),) if "axe" in self.driver.features else ())):
            stock=self.stock()  # The tool before this one used some iron.
            if stock[tool] or tool==HAMMER and self.striker(stock): continue
            # The crafting hammer and file wear out too. A plate takes two ingots.
            if tool!=SHOVEL: iron+=6*(not stock["gtceu:iron_hammer"])+4*(not stock["gtceu:iron_file"])
            wood=stock["minecraft:stick"]+2*stock["minecraft:oak_planks"]+8*stock["minecraft:oak_log"]+8*stock["gtceu:rubber_log"]
            if stock["minecraft:iron_ingot"]>=iron and wood>=4: self.ensure(tool)

    def look(self):
        survey=self.driver.do("survey")
        self.spots=survey.get("spots",{})
        if self.remember: self.remember(survey)
        return survey

    def fresh(self,tried):
        """The place with the most ground that no survey has reached, for the length of the walk. None when all is seen."""
        here,rows=self.driver.state()["pos"][::2],[]
        for i in range(-4,5):
            for j in range(-4,5):
                x,z=self.home[0]+2*SIGHT*i,self.home[2]+2*SIGHT*j
                if any(dist((x,z),t)<SIGHT for t in tried): continue
                parts=[(x+a*SIGHT//3,z+b*SIGHT//3) for a in (-2,0,2) for b in (-2,0,2)]
                new=sum(all(max(abs(p-u),abs(q-v))>SIGHT for u,v in self.looked) for p,q in parts)
                if new>=4: rows.append((-new/(100+dist(here,(x,z))+dist(self.home[::2],(x,z))/2),x,z))
        return min(rows)[1:] if rows else None

    def places(self,known,surface):
        """Where to look, one after the other. Later ones depend on what the earlier ones have shown."""
        yield from known
        if self.looked:
            tried=list(known)
            while len(tried)<len(known)+len(SPOTS)//(2 if surface else 1) and (to:=self.fresh(tried)):
                tried.append(to)
                yield to
            if not surface: return  # The survey leaves out clay under water, which can have run dry by now.
        yield from (f for f in self.finds if f not in known)
        yield from ((self.home[0]+dx,self.home[2]+dz) for dx,dz in (SPOTS+FAR if surface else SPOTS))

    def search(self,match,surface=None):
        """Survey here, then walk a ring around the base until something matches. Rows are nearest first.
        For a surface block, skip places already searched and look further out in the end."""
        rows=match(self.look())
        if rows or not self.driver.updated or not self.home: return rows
        print("Nothing suitable loaded here. Scouting.",flush=True)
        known=self.recall(match) if self.recall else []
        if known: print("Known from before",known,flush=True)
        barren=self.barren.setdefault(surface,[]) if surface else []
        for x,z in self.places(known,surface):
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
        if spot and ore.endswith("_ore") and any(dist(spot[::2],d[::2])<=VEIN for d in self.drained.get(mineral(ore),())): return True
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
        item=HOMEGROWN["wood"]+"_planks"
        return item,ceil(ticks/BURN[item])

    def sooty(self,fuel,count,key,path):
        """Whether to fetch coal instead of cutting trees for planks. One trip for coal lasts for hours, a tree for a few loads."""
        coal="minecraft:coal"
        if not fuel.endswith("_planks") or not (self.single and self.had_hammer) or self.local and not self.errand: return False
        if key==coal or coal in path or any(k.endswith("_log") for k in path) or coal in self.failed_sources: return False
        owned=self.holdings()
        return not owned[coal] and owned[fuel]+4*owned[fuel.removesuffix("_planks")+"_log"]<count and "loadout" in self.driver.features

    def ensure(self,key,count=1,trail=()):
        if key in trail or len(trail)>24:
            raise Blocked("Dependency cycle or depth limit at "+key)
        path=trail+(key,)
        self.need[key]=max(self.need[key],count)
        if self.restock and self.stock()[key]<count:
            self.restock(key,count)
        if self.left and self.stock()[key]<count: self.collect_left(lambda job: job["target"]==key,count-self.stock()[key])
        if key in (*METALS,"gtceu:steel_ingot") and self.stock()[key]<count:
            roomy=sum(i["slot"]<36 for i in self.driver.state()["items"])<METAL_ROOM
            # Ore that lies in the chests goes in by the stack. Ten ingots at a time left the furnaces empty beside 200 raw iron.
            count=max(count,min(max(self.demand[key],self.ore_for(key) if roomy else 0),METAL_LOT if roomy else SMELT_BATCH))
        began,unlucky,packed=self.stock()[key],0,False
        while True:
            if not trail: count-=self.taken.pop(key,0)
            if (have:=self.stock()[key])>=count: break
            if self.restock:
                before=self.stock()
                self.restock(key,count)
                if self.stock()!=before: continue
                if self.unpack and self.home and self.crowded() and self.at_base(key)>self.dug(key):
                    self.tidy(True,path)  # It lies in a chest, but the bag had no room for it.
                    was=self.dug(key)
                    if not self.crowded(): self.restock(key,count)
                    if self.stock()[key]>have or self.dug(key)>was: continue
                if self.pack and self.home and not packed and not self.hauling and (taken:=sum(i["slot"]<36 for i in self.driver.state()["items"]))>=35 and self.at_base(key)>self.dug(key):
                    # The bot once mined iron ore for a hammer beside 1063 ingots, because seven hammers and a tool set left no room to take them out.
                    packed=True
                    self.driver.log.event("note",text=f"No room for {key} from storage with {taken} slots taken. Everything else goes into the chests first")
                    self.pack(path)
                    self.restock(key,count)
                    if self.stock()!=before: continue
            if key in self.suppliers:
                self.suppliers[key](count)
                if self.stock()[key]<=have: raise Blocked("No gain from supplier for "+key)
                continue
            inputs={i for r in self.graph.by_item.get(key,[]) if r["type"]==SMELT
                    for part in r["in"] for i in part.get("items",[])}
            if inputs and key not in self.recovered and SMELT not in self.running:  # What cooks now belongs to the job at hand.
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
            by_hand=count-began<HANDFUL and key.endswith(("_plate","_single_wire")) and any(
                r["type"]==CRAFT and key in r["out"][0].get("items",[]) for r in self.graph.by_item.get(key,[]))  # Nobody hammers rubber.
            stations={k:s for k,s in self.stations.items() if not (by_hand and powered(self.stations,k))}
            candidates=self.graph.options(key,self.holdings(),stations)  # Resin from far trees is no better than logs in a chest.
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
            owned=self.holdings()
            kept=RESERVED.get(key,{})
            covers=lambda r: all(owned[i]-kept.get(i,0)>=n*ceil((count-have)/output_count(r,key)) for i,n in requirements(r,owned).items() if not i.endswith(TOOLS))
            if key not in METALS and not covers(candidates[0]):  # The same machine may have another recipe that there is enough for.
                first,kind=candidates[0],candidates[0]["type"]
                part=min((max(0,owned[i]-kept.get(i,0))//n for i,n in requirements(first,owned).items() if not i.endswith(TOOLS)),default=0)
                if part>=PARTIAL and self.stations.get(kind) and any(r["type"]==kind and covers(r) for r in candidates):
                    self.ensure(key,have+part*output_count(first,key),trail)  # The best one as far as it goes, the other one for the rest.
                    continue
                candidates.sort(key=lambda r: not (r["type"]==kind and covers(r)))
                if self.stations.get(kind,{}).get("apart") and not covers(candidates[0]):  # A chest full of green sapphires is worth more than a trip for blue ones.
                    near={r["id"] for r in candidates if r["type"]==kind and self.at_hand(requirements(r,owned),ceil((count-have)/output_count(r,key)))}
                    candidates.sort(key=lambda r: r["id"] not in near)
            if key in SPARE and not covers(candidates[0]):  # What the chests give in another way comes before a trip for the usual one.
                part=0
                for chain in SPARE[key]:
                    if (part:=self.graph.reach(key,chain,owned,self.stations)-owned[key])>0:
                        candidates=[self.graph.by_id[chain[0]]]
                        break
                if 0<part<count-have:
                    self.ensure(key,have+part,trail)
                    continue
            r=candidates[0]
            station=strong(self.stations.get(r["type"]),force(r))
            if self.larger: station=self.larger(r,ceil((count-inv[key])/output_count(r,key))) or station
            ready=(station or {}).get("ready") or self.prepare.get(r["type"])
            looked=None
            def tend():
                """The steam for this load was collected before it started, so a look at the boilers now and then is enough."""
                nonlocal looked
                if station.get("electric") and looked is not None and time.monotonic()-looked<PATROL: return
                ready(r,1)
                looked=time.monotonic()
                if station.get("electric"): self.driver.walk(station["stand"],recover=True)  # Out of reach from the boilers.
            if not ready: tend=None
            molds=lasting(r)
            if r.get("pour"): self.ensure(UNIVERSAL,1,path)
            if needs_table(r):
                self.workstation(BENCH,path)
            if r["type"]==SMELT:
                station={"block":FURNACE,"pos":self.workstation(FURNACE,path)}
                taken=SMELT in self.running  # The job at hand cooks in it. Only the bank is free for side work.
                if not taken: self.driver.reclaim(station["pos"],key,None if self.owned else inputs)
                if self.stock()[key]>=count: continue
                have=self.stock()[key]
                # It took the whole load out. The bag may hold less than before, because other work tidied up meanwhile.
                if self.parallel_smelts and self.parallel_smelts(r,key,count-have,path):
                    continue
                if taken: raise Blocked("The furnace is in use")
                # Something that a machine makes first: order it for the whole smelt, not for one furnace load.
                rest=ceil((count-have)/output_count(r,key))
                for item,n in requirements(r,self.stock()).items():
                    if rest<2 or self.stock()[item]>=n or item in self.sources or item.split(":")[-1].startswith("raw_"): continue
                    lots=self.makeable({item:n},min(64//n,rest))
                    if lots>1:
                        self.ensure(item,n*lots,path)
                        break
                else: lots=1
                if lots>1: continue
            elif station and station.get("own"):
                if r["type"]!=SMELT and r["type"] in self.running:  # The furnace was filled on the side with dust for which someone still stood at the electrolyzer.
                    raise Blocked(f"The {r['type'].split(':')[-1]} is still at work for the job at hand")
                if self.left:
                    held=self.stock()
                    near=[list(s["pos"]) for s in (station,station.get("feeder")) if isinstance(s,dict)]
                    power=max((e.get("eu",0) for e in r.get("tickIn",[])),default=0) if station.get("electric") and not station.get("apart") else 0
                    def clash(job):
                        """In the way, or the boilers do not carry both."""
                        if job["station"].get("apart"): return list(job["station"]["pos"]) in near  # It bothers nobody. The bot waited 20 minutes for it before pouring rubber.
                        if list(job["station"]["pos"]) in near: return True
                        if grid:=station.get("grid"): return job["station"].get("grid")==grid and power+self.pull(grid)>station["both"]
                        return bool(r.get("pour")) or power and self.burden([job]) and not self.carries([power,self.burden([job])])
                    if self.collect_left(clash) and self.stock()!=held: continue
                if self.home: self.driver.walk(station.get("stand",self.home),recover=True)
                # An own machine for many recipes may still hold the load of another one, from before a restart.
                back=None if station.get("mixed") else {i for p in r["in"] for i in p.get("items",[])}
                if "crate" in station: self.driver.reclaim(station["crate"],key,back)  # First, or the machine never comes to rest.
                self.driver.reclaim(station["pos"],key,back)  # Else it works on all that is in there, minutes without anything on the side.
                self.driver.settle(station["pos"],tend)
                self.driver.reclaim(station["pos"],key,back)
                if "crate" in station: self.driver.reclaim(station["out"],key,back)
                if self.stock()[key]>=count: continue
                have=self.stock()[key]
                if station.get("molds"):
                    for entry in self.driver.port("inspect",station["pos"],"up")["items"]:
                        if entry["item"].endswith(("_mold","_lens","_press")) and entry["extractable"]:
                            self.driver.transfer("extract",station["pos"],"up",entry["item"],entry["count"])
                    for mold in molds: self.ensure(mold,1,path)
            one=requirements(r,self.stock())
            batches,fuel,fuel_count=1,None,0
            crafts=ceil((count-have)/output_count(r,key))
            stove=(station or {}).get("own")
            if (r["type"]==CRAFT or stove) and crafts>1 and self.restock and not self.crowded():
                # Opening the chest takes three seconds, a craft half a second. So bring enough for the whole row.
                # A machine can stand a minute away, so its next loads come along too.
                away=self.holdings()
                for item,n in one.items():
                    short=self.stock()[item]<n*min(crafts,self.load(r,station,key) if stove else 1)
                    most=max(64,n*self.load(r,station,key)) if "crate" in (station or {}) else 64
                    if short and not item.endswith(TOOLS): self.restock(item,min(most,n*crafts,away[item]))
            # Recheck after every dependency. A shared intermediate may consume an earlier input.
            try:
                for _ in range(12):
                    req=one.copy()
                    size=SMELT_BATCH if r["type"]==SMELT else self.load(r,station,key)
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
                            if station and station.get("apart") and key not in self.scarce:  # Its boilers burn 240 coal before they give any steam.
                                most=min(size,self.most,ceil(max(count-have,self.planned[key])/output_count(r,key)))
                                # One gem was missing for the load that the job needs, and the furnace stood empty for 43 minutes.
                                if (some:=self.fair_part(one,batches,most)): batches=most=some
                                # 43 gems were in the bag, and the bot went mining to make the load 64.
                                if batches<most and self.at_hand(one,max(batches,ceil(most/4))): most=max(batches,self.makeable(one,most))
                                elif self.local and not self.errand: most=batches  # Nobody goes for more now.
                                batches=most
                            for i in one:  # Cooled in portions while the furnace goes on. 47 lay ready beside an empty bath.
                                if burns(i): batches=min(batches,max(PORTION,self.stock()[i]//one[i]))
                        req=Counter({i:n*batches for i,n in one.items()})
                    if pour:=r.get("pour"): req[pour["item"]]-=min(req[pour["item"]],self.brewed()[pour["item"]])
                    if r["type"]==SMELT:
                        fuel,fuel_count=self.fuel(batches*r.get("ticks",200),inv-req,key)
                        if self.sooty(fuel,fuel_count,key,path): fuel,fuel_count="minecraft:coal",ceil((batches*r.get("ticks",200)+20)/BURN["minecraft:coal"])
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
                            needed=min(max(needed,LOADED),self.trip(item,needed,ahead))
                            self.outlook[item]=max(self.outlook[item],needed)
                        self.ensure(item,needed,path)
            except Depleted as failure:
                if (station or {}).get("apart") and key not in self.scarce:
                    print("A smaller load will do.",failure,flush=True)
                    self.scarce.add(key)
                    continue
                if failure.key not in routed: raise
                print("Trying another source.",failure,flush=True)
                continue
            if req-self.stock(): raise Blocked("Ingredients competing for the same stock")
            if r["type"]==CRAFT:
                if self.unpack and self.home and not self.errand and self.crowded():
                    self.tidy(True,(*path,*req))
                if needs_table(r): self.workstation(BENCH,(*path,*req))  # Last, because putting things away ends at the drawers.
                if req-self.stock(): continue
                have=self.stock()[key]  # Fetching a part can put some of this in a chest.
                bag,n=self.stock(),1
                if "crafts" in self.driver.features:  # Everything that the parts in the bag are enough for, in one go.
                    n=max(1,min(64,ceil((count-have)/output_count(r,key)),*(bag[i]//k for i,k in one.items() if not i.endswith(TOOLS)),
                                *(self.driver.left(i) or 64 for i in one if i.endswith(TOOLS))))  # A tool that breaks in the middle ends it with an error.
                done=self.driver.do("craft",recipe=r["id"],**(dict(count=n) if n>1 else {})) or {}
                self.outlook[key]-=output_count(r,key)*done.get("times",1)
            else:
                if fuel: req[fuel]-=fuel_count
                if station.get("molds") and any(not self.stock()[m] for m in molds):
                    for mold in molds: self.ensure(mold,1,path)  # Put away while the ingredients came in.
                    if +req-self.stock(): continue
                if self.home and r["type"]==SMELT: self.driver.walk(self.home,recover=True)
                if "stand" in station: self.driver.walk(station["stand"],recover=bool(station.get("own")))
                power=max((e.get("eu",0) for e in r.get("tickIn",[])),default=0) if station.get("electric") else 0
                before=self.running
                self.running={**before,r["type"]:power}
                try:
                    if ready: ready(r,batches)
                finally: self.running=before
                if ready:
                    looked=time.monotonic()
                    if +req-self.stock(): continue  # Work done while steam built up used an ingredient.
                    if "stand" in station: self.driver.walk(station["stand"],recover=bool(station.get("own")))
                if station.get("molds"):
                    for mold in molds: self.driver.transfer("insert",station["pos"],"up",mold,1)
                if key not in GEMS: self.outlook[key]-=batches*output_count(r,key)  # On its way.
                self.running={**before,r["type"]:power}
                rest={}
                if station.get("apart"):
                    def keep(job): self.left[tuple(station["pos"])]=dict(job,kind=r["type"],eu=power,tend=tend,molds=[])
                    if not (station.get("molds") and molds): rest=dict(enough=count-have,keep=keep)
                    rest["queued"]=self.ahead_of(r["type"],station,+req)
                try: made=self.driver.process(r,station,+req,key,fuel,batches,fuel_count,tend,**rest)
                except Left as e:
                    e.job.update(kind=r["type"],eu=power,tend=tend,molds=molds if station.get("molds") else [])
                    self.left[tuple(station["pos"])]=e.job
                    raise
                finally: self.running=before
                if station.get("molds"):
                    for mold in molds: self.driver.transfer("extract",station["pos"],"up",mold,1)
            # Work done while the machine ran may have used some of this, so count what came out.
            gain=self.stock()[key]-have if r["type"]==CRAFT else made
            if key not in GEMS: self.demand[key]-=gain
            self.planned[key]-=gain+(self.baking()[key] if r["type"]!=CRAFT else 0)
            if gain<=0 and by_luck(r,key) and (unlucky:=unlucky+1)<6: continue
            if gain<=0:
                raise Blocked("No net inventory gain from "+r["id"])

    def bakes(self,kind,item):
        """What a machine makes of this alone. None when that is not clear."""
        fits=[r for r in self.graph.by_id.values() if r["type"]==kind and not too_hot(self.stations.get(kind),r) and not any("fluids" in p for p in r["in"])
              and {k for p in r["in"] if p.get("chance")!=0 for k in p.get("items",())}=={item}]
        return fits[0] if len(fits)==1 else None

    def ahead_of(self,kind,station,inputs):
        """Seconds that a blast furnace still needs for another load. Its bus gives nothing back, and it ends what it began.
        The bot stood there for minutes with one stainless steel dust behind 29 of aluminium."""
        if "control" not in station: return 0
        seconds=0
        for i in self.driver.port("inspect",station["pos"],station.get("input","up"))["items"]:
            if i["item"] in inputs: continue
            r=self.bakes(kind,i["item"])
            if not r: continue
            power=max((e.get("eu",0) for e in r.get("tickIn",[])),default=0)
            speed=2**max(0,int(log(max(1,station.get("volts",power)/power),4)+1e-9)) if power else 1
            seconds+=i["count"]/r["in"][0].get("count",1)*r["ticks"]/20/speed
        return seconds

    def burden(self,jobs):
        """EU a tick that these loads still take from the common boilers."""
        return sum(j["eu"] for j in jobs if not j["station"].get("apart") and not j["station"].get("grid") and j["ready"]>time.monotonic())

    def pull(self,grid):
        """The same for a row with its own generator."""
        running=[eu for kind,eu in self.running.items() if (strong(self.stations.get(kind),eu) or {}).get("grid")==grid]
        return sum(running)+sum(j["eu"] for j in self.left.values() if j["station"].get("grid")==grid and j["ready"]>time.monotonic())

    def carries(self,loads):
        """Do the boilers keep all of these running? One strong machine lives off full tanks, and a light one beside it hardly counts."""
        return sum(loads)<=self.both or sum(loads)-max(loads)<=LIGHT

    def collect_left(self,which,enough=None):
        """Take out what side work left in its machine, after waiting for the rest of it. True when there was something.
        A machine with its own power goes on with the rest when enough has come out."""
        found=False
        for pos,job in list(self.left.items()):
            if pos not in self.left or not which(job): continue
            del self.left[pos]
            key,station,before=job["target"],job["station"],self.running
            self.running={**before,job["kind"]:job["eu"]}
            try:
                self.driver.walk(station.get("stand",self.home),recover=True)
                made=self.driver.finish(job,job["tend"],leave=False,**(dict(enough=enough,keep=self.leaves(pos)) if enough and station.get("apart") else {}))
                for mold in job["molds"]: self.driver.transfer("extract",station["pos"],"up",mold,1)
            except Halt: raise
            except Blocked as e:  # The next load of that machine takes out whatever is in it.
                print("Left",key,"in its machine.",e,flush=True)
                continue
            finally: self.running=before
            found=True
            if key not in GEMS: self.demand[key]-=made
            if key in self.todo:
                self.todo[key]-=made
                if self.todo[key]<1: del self.todo[key]
        return found

    def wake(self,kind,station):
        """Switch a furnace on again that gave up, with fuel for what is in it. Fuel was only made for new loads,
        so 27 aluminium waited in a furnace without any while seven drums of oil stood beside it."""
        if self.waking or self.driver.port("inspect",station["control"],"up").get("isWorkingEnabled")!="false": return False
        if feed:=self.prepare.get(kind):
            inside=Counter()
            for i in self.driver.port("inspect",station["pos"],station.get("input","up"))["items"]: inside[i["item"]]+=i["count"]
            self.waking=True
            try:
                for item,n in inside.items():
                    if r:=self.bakes(kind,item): feed(r,max(1,n//r["in"][0].get("count",1)))
            except Halt: raise
            except Blocked as e:
                print("No fuel for what is in the furnace.",e,flush=True)
                return False
            finally: self.waking=False
            self.driver.walk(station["stand"],recover=True)
        return bool(self.driver.awake(station))

    def look_inside(self):
        """What a run before this one left in a machine with its own power. It went on alone, and the plan would order the same again.
        While something bakes, it is looked after every few minutes: without power it switches itself off, and nobody noticed for half an hour."""
        for kind,station in list(self.stations.items()):
            if not station.get("apart") or "control" not in station: continue
            pos=tuple(station["pos"])
            if kind in self.recalled and pos not in self.left: continue  # Once is enough for an empty one.
            self.recalled.add(kind)
            if pos in self.left:
                if time.monotonic()<self.checked.get(kind,-inf)+LOOK: continue
                if dist(self.driver.state()["pos"],station["stand"])>REMOTE: continue
                self.checked[kind]=time.monotonic()
                self.driver.walk(station["stand"],recover=True)
                if self.wake(kind,station): self.left[pos]["ready"]=time.monotonic()+self.ahead_of(kind,station,{})
                continue
            self.driver.walk(station["stand"],recover=True)
            inside=Counter()
            for i in self.driver.port("inspect",station["pos"],station.get("input","up"))["items"]: inside[i["item"]]+=i["count"]
            view=self.driver.port("inspect",station["control"],"up")
            woken=inside and self.wake(kind,station)
            exit,way=station.get("out",station["pos"]),station.get("output","down")
            for item in {i["item"] for i in self.driver.port("inspect",exit,way)["items"] if burns(i["item"])}: self.driver.take(exit,way,item,0)
            fits={i:r for i in inside if (r:=self.bakes(kind,i))}
            if not fits: continue  # The next load takes it out.
            most=max(fits,key=inside.get)  # With a second load in it, that one comes out along with the first.
            r=fits[most]
            product=next(p["items"][0] for p in r["out"] if p.get("items"))
            each=output_count(r,product)
            done=0 if burns(product) else sum(i["count"] for i in self.driver.port("inspect",station["out"],station.get("output","down"))["items"] if i["item"]==product)
            busy=not woken and view.get("getStatus")=="WORKING"
            n=inside[most]//r["in"][0].get("count",1)+(busy and len(inside)==1)
            self.checked[kind]=time.monotonic()
            self.left[pos]=dict(recipe=r,station=station,inputs={most:inside[most]},target=product,batches=n+done//each,ready=time.monotonic()+self.ahead_of(kind,station,{})+busy*r["ticks"]/20,
                                kind=kind,eu=max((e.get("eu",0) for e in r.get("tickIn",[])),default=0),tend=None,molds=[])
            print("Still baking",self.left[pos]["batches"]*each,product,flush=True)

    def leaves(self,pos):
        def keep(job): self.left[tuple(pos)]=job
        return keep

    def baking(self):
        """What will still come out of the machines with their own power. Nobody has to wait there for all of it."""
        return Counter({j["target"]: j["batches"]*output_count(j["recipe"],j["target"]) for j in self.left.values() if j["station"].get("apart")})

    def load(self,r,station,key):
        """Batches that go into a machine at once. As many as fit in one slot each, and as the power lasts for."""
        size=(station or {}).get("batch",1)
        if r.get("melt") or r.get("pour"): size=min(size,8)  # The tank holds no more.
        if r.get("wash"): size=min(size,max(1,TANK//r["wash"]))
        if room:=(station or {}).get("room"): size=min(size,*(max(1,room//p["count"]) for p in r["out"] if p.get("fluids") and p.get("count")),size)
        solid=lambda p: p.get("items") and p["items"][0][0]!=MB
        most=max([output_count(r,key)*(key[0]!=MB),1,*(p.get("count",1) for p in r["in"] if solid(p) and p.get("chance")!=0)])
        if r.get("cells"): size=min(size,*(max(1,TANK//p["count"]) for p in (*r["in"],*r["out"]) if p.get("items") and not solid(p)))
        if (station or {}).get("apart"):  # Its buses have four slots. One stack of each goes in and three may come out.
            goes=max(p.get("count",1) for p in r["in"] if p.get("items") and p.get("chance")!=0)
            return max(1,min(64//goes,192//output_count(r,key)))
        if (station or {}).get("slow"): size=max(1,self.on_steam(r))  # Whatever runs dry is started over.
        size=max(1,min(size,64//most))
        if "crate" in (station or {}):  # Several stacks of each, for ten minutes at the most.
            size=max(1,min(station["batch"]//most,PATIENCE//max(1,r.get("ticks",1))))
        return min(size,self.fits(r)) if self.fits and (station or {}).get("electric") and "control" not in station else size

    @staticmethod
    def drain(r):
        """Steam in mB that one batch takes out of a small steam machine beyond the 5 mB a tick from its own boiler."""
        eu=max((e.get("eu",0) for e in r.get("tickIn",[])),default=0)
        return 2*r["ticks"]*(2*eu-5)  # It takes twice as long as the recipe says. 1 EU is 2 mB.

    @classmethod
    def on_steam(cls,r):
        """Batches that a full tank carries in a small steam machine."""
        if not max((e.get("eu",0) for e in r.get("tickIn",[])),default=0): return 1
        lost=cls.drain(r)
        return 64 if lost<=0 else min(64,int(14000//lost))

    def at_hand(self,one,n):
        """Whether what is owned is enough for this many batches, without a trip."""
        plan=self.graph.expand({i:k*n for i,k in one.items()},1,self.holdings(),self.stations)
        return not plan["unresolved"] and not plan["raw"]

    def fair_part(self,one,batches,most):
        """What to load now when the whole load needs a trip first. Zero when nothing is missing, or when it is not worth it."""
        if self.at_hand(one,batches): return 0
        some=self.makeable(one,batches)
        return some if some>=max(PORTION,ceil(most/4)) else 0

    def bake_ahead(self,jobs):
        """Fill a furnace with power of its own before a trip. It is what everything waits for, so it should never stand empty."""
        for job in sorted(jobs,key=lambda j: -j["batches"]):  # The largest load first.
            station=self.stations.get(job["type"]) or {}
            if not station.get("apart") or tuple(station["pos"]) in self.left: continue
            r,item=self.graph.by_id[job["recipe"]],job["item"]
            one=requirements(r,self.holdings())
            later=ceil(self.planned[item]/output_count(r,item))  # The next stages need it as well.
            n=self.makeable(one,min(self.load(r,station,item),max(job["batches"],later)))
            if n<PORTION or not self.at_hand(one,n): continue
            if time.monotonic()<self.unbaked.get(item,0): continue  # It failed a moment ago, and nothing changes that fast.
            # What is there goes in at once. For 64 aluminium dust, 20 every five minutes, the furnace stood empty for a quarter of an hour.
            there=lambda: min(self.holdings()[i]//k for i,k in one.items() if not i.endswith(TOOLS))
            # With too little there, a full load of the machine before it. Only 8 at a time went through three machines for nothing.
            lots=[self.load(self.graph.by_id[j["recipe"]],self.stations.get(j["type"]),j["item"])*output_count(self.graph.by_id[j["recipe"]],j["item"])//one[j["item"]]
                  for j in jobs if j["item"] in one and j["type"] in self.stations]
            n=min(n,there() if there()>=PORTION else min([lot for lot in lots if lot>=PORTION],default=n))
            driver,before=self.driver,(self.making,self.local)
            waits=driver.leave,driver.meanwhile
            def fill(n):
                driver.leave,driver.meanwhile=lambda: True,None
                self.making,self.local=self.making|{item},True
                try: self.ensure(item,self.stock()[item]+n*output_count(r,item))
                except Left: pass
                finally:
                    driver.leave,driver.meanwhile=waits
                    self.making,self.local=before
            try:
                self.most=n
                try: fill(n)
                except Halt: raise
                except Blocked as e:
                    # 60 dust lay in the chest, and for four more the furnace stood empty during a trip of 25 minutes.
                    ready=min(n-1,there())
                    if ready<PORTION: raise
                    print("A smaller load for the furnace.",e,flush=True)
                    self.most=ready  # Or it would count on the same missing part again.
                    fill(n:=ready)
                finally: self.most=inf
            except Halt: raise
            except Blocked as e:
                print("Furnace not filled before the trip.",e,flush=True)
                driver.log.event("note",text=f"Furnace not filled with {item.split(':')[-1]}. {e}")
                self.unbaked[item]=time.monotonic()+AGAIN
                continue
            driver.log.event("note",text=f"{n} loads for {item.split(':')[-1]} bake during the trip")
            return True
        return False

    def coal_up(self,plan):
        """A pile of coal before it runs out. Side work never leaves the base for fuel, so without coal the furnaces stood still for hours."""
        coal="minecraft:coal"
        if self.local or self.errand or not (self.single and self.had_hammer) or "loadout" not in self.driver.features: return
        owned=self.holdings()
        if owned[coal]+2*owned["gtceu:raw_coal"]>=PILE or coal in self.failed_sources: return
        # Nearly without any, every side job that needs a furnace, steel or a board stops.
        if owned[coal]+2*owned["gtceu:raw_coal"]>=FIRE and not any(j["type"]==SMELT for j in plan["jobs"]): return
        try: self.ensure(coal,PILE)
        except Halt: raise
        except Blocked as e: print("No pile of coal.",e,flush=True)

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
        plan=self.graph.expand(goals,1,self.stock(),self.stations,limit=DEEP)
        blocked={k:n for k,n in plan["unresolved"].items() if k not in METALS and k not in self.suppliers and not k.split(":")[-1].startswith("raw_")}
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
        self.collect_left(lambda job: not job["station"].get("apart") or job["ready"]<=time.monotonic())  # The plan has to count it.
        if self.unpack: self.unpack()
        self.look_inside()
        baking=self.baking()
        plan=self.graph.expand(goals,1,self.holdings()+self.brewed()+baking,self.stations,limit=DEEP)
        blocked={k:n for k,n in plan["unresolved"].items() if k not in METALS and k not in self.suppliers and not k.split(":")[-1].startswith("raw_")}
        if blocked: raise Blocked("No route yet for "+", ".join(f"{n} {k}" for k,n in blocked.items()))
        spares={}
        if self.amounts and (extras:=self.amounts(goals,plan)):
            # The job comes first. What is only for later is made while a machine runs anyway, or not at all.
            for job in self.graph.expand({**goals,**extras},1,self.holdings()+self.brewed()+baking,self.stations,limit=DEEP)["jobs"]:
                if job["item"] in extras: spares[job["item"]]=spares.get(job["item"],0)+job["made"]
            for job in plan["jobs"]:
                if job["item"] in spares: spares[job["item"]]-=job["made"]
        made,used=Counter(),Counter()
        for job in plan["jobs"]:
            if job["item"] in METALS: continue  # Getting metal has its own logic.
            made[job["item"]]+=job["made"]
            for item,n in requirements(self.graph.by_id[job["recipe"]],self.holdings()+made).items():
                if not item.endswith(TOOLS): used[item]+=n*job["batches"]
        used-=self.brewed()
        baked=False
        # Trips first. Metal taken out before one only goes back into the chests.
        used.pop("minecraft:water_bucket",None)  # Fetched two at a time, when needed.
        for item,n in sorted(used.items(),key=lambda row: self.holdings()[row[0]]>=row[1]):
            if item not in made:
                # Taken out at its turn. All at once overfills the bag, and a new plan puts everything back: 40 seconds three times over.
                if self.unpack and self.holdings()[item]>=n: continue
                if baking[item] and self.holdings()[item]+baking[item]>=n: continue  # Taken out at its turn.
                if item in FARMED and self.farm and 2*self.holdings()[item]>=n: continue  # The rest grows at the base meanwhile.
                self.pause()
                if self.holdings()[item]<n and not baked:
                    baked=self.bake_ahead(plan["jobs"])
                    self.coal_up(plan)
                self.ensure(item,n)
        if not baked: baked=self.bake_ahead(plan["jobs"])  # First of all, not when its turn comes. It takes longer than all the rest.
        if baked:
            self.coal_up(plan)  # The furnace is busy now, so there is time for a trip.
            return self.batch(goals)  # Some of what was planned with is in the furnace now.
        # The whole total of a part is made at its turn, so everything that it is made of has to come before it. The plan alone
        # does not ensure that: with some ingots in stock, plates come first, and then the ingots were made twice.
        inputs,order={},{}
        for job in plan["jobs"]: inputs.setdefault(job["item"],Counter()).update(requirements(self.graph.by_id[job["recipe"]],self.holdings()+made))
        def visit(item,trail=()):
            if item in order or item in trail or item not in made: return
            for i in inputs[item]: visit(i,(*trail,item))
            order[item]=made[item]
        for item in made: visit(item)
        outer=self.todo,self.jobs,self.making,self.spares
        about=self.inputs,self.rank
        self.inputs,self.rank=inputs,{item:i for i,item in enumerate(order)}
        self.todo,self.jobs,self.making,self.spares=order,plan["jobs"],set(),{i:n for i,n in spares.items() if n>0 and i not in goals}
        try: self.work_off(plan)
        finally:
            self.todo,self.jobs,self.making,self.spares=outer
            self.inputs,self.rank=about
        for item,n in goals.items(): self.ensure(item,n)

    def bring(self,item):
        """All of it from the chests, so that asking for more really makes more. A plan only counts what is missing beyond the stock."""
        owned,stock=self.holdings()[item],self.stock()[item]
        if self.restock and stock<owned<=stock+AT_HAND and not item.endswith(TOOLS): self.restock(item,owned)

    def work_off(self,plan):
        while self.todo:  # Some of it may get done while a machine is running.
            item=self.turn()
            n=self.todo.pop(item)
            if burns(item): continue  # What cools them asks for them, in portions. As a step of its own it takes until the last one is baked.
            self.pause()
            if self.unpack and self.home and self.crowded():
                self.tidy(True,(item,*(i for job in plan["jobs"] if job["item"]==item
                                       for i in requirements(self.graph.by_id[job["recipe"]],self.stock()))))
            self.making={item}
            self.bring(item)
            self.taken.clear()
            self.ensure(item,self.stock()[item]+n)

    def turn(self):
        """The next part. While side work is still in a machine, something that needs neither it nor its machine comes first."""
        busy=[j for j in self.left.values() if j["ready"]-time.monotonic()>5]
        items,kinds={j["target"] for j in busy},{j["kind"] for j in busy}
        for item in self.todo if busy else ():
            if item in items or self.inputs.get(item,{}).keys()&(self.todo.keys()|items): continue
            if item in self.inputs and not any(j["type"] in kinds for j in self.jobs if j["item"]==item): return item
        return next(iter(self.todo))

    def early(self,product,skip=(),stove=True,seconds=3600):
        """A later part of the job at hand that everything is there for, while something else runs. None when there is nothing."""
        if not (self.todo or self.spares or self.coming) or self.crowded(): return None
        owned=self.holdings()
        loads=[eu for kind,eu in self.running.items() if not any((strong(self.stations.get(kind),eu) or {}).get(k) for k in ("apart","grid"))]  # Some have their own turbines.
        loads+=[self.burden([job]) for job in self.left.values()]
        full={job["kind"] for job in self.left.values()}
        def free(kind,eu):
            if kind==CRAFT: return True
            if kind==SMELT: return stove
            station=strong(self.stations.get(kind,{}),eu)
            if product=="steam" or kind in self.running or kind in full or not station: return False
            if station.get("grid"): return eu+self.pull(station["grid"])<=station["both"]
            if station.get("electric") and seconds<HEAT_UP and self.cold and self.cold(): return False  # Its steam would take longer than the wait.
            if station.get("slow") and seconds<HEAT_UP/3: return False  # Its small boiler is mostly cold, and then the job at hand waits for this one.
            # Two machines at once only when hot boilers carry both. One that runs dry loses its progress.
            return bool(station.get("slow")) or bool(station.get("electric")) and self.carries([*loads,eu])
        self.part,self.idle={},{}  # Why each part has to wait, for the log.
        for item in self.todo:
            if item in skip or item==product:
                self.idle[item]="skipped" if item in skip else "is being made"
                continue
            need,kinds=Counter(),{}
            if item in SPARE and (some:=self.at_once(item,owned,product,free)):
                self.part={item:some}
                return item
            for job in self.jobs:
                if job["item"]!=item: continue
                r=self.graph.by_id[job["recipe"]]
                kinds[r["type"]]=max(kinds.get(r["type"],0),*(e.get("eu",0) for e in r.get("tickIn",[])),0)
                for i,n in requirements(r,owned).items():
                    need[i]=max(need[i],n) if i.endswith(TOOLS) else need[i]+n*job["batches"]
            if not kinds or not all(free(*row) for row in kinds.items()):
                self.idle[item]="busy "+" ".join(k.split(":")[-1] for k,eu in kinds.items() if not free(k,eu))
                continue
            if any(owned[i]<n for i,n in need.items()) or need.keys()&(self.making|{product}):
                if not (some:=self.portion(item,need,owned,product)):
                    self.idle[item]="needs "+" ".join(i.split(":")[-1] for i,n in need.items() if owned[i]<n or i in self.making or i==product)
                    continue
                self.part={item:some}
            return item
        # Only from what the rest of the job leaves over, and in one step from what is there.
        for job in self.jobs:
            if job["item"] in self.todo or job["item"] in self.making:
                for i,n in requirements(self.graph.by_id[job["recipe"]],owned).items():
                    if not i.endswith(TOOLS): owned[i]-=n*job["batches"]
        if self.spares and not self.making&set(self.spares):
            for item,n in self.spares.items():
                if item in skip or item==product: continue
                rows=self.graph.options(item,owned,{**self.stations,**self.hidden})
                # What a machine makes can wait for it. By hand a plate takes twice the metal.
                for r in rows if not rows or rows[0]["type"]==CRAFT else [r for r in rows if r["type"]!=CRAFT]:
                    one=requirements(r,owned)
                    lots=ceil(n/output_count(r,item))
                    if one.keys()&(self.making|{product}) or not free(r["type"],max((e.get("eu",0) for e in r.get("tickIn",[])),default=0)): continue
                    if all(owned[i]>=k*(1 if i.endswith(TOOLS) else lots) for i,k in one.items()): return item
        if self.extra.keys()&self.making: return None  # One at a time, or the job itself has to wait for all of them.
        now=Counter()
        for job in self.jobs: now[job["item"]]+=job["made"]
        for item,n in self.coming.items():
            if (want:=n-now[item])<1 or item in skip or item==product or item in self.making: continue
            for r in self.graph.options(item,owned,self.stations):
                station,one=self.stations.get(r["type"]),requirements(r,owned)
                if not station or r["type"]==SMELT or one.keys()&(self.making|{product}): continue
                if not free(r["type"],max((e.get("eu",0) for e in r.get("tickIn",[])),default=0)): continue
                # The same reserve as in ensure, or the lot is sized for a recipe that is then not used.
                if any(owned[i]-n<one.get(i,0) for i,n in RESERVED.get(item,{}).items() if i in one): continue
                # Half of each metal stays for the job at hand and for tools.
                most=min(((owned[i]-RESERVED.get(item,{}).get(i,0))//(2 if i in METALS else 1)//k for i,k in one.items() if not i.endswith((*TOOLS,"_mold"))),default=0)
                if any(owned[i]<k for i,k in one.items()): continue
                lots=min(most,ceil(want/output_count(r,item)),self.load(r,station,item),max(1,int(seconds*20//max(1,r["ticks"]*station.get("slow",1)))))
                if lots<min(4,ceil(want/output_count(r,item))): continue
                self.extra={item:lots*output_count(r,item)}
                return item
        return None

    def at_once(self,item,owned,product,free):
        """What one of several ways to a part gives right now. 276 nuggets lay in a chest while everything waited for ingots from
        the blast furnace."""
        for job in self.jobs:
            if job["item"]!=item: continue
            r=self.graph.by_id[job["recipe"]]
            one=requirements(r,owned)
            if one.keys()&(self.making|{product}) or not free(r["type"],force(r)): continue
            lots=min((owned[i]//n for i,n in one.items()),default=0)
            if lots>0: return min(lots*output_count(r,item),self.todo[item])
        return 0

    def portion(self,item,need,owned,product):
        """One machine load from what is there already of a part that is still being made. 270 of 400 rubber dust lay in a chest
        while the smelter for it stood still. 0 when anything else is missing or it is not worth it."""
        recipes={job["recipe"] for job in self.jobs if job["item"]==item}
        if product not in self.making or product not in need or len(recipes)!=1: return 0
        if any(owned[i]<n for i,n in need.items() if i!=product) or need.keys()&(self.making-{product}): return 0
        r=self.graph.by_id[recipes.pop()]
        station,made=self.stations.get(r["type"]),output_count(r,item)
        if not station: return 0
        lots=min(owned[product]//requirements(r,owned)[product],self.todo[item]//made,self.load(r,station,item))
        return lots*made if lots>=PARTIAL else 0

    def make_early(self,item):
        """Make it now, in full. It goes back to the front of the list when that does not work."""
        book=next(b for b in (self.todo,self.spares,self.extra) if item in b)
        n,before,main=book.pop(item),self.making,book is self.todo
        used,some=Counter(),self.part.pop(item,0) if main else 0
        if some:
            r=next(self.graph.by_id[j["recipe"]] for j in self.jobs if j["item"]==item)
            used.update({i:k*(some//output_count(r,item)) for i,k in requirements(r,self.holdings()).items() if i in before})
            rest,n=n-some,some
            if rest>0:
                self.todo={item:rest,**self.todo}
                self.todo=dict(sorted(self.todo.items(),key=lambda row: self.rank.get(row[0],-1)))
        if book is self.extra: self.extra={item:n}  # Stays there until it is done, so that no second one starts meanwhile.
        self.making=before|{item}
        self.bring(item)
        start=self.stock()[item]
        done,local=False,self.local
        self.local=True
        try:
            self.ensure(item,start+n)
            done=True
            self.taken+=used
            if item in self.coming and not main: self.coming[item]-=n
        except Left:  # Collected when it is needed, when that machine is, or during a later wait.
            self.taken+=used
            if item in self.coming and not main: self.coming[item]-=n
        finally:
            self.making,self.local=before,local
            if self.extra.get(item)==n and item not in before: self.extra={}
            if not done and main:
                self.todo={**self.todo,item:self.todo.get(item,0)+max(1,n-max(0,self.stock()[item]-start))}
                self.todo=dict(sorted(self.todo.items(),key=lambda row: self.rank.get(row[0],-1)))
        return True

    def pause(self):
        if self.between and not self.errand and not self.hauling: self.between()

    def stoke(self,ticks,raw):
        """Bring coal for a long smelt when some is known nearby, otherwise plan on oak planks."""
        try:
            if "minecraft:coal" in self.failed_sources: raise Depleted("minecraft:coal","Already looked for coal.")
            more,owned=ceil(ticks/1600),self.holdings()
            # A new hammer took one coal, and for that the bot walked 200 blocks to a vein.
            if more<FIRE and self.drained.get("coal") and owned["minecraft:coal"]+2*owned["gtceu:raw_coal"]<self.stock()["minecraft:coal"]+more:
                raise Depleted("minecraft:coal",f"Not worth a trip for {more}.")
            self.ensure("minecraft:coal",self.stock()["minecraft:coal"]+more)
        except Halt: raise
        except Blocked as e:
            print("No coal, using planks.",e,flush=True)
            log=HOMEGROWN["wood"]+"_log"
            if (short:=ceil(ticks/1200)-self.holdings()[log])>0: raw[log]+=short  # 53 were there, and the bot went to look for the 54th.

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
