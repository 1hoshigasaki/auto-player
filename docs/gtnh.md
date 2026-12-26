# Moving to GregTech New Horizons

The newest GTNH release on the wiki is 2.9.3 (13 December 2026), on Minecraft 1.7.10. Nothing here has run in GTNH yet.
**Read** means seen in our code, on the wiki or in a GTNH repository. **Unverified** means known only from memory or a guess.

## In short

The Python side that talks, remembers and plans can stay. The mod that moves the player and works the machines has to be written again. The largest piece is walking and digging, because no Baritone for 1.7.10 turned up in a search.

## What stays

| Part | Why |
|---|---|
| `office.py`, the website, `library.py`, `runlog.py`, `advisor.py` | No item or block names in the code (read) |
| `packs/*.json` | Everything about a pack is data here |
| `client.py` and the HTTP commands | Plain JSON over 127.0.0.1. The new mod should answer the same commands |
| `BridgeServer`, `Command`, `Lane`, `Terrain` (Java) | No Minecraft, Forge or GTCEu imports (read) |
| Ideas in `chief.py`, `agenda.py`, `atlas.py`, `chain.py` | The logic is general, but names of this pack are mixed in and have to move to the profile |

## What depends on 1.20.1

| Part | Bound to | In GTNH |
|---|---|---|
| All other Java classes | Minecraft 1.20.1, Forge 47, Java 17 names | New mod for Forge 10.13.4.1614 (read in the GTNH template `ExampleMod1.7.10`) |
| `Pilot`, `Vein`, `Shaft`, `Climb`, `Dive`, `Floor` | Baritone API 1.10.5 | Own pathfinder |
| `Machines`, `Catalog`, `Plant`, `Workshop` | GTCEu Modern classes | GT5-Unofficial classes. Machines are tile entities with a machine inside |
| `Quests.java`, `quests.py` | FTB Quests | BetterQuesting. Reading the files works in `library.py`. Claiming has to be written |
| `Party`, `Land` | FTB Teams and FTB Chunks | ServerUtilities has claims and loaded chunks (wiki, Miner page) |
| `Network` | AE2 15 | The GTNH version of AE2. Its API is older and differs (unverified in detail) |
| `planner.py` (249 lines with item names), `progress.py`, `lines.py`, `works.py`, `scan.py` | `gtceu:` names, recipe names, layouts for GTCEu blocks | New tables. The layouts have to be designed again |

Things that behave differently (wiki):

- Electric machines explode when rain falls next to them. Every line needs a roof.
- Machines pollute in the normal pack. Pollution is off for this run, see below. Then a muffler does not need its free block of air either, but the hatch is still part of the building.
- The first water source for boilers is the Railcraft water tank, not the primitive pump of the community pack. The steam water pump eats 1500 L/s of steam.
- The blast furnace for the first steel is the bricked one. It takes gypsum and calcite, and 240 to 360 s an ingot.
- Miners need mining pipes and do not load their chunk.

## Names of items and blocks

In 1.7.10 an item is a name and a damage number. GregTech puts very many things under one name:

- Red alloy ingots are `gregtech:gt.metaitem.01` with damage 11308 (read in a quest file).
- Machines are `gregtech:gt.blockmachines`, and the damage is the machine ID. 679 is the LV miner and 1000 the electric blast furnace (IDs read in `MetaTileEntityIDs.java` on master, the block name is from memory).
- A placed machine keeps this ID in its tile entity. The number in the world is something else (unverified, check first).

So the bridge must always send `name:damage`, for example `gregtech:gt.metaitem.01:11308`. Damage 32767 in a quest or recipe means any. Numeric block IDs differ from world to world and must never be stored.
The display name should be sent as well. Without it neither a person nor a model can read these names. Ore dictionary names such as `ingotRedAlloy` are the natural replacement for the item tags of 1.20.1.

## Recipes

`planner.py` and `chain.py` live from the full recipe list, and `library.py` looks recipes up in the same form. The new bridge should write that JSON from the game:

- GregTech recipe maps for all machines, with voltage, time, fluids, chance, coil heat and cleanroom.
- The crafting and furnace lists of the game, with ore dictionary names resolved.
- Recipes of other mods through the NEI handlers, only where needed.

The GTNH version of NEI can export some lists. Whether they hold everything the planner needs is unverified. An own export is safer.

## Quest book

In the pack repository, `config/betterquesting/DefaultQuests` holds one JSON file for each quest, sorted in folders by chapter. An installed game has one packed file instead, `DefaultQuests.json.gz`. `library.BetterBook` reads both. The whole book of the installed 2.9.3 was read this way: 3,798 quests.
Point the library at a game with `python library.py --pack gtnh folder game PATH`. This is done for the installed game.

## Crops: is 31/31/31 right?

It depends on the version. The order is Growth / Gain / Resistance.

- **2.8.4 and older, IC2 crops.** No. The wiki wants 23/31/0 on a full field. Growth of 24 or more makes a crop spread weeds to its neighbours. Resistance makes the crop ask more of its surroundings and slows it a little. 31/31/0 is only for crops without neighbours or in the greenhouse. For breeding the wiki uses 21/31/0.
- **2.9.0 and newer, CropsNH.** Mostly yes. Resistance 31 stops sickness, weeds and trampling, and the seed always drops. Growth above 24 still acts like a weed, but resistance at least as high as growth holds that back. Fertilizer in the parents raises the odds, and only a crop manager reaches the best level.

So a task "breed 31/31/31" fits 2.9 and is wrong for 2.8. The breeding code must read the version first. The industrial farm in MV replaces most of the walking.
Sources: [IC2 Crops Guide](https://wiki.gtnewhorizons.com/wiki/IC2_Crops_Guide), [CropsNH](https://wiki.gtnewhorizons.com/wiki/CropsNH).

## Everything automatic

Every line has to run without hands. The rules are in `packs/gtnh.json` and come out with `python library.py --pack gtnh rules`. Whoever hands out the work reads them before the checklist of the age.

- **Finished means only raw goods are brought.** Ore, wood, crops and oil may be carried. Everything else comes by pipe from its own machine.
- `python packs/gtnh/lines.py hands` lists goods that still need a machine in front of a line. Today 30 of 102 lines need one. Ground charcoal alone is needed by 11 lines.
- **New base in EV, not IV.** Titanium opens the personal dimension in late HV, and AE2 comes in EV. From then on machines go into halls on AE2, with subnets for ore, tanks and crops.
- **The biome and layers of that dimension are fixed once it exists.** Pick a flat or empty one with a humid biome.
- **A quantum bridge joins the old mines and rigs to the new base.** Its singularity takes 512,000 items (quest book). Until then workers carry raw goods.

## What has to happen in each age

1. Read: the wiki article of the age, every article with its tag, more pages by name, and the pages of GuideNH, the guide inside the game. `library.py study AGE` lists them. A model that leads cannot assign tasks before it wrote a note on each (`office.py`). EV has the most, 144 pages, since all of AE2 is in there.
2. Quest book: it leads the order. Each checklist has an entry `rewards`: finished quests claimed, loot bags opened, coins stored. **The 1.7.10 mod cannot claim yet**, that is still to write.
3. Checklist in `packs/gtnh.json`: `library.py checklist AGE`. The rule `ready` keeps the team in an age until the next one is easy.
4. Lessons of `deaths.py`.

More: food and healing axe in `gtnh-food.md`, bees and magic in `gtnh-magic.md`, wood power and blast furnace banks in `gtnh-power.md`, the big ME network in `ae2.md`.

## Seeds and replays

[gtnh-seedlib](https://github.com/OrderedSet86/gtnh-seedlib) has maps of ore veins, villages and chests for known seeds. [Its route map](https://orderedset86.github.io/gtnh-seedlib/routemap/) shows them. The bots could read `worlds/SEED/dim0/veins.json` straight away and skip the search for ore.

- **Best seed for the first test: `-645315928233852309`** with world type `RWG2_CONTINENTS`, made for 2.9.3. Blocks from spawn: iron 41, gold 59, tin 73, copper 123, coal 139, redstone 168. A smeltery village is 237 blocks away.
- The world only comes out exactly like this with the [determinism mod](https://github.com/OrderedSet86/gtnh-determinism), built from commit `dffa99e` or later. It was not downloaded. That needs a yes first.
- Such a map tells more than a player would know. It suits speed tests. For a fair run the bots should search themselves.
- [gtnh-speedrun-audit](https://github.com/OrderedSet86/gtnh-speedrun-audit) logs which machine was placed when. It covers versions up to 2.9.2, so it does not help yet.

## Order of work

1. Pick the GTNH version and freeze it. Make a local test world on a server bound to 127.0.0.1.
2. Bridge that only reads: state, bag with `name:damage` and display names, blocks nearby. Same JSON as now.
3. Recipe export. Then run `planner.py` and `chain.py` on it, with their names moved to the profile. This shows the missing data early and needs no walking.
4. Walking, digging, placing and climbing. Start with a small own pathfinder: flat walks, stairs, ladders, straight 3x3 tunnels. `Lane` can stay.
5. Chests, crafting, furnaces, then GregTech machines, covers, pipes, cables and maintenance.
6. Quests: which are done, claim rewards.
7. Stone and Steam with the checklists in `packs/gtnh.json`. Water tank, tree farm and coke ovens before the second boiler.
8. New layouts with roofs for LV. Then miners, rigs, crops, and AE2 in EV.

## Open risks

- **Pathfinding.** The most work and the least certain. One web search is no proof that nothing exists.
- **Java version.** GTNH also runs on new Java through `lwjgl3ify`. The template compiles new syntax for the old target. Which Java our mod may use has to be tried.
- **Mixed names.** A wrong damage number crafts or throws away the wrong thing. Compare display names before anything is destroyed.
- **Early deaths.** The wiki warns of infernal mobs, dark nights, hunger and exploding boilers. The community pack test ran on Peaceful, which says little about this.
- **Veins.** The survey code knows the ore blocks of GTCEu. GTNH has its own ore blocks, small ores and a vein grid of three chunks.
- **Time.** The wiki estimates 1600 hours for a team to finish the pack.
- **The wiki contradicts itself.** It puts the large steel boiler in late LV on one page and in HV on another. Ask `library.py --pack gtnh settle SUBJECT`, and read the source code when it says `needs_source`.
- **Machine IDs come from master.** Compare them with the release that gets installed.

## What the library may read

`robots.txt` of the wiki closes `/w/` for programs, and with it the API. Pages under `/wiki/` are open. So `library.py` reads the pages, one at a time and only on demand, and takes the list of names from the sitemap. The API code stays for wikis that allow it. If the API is wanted, ask the wiki team first.
The power numbers in the checklists that carry `"check": true` are our own sums from wiki numbers, or uncertain for another reason.

## Settings of our run

- **Pollution off**: `B:"Activate Pollution"=false` in `config/GregTech/Pollution.cfg`, on the server and on every bot, before the first start. Thaumcraft's flux and taint are something else and stay on.
- **Backups**: every 2 hours, the last 5. The server mod ServerUtilities makes them; the pack comes with every 30 minutes and 12 kept, so only 6 hours back. In `serverutilities/serverutilities.cfg`: `S:backup_timer=2h`, `I:backups_to_keep=5`, `B:delete_custom_name_backups=false` (named ones, made with `/backup start NAME` before a risky step, then stay until somebody removes them), `B:need_online_players=true`.
- **Loading one:** the mod has a window for it only in single-player. On a server: stop the bots, stop the server, move the broken world aside (never delete it), unpack the backup, start, then `python rollback.py loaded ...`. How the zip is laid out has to be looked at once on our own server.
- **Garden world:** the portal comes from the titanium quest in HV and has to stand in the Overworld. Weather, time of day and sky can be changed later, layers and biome not. The first preset (bedrock, 3 dirt, grass) has its ground at y 4.
