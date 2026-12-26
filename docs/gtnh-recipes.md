# Recipe planner for any GregTech pack

Code: `packs/gtnh/recipes.py`. Choices: `packs/gtnh/recipes.json`. It answers: how do I make N of a thing from what I have, in which order, from which raw material, and why like this. It only plans. Nothing calls it yet, and it was **never used in a game**.

There are no item names in the code. Each pack has a profile in the JSON file with patterns for raw material, tools, breaking machines and so on. `modern` is the current pack, `gt5` is GTNH, `lines` is our hand-made `lines.json`. The profile is found from the recipe types.

## Use

```
python packs/gtnh/recipes.py EXPORT plan gtceu:good_integrated_circuit=16 --tier mv
python packs/gtnh/recipes.py EXPORT plan ITEM=N --tier hv --have ITEM=N --machine bender=lv macerator=mv --allow cleanroom --hands 3
python packs/gtnh/recipes.py EXPORT ways ITEM --tier lv
python packs/gtnh/recipes.py ages
```

```python
planner=Planner(Book.load(path),"mv",machines={"gtceu:bender":{"tier":"mv","count":2},"gtceu:electric_blast_furnace":{"tier":"mv","heat":2701}},allow=["cleanroom"])
plan=planner.plan({"gtceu:good_integrated_circuit":16},have={"minecraft:iron_ingot":40})
plan.jobs, plan.groups, plan.shopping, plan.missing, plan.left
found,rest=plan.ores()   # found goes straight into ores.trips
```

`EXPORT` is what `/api/recipes` gives, plain or gzip. It is read piece by piece.

- **Name the machines.** Without `machines` it assumes one of every kind at the tier, also machines that come much later. `--without KIND` takes one out.
- When a machine gets planned, take it out with `--without`, or the plan may use the machine to build itself. For the current pack it warns. In 1.7.10 machine numbers and recipe types have nothing in common, so there it cannot.

## How it decides

1. Everything gets a cost in seconds of a worker: raw material, machine time (a tenth, because machines run alone), power, crafts by hand, walking to load a machine. All prices are in `recipes.json` and are our own judgement.
2. Cheapest things are settled first. A recipe counts once all its ingredients are settled, so nothing can lead back to itself. A second round looks for cheaper ways and refuses each one that would need its own product.
3. What works with the machines that are there always wins. Next come recipes with a missing machine or condition, last things without a known source. Both are listed in `missing`.
4. Each amount is counted once for all users together. By-products replace work where they come in time.
5. Things that come back go round: empty cells, acids, and salts from which a metal is won back. Only the first load is bought (`circulate`). The part of it in `first` has to come from outside. Plan that on its own.
6. Jobs are cut into loads by stack size and tank. A last load that is three quarters full gets filled. Jobs with the same `group` number do not wait for each other. `start` and `end` assume that each kind of machine does one job at a time.

| Case | Rule |
|---|---|
| Damage 32767 | Fits every damage of that item that the export knows |
| No damage number (1.7.10) | Means 0 |
| Ore names | A machine takes every item with the same ore name of the prefixes in `same`. A workbench only takes what the recipe lists. Not checked in the game |
| Chance 0 | Has to be there, stays. Circuit numbers are only a setting |
| Other chances | Averages. The job says `average: true`. Plan some spare |
| NBT marks (1.7.10) | An ingredient without a mark takes the item with any mark. With a mark, or in `nbts`, only that one. Switch: `any_mark` in the profile. Off in the modern pack, so a filled cell is no empty one |
| A goal or a thing in stock without its mark | Counts as the marked thing that is cheapest to make, when the plain one has no recipe |
| Diamond tools | `{"material": "Diamond"}` in `ban`. Such a tool is neither made nor used, even when one lies in the chest |
| Hand tools | Last `uses` crafts, as the export says, else 64, a guess. The tool with the lowest price for each craft wins |
| What stays after a craft | `keeps` from the export, else the short list `returns`. If a recipe takes several things, it depends on the one that is picked |
| Stack size | `max` from the export, else the list `stack`, else 64 |
| Taking things apart | Macerator, arc furnace, extractor and unpacker only for raw material, ingots, gems, dusts and plants. Never for machines or parts |
| Blast furnace | Two energy hatches carry it one tier up |

## What was tested

`python -m unittest discover -s packs/gtnh/tests -p "test_recipes.py"`: 35 tests, all pass.

- A replay does the jobs in the order of their start times with only the shopping list and fails if anything is short. It ran on 40 random packs, the made-up 1.7.10 exports, the ages below and the products of the real catalogue.
- Real catalogue of the current pack (42,830 recipes): electric blast furnace, good and advanced integrated circuit, stainless steel, LV, HV and IV hull, and an IV assembler with a quantum mainframe in one plan. These tests are skipped when the file is not there (`AUTOPLAYER_CATALOGUE`, else `cat.json` in the temp folder).
- Titanium agrees with `lines.py`, which solves the same loop as equations: rutile and carbon within 2 percent, no ruby.
- NBT marks: a crafted wrench with a mark, a banned diamond wrench, a steel one that lasts longer, a bucket that stays, charged and empty cells.
- With one rule at a time broken on purpose, 15 of 16 changes made a test fail. The last one only changed the order of the search. A later round corrects that.

Speed on this PC: load 1.5 to 2.3 s, costs for one tier 0.8 to 1.4 s, then 0.1 to 0.5 s for each plan. An IV mainframe is 278 jobs. Peak memory 74 MB.

## Raw material for each age

This has to **wait for the real export**. The hand-made book knows 379 recipes and none for machines, hulls, coils, casings, wires or foils, and those are most of `progression.json`. What it can answer is a lower bound. Main lines from `recipes.py ages` (run it again, `lines.json` still changes):

| Age | Covered | Raw material | Not covered |
|---|---|---|---|
| Stone | 72 iron | 72 iron | 23 entries |
| Steam | 8 steel, 40 rubber bars, 400 clay dust, 80 sulfur | 32 coal, 42 resin, 120 sulfur, 400 clay dust, 8 iron | 33, gypsum and calcite have no steam way in the book |
| LV | 8 buckets of lubricant | 16,000 L oil | 44, aluminium and diodes need MV steps in the book |
| MV | 648 stainless steel, 40 advanced circuits, 1000 plastic and more | 1,989 pyrolusite, 1,536 silica, 1,150 carbon, 1,088 clay dust, 403 iron, 280 chromite, 72 nickel | 27, and 14 kinds of wires, foils and other parts |
| HV | 272 titanium, 256,000 L chlorine, 124 PTFE | 1,696 crushed bauxite, 784 salt, 676 carbon, 27,000 L oil | 52 |
| EV | 1,024 titanium, 582 tungstensteel, 1,125 epoxid | 6,144 crushed bauxite, 2,142 tungstate, 2,221 carbon, 1,170 platinum powder, 1.1 million L oil | 48 |
| IV | 8 quantum processors, 4 quantum assemblies, 15 fiber boards | 384 pyrolusite, 307 carbon, 208 logs, 64,200 L radon | 35, and 9 kinds of parts |

LV had a gap between our two files. It is closed: `lines.json` now has `aluminium_early` (brick dust in an LV electrolyzer) and `diodes_early` (gallium arsenide and glass), both read in the core mod source. Run `recipes.py ages` again for the table above.

## Known gaps

- The marks of the 1.7.10 bridge were only tested with a made-up export. If the material of a tool is missing, the ban cannot see it. Tinkers' Construct gives no material, so its diamond tools are not refused.
- When a tool in the bag is named without its mark, the plan assumes 64 crafts and cannot see its metal.
- Some mods look at the NBT in a workbench. The export cannot tell, so such a recipe may take the wrong variant.
- The tank size of 16,000 L is a guess. The current pack exports no stack sizes, tool uses or leftovers, so there our lists count.
- The current pack does not export the heat of the blast furnace. Such machines are listed in `heat_unknown`.
- Item names in the profile `gt5` are from memory (empty cell, programmed circuit, resin). Machine types come from [RecipeMaps.java](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/recipe/RecipeMaps.java), prefixes from [OrePrefixes.java](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/enums/OrePrefixes.java), tools from [ToolDictNames.java](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/api/enums/ToolDictNames.java). The end of the first file was not read, so check the name of the disassembler.
- By-products do not lower the cost of a recipe while it is chosen, only the amounts afterwards. So the plan is good, not proven best.
- Small orders leave a lot over, because one run of a chemical step gives 1000 L and more.
- It does not know that a machine blocks when an output tank is full. `lines.py` has the rules for what may be thrown away.

## When the real export is there

1. `recipes.py EXPORT ways` for a plate, an ingot, a cable and a circuit. Compare with NEI.
2. Look at `missing.unknown` of a large plan. What stands there and can be mined or grown belongs into `raw`.
3. Correct prices, tool uses and tank size with measured values.
4. Give the items of `progression.json` to `plan` by their ID instead of the table `ages.goods`.
