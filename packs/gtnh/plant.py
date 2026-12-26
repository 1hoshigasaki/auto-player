"""Toy machines for steer.py: they take goods, need power and run, while the workers of roster.simulate walk, build and fill them.

  python packs/gtnh/plant.py          the sample order of scale.json, waiting against scaling, with 1, 3 and 5 workers
  python packs/gtnh/plant.py show 3   also what was decided and when
"""
from collections import Counter
from pathlib import Path
import copy, importlib.util, json, sys


def _load(name):
    spec = importlib.util.spec_from_file_location("gtnh_" + name, Path(__file__).with_name(name + ".py"))
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)  # The dataclasses of roster.py look themselves up there.
    spec.loader.exec_module(module)
    return module


steer, roster = _load("steer"), _load("roster")
scale, FACTS = steer.scale, steer.FACTS


class Plant:
    def __init__(self, sample, facts=FACTS, cpu=None):
        self.facts, self.goal, self.order, self.stock = facts, sample["order"], dict(sample["order"]), Counter(sample["stock"])
        self.supply, self.other, self.cpu = sample["supply"], sample["other"], cpu
        self.lines = copy.deepcopy(sample["lines"])
        self.machines = {}  # By bank: lines with the same bank run on the same machines, one recipe at a time.
        for n, l in self.lines.items(): self.machines.setdefault(self.bank(n), [self.machine(n) for _ in range(l["count"])])
        self.runs, self.peak, self.now = Counter(), 0, dict(lines={}, power=dict(supply=self.supply, draw=self.other))
        for n, l in self.lines.items():
            if l.get("hand"): self.fill(n)

    def bank(self, name): return self.lines[name].get("bank", name)
    def machine(self, name): return dict(setup={k: self.lines[name][k] for k in ("hatches", "coil", "volts") if k in self.lines[name]}, load=0, ticks=0, eut=0, line=name)
    def takes(self, name): return {g: k for g, k in self.lines[name]["in"].items() if g not in self.facts["piped"]}
    def loaded(self): return {n: sum(m["load"] + (m["ticks"] > 0) for m in self.machines[self.bank(n)] if m["line"] == n) for n in self.lines}
    def left(self): return steer.need(self.lines, self.order, self.stock, self.loaded(), self.facts["piped"])[0]
    def mates(self, name):
        """Lines of these machines, the shortest job first. Coils for a new furnace go before the long order."""
        left = self.left()
        return sorted((n for n in self.lines if self.bank(n) == self.bank(name)), key=left.get)

    def fill(self, name, only=None):
        """By hand: everybody gets the same, up to the brim. A machine that holds something of another line keeps it."""
        for line in self.mates(name):
            rows, takes = only or self.machines[self.bank(name)], self.takes(line)
            brim = steer.number(self.facts["machines"][self.lines[line]["machine"]]["brim"])
            n = min([self.left()[line] - self.loaded()[line]] + [self.stock[g] // k for g, k in takes.items()])
            if only: n = -(-n // len(self.machines[self.bank(name)]))
            while n > 0 and (fits := [m for m in rows if m["load"] < brim and (m["line"] == line or not m["load"] and not m["ticks"])]):
                m = min(fits, key=lambda m: m["load"])
                m["load"] += 1; m["line"] = line; n -= 1
                for g, k in takes.items(): self.stock[g] -= k

    def apply(self, e):
        if "add" in e:
            rows = self.machines[self.bank(e["line"])]
            rows.append(self.machine(e["line"]))
            if self.lines[e["line"]].get("hand"): self.fill(e["line"], rows[-1:])
        if "set" in e: next(m for m in self.machines[self.bank(e["line"])] if any(m["setup"][k] != v for k, v in e["set"].items()))["setup"].update(e["set"])
        if "supply" in e: self.supply += e["supply"]
        if "cpus" in e and self.cpu: self.cpu["count"] += e["cpus"]
        if "fill" in e: self.fill(e["fill"])
        for g, k in e.get("use", {}).items(): self.stock[g] -= k
        if "bring" in e: self.stock[e["bring"]] += e["count"]

    def run(self, minutes):
        """Let all machines work. A machine only starts when the grid can carry it."""
        left, loaded, used = self.left(), self.loaded(), 0
        start, waits, work = {n: left[n] - loaded[n] for n in self.lines}, {n: [] for n in self.lines}, Counter()
        for rows in self.machines.values():
            group = self.mates(rows[0]["line"])
            for m in rows:
                budget = whole = minutes * scale.MINUTE
                while budget > 0:
                    if not m["ticks"]:
                        for n in [m["line"]] if m["load"] else group:
                            l, takes = self.lines[n], self.takes(n)
                            r = scale.run({**l, **m["setup"]})
                            lacks = [] if m["load"] else [g for g, k in takes.items() if self.stock[g] < k]
                            if not m["load"] and (l.get("hand") or start[n] < 1): lacks = lacks if lacks and start[n] > 0 else [""]
                            elif not lacks and r["eut"] and sum(o["eut"] for x in self.machines.values() for o in x if o["ticks"]) + r["eut"] > self.supply - self.other: lacks = ["power"]
                            if not lacks: break
                            waits[n] += [g for g in lacks if g]
                        if lacks: break
                        if m["load"]: m["load"] -= 1
                        else:
                            start[n] -= 1
                            for g, k in takes.items(): self.stock[g] -= k
                        m["ticks"], m["eut"], m["line"] = r["ticks"], r["eut"], n
                    spent = min(budget, m["ticks"])
                    budget, m["ticks"] = budget - spent, m["ticks"] - spent
                    used += spent * m["eut"]
                    work[m["line"]] += spent / whole
                    if not m["ticks"]:
                        self.runs[m["line"]] += 1
                        for g, k in self.lines[m["line"]]["out"].items(): self.stock[g] += k
        seen = {}
        for n, l in self.lines.items():
            rows = self.machines[self.bank(n)]
            seen[n] = dict(runs=self.runs[n], working=work[n], count=len(rows), waits=sorted(set(waits[n])))
            if l.get("hand"): seen[n]["lasts"] = [(m["load"] * scale.run({**self.lines[m["line"]], **m["setup"]})["ticks"] + m["ticks"]) / scale.MINUTE for m in rows]
        draw = self.other + used / (minutes * scale.MINUTE)
        self.peak = max(self.peak, self.other + sum(o["eut"] for x in self.machines.values() for o in x if o["ticks"]))
        self.now = dict(lines=seen, power=dict(supply=self.supply, draw=draw), **({"cpu": dict(self.cpu)} if self.cpu else {}))

    def finished(self): return all(self.stock[g] >= n for g, n in self.goal.items())


def play(sample, workers, scaling=True, facts=FACTS, cpu=None, log=None, most=6000, board=()):
    """The order with this many workers. Returns what roster.simulate says, with the plant and the steering."""
    data = json.loads(Path(__file__).with_name("tasks.json").read_text(encoding="utf-8"))
    r = roster.Roster(data["kinds"], data["sample"]["capacity"], ages=data["ages"], age=sample["age"])
    tools = {t for k in data["kinds"].values() for t in k["tools"]}
    for i in range(workers): r.join(f"worker-{i+1}", tools=tuple(sorted(tools)))
    for t in board: r.add(**t)
    p, s = Plant(sample, facts, cpu), steer.Steer(sample["lines"], sample["order"], r, sample["age"], facts)
    events = []
    def world(now, step):
        if now: p.run(step)
        elif not p.now["lines"]: p.run(1e-6)
        got = s.step(now, p.now, p.stock, p.loaded(), scaling)
        for e in got["effects"]: p.apply(e)
        p.order = s.order  # With the coils for new furnaces.
        for e in got["events"]:
            events.append(dict(e, at=now))
            if log: log(f"{now:6.1f} {json.dumps(e)}")
        return p.finished()
    d = roster.simulate(r, world=world, most=most)
    kinds = Counter()
    for t in r.tasks.values():
        if t.state == "done": kinds[t.id.split("-")[0]] += 1
    return dict(d, plant=p, steer=s, roster=r, decided=events, kinds=kinds, machines={n: len(p.machines[p.bank(n)]) for n in p.lines})


def table(sizes=(1, 3, 5)):
    rows = []
    for n in sizes:
        a, b = play(FACTS["sample"], n, False), play(FACTS["sample"], n)
        rows.append(dict(workers=n, waiting=round(a["minutes"] / 60, 1), scaling=round(b["minutes"] / 60, 1), faster=round(a["minutes"] / b["minutes"], 1),
                         furnaces=b["machines"]["melt"], freezers=b["machines"]["cool"], supply=b["plant"].supply, other=b["kinds"]["meanwhile"], idle=b["wasted"]))
    return rows


def main(args):
    print("| Workers | Hours, waiting | Hours, scaling | Faster | Furnaces | Freezers | EU/t | Other jobs done | Idle with work there |\n|---|---|---|---|---|---|---|---|---|")
    for r in table(): print("| " + " | ".join(map(str, r.values())) + " |")
    if args[:1] == ["show"]: play(FACTS["sample"], int(args[1]), log=print)


if __name__ == "__main__": main(sys.argv[1:])
