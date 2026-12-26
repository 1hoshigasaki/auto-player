# The wiki: who reads what

Data: `packs/gtnh/wiki.json`. Code: `library.py`. Read on 26 December 2026, wiki of 2.9.

## How it works

**Whoever does a task reads its pages, not the lead.** One full page is up to 135,000 letters. A lead that reads all of them has no room left to think.

1. The map names 1 to 3 pages for each kind of task and for many milestones.
2. The first worker reads them in full and writes a **card**: 3 to 9 facts in own words, 1,400 letters at most.
3. All others get the card with the task. A brief has at most 1,800 letters, whatever happens.
4. A card holds until the page has a new revision. Then the next worker reads the page again.
5. A new age waits until its must-read pages have fresh cards. The whole category of the age is still read, but shared out: a card or a note of any reader counts.
6. When a page contradicts our data, write both with `note`. The source code decides (`settle`).

```
python library.py --pack gtnh brief bees          text for a task: cards, and what to read in full
python library.py --pack gtnh brief hv_nasa 900   the same for a milestone, shorter
python library.py --pack gtnh overview mv         for a lead: titles with one line each
python library.py --pack gtnh due iv              must-read pages without a card ("due iv all": whole category)
python library.py --pack gtnh card "Title" "fact" "fact" "fact" --by NAME
python library.py --pack gtnh unmapped            new pages of the wiki after an update
```

`card` refuses copied text and lists numbers that do not stand on the page, since those are often mistakes. In Python the same names exist: `pages_for`, `brief`, `overview`, `due`, `ready`, `write_card`.

## What is there

- All 540 pages are sorted: 233 in the map with a worth of 1 to 3, the other 307 in groups (after LuV, about the project, outdated, magic, small things).
- 52 cards. Every must-read page from stone to EV has one. IV has 4 and LuV 3 to go.
- Facts marked "Checked in the source" were looked up in code. All others are the word of the wiki.
- The line about a page without a card comes from its first paragraph. For seven pages it is only a guess from the title: Large Molecular Assembler, Circuit Assembly Line, Infusion Altar, Mark of the Falling Tower, Equippable Gear, Long Distance Pipeline, Commands and Configurations.
- The Bee Breeding Guide was read to about 40%, the rest only as headings.

## What our docs miss or say differently

Most important first. "Source" means checked in code, "wiki" or "players" means only said there.

| # | Finding | Checked | What to do |
|---|---|---|---|
| 1 | **The NASA workbench needs 6 nether star plates in HV**, two in each of its three robot arms. `progression.json` lists none and only plans stars for EV. The [wiki](https://wiki.gtnewhorizons.com/wiki/Rockets) counts 9 stars | plates: [source](https://github.com/GTNewHorizons/NewHorizonsCoreMod/blob/2.9.108/src/main/java/com/dreammaster/scripts/ScriptGalaxySpace.java), 9 stars: wiki | Own milestone in HV before the workbench |
| 2 | One star is enough to start: [salis mundus and a null catalyst](https://wiki.gtnewhorizons.com/wiki/Nether_Star) make more. This needs a wand, a crucible and Witchery | wiki | `mv_wand` becomes needed for `hv_nasa`, a Witchery step is missing |
| 3 | A crop leaf and a crushed ore give 4 purified ores in an LV chemical reactor. Plain water is enough, no acid, and distilled water is 4 times as fast. Our ore line has no such step | source (CropsNH 2.0.143) | Add it to the ore line for scarce ores, from LV on |
| 4 | Tungsten can come [from the scheelinium crop](https://wiki.gtnewhorizons.com/wiki/CropsNH) in EV, before the tier 2 rocket. The step ev_tungsten names it | crop and age: source, worth: open | Compare in `ev_tungsten`. It is 16 crosses away |
| 5 | Each player gets a [personal dimension of their own](https://wiki.gtnewhorizons.com/wiki/Personal_Dimension). Biome and ground can never be changed later | wiki | One bot makes the portal for all. Test early that the others can enter and claim there |
| 6 | An industrial farm [must not cross a chunk border](https://wiki.gtnewhorizons.com/wiki/Industrial_Farm) | wiki | Rule for the planner. At 14 long it only just fits into one chunk |
| 7 | AE2 channels do not pass through a hull in the wall of the [clean room](https://wiki.gtnewhorizons.com/wiki/Cleanroom). A wireless connector does it. Exactly one energy hatch | channels: wiki, hatch: [source](https://github.com/GTNewHorizons/GT5-Unofficial/blob/5.09.54.279/src/main/java/gregtech/common/tileentities/machines/multi/MTECleanroom.java) | Note in the layout of the clean room |
| 8 | Each output of a GregTech block loses a bit of power, so a battery buffer feeds less than full amps | players | Plan a third energy hatch where the sum is tight |
| 9 | A full high pressure Railcraft boiler fed with one charcoal every 48 ticks needs 37.5 coke ovens and not 46.6 | players | Try it once, then change the count of ovens |
| 10 | The steam turbine housing of Railcraft makes 200 EU/t from 320 L a tick | players | Compare with GregTech turbines before the LV power house |
| 11 | [Two Moon dungeons](https://wiki.gtnewhorizons.com/wiki/Moon_Travel_Checklist): the second schematic can be traded for the buggy | wiki, quest | Only if the buggy is wanted |
| 12 | The quest for the MV World Accelerator offers a stack of cetane-boosted diesel cells, enough for the first flights | players | Look at the choice before `hv_rocket` |

**Different opinions, not errors**

- Ore before LV: players smelt common ore and grind only the rare one. `gtnh-mining.md` grinds all. Ours gets more metal, theirs saves work. With too few workers use theirs.
- Oil or wood: players prefer oil to benzene up to HV. `gtnh-power.md` and `gtnh-crops.md` have the better sums for our farm.

**Where the wiki is wrong**

- Oil berry table: 1.4 to 1.6 times too high, see `gtnh-crops.md`.
- Large bronze boiler 480 EU/t: about 385.
- Pages that say so themselves are partly old: Renewable Resources, Oxygen Guide.

## The two sheets

- **[Tips & Tricks](https://docs.google.com/spreadsheets/d/1rsB5OOAkFgJ_lzhtVzWZc2aNCSo0e6lRhJG8Po7NZtY/edit)**: very useful. Best tabs: Ore Processing, Steam Power, EBFs 2.9, Petrochem Power 2.9, Misc., Circuits 2.9, Fluid Lines. The best tips are in `wiki.json` under `sheets` and come with the brief of a fitting task. Tabs named 2.8.4 are old. Not read: magic, food, reactors, Tinkers.
- **[Optimal Material Sources](https://docs.google.com/spreadsheets/d/1I9QKTI-RpLQmdOqtCui457Tt4PNjQ9OT7brxcpDpFic/edit)**: made for 2.2.3. Use the order, not the numbers. Oxygen from sugar beets, aluminium from red granite, hydrogen never from water.
