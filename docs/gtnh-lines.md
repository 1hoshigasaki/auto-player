# Production lines in GTNH up to the first LuV machines

The data is in `packs/gtnh/lines.json` (379 recipes, 179 lines, and nine more for Kevlar), the logic in `packs/gtnh/lines.py`. The numbers come from the source of [GT5-Unofficial 5.09.54.279](https://github.com/GTNewHorizons/GT5-Unofficial/tree/5.09.54.279) and [NewHorizonsCoreMod 2.9.108](https://github.com/GTNewHorizons/NewHorizonsCoreMod/tree/2.9.108), the versions in [release 2.9.3](https://github.com/GTNewHorizons/DreamAssemblerXXL/blob/master/releases/manifests/2.9.3.json). Every recipe names its file and line. All of them were read there, none is a guess any more. Nothing was tried in the game. Sizes are my proposal for one lead and five workers, on the large side.

    python packs/gtnh/lines.py check
    python packs/gtnh/lines.py plan titanium --rate 240 --tier ev
    python packs/gtnh/lines.py network circuit_iv --rate 5
    python packs/gtnh/lines.py hands
    python packs/gtnh/lines.py scale tpv
    python packs/gtnh/lines.py forecast hv --hours 24
    python packs/gtnh/lines.py chores titanium

`plan` gives machines, power, litres a second, leftovers, the bottleneck and the blocks to craft. `network` adds every line that feeds it. `--large` moves steps into the large chemical reactor. `hands` lists inputs that nobody makes yet. `scale` says how many machines a line needs so that the bots do not wait for it.

## Order and size

| Age | Build in this order | Size an hour | Machines |
|---|---|---|---|
| Steam | `steel_primitive` | 40 steel | 4 bricked blast furnaces, walls shared |
| LV | `oxygen` | 144,000 L | 4 electrolyzers |
| LV | `wrought_iron`, then `steel_fast` | 600 cast iron, 720 steel | 1 arc furnace, 1 blast furnace |
| LV | `rubber_reactor`, `chlorine`, `sulfuric_acid_early`, `soldering_alloy` | 72 rubber, 20,000 L, 9,000 L, 500 | 1 or 2 each, 3 for the acid |
| LV | `coated_boards`, `resistors` | 128, 240 | 1 assembler each |
| LV | `aluminium_early` from brick dust and cryolite, `diodes_early` with gallium arsenide and glass | 60, 40 | 1 blast furnace, 1 electrolyzer, 1 assembler |
| MV | `aluminium` from clay and cryolite | 120 | 1 blast furnace, 1 electrolyzer |
| MV | `silicon`, `solar_silicon`, `wafers` | 180, 240, 128 | 3 blast furnaces, 2 reactors |
| MV | `ethylene_early`, `polyethylene_early` | 3,000 L, 5,184 L | 1 distillery, 2 reactors |
| MV | `chrome`, `manganese`, `kanthal`, chips, diodes, transistors | 60, 60, 120 | 2 blast furnaces for kanthal |
| HV | `stainless_steel_full` first, everything after it needs it. A small `stainless_steel` line starts in MV | 240 | 4 blast furnaces |
| HV | `ptfe_early`, then the first large reactor | 36 ingots | 3 reactors |
| HV | `benzene`, `refinery`, `cracking`, `sulfuric_acid`, `polyethylene` | 40,000 L, 48,000 L, 60,000 L, 48,000 L, 500 ingots | 1 of each kind, 1 tower each for the first three |
| HV | `epoxy`, `doped_wafers`, `cpu_chips`, `circuit_lv`, `circuit_mv` | 100 ingots, 192, 128, 120, 60 | clean room |
| HV | `aluminium_bauxite`, `titanium`, `nichrome` | 960, 120, 120 | 2 blast furnaces each |
| EV | `rutile`, `ammonia`, `nitric_acid`, `tungsten`, `tungstensteel` | 240, 36,000 L, 36,000 L, 120, 120 | 5 blast furnaces for tungstensteel |
| EV | `platinum`, `tpv`, `indium`, `fiber_boards`, `circuit_hv`, `circuit_ev_early` | 60, 120, 8, 30, 60, 30 | 5 blast furnaces for TPV |
| EV | `platinum_powder`, `radon` and its `plutonium`, `graphene`, `niobium_titanium`, `circuit_iv_nano` | 120, 800 L, 0.5, 64, 10, 8 | 1 of each kind |
| IV | `molybdenum`, `hssg`, then `palladium`, `leach_residue`, `rhodium`, `ruthenium`, `osmium`, `iridium`, then `hsss` | 60, 120, 30, 20, 8, 16, 4, 30, 60 | 2 blast furnaces for each HSS |
| IV | for LuV: `ruridit`, `rhodium_palladium`, `indalloy`, `ybco`, `vanadium_gallium`, `luv_superconductor`, `circuit_zpm` | 16, 16, 100 ingots, 20, 20, 20, 3 | 1 or 2 blast furnaces each |
| IV | `nitrobenzene`, `polybenzimidazole`, `quantum_cpu_chips`, `circuit_ev`, `circuit_iv` | 50,000 L, 250 ingots, 16, 60, 20 | see `plan` |

Tungstensteel wants 4000 heat, so TPV coils come before it ([coil heat](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/enums/HeatingCoilLevel.java)).

## Scale it, do not wait

Rule `scale` of `packs/gtnh.json`: when a job lasts longer than building would, build. Amounts and hours are my estimate, the machine counts follow from the recipes. "Alone" is the time with a single machine for the slowest step. A set of 16 coils takes 128 ingots, and 16 ingots of the coil metal before it ([source, lines 8293 to 8324](https://github.com/GTNewHorizons/NewHorizonsCoreMod/blob/2.9.108/src/main/java/com/dreammaster/gthandler/recipes/AssemblerRecipes.java#L8293)).

| Line | Job | Slowest step | Alone | EU/t average |
|---|---|---|---|---|
| `steel_primitive` | 240 in 4 h, first LV machines | 6 LV Bricked Blast Furnace for `steel_bbf` | 24.0 h | 0 |
| `steel_fast` | 2,000 in 4 h, casings and hulls of LV | 1 LV Electric Blast Furnace for `steel_from_cast_iron` | 2.8 h | 83 |
| `aluminium` | 512 in 8 h, MV hulls and casings | 1 MV Electric Blast Furnace for `aluminium_cryolite` | 2.8 h | 51 |
| `silicon` | 640 in 8 h, two boules of each kind | 1 MV Electric Blast Furnace for `silicon_ebf` | 3.6 h | 53 |
| `wafers` | 128 in 2 h, chips of the MV circuits | 1 MV Electric Blast Furnace for `silicon_boule` | 1.0 h | 61 |
| `stainless_steel` | 256 in 6 h, first HV hulls | 1 MV Electric Blast Furnace for `stainless_ebf` | 4.3 h | 348 |
| `stainless_steel_full` | 1,500 in 6 h, towers, cracker and HV hulls | 5 HV Electric Blast Furnace for `stainless_ebf` | 25.0 h | 2,083 |
| `kanthal` | 512 in 8 h, coils for four blast furnaces | 1 MV Electric Blast Furnace for `kanthal_ebf` | 6.4 h | 480 |
| `nichrome` | 512 in 6 h, coils for four blast furnaces | 2 HV Electric Blast Furnace for `nichrome_ebf` | 8.5 h | 2,883 |
| `titanium` | 1,000 in 8 h, EV hulls and turbines | 2 HV Electric Blast Furnace for `titanium_ebf` | 11.1 h | 1,720 |
| `doped_wafers` | 512 in 8 h, chips and graphene | 1 HV Electric Blast Furnace for `phosphorus_boule` | 2.7 h | 165 |
| `aluminium_bauxite` | 4,000 in 6 h, frames, hulls and rutile on the side | 2 HV Electric Blast Furnace for `aluminium_carbon` | 8.3 h | 789 |
| `tpv` | 1,024 in 8 h, coils for eight blast furnaces | 5 EV Electric Blast Furnace for `tpv_ebf` | 35.6 h | 9,755 |
| `tungstensteel` | 2,000 in 10 h, EV and IV hulls, HSS-G | 7 EV Electric Blast Furnace for `tungstensteel_ebf` | 69.4 h | 15,371 |
| `niobium_titanium` | 128 in 8 h, IV coils, later the LuV pumps | 1 EV Electric Blast Furnace for `niobium_titanium_ebf` | 3.6 h | 941 |
| `platinum` | 600 in 8 h, TPV and SMD diodes | 1 EV Sifting Machine for `platinum_sift` | 5.0 h | 2,753 |
| `platinum_powder` | 2,000 in 8 h, start of all six platinum metals | 4 HV Electrolyzer for `vitriol_copper` | 28.1 h | 2,365 |
| `radon` | 8,000 in 8 h, nano and quantum chips, quantum eyes | 1 EV Electric Furnace for `plutonium_smelt` | 0.1 h | 18 |
| `plutonium` | 64 in 24 h, one filling of the large radon loop | 1 EV Centrifuge for `uranium_centrifuge` | 17.8 h | 1,481 |
| `graphene` | 256 in 8 h, IV parts | 1 EV Assembling Machine for `graphene` | 0.2 h | 43 |
| `industrial_tnt` | 128 in 8 h, 37 heavy plates and spare | 1 HV Chemical Reactor for `gelled_toluene` | 0.5 h | 21 |
| `heavy_plates_3` | 64 in 1 h, rocket tier 3 | 1 IV Implosion Compressor for `heavy_plate_3` | 0.0 h | 7 |
| `hssg` | 1,024 in 8 h, coils for eight blast furnaces | 2 IV Electric Blast Furnace for `hssg_ebf` | 12.8 h | 13,835 |
| `hsss` | 1,024 in 12 h, coils for four blast furnaces and the LuV parts | 2 IV Electric Blast Furnace for `hsss_ebf` | 21.3 h | 16,464 |
| `iv_superconductor` | 128 in 8 h, IV energy hatches | 1 IV Electric Blast Furnace for `iv_superconductor_ebf` | 3.0 h | 3,050 |
| `palladium` | 384 in 12 h, rhodium-plated palladium | 1 IV Sifting Machine for `palladium_sift` | 3.2 h | 2,975 |
| `iridium` | 512 in 12 h, HSS-S and ruridit | 1 IV Chemical Reactor for `iridium` | 1.1 h | 997 |
| `osmium` | 128 in 12 h, HSS-S | 1 IV Distillation Tower for `osmium_distil` | 2.7 h | 1,864 |
| `ruthenium` | 128 in 12 h, ruridit | 1 IV Distillation Tower for `ruthenium_distil` | 0.1 h | 159 |
| `rhodium` | 128 in 12 h, rhodium-plated palladium | 1 IV Electric Blast Furnace for `rhodium_salt` | 0.1 h | 244 |
| `ruridit` | 192 in 12 h, fine wire of the LuV motors | 1 IV Electric Blast Furnace for `ruridit_ebf` | 9.0 h | 6,113 |
| `rhodium_palladium` | 256 in 12 h, casings of four LuV hulls | 1 IV Electric Blast Furnace for `rhodium_palladium_ebf` | 8.0 h | 5,492 |
| `ybco` | 256 in 12 h, cables of the LuV parts | 1 IV Electric Blast Furnace for `ybco_ebf` | 2.0 h | 1,504 |
| `vanadium_gallium` | 128 in 12 h, cables of the LuV hulls | 1 IV Electric Blast Furnace for `vanadium_gallium_ebf` | 1.8 h | 1,190 |
| `luv_superconductor` | 64 in 8 h, LuV energy hatches | 1 IV Electric Blast Furnace for `luv_superconductor_ebf` | 3.7 h | 3,625 |
| `circuit_iv` | 64 in 8 h, assembly line parts | 1 IV Circuit Assembler for `quantum_processor` | 0.4 h | 213 |
| `circuit_zpm` | 90 in 24 h, the shortest assembly line | 1 IV Circuit Assembler for `quantum_processor` | 2.0 h | 1,140 |
| `naquadah` | 256 in 24 h, the first LuV parts and coils | 1 IV Chemical Reactor for `fluoroantimonic_acid` | 1.1 h | 892 |

A bank of furnaces costs no more power for each ingot than one, only more at once. Stronger hatches double the speed for four times the power.

## Only raw goods

Of 25 inputs that needed a machine in front, none is left in the older lines. Air and steam now count as raw: an Air Intake Hatch and the steam lane bring them. `hands` prints nothing any more. Carbon, glue, glass, brick dust, silicon dioxide, coolant, distilled water, creosote, quicklime, sodium, calcium and the rest have lines of their own. Some in LV are a trickle by default, because the LV power plan has no room for more: `network` gives their real size.

Pollution is switched off in this run, so no line plans for it. A muffler stays part of the structure and keeps its free block of air.

## What matters most

- **Grind cast iron and make steel from that.** It takes 5 seconds instead of 25 in the electric blast furnace. The grinding time is not in the data yet.
- **Blast furnaces are the bottleneck, not chemistry.** Chemical steps are mostly below 20% load at these sizes. Reserve space for at least eight blast furnaces in HV and twelve in EV.
- **Oxygen runs short first.** 240 stainless steel an hour takes 240,000 L. Size the electrolyzers after that. Pyrolusite and chromite give oxygen on the side.
- **Large chemical reactor early.** Its recipes need no clean room and it overclocks without loss, so one replaces many small reactors.
- **Titanium only eats rutile and carbon.** Chlorine, sodium and magnesium go round. In HV take rutile from bauxite slag: 960 aluminium an hour leave 480 rutile, enough for 160 titanium.
- **Solar silicon only eats silicon.** The acid and hydrogen come back.
- **Chrome from ruby juice, not from ruby electrolysis.** Three times the yield, and the acid comes back.
- **Rubber in the chemical reactor.** Three times as much from the same resin as in the alloy smelter.
- **Oxygen instead of air for plastics.** Half more in small reactors, a third more in the large one.
- **Coolant from distilled water.** Plain water gives an eighth for the same lapis.
- **Gallium arsenide is ground furnace crystal.** There is no mixer recipe. One furnace makes crystals for the dust and all wafer lines.
- **Liquid air only for argon.** For nitrogen the air centrifuge costs far less power.
- **The platinum group feeds itself.** Acid, ammonia and calcium go round. Osmium is the scarce one: twenty leach for one dust.
- **Cheapest circuits:** the processor made directly for its tier. Workstations and mainframes cost more ([wiki](https://wiki.gtnewhorizons.com/wiki/Circuits)).

## Sharing and leftovers

- Small machines may share when their fluids are the same and the circuits differ. Different fluids need their own machine.
- A large reactor may serve several steps with coloured hatches, up to 80% load. Towers, pyrolyse ovens and crackers do one job each.
- Leftovers go first to a line that needs them, then burnable ones to the power house, the rest into storage. Only hydric sulfide and spare water may be thrown away, and the refinery turns it into sulfuric acid anyway.
- Decide about spare steam and carbon dioxide. Full tanks of these stop a line.

## How much ore

`forecast` takes a tier (all jobs of the table above) or one line. For each ore it says how much, from which vein, hours of digging and walking, hours of one miner, and the stock. All jobs of a tier in 24 hours:

| Tier | Worker hours | Of them digging | Most ore |
|---|---|---|---|
| LV | 1 | 0.3 | 750 iron, 480 coal |
| MV | 3 | 0.6 | 200 ruby, 110 cryolite |
| HV | 8 | 3.3 | 4,500 chalcopyrite, 2,000 bauxite |
| EV | 17 | 8 | 2,900 salt, 2,600 uraninite, 1,750 tungstate |
| IV | 52 | 32 | 38,000 chalcopyrite, 9,900 salt |

- The base is the steel hammer at 4,400 raw ore an hour. That was measured in the community pack, not in GTNH.
- Workers go out when the stock falls below the first number of "Hold" and stop at the second. The first is three times what is used during one trip, the second adds a day.
- What another vein gives on the side is taken off. Parts from the workshop (wires, foils) have no ore in this sum, so real needs are higher. Machines and hulls are not in it either.
- Walking and travel times and the reserve are our choice, in `forecast` of `lines.json`.

## What still needs a bot

`chores` lists it for each line at its usual rate, the longest time between two visits first. 37 of the 179 lines need nobody. The rest, at one full bag (1,728) a visit:

| What | How often |
|---|---|
| First filling of goods that go round | once |
| Repair of a multiblock | about every 83 running hours for each one, so every 20 h in a line with many furnaces. An Auto Maintenance Hatch ends this |
| Super Chest full of a leftover with no use | mostly years, carbon dioxide of `aluminium_bauxite` after 7 h |
| Bricked blast furnace, by hand | every 6 h. The electric one replaces it |
| Raw goods | every 14 h (ruby, ilmenite) down to every 1.8 h (bauxite) |
| Wires and foils from the workshop | every 1.4 h for circuits and boards, until AE2 crafts them |

So the order of work is: ME network for parts and ore first, a use or a void permit for carbon dioxide second, Auto Maintenance Hatches third.

## Not covered or not sure

- Kevlar needs UV power, so it stands in the part `later` of the file, outside the ages up to IV. `plan` and `network` find it by name.
- The tower for liquid air is missing. A centrifuge makes the argon.
- Naquadah stops at plain naquadah. Enriched naquadah and naquadria are not in here.
- Foils, wires, bolts and plates are named as parts, without machines or power. So `network` totals are too low there.
- The overclock is simple: four times the power, twice the speed, four times in the large reactor. Extra heat in the blast furnace is not counted.
- Version 2.8 was not compared.
