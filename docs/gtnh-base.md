# The base plan for GTNH

Written for GTNH 2.9.3. The plan is made by `packs/gtnh/base.py` from the facts in `packs/gtnh/base.json`. Nothing of it has been built in the game.
Sizes, pollution, rain and mufflers were read in the source of GT5-Unofficial 5.09.54.279, the version that [the manifest of 2.9.3](https://github.com/GTNewHorizons/DreamAssemblerXXL/blob/master/releases/manifests/2.9.3.json) names. Each number has its link in `base.json`. "Ours" means our own choice.

    python packs/gtnh/base.py map | hall smelting | svg FILE | order | check | power hv | smog iv | load mv --players 6 | labels --at X Y Z

## Layout

```
north  crops  water  clean room  tanks  chemistry  solar field  smelting  machine lines  pad  reserve LuV
       ===================== corridor, 832 x 16, sixteen lanes =======================================
south  trees  coke  storage  refinery  boilers  assembling  power house  workshop  ore  reserve ZPM/UV
```

- **Grid.** One row of chunks is the corridor. Halls stand north and south of it, up to 4 chunks deep. Most machines stay inside one chunk. Halls, spares and corridor together are 832 x 208 blocks. The order of the halls was searched, so that those that take much power stand near the power house and the crops far from the smoke.
- **Twice the need.** Every hall has at least double the places we think IV needs. The needs come from the checklists in `packs/gtnh.json` where they give a number, the large machines from the production lines (all lines at once want 36 blast furnaces by EV and 52 by IV, a test checks the places), the rest is our guess. Behind each hall lies a spare plot of at least half its size. The LuV and ZPM/UV plots already fit a fusion computer and one of each mega machine we read, up to 15x15.
- **Inside a hall.** Aisle of 5 or more, machine, service strip of at least 3, then the same mirrored. An industrial farm must not cross a chunk border, so it stands 16 behind the edge of its bay, with an aisle of 16. What the machines leave free of their chunk goes to the strip, so behind a row of small machines it is 9 wide. The roof is 7 blocks over the tallest machine, because the pipes of several lines need the height. Controllers look at the aisle, pipes and cables come from behind. Two blocks lie between machines.
- **Built in steps.** `order` lays only the ground and roof an age uses. Half the need comes with the age, the rest one age later, the doubled part after that. In stone and steam the whole need comes at once.
- **Rows for lines.** A small machine whose second fluid is in cells needs a canning machine behind it and 4 blocks of width. `cell_row` holds 4 of those or 7 plain ones. In LV the hall `lines` has 14 such rows, 2 more machine rows and 6 rows for turbines. That is enough for five `oxygen` lines. Each of the six lines of [gtnh-layout.md](gtnh-layout.md) can be doubled, all at the same time. Freezers, blast furnaces, towers and crackers stand in the same bay in `smelting` and `chemistry`, because a line has to fit into one bay.
- **Power in LV.** The halls `lines`, `smelting`, `chemistry`, `ore` and `workshop` have rows for steam turbines. `layout.py` lays them out for each LV line.
- **Trees and coke** stand side by side, so nobody walks far with logs. The way from the workshop to the coke ovens is still long. A cart or pipe there pays off early.

## Power places, solar field, refinery, reactors

The numbers are those of [gtnh-power.md](gtnh-power.md), with a reserve. Tests compare them.

- **Coke yard.** 6 coke ovens share walls in a `coke_bank`. 20 pyrolyse ovens by HV, 14 towers for benzene, 4 industrial coke ovens in EV.
- **Power house.** Rows for 74 generators, then 32 large gas turbines. The fuel tanks stand here.
- **Solar field, no roof.** Solar boilers need open sky. This is allowed: they use no EU, rain only cools them, and only machines with EU burn in rain. Four blocks of 26 boilers and 9 water tanks. Never let one run dry while hot: water on a hot dry boiler explodes. `check` finds a roof over them, and electric machines that are not under one. In the garden world there is no rain at all.
- **Oil refinery.** A hall of its own with tanks for chemicals. Fuel and chemicals never share a tank hall.
- **Trees.** Bonsai stand in the crop fields. The tree farm hall has 4 tree plots and, from IV, 2 Tree Growth Simulators under their own roof.
- **Vacuum reactors.** Each with its freezer on a plot 12x7x9, 128 blocks away from the base and 32 from each other. In the plan 1 in EV, 4 in IV, 7 in LuV. The distances are our choice, more than any blast we read. The place needs its own chunk loading.
- **Greenhouse.** The Extreme Industrial Greenhouse refuses CropsNH seeds, so crops go to 8 fields of 19x19 and the industrial farm.

## Lanes

Sixteen lanes, each at its own height (6, 8, ... 36): power, second power, steam, water, fuel, items, ME, oxygen, second steam, hydrogen, chlorine, sulfuric acid, nitrogen, ethylene, a spare one for a gas, and molten plastic. The rows repeat after 7 lanes, higher up. The molten lane carries polyethylene first. When a second plastic needs a lane, add one line in `base.json`. A branch leaves at the height of its lane and drops at the edge of the hall. So it always passes the others with a block of air between. `check` walks every block of this and reports a gap or two media side by side. A wide hall gets a set of ports for each pair of bays, its gates, so no pipe has to run along the front of the hall. The pipes inside the halls are in [gtnh-layout.md](gtnh-layout.md).

## Rules from the source

- **Rain.** A machine is in danger when rain reaches the block above it or one beside it. A roof must go one block further than the machine. Biomes without rain are safe.
- **Mufflers** need one block of air in front, or the machine stops. Each tier above LV takes 12.5% off. We put them on top and keep at least one free block under the roof.
- **Large turbines** need the 3x3 layer in front of the controller empty, even of lamps and covers.
- **Tooltips can mislead.** The wire factory says 3x3x7 but is 7 wide and 3 deep, the extruder says 4x4x9 but is 9 wide and 4 deep. Our sizes come from the shapes.

## Smog

Pollution is **off in this run**. `smog` shows nothing until `on` in the `pollution` part of `base.json` is true, and `check` does not look for dead plants. The rest of this part holds for a run with it.

There is no wind in the code. Each minute a chunk keeps 99.45%, and above 400,000 gibbl it gives to all four neighbours alike. So "downwind" does not exist, only distance. `smog` runs this rule for 25 hours with all machines at half duty, which is the needed ones without a pause:

The table was made for an older, smaller plan.

| Age | Made each second | Worst hall | Crops | Trees |
|---|---|---|---|---|
| LV | - | smelting 810,000, poison | 0 | 0 |
| IV | - | smelting 1,071,000, kills plants | 0 | 271,000 |

Limits: smog 550,000, poison 750,000, dead plants 1,000,000. Crops stay clean. The trees are clean enough too. At IV six halls are above the smog limit, so workers there would be slowed and weakened. In LV the smelting hall is already above the limit for poison when all its LV furnaces run. Four halls therefore get electric air filters. A tier 1 filter with eight HV mufflers and an 85% turbine takes [3,060 gibbl/s](https://wiki.gtnewhorizons.com/wiki/Electric_Air_Filter), one chunk at a time. With 30 blast furnaces they matter more. Three would do the first IV sum on paper, but their range was not read and the simulation leaves them out.

## Power and transformers

The volts lost are the loss of the cable times the blocks, for each amp. The higher the voltage, the smaller the share. The best normal cable of LV to IV loses 1 volt a block ([wiki](https://wiki.gtnewhorizons.com/wiki/Electricity)):

| Tier | Volts | Blocks until 5% are gone | Cables with loss 1 |
|---|---|---|---|
| LV | 32 | 1 | tin, cobalt |
| MV | 128 | 6 | annealed copper, electrical steel |
| HV | 512 | 25 | electrum, silver, energetic alloy |
| EV | 2,048 | 102 | aluminium, black steel, TPV |
| IV | 8,192 | 409 | platinum |

From the power house to the edge of a hall it is 86 blocks (smelting), 134 (machine lines), 169 (chemistry), 217 (ore), 422 (coke) and 470 (trees). That gives these steps:

1. **LV: do not send LV through the corridor.** 86 blocks of tin eat all 32 volts, and MV would lose 67% to the smelting hall and everything to the machine lines. So every LV line gets its own steam turbines beside it, fed by a steam lane, with transformers up to MV and down again inside the hall. Steam loses nothing on the way. This is the one exception to "one power house". The machine lines have a steam lane of their own: five oxygen lines at full load want 23,000 L/s, more than one huge steel pipe carries (19,200), at the planned 80% it is 18,500.
2. **MV and HV: one tier up as soon as it can be made.** A transformer at the power house turns 4 amps into 1 amp of the next tier, one at the hall turns it back. HV loses 17% to the smelting hall, 26% to the machine lines and 33% to chemistry.
3. **EV: the whole spine at EV.** Smelting loses 4%, chemistry 8%, the ore hall 11%.
4. **IV: spine at IV, better LuV.** Coke, crops and trees lie over 420 blocks away and should run at LuV. The supercapacitor stands beside the generators. The wiki wants the spine one tier above the machines. 100,000 EU/t are 13 amps at IV and 4 at LuV. The second power lane is for this. Superconductors lose nothing.

Transformers always stand in the service strip right behind the port, never in the corridor. So each lane has one voltage. Cables burn when they get too many volts or amps, so paint them by voltage.

## AE2

Channels are on. A cable carries 8, a dense one 32, a controller face 32, and a controller fits in 7x7x7. By our estimate the base has about 1,075 channels at IV: 38 dense cables. With the four small networks 28 trunks are left, exactly as many as the plan of `ae2.py` holds, so the refinery is not on the network. That is too much for one controller, so ore, tanks, power and crops get small networks of their own and the rest fits. `ae2.py` now plans 16,384 EU/t for the main network, 2 amps of IV. Whether one energy acceptor takes that much in the game is not checked, a second one may be needed. Rows fed by pipes count 3 channels, not one for each machine. The ME lane is one dense cable. Halls that craft on order (chemistry, lines, smelting, assembly) stay in the main network through P2P tunnels, because a craft only finishes when its result enters the network that ordered it. Halls that run by themselves (ore, tanks, power, crops) get a small network of their own. The plan is in [ae2.md](ae2.md).

## Chunks and light

- Claiming is off in the pack until `chunk_claiming` is set to true on the server. Loading needs it. A player may load 50 chunks, and [the limits of a team add up](https://github.com/GTNewHorizons/ServerUtilities/blob/2.5.12/src/main/java/serverutils/data/ServerUtilitiesTeamData.java#L315). We need 56 in stone, 79 in steam, 176 in LV, 221 in MV, 288 in HV, 342 in EV and 395 in IV. So stone already takes two players in the team, LV four and IV eight. With fewer, raise the limit on the server or do not load the crops and trees.
- `lamps` puts about 2,000 torches so that no free floor block is darker than 8. That mobs need 7 or less is vanilla knowledge, unverified for the pack. Roofs and tops of machines need slabs or lamps as well. A fence around the base is not planned yet.

## Garden world

`python packs/gtnh/base.py --garden order` plans the same base in the personal dimension: weather off, no roofs, a platform with its floor at y 64 over grass at y 4. It grows chunk by chunk. A ledge one block wide with a rail runs around it and moves out as it grows. Ladders lead up from the ground. The grass level and the rail were never checked in the game.

## Where to settle

`survey` of our mod tells biome, humidity, temperature, rain, how flat the land is and how much water lies near. `packs/gtnh/home.py` compares places. It settles at 80% humidity or more with rain and flat land, or takes the best of 8 places. These limits are our own choice.

## Not known

- Pads for rockets above tier 1. The wiki names 9 pads for the first.
- The front of the industrial farm, the pollution of the precise assembler and of some mega machines.
- Whether the terrain has 832 flat blocks. If not, cut the reserve first, then use `--factor`.
- The age of many EV and IV machines was taken from wiki pages, not from the quest book.
