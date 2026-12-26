"""Plays a whole run against run.py without a game: from the first tree to the first MV machine, with workers that stall for hours.

    python packs/gtnh/rehearsal.py              seeds 1 to 3 with 3 workers, as a table
    python packs/gtnh/rehearsal.py 7 log        one seed, with everything that run.py noted

The office, the board, the plan and the checklists are the real ones. Only the world and the workers are made up, and docs/gtnh-workers.md
says what that leaves out. Its hours say nothing about a real run. It shows whether the run ever stands still and who has nothing to do.
"""
from collections import Counter
from pathlib import Path
import importlib.util, json, math, random, shutil, sys, tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gtnh_run", HERE / "run.py")
run = sys.modules["gtnh_run"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
Office, PACK, KINDS = run.Office, run.PACK, run.KINDS
TESTS = [e for rows in PACK["infrastructure"].values() for e in rows]
TROUBLE = dict(
    stall=9 * 60, length=(20, 360),  # Minutes between two stalls of one worker, and how long they last. Half of them are silent, the others stand there and do nothing.
    fail=.04, lacks=.04, dead=.03,  # Per task: fails, hands back because goods are missing, and dies on a dangerous trip.
    crash=6 * 60, blind=10 * 60, unseen=(5, 90),  # Minutes between two crashes of run.py, and between two times without a view of the world.
    lead=(10, 300))  # Minutes until the lead writes a lesson.
CALM = dict(TROUBLE, stall=math.inf, crash=math.inf, blind=math.inf, fail=0, lacks=0, dead=0)


class World(run.Bridge):
    """What stands follows from the steps that workers finished, goods from their trips, and lines run by their recipes."""
    def __init__(self, clock): self.clock, self.stood, self.stock, self.lines, self.dead, self.bots, self.blind, self.power = clock, set(), Counter(), {}, [], {}, False, 0

    def blocks(self):
        out = Counter()
        for e in TESTS:
            for t in e.get("test", ()) if set(e.get("steps", ["?"])) <= self.stood else ():
                n = t["name"] if isinstance(t["name"], str) else t["name"][0]
                out[n] = max(out[n], t.get("least", 1))
        return out

    def look(self):
        if self.blind: raise OSError("the game is not there")
        blocks = self.blocks()
        made = blocks["power made"] + self.power
        return dict(bots={n: dict(b) for n, b in self.bots.items()}, stock=dict(self.stock), blocks=dict(blocks), gauges={"power made": self.power}, deaths=list(self.dead), power=dict(supply=made, draw=.4 * blocks["power made"]),
                    lines={n: dict(runs=l["runs"], working=l["working"], count=l["count"], waits=l["waits"], **({"lasts": [l["load"] * l["minutes"] / max(1, l["count"])] * l["count"]} if l["hand"] else {})) for n, l in self.lines.items()},
                    loaded={n: l["load"] for n, l in self.lines.items() if l["hand"]}, machines={l["machine"]: dict(count=l["count"]) for l in self.lines.values()})

    def work(self, steer, effects):
        """What run.py had built and brought, and one minute of every line."""
        for n, l in steer.lines.items():
            self.lines.setdefault(n, dict(runs=0, working=0, count=l["count"], waits=[], load=0, hand=bool(l.get("hand")), machine=l["machine"], minutes=l["ticks"] / 1200, part=0.0))
        for e in effects:
            if "add" in e: self.lines[e["line"]]["count"] += e["add"]
            if "supply" in e: self.power += e["supply"]
            if "bring" in e: self.stock[e["bring"]] += e["count"]
            for g, n in e.get("use", {}).items(): self.stock[g] -= n
            if "fill" in e:
                l, takes = self.lines[e["fill"]], self.takes(steer, e["fill"])
                n = max(0, min([64 * l["count"] - l["load"]] + [self.stock[g] // k for g, k in takes.items()]))
                l["load"] += n
                for g, k in takes.items(): self.stock[g] -= n * k
        left = run.steer.need(steer.lines, steer.order, self.stock, {}, steer.facts["piped"])[0] if self.lines else {}
        for n, l in self.lines.items():
            takes = self.takes(steer, n)
            most = l["load"] if l["hand"] else min([self.stock[g] // k for g, k in takes.items()] + [left.get(n, 0)])
            l["waits"] = [g for g, k in takes.items() if self.stock[g] < k] if not most and left.get(n) else []
            l["part"] = l["part"] + l["count"] / l["minutes"] if most else 0
            made = min(int(l["part"]), most)
            l["part"] -= made; l["runs"] += made; l["working"] = l["count"] if most else 0
            if l["hand"]: l["load"] -= made
            else:
                for g, k in takes.items(): self.stock[g] -= made * k
            for g, k in steer.lines[n]["out"].items(): self.stock[g] += made * k

    @staticmethod
    def takes(steer, n): return {g: k for g, k in steer.lines[n]["in"].items() if g not in steer.facts["piped"]}


class Hand:
    """A worker. It knows only what the office tells it."""
    def __init__(self, name, office, world, rng, trouble):
        self.name, self.office, self.world, self.rng, self.trouble = name, office, world, rng, trouble
        self.task, self.left, self.made, self.away, self.silent, self.idle, self.there = None, 0, 0, 0, False, 0, 0

    def minute(self):
        o, r, t = self.office, self.rng, self.trouble
        if not self.away and r.random() < 1 / t["stall"]: self.away, self.silent = r.uniform(*t["length"]), r.random() < .5
        if self.away > 0:
            self.away = max(0, self.away - 1)
            if self.silent: self.world.bots.pop(self.name, None)
            return
        self.there += 1
        if self.task and ((row := o.task(self.task))["agent"] != self.name or row["state"] != "taken"): self.task = None
        if not self.task: self.find()
        self.world.bots[self.name] = dict(pos=[r.randrange(0, 90), 64, r.randrange(0, 90)], dim="home", made=self.made)
        if not self.task:
            self.idle += 1
            return
        self.made, self.left = self.made + 1, self.left - 1
        if self.left <= 0: self.end(o.task(self.task))

    def find(self):
        rows = [x for x in self.office.tasks("open") if x["agent"] in (None, self.name)]
        for x in self.office.tasks("taken", self.name) + sorted(rows, key=lambda x: (x["agent"] is None, -x["priority"])):
            try: ok = x["state"] == "taken" or self.office.take(self.name, x["id"])
            except run.Refused: continue
            if ok:
                self.task, self.left, self.made = x["id"], max(1, x["args"].get("minutes", 10) * self.rng.uniform(.7, 1.8) + 2), 0
                return

    def end(self, row):
        r, t, n, a = self.rng, self.trouble, self.task, row["args"]
        self.task = None
        if KINDS[row["kind"]].get("risky") and r.random() < t["dead"]:
            self.world.dead.append(dict(t=self.world.clock(), who=self.name, world="W", cause=r.choice(["lava", "mob", "fall"]), pos=[r.randrange(-2000, 2000), 40, r.randrange(-2000, 2000)], dim=0, by=""))
        x = r.random()
        if x < t["fail"]: return self.office.finish(self.name, n, "It does not work", "failed")
        if x < t["fail"] + t["lacks"]: return self.office.hand_back(self.name, n, "Goods are missing", 0, {r.choice(["Iron Ingot", "Copper Ingot", "Rubber Sheet", "Steel Ingot", "Strange Thing"]): r.randrange(4, 80)})
        id, step = str(a.get("id", "")), a.get("brief", {}).get("step")
        if step and all(x["state"] == "done" for x in self.office.rows("SELECT * FROM task WHERE args LIKE ? AND id<>?", f'%"id": "{step["id"]}/%', n)): self.world.stood.add(step["id"])
        if id.startswith("fetch-"): self.world.stock[id.split("-")[1]] += max(64, a["count"])
        elif row["kind"] == "mine": self.world.stock.update(copper_ingot=40, tin_ingot=30, iron_ingot=80, coal=200, redstone=20)
        self.office.finish(self.name, n, json.dumps(dict(at=[r.randrange(999), 0], ground=dict(humidity=r.randrange(30, 100), same=r.randrange(40, 100), water=0, rain=True))) if row["kind"] == "site_choice" else "done")


class Crash(Exception): pass


def play(workers=3, seed=1, until="mv", trouble=TROUBLE, most=400):
    """One run in virtual minutes. Ends in the age until, or after most hours. still is the longest time without a new step."""
    rng, t = random.Random(seed), [1_000_000.0]
    clock = lambda: t[0]
    office, world, folder = Office(":memory:", clock), World(clock), Path(tempfile.mkdtemp(prefix="gtnh-run-"))
    log, names = [], [f"Worker-{i + 1}" for i in range(workers)]
    office.join("Lead", can=[], role="lead")
    make = lambda: run.Run(office, world, folder, clock, lead="Lead", log=log.append)
    r = make()
    for n in names: office.join(n, "Steering", can=sorted(KINDS))
    hands = [Hand(n, office, world, rng, trouble) for n in names]
    crashes, blind, lessons, ages, last, still, where, twice, minute = 0, 0, {}, {}, 0, 0, "", 0, 0
    def stop(): raise Crash
    try:
        for minute in range(int(most * 60)):
            t[0] += 60
            for h in hands: h.minute()
            blind = blind - 1 if blind > 0 else rng.uniform(*trouble["unseen"]) if rng.random() < 1 / trouble["blind"] else 0
            world.blind = blind > 0
            before = len(r.done)
            if rng.random() < 1 / trouble["crash"]:  # Half of the time between the office and the disk, where it hurts most.
                crashes += 1
                if rng.random() < .5:
                    r.save = stop
                    try: r.step()
                    except Crash: pass
                r = make()
            r.step()
            world.work(r.steer, r.effects)
            ages.setdefault(r.age, minute / 60)
            if len(r.done) > before or not minute: last = minute
            if minute - last > still: still, where = minute - last, r.line
            live = [x["args"]["id"] for s in ("open", "taken") for x in office.tasks(s, limit=2000) if x["boss"] == "Steering"]
            twice += len(live) - len(set(live))
            for c in r.cases.open():
                if minute >= lessons.setdefault(c["id"], minute + rng.uniform(*trouble["lead"])): r.cases.learn(c["id"], "Lead", "Carry a shield and light the way before going on")
            if r.age == until: break
        there = sum(h.there for h in hands)
        return dict(age=r.age, hours=round(minute / 60, 1), still=round(still / 60, 1), where=where, idle=round(100 * sum(h.idle for h in hands) / there, 1), away=round(100 - 100 * there / (minute + 1) / workers), crashes=crashes, twice=twice, deaths=len(world.dead),
                    ages={k: round(v, 1) for k, v in ages.items()}, status=r.line, missing=r.blocked, told=Counter(x["about"].split(" ")[0] for x in log if x["log"] == "tell"), run=r, log=log, office=office)
    finally: shutil.rmtree(folder, ignore_errors=True)


def table(rows):
    out = ["| Seed | Workers | Hours to MV | Longest without a new step, hours | Idle, % of the time there | Away, % | Crashes | Deaths |", "|" + "---|" * 8]
    return "\n".join(out + ["| " + " | ".join(str(r[k]) for k in ("seed", "workers", "hours", "still", "idle", "away", "crashes", "deaths")) + " |" for r in rows])


if __name__ == "__main__":
    seeds = [int(a) for a in sys.argv[1:] if a.isdigit()] or [1, 2, 3]
    rows = []
    for s in seeds:
        rows.append({**play(seed=s), "seed": s, "workers": 3})
        if "log" in sys.argv:
            for x in rows[-1]["log"]: print(json.dumps(x)[:300])
        print(rows[-1]["status"], "\n  stood longest at:", rows[-1]["where"], flush=True)
    print(table(rows))
