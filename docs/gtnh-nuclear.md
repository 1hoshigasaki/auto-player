# Vacuum reactors in GTNH

For GTNH 2.9.3. Facts are in `packs/gtnh/nuclear.json`, sums and simulation in `packs/gtnh/nuclear.py`. Everything was read from the installed jars, the [wiki](https://wiki.gtnewhorizons.com/wiki/Vacuum_Reactor) and the quest book. Our power numbers equal the wiki. **Nothing was built in a running game.**

## Verdict

**Worth it as the second leg of power from IV on. Not in EV, and never as the only source.**

- **EV: one reactor at most, as practice.** Thorium takes too much ore: the EV target needs 12 reactors and about 40 thorium veins a week. Uranium only comes from Mars, Phobos and Deimos at the end of EV.
- **IV: yes.** One uranium reactor gives 39,400 EU/t net, as much as six boosted Large Combustion Engines. High density uranium doubles that in the same reactor with a quarter of the uranium. Change over as soon as zirconium runs.
- **Against a passive source:** wood and benzene run on when a bot stalls, need no planet and cannot explode. A reactor needs mining, rods, a freezer and AE2 every day, but far less ground. So benzene carries the base, the freezer and AE2 alone, and the reactors come on top.

## What one reactor gives

All with 40 quad rods and 14 coolant cells of 360k, at 0 heat. Net: whole EV amps, less the stops for swapping and the freezer, with every bus as slow as it can be.

| Fuel | From | Gross EU/t | Net EU/t | Rods last | To dig in a day | Veins a week |
|---|---|---|---|---|---|---|
| Thorium | EV | 8,720 | 7,960 | 13.9 h | 541 thorium | 3.4 beryllium (End, Nether) |
| Uranium | end of EV | 43,600 | 39,400 | 5.6 h | 1,486 uranium | 2.5 uranium (Deimos) |
| High density uranium | IV | 87,200 | 79,000 | 19.4 h | 364 uranium, 182 tungsten carbide | 0.6 uranium |
| Naquadah, enriched | IV | 87,200 | 84,100 | 27.8 h | 406 enriched naquadah | 2.1 naquadah (asteroids) |

- Recycling of empty rods is counted. The uranium row needs 10 L/s fluorine for uranium 235. Without it: 3,400 uranium a day.
- Veins are for a drilling plant, with 30 % off for poor ones (our guess).
- Naquadah is better kept for circuits.
- MOX and plutonium are only good close to the explosion. Not for bots.

**How many for the targets in `power.json`**

| | Uranium | High density | Naquadah | Thorium |
|---|---|---|---|---|
| EV, 88,320 EU/t | 3 | 2 | 2 | 12 |
| IV, 245,760 | 7 | 4 | 3 | 31 |
| LuV, 983,040 | 25 | 13 | 12 | 124 |

Seven uranium reactors eat 18 veins a week, and somebody has to look at about 290 grid points for them. Four high density ones eat 2.5 veins.

## Build list

One reactor block and 6 chambers: 342 lead, 180 titanium, 18 advanced alloy, 9 advanced machine casings, 1 EV circuit, 1 platinum 8x cable. The reactor recipe takes 960 EU/t.

Beside it:

- 42 coolant cells of 360k **NaK** (14 inside, 28 spare). Same heat as helium, and no helium needed.
- 1 vacuum freezer with an **HV** hatch. It is busy 45 % of the time with uranium. The wiki says MV is enough, but we swap warm cells early, and then MV is nearly full.
- 2 small ME networks, thermal monitor, howler alarm, ProjectRed gates, lever.
- EV cable for 21 amps (uranium) or 42 (high density).
- A blast box of 5x5x5 reinforced stone, far from the base, and a chunk loader over all of it.

Layout (`F` rod, `C` coolant). Every slot is full, and that matters below:

```
CFFFCFFCF
FFCFFFFCF
CFFFFCFFF
FFFCFFFFC
FCFFFFCFF
FCFFCFFFC
```

## Swapping without a bot

**We use AE2 and redstone, and the reactor stands still during every swap.**

Is AE2 too slow? No:

| | Time |
|---|---|
| AE2 sees a hot cell and the reactor stops, worst case | 6 s |
| Hottest uranium cell is full after the signal at 75 % | 67 s |
| Same for thorium and naquadah | 268 s |

What AE2 cannot do is swap a cell in one step while the reactor runs. The slot is empty for a moment, and heat that enters the hull never leaves it. The wiki warns about AE2 for this reason. Stopping first solves it and costs 8 % of the power with uranium, 2 % with thorium.

Steve's Factory Manager and OpenComputers can swap in one step. They are only needed for The Core and excited uranium, where a cell lasts seconds. We do not plan those.

**Sensor network.** One storage bus on a chamber (extract only) and five level emitters. Each signal means "good":

1. 14 coolant cells or more
2. no cell worn over 75 %
3. no cell worn over 25 %
4. 40 rods or more
5. no depleted rod

An emitter without power or network gives no signal. **So silence means stop.**

**Feed network**, separate from the first: import bus for worn cells to the freezer, export bus for cold cells, the same pair for rods. All four with redstone cards.

**Logic**

1. A cell passes 75 %, or a cell or rod is missing: the latch goes off, the reactor stops.
2. After 2 s all cells over 25 % go out and cold ones come in.
3. Rods only change after 8 s off, when all 14 cells are in and cold. Then the only holes are rod slots, so nothing lands in a wrong slot.
4. All five signals good: the latch goes on again.

**Extra stops in series with the latch:** thermal monitor at 500 heat on its own wire, freezer with 3 open repairs, main store at 95 %, lever. The heat alarm stays until a worker clears it.

## When something fails

Simulated with `Plant(fuel, faults=...)`:

| Fault | What happens |
|---|---|
| Bot stalls | The reactor runs on. When rods or cold cells run out it stops cold |
| Freezer out, no cold cells | Stops at the next swap, no heat |
| AE2 without power, a bus stuck | Stops, no heat |
| Chunk unloaded | Nothing runs, nothing heats |
| Sensor network frozen on "good" | Two cells melt, the thermal monitor stops it at 3,100 of 10,000 heat |
| Sensor frozen **and** no thermal monitor | Explodes. So the monitor is never left out |

After a server start wait one minute before the lever goes on. `may_run(state)` checks all this for the bot, and a value it does not know counts as bad.

## The fuel keeper

A side job of the worker who owns power, not a full bot.

| Every | Do |
|---|---|
| 1 h | Read heat, latch, cold cells, rods. Report any heat |
| 6 h | Run the forecast, order rods for two loads |
| 12 h | Repair the freezer, look at the plants and their drilling fluid |
| 24 h | Move a plant if needed, keep two veins known ahead |

Never touch a slot while the lever is on. Compare all 54 slots with the layout after any work by hand.

```
python packs/gtnh/nuclear.py table
python packs/gtnh/nuclear.py need hd_uranium 245760        reactors, cost, ore a week
python packs/gtnh/nuclear.py days uranium 2 uranium=9000 quads=40
```

`forecast()` counts the days left for each metal, with the plants that are digging. Under 7 days, or when a vein ends within a day, it says where the next plant goes. Under 3 days it is urgent. A drilling plant empties a vein in about 6 hours, so one plant is enough for IV. **Finding veins is the real work, not digging.** Best first: uranium on Deimos (5,900 uranium each), then Phobos, then pitchblende on Phobos and Mars (2,500).

## Order

1. End of EV: one reactor with thorium. Pull the freezer hatch, cut AE2, empty the chest. It has to stop cold each time.
2. Mars and Deimos run by themselves: change it to uranium for a week.
3. IV: up to four with uranium beside benzene.
4. Zirconium from the monazite line: high density rods in the same reactors.

## Not sure

- The circuit was read and simulated, never built.
- High density cost and returns come from the wiki, not from code.
- Time to move a plant, the poor veins and the time to look at a grid point are guesses.
- The wiki gives The Core 25 coolant for 15 s, our sum says 26 s. We do not build it.
