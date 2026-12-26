# Bees in GTNH 2.9.3

Bees are a background job. No tier waits for them. Data: `packs/gtnh/bees.json`. Logic: `packs/gtnh/bees.py`. Bot side: `core/Bees.java` and `forge/Apiary.java`.

"Read" means taken from the jars or config of the installed pack. "Guessed" means judgement. `bees.json` keeps its guesses under the key `guessed`; its `flowers` texts are guessed too.

## Rules of the game (read)

- The pack runs Forestry in mode HARD: mutation chance x 0.75, life x 1.5. A bee tick is 27.5 s.
- Every gene has two alleles. A daughter gets one of the queen and one of the drone.
- For the queen and for the drone the game rolls a mutation on its own, for each daughter and each son.
- One princess per queen. Drones: as many as the fertility says. A species with fertility 1 never gives a spare drone, so its fertility is mended first with Forest bees.
- Nothing mutates in a bee house. Use an apiary or better.
- A housing with a mutation factor over 10 can turn a pristine princess ignoble. The frame sets in `bees.py` stay below that.
- Frames that shorten life to 0.0001 (nova, void, mutagenic, oblivion) end the queen at once. They are not used here.
- An industrial apiary has slots 5 (princess) and 6 (drone). Speed n halves the time n times. EU/t: 37 x 2^n, plus 32 at n = 1, plus 32 x 2^(2n-2) above.

## Plan by age

| Age | Do |
|---|---|
| LV | GregTech scoop, field kit and paper. Scoop hives on other trips. Keep Forest bees, they mend fertility |
| LV/MV | Apiaries with impregnated frames. Common, Cultivated, Industrious, then Stickyresin (resin) and Oil |
| MV/HV | Nickel for the first platinum combs. Its comb needs HV |
| HV/EV | Metabolic and necrotic frames (Thaumcraft). They cut the hours to about a quarter |
| EV | Platinum. Horse as the source of a quick speed allele, much cheaper than Stardust |
| IV | Tungsten, then Osmium and Iridium. Industrial apiaries |
| later | Indium (needs Venus), Naquadah |

`python packs/gtnh/bees.py pays --age ev` prints the choice for an age. The age of a step is guessed from the block or dimension it needs.

## Numbers

Simulated with real genetics, 20 runs each, two working princesses, one step after the other. Hours are running time of the apiary.

| Target | Steps | Generations | Hours, impregnated frames | Hours, 2 metabolic + 1 necrotic |
|---|---|---|---|---|
| Horse (speed 1.7) | 8 | 84 / 76 | 22 | 6 |
| Stickyresin | 10 | 104 / 94 | 29 | 8 |
| Oil | 12 | 127 / 113 | 37 | 10 |
| Nickel (2 % platinum comb) | 12 | 123 / 108 | 34 | 10 |
| Stardust | 13 | 148 / 134 | 47 | 13 |
| Platinum (30 % platinum comb) | 33 | 359 / 318 | 123 | 33 (12 runs) |

The second generation count belongs to the magic frames. Platinum with magic frames and a visit only every 20 minutes takes 105 hours, so the visits decide, not the bees. Platinum in an industrial apiary at speed 4 takes 8 hours of running time.

The hours are a lower limit. They assume that climate, flowers and the block below are right, that rain and night never stop a bee, that hives are at hand and that no princess turns ignoble or dies out. Walking, scanning and changing frames are not counted.

## How the next job is chosen

`advise(rows, target)` takes the bees as the bridge reports them and names one job:

| Job | Meaning |
|---|---|
| scan | These slots hold bees that were not analyzed |
| scoop | Get this species from the wild. Ended and Monastic drones also come from the beekeeper villager |
| grow | Pair a pure princess with a pure drone of her own line |
| pair | Pair these two for a step. `needs` names block, biome and climate. `throw` lists drones to throw away. `risk` means `bee_put` needs side down |
| done | A pure princess and 6 pure drones of the target are there |

The caller joins several chests into one list and gives every row a `slot` of its own. It must also remember in which chest that slot was.

The last pure princess of a line that is still needed is never crossed. The mod checks the same again on its own.

## Commands

| Command | Fields | Does |
|---|---|---|
| bee_bag | | Bees in the bag and the number of suit pieces worn |
| bee_read | x y z | Bees in a chest, or a housing with its errors, climate and progress |
| bee_scoop | x y z | Breaks a hive with a scoop and picks up the bees. Refuses without a scoop, because the hive would be lost |
| bee_put | x y z slot, side | One princess, drone or frame into the housing, or a whole stack into a chest. Put the drone first. Side down allows the loss of the last princess |
| bee_take | x y z | All results of a housing |
| bee_fetch | x y z count | One stack from a chest. count is the slot of bee_read plus 1, at most 64 |
| bee_scan | slot | Analyzes one stack with a field kit (1 paper) or a beealyzer (1 honey drop) |

Genes are shown only after the analysis, as for a person. A bee with a harmful or unknown effect goes into a housing only while the whole apiarist suit is worn. An alveary is refused.

## Lines to register

These were tried on a copy of `core/`: they compile and all seven commands parse. The two lines in `Workshop.java` were not tried.

`core/Command.java`, before `add("bonsai",...)`:

```java
        add("bee_bag");
        add("bee_scan","slot");
        add("bee_read bee_scoop bee_take","x","y","z");
        add("bee_put","x","y","z","slot");
        add("bee_fetch","x","y","z","count");
```

`core/Command.java`, in `extra`, instead of `case "place": return set("side");`:

```java
            case "place": case "bee_put": return set("side");
```

`forge/Workshop.java`, below the other `ACTIONS.addAll`:

```java
    static { ACTIONS.addAll(Apiary.ACTIONS); }
```

`forge/Workshop.java`, first line of `run`:

```java
        if (Apiary.ACTIONS.contains(c.action)) return Apiary.run(p,c);
```

`forge/ClientBridge.java`, `features()`: add `"bees"`.

## Wanted in other files

`tasks.json`, kind `bees`:

- `ages`: from `lv`, not `mv`. Hives and the first lines need nothing of MV.
- `inputs`: add field kit and paper. `tools`: add field kit.
- `steps`: replace "Work towards the alveary only" with "Ask bees.py advise for the next job", and add "Scan all new bees" and "Put the drone in first, then the princess".
- `minutes` 20 fits: half of all species live under 14 minutes with impregnated frames. With magic frames shorter visits pay.

`magic.json`, `bees`:

- Stardust needs the End, an arid climate and stardust ore below the hive. For speed alone, name Horse first (speed 1.7, about 84 generations). Stardust has 2.0.
- The field kit costs one paper for each stack it reads.

The commands are registered and `tasks.json` is changed.

## Not verified

- Nothing here has run in the game. `Apiary.java` compiles in the Gradle build, that is all.
- Whether `tryHarvestBlock` with the GregTech scoop gives the bees. The block asks for the tool class "scoop" (read), the drop itself is untested.
- Whether results of an industrial apiary lie only in its output slots, and what its automatic queen setting does to them.
- The block names `ExtraBees:hive` and `MagicBees:hive`. The part after the colon was read for both, the mod part is assumed.
- The kinds in `flowers` and all ages in `guessed`.
- Yields an hour come from the formula, not from a measurement.
- A comb tier shown as "?" means no recipe was found for that comb.
