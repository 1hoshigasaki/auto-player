# Ores and mining in GTNH

For pack 2.9.3 (GregTech 5.09.54.279). Facts with links are in `packs/gtnh/ores.json`, the logic is in `packs/gtnh/ores.py`. Nothing here ran in the game. Counts are averages worked out from the source code, and ore per hour rests on one measurement of ours and some guesses.

## Where veins are

- One vein in every third chunk on both axes. New worlds: chunk mod 3 is 1, so ..., -5, -2, 1, 4, ... Dig at block `chunk*16+8`. Only old worlds are mirrored at 0, which is the rule the wiki still gives ([source](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/GTWorldgenerator.java)).
- A vein is nine layers high. The secondary ore is at the bottom, the primary at the top, a third kind in between ([source](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/WorldgenGTOreLayer.java)).
- A vein holds about 1000 to 6800 ores, not "several hundred". A first shaft hits the centre, and more than half of the ore lies within 13 to 16 blocks of it.
- Nether and End ore gives two raw ores a block. Fortune works on ore the world made: 1.33, 1.75 and 2.2 times for level 1 to 3 ([source](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/ores/GTOreAdapter.java)).

## Shopping list

"Points" is how many grid points one has to check on average for one such vein.

| Age | Need | Best vein, height, points |
|---|---|---|
| Stone | Copper | Chalcopyrite and copper, y 5-60, 13 |
| | Tin | Cassiterite sand, y 50-60, 13. On mountains also chalcopyrite and vermiculite, y 80-200 |
| | Iron | Brown limonite, y 10-40, 8 |
| | Coal | Coal, y 30-80, 16. One vein is about 4600 ores, so dig one and stop walking |
| Steam | Redstone | Redstone, y 5-40, 17. Needs mining level 4. Its ruby is the chrome of MV |
| | Gypsum, calcite | Basaltic mineral sand, y 50-60, 13. Lazurite and lapis, y 20-50, 25. Only about 200 of each in a vein, so save them |
| | Gold | Magnetite and gold, y 30-60, 6 |
| | Copper, iron, redstone, zinc | Nether, two for one: tetrahedrite y 80-120, limonite, redstone, sulfur y 5-20 |
| LV | Lead, silver, cryolite | Twilight Forest: galena and cryolite, y 5-30, 26. The wiki wants three of them for MV |
| | Tin in bulk | Twilight Forest: tin and cassiterite, y 20-32, 21 |
| | Nickel, cobalt, arsenic | Twilight Forest: garnierite and nickel, y 5-20, 26 |
| | Lubricant, salt | Soapstone, y 20-50. Rock salt, y 50-70. Also look for oil fields now |
| MV | Aluminium | Clay from a mesa with cryolite. There is no bauxite before the Moon |
| | Manganese, tantalum | Grossular and manganese, y 20-30. Rare: 31 points in the Nether, 51 in the Overworld. Mark it whenever it turns up |
| | Chrome, antimony, certus | Ruby of the redstone vein. Tetrahedrite. Quartzite in the Nether, y 80-120, 31 |
| HV | Titanium, neodymium | Moon: bauxite y 10-80 (4 points, holds more ilmenite than the ilmenite vein), bastnasite y 20-40 |
| | Platinum early | Nickel ore washed in mercury: 0.7 platinum for each crushed ore |
| EV | Tungsten, uranium | Scheelite and tungstate, y 20-60, on Deimos 33 points. Also in the asteroids of the End, which HV reaches. Uraninite on Deimos |
| IV | Platinum metals, naquadah | Asteroids: platinum and palladium 36 points, sheldonite 71, naquadah 12 |

Amounts for each age are missing. They have to come from the recipe planner.

## How to find a vein cheaply

1. **Look at small ores first.** A vein puts dozens of small ores of its own four kinds into every chunk it touches, from y 10 to 170. Ruby means redstone, asbestos means cassiterite sand. Copper, tin, iron, zinc and other everywhere-ores prove nothing. `identify` weighs what was seen.
2. **Ore finder wand** from early Steam: stand on the centre near sea level and try one ore of each vein. No digging.
3. **Prospector's scanner** from LV. An LV one reads a chunk only 24 % of the time in chat, but the veins go to the map without that luck.
4. **Shaft**, 1x2 with a ladder on every second block, only down to the lowest vein that is wanted. Click the first ore by hand so that the map keeps it.

Every find goes into `Book` at once, also empty points. `next_centres` then gives the next point nobody has seen.

## How the workers mine

- `trips` gives each of up to five workers a different vein, picked by ore that is left and by time, not by sightings. Whoever is not needed prospects. Claim the vein before walking and report what was dug.
- **Clear the middle, leave the edge.** One worker with a steel hammer takes about 1600 ores in 22 minutes from a copper vein, 57 % of it. An iron pickaxe needs 80 minutes for the same. So the tool forge comes right after the first steel, before the big mining trips.
- **Tools.** Iron pickaxe, bronze pickaxe (level 4 once worked in), then a steel or obzinite Tinkers hammer. Cobalt in LV, vanadium steel or void metal in MV. Lapis for fortune, redstone for speed, mending moss. The GregTech hammer is for crafting, not 3x3.
- **Safety.** Never dig straight down on the block underfoot. Torches every 8 blocks, cobble against lava, food, spare pickaxe, shaft closed at night. In the Nether tunnel in from the side at y 12, because digging down ends in a fall. Pigmen attack whoever breaks ore.

## Miners

| Machine | Reach | Ores an hour | Part of a copper vein | Raw ore for one ore |
|---|---|---|---|---|
| LV | 17x17 | 450 | 28 % | 1.33 |
| MV | 33x33 | 900 | 71 % | 1.75 |
| HV | 49x49 | 1800 | 96 % | 2.2 |
| Drilling plant 1 | 6x6 chunks | 300 | 4 whole veins | 3 |
| Steel hammer | by hand | about 4400 (measured with our worker in the community pack) | 57 % | 1 |

- A worker is much faster, but a miner costs only a few minutes of setup. So workers fetch what is short now, and miners sit on veins needed for the whole age. Many at once, not one.
- Do not put an LV miner on a vein and expect all of it. It only reaches a quarter. Wait for MV, or use three or four.
- Every miner needs a roof, power, a chest on the output side, one pipe for each block down, and **all chunks in its reach loaded** (LV 4, MV 9, HV 16 when it stands on the centre). Without that it stops as soon as the workers walk away.
- The drilling plant loads its own chunks, but uses 2000 L of drilling fluid for each ore. `plant_spot` gives the place where the smallest one covers four vein centres.

## Processing

Smelting raw ore wastes half. Get the steam grinder first, then: macerate, wash, thermal centrifuge, macerate. Three exceptions pay most, with 1000 L mercury a crushed ore: chalcopyrite and magnetite give 0.7 gold, galena 0.99 silver, nickel 0.7 platinum. Gems go through the sifter. In Steam the bricked furnace makes 3 ingots of 2 copper or iron ore dusts, but slowly. `processing.best` in the JSON lists the route for each ore.
