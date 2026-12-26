# The inside of the halls in GTNH

`packs/gtnh/layout.py` takes a line of `lines.py` and a hall of `base.py`, puts the machines on the places, lays pipes and cables, and checks the result. Facts, hatch places and rules are in `packs/gtnh/layout.json`, with links to the source of [GT5-Unofficial 5.09.54.279](https://github.com/GTNewHorizons/GT5-Unofficial/tree/5.09.54.279). Nothing was tried in the game.

    python packs/gtnh/layout.py show oxygen
    python packs/gtnh/layout.py steps steel_fast
    python packs/gtnh/layout.py check steel_fast aluminium stainless_steel
    python packs/gtnh/layout.py survey

`check` with several names lays them one after the other into the same base. Naming a line twice doubles it. `json` prints every block with position, front, circuit, covers and open sides.

## One output side

A small machine pushes items and fluids out of the same face, and its screen face takes and gives nothing ([source](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/metatileentity/implementations/MTEBasicMachine.java#L339)). So:

- The screen looks to the aisle, the output face to the service strip.
- Solids leave by the output face. A fluid beside them leaves by a pump on another face. An LV pump moves 640 L/s, far more than any small machine here makes.
- A small machine has one tank in and one tank out. A second fluid is in cells. When only one fluid needs cells, a canning machine stands right behind the machine, output face to output face, and the cells go to and fro between the two without a pipe. `lines.json` counts this fluid as if it came by pipe, so these canning machines are missing in its block lists.
- With cells on both sides, or solids beside cells, a plain chest stands behind the machine at height 2, the filling canning machine below it and the emptying one above it. Each of the three has a [filtered conveyor cover](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/covers/CoverItemFilter.java#L30) on its output face. It pulls only its own item out of the chest, and everything else goes back in. A super chest behind the chest pulls out the solid. The cover is made in LV.
- A machine that needs four faces besides screen and output also stands one block higher, so a pipe can come from below.
- Tanks are locked and have a fluid filter where a shared lane feeds them. Super chests are locked. What fits nowhere goes to a plain chest behind one restrictive pipe, which counts as 100 blocks, so every good reaches its own chest first.

## Rules

- Two networks of the same kind with different contents never touch face to face, there is at least one block between them. Pipes and cables may touch each other, they never join. Paint each network in its own colour too.
- A shared transformer feeds one cable, at most 90 % of its 4 amps. In LV its machines are at most 5 blocks apart.
- An LV blast furnace works with 2 blocks of tin cable and starves with 3. Its transformer touches the first energy hatch.
- Tanks hold at least 10 minutes. Walkways and aisles stay free, every tank and chest is within 4 blocks of a place to stand.
- Power is connected last.

## Multiblocks

Hatch places and blocks are read from the source for the [blast furnace](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/tileentities/machines/multi/MTEElectricBlastFurnace.java), large chemical reactor, vacuum freezer, pyrolyse oven, distillation tower, oil cracker, bricked blast furnace, coke oven, implosion compressor and alloy blast smelter.

- **Distillation tower:** one layer for each fluid product, plus the first. Each fluid leaves only on its own layer, and a layer without a hatch is an error. The order in `layers` is that of the source, not that of `lines.json`.
- **Oil cracker:** the feed on one side, steam or hydrogen in the middle, the product on the other side.
- **Smallest tower:** it has two upper layers. When only one fluid comes out, the other layer still gets an empty hatch.
- **Coke oven:** no power, no maintenance. Items and fluids pass through Coke Oven Hatches (id 237) in the wall. A screwdriver sets each to input, item output or fluid output. So it runs without a hand.
- **Bricked blast furnace:** [no pipe, hopper or bus can fill or empty it](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/tileentities/machines/multi/MTEBrickedBlastFurnace.java#L488). `steel_primitive` only places four of them, all steel in it is made by hand.
- **Long HV cable:** a blast furnace that would starve gets a third energy hatch.

## The six lines

All six pass the checker, alone, doubled, and all together in one base with five `oxygen` lines.

| Line | Hall | Blocks alone | Open |
|---|---|---|---|
| `oxygen` | lines | 274 | 3 steam turbines, 4,620 L/s of steam at full load. Its hydrogen is burnt in 3 gas turbines |
| `steel_fast` | smelting | 228 | Needs 200 L/s of oxygen, that is 5 `oxygen` lines |
| `aluminium` | smelting | 255 | Throws spare water away, see below |
| `polyethylene_early` | chemistry | 96 | |
| `stainless_steel` | smelting | 275 | |
| `sulfuric_acid` | chemistry | 128 | |

LV lines have their own steam turbines and do not use the cable from the power house. Their transformers go up to MV and down again inside the hall.

## Spare water is thrown away

This is allowed for water. When the lane and the tank are full, the tank throws the rest of the water away (void overflow button). Without it `aluminium` stops. It is in `void` of `layout.json` with `confirmed` true. The checker refuses it for every other good, and naphtha is on a list that is never thrown away, whatever else the file says.

## All 179 lines

141 pass the checker, each alone in an empty base. 38 do not work yet:

| Why | Lines |
|---|---|
| Clean room, its inside is not planned (19) | doped_wafers, fiber_boards, cpu, nano, quantum and nor chips, 13 circuit lines |
| Several fluids in cells in one small machine (13) | pvc_early, osmium, iridium, platinum_powder, rhodium, ruthenium, palladium, argon, drilling_fluid, leach_residue, polybenzimidazole, advanced_glue, p507 |
| No plan of the machine: digester, dissolution tank, neutron activator (2) | samarium, naquadah |
| One solid made in the line goes to two steps (1) | epoxy |
| A step needs a higher tier than the line (3) | chrome, niobium_titanium, luv_superconductor |

For the second group a large chemical reactor is the way out where the recipe has one, or fluids over AE2. `survey` tries fewer arrangements than `plan`.

## Not sure

- The recipes and prices of the super tank and super chest were not read, so their age is open.
- The chest with three filtered conveyors was only read in the source. Try one `glycerol` or `chlorine` machine first: do the cells go round, and does the chest not fill with the wrong item?
- The third energy hatch of a blast furnace should only add amps. Look whether the recipe runs with the planned power.
- Frame, firebox and pipe casing names come from the language file, except the frame box, which is from memory.
- Placing a pipe against another one can open a side by itself. The bot has to read back the open sides after each network.
- Steps do not split the work between the players yet.
