# GTNH: stay alive in armor, in space, in fights

Facts and sources are in `packs/gtnh/survival.json`, the logic in `packs/gtnh/survival.py`. Nothing here was tested in game.

    python packs/gtnh/survival.py goals
    python packs/gtnh/survival.py check moon kit.json     go, or what is missing and why
    python packs/gtnh/survival.py list mars               the whole list, with what to do when something runs out
    python packs/gtnh/survival.py next --age hv table     next armor step

What the kit does not say counts as missing. A guess is no reason to launch.

## Names

| First idea | Right |
|---|---|
| Mechanical armor | Right: Mechanical Armor, from HV |
| Augments for health and food | There are none. Food and hearts come from the Healing Axe, varied meals and heart canisters |
| Wear a spacesuit | Two different things. The Moon needs mask, gear and tanks. The Space Suit is only for pressure, on Venus |
| Oxygen regenerators | No such item. It is a group: Oxygen Collector, Compressor and Bubble Distributor |

## Mechanical Armor

Made in a forming press at HV: 96 stainless steel plates, 24 carbon plates and coolant for all four pieces. In the **Modification Table** goes armor, then frame, then energy core, then augments. Take the augments out before changing frame or core.

| Age | Core | Charge in each piece | Frames, head to feet | Blocks |
|---|---|---|---|---|
| HV | Nano | 1,000,000 EU | medium, light, medium, light | 75% |
| IV | Quantum | 10,000,000 EU | adaptive, nimble, adaptive, nimble | 85% |
| ZPM | Living | 100,000,000 EU | morphic, bulwark, morphic, lightning | 95% |
| UHV | Singularity | Never empty | infinity | 100% |

One point of damage costs 100 EU. An empty piece protects nothing. It charges like an electric tool. It is upgraded, not replaced.

**Order for a bot:**

| Age | Augment | Piece | Slot | Power | Why |
|---|---|---|---|---|---|
| HV | Landing Gear | Boots | Protection | 500 EU a block fallen | Base platform is 60 blocks up. That fall kills. With it: 30,000 EU |
| HV | Optical Brightness Adjuster | Helmet | Utility | 2 EU/t | Night vision |
| HV | Protective Lining | Chest | Protection | None | Full hazmat with one piece |
| HV | Rebreather | Helmet | Protection | 5,000 EU a refill | No drowning. No use in space |
| HV | Item Attractor | Legs | Utility | 8 EU/t with items near | Magnet, 8 blocks |
| HV | Soul Tether | Helmet, legs | Utility | None | Piece stays after a death |
| HV | Apprentice Striders | Boots | Movement | - | Speed, step |
| EV | Jetpack | Chest | Movement | 20 EU/t in flight | Needs tungstensteel, so not in HV |
| IV | Astronaut's Equipment | Legs | Protection | None | Pressure on Venus. One piece is enough |
| IV | Milk Infusion | Helmet | Utility | None | Clears bad effects |
| IV | Heat Dispersion | Legs | Protection | 2 EU/t | Fire and lava do nothing |
| IV | Vectored Jetpack, Inertia Canceling | Chest | Movement | 20 EU/t in flight | Exact flight |
| IV | Knockback resistance, Archmage Striders | Legs, boots | - | - | Dungeons, speed |
| ZPM | Force Field | Chest | Protection | 100,000 EU a point | Stops everything |
| ZPM | Gravitational Control, Eldritch Striders | Chest, boots | Movement | 75 EU/t in flight | Free flight |

Only for some bots: Goggles of Revealing (magic), Bee Pacifier (bees), swim speed. Left out: haste (no room beside the jetpack), cloak, Terrestrial Enhancement (needs Botania).

## Space: checks before a launch

| Check | Why | When it runs out up there |
|---|---|---|
| Rocket tier is high enough | It reaches only planets up to its tier | - |
| Tank 100% full | The way back is in the same tank | Stay at the base. Another bot brings fuel |
| Sky clear over the 3x3 pad | A block in the way destroys the rocket | - |
| Oxygen mask and gear | No armor replaces them | **Sit in the rocket. Nobody needs air in there** |
| 2 tanks worn, 4,000 units in all | 4 light tanks last 30 minutes | Under 1,000: go back. Empty: into the rocket |
| Collector, compressor, distributor, 10 pipes, 64 leaves | Make air on site | LOX canister, or fly home |
| Generator, fuel, batteries | Oxygen machines take batteries or RF, no GT cables | Stop the miners first, keep the oxygen |
| Thermal padding, all 4 pieces | Cold or heat hurts again and again | Go into the bubble |
| Pressure suit (Venus) | Without it dead at once | Never take it off outside |
| Parachute | The way home ends in a fall | Do not fly home without. Ask for one |
| Flight (asteroids) | No ground there | Stay on the rock |
| 16 meals or Healing Axe | Nothing grows there | Fly home while health still fills |
| Full health, weapon | One missed breath costs 10 | Into the closed base |
| 32 glowstone torches | Normal torches go out | - |
| Armor over 80% | Empty armor protects nothing | Charge in the base |
| The bot can land | Hold space until slower than 20 m/s. Over 40 it explodes and the rocket is lost | Ask for a second rocket |
| 12 free slots | The lander gives rocket, fuel and pads back. Take them first | Hopper under the lander |

Without air the damage is 10 at once, 15 after 5 seconds, then more. A bot with 20 health is dead in 5 seconds.

**After landing:** 1. take rocket and pads out of the lander, 2. collector with leaves around it, compressor, distributor, power, 3. light and walls, 4. miners. The Moon has 80 minutes of day, then 80 of night. Land in the day.

## Rockets

| Tier | Age | Goes to | Plates | Schematic from | Fuel |
|---|---|---|---|---|---|
| 1 | HV | Moon | 37 | None | Cetane-boosted diesel or RP-1 |
| 2 | EV | Mars, Phobos, Deimos | 11 | Moon dungeon | The same |
| 3 | IV | Asteroids, Ceres, Callisto, Ganymede, Europa, Ross128b | 38 | Mars dungeon | Dense hydrazine |
| 4 | IV | Io, Mercury, Venus | 13 | Ceres dungeon | Dense hydrazine |
| 5 | LuV | Titan, Enceladus, Miranda, Oberon | 61 | Io dungeon | CN3H7O3 (purple) |

All are built in the NASA Workbench. A schematic is unlocked in its last tab, for that player only.

| Planet | Padding | Special danger | Bring home |
|---|---|---|---|
| Moon | - | Night, meteors | Ilmenite, bauxite, meteoric iron, 512 each of turf, dirt, rock |
| Mars | Tier 1 | Poison vines | Desh, tungstate, bacterial sludge |
| Asteroids | Tier 2 | Void | Naquadah, titanium |
| Callisto, Ganymede | Tier 2 | Cold | Callisto ice, platinum |
| Ceres, Europa | Tier 2 | Radiation, the padding stops it | Schematic; ledox, chrome |
| Io, Mercury | Tier 2 | Radiation | Schematic, iridium; naquadah |
| Venus | Tier 2 and pressure suit | Pressure, heat, lightning | Quantium, rutile |
| Tier 5 moons | Tier 2 | Cold, radiation (not Titan) | Osmium, iridium, naquadah |

**Bosses:** Moon 450 health, Mars 600 (weapons do nothing, hit his TNT back), Ceres 900, Io 1,350 (floor over lava breaks), Enceladus 1,950. Do not leave the room, or the boss comes back at full health.

## Proposals for other files

Only proposals. Not written there.

**`progression.json`:**

| Age | id | title | needs | gate |
|---|---|---|---|---|
| hv | hv_armor | Mechanical Armor with Landing Gear for each bot | hv_assembler, hv_ev_circuit | false |
| ev | ev_jetpack | Jetpack augment | hv_armor, ev_tungstensteel | false |
| iv | iv_armor | Quantum core, IV frames, fire protection | ev_jetpack, iv_parts | false |

`hv_moon` should also need `hv_armor`. `iv_rocket4` should also need `iv_armor`, for the pressure on Venus.

**`tasks.json`**, new kinds: `space_trip` (first step: `survival.py check`, stop when it says no), `space_base`, `dungeon`, `armor_upgrade` (step from `survival.py next`), `charge_armor`.

**`packs/gtnh.json`**, new rule: `{"id": "launch", "what": "No launch, ritual or boss without a go", "how": "survival.py check GOAL KIT has to say go. Everything unknown counts as missing"}`

## Bot commands

None of these has run in the game: `wear`, `doff`, `vitals`, `launch`, `land`, `unload`, `refuel`, `board`, `modify`, `strip`, `augment`, `charge`. See [gtnh-bridge.md](gtnh-bridge.md).
`survival.kit(vitals, items)` turns the answer of `vitals` into a kit. **Still missing:** flying with the jetpack.

## Not verified

- That lack of air goes through armor. We assume yes.
- Whether the walking code of our bot copes with Striders and jetpack.
- Fuel use above tier 1.
- Recipes of the magnet, milk, striders and goggles augments.
- The quest says 8 min 20 s for a light tank, the code gives 7 min 30 s. We use the code.
- 60 blocks for the platform is a rough number.
