# AE2 networks with channels on

First GregTech Community Pack Modern (AE2 15.4.6), later GTNH 2.9.3 (AE2 Unofficial rv3-beta-1104). The code is `packs/gtnh/ae2.py`, the facts of both versions are in `packs/gtnh/ae2.json` with their links. **Nothing of this has been built in a game.**

    python packs/gtnh/ae2.py rules | base | check | order | power | hall smelting | core | demo | support
    Options: --version modern|gtnh  --until iv  --all-main

## Rules

- A controller face gives 32 channels, a normal cable carries 8, a dense one 32. Whole blocks such as drives pass 8 on.
- A controller is one body of at most 7x7x7. No block of it may have controller blocks on both sides in two directions. A T is fine, a plus is not. In 15.4.6 a cross switches the network off. In GTNH the middle block cuts itself off.
- Without a controller 8 devices work. With 9 all of them stop.
- [Channels take the shortest way](https://github.com/AppliedEnergistics/Applied-Energistics-2/blob/forge/v15.4.6/src/main/java/appeng/me/pathfinding/PathingCalculation.java) and look for no other when it is full. So the cables have to be a tree without rings.
- **No channel** for cables, acceptors, energy cells, assemblers, anchors and quartz fibre. A CPU takes one, however large.
- Two colours do not join, fluix joins with all. An anchor cuts one side of a cable, also of a dense one. All other parts need a normal cable.
- **P2P.** A tunnel moves the 32 channels of a face and takes one channel at each end in its own carrier network. One ME tunnel cannot run through another. So one dense cable carries at most 1,024 channels.
- **Subnets.** A storage bus on an empty interface sees the whole other network. If the interface has set slots, it shows only those. Two networks that see each other both ways are a ring, the checker refuses it. Quartz fibre brings power and nothing else.
- **Priorities.** Goods go to the highest first and leave from the lowest first.

## Where the versions differ

| | 15.4.6 | GTNH |
|---|---|---|
| Channels at the start | the pack ships `infinite`, set `channels` to `default` in `config/ae2/common.json` of the test copy, or use `/ae2 channelmode default` | on |
| Level emitter | no channel | one channel |
| Power use | as it says | [times 10](https://github.com/GTNewHorizons/GT-New-Horizons-Modpack/blob/2.9.3/config/AppliedEnergistics2/AppliedEnergistics2.cfg) |
| 1 EU | 2 AE | 2 AE |
| Types in a fluid cell | 18 | 5 or 1 |
| Fluid in a byte | 8,000 mB | 2,048 L |
| Largest item cell | 256k | 16,384k and special ones |
| Patterns sit in | pattern providers, 9 each | (dual) interfaces, 9 each, 36 with cards |
| Blocking stops at | inputs of its own patterns | any item, few exceptions |
| Co-processor | 1 | 1, 4 or 16 |
| Stock | the bot asks | level maintainer, 5 items each, one channel |

Where guide and code of 15.4.6 disagree, the code counts: fluid cells have 18 types and not 5, a controller block uses 3 AE/t and not 6, dense cable at `x3` carries 96 and not 92.

## The plan for the base

```
main controller (7 blocks) == tunnels == carrier: one dense cable in the ME lane == tunnel == dense cable == 4 normal cables == 8 devices each
                                                                       halls that run without orders: own controller and drives
```

At IV `base` finds, with the counting rule of the mod:

| | With subnets | `--all-main` |
|---|---|---|
| Channels in the main network | 328 | 557 |
| Tunnels (carrier channels) | 17 (34) | 23 (46) |
| Subnets | ore 106, power 89, tanks 48, crops 18 | none |
| Fullest cables | 32 of 32, 8 of 8 | the same |
| Power at rest in GTNH | 5,741 EU/t | 4,955 EU/t |
| Power at rest in Modern | 562 EU/t | not measured |

- **Craft halls stay in the main network.** A craft is only done when its result enters the network that ordered it. A look through a storage bus does not count. So smelting, chemistry, lines and assembly get tunnels, and only halls that run by themselves (ore, tanks, power, crops) get a subnet. This changes the advice in `docs/gtnh-base.md`, which gives every big hall its own controller.
- **A subnet needs three links:** a storage bus of the main network that looks in, an interface with set goods that goes down, and a fibre for power. That is two channels.
- **Cables** run in the free layer under the roof, a block above the mufflers, and drop behind the machines. `order` lists each block and what it hangs on.
- How many devices a machine has is the estimate of `base.json`: 3 for a multiblock, 1 for a single machine.
- The core has room for 28 tunnels, about 900 channels. Beyond that the planner stops and says so.

`small()` does the same for any flat list of places. `demo` shows it with 48 machines.

## GTNH: from the first network to thousands of channels

Data: `stages`, `parts` and `avoid` in `packs/gtnh/ae2.json`. Nothing was built in the game yet, the channels are counted by `route()`.

| Age | Build | Channels |
|---|---|---|
| EV | One small controller, up to six dense cables straight to the halls, no tunnels | 192 |
| IV | Main controller with a small carrier network (`ae2.py base --version gtnh`), one subnet for each hall | up to 896 |
| LuV | The comb of `backbone.py`, one layer | 2,560 and 224 at the controller |
| later | Second layer on top | 5,056 and 448 at the controller |

```
python packs/gtnh/backbone.py ores=300 smelting=200 circuits=500 chemistry=400
python packs/gtnh/backbone.py --full --layers 2
```

- **Main controller:** a spine of 7 blocks with four rods of 7. No block has neighbours on both sides in two directions, which is the rule that a solid cube breaks.
- **Carrier:** a second controller at the open end of the comb. White glass cable runs from it over, under and between the rods, with at most 8 tunnels on each, because a normal cable has 8 channels.
- **One tunnel = one face = 32 channels.** It takes one channel of the carrier at each end. A dense carrier cable holds 32 ends, so it moves 1,024 channels.
- **At a hall:** the dense cable splits into normal cables with 8 tunnel ends each. Behind each end hangs one dense cable of the main network with 32 devices.
- The spine keeps 7 free faces for drives, crafting CPUs and terminals, so they do not go through a tunnel.
- **Moving over:** build it beside the old core, connect both as separate networks, move one hall at a time.
- Another dimension: a quantum ring can carry the carrier network. An ME tunnel cannot run through another ME tunnel.
- At rest the full layer needs about 17,000 EU/t, two layers about 33,000.

## The checker

`check(world)` builds the networks from the blocks themselves, counts channels like the mod and names: devices without channel, full cables, wrong controller shapes, rings of cable, networks joined by accident or cut in two, networks that see each other in a ring, parts on dense cable, tunnels without a partner, CPUs that are no box, too many cells, no or too little power.

## Storage and crafting

- **Cells.** Bulk goods get filtered cells of their own at priority 20, fluids 10, everything else 0, a last cell at -10 for what does not fit. A drive has one priority, so each class has its own drives. Many types need many cells, not large ones: 63 for each cell.
- **CPU size.** In 15.4.6 [a job costs](https://github.com/AppliedEnergistics/Applied-Energistics-2/blob/forge/v15.4.6/src/main/java/appeng/crafting/inv/ICraftingSimulationState.java#L33) 1 byte for each item in the whole tree, 1 for each run and 8 for each step. That is eight times as much as in a cell. `job` adds it up, `cpu` makes a solid box.
- **Co-processors.** A CPU pushes at most co-processors + 1 batches in 4 ticks. With full stacks a batch lasts long, so 16 machines with batches of 100 ticks need none. They only pay for short recipes.
- **Patterns** (`patterns`). One host for each group of equal machines with the same circuit. The circuit, molds and catalysts stay in the machine and never go into a pattern. Inputs grow to full stacks as far as slots and tank allow. A result by chance is never in the pattern, or the job waits for ever. Blocking is on only when several recipes share a machine. In 15.4.6 a byproduct does not block. In GTNH it does when it lies in the input, so results leave by a separate bus.
- **Storage bus in front of a machine with blocking.** It needs "show everything" (`storage_filter` none). Otherwise it hides what lies in an input hatch, blocking sees an empty machine, and two recipes mix. Seen in the game with 15.4.6. We use the same rule for every subnet in GTNH, where it is not tested.
- **Stock** (`stock`). At least 1,000 of each plate by default, ordered in whole runs.

## What the bot can build today

`Wiring.java` in the 1.20.1 mod has a command for almost every step, and `ae2.command(step)` turns a step into it. `support` counts 541 of 547 steps of the demo as possible. **None of these commands has been used in a game yet.**

| Command | Does |
|---|---|
| `ae_place` | A block, cable or part, also on a named side of a cable |
| `ae_remove` | Takes an AE2 block or part away again |
| `ae_pattern` | Encodes a recipe of the live catalog and puts it into a provider. Needs a blank pattern and an encoding terminal in the network |
| `ae_filter`, `ae_setting`, `ae_card` | Filters and stock, blocking, priority and levels, upgrade cards |
| `ae_tunnel` | Links a tunnel to its input with a memory card |
| `ae_nodes` | Lists every node with place, channel, power and network, 500 at a time |
| `ae_request`, `ae_info`, `ae_store`, `ae_take` | Orders up to 1,000,000, fluids too, reads power and storage, moves items |

**Missing:** filter cells in the cell workbench, and a runner that carries out all steps of `order()` and compares the world with the plan.

In the GTNH mod all AE2 commands are still missing, see `docs/gtnh-bridge.md`.

## Not known

- Everything in game. The order in which equal ways are taken was not modelled, but a tree has only one way.
- In GTNH: the bytes of a job, the buffer of a cable and the registry names. `PathingCalculation.java` of GTNH was not read, only the code around it.
- Power counts rest only, not the moving of goods.
- Whether one provider can serve several machines that do not touch it. It needs a subnet of storage buses or a pipe, the planner gives a device to every machine instead.
- ExtendedAE and MAE2 are in the Modern pack. Larger providers or tunnels for many channels could make this smaller. They were not read.

## Jobs that stand still for ever

AE2 plans with side products before they exist. Nitric acid gives water, so the plan took that water for the hydrogen of the same acid. Then each waits for the other: no machine works, nothing is reported missing.

- **Rule:** a side product stands in a pattern only when nothing on the way to that pattern needs it, and never when the network has it without end. Two patterns that would wait for each other count too.
- It still comes back into storage. Only no job counts on it.
- `alone()` in `packs/gtnh/ae2.py` works it out from all patterns in use, `ae_pattern` leaves a product out with a word like `-minecraft:water`. Of about 850 patterns 55 needed it, for 24 recipes.
- Found after large orders had died near the end again and again. GTNH has the same recipes and the same AE2 planning, so its mod has the same word.
