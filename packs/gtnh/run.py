"""Keeps a GTNH run going: looks at the world, works out what is next, and puts it into the office as tasks that any worker can take.

    python packs/gtnh/run.py --ports 8791,8792,8793      run until stopped. The same command goes on after a crash
    python packs/gtnh/run.py --once                      one look, then stop
    python packs/gtnh/run.py status                      the last status line
    python packs/gtnh/run.py brief build_plot | lead     what a worker with this kind of task, or the lead, is told
    python packs/gtnh/run.py team                        the planned team with roles and commands. Starts nothing
    python packs/gtnh/run.py allowed Worker-1 as Worker-1 take 3      whether this worker may use this command

It decides nothing about the way: progression.py knows the order, steer.py what holds an order up, roster.py who does what, office.py who said
what. The step to the next age opens only when the gates, the checklist and the rule "ready" of packs/gtnh.json are all met, and each thing that
is missing for it becomes a task. Everything is saved after each look, with a copy every half hour for the case that a backup of the world is loaded.

Nothing that a model, a player or a page wrote is ever run. A result is text for people, or JSON of one fixed form.
"""
from collections import Counter
from pathlib import Path
import argparse, importlib.util, json, math, os, re, sqlite3, sys, time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
import library
from deaths import Deaths
from office import GENERAL, Office, PERSON, Refused, home
from rollback import Rollback


def _load(name):
    spec = importlib.util.spec_from_file_location("gtnh_" + name, HERE / f"{name}.py")
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


steer, roster, progression, survival, home, farm, gear, sources = (_load(n) for n in ("steer", "roster", "progression", "survival", "home", "farm", "gear", "sources"))
SIDE = {"crops": [dict(id=g["crop"], age=g["age"].lower(), do=f"Breed {g['crop']} to full values. {g['why']}") for g in farm.DATA["goals"]], **{k: v for k, v in json.loads((HERE / "magic.json").read_text(encoding="utf-8"))["plan"].items() if isinstance(v, list)}}
NUCLEAR = json.loads((HERE / "nuclear.json").read_text(encoding="utf-8"))["keeper"]
PACK, TASKS, FACTS = library.profile("gtnh"), json.loads((HERE / "tasks.json").read_text(encoding="utf-8")), steer.FACTS
KINDS, WAYS, RULES = TASKS["kinds"], TASKS["milestones"], {r["id"]: r for r in PACK["rules"]}
READY = RULES["ready"]["test"]
NAME, ROOM = "Steering", "work"
AGAIN = (60, 480)  # Minutes until something that failed twice is tried again: the first time, and the most.
TOLD = 720  # Minutes before the lead hears the same thing again.
COPY, COPIES = 30, 30  # Minutes between two copies of the state, and how many stay. The backups of the world go back 10 hours.
LATE = 60  # Minutes. A visit to a bank that is later than this counts as a line that waits for a hand.
FRESH = 3600  # Seconds that an answer of vitals counts.
DULL = 2  # Times without progress until a worker only gets standing work, as long as others are there.
DEEP = 4  # Orders for things that are missing for things that are missing.
number = steer.number


def key(name):
    """Goods by the names of lines.json, whatever the game shows: "Steel Ingot" is steel_ingot."""
    k = re.sub(r"\W+", "_", str(name).lower()).strip("_")
    return {"tpv_alloy_ingot": "tpv_ingot"}.get(k, k)


class Bridge:
    """What a run wants to know about the world. All of it may be missing, and what is missing counts as not known.

    bots: {name: {pos, dim, made, tools: [names], kit: {wears, carries, state} for survival.py, armor: [steps done]}}
    lines, power, cpu, loaded: as in Steer.step        machines: {machine: {count, volts or hatches, coil}}
    stock: {good: count}      storage: (free slots, all slots)      blocks: {block: count}      gauges: {"power made": 128, "reactor alarm": 1}
    seeds: [crops that are in the seed store]
    unseen: [[x, z]] where somebody has to stand once, so that the count is whole
    fuel, rigs: as in Steer.keeper                     deaths: rows as in deaths.jsonl"""
    def look(self): return {}


class Clients(Bridge):
    """The bots of this PC by their ports. Reads /state, and once a minute the bots count the planned base in parts (census in docs/gtnh-bridge.md).
    home is [x, z] and comes from the run: a block of the first corridor chunk of base.py, as in base.py labels --at. Without it nothing is counted.

    The last look at each chunk is kept, so parts may overlap and nothing counts twice. Each field needs the chunks where base.json plans such things, the
    land around home, and every chunk where such a thing was seen. One of them never seen or too old: the field is missing, never too low. A chunk that is
    not loaded stands still, so its last look stays true as long as somebody keeps asking. One walk along the corridor therefore opens all fields for good.
    unseen: [[x, z]] where somebody has to stand once for that.

    Never known, so always left out: water and steam made, runs of single machines, goods a machine waits for, crafting CPUs, ore left under a rig."""
    EVERY, RANGE, NEAR, OLD = 60, 160, 4, 600  # Seconds between two rounds, blocks to each side, chunks around home, seconds until a look is too old.
    WATCH, FILLED = 600, .05  # Seconds until the use of a fuel is believed, and the share of the tanks that somebody must have filled in.
    WIDE, SIGHT = 2 * (RANGE // 16) + 1, 9  # Chunks of one part, and chunks that a walker surely sees at view distance 8.
    # Where base.json plans what a field counts. A machine that is not here may stand anywhere.
    PLAN = dict(stock=("chest_wall", "me_core", "crafting_cpu"), power=("generator_row", "large_turbine", "large_gas_turbine", "combustion_engine", "xl_steam_turbine"), stored=("buffer_row", "supercapacitor"),
                fuel=("generator_row", "large_turbine", "large_gas_turbine", "combustion_engine", "xl_steam_turbine", "tank_row", "chem_tank_row", "fuel_tank_row"), single=("machine_row", "cell_row"),
                bricked_blast_furnace=("bbf",), electric_blast_furnace=("ebf",), large_chemical_reactor=("chemical_reactor",), coke_oven=("coke_oven", "coke_bank"),
                **{k: (k,) for k in ("distillation_tower", "vacuum_freezer", "pyrolyse_oven", "oil_cracker", "implosion_compressor", "alloy_blast_smelter", "chemical_plant")})
    # The names of the game for the machines of lines.json. Single machines by their meta name, multiblocks by their class.
    KIND = {**{"basicmachine." + k: v for k, v in dict(chemicalreactor="chemical_reactor", mixer="mixer", electrolyzer="electrolyzer", centrifuge="centrifuge", arcfurnace="arc_furnace", chemicalbath="chemical_bath", autoclave="autoclave",
                hammer="forge_hammer", cutter="cutting_machine", laserengraver="laser_engraver", distillery="distillery", fluidextractor="fluid_extractor", fluidheater="fluid_heater", alloysmelter="alloy_smelter", sifter="sifter", assembler="assembler",
                circuitassembler="circuit_assembler", macerator="macerator", brewery="brewery", orewasher="ore_washer", e_furnace="furnace", compressor="compressor", fluidsolidifier="fluid_solidifier", thermalcentrifuge="thermal_centrifuge",
                electromagneticseparator="electromagnetic_separator").items()}, "machine.dehydrator": "chemical_dehydrator",
            **{"MTE" + k: v for k, v in dict(BrickedBlastFurnace="bricked_blast_furnace", ElectricBlastFurnace="electric_blast_furnace", LargeChemicalReactor="large_chemical_reactor", DistillationTower="distillation_tower", VacuumFreezer="vacuum_freezer",
                PyrolyseOven="pyrolyse_oven", OilCracker="oil_cracker", CokeOven="coke_oven", ImplosionCompressor="implosion_compressor", AlloyBlastSmelter="alloy_blast_smelter", Digester="digester", DissolutionTank="dissolution_tank",
                NeutronActivator="neutron_activator", ChemicalPlant="chemical_plant").items()}}

    SINGLE = {v for k, v in KIND.items() if not k.startswith("MTE")}

    def __init__(self, ports, deaths=None):
        from client import Bridge as Client
        self.clients, self.file, self.told = {n: Client(p) for n, p in ports.items()}, deaths, {}
        self.home, self.asked, self.time, self.odd = None, 0, None, False  # When the last round was, the clock of the world, and whether AE2 could not be read.
        self.chunks = {}  # The last look at each chunk: {(x, z): (time, loaded, row of the census)}. A network has its own time in t.
        plan = _load("base").plan()
        self.length, plots = plan["length"] // 16, [q for q in plan["plots"] if not q["reserve"]]
        self.places = {k: {tuple(h) for q in plots if any(m["key"] in keys for m in q["slots"]) for h in q["chunks"]} for k, keys in self.PLAN.items()}
        self.places["all"] = {tuple(h) for q in plots for h in q["chunks"]} | {(x, 0) for x in range(self.length)}
        self.runs, self.made, self.tanks = {}, {}, {}  # Runs and recipe of each multiblock, runs of each line, and looks at each fuel.
        self.recipes = json.loads((HERE / "lines.json").read_text(encoding="utf-8"))["recipes"]
        self.hot = json.loads((HERE / "nuclear.json").read_text(encoding="utf-8"))["reactor"]["stop_heat"]

    def look(self):
        bots, can = {}, {}
        for name, c in self.clients.items():
            try: s = c.state()
            except (OSError, ValueError): continue  # This one is not there. The others are.
            if s.get("status") != "ready" or "pos" not in s: continue
            if str(s.get("dimension", "0")) == "0" and "gameTime" in s:
                if self.time is not None and s["gameTime"] < self.time - 1200: self.chunks, self.tanks = {}, {}  # A backup of the world was loaded. What we saw is gone.
                self.time = s["gameTime"]
            shown = [str(i.get("name", "")).lower() for i in s.get("items", [])]
            r = s.get("result") or {}
            if r.get("action") == "vitals" and r.get("ok"): self.told[name] = (time.time(), r["data"])  # The worker asked for it. We only listen, a command of ours could cross one of its own.
            at, vitals = self.told.get(name, (0, None))
            bots[name] = dict(gear=[i["tool"] for i in s.get("items", ()) if isinstance(i.get("tool"), dict)], pos=s["pos"], dim={"0": "home"}.get(str(s.get("dimension", "0")), str(s.get("dimension", "0"))), tools=[t for t, n in WAYS["tools"]["names"].items() if any(re.search(n, x) for x in shown)], **({"kit": survival.kit(vitals, s.get("items", ()))} if vitals and time.time() - at < FRESH else {}))
            if "census" in s.get("features", ()) and bots[name]["dim"] == "home": can[name] = s["pos"]
        rows = []
        if self.file and Path(self.file).exists():
            for line in Path(self.file).read_text(encoding="utf-8", errors="replace").splitlines():
                try: rows.append(json.loads(line))
                except ValueError: pass  # Half written. Next time.
        return dict(self.survey(can, time.time()), bots=bots, deaths=rows)

    def survey(self, can, now):
        """One round over the parts when it is time, and what is known now. can: {bot: place} of those who may count. It has its own way through the bridge, so no worker notices."""
        if not self.home: return {}
        x, z = (round(v) // 16 for v in self.home)
        if can and now - self.asked >= self.EVERY:
            can, bad = dict(can), 0
            self.asked, odd = now, False
            for k in range(math.ceil((self.length + self.NEAR) / self.WIDE)):
                at = (16 * (x - self.NEAR + self.WIDE * k + self.WIDE // 2) + 8, 0, 16 * z + 8)
                while can and bad < 2:  # Any bot in this world can ask for any part, the nearest one comes first. Who does not answer is left alone for this round.
                    name = min(can, key=lambda n: max(abs(can[n][0] - at[0]), abs(can[n][2] - at[2])))
                    try: seen = self.clients[name].census(self.RANGE, at)
                    except (OSError, ValueError): del can[name]; bad += 1
                    else:
                        self.take(seen, at, now)
                        odd = odd or any(f.startswith("AE2") for f in seen.get("failed", ()))
                        break
            self.odd = odd
        return self.facts(now, (x, z))

    def take(self, seen, at, now):
        """Put one count into the chunks. Dark ones keep their last look, and it stays young when it was not old already."""
        dark, rows, half = {tuple(c) for c in seen["dark"]}, {tuple(r["at"]): r for r in seen["chunks"]}, self.WIDE // 2
        for c in ((at[0] // 16 + a, at[2] // 16 + b) for a in range(-half, half + 1) for b in range(-half, half + 1)):
            t, _, row = self.chunks.get(c, (-math.inf, False, {}))
            net = row.get("network")
            if net and now - net["t"] <= self.OLD: net = {**net, "t": now}
            if c in dark:
                if now - t <= self.OLD: self.chunks[c] = (now, False, {**row, **({"network": net} if net else {})})
                continue
            row = dict(rows.get(c, {}))
            if "network" in row: row["network"] = {**row["network"], "t": now}
            if net and any(tuple(o) in dark for o in net["stores"]): row["network"] = net  # Some of its drives are not loaded, so what it says now is too low.
            self.chunks[c] = (now, True, row)

    def facts(self, now, corner):
        """What the chunks say, in the words of Bridge. A field that a chunk could change that nobody knows is left out."""
        good = {c for c, (t, _, _) in self.chunks.items() if now - t <= self.OLD}
        near = {(corner[0] + a, corner[1] + b) for a in range(-self.NEAR, self.NEAR + 1) for b in range(-self.NEAR, self.NEAR + 1)}
        area = lambda what: near | {(corner[0] + a, corner[1] + b) for a, b in self.places.get(what, self.places["all"])}
        old = [row for c, (_, _, row) in self.chunks.items() if c not in good]
        sure = lambda what, there: area(what) <= good and not any(there(row) for row in old)
        rows = [self.chunks[c][2] for c in sorted(good)]
        machines, total = [m for row in rows for m in row.get("machines", ())], lambda k, n: sum(row[k][n] for row in rows if k in row)
        out = dict(gauges={}, seeds=sorted({s.rpartition(":")[2] for row in rows for s in row.get("seeds", ())}),  # What was seen is there. These two and a hot reactor need no whole view.
                   rigs=[dict(name=f"rig at {' '.join(map(str, m['at']))}", left=0, rate=1, at=m["at"]) for m in machines if m.get("empty")])  # Only one that is done. A rig knows no more than the ore of its layer or chunk.
        if sure("all", lambda row: row.get("blocks")): out["blocks"] = dict(sum((Counter(row.get("blocks", {})) for row in rows), Counter()))
        kind = lambda m: self.KIND.get(m["kind"])
        plan = lambda m: "single" if m in self.SINGLE else m
        known = {m for m in set(self.KIND.values()) if sure(plan(m), lambda row: any(kind(x) == m for x in row.get("machines", ())))}
        out["machines"] = {m: v for m, v in self.banks(machines).items() if m in known}
        still = {kind(m) for c in good if not self.chunks[c][1] for m in self.chunks[c][2].get("machines", ())}  # A machine that is not loaded does not work, and nobody should ask why.
        out["lines"] = {n: l for n, l in self.work(machines).items() if self.recipes[n]["machine"] in known - still}
        if total("power", "plants"):
            if sure("power", lambda row: row.get("power", {}).get("plants")): out["gauges"]["power made"] = total("power", "full")
            if sure("all", lambda row: "power" in row): out["power"] = dict(supply=total("power", "full"), draw=total("power", "drawn"))
        if any("stored" in row for row in rows) and sure("stored", lambda row: "stored" in row): out["gauges"]["power stored"] = total("stored", 0)
        reactors = [r for row in rows for r in row.get("reactors", ())]
        hot = any(r["heat"] >= self.hot for r in reactors)
        if hot or reactors and not any("reactors" in row for row in old): out["gauges"]["reactor alarm"] = int(hot)
        out["fuel"] = self.fuel(good, now) if sure("fuel", lambda row: "tanks" in row) else self.tanks.clear() or []
        out.update(self.store(now, area("stock"), {(corner[0] + a, corner[1] + b) for a, b in self.places["stock"]}, good))
        lost = {c[0] for c in area("all") - good}
        out["unseen"] = [[16 * (x + self.SIGHT // 2) + 8, 16 * corner[1] + 8] for x in range(corner[0] - self.NEAR, corner[0] + self.length, self.SIGHT) if lost & set(range(x, x + self.SIGHT))]
        return out

    def store(self, now, area, hall, good):
        """Stock and storage. A network counts once, and alone, because chests may hang on it. Without one only chests in the planned storage and around home count: others are buffers of machines."""
        nets = [(row["network"]["nodes"], row["network"]["t"], c) for c, (_, _, row) in self.chunks.items() if "network" in row]
        at = max(nets)[2] if nets else None  # The others are the same one seen before, or small ones that feed machines.
        if self.odd or not (hall if at in hall else area) <= good: return {}  # A network in its planned hall is the one. Then the land around home does not matter.
        if nets:
            best = self.chunks[at][2]["network"]
            if not best["powered"] or now - best["t"] > self.OLD: return {}
            goods, slots = [best["stock"]], [best["slots"]] if "slots" in best else []
        else:
            rows = [self.chunks[c][2] for c in area]
            goods, slots = [row["stock"] for row in rows if "stock" in row], [row["slots"] for row in rows if "slots" in row]
        stock = Counter()
        for g in goods:
            for name, n in g.items(): stock[key(name)] += n
        for k in list(stock):  # The game says sheet for plates of plastic, and HSS-S for hsss. Both names go in, both are asked for.
            other = re.sub(r"_sheet$", "_plate", k.replace("hss_s_", "hsss_").replace("hss_g_", "hssg_"))
            if other not in stock: stock[other] = stock[k]
        return dict(stock=dict(stock), **({"storage": tuple(map(sum, zip(*slots)))} if slots else {}))

    def banks(self, rows):
        """{machine: {count, volts or hatches, coil}}. Where they differ, the most common kind stands for all, and of two the weaker."""
        kinds, tier = {}, steer.power.tier_of
        for m in rows:
            if m["kind"] in self.KIND and m.get("formed", True): kinds.setdefault(self.KIND[m["kind"]], Counter())[tuple(sorted(m.get("hatches", ()))), m.get("volts", 0), m.get("coil", 0)] += 1
        out = {}
        for name, k in kinds.items():
            hatches, volts, coil = max(k, key=lambda x: (k[x], -sum(x[0]), -x[1], -x[2]))
            coils = [c for c, d in steer.power.DATA["coils"].items() if d["heat"] == coil]
            out[name] = dict(count=sum(k.values()), **({"hatches": [tier(v) for v in hatches]} if hatches else {}), **({"volts": volts} if volts else {}), **({"coil": coils[0]} if coils else {}))
        return out

    def recipe(self, machine, makes):
        """The one recipe of lines.json that makes this. More than one, or none, is nothing."""
        got = {key(m) for m in makes}
        fits = [n for n, r in self.recipes.items() if got and r["machine"] == machine and got <= set(r["out"])]
        same = [n for n in fits if got == set(self.recipes[n]["out"])] or fits
        return same[0] if len(same) == 1 else None

    def work(self, rows):
        """{line: {runs, working, count, waits}} of the multiblocks. Only they count their runs. A run belongs to what the machine made when it was last seen at work."""
        count, busy, low = Counter(), Counter(), set()
        for m in rows:
            machine = self.KIND.get(m["kind"])
            if not machine or not m.get("formed", True) or "runs" not in m: continue
            count[machine] += 1
            at = tuple(m["at"])
            runs, line = self.runs.get(at, (m["runs"], None))
            line = self.recipe(machine, m["makes"]) if m["makes"] else line
            self.runs[at] = (m["runs"], line)
            if not line: continue
            self.made[line] = self.made.get(line, 0) + max(0, m["runs"] - runs)
            busy[line] += m["busy"]
            if m.get("low"): low.add(line)
        return {n: dict(runs=r, working=busy[n], count=count[self.recipes[n]["machine"]], waits=["power"] if n in low else []) for n, r in self.made.items() if count[self.recipes[n]["machine"]]}

    def fuel(self, good, now):
        """[{name, litres, rate, capacity}] of what the generators burn, with the rate that the tanks really fell since somebody last filled them. Only while all of them are loaded, else they stand still."""
        out, chunks = [], [self.chunks[c] for c in good]
        burns = {m["burns"] for _, _, row in chunks for m in row.get("machines", ()) if "burns" in m}
        for name in set(self.tanks) - burns: del self.tanks[name]
        for name in sorted(burns):
            here = [(live, row["tanks"][name]) for _, live, row in chunks if name in row.get("tanks", {})]
            if not here or not all(live for live, _ in here):
                self.tanks.pop(name, None)
                continue
            litres, room = map(sum, zip(*(t for _, t in here)))
            looks = self.tanks.setdefault(name, [])
            if looks and (litres - looks[-1][1] > self.FILLED * room or room != looks[-1][2]): looks.clear()
            if not looks or self.asked > looks[-1][0]: looks.append((self.asked, litres, room))
            del looks[:-120]
            seconds = looks[-1][0] - looks[0][0]
            rate = (looks[0][1] - litres) / seconds if seconds >= self.WATCH else 0
            if rate > 0: out.append(dict(name=name, litres=litres, rate=rate, capacity=room))
        return out


def site(text):
    """The place in a result, or nothing. Only this one form counts."""
    try: d = json.loads(text)
    except ValueError: return None
    num = lambda v: type(v) in (int, float) and math.isfinite(v)
    if not isinstance(d, dict) or not isinstance(d.get("at"), list) or len(d["at"]) != 2 or not all(map(num, d["at"])): return None
    g = d.get("ground")
    if not isinstance(g, dict) or not all(num(g.get(k)) for k in ("humidity", "same", "water")) or not isinstance(g.get("rain"), bool): return None
    ground = dict({k: g[k] for k in ("humidity", "same", "water", "rain")}, biome=str(g.get("biome", "?"))[:40], **({"rough": g["rough"]} if num(g.get("rough")) else {}))
    ores = d.get("ores") if isinstance(d.get("ores"), list) else []
    return dict(at=d["at"], ground=ground, oil=d["oil"] if num(d.get("oil")) else None, ores=[str(o)[:40] for o in ores[:20]])


def rules(kind):
    """The rules of the pack that belong to this kind of work, or to the lead."""
    return [f"{r['what']}. {r['how']}" for r in PACK["rules"] if kind in r["for"] or kind != "lead" and "all" in r["for"]]


LIB = None


def wiki(kind, step=None):
    """What library.py says for this step, or for the kind: cards of the wiki, and pages that somebody still has to read. Never goes online."""
    global LIB
    try:
        LIB = LIB or library.Library(PACK["id"], offline=True)
        return LIB.brief(step if step in LIB.map.get("milestones", {}) else kind)
    except (ValueError, OSError, sqlite3.Error) as e: return f"No word from the library now ({type(e).__name__}). Ask it again: library.py brief {kind}"


def brief(kind, **more):
    k = KINDS[kind]
    return {**{f: k[f] for f in ("inputs", "food", "armour", "steps", "danger", "done")}, "rules": rules(kind), "wiki": wiki(kind, (more.get("step") or {}).get("id")), **more,
            "end": "take it, then finish with what you got. Cannot do it? back NUMBER WHY {\"made\":n,\"lacks\":{\"Iron Ingot\":300}}, and what is missing gets ordered"}


def allowed(who, words):
    """Whether a worker or the lead may use this command, by its role in tasks.json. Words are a list, never a line for a shell.
    office.py begins with as NAME, client.py with --port, library.py with --pack. The lead also has deaths and rollback, but no bot."""
    roles = TASKS["team"]["roles"]
    w = next((w for w in roles["workers"] if w["name"] == who), None)
    lead = who == roles["lead"]["name"]
    if not (w or lead) or not words or not all(isinstance(x, str) and len(x) <= 4000 for x in words): return False
    sets = roles["lead"]["commands"] if lead else {s: roles["commands"][s] for s in roles["roles"][w["role"]]["commands"]}
    if words[0] == "as": return len(words) > 2 and words[1] == who and words[2] in sets["office"]  # Nobody speaks for somebody else.
    if words[0] == "--pack":  # Library.py takes options from any place, also a file to read. So none may stand there but the own name at the end.
        if len(words) < 4 or words[1] != PACK["id"] or words[2] not in sets.get("library", ()): return False
        rest = words[3:]
        writes = words[2] == "learned" or words[2] == "card" and len(rest) > 1
        if writes:
            if rest[-2:] != ["--by", who]: return False
            rest = rest[:-2]
        return bool(rest) and not any(x.startswith("--") for x in rest)
    if words[0] == "sources":  # The good and the way are names, the last word is JSON that sources.py reads as numbers.
        return lead and len(words) > 1 and words[1] in sets["sources"] and len(words) == {"compare": 3, "note": 5, "hints": 3}.get(words[1], len(words)) and len(words) <= 5
    if words[0] in ("deaths", "rollback"): return lead and len(words) > 1 and words[1] in sets[words[0]] and (len(words) == 5 and words[2].isdigit() and words[3] == who if words[1] == "learn" else len(words) == 2)
    return bool(w) and words[0] == "--port" and len(words) > 2 and words[1] == str(w["port"]) and words[2] in {c for s in sets if s not in ("office", "library") for c in sets[s]}


class Run:
    KEEP = ("born", "age", "done", "settling", "posts", "sites", "home", "seen", "told", "sleep", "loads", "gave", "confirmed", "tries", "armor", "copied", "fetched", "looked", "dull", "side", "owed", "cared", "reviewed")

    def __init__(self, office, bridge, folder, clock=time.time, lead=None, name=NAME, log=None, facts=FACTS):
        self.office, self.bridge, self.folder, self.clock, self.name, self.facts = office, bridge, Path(folder), clock, name, facts
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lead = lead if lead and office.one("SELECT 1 FROM agent WHERE name=?", lead) else None
        office.join(name, self.lead or PERSON, "foreman", ["order"], "program")
        office.channel(ROOM, "Every task of the run")
        self.cases, self.rolls = Deaths(office), Rollback(office)
        self.plan, self.book = progression.load(), json.loads((HERE / "lines.json").read_text(encoding="utf-8"))
        self.log, self.world, self.trouble, self.line = log, {}, [], ""
        self.open_cases, self.there, self.effects, self.blocked, self.stock = self.cases.open(), set(), [], [], None
        self.asked = {}
        self.walked = -1e9  # When somebody was last sent along the base.
        self.looked, self.dull = 0, {}  # When we looked last, and how often a worker got nowhere since it finished something.
        self.born, self.age, self.done, self.settling, self.posts = clock(), self.plan.order[0], {}, {}, {}
        self.sites, self.home, self.seen, self.told, self.sleep = [], None, {}, {}, {}
        self.loads = max([c["id"] for c in self.rolls.cases()], default=0)
        self.gave, self.confirmed, self.tries, self.armor, self.copied, self.fetched = {}, {}, {}, {}, None, {}
        self.side, self.owed, self.cared, self.reviewed = [], {}, {}, []  # Steps of side lines that are done, tools on order, when each last looked after its tools, ages that the lead went through.
        self.roster = roster.Roster(KINDS, {"machine hall": 2, "ore line": 1, "scanner": 1}, ages=TASKS["ages"], age=self.age)
        self.steer = steer.Steer({}, {}, self.roster, self.age, facts)
        self.roster.hold = self.hold
        if self.file.exists(): self.load(self.file.read_text(encoding="utf-8"))
        self.match()

    # Surviving a crash, and a world that went back

    @property
    def file(self): return self.folder / "run.json"
    @property
    def now(self): return (self.clock() - self.born) / 60

    def dump(self): return json.dumps({**{k: getattr(self, k) for k in self.KEEP}, "saved": self.clock(), "roster": self.roster.dump(), "steer": self.steer.dump()})

    def load(self, text):
        d = json.loads(text)
        for k in self.KEEP: setattr(self, k, d.get(k, getattr(self, k)))
        self.roster.load(d["roster"])
        self.steer.load(d["steer"])

    def write(self, path, text):
        """Whole or not at all, also when the power goes out in the middle."""
        part = path.with_suffix(".part")
        with open(part, "w", encoding="utf-8") as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        for i in range(40):  # Windows refuses it for a moment while somebody reads.
            try: return part.replace(path)
            except PermissionError:
                if i == 39: raise
                time.sleep(.25)

    def save(self):
        now = self.now
        text = self.dump()
        self.write(self.file, text)
        if self.copied is None or now >= self.copied + COPY:
            self.copied = now
            self.write(self.folder / f"copy-{int(self.clock())}.json", self.dump())
            for old in sorted(self.folder.glob("copy-*.json"))[:-COPIES]: old.unlink()

    def match(self):
        """What the office has of us and we do not know of was put there just before a crash."""
        known = set(self.posts.values())
        for row in self.office.tasks(limit=2000):
            if row["boss"] != self.name or row["id"] in known or "id" not in row["args"] or row["t"] < self.born: continue
            t = self.roster.tasks.get(row["args"]["id"])
            if t and t.state != "done" and t.id not in self.posts and (t.kind, t.item) == (row["kind"], row["args"].get("item")): self.posts[t.id] = row["id"]
            elif row["state"] in ("open", "taken"): self.office.finish(self.name, row["id"], "Planned again after a restart", "dropped")

    def went_back(self):
        """A backup of the world was loaded. Our own state goes back to the same hour, or we would count on machines that are gone."""
        new = [c for c in self.rolls.cases() if c["id"] > self.loads]
        if not new: return
        row, born = new[-1], self.born
        copies = [p for p in sorted(self.folder.glob("copy-*.json")) if int(p.stem[5:]) <= row["backup"]]
        if copies: self.load(copies[-1].read_text(encoding="utf-8"))
        gone = [n for n, t in self.done.items() if t > row["backup"]]
        for n in gone: del self.done[n]
        now = self.now
        for t in self.roster.tasks.values():
            if t.by: self.roster.release(t, now)
        for w in self.roster.workers.values(): w.trip, w.orders = [], []
        self.posts, self.loads = {}, new[-1]["id"]
        for r in self.office.tasks(limit=5000):
            if r["boss"] == self.name and r["state"] in ("open", "taken"): self.office.finish(self.name, r["id"], "The world went back, so this is planned again", "dropped")
        self.tell(f"load {row['id']}", f"The backup {row['name']} was loaded. I plan again from {'my copy of that hour' if copies else 'what is left of my notes'}, {len(gone)} more steps count as open.", 0)

    # Talking

    def note(self, log, /, **more):
        row = {"minute": round(self.now, 1), "log": log, **more}
        if self.log: self.log(row)
        with open(self.folder / "log.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def tell(self, about, text, again=TOLD):
        """For whoever leads. The same thing only once in a while."""
        if about in self.told and self.now < self.told[about] + max(again, 1): return
        self.told[about] = self.now
        self.note("tell", about=about, text=text)
        self.office.say(self.name, self.office.dm(self.name, self.lead or PERSON), text[:3900])

    # One look

    def step(self):
        self.trouble = []
        self.bridge.home = self.home  # Where the base stands, for the count of machines and stock.
        try: self.world = self.bridge.look() or {}
        except Exception as e:  # The game may be starting or gone. Whoever works goes on, and nothing is judged.
            self.world = {}
            self.trouble.append(f"no view of the world ({type(e).__name__})")
        self.went_back()
        now = self.now
        self.stock = {key(g): n for g, n in self.world["stock"].items()} if "stock" in self.world else None
        self.people(now)
        self.pull(now)
        self.adopt(now)
        self.fates()
        self.settle(now)
        self.blocked = self.progress(now)
        self.walk(now)
        self.supply(now)
        self.scaling(now)
        self.armory(now)
        self.toolbox(now)
        self.sideline(now)
        self.review(now)
        if "ev_nuclear" in self.done: self.roster.rounds(NUCLEAR["jobs"], now, "fuel_keeper", "reactor", {n for n, can in self.skills.items() if "fuel_keeper" in can}, bool(self.world.get("gauges", {}).get("reactor alarm")), NUCLEAR["never"])
        self.repair(now)
        self.verdicts = {}
        self.given = self.roster.assign(now)
        self.push(now)
        self.roster.prune(now, {*self.steer.asked_for(), *self.roster.turn.values()})
        self.save()
        self.line = self.status(now)
        self.write(self.folder / "status.txt", self.line + "\n")
        return self.line

    def people(self, now):
        """Who is there. A sign of life comes from the bot in the world or from the office."""
        self.skills = {}
        for a in self.office.agents():
            if a["kind"] in ("person", "program") or not self.office.over(self.name, a["name"]): continue
            name, bot = a["name"], self.world.get("bots", {}).get(a["name"])
            self.skills[name] = set(a["can"])
            w = self.roster.workers.get(name) or self.roster.join(name, now)
            w.tools = tuple(bot["tools"]) if bot and "tools" in bot else tuple({*WAYS["tools"]["start"], *self.gave})
            w.skills = ("fight",) if {"fight", "explore"} & set(a["can"]) else ()
            if "bots" not in self.world and w.seen >= self.looked - roster.SILENT:  # We are blind. That says nothing about the worker.
                w.seen = w.mark = now
                continue
            seen = now if bot else (a["seen"] - self.born) / 60
            if now - seen >= roster.SILENT:
                w.seen = min(w.seen, max(seen, 0))
                continue
            made = bot.get("made") if bot else self.office.one("SELECT count(*) AS n FROM message WHERE author=? AND t>=?", name, self.born + 60 * w.mark)["n"]
            for o in self.roster.beat(name, now, bot and bot.get("pos"), bot and bot.get("dim"), made):
                if o["do"] != "drop" and o["task"] in self.posts: self.office.note(self.name, self.office.task(self.posts[o["task"]]), f"@{name} {o['do']}: {o.get('why', '')}")
            w.seen = max(0, seen)
        self.looked = now
        for name in set(self.roster.workers) - set(self.skills): self.roster.workers[name].seen = -roster.SILENT  # Has left, or works for somebody else.
        if self.world.get("storage"): self.roster.storage(*self.world["storage"])

    # The office

    def push(self, now):
        """Every task that somebody has is in the office under that name. For each worker one more stands open, so that nobody has to wait for the next look."""
        r = self.roster
        for t in list(r.tasks.values()):
            if t.state == "taken": self.post(t, t.by)
        free = sorted((t for t in r.tasks.values() if t.state == "open" and t.id not in self.posts and any(not r.why_not(t, w, now) for w in r.workers.values() if now - w.seen < roster.SILENT)), key=lambda t: -t.priority)
        lying = sum(r.tasks[i].state == "open" for i in self.posts if i in r.tasks)
        for t in free[:max(0, len(r.workers) - lying)]: self.post(t)

    def post(self, t, who=None):
        o = self.office
        if t.id in self.posts:
            row = o.task(self.posts[t.id])
            if row["state"] == "open" and row["agent"] != who:
                if row["agent"]: o.hand_back(self.name, row["id"], "Somebody else is quicker")
                if who: o.give(self.name, row["id"], who)
            return
        step, more = self.plan.items.get(t.info.get("step")), {}
        if step: more["step"] = {k: step[k] for k in ("id", "title", "why", "items", "quests", "links")}
        if t.info.get("text"): more["what"] = t.info["text"]
        if t.kind == "crop_breeding": more["order"] = self.crosses()
        spot = t.place or None
        more["lessons"] = self.cases.lessons(at=(0 if t.dim == "home" else t.dim, spot[0], spot[-1]) if spot else None, limit=5)
        args = dict(id=t.id, item=t.item, count=t.left, dim=t.dim, minutes=round(t.work), **({"place": list(spot)} if spot else {}), **{k: t.info[k] for k in ("goal", "meteor", "takes") if k in t.info}, brief=brief(t.kind, **more))
        try: self.posts[t.id] = o.assign(self.name, f"{KINDS[t.kind]['title']}: {t.item}"[:200], t.kind, args, who, round(t.priority), ROOM)
        except Refused as e:
            self.note("not posted", task=t.id, why=str(e))
            if t.by: self.roster.release(t, self.now)

    def crosses(self, most=12):
        """The next crosses by farm.py, without what is in the seed store."""
        known = {n for n in self.world.get("seeds", ()) if n in farm.DATA["catalog"]["crops"]}
        got = farm.plan(have=known)
        names = lambda k: farm.DATA["catalog"]["crops"][k]["name"]
        return [f"{s['name']}: {' + '.join(map(names, s['parents']))}, on {s['where']}" + (f", {s['below']} below the empty stick" if "below" in s else "") + (f", 1 in {s['one_in']}" if "one_in" in s else "") for s in got["steps"][:most]]

    def pull(self, now):
        """What the workers did with their tasks since the last look."""
        r = self.roster
        for id, n in list(self.posts.items()):
            t, row = r.tasks.get(id), self.office.task(n)
            if t is None or t.state == "done":
                if row["state"] in ("open", "taken"): self.office.finish(self.name, n, "Not needed any more", "dropped")
                del self.posts[id]
                continue
            for h in row["args"].get("handed", [])[t.info.get("handed", 0):]:
                t.info["handed"] = t.info.get("handed", 0) + 1
                if h["taken_by"] != h["by"]: continue
                if 0 < h["made"] < t.left: r.deliver(h["by"], id, now, int(h["made"]))
                self.returned(t, h["by"], h["why"], h["lacks"], now)
            if row["state"] in ("taken", "done", "failed") and t.by != row["agent"] and row["agent"] in r.workers:
                if t.by: r.release(t, now, tell=False)
                why = r.why_not(t, r.workers[row["agent"]], now) if row["state"] == "taken" else ""
                if why and why != "just gave it back":
                    self.office.hand_back(self.name, n, f"Not now: {why}")
                    continue
                if t.state == "parked": r.reopen(id)
                r.take(r.workers[row["agent"]], t, now)
            if row["state"] == "open" and row["agent"] and t.by != row["agent"] and not t.only and t.info.get("office") is None: self.office.hand_back(self.name, n, "Goes to somebody else")
            if row["state"] == "done":
                del self.posts[id]
                if not t.by: t.left = 0; t.state, t.finished = "done", now  # Called off and still finished by whoever stands above.
                else: r.deliver(t.by, id, now)
                self.finished(t, row, now)
            elif row["state"] == "failed":
                del self.posts[id]
                self.returned(t, row["agent"], row["result"] or "failed", {}, now)
            elif row["state"] == "dropped":
                del self.posts[id]
                r.cancel(id, now)
                t.info["dropped"] = True
                if t.info.get("step") or t.info.get("entry"): self.tell("dropped " + id, f"{t.item} was called off. The step to the next age still needs it: reopen it, or say that it stands.")

    def returned(self, t, who, why, lacks, now):
        self.note("back", task=t.id, by=who, why=str(why)[:200], lacks=lacks)
        if t.by != who: return
        if lacks and t.info.get("deep", 0) < DEEP:  # Nobody's fault. It goes on when the goods are there.
            self.roster.release(t, now)
            for good, n in lacks.items(): self.fetch(good, n, now, t)
            return
        e = self.roster.give_back(who, t.id, now, why)
        if e["event"] == "tell the lead": self.tell("back " + t.id, f"{t.item} ({t.id}) came back from {', '.join(e['tried'])}: {str(why)[:300]}. {e['behind']} minutes of work wait behind it. I try again later.")

    def adopt(self, now):
        """Tasks that people and models put into the office go on the same board. One of the kind order is for the program itself."""
        for row in self.office.tasks("open"):
            if row["boss"] == self.name or f"office-{row['id']}" in self.roster.tasks or row["id"] in self.posts.values(): continue
            a = row["args"]
            if row["kind"] == "order" and row["agent"] in (None, self.name):
                try: name = self.order(a.get("goods"), a.get("line"), f"office-{row['id']}", row["priority"])
                except Refused as e: self.office.finish(self.name, row["id"], str(e), "failed")
                else:
                    self.office.take(self.name, row["id"])
                    self.note("order", name=name, goods=a["goods"])
            elif row["kind"] in KINDS and (row["agent"] in self.skills or row["agent"] is None):
                count, place = a.get("count", 1), a.get("place")
                count = min(count, 100000) if type(count) is int and count > 0 else 1
                place = tuple(place) if isinstance(place, list) and len(place) == 3 and all(type(v) is int for v in place) else None
                id = f"office-{row['id']}"
                size = number(KINDS[row["kind"]]["batch"]["size"])
                t = roster.Task(id, row["kind"], str(a.get("item") or row["title"])[:120], count, max(6, min(row["priority"], 10)), place, minutes=number(KINDS[row["kind"]]["minutes"]) * max(1, count / size), order=id, only=row["agent"], info={"office": row["id"]},
                                **{k: number(KINDS[row["kind"]][k]) for k in ("skills", "needs", "slots", "fills") if k in KINDS[row["kind"]]})
                self.roster.tasks[id] = t
                self.posts[id] = row["id"]

    def order(self, goods, line=None, name=None, priority=0):
        """Make goods. They need a line of lines.json, their own or one that is known already."""
        if not isinstance(goods, dict) or not goods or not all(isinstance(g, str) and type(n) is int and 0 < n <= 10**7 for g, n in goods.items()): raise Refused("An order is goods with whole numbers, for example {\"goods\":{\"tpv_ingot\":640},\"line\":\"tpv\"}")
        goods, made = {key(g): n for g, n in goods.items()}, {g for l in self.steer.lines.values() for g in l["out"]}
        if line is None: line = next((n for n, l in self.book["lines"].items() if l["product"] in goods), None)
        lines = {}
        if set(goods) - made:
            if line not in self.book["lines"]: raise Refused("No line makes " + ", ".join(sorted(set(goods) - made)))
            lines = self.chain(line)
            if set(goods) - made - {g for l in lines.values() for g in l["out"]}: raise Refused(f"The line {line} does not make all of that")
        name = name or f"order-{len(self.steer.orders) + 1}"
        self.steer.want(name, goods, lines, priority)
        return name

    def chain(self, line):
        """A line with the machines that stand today. Where none is known the first one gets built."""
        tier, names = self.age.upper() if self.age not in ("stone", "steam") else "LV", steer.power.DATA["tiers"]["names"]
        tier = next(t for t in names if t.lower() == tier.lower())
        coil = next((c["coil"] for c in reversed(self.plan.data["coils"]) if c["milestone"] in self.done), "cupronickel")
        coil = next(c for c in steer.power.DATA["coils"] if c.lower() == coil.lower())
        stand, have = self.world.get("machines", {}), {}
        for s in self.book["lines"][line]["steps"]:
            m = self.book["recipes"][s if s in self.book["recipes"] else s.split("<")[0].split(">")[0]]["machine"]
            multi = m in ("electric_blast_furnace", "vacuum_freezer", "distillation_tower", "large_chemical_reactor", "oil_cracker", "implosion_compressor", "pyrolyse_oven", "alloy_blast_smelter")
            have[m] = {"count": 0, **({"hatches": [tier, tier]} if multi else {"volts": steer.power.volts(tier)}), **({"coil": coil} if m == "electric_blast_furnace" else {}), "top": {"tier": tier, "coil": coil}, **({"hand": True} if m == "bricked_blast_furnace" else {}), **stand.get(m, {})}
        return steer.chain(self.book, line, have)

    def fetch(self, good, n, now, t=None):
        """Bring or make what is missing. With a task, that one waits for it."""
        g, deep = key(good), (t.info.get("deep", 0) if t else 0) + 1
        if any(g in l["out"] for l in self.steer.lines.values()):
            name = f"for {t.id}: {g}" if t else f"stock {g}"
            self.steer.want(name, {g: n}, priority=5)
            if t: t.info.setdefault("waits", []).append(name)
            return
        who = self.facts["bring"].get(g) or dict(kind="mine" if re.search(r"ore|dust|ingot|gem|coal", g) else "machine_batch", item=str(good)[:80])
        size = 1 if who.get("batch") == 1 else n
        name = f"fetch-{g}-{self.steer.next}"
        self.steer.next += 1
        size = min(size, 20 * number(KINDS[who["kind"]]["batch"]["size"]))
        self.roster.add(who["kind"], f"{n} {who['item']}", size, id=name, priority=7.5, info=dict(deep=deep, good=g, text=f"{n} {good} for {t.item}" if t else f"{n} {good} in storage"))
        if t: t.after = (*t.after, name)
        return name

    # What the world says

    def fates(self):
        """New deaths. Trips that can kill wait until the lead has written a lesson, everything else goes on."""
        new = []
        for row in self.world.get("deaths", ()):
            try: n = self.cases.add(row)
            except (KeyError, TypeError, ValueError): continue
            if n and n not in new: new.append(n)
        for n in new:
            text = self.cases.sentence(self.cases.case(n))
            self.note("death", case=n, text=text)
            self.office.say(self.name, GENERAL, text)
        self.open_cases = self.cases.open()
        if self.open_cases: self.tell("lessons", f"{len(self.open_cases)} deaths have no lesson. Dangerous trips wait for it: python deaths.py open, then learn.", 120)

    def finished(self, t, row, now):
        self.note("done", task=t.id, by=row["agent"], result=str(row["result"])[:200])
        self.dull.pop(row["agent"], None)
        for tool in t.info.get("gives", ()): self.gave[tool] = now
        if t.info.get("site"):
            found = site(row["result"])
            if found: self.sites.append(found)
            self.tries["sites"] = self.tries.get("sites", 0) + 1
        if "entry" in t.info: self.confirmed[t.info["entry"]] = self.confirmed.get(t.info["entry"], 0) + 1
        if "side" in t.info: self.side.append(t.info["side"])
        if "armor" in t.info: self.armor.setdefault(t.who, []).append(t.info["armor"])

    def settle(self, now):
        """Steps whose tasks are all done count, after the time they need by themselves, such as a boiler that heats up."""
        for name, m in self.plan.items.items():
            if name in self.done: continue
            way = WAYS["steps"].get(name, {})
            if way.get("kind") == "site_choice":
                pick = home.choose(self.sites)
                if not (pick["settle"] or self.tries.get("sites", 0) >= 2 * home.TRIES): continue
                if self.sites:
                    self.home = pick["at"]
                    self.tell("home", f"Home is at {pick['at']}. {pick['why']}. " + "; ".join(pick["bad"]))
                else: self.tell("home", "Nobody gave a place in the form that home.py reads. Say where the home is.")
            elif not self.roster.done(name): continue
            else:
                self.settling.setdefault(name, self.roster.finished(name) + way.get("wait", 0))
                if now < self.settling[name]: continue
            self.settling.pop(name, None)
            self.done[name] = self.clock()
            for tool in way.get("gives", ()): self.gave[tool] = now
            self.note("step", step=name, title=m["title"])
            self.steer.steps.add(name)
        self.steer.steps = set(self.done)

    # What is next

    def progress(self, now):
        """Put the steps that can start on the board, and open the next age when nothing is missing. Returns what is missing."""
        missing = self.missing(now)
        order = self.plan.order
        if not missing and self.age != order[-1]:
            old, self.age = self.age, order[order.index(self.age) + 1]
            self.roster.age = self.steer.age = self.age
            self.note("age", age=self.age, after=old)
            try: self.office.begin_age(self.name, PACK["id"], self.age)
            except Refused as e: self.trouble.append(str(e))
            missing = self.missing(now)
        listed = {s for e in PACK["infrastructure"][self.age] for s in e.get("steps", ())}
        most = 3 * max(1, len(self.roster.workers)) + 3
        ready = [n for n in sorted(self.plan.ready(self.done), key=lambda n: (n not in listed, self.plan.rank(n))) if n not in self.settling]
        on = sum(t.state != "done" for t in self.roster.tasks.values() if t.info.get("step"))
        for name in ready:
            m, way = self.plan.items[name], WAYS["steps"].get(name, {})
            kind = way.get("kind", WAYS["kinds"][m["kind"]])
            if kind == "site_choice":
                lying = sum(t.state != "done" for t in self.roster.tasks.values() if t.info.get("site"))
                for i in range(max(0, len(self.roster.workers) - lying)):
                    self.steer.next += 1
                    self.roster.add(kind, "a place for the home", id=f"site-{self.steer.next}", priority=8, info=dict(site=True, step=name), minutes=way.get("minutes", 12))
                continue
            if on >= most or any(t.order == name for t in self.roster.tasks.values()): continue
            hands = m.get("hands", 1)
            urgent = (5.5 if m["gate"] else 4.5 if name in listed or m["kind"] != "optional" else 2) + min(1.4, len(self.plan.chain(name)) / 40)
            for i in range(hands):  # Everybody who can help gets a part of it.
                id = name if hands == 1 else f"{name}/{i + 1}"
                known = {k: number(KINDS[kind][k]) for k in ("tools", "skills", "needs", "slots", "fills") if k in KINDS[kind]}
                info = dict(step=name, **{k: way[k] for k in ("goal", "meteor") if k in way})
                self.roster.tasks[id] = roster.Task(id, kind, m["title"] + (f", part {i + 1} of {hands}" if hands > 1 else ""), 1, urgent, minutes=way.get("minutes", number(KINDS[kind]["minutes"])), order=name, info=info, **{**known, **({"tools": way["tools"]} if "tools" in way else {})})
            on += hands
        return missing

    def missing(self, now):
        """All that stands between us and the next age, as text. What can be done about it goes on the board."""
        out, age = [], self.age
        gates = [n for n in self.plan.gates[age] if n not in self.done]
        out += [f"{n}: {self.plan.items[n]['title']}" for n in gates]
        have = {**self.world.get("blocks", {}), **self.world.get("gauges", {})} if "blocks" in self.world else None
        for e in PACK["infrastructure"][age]:
            name, steps = f"{age} {e['id']}", e.get("steps", ())
            late = [s for s in steps if s not in self.done]
            tests = [(t, sum(have.get(n, 0) for n in ([t["name"]] if isinstance(t["name"], str) else t["name"]))) for t in e.get("test", ())] if have is not None else []
            short = [t for t, n in tests if n < t.get("least", 1)]
            if tests and not short: continue
            if steps and late:
                out.append(f"{name}: {e['what']} ({', '.join(late)})")
                continue
            if not steps:
                if self.confirmed.get(name): continue
                out.append(f"{name}: {e['what']}")
                if not gates if e["task"] == "quests" else e.get("after") is None or e["after"] in self.done: self.once(f"entry {name}", e["task"], e, now)
                continue
            if short:  # All steps are done and the count still says no. Somebody looks, twice at most, then the lead decides.
                gauge = [t for t in short if t.get("kind") == "gauge" and t["name"] in have]
                if self.confirmed.get(name, 0) >= 2 and not gauge:
                    self.tell("count " + name, f"{e['what']}: two looks say that it stands, but the count of {short[0]['name']} says no. I go on. Check the block name in packs/gtnh.json.")
                    continue
                out.append(f"{name}: {e['what']}, the count says no")
                if any(t["name"] == "power made" for t in gauge): self.more_power(now, max(t["least"] - have[t["name"]] for t in gauge if t["name"] == "power made"))
                else: self.once(f"entry {name}", "checkup", e, now)
        if out and gates: return out
        for g in READY["stock"].get(age, ()):
            if self.stock is None:
                if not self.confirmed.get(f"{age} stock"):
                    out.append("stock is not known")
                    self.once(f"entry {age} stock", "checkup", dict(what=f"{READY['least']} each of " + ", ".join(READY["stock"][age]), how="Count them in storage"), now)
                break
            if self.stock.get(g, 0) >= READY["least"]: continue
            out.append(f"{READY['least']} {g} in storage")
            made = any(g in l["out"] for l in self.steer.lines.values())
            if made and f"stock {g}" not in self.steer.orders or not made and (g not in self.fetched or self.roster.done(self.fetched[g])): self.fetched[g] = self.fetch(g, READY["least"], now) or f"stock {g}"
        p = self.world.get("power")
        if p and p["supply"] and p["supply"] - p["draw"] < READY["power_spare"] * p["supply"]:
            out.append(f"half of the power to spare, now {p['draw']:.0f} of {p['supply']:.0f} EU/t")
            self.more_power(now, 2 * p["draw"] - p["supply"])
        out += [f"a visit to {n} that is late" for n, id in self.steer.visit.items() if id in self.roster.tasks and self.roster.tasks[id].state != "done" and now > self.roster.tasks[id].ready + LATE]
        return out

    def more_power(self, now, short):
        if any(p["what"] == "power" for p in self.steer.plans) or self.age not in self.facts["power"]: return
        self.steer.power_first(now, max(1, short), "the next age")

    def once(self, name, kind, entry, now):
        """One task for something on the checklist, unless it is on the board already."""
        if any(t.info.get("entry") == name.removeprefix("entry ") and t.state != "done" for t in self.roster.tasks.values()): return
        self.steer.next += 1
        self.roster.add(kind, entry["what"], id=f"{name}-{self.steer.next}", priority=5, info=dict(entry=name.removeprefix("entry "), text=f"{entry['what']}. {entry['how']}"))

    def walk(self, now):
        """The count of the base is whole once somebody stood near every part of it. Before LV hardly anything stands there."""
        places = self.world.get("unseen")
        if not places or self.age in ("stone", "steam") or now - self.walked < 1800: return
        self.walked = now  # A place that stays dark must not keep somebody walking for good.
        self.once("entry survey", "checkup", dict(what="Walk along the main corridor of the base once", how="Stand for two minutes at each of these x, z: " + "; ".join(f"{x}, {z}" for x, z in places)), now)

    def supply(self, now):
        """Goods that always have to be there, as orders."""
        for k in self.facts["keep"]["goods"]:
            name, have = f"keep {k['good']} {k['line']}", (self.stock or {}).get(k["good"], 0)
            if k["from"] not in self.done or k.get("until") in self.done:
                self.steer.orders.pop(name, None)
            elif self.stock is not None and not self.world.get("unseen") and have < k["least"] and name not in self.steer.orders:  # A half seen base would get machines twice.
                self.steer.want(name, {k["good"]: k["fill"]}, self.chain(k["line"]), k["priority"])
                self.note("order", name=name, goods={k["good"]: k["fill"]})

    def scaling(self, now):
        """The orders, and the machines, power and visits they need."""
        w, s = self.world, self.steer
        stand = w.get("machines", {})
        for l in s.lines.values():  # What stands counts, not what we think we built.
            if l["machine"] in stand: l.update({k: v for k, v in stand[l["machine"]].items() if k in ("count", "coil", "hatches", "volts")})
        if self.stock is not None and s.lines:
            got = s.step(now, dict(lines=w.get("lines", {}), power=w.get("power"), cpu=w.get("cpu")), self.stock, w.get("loaded", {}))
            for e in got["effects"]: self.note("effect", **{"effect": e})
            for e in got["events"]:
                self.note(e["event"], **{k: v for k, v in e.items() if k != "event"})
                if e["event"] == "tell the lead": self.tell(f"steer {e.get('line')} {e['why'][:60]}", e["why"])
            self.effects = got["effects"]
            there = s.ready(self.stock)
            for name in list(s.orders):
                if name not in there or s.orders[name]["plan"]: continue
                if name.startswith(("keep ", "stock ")): s.collect(name)
                elif name.startswith("office-") and self.office.finish(self.name, int(name[7:]), "All of it is in storage: " + ", ".join(f"{n} {g}" for g, n in s.orders[name]["goods"].items())): s.collect(name)
        else:
            self.effects, there = [], []
            s.meanwhile(now)
        for t in self.roster.tasks.values():  # Whoever takes them out of storage ends the order.
            if t.info.get("waits") and t.state in ("taken", "done"):
                for name in t.info.pop("waits"): s.orders.pop(name, None)
        self.there = set(there)
        for e in s.keeper(now, w.get("fuel", ()), w.get("rigs", ())): self.tell("fuel " + e["why"][:60], e["why"])

    def armory(self, now):
        """The next armor step of each bot whose armor is known, and a charge when it runs low."""
        for name, bot in self.world.get("bots", {}).items():
            if name not in self.skills or self.age == "stone": continue
            mine = [t for t in self.roster.tasks.values() if t.only == name and t.state != "done"]
            charge = bot.get("kit", {}).get("state", {}).get("armor_charge_percent")
            if charge is not None and charge < 50 and not any(t.kind == "charge_armor" for t in mine):
                self.steer.next += 1
                self.roster.add("charge_armor", f"armor of {name}", id=f"charge-{self.steer.next}", only=name, priority=7)
            if "armor" not in bot or any(t.kind == "armor_upgrade" for t in mine): continue
            step = survival.next_upgrade(self.age, {*bot["armor"], *self.armor.get(name, ())})
            if not step or self.age not in ("steam", "lv", "mv") and "hv_armor" not in self.done: continue
            self.steer.next += 1
            self.roster.add("armor_upgrade", f"{step['what']} for {name}", id=f"armor-{self.steer.next}", only=name, priority=3, info=dict(armor=step["id"], text=f"{step['what']}. {step['why']}"))

    def toolbox(self, now):
        """New Tinkers' tools for those who lack one, and a word to the owner of a tool that wants something. What to do about it the owner decides."""
        forge, here = "steam_forge" in self.done, self.world.get("bots", {})
        if "stone_tinkers" not in self.done: return
        roles, team = {w["name"]: w["role"] for w in TASKS["team"]["roles"]["workers"]}, {t["kind"] for b in here.values() for t in b.get("gear", ())}
        for name, bot in here.items():
            if name not in self.skills or "gear" not in bot or bot["dim"] != "home": continue
            for kind in gear.missing(bot["gear"], self.age, forge, roles.get(name, ""), team):
                key_ = f"{name} {kind}"
                old = self.roster.tasks.get(self.owed.get(key_, ["", 0])[0])
                if old and old.state != "done" or now < self.owed.get(key_, ["", 0])[1]: continue
                self.steer.next += 1
                id = f"tinker-{self.steer.next}"
                self.owed[key_] = [id, now + 120]  # It may wait in a chest for its owner for a while.
                self.roster.add("tool_make", f"{kind} for {name}", id=id, priority=6 if kind in ("Hammer", "Pickaxe") else 4, info=dict(text=f"{kind} for {name}: {', '.join(gear.KINDS[kind]['parts'])}, at the {gear.KINDS[kind]['station']}. Best head we know for this age: {gear.head(self.age)['name']}, {gear.head(self.age)['made']}"))
            jobs = gear.care(bot["gear"], self.age)
            if not jobs or now < self.cared.get(name, 0) or any(t.only == name and t.kind == "tool_care" and t.state != "done" for t in self.roster.tasks.values()): continue
            self.steer.next += 1
            self.cared[name] = now + 240
            self.roster.add("tool_care", f"tools of {name}", id=f"care-{self.steer.next}", only=name, priority=5 if jobs[0]["do"] == "repair" else 3, info=dict(text=" ".join(gear.say(j) for j in jobs[:4])))

    def sideline(self, now):
        """The next step of crops, bees and magic, one for each line and only up to our age. Nothing new while the next age waits for hands."""
        order, pace = self.plan.order, TASKS["pace"]
        for line, way in pace["lines"].items():
            if way["from"] not in self.done or any(t.info.get("side", "").startswith(line + " ") and t.state != "done" for t in self.roster.tasks.values()): continue
            step = next((s for s in {**SIDE, "bees": pace["bees"]}[line] if s["age"] in order and order.index(s["age"]) <= order.index(self.age) and f"{line} {s['id']}" not in self.side), None)
            if not step: continue  # Enough for this age.
            if any(t.state == "open" and t.priority >= 5 and not t.only and self.roster.available(t, now) for t in self.roster.tasks.values()): return
            self.steer.next += 1
            self.roster.add(way["kind"], f"{line}: {step['id']}", id=f"side-{self.steer.next}", priority=2, info=dict(side=f"{line} {step['id']}", text=f"{step['do']}. Only this step, for {step['age']}. " + (f"Danger: {step['danger']}. " if step.get("danger") else "") + "Read the quest, the wiki page and NEI for it first"))

    def review(self, now):
        """Questions that only the lead can answer, once in each age: better ways to a good, what to stock up, and when to move."""
        if self.age in self.reviewed or not self.lead: return
        if self.age != self.plan.order[0]:
            new = sorted({g for g, rows in sources.DATA["hints"].items() for a, _ in rows if a == self.age})
            self.tell(f"sources {self.age}", f"New age {self.age}: is there a better way to anything we use much of? Look at what runs short or costs most hands first, then at " + (", ".join(new) or "what the wiki page of the age names") + ". For each: sources compare with numbers from NEI and from our own machines, the old way scaled up and overclocked against the new. You decide, hints are only hints. Note what a setup really took.")
            self.tell(f"stock {self.age}", f"New age {self.age}: look one age ahead and give standing orders for what will surely be needed in bulk. Idle machines and spare power work for them.")
        if self.age in ("ev", "iv"): self.tell(f"move {self.age}", "Is now the time to move into the garden world? The rule new_base in packs/gtnh.json has the conditions: AE2 steady, power to spare, platform and power plant from stock. If yes, build all new things there. If not yet, say what is missing. By the middle of IV at the latest.")
        self.reviewed.append(self.age)

    def hold(self, t, w):
        """Reasons of a run to keep a task from a worker for now."""
        if t.kind not in self.skills.get(w.name, ()): return "cannot do this kind"
        if self.dull.get(w.name, 0) >= DULL and t.priority > 1 and any(o is not w and self.now - o.seen < roster.SILENT and self.dull.get(o.name, 0) < DULL for o in self.roster.workers.values()): return "got nowhere lately, begins with something small"
        if any(name in self.steer.orders and name not in self.there for name in t.info.get("waits", ())): return "waits for goods"
        k = KINDS[t.kind]
        if k.get("risky") and self.open_cases: return "a death has no lesson yet"
        if k.get("check") and t.info.get("goal"):
            verdict = self.go(w.name, t.info["goal"], t.info.get("meteor"))
            if not verdict["go"]: return "no go: " + "; ".join(m["what"] for m in verdict["missing"][:3])
        return ""

    def go(self, name, goal, meteor=None):
        """survival.py about the real kit of this bot. Nothing known means no."""
        seen = self.__dict__.setdefault("verdicts", {})
        if (name, goal) not in seen: seen[name, goal] = survival.check(goal, self.world.get("bots", {}).get(name, {}).get("kit", {}), meteor)
        return seen[name, goal]

    # What went wrong

    def repair(self, now):
        """Nothing stays stuck for good: what failed is tried again after a longer and longer rest, and missing tools are made."""
        r, self.verdicts = self.roster, {}
        for e in r.check(now):
            self.note(e["event"], **{k: v for k, v in e.items() if k not in ("event", "last")})
            if e["event"] in ("tell the lead", "storage is full"): self.tell(f"{e['event']} {e.get('task', '')}", f"{e.get('task', 'Storage')}: {e['why']}")
            if e["event"] == "tell the lead" and e.get("worker"): self.dull[e["worker"]] = self.dull.get(e["worker"], 0) + 1
            if e["event"] == "given back": self.dull[e["worker"]] = self.dull.get(e["worker"], 0) + 1
        for id, n in self.posts.items():  # Taken from a worker on the board, so in the office too. Else it would get it back at the next look.
            t = r.tasks.get(id)
            if t and not t.by and t.state in ("open", "parked") and (row := self.office.task(n))["state"] == "taken": self.office.hand_back(self.name, n, "No sign of life or no progress")
        kept = self.steer.asked_for()
        for t in list(r.tasks.values()):
            if t.state != "parked":
                if t.state != "open": self.sleep.pop(t.id, None)
                elif self.sleep.get(t.id): self.sleep[t.id][1] = None
                continue
            if t.info.get("dropped"): continue
            if t.id.startswith(("scale-", "meanwhile-")) and t.id not in kept: del r.tasks[t.id]
            elif self.sleep.get(t.id, [0, None])[1] is None:
                n = self.sleep.get(t.id, [0, None])[0]
                self.sleep[t.id] = [n + 1, now + min(AGAIN[1], AGAIN[0] * 2 ** n)]
            elif now >= self.sleep[t.id][1]: r.reopen(t.id)
        for line in list(self.steer.stopped):
            at = self.sleep.setdefault("line " + line, [0, now + AGAIN[1] / 2])
            if now >= at[1]:
                self.steer.resume(line)
                del self.sleep["line " + line]
        here = [w for w in r.workers.values() if now - w.seen < roster.SILENT]
        lacks = Counter(tool for t in r.tasks.values() if t.state == "open" and all(map(r.done, t.after)) and here for tool in t.tools if not any(tool in w.tools for w in here if t.only in (None, w.name)))
        for tool in lacks:
            if any(t.info.get("tool") == tool and t.state != "done" for t in r.tasks.values()): continue
            self.steer.next += 1
            r.add("machine_batch", f"tool: {tool}, one for each worker", id=f"tool-{self.steer.next}", minutes=15, priority=8, info=dict(tool=tool, gives=[tool]))
        for t in list(r.tasks.values()):
            if t.state != "open" or not t.info.get("goal") or not here or not all(map(r.done, t.after)): continue
            for w in here:  # Nobody goes on a guess, so ask those who did not say what they wear.
                if w.name in self.world.get("bots", {}) and "kit" not in self.world["bots"][w.name] and not any(o.info.get("vitals") == w.name and o.state != "done" for o in r.tasks.values()) and now >= self.asked.get(w.name, 0):
                    self.asked[w.name], self.steer.next = now + 60, self.steer.next + 1
                    r.add("checkup", f"vitals of {w.name}", id=f"vitals-{self.steer.next}", only=w.name, minutes=1, priority=7, info=dict(vitals=w.name, text="Send the command vitals once, and leave its answer standing for a minute"))
            best = min((self.go(w.name, t.info["goal"], t.info.get("meteor")) for w in here), key=lambda v: len(v["missing"]))
            if best["go"]: continue
            self.tell("go " + t.id, f"{t.item}: nobody may go yet. Missing: " + "; ".join(m["what"] for m in best["missing"])[:1500])
            gear = [m["what"] for m in best["missing"] if m["what"].startswith(("wear", "take"))]
            if gear and not t.info.get("gear"):
                t.info["gear"] = True
                self.steer.next += 1
                r.add("machine_batch", f"gear for {t.info['goal']}", id=f"gear-{self.steer.next}", minutes=60, priority=6, info=dict(text="; ".join(gear)[:1500]))

    # For people

    def status(self, now):
        r = self.roster
        here = [w for w in r.workers.values() if now - w.seen < roster.SILENT]
        done, all_ = sum(m["id"] in self.done for m in self.plan.ages[self.age]), len(self.plan.ages[self.age])
        text = f"{time.strftime('%d %b %H:%M', time.localtime(self.clock()))}  {self.age}, {done} of {all_} steps, {sum(t.state in ('open', 'taken') for t in r.tasks.values())} tasks on the board. {sum(bool(w.trip) for w in here)} at work, {sum(not w.trip for w in here)} idle, {len(r.workers) - len(here)} silent."
        if self.steer.orders: text += " Orders: " + ", ".join(sorted({n for n, o in self.steer.orders.items() if not o["plan"]}))[:200] + "."
        p = self.world.get("power")
        if p: text += f" Power {p['draw']:.0f} of {p['supply']:.0f} EU/t."
        if self.age != self.plan.order[-1]: text += f" Next age waits for {len(self.blocked)}: {self.blocked[0][:120]}." if self.blocked else " Next age is open."
        if self.open_cases: text += f" {len(self.open_cases)} deaths without a lesson."
        if self.trouble: text += " Trouble: " + "; ".join(self.trouble) + "."
        return text


def team():
    t = TASKS["team"]["roles"]
    rows = [f"Lead: {t['lead']['name']}. {t['lead']['what']}"]
    for w in t["workers"]:
        role = t["roles"][w["role"]]
        rows.append(f"{w['name']}: port {w['port']}, {w['role']} ({role['what']})\n    tasks: {', '.join(role['can'])}\n    commands: {', '.join(c for s in role['commands'] for c in t['commands'][s])}")
    return "\n".join(rows)


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("do", nargs="*"); p.add_argument("--ports", default=""); p.add_argument("--names", default=""); p.add_argument("--deaths"); p.add_argument("--lead", default="Lead")
    p.add_argument("--every", type=float, default=20); p.add_argument("--once", action="store_true"); p.add_argument("--folder", default=str(ROOT / "runtime" / "gtnh"))
    words = sys.argv[1:] if args is None else args
    if words[:1] == ["allowed"]: return print("yes" if len(words) > 2 and allowed(words[1], words[2:]) else "no")
    a = p.parse_args(words)
    if a.do == ["team"]: return print(team())
    if a.do[:1] == ["brief"] and len(a.do) == 2 and (a.do[1] == "lead" or a.do[1] in KINDS): return print(json.dumps(rules("lead") if a.do[1] == "lead" else brief(a.do[1]), indent=1, ensure_ascii=False))
    if a.do == ["status"]:
        f = Path(a.folder) / "status.txt"
        return print(f.read_text(encoding="utf-8").strip() if f.exists() else "No run yet")
    if a.do: p.error("I do not know " + " ".join(a.do))
    ports = [int(x) for x in a.ports.split(",") if x]
    names = a.names.split(",") if a.names else [next((w["name"] for w in TASKS["team"]["roles"]["workers"] if w["port"] == x), f"Worker-{i}") for i, x in enumerate(ports, 1)]
    run = Run(Office(home("gtnh")), Clients(dict(zip(names, ports)), a.deaths), a.folder, lead=a.lead)
    while True:
        try: print(run.step(), flush=True)
        except Exception as e:  # The office may be locked. The state on the disk is that of the last good look.
            print(f"This look failed: {type(e).__name__} {e}", file=sys.stderr, flush=True)
            if a.once: raise
            try: run = Run(run.office, run.bridge, a.folder, lead=a.lead)
            except Exception as e: print(f"Could not start again: {type(e).__name__} {e}", file=sys.stderr, flush=True)
        if a.once: return
        time.sleep(a.every)


if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt: pass
