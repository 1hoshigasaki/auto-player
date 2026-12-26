# GTNH bees and magic, for bots

Facts, numbers and sources are in `packs/gtnh/magic.json`. What a bot must wear and carry is in `packs/gtnh/survival.json`, see [gtnh-survival.md](gtnh-survival.md). Bees have their own page, [gtnh-bees.md](gtnh-bees.md). Nothing here was tested in game.

**This plan does Thaumcraft and Blood Magic.** No GT tier up to LuV was found to need them. They run beside the main line, never instead of it. GregTech pollution is off in our run. Flux, taint and warp stay on.

| Goal | Age | What for |
|---|---|---|
| 1. Thaumic Restorer | MV | Repairs oblivion frames |
| 2. Maddening Frame of Frenzy | HV | Best bee frame |
| 3. Well of Suffering with the Extreme Entity Crusher | EV | Blood without bleeding |
| 4. Ore meteors | late EV | Platinum group, desh, naquadah, wild bees |

## Thaumcraft, step by step

| Age | Step | The bot must be able to |
|---|---|---|
| LV | Twilight Forest, kill the Naga | Fight, use a portal |
| LV | First wand, Thaumonomicon. Take recipes from NEI | Craft, right click with the wand |
| LV | 16 shards of each kind, from infused stone or a Pech | Mine, trade with a creature |
| LV | Thaumometer, scan the quest's list in order | Use an item on blocks and creatures |
| LV | Research table, scribing tools, arcane worktable | Drag aspects on a hex grid |
| LV | Crucible, nitor, alumentum, thaumium | Throw exact items in |
| MV | Wand with 50 vis. Opens Red Heart Canisters: up to 10 hearts | Refill at nodes |
| MV | Alchemical furnace, jars, tubes | Place and connect tubes |
| MV | Ethereal Blooms around the magic corner | Plant |
| MV | Infusion altar, all in pairs | Build an exact pattern |
| MV | **Thaumic Restorer** with a jar of Instrumentum | Insert, extract, read damage |
| MV | Research Completer, takes the hex game away | Build a multiblock |
| MV | Litmus paper, bath salts, spa, soap | Bathe, read warp |
| EV | Void metal, for the tier 4 altar. Asks for about 30 warp | Research far from the base |

## Bee frames

| Frame | Mutation | Queen lives | Uses | How to get |
|---|---|---|---|---|
| **Frenzy** (Maddening Frame of Frenzy) | x10 | 1 bee tick, 27.5 s | No limit, 1,000 LP each | 4 imbued slates, 4 nitor, blood frame base. Tier 3 altar, HV |
| **Oblivion** | x1 | 1 bee tick | 50, can be repaired | Stronghold libraries first, later by hand |
| Mutagenic (GT++) | x5 | 1 bee tick | Few | Plutonium. Sources differ on repair |

- All three are for breeding only. Oblivion and frenzy give no combs.
- Frenzy also makes princesses weaken 10 times faster. Use pristine ones and keep spare drones.
- **One frenzy frame, never two or three.** Frames multiply, and a mutation factor over 10 can turn a pristine princess ignoble (read in the jar, see `bees.json`).
- Without LP a frenzy frame breaks. It does not hurt anybody.
- Repair: 1 Instrumentum mends 8 points. An oblivion frame needs 7, in 3.5 s. Take it out at 45 of 50 uses, and use two frames in turns.
- The Restorer does not mend GregTech tools, Tinkers' tools, wands or serums.

## Blood Magic, step by step

| Age | Step |
|---|---|
| HV | First altar. It needs infusion parts first. Keep 23 by 23 blocks free, it grows to that |
| HV | Bleed by hand for the Weak Orb: 5,000 LP. Stop at 10 health |
| HV | Tier 2: 8 runes. Apprentice Orb. Dagger of Sacrifice on weak mobs |
| HV | Tier 3: 20 more runes, 8 blood-soaked thaumium, 4 glowstone. Make one frenzy frame for each apiary |
| EV | Magician Orb, needs titanium |
| EV | Tier 4: 28 more runes, 16 blood-soaked void blocks, 4 large blood bricks. Master Orb |
| EV | Well of Suffering: 36 ritual stones, 50,000 LP |
| EV | Extreme Entity Crusher under it, in ritual mode |
| EV | 8 to 11 speed runes, or a second altar only for filling the orb |
| EV | Kill a demon for its blood shard, make the awakened crystal |
| late EV | First meteor |

### Blood without risk

- The two belong together. In ritual mode the crusher plays mobs, so no mob has to live and nobody bleeds.
- The master ritual stone stands straight above the middle of the crusher, the altar within 5 blocks of it.
- Power: 480 EU/t in ritual mode, 1,920 EU/t in normal mode. The kind of mob changes only the loot.
- It gives 2,000 LP a second and costs 160. Left: 1,840.
- **The orb is the bottleneck.** A Master Orb takes only 500 a second. 11 speed runes bring it to 1,875. A full altar throws the rest away.
- Many speed runes can empty the altar during a craft, and the progress goes back.

## Meteors

The ritual is called Mark of the Falling Tower. Each call costs 100,000 LP and then the price of the meteor. The item dropped on the master stone chooses it.

| Meteor | LP | Ore blocks | Good for | Orb | Minutes, no runes / 11 runes |
|---|---|---|---|---|---|
| OWMeteorVersionTwo | 300,000 | 22,198 | Cheap test, common ores | Master | 13 / 4 |
| LegacyMarsMeteor | 500,000 | 10,395 | Desh, chromite without a rocket | Master | 20 / 5 |
| BeeHive | 500,666 | 1,522 | Wild hives, also in a garden world. The catalyst is a frenzy frame | Master | 20 / 5 |
| PureOWOreMeteor | 600,000 | 36,137 | Many common ores | Master | 23 / 6 |
| **CallistoMeteor** | 1,000,000 | 26,380 | Platinum, iridium, palladium, chrome, tungsten | Master | 37 / 10 |
| SpaceyOres | 1,500,000 | 13,574 | Naquadah, meteoric iron | Master with orb runes | 53 / 15 |
| PureMoonOreMeteor | 2,000,000 | 18,853 | Bauxite, ilmenite | Master with orb runes | 70 / 19 |
| SuperPlatinumGroupMetals | 12,500,000 | 12,893 | Whole platinum group | Archmage with orb runes | 420 / 114 |

All 19 useful ones with ores and catalyst are in `magic.json`, part `meteors`.

- **It breaks no blocks**, but the blast hurts everything out to 8 times the radius. 200 blocks from the base is enough.
- **It only fills air.** In solid ground the ore is lost. So call it over a stand in the open air, higher above the ground than its radius.
- In the garden world the base platform hangs about 60 blocks up. The stand can have the same height, but stays 200 blocks away.
- Collect with an ore drilling plant above it, or a bot with a 3x3 hammer.
- Never use WarpTaintMeteor: it is made of taint.

### When does it pay?

| Way | Ore blocks an hour | EU/t |
|---|---|---|
| HV miner | 1,800 | 128 |
| Ore drilling plant 2 (IV) | 720, but 3 times the crushed ore | 192 |
| Ore drilling plant 4 (LuV) | 4,800, but 3 times the crushed ore | 3,072 |
| Void miner 1 (ZPM), no gas / neon | 7,200 / 28,800 | 32,768 |
| Meteors, 11 speed runes | 367,000 fall | 480 |

- **Digging is the limit, not blood.** 22,198 ores keep a drilling plant 4 busy for 4.6 hours.
- It pays for what is rare or far away. It does not pay for iron or copper with a vein nearby.
- It pays from late EV until void miners with noble gas run in ZPM.

## Protection

The bots may be undying, but they play as if they could die.

| Danger | Rule |
|---|---|
| Warp | Read it after each forbidden step. Stop above 50. From 160 on there are explosions, from 200 a Wither |
| Permanent warp | Pure Tears set off everything at once. Only 100 blocks from the base |
| Flux | Under 100 points in the crucible, nothing left in it, scrubber beside it |
| Taint | Blooms around the corner. Report it, never step on it |
| Empty blood network | A sigil or bound tool takes the missing LP out of the health, through armor. No such thing on a bot |
| Rituals with too little LP | Only nausea. Still, check before |
| Convocation of the Damned | Not in the home worlds. Its city grows to 1,000 by 1,000 blocks |

`survival.py check` knows the goals `infusion`, `warp_work`, `well_of_suffering` and `meteor`.

## Leave these

| Mod | Why |
|---|---|
| Witchery | Long manual chain. Exception: the attuned stone for the first altar comes from its oven |
| Botania | Only prismarine (ZPM) matters, and a laser engraver makes it too |
| EMT | Magic power is more work than GT power |
| Small Thaumcraft add-ons | GT covers and AE2 already do the job |
| KAMI | End-game gear from IV on |
| Avaritia | From UHV on the tier chapters ask for it. Then it is part of the way |

## Proposals for other files

Only proposals. Not written there.

**`progression.json`** (`needs` name existing steps and those below):

| Age | id | title | needs | gate |
|---|---|---|---|---|
| mv | mv_wand | Wand with 50 vis, infusion altar | lv_twilight, lv_naga | false |
| mv | mv_restorer | Thaumic Restorer | mv_wand | false |
| hv | hv_blood_altar | Blood altar tier 3 | mv_restorer | false |
| hv | hv_frenzy | One frenzy frame for each apiary | hv_blood_altar | false |
| ev | ev_blood_altar | Blood altar tier 4, Master Orb | hv_blood_altar, ev_titanium | false |
| ev | ev_blood_power | Well of Suffering with Extreme Entity Crusher | ev_blood_altar | false |
| ev | ev_meteor | First ore meteor | ev_blood_power | false |

**`tasks.json`**, new kinds: `magic_research`, `infusion`, `frame_repair` (goes with `bees`), `blood_craft`, `meteor` (call), `meteor_dig`.

**`bees.json`**, part `frames`, new entry:

`"frenzy": {"uses": 1, "mutation": 10.0, "lifespan": 0.0001, "production": -9001.0, "decay": 10.0, "lp": 1000, "mod": "MagicBees"}`

## Bot commands

None of these has run in the game: `vitals`, `use`, `pattern`, `compare`, `pedestal`, `toss`. See [gtnh-bridge.md](gtnh-bridge.md).
**Still missing:** the research screen. It can wait, the Research Completer replaces most of it.

## Not verified

- Whether a drilling plant finds a meteor that hangs in the air. It should.
- Whether the crusher keeps its ritual link after a restart of the server.
- How many of the 108 meteor stones are dusk stones.
- Which boss drop each wand rod needs, beyond Naga scales and Lich bone.
- Names of catalysts with metaitem numbers. Look them up in NEI.
- The quest says 10 LP for each hit of the Well, config and code say 25. We use 25.
- That no GT recipe needs a magic item. The whole recipe list was not searched.
