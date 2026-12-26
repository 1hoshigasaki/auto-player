# GTNH 2.9.x: from an empty world to the first LuV machines

The plan is data in `packs/gtnh/progression.json`: 213 milestones in eight ages, with sources on each. `packs/gtnh/progression.py` picks the next tasks. Order comes from the [quest book, branch 2.9.x](https://github.com/GTNewHorizons/GT-New-Horizons-Modpack/tree/release/2.9.x/config/betterquesting/DefaultQuests), strategy from the [wiki](https://wiki.gtnewhorizons.com/wiki/Stone_Age). Nothing was tested in the game. "About" in a checklist marks an amount that is our own. `lines` on a step names the production lines that serve it.

Pollution is switched off in this run, so no step plans against it.

Power follows [gtnh-power.md](gtnh-power.md): solar boilers beside the wood boilers in LV (97), 52 gas turbines on benzene in MV, 74 in HV, 32 large gas turbines in EV. Vacuum reactors in IV are an optional second leg.

    python packs/gtnh/progression.py lv --done stone,steam     checklist of an age
    python packs/gtnh/progression.py next --done stone,steam   tasks to start now
    python packs/gtnh/progression.py path                      longest chain

A gate is something the next age waits for. Several gates are our choice (power, water, storage), so that no age starts on a weak base. The pack itself would let you go on.

## What matters in each age

**Stone.** Site, food, coke oven, copper, tin and iron, then the [water tank](https://wiki.gtnewhorizons.com/wiki/Water_Tank) before the first boiler. Send every worker to another vein. *Time is lost* on too little clay and wood, and on a base that is planned too small.

**Steam.** Everything waits for steel: 240 s an ingot with coke, 360 s with charcoal, so [4 to 8 furnaces](https://wiki.gtnewhorizons.com/wiki/Bricked_Blast_Furnace) run all the time. The quest line then goes Nether, sulfur, rubber, cable, first circuit. *Time is lost* on gypsum and calcite, and on machines that stall for steam.

**LV.** One [full Railcraft boiler](https://wiki.gtnewhorizons.com/wiki/Railcraft_Boiler): 7200 L/s of steam, 45 L/s of water, more than two hours to warm up. Light it early. At the same time others fetch nickel, lead and cryolite from the [Twilight Forest](https://wiki.gtnewhorizons.com/wiki/Twilight_Forest) and look for mica. *Time is lost* when the blast furnace is planned and there is no nickel or mica.

**MV.** The key is two MV energy hatches. They need silicon wafers and lubricant, and they open stainless steel and kanthal. Kanthal opens solar grade ingots, transistors and HV circuits. *Time is lost* on mesa clay, on the first silicon line, on [grossular for manganese](https://wiki.gtnewhorizons.com/wiki/Medium_Voltage_(MV)), and on plastic started too late.

**HV.** Fuel first: an HV generator burns [four times the fuel](https://wiki.gtnewhorizons.com/wiki/High_Voltage_(HV)). Then cleanroom, EV circuits, vacuum freezer and distillation tower, IV circuit, rocket, Moon. *Time is lost* on stainless steel (about 56 ingots for each tower layer), on 37 heavy plates with their explosives, and on going home from the Moon with too little titanium ore and no meteoric iron.

**EV.** AE2 at once, since crafting by hand is what burns people out. Start radon on the first day (75 minutes for each decay). TPV coils, first tungstensteel, nano circuits, tier 2 rocket, Mars, then tungstensteel in bulk and graphene. *Time is lost* on platinum, epoxid and power that was not raised before the machines.

**IV.** IV parts, IV assembler, several circuit assemblers. The [platinum line](https://wiki.gtnewhorizons.com/wiki/Platinum_Line) has about 50 steps and can be split between four workers. *Time is lost* on radon, on that line, and on power, which reaches [hundreds of thousands of EU/t](https://wiki.gtnewhorizons.com/wiki/Insane_Voltage_(IV)).

They open the way to LuV: HSS-S, [ruridit](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/bartworks/system/material/WerkstoffLoader.java#L1351), rhodium-plated palladium, indalloy 140, samarium and YBCO. Several furnaces for them pay off, see "Scale it" in `docs/gtnh-lines.md`.

**LuV.** Motors, pumps, arms and emitters come [only out of the assembly line](https://wiki.gtnewhorizons.com/wiki/Ludicrous_Voltage_(LuV)), with a data stick for each part and AE2 to fill it. Then hull, LuV assembler, superconductor, energy hatch, circuit assembler, circuit assembly line. *Time is lost* on the superconductor: it melts at [6000 K](https://github.com/GTNewHorizons/NewHorizonsCoreMod/blob/2.9.108/src/main/java/com/dreammaster/gthandler/recipes/BlastFurnaceRecipes.java#L650), so HSS-S coils are no luxury.

## Goal: which IV circuit?

The first IV circuit is the mainframe. It is already made in **HV**, with an HV circuit assembler, and the rocket workbench needs it. The nano supercomputer follows in EV. The first of the IV line itself is the quantum assembly. The plan ends with the LuV assembler, the first LuV machine. Every circuit from the logic circuit to the quantum mainframe is a step of its own.

| Coil | Heat ([source code](https://github.com/GTNewHorizons/GT5-Unofficial/blob/master/src/main/java/gregtech/api/enums/HeatingCoilLevel.java)) | Age | Opens |
|---|---|---|---|
| Cupronickel | 1801 K | LV | steel, aluminium, and stainless steel with MV hatches |
| Kanthal | 2701 K | MV | solar grade silicon |
| Nichrome | 3601 K | HV | tungsten, TPV |
| TPV | 4501 K | EV | tungstensteel, HSS-G |
| HSS-G | 5401 K | IV | HSS-S, naquadah |
| HSS-S | 6301 K | IV | LuV superconductor |

Dimensions: Nether (steam), Twilight Forest (LV), End and Moon (HV), Mars, Phobos and Deimos (EV), asteroids, Ceres, Callisto and Europa (IV, tier 3 rocket).

## Differences to the checklists in `packs/gtnh.json`

1. **Twilight Forest stands last in LV.** It must come before the electric blast furnace: the wiki calls it the only nickel source at that point, and the coils need nickel. That entry names lead, silver and cryolite, but not nickel.
2. **No Nether.** The quest book puts it before rubber, and so before every cable.
3. **No circuits before IV.** Seven circuit steps from LV to nano are missing, and they are the longest chain in MV and HV.
4. **Coils stop at kanthal and return at HSS-G.** Nichrome and TPV are missing.
5. **Only one rocket.** Moon dungeon (schematic and meteoric iron), tier 2 and 3 rockets, Mars and its dungeon, the End and the implosion compressor are missing.
6. **MV hatches are missing as a step**, though silicon and lubricant only matter so early because of them.
7. **Distillation tower as HV fuel.** It needs EV circuits, so it cannot solve the energy crisis at the start of HV. Cetane-boosted diesel or more benzene has to.
8. **Radon and graphene** are missing as own steps. Graphene is a gate to the IV hull.
9. **Ore drilling plant in HV "if it can be made".** The quest stands behind the EV hull, as the wiki says. It is in EV everywhere now.
10. **Large bronze boiler, 480 EU/t.** Settled by the source: 960 L/t of steam, enough for 12 basic turbines, about 385 EU/t. Corrected.

The steps of points 3 to 6 and 8 are all in this plan. The checklists have them.

Everything else in those lists is also in the plan, with the same numbers for power and water.

## Not certain

- Quest order is not recipe order. A quest can ask for more or less than the recipe. Recipes were not checked one by one.
- Wiki and quests disagree on stainless steel. The wiki lists kanthal first, the quest needs 1700 K, which cupronickel reaches. The plan follows the quest.
- 2.8 differs: steam oven in place of the steam hearth, and the personal dimension comes after the Moon dungeon, not with titanium.
- `hands` (how many workers share a task) and all stock amounts are our judgement. Milestones have no duration, so the critical path counts steps, not hours.
