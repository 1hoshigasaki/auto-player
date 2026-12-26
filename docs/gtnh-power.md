# GTNH power: what to build, how much, what goes wrong

## The answer in ten lines

1. **Wood is the main power, oil is for chemistry.** Bred bonsais run day and night and nobody has to leave the base.
2. **LV:** bonsais, coke ovens and Railcraft boilers for one half, about 97 high pressure solar boilers for the other. That takes about 870 silver.
3. **Solar stops there.** MV would need about 460 boilers and 4,100 silver for one half, HV about 2,750 and 25,000. The LV ones stay: they start the base again after a blackout.
4. **MV and HV:** the same wood becomes benzene for gas turbines, in two separate trains.
5. **EV:** the same two trains with Large Gas Turbines. One uranium reactor at the end of the age, when Mars is mined.
6. **IV:** benzene for one half, four uranium vacuum reactors for the other. So yes to vacuum nukes, but from IV on and never alone.
7. **LuV:** Tree Growth Simulator. It costs 16 ZPM circuits, so it is no help earlier.
8. **Oil:** a single pump first, a rig in MV, oil berries from HV. Chemistry gets it first. Only leftovers become diesel, for emergencies. Canola is the renewable spare in MV.
9. **Never dark:** each half alone carries the average draw. Batteries, fuel for hours and diesel generators stand behind them.
10. Nothing of this was run in a game yet. The least certain number is the yield of bred bonsais, so the plan counts only half of it.

For GTNH 2.9.3. Facts and links are in `packs/gtnh/power.json`, the sums in `packs/gtnh/power.py`. Everything was read from source code, wiki and quest files.

## What to build in each age

The targets are **our own planning numbers**: the average draw of all production lines up to that age, times two. IV is an assumed list and LuV a plain guess. Reach the target and let both halves run for a day before the next age starts (`power.switch()`).

| Age | Aim for | Half A | Half B | If one fails |
|---|---|---|---|---|
| LV | 1,320 EU/t | 3 bonsai fields 11x11, 52 coke ovens, 5 low pressure Railcraft boilers, 21 steam turbines | 97 HP solar boilers, 23 steam turbines | light fuel |
| MV | 5,520 EU/t | 1 bonsai field 15x15, 6 pyrolyse ovens, 3 extractors, 3 distilleries, 26 gas turbines | the same again | canola biodiesel |
| HV | 29,760 EU/t | 2 fields 19x19, 10 pyrolyse ovens, 14 extractors, 7 distillation towers, 37 gas turbines | the same again | diesel from oil berries |
| EV | 88,320 EU/t | 4 fields 19x19, 2 Industrial Coke Ovens, 30 extractors, 7 towers, 16 Large Gas Turbines (3,790 EU/t each) | the same again | boosted diesel from oil berries |
| IV | 245,760 EU/t | 8 fields 19x19, 3 Industrial Coke Ovens, 30 extractors, 8 towers, 22 Large Gas Turbines (8,190 EU/t each) | 4 uranium vacuum reactors | more benzene |
| LuV | 983,040 EU/t | 1 Tree Growth Simulator, nitrobenzene, 7 XL Turbo Gas Turbines | 7 high density uranium reactors | benzene of IV |

- Fields run under crop managers, with water and **without fertilizer**. From MV on the counts are for bred seeds (31/31/31). With first seeds one MV half needs 7 fields and one HV half 21. **Breed the bonsais early in LV and MV.**
- HV starts with distilleries. The towers need EV circuits.
- `power.path("HV")` gives all of this as data, with water, store, reserve and the reason.

## The choices side by side

For one half, so the average draw of the age. Ground and hands are our own estimates. `power.compare(age, need)` gives the full table for any number.

| Age | Plant | Size | EU/t per block of ground | Water L/s | Hands, min a day |
|---|---|---|---|---|---|
| LV 660 | wood and steam | 5 boilers, 52 ovens | 0.7 | 232 | 10 |
| | HP solar | 97 boilers | 3.4 | 218 | 16 |
| | canola, bred | 51 L/s biodiesel, 1 field | 3.6 | 10 | 12 |
| | oil, light fuel | 47 L/s oil | 5.4 | - | 30 |
| MV 2,760 | benzene | 2.4 logs/s | 5.5 | 18 | 12 |
| | wood and steam | 155 plain coke ovens | 1.6 | 970 | 10 |
| | HP solar | 457 boilers | 3.8 | 1,028 | 69 |
| | canola, bred | 223 L/s biodiesel, 2 fields, 12 electrolyzers | 5.1 | 36 | 12 |
| | oil, diesel | 180 L/s oil, 3 rigs | 16 | - | 31 |
| HV 14,880 | benzene | 11.8 logs/s | 11 | 56 | 15 |
| | oil berries, boosted diesel | 294 L/s oil, 2 fields | 17 | 56 | 12 |
| | HP solar | 2,747 boilers | 3.6 | 6,181 | 402 |
| EV 44,160 | benzene | 25 logs/s | 21 | 112 | 17 |
| | oil berries, boosted diesel | 491 L/s oil, 3 fields, 8 large engines | 33 | 84 | 15 |
| | thorium | 6 reactors, 414 rods a day | 80 | - | 15 |
| | uranium, end of EV | 2 reactors, 343 rods a day | 394 | - | 15 |
| IV 122,880 | benzene | 54 logs/s | 33 | 224 | 20 |
| | uranium | 4 reactors | 394 | - | 15 |
| | nitrobenzene | 14 logs/s | 66 | 2,500 | 23 |

## How much of the big farm numbers is real

[gtnh-crops.md](gtnh-crops.md) says one HV Industrial Farm nets 214,000 EU/t as benzene and 110,000 as oil berries. The sums are right, but the farm is the small part. Three things stand in the way:

- **Machines.** By our sum 214,000 EU/t need about 145 pyrolyse ovens, 95 distillation towers and 540 HV gas turbines. The turbines and towers set the size of a plant, not the farm.
- **Fertilizer.** An HV farm eats about 720 fertilizer and 720 dusts **an hour**, an MV farm 440. It eats that even when we use a tenth of the harvest. No worker carries that, so it needs a line of its own.
- **Seeds.** All of it is for 31/31/31. First seeds give a thirteenth.

So the plan uses plain fields under crop managers. They need only water, give 80 % of the fertilized harvest, and cost only ground. The Industrial Farm is worth it when ground is short or the farm makes its own fertilizer from Fertilia.

**Canola** is the renewable liquid fuel for LV and MV. It is one cross away from two wild plants, and the machines are few. Bred seeds matter here too: with first seeds MV needs 20 fields. It also needs methanol, so hydrogen from about 12 LV electrolyzers in MV, and carbon dioxide (not counted). More in [gtnh-crops.md](gtnh-crops.md).

**When a bot stalls for hours:**

- Wood runs on. The farm is harvested by its manager.
- Solar gives full power for 15 h, then sinks to a third at 25 h. It never reaches zero.
- A reactor runs as long as AE2 makes rods and the freezer has power. A load of uranium lasts 5.6 h, thorium 13.9 h. Mining for it has to go on: about ten uranium veins a week for the four in IV.
- An oil spout or rig runs dry, and then somebody has to move it.

**Why not oil for both?** HV alone would empty a 4 million litre spout in under 4 hours for one half. A common field (50 per chunk) falls to nothing in 22 h of full running. Oil berries solve that and score well from HV on, but the seed is tier 8 and needs a long breeding tree. If it comes early, `oil_berry` may replace one of the two HV trains. Then the halves also share nothing.

OpenComputers and Steve's Factory Manager are not needed for any of this. Detector covers and AE2 are enough.

**Why not thorium in EV?** The EV target would eat about 40 thorium veins a week.

**Why not nitrobenzene in IV?** It gives almost four times the power from one log. But it needs a nitric acid line as large as the fuel line. In LuV it is needed, because XL turbines burn no plain benzene.

## Solar boilers

- One HP boiler gives 360 L/s steam and costs 9 silver, 4 cast iron, 3 reinforced glass and the simple solar boiler.
- [The code](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/tileentities/boilers/MTEBoilerSolar.java) gives full steam above 100 C and lets it cool slowly. So it also runs most of the night: about 92 % of a day. The simple one reaches 71 %.
- In a garden world with fixed day it is 100 %. Then 89 boilers are enough instead of 97.
- **Weather:** rain and thunder only stop the heating. They do not break it. It needs open sky, glass above is fine, a roof is not.
- **Scale:** with normal water it weakens after 15 h of running and is down to a third at 25 h. Break it and place it again. For 97 boilers that is about 141 swaps a day, 14 minutes. Distilled water never scales it.
- The wiki says 3.5 h and the config comment 30 h. The code of this version says 15 and 25.
- **Silver** comes from small ores or the Twilight Forest, so one worker can collect it in LV.
- A dry hot boiler explodes when water comes back. Let it cool first.

## Water

- LV needs about 450 L/s. One steam water pump gives up to 1,500 L/s, less in dry places.
- The solar boilers get **their own nine Railcraft water tanks** (15 at 60 % humidity). Tanks need no power, so they work in a blackout. A pump needs steam first.
- From MV to IV power needs almost no water, only 40 to 220 L/s for the fields.
- LuV needs about 11,000 L/s distilled water for the nitric acid way.

## Oil stays separate

| Tank | For | Rule |
|---|---|---|
| Crude | chemistry | All crude goes here first. No fuel machine is piped to it |
| Naphtha and gas | chemistry | Never burnt, never voided |
| Light and heavy fuel | chemistry, then diesel | The diesel mixer starts only above the reserve level |
| Diesel | black start and fallback | Own generators, own pipe, always full |

- The reserve is one day of chemistry: about 6 million litres in HV (70 L/s). `power.oil_for_fuel(stock, age)` says what fuel may take.
- **Source by age:** LV one pump on a small spout, MV a T1 rig, HV a T2 rig and then a berry farm, EV on the berry farm with the rig as spare.

## Power never stops

- **Store:** 64 lithium batteries in LV to HV hold the whole average draw for 6 to 8 minutes. From EV a [Lapotronic Supercapacitor](https://wiki.gtnewhorizons.com/wiki/Lapotronic_Supercapacitor) with 9 capacitors holds 10 minutes or more.
- **Fuel:** benzene or charcoal for 4 h in the tank, diesel for 4 h at a quarter of the draw.
- **Alarms** (`power.alarm()`):

| Store below | Do |
|---|---|
| 85 % | All plants to full, no new blast furnace job |
| 50 % | Diesel generators on, running jobs may end, no new ones |
| 25 % | Cut everything but the power plant, its water, the freezers and AE2 |
| 5 % | Open every breaker, black start |

The diesel generators are started by a detector cover, not by a bot. A stalled bot must not matter.

**Black start** (`power.black_start()`): open the breakers, water tanks, solar boilers (diesel at night), power plant only, benzene turbines one by one, freezer and AE2, then the halls. Blast furnaces come last. Multiblocks that stopped must be switched on by hand.

## Steam and the power house

**Steam.** A 36-tank Railcraft boiler gives [7,200 L/s (low pressure) or 28,800 L/s (high pressure)](https://wiki.gtnewhorizons.com/wiki/Railcraft_Boiler). One LV steam turbine eats 1,540 L/s, so four of them (one blast furnace) need 6,160 L/s. The boiler takes 2 h 16 min or 4 h 34 min to reach full heat, and the warm-up alone eats about 1,600 or 8,400 charcoal. Light it early, one after the other. At full heat they burn one charcoal every 5 or 2 seconds.

**Steam past LV is a side supply.** The turbines get [worse with each tier](https://github.com/GTNewHorizons/GT-New-Horizons-Modpack/blob/master/config/betterquesting/DefaultQuests/Quests/HowtoGeneratePow-AAAAAAAAAAAAAAAAAAAACQ==/MVSteamTurbine-AAAAAAAAAAAAAAAAAAAAWQ==.json) and need huge pipes. Solar panels give nothing at night or in rain and need parts of a higher tier.

**One power house.** Roof and walls, wide aisles, free plots for twice the generators, one fuel tank with one main pipe, a battery buffer at the exit, transformers near the machines. Nuclear stays far outside.

**For the team.** One worker owns fuel and power all the time. They check `refill()`, repairs and water before the others start long recipes.

## Wood power and steel banks (`farm.py`, `farm.json`)

```
python packs/gtnh/farm.py wood 288                         farm, ovens, boilers, turbines from the first seeds
python packs/gtnh/farm.py wood 2048 --tier MV --stats 31 31 --manager MV --oven advanced_coke_oven --high
python packs/gtnh/farm.py steel 3000 --every 4             furnaces, and what goes into each for a visit every 4 hours
```

| | LV, first seeds 1/1/1 | MV, bred to 31/31/31 |
|---|---|---|
| Power | 288 EU/t, 9 LV turbines | 2,048 EU/t, 16 MV turbines |
| Field | 11x11 under one LV crop manager, 55 bonsais are enough | 15x15 under one MV manager, 43 are enough |
| Ovens | 22 coke ovens | 3 advanced coke ovens |
| Boilers | 2 Railcraft boilers of 36 tanks, one on charcoal, one on creosote | 4 high pressure ones on charcoal |

The quest "Two Big Ovens" says 19 ovens hold two boilers. Our sum without the reserve gives the same.
So a whole field of bred bonsais is far more than MV steam can burn. The rest is for benzene.

**Order:** field with plain saplings, ovens, boilers, turbines. Breeding runs beside it. In MV the same field feeds the pyrolyse ovens for benzene. The LV steam plant stays as a third leg.

**Steel:** 1 iron block and 18 coke make 9 steel in 36 minutes. 10 ingots and 2 coke blocks make 10 steel in 40 minutes. The speed is the same. The second one takes a little less coke and full slots last 8 hours instead of 4, so it fits visits every few hours better. Eight furnaces make 120 an hour, sixteen 240.

A bonsai starts at zero after each harvest (read in the source). Not measured: how fast a manager empties a full field.

## The usual mistakes

1. **The blast furnace that switches off.** If a multiblock misses power for one tick it [stops, loses the inputs and stays off](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/metatileentity/implementations/MTEMultiBlockBase.java). A singleblock only loses its progress. Call `can_run()` before each start.
2. **One energy hatch.** One hatch gives a recipe 1 amp, two give 4. A 120 EU/t recipe in LV needs two. One LV hatch also makes the furnace 100 K colder in the code.
3. **Long cables.** Each block takes volts from each amp. A blast furnace at 120 EU/t with two LV hatches runs only 2 blocks of tin cable away from the source, with three hatches 12 blocks. Send high voltage, transform it at the machine. `reach()` gives the limit.
4. **Thin cables.** A battery buffer gives 1 amp per battery and draws 2. A machine can draw more amps than its average. Lay the thickness that `cable()` gives.
5. **Fuel fetched too late.** `refill()` says go when the tank falls to use x (way + refining + 10 minutes). If it says `tank_too_small`, build a bigger tank.
6. **Boilers without water.** Small boilers explode when water comes back while they are hot. A [large boiler](https://wiki.gtnewhorizons.com/wiki/Large_Boiler) explodes in the first dry tick. Use two water sources and stop the fuel when water is low.
7. **Forgotten repairs.** Each open issue takes 10 % efficiency: with one issue a machine needs 11 % more power, with five double. A new multiblock starts with issues. Carry the tools or duct tape.
8. **Overclocking without need.** A plain overclock costs 4x power for 2x speed, so double energy per item. When fuel is short, build a second machine.
9. **Wrong fuel.** Heavy fuel burns only in Semifluid Generators, benzene only in gas turbines.
10. **Dynamo too small.** Large engines explode if the dynamo cannot take the full output. Never break the dynamo of a running turbine.
11. **Voltage too high, rain, fire.** Any of them can blow up a machine. Check the tier first, roof over everything.
12. **Pollution.** Off in this run, so nothing has to be spread out for it. If it is ever on: above [550,000 in a chunk](https://wiki.gtnewhorizons.com/wiki/Pollution) players get weak and slow, above 750,000 poisoned. Spread boilers, furnaces and engines over several chunks, away from beds and farms. A blocked muffler stops the machine.

## Which call answers what

| Question | Call |
|---|---|
| Real EU/t and time of a recipe | `overclock()`, `furnace()` |
| Can all this run at once? | `can_run(machines, generators, stored)` |
| What do I build in this age? | `path(age)` |
| Which plants are possible for so many EU/t? | `compare(age, need)`, `option()` |
| May we go to the next age? | `switch(age, eut, hours)` |
| Is the store low? | `alarm(stored, fuel_h, supply, need)` |
| May fuel take this oil? | `oil_for_fuel(stock, age)` |
| How many generators or boilers? | `size_generators()`, `size_boilers()`, `railcraft()` |
| Fuel for 64 runs, how long does the tank last, when to go? | `fuel_for_batch()`, `tank_lasts()`, `refill()` |
| Cable type, thickness and length | `cable()`, `reach()` |

## Still open

- Yield of bred bonsais, oil berries and canola: calculated, never measured. Unknown is how fast a manager empties a full field. Measure the first one.
- Time and power of the MV distillery recipe for benzene are taken from its sister recipe.
- The price of nitrobenzene (674 EU for a litre) is a sum of our own lines. The XL turbine with HSS-E rotors is a guess from the large one.
- Reactor numbers come from `packs/gtnh/nuclear.py`. More in [gtnh-nuclear.md](gtnh-nuclear.md).
- The recipes of the Railcraft boiler and of the Tree Growth Simulator controller were not found, so their full cost is missing.
- Minutes a day, ground per machine and the alarm levels are our own numbers.
- Fuel values of the GT++ and later fuels (nitrobenzene, gasoline, jet fuel) come from the wiki only.
- Fuel time of HP boilers is worked out from the code, that of GT++ Advanced Boilers is missing.
- Lasers, laser overclocks and fusion power use are not calculated.
