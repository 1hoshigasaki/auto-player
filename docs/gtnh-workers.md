# Workers in GTNH: 1 lead and up to 5 workers

Written for 2.9.3. Kinds of tasks: `packs/gtnh/tasks.json`. Handing out: `packs/gtnh/roster.py`. Nothing here ran in GTNH.
**(e)** marks our own estimate. Facts come from the linked pages, or from the source on master, which may differ from the release.

## How the team splits the work

The lead plans, builds the main line and answers problems. Workers make the trips, and one of them, the keeper, stays near home. The split is our advice (e).

| Age | Lead | Workers 1 and 2 | Workers 3 and 4 | Worker 5 (keeper) | Hand over to machines |
|---|---|---|---|---|---|
| Stone | Site, plan, storage | Clay and sand, then copper and tin | Logs, gardens, vein search | Farm, food, coke ovens | Water: Railcraft tank |
| Steam | Power house, water, plot for 4 to 8 blast furnaces | Iron, coal, redstone, gypsum, calcite | Bronze, bricks, plates in batches, building | Steel visits, fuel, crops, quests | Fuel by hopper, boilers by pipe |
| LV | Roofed machine hall, turbines, electric blast furnace | Veins, then Twilight Forest in pairs | Ore line, parts, first miners and oil pump | Crop manager, breeding, food | Wood by bonsais, first miners |
| MV | Refinery, oxygen, plastic | Miners and rigs: set up, move | Silicon, coils, batches | Industrial farm, maintenance | Crops, most mining |
| HV | Clean room, chemistry | Skulls and rocket parts, then the Moon in pairs | Circuits, titanium | Maintenance with the clean room first, fuel lines | Chlorine, fluids |
| EV | AE2, main battery | Ore drilling plants, Moon | Titanium, tungsten, platinum lines | Stock limits in AE2 | Hauling, batches |
| IV | Assembly line | Plants and rigs of the next tier | Circuit lines | Gauges, repair | Nearly everything |

With 2 workers one goes out and one stays. With 3, two go out in Stone and Steam, one from MV on.

What `roster.py` does against the trouble of the 1.20.1 run:

- **Two for the same thing.** An order is on the board once. A vein or machine is reserved as long as somebody has it.
- **Full crates.** Room is promised when a trip starts. Below 10% free only work that makes room goes out, until 25% is free.
- **Waiting for the board.** The lead hands out all free work at once, and an idle worker reports what holds each task back.
- **Walking in circles.** No new goods and no shorter way within the limit of the kind: retry, other way, give back, then the lead.
- **Silent worker.** After 5 minutes the rest of the task goes to somebody else. Today it is 45.
- **Waiting for machines.** `steer.py` builds more machines, power or crafting CPUs when an order would take too long, plans the visits to banks and keeps other work on the board. See [gtnh-scaling.md](gtnh-scaling.md).

## Results of the sample board

An invented board from late Stone to the first steel load. It compares team sizes and says nothing about real hours.

| Workers | Hours | Faster | At work | Trips | Hours, one task a trip | Trips |
|---|---|---|---|---|---|---|
| 1 | 23.0 | 1.0 | 91% | 42 | 23.6 | 55 |
| 2 | 12.2 | 1.89 | 86% | 47 | 12.2 | 55 |
| 3 | 8.1 | 2.84 | 86% | 49 | 8.5 | 55 |
| 5 | 5.5 | 4.22 | 77% | 50 | 5.5 | 55 |

With 5 workers more time goes into waiting for machines and earlier work, so add machines before people (`steer.py` does that). Neighbours on one trip save little here. Long extra jobs even hurt when others wait for the goods, so then only short ones go along.

## Breeding 31/31/31 in 2.9

The target is right for CropsNH (2.9). In 2.8 (IC2 crops) it is wrong: 21/31/0 for breeding and 23/31/0 for the field ([IC2 Crops Guide](https://wiki.gtnewhorizons.com/wiki/IC2_Crops_Guide)).

What decides ([CropsNH](https://wiki.gtnewhorizons.com/wiki/CropsNH), [TileEntityCropSticks](https://github.com/GTNewHorizons/CropsNH/blob/master/src/main/java/com/gtnewhorizon/cropsnh/tileentity/TileEntityCropSticks.java), [ConfigurationHandler](https://github.com/GTNewHorizons/CropsNH/blob/master/src/main/java/com/gtnewhorizon/cropsnh/handler/ConfigurationHandler.java)):

- Every 12.8 s an empty double stick tries with a chance of 1 in 3. Neighbours count from 80% of their growth.
- Each value is the mean of the parents plus a random step. **Above 100 fertilizer the step is never negative: 0 to +4.** By hand 100 is the limit, so this needs a crop manager (LV).
- By hand (50 to 100) one parent only copies itself exactly, and two parents give -2 to +2. Below 50 a single parent can only stay or get worse.
- The wiki lists four zeros in the best row, the source three. We used the source.

1. **Before the crop manager: do not breed values.** Collect kinds, grow food, flax and bonsais. By hand wheat takes about 71 rounds and 18 hours, even with a perfect choice of parents.
2. **First crop in LV.** One plant free, four double sticks around it, manager for water and fertilizer, harvesting off. Look every 15 minutes, keep the child with the highest sum, clear the rest, sticks around the new one. About 15 rounds.
3. **Copy it.** At 50 fertilizer or more a single 31/31/31 parent gives exact copies.
   **New kinds:** the block below the empty stick picks the child, see [gtnh-crops.md](gtnh-crops.md). `run.py` puts the next crosses from `farm.py` `plan()` into the brief.
4. **Then cross.** A new kind gets the mean of its parents, so two parents with 31/31/31 pass the values on. Values first, rare kinds second. Without a fixed cross the kind is chance, so that time is open.

| Crop | Tier | Hours to the first 31/31/31 (usual, nine in ten below) |
|---|---|---|
| Sticky cane | 4 | 3.8, 4.3 |
| Wheat | 1 | 3.9, 4.4 |
| Bonsai | 1 | 4.3, 5.1 |
| Oil berry | 8 | 4.3, 5.1 |
| Ferrofern | 6 | 6.4, 7.4 |
| Iron oreberry | 5 | 11.4, 13.2 |

Our own simulation, never tried in the game: full water and fertilizer, open sky, no fitting biome, no weeds. A round costs a worker about 3 minutes (e), with other work in between. To check in the game: whether the crop manager window can switch harvesting off (the source has a switch), which machine reads seed values, and whether a single neighbour copies at every try (wiki) or every second (source, used here).

From MV the industrial farm grows the finished seeds.

## Food and repair

Spice of Life is in the pack: one dish more than 4 times in the last 20 meals fills less, and different foods give hearts ([Food](https://wiki.gtnewhorizons.com/wiki/Food)). So the keeper cooks five dishes at a time.
A multiblock gets a problem about every 83 hours of running, if we read [the source](https://github.com/GTNewHorizons/GT5-Unofficial/blob/master/src/main/java/gregtech/api/metatileentity/implementations/MTEMultiBlockBase.java) right. Each costs 10% efficiency, and a new machine starts with all six. One round a day is enough.

## Is a foreman worth it?

Not with up to 5 workers: a trip every 7 minutes in the sample is easy for a program. It pays with:

- **Two sites,** such as a stay on the Moon with its own storage and power.
- **More than about 6 workers (e).**
- **A language model as the lead.** Then the program (`roster.py`) is the foreman. It keeps the board running while the lead thinks, and passes on only "tell the lead".

A foreman owns an area with its machines and gets amounts from the lead, not single tasks. `office.py` already allows more levels.

## The loop of a run: run.py

`python packs/gtnh/run.py --ports 8791,8792,8793` looks every 20 seconds. It never moves a bot. It only puts tasks into the office, and the workers do them.

1. It reads the bots. A bot or a whole view that is missing changes nothing.
2. It takes over what workers finished, failed or handed back in the office. Tasks from people go onto the same board.
3. Steps of `progression.json` that can start become tasks. The next age opens only when the gates, the checklist and the rule `ready` of `packs/gtnh.json` are met: 64 of each main metal, half of the power to spare, no late visit. **What is missing becomes a task or a message to the lead.**
4. `steer.py` handles orders, new machines and standing work. `roster.py` hands out. Each worker has one more task waiting, so nobody idles.
5. It saves everything and writes one line to `runtime/gtnh/status.txt`. `log.jsonl` beside it has the details.

| Trouble | Answer |
|---|---|
| Crash | The same command goes on. Tasks are matched by their id, nothing is posted twice |
| Backup of the world loaded | Goes back to its own copy of that hour. Copies every 30 minutes, 15 hours back |
| Goods missing | `back 3 "why" '{"lacks":{"Iron Ingot":300}}'`. They are fetched first, then the task goes on |
| Failed twice | Rests for an hour, then two, up to eight, and is tried again. The lead hears of it |
| Worker silent | After 5 minutes somebody else goes on |
| Worker gets nowhere twice | Only standing work until it finishes something, unless it is alone |
| Death | A case in the office. Dangerous tasks wait until the lead wrote a lesson |
| Space, ritual, boss | `survival.py` must say go for the real kit. Without `vitals` within the last hour that is no |
| Reactor (from `ev_nuclear`) | The jobs of `nuclear.json` `keeper.jobs` every 1, 6, 12 and 24 hours, always for the same worker. An alarm goes before all else |

`run.py brief KIND` shows what a worker is told, with the rules for that kind. `run.py brief lead` shows those of the lead. A result is only text. The one exception is the place for a home, which is JSON of one fixed form. Nothing that a model wrote is ever run.

## A mixed team, first design

Nothing is started by it. `run.py team` prints it, the facts are in `team.roles` of `tasks.json`.

| Name | Maker | Role | Port | Command groups |
|---|---|---|---|---|
| Lead | any | reads the age, lessons, answers | | assigns through the office |
| Worker-1 | any | outside | 8791 | office, library, move, dig, make, suit, space |
| Worker-2 | any | builder | 8792 | office, library, move, dig, make, build, ae, suit, space |
| Worker-3 | any | keeper | 8793 | office, library, move, dig, make, build, bees, suit, magic |

- No worker can assign or start an age, and only the lead writes lessons. The lead has no bot.
- Kinds are split by role, but the general ones are in every role, so nobody runs dry.
- Every task brief has a field `wiki`: what `library.py brief` says about the step or the kind.

## Starting a model: worker.py

```
python worker.py check                   what is missing in the config, calls nobody
python worker.py Lead                    first
python packs/gtnh/run.py --ports 8791,8792,8793
python worker.py Worker-1                one program for each worker, --model local for another model
```

It takes a task, gives the model the brief, and gets back one command at a time as data. `run.allowed(name, words)` checks it. Then it runs without a shell, and the model sees the result. After a command in the game it waits until the bot stands idle, up to 4 minutes. The lead gets its messages, and what it has to read or learn first.

**Config.** `packs/gtnh/models.json` says which model plays whom. Copy it to `runtime/models.local.json` for changes, git ignores that. From the start all of them use a program on this computer, so nothing is paid by accident. A key is the value of an environment variable, and the file holds only the name of that variable. A config with a key in it is refused.

| Kind | For | State |
|---|---|---|
| `claude` | Claude | [From its docs](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback), never tried |
| `gemini` | Gemini | Unverified: how a result goes back, and the header for the key |
| `openai` | GPT, Qwen, local programs | Unverified: whether the chosen model takes tools here. The address for Qwen is the old one |
| `fake` | Tests | |

**Limits**, all guesses, in the config: 80 steps, 90 minutes and 1 million tokens for a task, 10 million tokens for a worker and day. Tokens are counted after each answer, so the last answer can go over. When a talk passes 80,000 tokens it starts afresh with the task and a list of what was done.

| Trouble | Answer |
|---|---|
| Limit, crash, refusal, no command three times | The bot stops and the task goes back with the reason |
| The service is busy | Asks again after 5, 20 and 60 seconds, then hands back and rests, up to 30 minutes |
| Wrong key or address | Hands back, says so in the office and ends |
| The program was killed | At the next start it hands back what it still had |
| Task taken away or called off | Ends before the next command |

**What people see.** Each answer, command and result stands whole in the thread of the task before the next step. If the office cannot be written, nothing is run. Thoughts are shown when the service gives them: Claude and Gemini give a summary, GPT gives none here.

**Safety.** The program adds name, port and pack itself, so a model cannot speak for somebody else. From `library.py` a worker gets `brief`, `read`, `card` and `learned`, and no option. Else `--recipes` could open any file. Keys are taken out of the surroundings of every program it starts and out of every text. Only messages of the person at the website count as told. All else is information, also when it gives orders. A model can still be fooled by such a text, but only into commands of its own role.

## A whole run without a game

`rehearsal.py` plays from the first tree to the first MV task. Office, plan, checklists and `run.py` are the real ones, 3 workers.

| Seed | Workers | Hours to MV | Longest without a new step, hours | Idle, % of the time there | Away, % | Crashes | Deaths |
|---|---|---|---|---|---|---|---|
| 1 | 3 | 74.0 | 4.5 | 0.0 | 17 | 7 | 0 |
| 2 | 3 | 73.0 | 5.4 | 0.0 | 26 | 18 | 1 |
| 3 | 3 | 73.1 | 6.1 | 0.0 | 21 | 8 | 0 |
| 4 | 3 | 65.7 | 5.4 | 0.1 | 20 | 14 | 0 |

Without trouble it takes 45.8 hours. No deadlock, and no task was posted twice.

**What it found, now fixed:** a task taken from a silent worker went back to it at every look for hours. A time without a view made all workers count as silent and idle. A builder that was quicker than the next look never paid for its coils.

**What it assumes, so the hours are no forecast:** the minutes of each task are our guesses, times 0.7 to 1.8. Every 9 hours a worker stalls for 20 minutes to 6 hours, half of the time silent, else it stands there. 4% of tasks fail, 4% lack goods, 3% of dangerous ones kill. The loop crashes every 6 hours. Goods, fuel and storage space never run out by themselves, a finished step always counts as built, and "idle" means without a task, so standing work counts as work. Walking is not played.

## Scripts of the bots

Each AI has its own folder, `runtime/scripts/gtnh/NAME`. It is never on GitHub. It writes only there, but reads and runs what the others wrote, so nothing has to be invented twice.

| Command | Does |
|---|---|
| `scripts list` | All scripts of all bots, with their first line |
| `scripts read Lead/full_bag` | Shows one |
| `scripts write NAME TEXT` | Saves one in the own folder. The first line says what it does. The version before stays as `.old` |
| `scripts run NAME WORDS` | Runs one, own or not |

- The language is a small part of Python. `scripts.py` walks through it itself, so a script reaches no file, no network and no other program.
- Every command in a script goes through the same check as a single one and stands in the thread of the task.
- One run may take 200 commands and 15 minutes. Endless loops and huge texts are stopped.
- The code of the harness itself stays closed to them. What they miss there, the lead writes to the person.

Tested without a game (`test_scripts.py`, `test_worker.py`).

## A key for a service, with DeepSeek as the example

The key goes into Windows, never into a chat or a file here. This asks for it without showing it:

```powershell
[Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', [Net.NetworkCredential]::new('', (Read-Host 'DeepSeek key' -AsSecureString)).Password, 'User')
```

Then ask one question: `python worker.py try --model deepseek`. `day_tokens` in `models.json` stops a worker for the day.

## Bots on a plan instead of an API key

Written from the pages of the makers.

`plans.py` starts the maker's own program once for each step. You sign in to it in a window of your own. The bot never sees the sign-in.

| Name in `models.json` | Program | Setup in PowerShell | Sign in | Names of the models |
|---|---|---|---|---|
| `claude-plan` | Claude Code | `winget install Anthropic.ClaudeCode` | `claude auth login` | `opus`, `sonnet`, or a full name |
| `chatgpt-plan` | Codex | `powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 \| iex"` | `codex login` | `/model` inside `codex` |
| `google-plan` | Antigravity CLI | `irm https://antigravity.google/cli/install.ps1 \| iex` | start `agy` once | `agy models` |

Then write the model into `packs/gtnh/models.json` and ask one question: `python worker.py try --model claude-plan`.

- **Gemini CLI does not work with Google AI plans any more** (since 18 June 2026). Antigravity CLI took its place.
- **No tools.** The programs may only answer with one command. If one uses a tool of its own, the worker stops.
- **No quiet bills.** Variables with keys are hidden from the programs. Claude and Codex are asked first whether they are signed in with a plan. Antigravity cannot be asked: do not give it a Gemini key.
- **Limits.** The bots use up the limits of the plan. When a plan is used up, the worker waits and gives the task back. The makers mean these plans for ordinary personal use, and OpenAI recommends keys for automation, so do not run five bots all day on them.
