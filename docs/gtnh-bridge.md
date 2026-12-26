# Bridge for GT New Horizons (Minecraft 1.7.10)

Code: `mods/forge-1.7.10/`. The Python side stays the same: a small HTTP server on 127.0.0.1 inside the game, same paths, same token header, same state fields.

| Part | State |
|---|---|
| `dev.autoplayer.core` (server, protocol, path finder, walking, digging, tunnels, shafts, veins, floors and roofs, trees and crops, diving, trash rules) | Compiled with JDK 8 and tested on simulated worlds. No Minecraft in it. |
| `dev.autoplayer.forge` (adapter to Minecraft, Forge, GregTech, quest book, Galacticraft, Thaumcraft, Blood Magic) | Builds with Gradle against the jars of pack 2.9.3. **Never run.** What the calls do in the game is unproven. |

The simulation only comes close to the physics of 1.7.10. Expect to tune walking, ladders and water in the real game. The real `client.py` was not called either. The test sends the same requests over a socket.

## Commands of client.py

| Command | 1.7.10 | Note |
|---|---|---|
| state, watch, stop, recipes | yes | The field is still called `baritone`, so the scripts need no change. |
| walk, scout, return, trek, tunnel, dig, shaft, climb, mine, probe, plot | yes, core tested | Own path finder. `mine` clears a vein in rows. |
| drift | new | Straight tunnel of 3 by 3: x, y, z, side, count. |
| craft, equip, build, place, bucket, discard | written | `craft` needs a table within reach for more than 2 by 2. |
| inspect, insert, extract, fill, drain | written | For GregTech: `up` is the input, `down` the output, for every way the machine stands. |
| circuit, toggle, connect | written | `toggle` uses a soft mallet, `connect` a wire cutter or a wrench. |
| output_items, output_fluids | adapted | A basic machine has **one** output side for both, its front. Plan lines for that. |
| claim | adapted, core tested | Sends what the buttons of the book send and waits for the answer. See "Quests". |
| submit | new, core tested | Hands in one quest by name, also when that uses items up: quest. |
| loot | new, written | Opens loot bags: count, optional `item`. |
| bonsai | new, core tested | Plants a field of bonsais with its output: x, y, z, count, side, optional `item`. See "Bonsais". |
| eat | new, core tested | Optional `item`, which is then eaten once. See "Food". |
| menu, cook | new, planning core tested | What can be cooked, and cooking it. See "Food". |
| survey | adapted | Same fields, and `ground`: biome, humidity, temperature, rain, flatness and water within 64 blocks. Small ores are left out. |
| platform, gaps | yes, core tested | Clears plants and ground, lays the layer in strips of up to seven, one block in 4 ticks. New optional fields, see below. |
| grove, gate | yes, core tested | Same answers as in the 1.20.1 bridge. |
| harvest | new, core tested | Cuts trees and ripe crops around a place and plants again: x, y, z, count (radius up to 32), optional `item` for the sapling. |
| dive, scoop | yes, core tested | Both turn back for air in time. |
| seal | new, core tested | Puts dirt or cobblestone into all lava in reach. No fields. |
| loadout | written, order tested | Hammer, pickaxe, shovel, ladders, axe, spare pickaxe in slots 0 to 5. |
| trash | written, list tested | See "What may go". Into a trash can in reach, otherwise on the ground. |
| lava, cast, ignite | written | `cast` makes one obsidian from two held buckets and takes the water back. |
| pour | new, written | Right clicks a tank with a container: x, y, z, side, item, optional count. For Railcraft tanks, whose walls have no port. Answer: `poured`, `left`, `container`, `pos`. |
| unbuild | written, list tested | Only listed parts and own machines, empty and not running. |
| maintain | written, choice of tool tested | On the maintenance hatch. Uses duct tape only when a tool is missing. |
| face, cover, uncover | written | See below. The `mode` of a cover is always empty. |
| yard, well, prospect, anchor, purge, shutter | missing | Refused with "Rejected". |
| ae_info, ae_store, ae_take, ae_request | missing | Needs the AE2 version of the pack. |

### New fields and rules

- `platform` and `gaps` take `depth` (1 to 64, size from north to south, `count` is then the size from west to east), `kind` (`floor` or `roof`) and `item` (what to lay, else any dirt, cobblestone or netherrack). Without them they work as before: a square, a strip of two to one side, or dirt for trees with side `down`.
- A floor may hang in the air. Six blocks above it get cleared. For a roof two blocks above it have to be free, and nothing below is touched.
- Where nothing holds the first block, the bot climbs a pillar beside the area and digs it away at the end. The bag needs dirt or cobblestone for the height, on top of the blocks for the roof.
- `platform` refuses an area with buildings, crops, machines, liquids above the layer, or logs without leaves. A log house is not a tree. The same check guards `harvest`.
- `face` on a basic machine sets the side with the screen. The output side is the front of the block and belongs to `output_items`. On all other blocks `face` sets the front.

### Quests

- `claim` without more takes all plain rewards. Answer as before (`asked`, `waiting`, `choices`, `completed`, `open`), now with a real `gained`, `claimed` (how many the server confirmed) and `picks`: quest ID, name and numbered options of up to 40 rewards with a choice.
- `claim` with `quest` and `pick` (counts from 0) takes one reward with a choice. Without a pick it refuses and lists the options. It never chooses by itself.
- **Quests that use items up are left alone.** In the pack 67 quests take what they ask for as soon as somebody asks for a check, among them "Hunger No More" and "Moon Arrival". The older `claim` asked for all open quests and would have given those items away. Now only `submit` with the quest ID does that. A part of the items counts too and is gone, so have all of them in the bag first. Answer: `completed`, `handed`.
- `submit` also ticks the boxes of quests that are only a box to tick.
- Three slots stay free. Rewards that do not fit wait and are counted in `waiting`.
- `loot` opens bags of Enhanced LootBags and Thaumcraft with a normal right click. It needs 8 free slots, 12 for Thaumcraft. Answer: `opened`, `gained`, `floor` (what did not fit), `stopped` (why it ended early).

### Bonsais

GTNH 2.9.3 has **no bonsai pot**. A bonsai is a crop of CropsNH: a sapling on crop sticks on dirt. A crop manager harvests it and leaves the plant.

- x, y, z is the cell of the crop manager in the middle, `count` how far the field reaches: 5 for LV, 7 for MV, 9 for HV. `side` is where the output goes.
- The field must be free dirt or grass. Lay it first with `platform` and `item` `minecraft:dirt:0`. One block more on the side of the output holds the chest.
- The row through the manager stays free for walking and for a cable. All other cells get a sapling: 110 at LV, 210 at MV. `docs/gtnh-power.md` counts what a boiler needs.
- With `count`+1 hoppers and a chest in the bag it digs a row under the path: hoppers from under the manager to a chest just outside, one block below the field. Without them it plants only and says "No output row". The manager cannot be lifted by this command, so have the hoppers in the bag the first time.
- With a manager in the bag it is put down, else the end text says that it is missing. Power is up to the caller.
- The same command goes on where it stopped, for example with more saplings.
- Not done: the settings in the screen of the manager, fertilizer and water. Bonsais grow without them, but slower.

### Food

- A running job pauses for a meal at 14 hunger or less, standing on firm ground, then goes on. Without a job nothing is eaten by itself, so call `eat`.
- With the healing axe (`ExtraUtilities:defoliageAxe:0`) in the bag it holds that until full, 1 point in 2 seconds. Otherwise it eats what was eaten least often and fills best without waste.
- Never by itself: rotten flesh, poisonous potato, spider eye, raw chicken, pufferfish. The dishes and tofu for the healing axe and golden apples only at 6 hunger or less, or by name. This list is in `core/Meal.java`.
- `eat` also works while the bridge holds because of hunger or low health.
- `menu` lists up to 16 dishes that the bag and an optional chest (x, y, z) allow, new ones first, with `hunger`, `eaten`, `uses` and `tools`.
- `cook`: count, optional `item` and chest. Takes what is missing from the chest, crafts at a workbench in reach, and uses plain furnaces in reach with coal or charcoal from the bag. Answer: `dish`, `count`, `waiting`. With `waiting` true a furnace is at work. Send the same command again with `item` set to `dish` until it is false.
- Only crafting grids and plain furnaces. Food from GregTech machines is not planned.

### What may go

`trash` takes cobblestone, stone, dirt, gravel, sand, sandstone, netherrack, soul sand, end stone, natural marble, basalt and granite with their cobble, dusts of these rocks, snowballs, wheat seeds, rotten flesh, poisonous potatoes and spider eyes. Never an item with NBT. The person who starts the game can add exact names with `-Dautoplayer.trash=mod:name:damage,...`. A script cannot. `discard` keeps its shorter list.

`unbuild` takes chests, furnaces, workbenches, hoppers, ladders, torches, bricks, GregTech casings, and GregTech machines that belong to the bot.

### GregTech facts behind this

Read at tag 5.09.54.279:

- [BaseMetaTileEntity](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/metatileentity/BaseMetaTileEntity.java): a **sneaking** click puts on a cover, and with a crowbar takes it off. A plain wrench click turns the front, a sneaking one turns the screen of a basic machine.
- `MTEHatchMaintenance`: its flags are repairs that wait for the controller. What is broken is only known by the controller, so the bridge looks for the one that lists this hatch. A right click with duct tape repairs everything.
- `BlockMachines`: breaking a machine while sneaking drops its covers. `unbuild` does not sneak, so they stay on it.
- `gt.blockstones` and `gt.blockgranites`: damage 0, 1, 8, 9 are natural stone and cobble, the rest are bricks and other worked stone.

Read on master only, may differ in the pack: crop sticks of [CropsNH](https://github.com/GTNewHorizons/CropsNH) give their crop to an empty hand and keep the plant. A grave of [OpenBlocks](https://github.com/GTNewHorizons/OpenBlocks) opens to its owner and needs a shovel. A tank of [Railcraft](https://github.com/GTNewHorizons/Railcraft) takes and gives liquid by a right click on any wall.

Other differences for the scripts:

- Names are `mod:name:damage`, for example `gregtech:gt.metaitem.01:11308`. Without a number, 0 is meant. Things that wear out always have 0 and a field `left`.
- Placed GregTech machines are named by their machine number: `gregtech:gt.blockmachines:<number>`.
- Recipes have no names in 1.7.10. IDs are a hash of the content: `craft:…` and `recipe:…`. They change when the recipe changes, so never write them into pack data.
- Damage 32767 in a recipe means any damage. `planner.py` and `chain.py` do not know that yet.
- `/api/recipes` has a table `names` with the display name and ore dictionary names of each item. Chance 0 means needed but not used up. `heat`, `fuel` and `special` come from GregTech.
- Fluids are `fluid:<name>`.
- Items in `state` have `nbt` and `material` too, see the next part. Tinkers' tools have `tool` (kind, left, most, free modifiers, level, lapis and so on), what one can eat has `food`, and `foes` lists hostile creatures near.
- A bot that is attacked defends itself before it goes on with its work, also at low health.
- `ae_pattern` takes a wish `-name`: that side product is left out of the pattern.
- `dimension` is a number as text: `0`, `-1`, `1`.
- Default port 8787, change it with `-Dautoplayer.port`. There is no dashboard page, only the interface.

## Armor, space and magic

Core rules are tested on models, nothing has run in the game. Fields on top of `action` and `session`, optional ones in brackets.

| Action | Fields | What it does |
|---|---|---|
| `vitals` | [`x` `y` `z`] | All numbers at once: health, food, effects, `wears` (with `aug:jetpack`), charge in %, `space.units` (air of both tanks) and `space.air` in seconds, heat, `blood.lp`, warp, vis of each wand. With a place: essentia in a jar, blood in an altar |
| `wear`, `doff` | `item` | Armor and Galacticraft gear on or off. A taken slot is refused, so `doff` first. Baubles go on with `use` |
| `augment` | `name` [`kind` press, on, off] | The keys of Mechanical Armor. A wrong name gives the list |
| `charge` | `x` `y` `z` `item` [`kind` bag, wear] | Puts it into the charger and answers `waiting`. Call again until it comes back, like `cook` |
| `modify`, `strip` | `x` `y` `z` `item` `parts` | Parts into or out of Mechanical Armor on the Modification Table. Any order. The armor must be in the bag |
| `tinker` | `x` `y` `z` `item` `parts` | Tinkers' tool station (3 things), tool forge (4) or part builder (pattern, then material). Repairs, changes a part, adds a modifier or builds a new tool, whatever the things make. The order of parts is tried. What is left comes back |
| `fight` | `count` [`item` `creature` `ticks` `kind` chase, stay] | Fights with real clicks, bow or crossbow. Without `creature` it leaves alone what has over 60 health, pigmen and endermen. Goes back at 50% health, 40% for a named one. Answers `down`, `lost`, `health`, `near` |
| `use` | `item` [`x` `y` `z` `side`, or `creature`] [`count` `ticks` `kind` plain, sneak] | Real right clicks. `ticks` holds the button. A knife or orb stops at 10 health. Never on players |
| `pedestal` | `x` `y` `z` [`item`] | One item onto a pedestal or blood altar, without `item` off it |
| `toss` | `x` `y` `z` `item` [`count`] | Throws items onto a block 1 to 3 away, for rituals and crucibles |
| `pattern` | `x` `y` `z` `blocks` | Up to 256 blocks `["id",dx,dy,dz]`, at most 32 away. Never digs. Climbs on a post for high places and removes it. Ends with a note, not a receipt |
| `compare` | same | What is right, missing and wrong |
| `launch` | `x` `y` `z` [`item`] [`planet`] | Without `planet`: puts the rocket up and reports fuel, planets, missing gear. With it: checks 95 % fuel, open sky and gear, gets in, starts, chooses |
| `land` | none | Brakes, gets out, empties the lander. Starts by itself in every falling lander |
| `unload` | none | Empties a lander within 6 blocks |
| `refuel` | `x` `y` `z` [`item`] | Fuel container into the loader, then fuel, power and rocket |
| `board` | none | Into a free rocket within 6 blocks, where no air is used. A lander takes nobody back in |
| `dark` | `kind` state, on, off | Stops drawing the world. Start with it by `-Dautoplayer.dark=true`, or `bare` for grey pictures |

- `vitals`, `board`, `wear` and `doff` also work with low health, fire or poison.
- `launch` ends the session, because the world changes. Wait for the new session and there for the receipt of `land`. In between the reason is `In flight`.
- A wrong planet leaves the screen open. Call `launch` again with another one. Space stations cannot be chosen.
- `land` does not steer sideways. It can come down in water or lava.
- For the kit of `survival.py`: `air` is the sum of `space.units`, `lp` is `blood.lp`, `armor_charge_percent` is `charge`, `free_slots` is `free`, `warp` is the sum of `warp`, `sticky` and `temporary`.

**Closing and joining.** The mod reads `stop.request` in the game folder once a second: a dedicated server always, a client only with `-Dautoplayer.port`. Then it saves and quits. If the first login fails, such a client tries `127.0.0.1` on `-Dautoplayer.server` (25568 when missing) again, five times at most.

## Census

`census` counts what stands around a place, for the loop `packs/gtnh/run.py`. Fields: [`x` `y` `z`], without them around the bot, and [`range`] blocks to each side, 16 to 160, usually 96. By hand: `client.py census --at X Y Z --range 160`.

It is no job and gives no receipt. It has its own mailbox, runs beside a worker's command, and works at low health too. The answer is one JSON, packed with gzip, at `/api/census`: `{"time","ok","data"}`, or 503 before the first one. `time` is when the server took it. `client.py` waits for the right one. No pages, because the answer goes over this PC only.

It loads no chunk and takes at most about 2 ms of a server tick, one block entity at a time. Only copying the list of an AE2 network is done in one go.

`dark` lists the chunks `[x,z]` that are not loaded, or where a multiblock has not checked its walls yet: nothing is known there. `chunks` has one row for each other chunk with something in it. A chunk in neither list is loaded and empty. `failed` names kinds of blocks that could not be read, `cut` says that a list was too long.

| Field of a chunk | Meaning |
|---|---|
| `at` | `[x,z]` of the chunk |
| `blocks` | GregTech blocks by ID, without cables and pipes. Multiblocks only when they are formed |
| `machines` | One row each: `id` `kind` `at` `formed` `on` `busy` `makes`, `volts` or `hatches` (volts of each), `coil` (its heat), `runs` (multiblocks only), `low` (no power), `burns`, `empty` (a rig that is done) |
| `power` | `plants`: generators. In EU/t `full`: rated power of those that work or rest with a full buffer, `made`: what flows now, `drawn`: into machines and energy hatches |
| `stored` | EU in battery buffers, and their room |
| `tanks` | Litres and room by fluid, in GregTech tanks and generators |
| `reactors` | IC2 reactors with `heat` |
| `stock`, `slots` | Goods by their name in the game, and free and all slots: chests, iron chests, Storage Drawers, super chests, tanks |
| `network` | The largest AE2 network with a store, in one chunk only: `id` `nodes` `powered`, `stores` (chunks with its drives and storage buses in this world), `stock`, `slots` (kinds of items, by the scarcer of bytes and types). Without power no `stock` |
| `seeds` | Crops of CropsNH in chests or the network |

Never in it, because nobody can know: water and steam made, runs of single machines, goods a machine waits for, waiting crafting jobs, and the ore left under a rig (a rig only knows its layer or chunk).

### The whole base

The planned base is 832 blocks long and never loaded as a whole. `Clients` in `run.py` puts it together:

- Home is a block of the first corridor chunk, as for `base.py labels --at`. The plan lies east of it.
- Once a minute three counts of 21 by 21 chunks cover the plan and four chunks around home. The nearest bot counts. Any bot in the overworld can, wherever it stands, because the server answers.
- The last look at each chunk is kept with its time. So counts may overlap and nothing is there twice.
- A chunk that is not loaded stands still. Its last look stays true as long as a bot asks at least every ten minutes. After a longer gap it is too old.
- A field needs the chunks where `base.json` plans such things, the land around home, and all chunks where such a thing was seen. If one was never seen or is too old, the field is missing. It is never too low.
- A lower game time means that a backup was loaded. Then all looks are forgotten.

| Field | Needs |
|---|---|
| `blocks`, `power` | the whole plan |
| `machines` | for each kind only its own halls. Kinds with an open hall are left out |
| `lines` | the same, and all machines of that kind loaded. A machine in the dark does not work |
| `power made`, `power stored` | halls with generators, or with buffers |
| `fuel` | halls with generators and tanks, and all tanks of that fuel loaded |
| `stock`, `storage` | with AE2: the storage hall, and all drives seen. Without: also the land around home. Chests elsewhere are buffers of machines and do not count |
| `seeds`, `rigs`, `reactor alarm` 1 | nothing: what was seen is there |

`unseen` is a list of `[x,z]` where somebody has to stand once. One walk along the corridor empties it, and from then on all fields are known, also when only the middle is loaded. After a new start of `run.py`, or ten minutes without a bot, it takes another walk.

Before that walk the storage hall alone gives stock from AE2, and each hall its own machines.

## Recipe export

`/api/recipes` is `{"recipes":[...],"skipped":N,"names":{...}}`, packed with gzip. New optional fields. A missing one means the default.

| Where | Field | Meaning | When missing |
|---|---|---|---|
| ingredient or product | `nbt` | Mark such as `{0123456789}`: ten hex digits in braces, a hash of the NBT with sorted keys. Belongs to all `items` of the part. | product: no NBT. Ingredient: any NBT will do |
| ingredient | `nbts` | List of marks in the order of `items`, when they differ. `""` is an item without NBT. An item can then stand in `items` more than once. | |
| `names` entry | `material` | GregTech's name for the head of a tool, for example `Diamond` | no GregTech tool, or not known |
| `names` entry | `max` | Largest stack | 64 |
| `names` entry | `keeps` | What stays after a craft, as a key of `names`. The own key means a tool that only wears. | used up |
| `names` entry | `uses` | Crafts that a new tool lasts | not known |

- The key in `names` is the item, and the item with its mark when it has one: `gregtech:gt.metatool.01:16{0123456789}`. The plain item is always there too, without `material`.
- Wear, charge and the chosen mode of a tool are not in the mark. A used wrench keeps the mark of a new one.
- Crafting grids and furnaces of the game do not look at NBT, so their ingredients never have a mark. Some recipes of mods do look. The export cannot see that.
- **To do in `recipes.py`:** an ingredient without a mark has to accept the item with any mark. Today it takes them for two things. In a small made-up export the plan then listed a wrench as `unknown` that it could craft.
- To refuse diamond tools: leave out things with `material` `Diamond`. Tinkers' Construct keeps its material as a number, so there only the mark differs.
- `craft` refuses a result whose tool material is not the one of the recipe.
- IDs of recipes with NBT in the product are new, because the ID is a hash of the content.

The format is tested in the core. Reading NBT from the game is only type-checked. The names `GT.ToolStats`, `PrimaryMaterial`, `MaxDamage` and `getContainerItem` were read in [MetaGeneratedTool](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/items/MetaGeneratedTool.java). The real size of the export is unknown.

## What was tested

- 85 tests, all pass. The 6 newest are for the census (`CensusTests`), and `packs/gtnh/tests/test_census.py` has 22 for what `run.py` makes of it. The 13 before them are for armor, space, magic, patterns and the stop file (`TravelTests`). The 15 before them: quests, picks, handing in, full bag, loot bag names, new commands, bonsai field with output, going on with a field, refusals, choice of food, eating, healing axe, meal during a job, dishes over several steps, menu.
- 11 new rules were taken out one at a time. Tests noticed 10. The last one, against circles in recipes, is doubled by a limit on the depth.
- Before that: 51 tests. The oldest 28 are among them, with one change: `dive` exists now, so the test for a missing command asks for `anchor`.
- New: floors on raised, broken and wooded ground, 30 random areas, a hall of 64 by 20, roofs with the way up and down, strips over water, tree farm, crops, grave dives, clay, lava, portal ground, lists, bag order, maintenance, NBT marks.
- 13 rules were taken out on purpose, one at a time, among them placing speed, sight, sneaking at edges, air, lava beside clay, trampling and log houses. A test failed for each one. Four of them went unnoticed at first and got a sharper test. The lava check in `Scoop` can be taken out unnoticed, because `Pick` checks the same again.

Older results, from before these commands:


- 28 tests: protocol, access rules, walking, ladders, swimming, lava, gravel, falls, unloaded ground, shafts, both tunnels, vein patterns, whole bridge over HTTP.
- 100 random underground trips: all arrived, no damage. Longest tick 13 ms. This ran just before a last small change to the breath limit.
- 40 random veins with a goal of 64 ores: 38 full, two ended at 62 and 63 because the vein was used up.
- With a safety rule taken out on purpose (flooding, long falls, distance to lava, Host check), one or two tests failed each time.

Known limits: planning a large vein can take about 50 ms in one tick, seen as a short hitch. A path search stops after 40,000 nodes or 1.5 s and then goes a part of the way.

Run again, from `mods/forge-1.7.10`, with an output folder outside the repo:

```
javac -encoding UTF-8 -d <out> src/main/java/dev/autoplayer/core/*.java src/test/java/dev/autoplayer/core/*.java
java -Xmx128m -cp <out> dev.autoplayer.core.Tests
```

## Type check

`forge` was compiled with `javac --release 8` against a class path made only from files on this PC: the 1.7.10 client with the binary patches and access rules of Forge 1614, names from the MCP files in the Gradle cache, and the mod jars of the installed pack. No build, no download, no start. It covers names, parameters and types, not behaviour. The MCP names came with Forge 1614 and may differ a little from `stable 12`.

- One wrong name was found and fixed: `OptionalBoolean` is in `gregtech.api.util`.
- `WorldSettings.GameType` in `Host` cannot be checked this way, because that jar has lost which classes are nested. Forge's own setup brings it back, so it should compile.

**Read in the jars**, so more than a name: hoppers lead into the block they are put against. Sneaking with crop sticks makes a cross. Loot bags throw their content at the feet. A check of a quest takes items when the task has `consume`. The packets of the quest book.

**Guesses about behaviour**, to watch in the test world: `sendUseItem` and the held use key in a window without focus (`GameBody.eat`), the ten ticks between two clicks on crop sticks, the answer time of the quest book (60 ticks), the time of the first `cook` (it reads all recipes once and may stop the server for a second), and whether the client always knows what was eaten.

## Build

The mod compiles and packs. Libraries that GregTech touches (Forestry, Railcraft, IC2 and others) are read from the installed pack: `-PpackMods=<its mods folder>`, never written. It runs with Gradle 9.7.1 on JDK 25 and needs about 3 GB of free memory. On Windows the first setup can stop with AccessDenied when a new folder is still held, then just repeat it. Nothing has run in the game.

### Build files

They are in `mods/forge-1.7.10`, after [ExampleMod1.7.10](https://github.com/GTNewHorizons/ExampleMod1.7.10). Only the Gradle wrapper (9.7.1) is missing, because it is a download. The six mod files were looked up on the GTNH Maven and all exist, 73 MB together. The contents:

`gradle.properties`
```
modName = Auto Player
modId = autoplayer
modGroup = dev.autoplayer
minecraftVersion = 1.7.10
forgeVersion = 10.13.4.1614
channel = stable
mappingsVersion = 12
enableModernJavaSyntax = false
generateGradleTokenClass =
usesMixins = false
```

`dependencies.gradle`, versions from the [manifest of pack 2.9.3](https://raw.githubusercontent.com/GTNewHorizons/DreamAssemblerXXL/master/releases/manifests/2.9.3.json):
```
dependencies {
    compileOnly("com.github.GTNewHorizons:GT5-Unofficial:5.09.54.279:dev") { transitive = false }
    compileOnly("com.github.GTNewHorizons:BetterQuesting:3.8.96-GTNH:dev") { transitive = false }
    compileOnly("com.github.GTNewHorizons:AppleCore:3.3.13:dev") { transitive = false }
    compileOnly("com.github.GTNewHorizons:SpiceOfLife:2.2.13-carrot:dev") { transitive = false }
    compileOnly("com.github.GTNewHorizons:Applied-Energistics-2-Unofficial:rv3-beta-1104-GTNH:dev") { transitive = false }
    compileOnly("com.github.GTNewHorizons:AE2FluidCraft-Rework:1.6.3-gtnh:dev") { transitive = false }
}
```
GregTech classes use types of other libraries (StructureLib, ModularUI and more). If the compiler misses them, drop `transitive = false`. The tests have an own `main`, so Gradle's test task will not find them. The build downloads a lot and needs far more memory than the 1.3 GB that were free here.

## First start checklist

Found by reading the built jar, before any start.

**Fixed:**

- Four calls existed only on a client. A dedicated server would have refused every command: `isSurvivalOrAdventure`, the text cleaner in `Names`, `NBTTagList.removeTag`, `getDistanceFrom`. Now all 214 Minecraft calls of the server part and all 399 calls into mods were looked up in the real jars.
- Backhand gives the bag a 37th slot. It counted as free room and moved the armor numbers in `state`. Armor is 36 to 39 again, the other hand is 40.
- One error in one tick stopped the bridge for good. Now it stops the work, logs once and gives up only after 100 bad ticks in a row.
- A missing Forestry would have broken all workshop commands.
- `kind` and `depth` never reached the server.

**No danger found:** the mod has no mixins and no Java beyond 8. Network threads only fill queues. The build leaves no development names in the jar.

**Look at these on the first start:**

1. The same jar in server and clients. The message format changed today.
2. Each client needs its own `-Dautoplayer.port`. The log says `Auto Player bridge ready at`. A taken port gives an error and no bridge.
3. Server: `server-ip=127.0.0.1` and `-Dautoplayer.bot=<name>,<name>`, or it stops on purpose, or no hello comes and the client stays on `waiting`.
4. `config/angelica-options.json` has `unfocused_fps_limit` 10. The game then does two ticks in one go in the background. Set 30 in the copies of the bots.
5. Dig one block with the window in the background. If it never breaks, the attack key is the reason, see below.
   Then `client.py census` at the base: compare `blocks`, `power`, `stock`, `network` and `coil` of a chunk with what stands there, and look for `failed`. Nothing of it has run in the game yet.
6. Log: no `NoSuchMethodError`, `NoClassDefFoundError` or `does not match` after `vitals`, `claim`, `inspect` and `wear`.
7. `vitals` against the screen, then `wear` and `doff` of one piece, `use` of a thaumometer, `pattern` of three blocks.
8. Put `stop.request` into a client's folder, then the server's. Both must leave a clean save.
9. First rocket: only with a backup. Watch the start key, the screen of the planets, the speed of the lander (never above 2) and the unloading.

Then the basics:

1. Compare the versions of GT5-Unofficial and BetterQuesting in the `mods` folder with `dependencies.gradle`.
2. Build with the bots stopped.
3. Copy the jar into `mods`. Start a **new test world**, never the real one.
4. `client.py --port <port> state`: compare position, bag, `nearby` and `dimension` with the screen.
5. `scout` and `walk` on grass, then over a hill, a ladder and a pond. Watch if the keys let go after `stop` and after F8.
6. `dig` one block with the window in the background. If the block never breaks, the attack key is the reason, see below.
7. `shaft` and `mine` on a vein with a spare tool. Then `craft` a chest, then `insert` and `extract` with it.
8. Save the recipes and count them. The log says how many were skipped. Look at one blast furnace recipe, one with a circuit and one with a chance.
9. Try `inspect`, `circuit`, `connect` and `output_items` on one LV machine before a script does it.
10. Dedicated server: `server-ip=127.0.0.1` and `-Dautoplayer.bot=<name>[,<name>]`. Without the address the server stops on purpose.

## Names to check

**Read in the source of the pack version** (GT5-Unofficial [5.09.54.279](https://github.com/GTNewHorizons/GT5-Unofficial/tree/5.09.54.279), BetterQuesting [3.8.96-GTNH](https://github.com/GTNewHorizons/BetterQuesting/tree/3.8.96-GTNH)), low risk:
`OreManager.isOre/getOreInfo`, `OreInfo`, `RecipeMap.ALL_RECIPE_MAPS/getAllRecipes/getAmperage/unlocalizedName`, fields of `GTRecipe` and `GTRecipe_WithAlt`, `GTRecipeConstants`, tool lists in `GregTechAPI`, `GTUtility.isStackInList`, `ItemList.Circuit_Integrated.getWithDamage` (amount 0 gives the ghost circuit), `MTEBasicMachine` slots and output fields, `MTEMultiBlockBase` repair fields, `MetaPipeEntity.isConnectedAtSide`, `MTECable`, `IMachineProgress`, `IConfigurationCircuitSupport`, `IQuest`, `NativeProps.NAME`, `NetQuestAction.requestClaim/requestDetect`.

**Read on master only**, may differ: `IGregTechTileEntity.getMetaTileID/getMetaTileEntity`, `getFrontFacing`, `getStoredEU/getEUCapacity/getInputVoltage/getOutputVoltage/getStoredSteam`, `IMetaTileEntity.getLocalName`, `MTEMultiBlockBase.mEfficiency`.

**From memory**. The names passed the type check, what they do is still to be seen:

| Where | What |
|---|---|
| `GameBody.dig` | Vanilla stops breaking when the window has no focus. The code sets `inGameHasFocus` and holds the attack key. lwjgl3ify may behave in another way. |
| `GameBody` | `boundingBox.minY` as feet of the own player, `onPlayerRightClick` and its side numbers, `windowClick` mode 2, `func_150998_b`, `getDigSpeed` |
| `GameBody.broad` | Class names of 3 by 3 tools in Tinkers' Construct: `Hammer`, `Excavator`, `LumberAxe`. GregTech tools are not covered. |
| `GameWorld` | `EmptyChunk` for ground that is not loaded, `addCollisionBoxesToList`, ladder metadata 2 to 5, `getBlockFromName`, block names in `NATURAL` |
| `Wire` | `newSimpleChannel`, handlers run on a network thread |
| `Host` | `getServerHostname`, `playerNetServerHandler.netManager.getSocketAddress`, `getPublic`, `isSurvivalOrAdventure` |
| `Workshop` | `activateBlockOrUseItem`, `tryUseItem`, `ContainerWorkbench` made without opening it, `onPickupFromSlot`, `OreDictionary.itemMatches` |
| `Recipes` | Private `width` and `height` of `ShapedOreRecipe`, `recipeItems` |
| `Machines` | A cable is told from a pipe by `Cable` in the class name. A click on the middle of a side must mean that side. |
| `GameWorld` | `canBlockSeeTheSky`, `canSustainPlant`, `Block.getItem` for seeds, `OpenBlocks:grave`, class name `TileEntityCropSticks` with `hasCrop` and `isMature` |
| `GameBody.use` | A right click with an empty hand |
| `Pails` | `tryUseItem` empties and fills buckets where the player looks, lava beside water turns into obsidian at once, `calculateIntercept` |
| `Fitter` | `tryHarvestBlock`, `getOwnerUuid`, `CoverRegistry.isCover`, `mMaintenanceHatches`, `loadedTileEntityList`, `ExtraUtilities:trashcan` |
| `Names` | `func_150296_c`, `func_150292_c`, `func_150302_c`, `removeTag` of a list |
| `Quests` | `QuestingAPI.getQuestingUUID` on the client |
| `Survey` | `getBlockByExtId`, `getExtBlockMetadata`, `getYLocation` |

Pack 2.8 was not looked at. Ore blocks and recipe classes are the most likely places to differ.

## Bots that cannot die

`-Dautoplayer.undying=true` on the server (off by default). Only for bots, never for people. `core/Mortal.java` is tested, `forge/Undying.java` is only type-checked.

- The bot takes every hit and sees its real health, so it still needs armour, food and weapons, and still retreats. Only the last blow is caught.
- Each one goes to `autoplayer/deaths.jsonl` with cause, attacker, place, food, armour, item in hand and light. Then five seconds of rest, so a lava lake does not count twenty a second.
- From the third within a minute, or in the void, the bot moves to its last quiet place.
- `python deaths.py read FILE` takes it in. Deaths within ten minutes of each other are one case.
- A model that leads cannot hand out work while a case has no lesson. A new case near an old one with the same cause says that the lesson did not help.

## Rules that stay

- Listens on 127.0.0.1 only. A foreign Host or Origin, or a wrong token, is refused.
- Typed commands with fixed fields. No chat, no console commands, no code, no file names.
- Works only in a closed single-player world or on a server on this PC. The server checks again: named bot, sender on this PC, survival mode, 15 s limit.
- No cheats: real items, real tools with wear, reach and line of sight, normal digging speed. Nothing is made from nothing.
- `unbuild` breaks its block at once, with the right tool in the hand and its wear, like the 1.20.1 bridge. A player would need a moment longer. `maintain` calls what the hatch's screen calls, without opening it.
- Two more shortcuts: `output_items` switches the automatic output like the button in the machine's screen, without opening it. `connect` and `output_*` name the side directly, also when a neighbour hides that face. A player does the same with the grid on another face.
- Only natural ground, leaves and ores are broken on the way. Blocks with content are never broken, except ores. Logs only go with `mine`, `harvest` and `platform`, `harvest` also digs crops, `dive` a grave, `unbuild` its listed parts.
- Only plain rock and the short list above can be thrown away.
- Stops at 6 health or less, when burning, starving, poisoned, or with a menu open. F8 stops at once.
