# Crops in GTNH 2.9.3 (CropsNH 2.0.143)

Data: `packs/gtnh/farm.json`. Sums: `packs/gtnh/farm.py`. All rules were read in the source of [CropsNH](https://github.com/GTNewHorizons/CropsNH/tree/2.0.143) and [GregTech](https://github.com/GTNewHorizons/GT5-Unofficial/tree/5.09.54.279). Nothing was measured in a running game.

## Are oil berries good?

**Yes, for both. Chemicals from MV, and from HV also strong enough for main power.** They never run dry. The farm is tiny, the refinery is the big part.

- Not in LV. The seed (`cropsnh:oilBerry`, tier 8) comes only from the MV Crop Breeder.
- In MV without a Distillation Tower only the light fuel is kept, 305 EU of 892. Canola gives almost twice the power then.
- In HV the tower keeps every part. Oil berries pass canola, and naphtha and refinery gas feed plastics.
- Bonsai wood through benzene gives even more fuel per farm, but needs far more machines (74 pyrolyse recipes at once for one MV farm).

The whole power plan is in [gtnh-power.md](gtnh-power.md). What the crops can carry:

| Age | Power | Beside it |
|---|---|---|
| Steam, LV | bonsai wood and charcoal | canola: biodiesel, lubricant |
| MV | first drilling rig, canola biodiesel | breed oil berries, oil goes to chemicals |
| HV and up | wood to benzene, oil berries to boosted diesel, two legs that do not depend on each other | oil goes to plastics first |

One Industrial Farm, best upgrades, after farm, refinery and singleblock generators (`worth()`):

| Farm | Oil L/t at 1/1/1 | at 31/31/31 | Net EU/t oil berry | Net EU/t canola | Net EU/t wood (benzene) |
|---|---|---|---|---|---|
| MV, 60 blocks | 2.9 | 43.8 | 10,600 | 19,300 | no tower |
| HV, 80 blocks | 10.2 | 155 | 110,000 | 63,000 | 214,000 |
| EV, 100 blocks | 24.6 | 374 | 189,000 | 111,000 | 334,000 |
| MV manager on sticks, 450 blocks | 1.1 | 16.8 | 4,200 | 7,500 | no tower |

The net columns are for 31/31/31. At 1/1/1 an MV oil farm gives 530 EU/t, an HV one 6,000. From IV on a 1/1/1 farm eats more than it gives.
Per 1,000 blocks of farm at 31/31/31 (refinery not counted): MV farm 177,000, HV farm 1,370,000, MV sticks 9,200 EU/t.
An MV farm drinks 17.6 L/s water and 17.6 L/s enriched fertilizer. The farm itself takes 180 EU/t in MV, 1,320 in HV, 7,680 in EV.

**The oil berry table on the wiki is 1.4 to 1.6 times too high.** Its numbers fit the code only when the tier penalty and the rounding to whole cycles are left out.

**Against a rig.** A good T1 rig (100 L per operation on the map) starts at 12.5 L/t and falls to zero, 20 million L in all, about 44 hours. Four oil chunks in five are worse. One MV farm is worth a quarter of it at 1/1/1 and 3.5 of it at 31/31/31, for ever. So the rig comes first because it is quick, and the farm replaces it.

Refinery for one MV farm at 31/31/31: 9 MV fluid extractors and 13 MV distilleries, or 7 towers on HV power. Scale the refinery, not the farm.

## Other crops worth growing

Yield of one MV Industrial Farm at 31/31/31 an hour. "Crosses" counts from wild plants.

| Crop | Gives | An hour | Crosses | From |
|---|---|---|---|---|
| Any bonsai | logs | 133,000 | 0 | stone |
| Sticky Cane | sticky resin for rubber | 162,000 | 1 | steam |
| Canola | 125 L seed oil each | 37,000 | 1 | LV |
| Salty Root | salt, rock salt, saltpeter | 104,000 | 2 | LV |
| Hemp | casings of the Industrial Farm | 38,000 | 3 | LV |
| Fertilia | calcite, apatite, phosphate for fertilizer | 21,000 | 9 | LV |
| Red Granite Lily | red granite dust, 3 dust are 1 aluminium | 499,000 | 2 | MV |
| Tine, Coppon, Ferrofern | tin, copper, iron | 31,000 / 23,000 / 10,000 | 2 / 3 / 5 | LV |
| Nickelback, Pyrolusium | nickel, manganese and tantalite | 31,000 / 5,500 | 8 / 12 | HV |
| Bauxia | aluminium | 23,000 | 11 | MV |
| Titania, Scheelinium | titanium, tungsten | EV farm: 94,000 / 51,000 | 13 / 16 | EV |

Metal leaves: 4 leaves and acid in a forge hammer give 4 purified ore, or 1 leaf turns 1 crushed ore into 4. The acid is the limit, so multiply real ore first.
Aluminium: the red granite way beats Bauxia by far and needs only two crosses. The [spreadsheet](https://docs.google.com/spreadsheets/d/1I9QKTI-RpLQmdOqtCui457Tt4PNjQ9OT7brxcpDpFic/) ranks it best too. It is made for 2.2.3 with the old crops, and only its aluminium tab could be read.

## Breeding order for a bot

`farm.py plan` prints everything, `farm.py breed <crop>` one route.

1. LV: Sticky Cane (jungle bonsai + sugar cane), Canola (oxeye daisy + wheat), then the Salty Root (sugar beet + canola).
2. Stone Lily (vine + pumpkin). It is the parent of nearly everything.
3. Sand Lily (+ cactus), Nether Stone Lily (+ nether wart), Soul Sand Lily (both together).
4. Basalt Lily: Stone Lily + Sand Lily, basalt below the empty stick. 1 in 16, about 20 minutes. This skips Goldfish and Inkbloom.
5. Black Granite Lily (stone + basalt), Withereed (basalt + black granite, coal block below).
6. MV: Crop Breeder, Soul Sand Lily + Withereed = **Oil Berry**. Both seeds are used up and it works half the time, so bring several.
7. Beside it Red Granite Lily (stone + poppy), Tine, Coppon, Ferrofern, then the rest by age.

Rules the bot must know:

- **The block below the empty stick picks the child.** A child that cannot grow there never comes. Wrong ones are kept out for free.
- Two ripe parents roll every 12.8 s: 1 in 3 something happens, half of that is a copy of a parent, the rest a cross. A fixed cross always wins over a random one.
- End Stone Lily has no other start than step 4's trick with end stone below. Its fixed cross needs Enderbloom, which needs End Stone Lily.
- The MV breeder tank (6,400 L) is too small for a 31/31/31 oil berry (7,848 L). Make it at 24/24/24 or lower, raise it on sticks. The HV breeder can do it.
- Raising values: see [gtnh-workers.md](gtnh-workers.md).

## How the harvest runs by itself

**Crop manager (LV and up).** In the middle of the field, 11, 15 or 19 blocks wide, two levels up and down.

- In a new manager only harvesting is on. **Switch on water, and fertilizer and Weed-EX when wanted.**
- Pipe water in, pull the output slots into a chest or drawer line. A full output stops it.
- Rain harms it. Glass above keeps the sky bonus.
- With 1/1/1 seeds leave fertilizer off: it adds only a quarter for wood and canola, and an LV field eats 340 an hour. Turn it on for breeding and for good seeds.

**Industrial Farm (MV and up).** Needs one seed per place (225 in MV) and, for metal crops, one block of the metal per seed.

- First upgrade: fertilizer unit. Then growth units, from EV or IV one biome unit.
- The Extreme Industrial Greenhouse refuses CropsNH seeds. It takes only vanilla-like plants.
- Grow the 225 seeds on sticks: one 31/31/31 plant copies itself onto empty sticks beside it.

## Open

- Nothing was tried in a game. Check first: a bonsai field of known size for one hour against `farm.py farm`.
- Machine counts (extractors, distilleries, towers) are for normal overclocking without parallels.
- Biodiesel counts methanol at its dear price, made from water and carbon dioxide.
