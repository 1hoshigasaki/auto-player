# GTNH client that draws nothing

Written for GTNH 2.9.3. **It has never run in the game.** The code is `forge/Dark.java`, the settings are `packs/gtnh/light.json`, and `nhworld.py` writes them into the bot copies. Not needed on the server.

## How it works

Minecraft 1.7.10 has a switch, `skipRenderWorld`. With it the game loop still ticks 20 times a second, takes chunks and packets, and finds what the player looks at. It skips the world, entities, the HUD and all render events. Angelica builds chunk meshes only while the world is drawn, so none are built. Read in the code of Forge 1614 and Angelica 2.2.53.

- The loop runs 30 times a second. At 10 two ticks come in one go. That is why `unfocused_fps_limit` goes from 10 to 30. Angelica takes the lower cap of the two when its FPS reducer is on (it is off in the pack).
- A plain page with name, place, health, heap and task is drawn 5 times a second. An open screen is drawn on it, so a person can still use it.
- Sound is 0, so no sound file is loaded. Particles are thrown away.
- The item list and search texts of NEI are emptied after they are loaded. Recipes stay. NEI itself must stay: GregTech, Galacticraft, ModularUI and others need it.
- Opening a screen turns the drawing on for one tick at most, then it is off again.

| Switch | Does |
|---|---|
| command `dark`, kind `off` / `on` / `state` | Draws again, stops drawing, shows the memory |
| `-Dautoplayer.dark=true` | Off from the first world on. In `light.json` |
| `-Dautoplayer.dark=bare` | The same, and one grey 16x16 picture for all block and item pictures. Later step. Needs a restart to undo |

## What takes the memory, and what we do

| User | Size | Now |
|---|---|---|
| JourneyMap copies the block atlas into the heap | 256 MB heap, 256 MB more while copying (atlas size is from the log, the copy from its code) | Mod left out |
| Block atlas, 8192x8192 | 256 MB, 341 MB with 4 mip levels. On the graphics card, and the driver may keep a copy in RAM | Mip levels 0. `bare` should shrink it to about 2048x4096, 32 MB |
| Frames of animated pictures | 94 MB of heap, 125 MB with mip levels (counted in the jars) | Mip levels 0. `bare` drops them |
| Chunk meshes and their build threads | Not measured | None built, 1 thread |
| NEI item list and search texts | Not measured | Emptied |
| Java threads for 24 cores | 23 collector and 15 compiler threads, 6 and 3 with the new option (asked Java 25 on this PC) | `ActiveProcessorCount=6` |
| Heap that Java keeps although it is empty | Up to the maximum | Given back every 5 minutes |
| Classes of all mods | 105,452 in the jars, how many get loaded is unknown | Stays |

Compact object headers make every object a little smaller. One benchmark used 22% less heap ([JEP 519](https://openjdk.org/jeps/519)), for GTNH it is unknown. They need Java 25, which the instance has.

**View distance** hardly matters on the client: the 1.7.10 server ignores what the client asks for. `view-distance` in `server.properties` (now 8) decides how many chunks each bot holds. Going to 6 means 169 in place of 289 chunks per bot. Decision: leave it at 8 until measured, since scans need loaded chunks.

## Mods left out

All have the side CLIENT in the [official list](https://github.com/GTNewHorizons/DreamAssemblerXXL/blob/master/releases/manifests/2.9.3.json), so the server does not want them.

| Jar | Why it can go |
|---|---|
| journeymap | Navigator, ShareWhereIAm and Hodgepodge check first whether it is there |
| craftpresence, unilib | Left out by `nhworld.py`. Only CraftPresence needs UniLib |
| custommainmenu, gtnhcredits | The credits need the menu, so both go |
| betterloadingscreen, bettercrashes | Looks only. After a crash the game now closes, as we want |

Kept on purpose: `txloader` (it changes names of items), `lwjgl3ify` (Java 17+), `duradisplay`, `mousetweaks`, `tictooltips` (other mods name their classes), `angelica` (first try with it, leaving it out is the last step). ToroHealth, Schematica, OverloadedArmorBar and Sound Muffler could go too, but they win almost nothing.

## Memory per client

**All numbers for GTNH are estimates.** Nothing was measured. "Process" is what Windows has promised to the game.

| | Heap limit | Process | From |
|---|---|---|---|
| Community pack bot, 1.20.1, drawing | 2 GB | 4.7 GB, 2.9 GB of it in RAM | Measured |
| GTNH as installed | 3 GB | 5.5 to 7 GB | Estimate: heap, plus 2.5 to 4 GB beside it, as measured above and with a larger atlas |
| GTNH, this file | 3 GB | 4.5 to 5.5 GB | Estimate: no JourneyMap, meshes or mip levels, fewer threads, empty heap given back |
| Later: `bare` and 2 to 2.5 GB heap | 2 to 2.5 GB | 3.5 to 4.5 GB | Estimate, only if the heap in use allows it |

The installed game ran about 11 hours in 3 GB with its own world inside. A bot copy has no world inside, so 3 GB is safe to start with. Count on two bots next to the server at first, and add more after measuring.

## First start: measure

One change at a time. Same place, 10 minutes after joining, nothing else started.

1. In `light.json` set `jvm` to `[]`, `leave_out` to `[]`. Start the bot. Note `dark state`: `heap`, `heapHeld`, `classes`, `direct`, `process`. Note working set and private bytes in Windows: `Get-Process -Id <pid> | select WS,PM`.
2. `dark on`. The page must show, `painted` must rise by 5 a second, and the game time by 20 a second. Then test: walk, mine, open a chest and a machine, craft, change dimension, `dark off`, `dark on`.
3. Put `leave_out` back. The bot must still join. Then put `jvm` back.
4. Compare the lowest `heap` over an hour. It decides the heap: under 1800 MB take 2560, under 1400 MB take 2048 (`memory` in `nhworld.py`).
5. Try `bare`. Look for missing pictures in the log and for the atlas size.
6. Where the rest goes: add `-XX:NativeMemoryTracking=summary`, then `jcmd <pid> VM.native_memory summary`.

If the client does not start, set `jvm` to `["-Dautoplayer.dark=true"]` first, then `leave_out` to `[]`.

## Unproven

- Everything in the game. Read in code: the switch, Angelica, the lists of NEI. Tried outside the game: the grey pictures, all settings against the installed files, and that Java 25 takes the options.
- `bare` with mods that look into the pixels of pictures.
- That all mods of the pack start without the five jars. Their code was searched for uses, not run.
- Whether the graphics driver keeps the atlas in RAM.
- A client with no window at all: HeadlessMC lists 1.7.10. It is a download and was not tried. With Angelica it is doubtful.
