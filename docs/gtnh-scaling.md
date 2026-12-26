# Scaling instead of waiting

When an order would take too long, the bots build more of what holds it up: machines, hatches, coils, crafting CPUs or power. Meanwhile they do other work.
Nothing here ran in GTNH. The times to build are guesses, marked `"verified": false`, until a run has measured them.

| File in `packs/gtnh` | Does |
|---|---|
| `record.py` | What each line did in the last two hours |
| `scale.py` | Compares the ways to finish sooner |
| `steer.py` | Finds the bottleneck and puts tasks on the board of `roster.py` |
| `scale.json` | Everything about the pack: banks, building steps, power plants, standing work, the sample |
| `plant.py` | Toy machines to try it without a game |

## How it decides

1. **Count the runs.** From the order back to the raw goods, minus what is in storage and in the machines.
2. **Find the slowest line.** That is the one that needs longest for its own part. A freezer that waits for ingots is not it. A line that stays slower than the sums say counts with its measured speed.
3. **Look for the cause.** Busy 80% of the time: the machine is the limit. Otherwise go up to the line that makes what is missing.

| Cause | Work |
|---|---|
| Machine is busy | More machines, a second or stronger hatch, better coils, or a higher tier |
| Raw goods will run short | Someone brings them before a machine waits |
| Input is there but does not arrive | Larger buses or a pipe, once. Then the lead hears of it |
| Patterns go out too slowly | Co-processors and more providers |
| Jobs wait for a CPU | More crafting CPUs |
| Not enough power | Power plants. If the machines need them, both are ordered together and only the switch waits |

4. **Look at the next slowest line** as if all that was already built.

It builds only when that saves 20 minutes and a fifth of the time. Among ways that are up to 20% slower than the quickest, the one with the least work wins.
It does not swing: a line is watched for 10 minutes after each change, has one open plan at a time, and nothing is torn down. What nobody has begun is left out when the order is nearly done.
Banks have a limit: 16 blast furnaces, 4 of most others.

**Goods for new machines** are an order of their own with the highest priority: `goods` of a machine in `scale.json`, now the coils. They count against the new machine when the ways are compared. Whoever builds waits after the parts until they are in storage, and takes them out.
**Several orders** add up. `want(name, goods, lines, priority)` adds one, `ready(stock)` lists those that are complete, `collect(name)` ends one.
**Lines on the same machines** have the same `bank`. A visit, a new machine or a coil then counts for all of them. Give them the same `count`.
**Fuel:** `keeper(now, fuel, rigs)` sends somebody before a tank or the place of a rig runs out.

**Tasks** come in the order parts, build, connect, fill. **Visits** to a bank that is filled by hand are set for 5 minutes before its first machine runs dry, and fill all machines to the brim.

## Learned in a trial

The first rule there built one more machine for whatever the network waited for longest. It built three electrolyzers for tungsten while one chemical bath in front of them held everything up.

- **Count work, not waiting.** Ticks still to do for each product, divided by its machines. The longest is the slow one. A machine with less work than places is idle, however long somebody waits for its product.
- **Look at the whole order at once**, also at what has not been started. The mod gives this in one answer (`asked` and `open` in `ae_info`).
- **Scale every slow spot in the same round**, up to 8 machines each and 16 in all, 15 seconds after the order. Not one at a time.
- **A machine that has to be crafted first** pays from ten minutes of work on, and only with a free crafting CPU.
- **While nothing is slow**, build the lines of the next goals.

`steer.py` follows the first rule already (point 2 above). The limits of 8 and 16 come from a world with free machines, in GTNH the costs decide.

## The sample: 80 TPV coils

One mixer, one blast furnace, one freezer, one assembler, each for TPV and for nichrome. 640 ingots of 125 seconds each are 22.2 hours of melting. The recipes up to the ingot are from `lines.json`. The coil recipe (8 ingots, 30 s), stock and power are invented.

| Workers | Hours, waiting | Hours, scaling | Faster | Furnaces | Freezers | EU/t | Other jobs done | Idle with work there |
|---|---|---|---|---|---|---|---|---|
| 1 | 23.9 | 10.3 | 2.3 | 4 | 1 | 25790 | 14 | 0 |
| 3 | 23.9 | 7.9 | 3.0 | 4 | 2 | 52320 | 17 | 0 |
| 5 | 23.4 | 7.3 | 3.2 | 4 | 2 | 52320 | 32 | 0 |

"Waiting" already has visits and other work, only no building. The last column is minutes. **Each new furnace now takes 16 nichrome coils, and the same furnaces melt that nichrome.** So it orders 3 more furnaces instead of 7, and is slower than in the first version, which got the coils for nothing.
With 3 workers the furnaces come at minute 10, second hatches and a second freezer after about 3 hours. With enough power from the start it takes 6.0 hours.
An order of 400 coils with 5 workers and ten times the stock gets 16 furnaces and 4 freezers and takes 13.3 hours.

`python packs/gtnh/plant.py show 3` prints this and each decision.

## Use in a run

```python
s = Steer(chain(book, "tpv", have), {"tpv_ingot": 640}, roster, "ev")
got = s.step(now, seen, stock, loaded)      # every minute, before roster.assign(now)
```

`seen` is `{"lines": {name: {runs, working, count, waits, lasts}}, "power": {supply, draw}, "cpu": {count, jobs}}`. `lasts` is only for banks filled by hand.
`got["effects"]` says what was finished, `got["events"]` is for the lead. After a failure nothing more is built at that line until `resume(line)`. `dump()` and `load()` keep it over a restart, together with those of the roster.
Another pack needs its own `scale.json`, `power.json` and `tasks.json`.

`run.py` does all this in a run, see [gtnh-workers.md](gtnh-workers.md).

## Still open

- Nobody reads the machines yet. The survey of the mod has to fill `seen`, `fuel` and `rigs`. Until then `run.py` neither scales nor plans visits, because it does not guess the stock.
- Only coils are listed as goods. Hulls, hatches and casings still hide in the minutes for parts.
- A coil without its own line in the order is taken as handwork with guessed minutes (`bring` in `scale.json`).
- Space comes from `plots` of a line. Without them the builder needs a place from the layout.
