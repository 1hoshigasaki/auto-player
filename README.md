# Auto Player

Control Baritone from a local dashboard or Python while playing **GregTech Community Pack Modern** in a private single-player world. The Forge client streams live game state and runs one bounded navigation or mining job at a time.

![Field console after collecting an oak log in Survival](docs/console.png)

## Try it

1. Launch the installed instance in Prism. Open [the field console](http://127.0.0.1:8787/) on the same machine and enter a disposable single-player save. The bridge starts during Forge loading.
2. Watch the position, vitals, inventory, crosshair and activity feed. The grid shows recent movement, with north up. It contains no terrain or ore map.
3. Choose **Walk** and click the grid. Check Y against the height where the player's feet should be. Send a short walk to clear ground.
4. Near a tree, choose **Mine**, enter the block ID (for example `minecraft:oak_log`) and request one block. You can also aim at a block in game and choose **Use as mining target**. Baritone selects the path and target of that type. **Mining can break other blocks on the way.** Keep it away from valuable structures.
5. Check **Inventory** and **Activity** for the result. **Stop** on the dashboard or **F8** in Minecraft cancels Baritone, including manual Baritone tasks. Closing the browser leaves the job running.

If changing windows pauses the game, **F3 + P** in Minecraft toggles pause on lost focus. Change it back when finished if desired. A pause or an open game screen cancels an active bridge job. Resume the game and submit a new job.

## Build and install

Tested with Community Pack Modern 1.14.5, Minecraft 1.20.1, Forge 47.4.10, GTCEu 7.5.1, and [Baritone API Forge 1.10.5](https://github.com/cabaletta/baritone/releases/tag/v1.10.5). Use a JDK 17 and set `JAVA_HOME` to its installation folder. The first Gradle build needs network access.

From this repository in PowerShell, with Minecraft closed:

```powershell
.\gradlew.bat test jar
.\install.ps1 -WhatIf
.\install.ps1
```

The installer targets the standard Prism instance named `GregTech Community Pack Modern`. Pass `-Instance 'D:\Prism\instances\my-copy'` to choose another matching instance. Use `-UpdateBridge` after rebuilding to replace the same bridge filename. To install manually, copy these two files to the instance's `minecraft/mods` directory.

- `build/libs/auto-player-0.1.0.jar`
- `.deps/baritone-api-forge-1.10.5.jar`

Remove those two jars with the game closed to uninstall. Baritone can leave settings and world caches. The bridge adds no registered blocks, items or world generation. Actions taken by the player persist in the world.

If port 8787 is taken, set a free port using the instance JVM argument `-Dautoplayer.port=8788`. Update the browser URL and Python `--port` accordingly. Look for `Auto Player dashboard ready` in `logs/latest.log`.

## Scripting

The optional [Python client](client.py) uses the standard library with Python 3.10+. It connects to the same loopback API as the dashboard.

```powershell
python client.py state
python client.py watch
python client.py mine minecraft:oak_log 1
python client.py stop
```

Run `watch` separately or use Ctrl+C to stop watching. To walk, use `python client.py walk X Y Z` with integer coordinates. An acknowledgement means queued. Check fresh snapshots, player position and inventory to determine the outcome.

```python
from client import Bridge

bridge = Bridge()
s = bridge.state()
if s["status"] == "ready" and s["baritone"]["state"] == "Idle" and not s["baritone"]["active"]:
    bridge.submit("mine", session=s["session"], block="minecraft:oak_log", count=1)
```

- `GET /api/state` returns a JSON snapshot and the `X-Auto-Player` header. When connected to a private world, the snapshot includes the world session, dimension, position, yaw, vitals, game time, inventory slots, optional crosshair hit, Baritone status and recent events.
- `POST /api/command` takes `Content-Type: application/json` and the returned `X-Auto-Player` value. Send `{"action":"walk","session":"…","x":0,"y":64,"z":0}`, `{"action":"mine","session":"…","block":"minecraft:oak_log","count":1}` or `{"action":"stop"}`. Use the session from the observation that informed the decision. Commands carry no chat, console or arbitrary code.
- HTTP 202 queues a request for the client thread. The one-slot queue expires movement requests after two seconds. Stop preempts pending work. HTTP 409 means the queue is occupied. Game-side rejections appear in `events`. Never retry a timed-out command without inspecting state.
- The server only listens on `127.0.0.1`, checks Host and browser Origin and does not enable CORS. Other local programs can read the token and control the player. Keep this port private.

## Automatic progression

Use the **Auto Player Test** Survival world. With the game closed, install the current bridge with `.\update-bridge.ps1`. Then open the save, wait for the recipe index, close the in-game menu and run from this folder.

```powershell
python progress.py status --through circuit
python progress.py plan --through circuit
python progress.py run --through circuit
python progress.py run --through lv
python progress.py run
python progress.py plan gtceu:lv_machine_hull --count 4
python progress.py make gtceu:lv_machine_hull --count 4
python progress.py platform --size 16
python progress.py line titanium --rate 2
```

`make` does everything one item needs and then makes it. It says so when an item needs a machine that the bot cannot run yet. After a problem the runner starts again from the saved stage up to three times in a row. Change that with `--retries`. `--kilns` sets the number of ordinary furnaces (default 12).

The default target is HV. Each invocation resumes the same `runtime/progress.json` and has a 4,000-command budget. Rerun after checking a stop. `--wait` resumes pauses, low air and open menus within that budget. F8, dashboard Stop, a changed session, or a missing recipe or station ends the run. On the first run, `--home X Y Z` can select the standing spot beside an existing workbench and furnace. Keep a flat, open space near water for the boilers and the blast furnace.

| Target | What the runner attempts |
| --- | --- |
| `--through iron` | Establish the base and make an iron pickaxe. |
| `--through steel --steel 16` | Produce the requested steel stock and stop there. |
| `--through steam` | Commission the steam compressor, alloy smelter, extractor and macerator. |
| `--through circuit` | Build the extra boiler and steam machine pairs, make the molds and produce a basic electronic circuit. |
| `--through lv` | Continue to the LV hull and steam turbine, lay the stone platform, build the power house, bender, macerator and wiremill on it, then the electric blast furnace controller. |
| `--through mv`, `hv`, `ae2` | Try the later recipes. These require additional infrastructure and materials. Supply existing machine locations with `--layout`. |

After the iron pickaxe the runner makes an iron mining hammer and a spade, which replace pickaxes and shovels for good, claims finished quests with plain item rewards and sizes mining trips from the materials needed up to LV. With a hammer it digs straight 3 by 3 tunnels through ore veins instead of going from ore to ore. These need the bridge built from this source.

`platform` mines stone and lays a flat, lit floor just above the ground near the base. The route does this by itself after the steam turbine. Until then the base stays on the ground, and rock that comes along while mining ore goes in the trash. The trash destroys only listed rock, dust and junk, and only where the server has the `/trashcan` command.

`line` works out a production line without building it. It prints the machines, power and materials for a rate, and what the bot is still missing. It knows `aluminium`, `titanium` and `polybenzimidazole`. Add a line to `LINES` in [lines.py](lines.py) as a list of recipe IDs, last step first.

While a machine runs, the runner smelts or fetches materials for later stages and comes back to collect. For deep ore it digs a one block shaft with ladders and reuses it. It remembers roughly where it saw each ore. A readable copy is in `runtime/server-progress-notebook.md` or `runtime/progress-notebook.md` after a run ends.

Each `run` records its actions in `runtime/runs`. The log holds game actions and items, no keys or chat.

```powershell
python runlog.py             # where the time went, by activity, stage and ore
python runlog.py timeline    # every action, failure and long wait in order
python runlog.py list
python runlog.py summary --json
```

## Private server

This runs the bot as its own player on a copy of the test world, so you can watch it from your normal account. The server listens on this PC only. You need enough memory for the server and two game clients.

```powershell
.\update-bridge.ps1      # with Minecraft closed
.\server.ps1 setup
.\server.ps1 start       # leave this window open, type stop to save and quit
.\server.ps1 bot         # in a second window
.\server.ps1 stop        # save and quit both, from any window
python progress.py run --port 8788
```

`setup` tells you where to accept the Minecraft EULA. To watch, add the server `127.0.0.1:25566` in your normal game. You join in Spectator. The original world is only read.

Steel is replenished as recipes consume it. `--steel` sets a starting stock milestone, defaulting to one ingot. In pack 1.14.5, the steam route to a first circuit uses 24 steel for the block, ball and plate molds plus four for the circuit itself. Molds are retrieved and reused. The inventory plan is an estimate and excludes tool wear, fuel and travel. Stored items may reduce actual costs.

The LV material test uses the pack recipe export and simulated machine outputs. Building a powered electric blast furnace, installing a working power network, automating late-game fluids and completing HV are still open. The runner reports missing stations. It moves ingredients itself between machines.

The runner works locally by default. FTB Quests are hints. Use `python harness.py quest "steam"` to search them, or `--no-quests` to disable them. Optional recipe ranking requires `--provider openai|anthropic|gemini|deepseek`, `--model` and the provider's API key in the environment. Enabling it sends candidate recipes, selected inventory and hints to that provider. `--calls` bounds advice requests, defaulting to four. With `--advice lead` the model also decides how many parts and how much steel to make, from options the runner offers. Actions still use the local executor.


The bot keeps a map of the base in `runtime/atlas.db`. `python atlas.py brief` prints what a model gets to see, and `python atlas.py gauges` prints power and storage readings.

## Scope and limits

- The bridge accepts movement only in private single-player sessions, or as the named bot on a server on this PC that was started for it. It cancels its own jobs on world, player or dimension changes, death, health at or below six points, low air, fire, menus and pauses. The JAVD void dimension (`javd:void`) is observation-only. Keep the base in the Overworld. The bot builds its own Nether portal and goes through it only to fetch sulfur.
- Walk targets must be within 256 blocks. Walking disables breaking and placement. Both modes disable placement, parkour, water-bucket falls and automatic inventory management for the job. Baritone settings are restored at the end. Jobs stop after 2,400 client ticks or when displacement from the start exceeds 320 blocks. These checks cannot guarantee survival.
- Mine requests count 1–64 matching block break events for the local player. Once the count is reached, pickup runs without digging for up to 200 ticks. It follows nearby item entities within eight blocks of the player and close to a target break. The final report compares item ID totals with the starting inventory. Unreachable drops, missing tools, a full inventory or a long route can reduce the yield. Unrelated pickups can also appear in that report.
- Baritone uses its own Minecraft world and cache access. This setup does not enforce a pixels-only observation model. The browser trail lasts for the current page and world session. The event feed retains the last 40 messages for the current game process.
- The bridge supports live recipes, crafting, placement, item and fluid transfers, and operations on an existing AE2 network. No autonomous AE2 setup has been demonstrated.

## Development

Run `python -m unittest -v`, `./gradlew test jar` and `node --check src/main/resources/web/app.js`. Set `AUTO_PLAYER_TEST_CATALOG` to a local gzip export from `/api/recipes` for the optional full pack recipe test. The JVM suite checks the embedded HTTP assets, browser origin and token enforcement, command validation, queue conflicts and stop priority. In a disposable survival save also test walking, mining, inventory gain, interruption, paused rejection and stale sessions.

Original bridge, dashboard and client code are under the [MIT license](LICENSE). Baritone is a separate dependency available from [upstream](https://github.com/cabaletta/baritone) under LGPL-3.0. Gradle verifies its SHA-256 and does not bundle it in the bridge. The Gradle wrapper comes from the Forge MDK and is distributed under [Apache-2.0](https://github.com/gradle/gradle/blob/v8.8.0/LICENSE). Minecraft and the modpack are installed separately.
