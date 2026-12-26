# Starting our own GTNH test setup

`nhworld.py` makes a server and two Prism copies from the installed GTNH 2.9.3. **Neither the server nor a client has been started yet.** What is unproven stands at the end.

## Commands

| Command | What it does |
|---|---|
| `python nhworld.py prepare` | Makes `runtime/nh-server` and the Prism instances "GTNH Bot" and "GTNH Worker". Add `server`, `bot` or `worker` for one of them. Safe to repeat |
| `python nhworld.py server` | Runs the server in this window until `stop`. `--memory 6144` for more than 4 GB |
| `python nhworld.py watch server` | Waits for "Done", or tells why not. Exit code 0 ready, 1 failed, 2 too slow |
| `python nhworld.py client bot` | Opens the game of the bot and joins. Then `watch bot` waits for its bridge |
| `python nhworld.py backup NAME` | Named backup before a risky step. It stays until somebody removes it |
| `python nhworld.py state` | Processes, ports, memory, crash reports |
| `python nhworld.py stop` | Worker, bot, server, in this order. Saves and quits, never forced |

`--dry-run` shows what would happen, and for a start also what speaks against it.

| | Port | Name | Memory |
|---|---|---|---|
| Server | 25568 | world "GTNH Test" | 4096 MB |
| Bot | bridge 8791 | AutoPlayer | 3072 MB |
| Worker | bridge 8792 | AutoWorker1 | 3072 MB |

## First start

1. The user reads https://aka.ms/MinecraftEULA and writes `eula=true` in `runtime/nh-server/eula.txt`. The script never writes this file and starts nothing without it.
2. Close the community pack first. The script wants the heap plus 3 GB free, so 7 GB for the server, and 4.5 GB for each client.
3. `server`, `watch server`, `client bot`, `watch bot`.
4. Leave the window of `server` open. It is what passes `stop` on to the game. Closing it with the X does not save.

## What the server is made of

Everything was on this PC, nothing was downloaded.

| File | From |
|---|---|
| `minecraft_server.1.7.10.jar` | Gradle cache of the 1.7.10 mod. SHA-1 952438ac4e01b4d115c5fc38f891710c4941df29 is checked |
| `forge-1.7.10-10.13.4.1614-1.7.10-universal.jar` | Prism libraries |
| `lwjgl3ify-3.1.0-forgePatches.jar` | Installed instance. Its start class is a server start, and its manifest names the two jars above and 14 libraries |
| `libraries/` | Prism libraries, all 14 |
| Java arguments | Installed instance, `patches/me.eigenraven.lwjgl3ify.forgepatches.json` |

Java is `C:/Program Files/Java/jdk-25.0.4`, the same as in the installed instance. If a piece is missing on another PC, `prepare` names the file and its official address and stops.

**Mods.** 26 client mods are left out. They have the side CLIENT in the [official list for 2.9.3](https://github.com/GTNewHorizons/DreamAssemblerXXL/blob/master/releases/manifests/2.9.3.json). No mod that stays names one of them as required (`required-after`, read in the jars). `config/txloader` and the alarm sounds are left out too, as in the official server.
The official server has a JourneyMap server mod. It is not on this PC and not needed.

## Settings

- Only 127.0.0.1, offline names, whitelist with the two bots, no operators, no remote console. A start is refused when one of the first settings was changed.
- Seed `-645315928233852309`, world type `RWG2_CONTINENTS`. The veins of `docs/gtnh.md` need the determinism mod, which is not installed, so they may lie elsewhere.
- Pollution off on server and clients. Backups every 2 h, the last 5, only while somebody is online.
- Difficulty normal, as in the installed instance. View distance 8.
- `-Dautoplayer.undying=true`: bots cannot die, and every death is logged.
- If Forge asks about missing blocks after a change of mods, the start stops. Do not answer with `-Dfml.queryResult=confirm` before a backup, it removes those blocks for good.

## The copies

- Left out: saves, screenshots, logs, crash reports, backups, JourneyMap, server lists, node lists, command history.
- CraftPresence and UniLib are left out for the bots. They would show the bots on Discord. The list of public servers is off.
- Mod jars, resource packs and libraries are stored once in `runtime/nh-store` and shared by our copies as hard links. **Nothing is linked to the installed game**, since a write through such a link would change it.
- Every write is checked against our own folders. Accounts and tokens are not read.
- `packs/gtnh/light.json` is used when it is there, and again when it has changed: `{"options":{"renderDistance":4},"configs":[{"file":"config/x.cfg","key":"name","value":false}],"leave_out":["start of a jar name"],"jvm":["-Dx=y"]}`. All parts may be missing. In a `.json` file the key is its way, like `reducer.enabled`. What is in it and why: `docs/gtnh-light-client.md`.
- To start over, close everything and move the folder away. A folder without `.nhworld.json` is never touched.

## Unproven

- That this server starts at all, how long it takes and how much memory it needs. The wiki wants at least 6 GB ([Server Setup](https://wiki.gtnewhorizons.com/wiki/Server_Setup)), so 4 GB is only for a first look.
- That FalsePatternLib has all its libraries for a server. It fetches missing ones from the internet by itself.
- That all mods accept a space in the path ("Warpcraft GT", "GTNH Bot"). The installed instance has none.
- `stop` in the real game. It writes `stop.request` into the game folder, and the mod reads that on clients and on the server. An old jar does not.
- How a backup zip is laid out.
