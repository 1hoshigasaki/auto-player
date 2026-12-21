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

## Scope and limits

- The bridge accepts movement only in private single-player sessions. It cancels its own jobs on world, player or dimension changes, death, health at or below six points, low air, fire, menus and pauses. The JAVD void dimension (`javd:void`) is observation-only. Use an Overworld base until portal access, platform safety and return travel are implemented.
- Walk targets must be within 256 blocks. Walking disables breaking and placement. Both modes disable placement, parkour, water-bucket falls and automatic inventory management for the job. Baritone settings are restored at the end. Jobs stop after 2,400 client ticks or when displacement from the start exceeds 320 blocks. These checks cannot guarantee survival.
- Mine requests count 1–64 matching block break events for the local player. Once the count is reached, pickup runs without digging for up to 200 ticks. It follows nearby item entities within eight blocks of the player and close to a target break. The final report compares item ID totals with the starting inventory. Unreachable drops, missing tools, a full inventory or a long route can reduce the yield. Unrelated pickups can also appear in that report.
- Baritone uses its own Minecraft world and cache access. This setup does not enforce a pixels-only observation model. The browser trail lasts for the current page and world session. The event feed retains the last 40 messages for the current game process.
- The tested milestone is gathering resources. Crafting, machine interaction, recipe planning, HV progression and AE2 network control remain future work. AE2 and JAVD versions are reported when present.

## Development

Run `./gradlew test jar` and `node --check src/main/resources/web/app.js`. The JVM suite checks the embedded HTTP assets, browser origin and token enforcement, command validation, queue conflicts and stop priority. In a disposable survival save also test walking, mining, inventory gain, interruption, paused rejection and stale sessions.

Original bridge, dashboard and client code are under the [MIT license](LICENSE). Baritone is a separate dependency available from [upstream](https://github.com/cabaletta/baritone) under LGPL-3.0. Gradle verifies its SHA-256 and does not bundle it in the bridge. The Gradle wrapper comes from the Forge MDK and is distributed under [Apache-2.0](https://github.com/gradle/gradle/blob/v8.8.0/LICENSE). Minecraft and the modpack are installed separately.
