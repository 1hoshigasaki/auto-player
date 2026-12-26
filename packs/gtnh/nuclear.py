"""Vacuum reactors: what one gives, whether it may run, how AE2 swaps the coolant, and when the ore runs out. All pack facts sit in nuclear.json.

    python packs/gtnh/nuclear.py table | layout FUEL | run FUEL [HOURS] | need FUEL EUT | days FUEL REACTORS ITEM=AMOUNT ...

Heat is in Hu, power in EU/t, and a reactor works once a second. Nothing here talks to a game."""
import json, math, random, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
DATA = json.loads((HERE / "nuclear.json").read_text(encoding="utf-8"))
TPS, DAY = 20, 86400


def use(path):
    """Switch to the nuclear.json of another pack."""
    global DATA
    DATA = json.loads(Path(path).read_text(encoding="utf-8"))


# ---- the grid ----

def layout_for(fuel):
    if fuel not in DATA["rods"]: raise KeyError(f"no fuel called {fuel}")
    return next(name for name, l in DATA["layouts"].items() if fuel in l["for"])


def slots(layout):
    """All 54 slots as one string: F rod, C coolant, R reflector, P plating, . empty."""
    rows = DATA["layouts"][layout]["rows"] if isinstance(layout, str) else layout
    if len(rows) != DATA["reactor"]["rows"] or any(len(r) != DATA["reactor"]["columns"] for r in rows): raise ValueError("a grid has 6 rows of 9")
    return "".join(rows)


def beside(i):
    """Neighbours in the order in which the game gives them heat: left, right, up, down."""
    w, n = DATA["reactor"]["columns"], DATA["reactor"]["rows"] * DATA["reactor"]["columns"]
    return ([i - 1] if i % w else []) + ([i + 1] if i % w < w - 1 else []) + ([i - w] if i >= w else []) + ([i + w] if i + w < n else [])


def flow(grid, fuel, hull=0):
    """One second of a grid: EU/t, heat for each coolant slot, heat that goes into the hull."""
    rod, eut, heat, leak = DATA["rods"][fuel], 0.0, Counter(), 0
    for i, slot in enumerate(grid):
        if slot != "F": continue
        near = beside(i)
        pulses = 1 + rod["cells"] // 2 + sum(grid[j] in "FR" for j in near)
        eut += rod["cells"] * pulses * rod["energy"] * DATA["reactor"]["eu_per_pulse"]
        cold = [j for j in near if grid[j] == "C"]
        each = round(pulses * (pulses + 1) / 2 * rod["heat"])
        for _ in range(rod["cells"]):
            left = each
            for n, j in enumerate(cold): part = left // (len(cold) - n); heat[j] += part; left -= part
            leak += left
    return {"eut": eut * (1 + rod.get("hot_bonus", 0) * hull / DATA["reactor"]["max_heat"]), "heat": dict(heat), "leak": leak, "made": sum(heat.values()) + leak}


def cell_life(fuel, coolant=None):
    """Seconds until the hottest cell is full, and the mean over all of them."""
    f, cap = flow(slots(layout_for(fuel)), fuel), DATA["coolant"][coolant or DATA["coolant"]["use"]]["heat"]
    return {"first": cap / max(f["heat"].values()), "mean": cap * len(f["heat"]) / sum(f["heat"].values())}


# ---- AE2 against the heat ----

def slowest():
    """Seconds between a hot cell and a reactor that stands still, when every part looks at the worst moment."""
    a = DATA["ae2"]
    return (a["storage"][1] + a["emitter"] + a["chamber"]) / TPS


def swap_way(fuel, coolant=None):
    """AE2 where it is fast enough three times over, else the atomic swap of Steve's Factory Manager."""
    margin = cell_life(fuel, coolant)["first"] * (1 - DATA["control"]["hot"])
    return {"way": "ae2" if margin >= 3 * slowest() else "sfm", "margin_s": margin, "ae2_s": slowest()}


class Plant:
    """One reactor with sensor network, feed network, freezer and latch, in game ticks.

    faults: {name: second}. From then on: freezer (no cooling), power (AE2 dead, so no signal), sensor_stuck (the sensor keeps its last good signals), import_stuck, export_stuck, stock (no cold cells), unload (nothing runs).
    dice: random wait times instead of the worst ones."""
    def __init__(self, fuel, coolant=None, faults=None, dice=None, spare=None, monitor=True, rods=10**6):
        self.fuel, self.faults, self.dice, self.monitor, self.fresh = fuel, faults or {}, dice, monitor, rods
        self.plan = slots(layout_for(fuel)); self.cap = DATA["coolant"][coolant or DATA["coolant"]["use"]]["heat"]
        self.freeze = DATA["coolant"][coolant or DATA["coolant"]["use"]]["freeze_t"] / DATA["freezer"]["speed"]
        life = DATA["rods"][fuel]["life_s"]
        self.slot = [["C", 0] if s == "C" else ["F", life] if s == "F" else [s, 0] for s in self.plan]
        self.want = Counter(self.plan); self.cold = DATA["coolant"]["spare"] if spare is None else spare
        self.warm_queue = 0; self.busy = 0; self.tick = 0; self.hull = 0; self.peak = 0; self.eu = 0.0; self.on_s = 0
        self.latch = self.redstone = self.alarm = False; self.off_since = 0; self.hot_at = None
        self.seen = self.told = self.read(); self.pending = []; self.next = Counter(); self.count = Counter(); self.memo = {}; self.boom = None

    def bad(self, name): return name in self.faults and self.tick >= self.faults[name] * TPS

    def wait(self, kind, busy=False):
        low, high = DATA["ae2"][kind]
        return self.dice.randint(low, high) if self.dice else low if busy else high

    def read(self):
        """What the five emitters are asked: good or not."""
        c = DATA["control"]; worn = [h / self.cap for k, h in self.slot if k == "C"]; kinds = Counter(k for k, _ in self.slot)
        return {"coolant": len(worn) >= self.want["C"], "hot": not any(int(w * 100) > c["hot"] * 100 for w in worn), "warm": not any(int(w * 100) > c["warm"] * 100 for w in worn),
                "rods": kinds["F"] >= self.want["F"], "depleted": not kinds["D"]}

    def reactor(self):
        """The IC2 tick."""
        if not self.redstone: return
        grid = "".join(k for k, _ in self.slot)
        if grid not in self.memo: self.memo[grid] = flow(grid, self.fuel)
        f = self.memo[grid]; self.eu += f["eut"] * TPS; self.on_s += "F" in grid; self.hull += f["leak"]
        for i, h in f["heat"].items():
            s = self.slot[i]; s[1] += h
            if s[1] > self.cap: self.hull += s[1] - self.cap; self.slot[i] = [".", 0]; self.count["lost"] += 1
        for s in self.slot:
            if s[0] == "F":
                s[1] -= 1
                if s[1] <= 0: s[0], s[1] = "D", 0
        self.peak = max(self.peak, self.hull)
        if self.hull >= DATA["reactor"]["max_heat"]: self.boom = self.tick / TPS

    def first(self, want): return next((i for i, (k, h) in enumerate(self.slot) if want(k, h)), None)

    def bus(self, name, kind, run, act):
        """One run of a bus moves one item, then it waits."""
        if not run: self.next[name] = 0; return
        if not self.next[name]: self.next[name] = self.tick + self.wait(kind)
        elif self.tick >= self.next[name]: act(); self.next[name] = self.tick + self.wait(kind, True)

    def take(self, want, to):
        i = self.first(want)
        if i is not None:
            self.slot[i] = [".", 0]; self.count[to] += 1
            if to == "warmed": self.warm_queue += 1

    def put(self, item):
        i = self.first(lambda k, h: k == ".")  # Like the bus: the first free slot, whatever it was meant for.
        if i is None: return
        if item == "C" and self.cold > 0: self.cold -= 1; self.slot[i] = ["C", 0]
        if item == "F" and self.fresh > 0: self.fresh -= 1; self.slot[i] = ["F", DATA["rods"][self.fuel]["life_s"]]

    def step(self):
        c, t = DATA["control"], self.tick
        if self.bad("unload"): self.tick += 1; return
        power = not self.bad("power")
        # Sensor network.
        if power and not self.bad("sensor_stuck"):
            if t >= self.next["storage"]:
                now = self.read(); self.next["storage"] = t + self.wait("storage", now != self.seen)
                if self.dice is None: self.next["storage"] = t + DATA["ae2"]["storage"][1]
                self.seen = now; self.pending.append((t + DATA["ae2"]["emitter"], now))
            while self.pending and t >= self.pending[0][0]: self.told = self.pending.pop(0)[1]
        good = self.told if power else dict.fromkeys(self.told, False)
        # Latches and gates.
        if not all(good[k] for k in ("hot", "coolant", "rods", "depleted")): self.latch = False
        elif good["warm"]: self.latch = True
        if self.hull >= DATA["reactor"]["stop_heat"] and self.hot_at is None: self.hot_at = t
        if self.monitor and self.hot_at is not None and t - self.hot_at >= DATA["ae2"]["monitor"]: self.alarm = True
        run = self.latch and good["hot"] and good["coolant"] and not self.alarm
        if t % TPS == TPS - 1:
            if self.redstone and not run: self.count["stops"] += 1
            self.redstone = run
        if run: self.off_since = None
        elif self.off_since is None: self.off_since = t
        if t % TPS == 0: self.reactor()
        # Feed network. It has its own eyes, but only the sensor network opens the redstone cards.
        off = 0 if self.off_since is None else t - self.off_since
        swap = power and off >= c["wait_t"] and not self.alarm
        warm = lambda k, h: k == "C" and int(h / self.cap * 100) > c["warm"] * 100
        self.bus("import", "import", swap and not good["warm"] and not self.bad("import_stuck"), lambda: self.take(warm, "warmed"))
        self.bus("export", "export", swap and not good["coolant"] and not self.bad("export_stuck") and not self.bad("stock"), lambda: self.put("C"))
        rods = power and off >= c["rod_wait_t"] and good["coolant"] and good["warm"] and not self.alarm
        self.bus("rods_out", "import", rods and not good["depleted"], lambda: self.take(lambda k, h: k == "D", "depleted"))
        self.bus("rods_in", "export", rods and not good["rods"], lambda: self.put("F"))
        # Freezer.
        if self.warm_queue and power and not self.bad("freezer"):
            self.busy += 1
            if self.busy % self.freeze == 0: self.warm_queue -= 1; self.cold += 1
        self.tick += 1

    def go(self, seconds):
        for _ in range(int(seconds * TPS)):
            self.step()
            if self.boom is not None: break
        return self.report()

    def report(self):
        """in_place: every item sits where the layout wants it, or the slot is empty."""
        ticks = max(1, self.tick)
        return {"uptime": self.on_s * TPS / ticks, "eut": self.eu / ticks, "hull": self.hull, "peak": self.peak, "exploded": self.boom, "stops": self.count["stops"], "swapped": self.count["warmed"], "rods_out": self.count["depleted"],
                "lost": self.count["lost"], "running": self.redstone, "alarm": self.alarm, "cold": self.cold, "freezer": self.busy / ticks,
                "in_place": all(k in (p, ".") or k == "D" and p == "F" for (k, _), p in zip(self.slot, self.plan))}


_uptime = {}


def uptime(fuel):
    """Part of the time with power when AE2 swaps and every bus is slow. Measured over 12 rounds of the coolant."""
    key = fuel, json.dumps([DATA["ae2"], DATA["control"]["hot"], DATA["control"]["warm"], DATA["control"]["wait_t"]])
    if key not in _uptime: _uptime[key] = Plant(fuel).go(min(20000, 12 * cell_life(fuel)["first"]))
    return _uptime[key]


# ---- power, fuel, ore ----

def power(fuel):
    """Net EU/t of one reactor: whole EV amps on the cable, times the uptime, less the freezer."""
    f, one = flow(slots(layout_for(fuel)), fuel), DATA["rods"][fuel]
    if not one["bot"]: return {"gross": f["eut"], "uptime": None, "freezer": None, "net": None, "heat": f["made"]}
    run = uptime(fuel); amps = int(f["eut"] // 2048)
    cold = run["freezer"] * DATA["freezer"]["eut_run"]
    return {"gross": f["eut"], "uptime": run["uptime"], "freezer": cold, "net": amps * 2048 * run["uptime"] - cold, "heat": f["made"], "amps": amps, "freezer_busy": run["freezer"]}


def reactors(eut, fuel): return math.ceil(eut / power(fuel)["net"])


def per_day(fuel, count=1, fluorine=True):
    """Fuel of a day for this many reactors. use: what goes in, back: what recycling returns, net: what has to be dug, with uranium 235 as uranium."""
    rod, f = DATA["rods"][fuel], DATA["fuel"][fuel]
    quads = Counter(slots(layout_for(fuel)))["F"] * count * DAY * power(fuel)["uptime"] / rod["life_s"]
    use, back = ({k: v * quads for k, v in f[part].items()} for part in ("per_rod", "back"))
    net = {k: max(0, v - back.get(k, 0)) for k, v in use.items()}
    if "uranium235" in net:
        u235 = net.pop("uranium235"); net["uranium"] += u235 * (1 if fluorine else f["without_fluorine"])
    return {"loads": quads / Counter(slots(layout_for(fuel)))["F"] / count, "quads": quads, "use": use, "back": back, "net": net, "fluorine_l": use.get("uranium235", 0) * f.get("fluorine_per_u235", 0) if fluorine else 0}


def _ores():
    if str(HERE) not in sys.path: sys.path.insert(0, str(HERE))
    import ores
    return ores


def veins(want, age="ev"):
    """Veins for a fuel metal with a drilling plant: what one gives, how long the plant sits there, how many grid points hide one."""
    o, v, result = _ores(), DATA["veins"], []
    for one in o.sources(want, age):
        each = one["each"]
        if want == "uranium" and one["vein"] == "pitchblende": each += o.expected("pitchblende")["pitchblende"] * o.yields("pitchblende", age)["pitchblende"] * v["pitchblende_uranium"] * o.raw_per_block(one["dimension"])
        dug = o.miner(v["plant"], one["vein"], dimension=one["dimension"])
        result.append({**one, "each": round(each * v["plant_yield"]), "plant_h": dug["seconds"] / 3600, "drilling_fluid": round(dug["fluid"])})
    return sorted(result, key=lambda one: -one["each"] * one["chance"])


def ore_plan(fuel, count=1, age=None, fluorine=True):
    """What a week costs: metal, veins of the best kind, plants that run all week, grid points to look at."""
    age = (age or DATA["rods"][fuel]["age"]).lower(); net, v, plan = per_day(fuel, count, fluorine)["net"], DATA["veins"], {}
    for metal in DATA["fuel"][fuel]["ore"]:
        if metal not in net: continue
        found = veins(metal, age); week = net[metal] * 7
        if not found: plan[metal] = {"week": week, "vein": None}; continue
        best = found[0]; number = week / (best["each"] * v["spread"])
        plan[metal] = {"week": week, "vein": best["vein"], "dimension": best["dimension"], "veins": number, "plants": math.ceil(number * (best["plant_h"] + v["move_h"]) / 168), "points": number * best["points"], "look_h": number * best["points"] * v["find_h_per_point"], "fluid": number * best["drilling_fluid"]}
    return plan


# ---- may it run ----

def may_run(state):
    """Safety rules for the worker and the log. The redstone does the same alone. state: what was read, a missing value counts as bad.

    heat, coolant, rods, worst_cell (0 to 1), cold_spare, freezer_issues, freezer_power, ae2, chunks, tps, store (0 to 1), layout_ok, alarm, restarted_s."""
    r, want = DATA["reactor"], Counter(slots(layout_for(state["fuel"])))
    get = lambda key, bad: bad if state.get(key) is None else state[key]
    now, soon = [], []
    if state["fuel"] not in DATA["rods"] or not DATA["rods"][state["fuel"]]["bot"]: now.append("this fuel is not for bots: " + DATA["rods"][state["fuel"]]["why_not"])
    if get("alarm", True): now.append("the heat alarm is not cleared")
    if get("heat", r["max_heat"]) >= r["stop_heat"]: now.append("heat in the hull")
    elif state["heat"] > 0: soon.append("the hull took heat once, nothing cools it: look for the empty slot in the log")
    if get("coolant", 0) < want["C"]: now.append(f"{want['C'] - get('coolant', 0)} coolant cells are missing")
    if get("rods", 0) < want["F"]: now.append(f"{want['F'] - get('rods', 0)} rods are missing, coolant could fall into their slots")
    if get("worst_cell", 1) > DATA["control"]["hot"]: now.append("a coolant cell is nearly full")
    if not get("layout_ok", False): now.append("the 54 slots do not match the layout")
    if not get("ae2", False): now.append("the sensor network is down")
    if not get("freezer_power", False): now.append("the freezer has no power")
    if get("freezer_issues", 9) >= 3: now.append("the freezer needs repairs")
    elif state["freezer_issues"]: soon.append("repair the freezer")
    if not get("chunks", False): now.append("reactor, freezer and networks are not all loaded")
    if get("store", 1) >= .95: now.append("the store is full")
    if get("restarted_s", 0) < 60: now.append("the server just started, wait a minute until AE2 is up")
    if get("tps", 0) < 10: now.append("the server is too slow to trust the wait times")
    if get("cold_spare", 0) < want["C"]: soon.append("less than one set of cold cells in the chest")
    return {"ok": not now, "stop": now, "soon": soon}


# ---- stock ----

def forecast(fuel, count, stock, sites=(), trend=None, fluorine=True):
    """Days left for each material and what the keeper has to do now.

    stock: {metal: amount, ready rods as "quads"}. sites: drilling plants, {"vein", "dimension", "metal", "left" (metal still in the vein), "per_day"}. trend: use of a day that was measured, it beats the sum."""
    s, need = DATA["keeper"]["stock_days"], trend or per_day(fuel, count, fluorine)["net"]
    ready = stock.get("quads", 0) / (per_day(fuel, count)["quads"] or 1); rows, do = {}, []
    for metal, use in need.items():
        mine = [x for x in sites if x["metal"] == metal and x["left"] > 0]; have = stock.get(metal, 0); left, day = [x["left"] for x in mine], 0
        while day < 60:  # Day by day, because the veins end one after the other.
            got = 0
            for i, x in enumerate(mine): part = min(left[i], x["per_day"] / 4); left[i] -= part; got += part
            have += got - use / 4
            if have < 0: break
            day += .25
        rows[metal] = {"use": use, "have": stock.get(metal, 0), "days": min(60, day + ready), "without_digging": stock.get(metal, 0) / use + ready if use else 60, "supply": sum(x["per_day"] for x in mine)}
        ends = [x for x in sites if x["metal"] == metal and x["per_day"] and x["left"] / x["per_day"] < 1]
        if ends or rows[metal]["days"] < s["move"]:
            wells = veins(metal, DATA["rods"][fuel]["age"].lower()) if metal in DATA["fuel"][fuel]["ore"] else []
            to = next(({"vein": v["vein"], "dimension": v["dimension"], "points": v["points"], "each": v["each"]} for v in wells), None)
            do.append({"do": "move plant" if ends else "add plant" if to else "make more", "metal": metal, "from": [f"{x['vein']} on {x['dimension']}" for x in ends], "to": to, "urgent": rows[metal]["days"] < s["warn"]})
    worst = min((r["days"] for r in rows.values()), default=60)
    return {"days": worst, "ready_rod_days": ready, "metals": rows, "do": do, "level": "stop new reactors" if worst < s["warn"] else "act" if do else "ok"}


def cost(count=1):
    """Material of the reactors with their chambers, without the things beside them."""
    b = DATA["build"]; chambers = b["chambers"] + b["reactor"]["reactor chamber"]
    total = Counter({k: v for k, v in b["reactor"].items() if k != "reactor chamber"})
    for k, v in b["chamber"].items(): total[k] += v * chambers
    out = Counter()
    for k, v in total.items(): out[k.replace("dense ", "").replace(" plate", "") if k.startswith("dense") else k] += v * (9 if k.startswith("dense") else 1) * count
    return dict(out)


def table():
    rows = []
    for fuel, rod in DATA["rods"].items():
        p, life = power(fuel), cell_life(fuel)
        rows.append({"fuel": fuel, "age": rod["age"], "gross": p["gross"], "net": p["net"], "uptime": p["uptime"], "heat": p["heat"], "life_h": rod["life_s"] / 3600, "first_cell_s": life["first"], "bot": rod["bot"], "way": swap_way(fuel)["way"]})
    return rows


def main(argv):
    what = argv[0] if argv else "table"
    if what == "table":
        for r in table(): print(f"{r['fuel']:16}{r['age']:5}{r['gross']:12,.0f} gross{(format(r['net'], ',.0f') if r['net'] else '-'):>9} net  up {format(r['uptime'], '.1%') if r['uptime'] else '-':>5}  {r['heat']:>9,} Hu/s  rods {r['life_h']:5.1f} h  first cell {r['first_cell_s']:6.0f} s  {r['way']}{'' if r['bot'] else '  not for bots'}")
    elif what == "layout": print("\n".join(DATA["layouts"][layout_for(argv[1])]["rows"]))
    elif what == "run": print(json.dumps(Plant(argv[1]).go(float(argv[2] if len(argv) > 2 else 1) * 3600), indent=1))
    elif what == "need":
        n = reactors(float(argv[2]), argv[1]); print(json.dumps({"reactors": n, "net": round(n * power(argv[1])["net"]), "cost": cost(n), "day": per_day(argv[1], n)["net"], "week": ore_plan(argv[1], n)}, indent=1))
    elif what == "days": print(json.dumps(forecast(argv[1], int(argv[2]), {k: float(v) for k, v in (a.split("=") for a in argv[3:])}), indent=1))
    else: raise SystemExit(__doc__)


if __name__ == "__main__": main(sys.argv[1:])
