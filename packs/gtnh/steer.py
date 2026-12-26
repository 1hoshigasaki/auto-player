"""Finds what holds an order up and puts the work against it on the board of roster.py, so that nobody waits at a slow machine.

  python packs/gtnh/plant.py     the sample order with and without this

Everything it knows of a pack is in scale.json. The lead calls step() every minute or so with what the survey saw. The answer says what
is finished now (effects) and what the lead should hear (events). Nothing in here touches a game.

Any number of orders runs at once: want() adds one, ready() says which are made, collect() takes one off. Lines with the same bank run on the
same machines and count together. Coils and other goods for new machines are orders like any other, before all the rest. run.py puts it all together.
"""
from collections import Counter
from pathlib import Path
import importlib.util, json, math


def _load(name):
    spec = importlib.util.spec_from_file_location("gtnh_" + name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scale, Record = _load("scale"), _load("record").Record
power = scale.power
FACTS = json.loads(Path(__file__).with_name("scale.json").read_text(encoding="utf-8"))
KEY = scale.KIND
LATER = 1e12  # A task that waits for goods gets its time when they are there.


def number(v): return v["value"] if isinstance(v, dict) and "value" in v else v


def mates(lines, name):
    """All lines on the same machines, this one too."""
    bank = lines[name].get("bank")
    return [n for n, l in lines.items() if n == name or bank and l.get("bank") == bank]


def chain(book, line, have):
    """The steps of a line of lines.json as lines for the order. have: {machine: {count, coil, hatches or volts}} is what stands today."""
    out = {}
    for text in book["lines"][line]["steps"]:
        name = text if text in book["recipes"] else text.split("<")[0].split(">")[0]
        r = book["recipes"][name]
        out[name] = {"machine": r["machine"], "bank": r["machine"], **({"fixed": True} if not r["eu"] else {}), "in": r["in"], "out": r["out"], "eut": r["eu"], "ticks": r["ticks"], **({"heat": r["heat"]} if r.get("heat") else {}), **have[r["machine"]]}
    return out


def need(lines, order, stock=(), loaded=(), piped=()):
    """Runs that each line still has to finish for the order, and the raw goods that are short.
    stock is what lies in storage. loaded are runs whose input is in the machines already. piped goods are always there."""
    maker, stock, loaded = {}, dict(stock), dict(loaded)
    for n, l in lines.items():
        for g in l["out"]: maker.setdefault(g, n)
    seen, back = set(), []
    def go(n):  # Makers come after everything that uses them.
        if n is None or n in seen: return
        seen.add(n)
        for g in lines[n]["in"]: go(maker.get(g))
        back.append(n)
    for g in order: go(maker.get(g))
    want, left = Counter(order), dict.fromkeys(lines, 0)
    for n in reversed(back):
        left[n] = max(0, *(math.ceil((want[g] - stock.get(g, 0)) / k) for g, k in lines[n]["out"].items() if maker[g] == n))
        for g, k in lines[n]["in"].items(): want[g] += k * max(0, left[n] - loaded.get(n, 0))
    return left, {g: k - stock.get(g, 0) for g, k in want.items() if g not in maker and g not in piped and k > stock.get(g, 0)}


class Steer:
    def __init__(self, lines, order, roster, age, facts=FACTS):
        self.lines, self.roster, self.age, self.facts = {n: dict(l) for n, l in lines.items()}, roster, age, facts
        self.orders = {}  # name: goods, priority and, for the parts of a machine, the plan they belong to.
        if order: self.want("order", order)
        self.limit = {k: number(v) for k, v in facts["limits"].items()}
        self.record = Record(self.limit["keep"])
        self.plans, self.next, self.asked = [], 1, None
        self.visit, self.fetch, self.rest = {}, {}, {}  # Open visits and trips for raw goods, and when standing work was done last.
        self.said, self.stopped = [], []
        self.fuel = {}  # Open work of the fuel keeper.
        self.steps = set()  # Steps of the plan that are done. Some standing work begins with one.

    # Orders

    def want(self, name, goods, lines=(), priority=0, plan=None):
        """One more order. lines are what it needs, a line that is known already stays as it is. The same name again replaces its goods."""
        for n, l in dict(lines).items(): self.lines.setdefault(n, dict(l))
        self.orders[name] = dict(goods=dict(goods), priority=priority, plan=plan)

    def collect(self, name): return self.orders.pop(name)["goods"]

    @property
    def order(self): return self.total()

    def total(self, parts=True):
        out = Counter()
        for o in self.orders.values():
            if parts or not o["plan"]: out.update(o["goods"])
        return dict(out)

    def ready(self, stock):
        """Orders whose goods are all in storage, the most urgent first. What one of them takes is not there for the next."""
        used, out = Counter(), []
        for name, o in sorted(self.orders.items(), key=lambda x: -x[1]["priority"]):
            used.update(o["goods"])
            if all(stock.get(g, 0) >= used[g] for g in o["goods"]): out.append(name)
        return out

    def step(self, now, seen, stock, loaded=(), scaling=True):
        """seen: lines, power and cpu as in Record.see. A line that is filled by hand also says lasts, the minutes that each of its machines still runs.
        Effects: {line, add} or {line, set} for a changed machine, {supply}, {cpus}, {fill: line} after a visit, {bring: good, count},
        {use: goods} when a builder takes goods for a new machine out of storage."""
        self.record.see(now, seen["lines"], seen.get("power"), seen.get("cpu"))
        effects, events = self.land()
        effects += self.supply_parts(now, stock)
        if not effects:  # What was seen is older than what just got finished.
            left, short = need(self.lines, self.order, stock, loaded, self.facts["piped"])
            self.visits(now, seen["lines"], stock, left, loaded)
            events += self.bring(short)
            if scaling and (self.asked is None or now >= self.asked + self.limit["every"]):
                self.asked = now
                self.review(need(self.lines, self.total(False), stock, loaded, self.facts["piped"])[0])
                events += self.crafting(seen.get("cpu")) + self.decide(now, left, stock)
        self.meanwhile(now)
        return dict(effects=effects, events=events)

    # What holds it up

    def planned(self):
        """The lines as they stand when everything on the way is built, and the power and CPUs that come with it."""
        lines, more = {n: dict(l) for n, l in self.lines.items()}, Counter()
        for p in self.plans:
            for u in p["units"]:
                e = u["effect"]
                if u["state"] != "open": continue
                for n in mates(lines, e["line"]) if "line" in e else ():
                    if "add" in e: lines[n]["count"] += e["add"]
                    if "set" in e: lines[n].update(e["set"])
                more.update({k: e[k] for k in ("supply", "cpus") if k in e})
        return lines, more

    def slower(self, name):
        """How much longer a run takes than the sums say, for example because of repairs. 1 when nothing is wrong or known."""
        m, l = self.record.line(name), self.lines[name]
        if m["runs"] < 3 or m["busy"] < scale.BUSY: return 1
        now = scale.run(l)
        factor = m["busy"] * l["count"] * scale.MINUTE / now["ticks"] / m["rate"] if now["ok"] else 1
        return factor if factor > 1.25 else 1

    def seen(self, name):
        """What was measured at a line. When its machines did other work, that counts as busy too."""
        m, others = self.record.line(name), [n for n in mates(self.lines, name) if n != name]
        if m["busy"] is not None and others: m["busy"] = min(1, m["busy"] + sum(self.record.line(n)["busy"] or 0 for n in others))
        return m

    def minutes(self, lines, left):
        """How long each line needs for its own part of the order. The longest one sets the end of it. Of lines on the same machines the longest gets the time of all."""
        out = {}
        for n, l in lines.items():
            r = scale.run(l)
            out[n] = 0 if not left[n] else left[n] * self.slower(n) * r["ticks"] / l["count"] / scale.MINUTE if r["ok"] and l["count"] else math.inf
        for bank in {l["bank"] for l in lines.values() if l.get("bank")}:
            rows = [n for n, l in lines.items() if l.get("bank") == bank]
            out[max(rows, key=out.get)] = sum(out[n] for n in rows)
        return out

    def spare(self, lines, more, left):
        """EU/t that is free when every line of the order runs at full load, with what is being built."""
        r = {n: scale.run(l) for n, l in lines.items()}
        other = self.record.other({n: scale.run(l)["eut"] for n, l in self.lines.items()})
        return (self.record.supply() + more["supply"]) * (1 - self.limit["reserve"]) - max(0, other) - sum(
            max(r[m]["eut"] * lines[m]["count"] for m in mates(lines, n) if left[m]) for n in lines if left[n] and n == next(m for m in mates(lines, n) if left[m]))

    def reason(self, name, left, cpus=None):
        """Why the slowest line is slow: (cause, line, good). When it lacks something, the search goes up to the line that makes it."""
        maker = {g: n for n, l in self.lines.items() for g in l["out"]}
        changing = {n for p in self.plans for u in p["units"] if u["state"] == "open" and u["effect"].get("line") for n in mates(self.lines, u["effect"]["line"])}
        at, path = name, []
        while True:
            path.append(at)
            m = self.seen(at)
            if m["minutes"] < self.limit["settle"]: return "watch", at, None
            if m["busy"] >= scale.BUSY: return "machine", name, None  # Whoever feeds it runs, so its hunger will pass.
            if "power" in m["waits"]: return "power", at, None
            if not m["waits"] and self.lines[at].get("hand"): return "machine", name, None  # The next visit fills it, and more machines need fewer visits.
            if not m["waits"]: return scale.cause(m["busy"], cpus=cpus if self.lines[at].get("auto") else None)["cause"], at, None
            good = m["waits"][0]; up = maker.get(good)
            if up in changing or good in self.fetch: return "machine", name, None
            if up is None or up in path or not left[up]: return "hands", at, good  # It is there and does not arrive.
            at = up

    # What to do about it

    def parts(self, facts, key, line, change=()):
        """What one change takes out of storage: {good: count}. The name of a coil comes from the line, or from the better coil."""
        coil = {**line, **dict(change)}.get("coil", "").lower().replace("-", "_")
        return {g.format(coil=coil): number(n) for g, n in facts.get("goods", {}).get(key, {}).items()}

    def price(self, name, goods, stock, lines):
        """(runs of the machines of this line, minutes, how many are paid already) for the goods of one more machine."""
        if not goods: return 0, 0, 0
        free = {g: max(0, stock.get(g, 0) - self.order.get(g, 0)) for g in goods}
        left, short = need(lines, goods, piped=self.facts["piped"])
        own = scale.run(lines[name])["ticks"] if scale.run(lines[name])["ok"] else math.inf
        runs = sum(left[n] * scale.run(lines[n])["ticks"] / own for n in mates(lines, name) if left[n])
        late = max(self.minutes(lines, left).values(), default=0) + sum(number(self.facts["bring"].get(g, {}).get("minutes", 0)) * n for g, n in short.items() if g in goods)
        return math.ceil(runs), late, min(free[g] // n for g, n in goods.items())

    def decide(self, now, left, stock=()):
        events = []
        if not self.record.seen: return events
        for _ in self.lines:
            lines, more = self.planned(); times = self.minutes(lines, left)
            name = max(times, key=times.get)
            if times[name] < self.limit["least"] or name in self.stopped or any(p["line"] in mates(lines, name) for p in self.plans): break
            why, at, good = self.reason(name, left, (self.record.seen[-1][3] or {}).get("count"))
            spare = self.spare(lines, more, left)
            if why == "power":
                if not more["supply"]: events.append(self.power_first(now, max(1, -spare), at))
                break
            if why in ("hands", "push"):
                events += self.feed(now, why, at, good)
                break
            if why == "watch": break
            facts, plant = self.about(lines[name]), self.facts["power"].get(self.age)
            power = self.work(plant["work"], plant["title"]) if plant else []
            ways = {k: self.work(facts[k], facts["title"], lines[name]) for k in set(KEY.values()) if k in facts}
            size = dict(eut=self.net(plant), minutes=sum(w[3] for w in power)) if plant else None
            build = {k: sum(w[3] for w in work) for k, work in ways.items()}
            runs = left[name] * self.slower(name)
            if len(mates(lines, name)) > 1 and times[name] < math.inf: runs = times[name] * lines[name]["count"] * scale.MINUTE / scale.run(lines[name])["ticks"]
            job = {**lines[name], "left": math.ceil(runs)}
            goods = {k: self.price(name, self.parts(facts, k, lines[name]), dict(stock), lines) for k in ways}
            try: pick = scale.choose(job, spare, most=max(number(facts["most"]), job["count"]), build=build, plant=size, hands=self.hands(now, ways["machine"], power), goods=goods)
            except ValueError as e:
                events += self.once(name, f"{name} cannot run: {e}")
                break
            pick = pick["power_first"] or pick["do"]
            wins = times[name] - pick["minutes"]
            if pick["what"] == "wait" or wins < max(self.limit["least"], self.limit["share"] * (times[name] if times[name] < math.inf else 0)): break
            events.append(self.build(now, name, pick, spare, facts, plant, times[name]))
        return events

    def hands(self, now, *jobs):
        """How many can build at the same time. More workers than places at the workbench do not help."""
        n, r = max(1, sum(now - w.seen < 5 for w in self.roster.workers.values())), self.roster
        for work in jobs:
            held = Counter()
            for _, kind, _, minutes in work:
                for k, m in number(r.kinds.get(kind, {}).get("needs", {})).items(): held[k] += m * minutes
            n = min([n] + [sum(w[3] for w in work) * r.capacity.get(k, 1) / m for k, m in held.items() if m])
        return n

    def net(self, plant): return plant["eut"] * (1 - self.limit["reserve"])

    def about(self, line): return {**self.facts["machines"]["default"], **self.facts["machines"].get(line["machine"], {})}

    def work(self, steps, title, line=None):
        """(step, kind, item, minutes) with the measured minutes where there are some."""
        took, out = self.roster.times(), []
        for s in steps:
            if s["step"] == "fill" and not (line or {}).get("hand"): continue
            key = (s["kind"], f"{title}: {s['step']}")
            out.append((s["step"], *key, took.get(key, number(s["minutes"]))))
        return out

    def unit(self, plan, work, effect, priority, wait=(), plot=None, goods=None):
        """One machine or power plant as tasks one after the other. wait are tasks that have to be done before it is switched on.
        goods, such as coils, become an order of their own. The parts can be made meanwhile, only what comes after them waits."""
        ids, last, takes = [], next((i for i, w in enumerate(work) if w[0] == "connect"), len(work) - 1), min(1, len(work) - 1)
        order = f"parts-{plan['id']}-{len(plan['units'])+1}" if goods else None
        if goods: self.want(order, goods, priority=self.facts["priority"]["parts"], plan=plan["id"])
        for i, (step, kind, item, minutes) in enumerate(work):
            id = f"scale-{plan['id']}-{len(plan['units'])+1}-{i+1}"
            self.roster.add(kind, item, id=id, minutes=minutes, after=(*ids[-1:], *(wait if i == last else ())), priority=priority - .02 * len(plan["units"]) + i * self.facts["priority"]["step"],
                            **({"place": plot} if plot and i else {}), **({"ready": LATER, "info": {"takes": dict(goods)}} if goods and i == takes else {}))
            ids.append(id)
        plan["units"].append(dict(ids=ids, wait=list(wait), effect=effect, state="open", goods=order, holds=ids[takes] if goods else None))
        return ids[-1]

    def supply_parts(self, now, stock):
        """Let the builders begin whose goods are there, and hand those over that somebody has taken."""
        effects, there = [], set(self.ready(dict(stock)))
        for u in (u for p in self.plans for u in p["units"] if u["state"] == "open" and u.get("goods")):
            t = self.roster.tasks.get(u["holds"])
            if t is None or t.state in ("taken", "done"):
                effects.append({"use": self.collect(u["goods"])})
                u["goods"] = None
            elif u["goods"] in there: t.ready = min(t.ready, now)
            elif t.state == "open": t.ready = LATER  # Something more urgent took them.
        return effects

    def plan(self, now, line, what, **more):
        p = dict(id=self.next, line=line, what=what, at=now, units=[], **more)
        self.next += 1
        self.plans.append(p)
        return p

    def build(self, now, name, pick, spare, facts, plant, before):
        """The machines one by one, and before those that the grid cannot carry the power plants for them."""
        p = self.plan(now, name, pick["what"], count=pick["count"])
        first, power, built = self.facts["priority"]["machine"], [], 0
        work, change = self.work(facts[KEY[pick["what"]]], facts["title"], self.lines[name]), {k: pick[k] for k in ("hatches", "coil", "volts") if k in pick}
        plots, count = self.lines[name].get("plots", []), self.planned()[0][name]["count"]
        for i in range(pick["units"]):
            while plant and pick["each"] > 0 and (i + 1) * pick["each"] > max(0, spare) + built:
                power.append(self.unit(p, self.work(plant["work"], plant["title"]), {"supply": plant["eut"]}, first))
                built += self.net(plant)
            at = i if change else count + i
            self.unit(p, work, {"line": name, "set": change} if change else {"line": name, "add": 1}, first, tuple(power), plots[at] if at < len(plots) else None, self.parts(facts, KEY[pick["what"]], self.lines[name], change))
        return dict(event="scale", line=name, what=pick["what"], count=pick["count"], power=len(power) * plant["eut"] if power else 0, before=round(before) if before < math.inf else None, minutes=round(pick["minutes"]), **change)

    def power_first(self, now, short, line):
        plant = self.facts["power"].get(self.age)
        if not plant: return dict(event="tell the lead", why=f"{line} lacks {round(short)} EU/t and nothing is known to build")
        p, n = self.plan(now, None, "power"), math.ceil(short / self.net(plant))
        for _ in range(n): self.unit(p, self.work(plant["work"], plant["title"]), {"supply": plant["eut"]}, self.facts["priority"]["power"])
        return dict(event="scale", line=line, what="power", count=n, power=n * plant["eut"])

    def feed(self, now, why, line, good):
        """The machine could do more, but its input comes too slowly. Tried once, then the lead has to look."""
        if [line, why] in self.said: return self.once(line, f"{line} still waits for {good or 'its input'}, a better feed did not help")
        self.said.append([line, why])
        f = self.facts["feed"][why]
        self.unit(self.plan(now, line, why), self.work(f["work"], f"{line}, {f['title']}"), {"feed": line}, self.facts["priority"]["feed"])
        return [dict(event="scale", line=line, what=f["title"])]

    def crafting(self, cpu):
        """Jobs that wait for a crafting CPU hold up all orders, also those that have fast machines."""
        watched, short = self.record.cpus()
        if not cpu or watched < self.limit["settle"]: return []
        n = min(short, self.limit["cpus"] - cpu["count"]) - self.planned()[1]["cpus"]
        if n < 1 or any(p["what"] == "cpu" for p in self.plans): return []
        p, c = self.plan(self.record.seen[-1][0], None, "cpu"), self.facts["cpu"]
        for _ in range(n): self.unit(p, self.work(c["work"], c["title"]), {"cpus": 1}, self.facts["priority"]["cpu"])
        return [dict(event="scale", line=None, what="crafting CPUs", count=n)]

    def once(self, about, why):
        if [about, why] in self.said: return []
        self.said.append([about, why])
        return [dict(event="tell the lead", line=about, why=why)]

    # What became of it

    def land(self):
        """Machines that got finished since the last step. When one fails, the lead decides before this line is touched again."""
        effects, events, r = [], [], self.roster
        for p in list(self.plans):
            for u in p["units"]:
                if u["state"] != "open": continue
                if all(map(r.done, u["ids"])):
                    u["state"], e = "done", u["effect"]
                    effects.append(e)
                    if u.get("goods"):  # Taken and built in between two looks.
                        effects.append({"use": self.collect(u["goods"])})
                        u["goods"] = None
                    if "add" in e:
                        for n in mates(self.lines, e["line"]):
                            self.lines[n]["count"] += e["add"]
                            self.record.forget(n, self.record.seen[-1][0])
                    for n in self.lines:  # What it waited for before says nothing any more.
                        if e.get("feed") == n or "supply" in e and "power" in self.record.line(n)["waits"]: self.record.forget(n, self.record.seen[-1][0])
                elif any(i in r.tasks and r.tasks[i].state == "parked" for i in (*u["ids"], *u["wait"])):
                    self.drop(u, "failed")
                    if p["line"] and p["line"] not in self.stopped: self.stopped.append(p["line"])
                    events.append(dict(event="tell the lead", line=p["line"], why=f"{p['what']} failed at {u['ids'][0]}, nothing more is built there until resume()"))
            if any(u["state"] == "open" for u in p["units"]): continue
            sets = [u["effect"] for u in p["units"] if "set" in u["effect"]]
            if sets and all(u["state"] == "done" for u in p["units"]):
                for n in mates(self.lines, p["line"]):
                    self.lines[n].update(sets[-1]["set"])
                    self.record.forget(n, self.record.seen[-1][0])
            self.plans.remove(p)
        for n in [n for n, id in self.visit.items() if r.done(id)]:
            del self.visit[n]
            effects.append({"fill": n})
        for g in [g for g, f in self.fetch.items() if all(map(r.done, f["ids"]))]: effects.append({"bring": g, "count": self.fetch.pop(g)["count"]})
        return effects, events

    def resume(self, line): self.stopped.remove(line)

    def drop(self, unit, state):
        unit["state"] = state
        if unit.get("goods"): self.orders.pop(unit["goods"], None)
        for i in unit["ids"]:
            if i in self.roster.tasks and self.roster.tasks[i].state != "done": self.roster.cancel(i, self.record.seen[-1][0])

    def review(self, left):
        """The order is nearly through: leave out what nobody has begun."""
        times = self.minutes(self.lines, left)
        for p in self.plans:
            if not p["line"] or times[p["line"]] >= self.limit["least"]: continue
            fresh = lambda u: u["state"] == "open" and all(i in self.roster.tasks and self.roster.tasks[i].state == "open" for i in u["ids"])
            for u in p["units"]:
                if "supply" not in u["effect"] and fresh(u): self.drop(u, "left out")
            used = {i for u in p["units"] if u["state"] == "open" for i in u["wait"]}
            for u in p["units"]:
                if "supply" in u["effect"] and fresh(u) and not used & set(u["ids"]): self.drop(u, "left out")

    # Work beside it

    def visits(self, now, seen, stock, left, loaded):
        """One visit to each bank that is filled by hand, for the time when its first machine runs dry. Lines on the same machines share it."""
        v, loaded = self.facts["visit"], dict(loaded)
        for n, l in self.lines.items():
            rows, group = seen.get(n, {}).get("lasts"), mates(self.lines, n)
            if not l.get("hand") or not rows or n != group[0]: continue
            start = sum(max(0, left[m] - loaded.get(m, 0)) for m in group)
            can = sum(max(0, min([left[m] - loaded.get(m, 0)] + [stock.get(g, 0) // k for g, k in self.lines[m]["in"].items() if g not in self.facts["piped"]])) for m in group)
            ready, open = now + max(0, min(rows) - self.limit["early"]), self.roster.tasks.get(self.visit.get(n))
            if open and open.state == "open": open.ready = ready
            if open and open.state != "done" or can < 1 or can < min(start, self.limit["refill"] * number(self.about(l)["brim"]) * len(rows)): continue
            self.visit[n] = f"visit-{n}-{self.next}"
            self.next += 1
            self.roster.add(v["kind"], f"bank {n}", id=self.visit[n], minutes=number(v["base"]) + number(v["each"]) * len(rows), ready=ready, priority=self.facts["priority"]["visit"])

    def bring(self, short):
        """Raw goods that the order will lack, before a machine waits for them."""
        events = []
        for g, n in short.items():
            who = self.facts["bring"].get(g)
            if not who: events += self.once(g, f"{math.ceil(n)} {g} are short and nobody knows how to bring them")
            elif g not in self.fetch:
                ids = self.roster.add(who["kind"], who["item"], math.ceil(n), priority=self.facts["priority"]["bring"], **({"minutes": number(who["minutes"]) * math.ceil(n)} if "minutes" in who else {}))
                self.fetch[g] = dict(ids=ids, count=math.ceil(n))
                events.append(dict(event="bring", good=g, count=math.ceil(n)))
        return events

    def meanwhile(self, now):
        """Standing work for everybody who would find nothing on the board."""
        r = self.roster
        open = [t for t in r.tasks.values() if t.state == "open"]
        for w in r.workers.values():
            if w.trip or now - w.seen >= 5: continue
            mine = next((t for t in open if not r.why_not(t, w, now)), None)
            if mine: open.remove(mine)
            for i, s in enumerate(() if mine else self.facts["meanwhile"]["work"]):
                last = r.tasks.get(self.rest.get(str(i))); ended = r.finished(self.rest.get(str(i)))
                if s["every"] and (last and last.state != "done" or ended is not None and now < ended + s["every"]) or s["kind"] not in r.kinds or s.get("from") and s["from"] not in self.steps: continue
                [id] = r.add(s["kind"], s["item"], number(r.kinds[s["kind"]]["batch"]["size"]), minutes=s.get("minutes", number(r.kinds[s["kind"]]["minutes"])), id=f"meanwhile-{self.next}", priority=1)
                if r.why_not(r.tasks[id], w, now): del r.tasks[id]
                else:
                    self.next, self.rest[str(i)] = self.next + 1, id
                    break

    def keeper(self, now, fuel=(), rigs=()):
        """Work for the fuel keeper, for the time when it has to go. fuel: {name, litres, rate (a second), way, refining (minutes), capacity}.
        rigs: miners, pumps and drilling plants as {name, left, rate (a minute), way, at}. A new reading moves the time of a task that nobody has yet."""
        k, r, events = self.facts["keeper"], self.roster, []
        rows = []
        for f in fuel:
            g = power.refill(f["litres"], f["rate"], 60 * f.get("way", number(k["way"])), 60 * f.get("refining", 0), f.get("capacity"), 60 * number(k["safety"]))
            if g["lasts"] == math.inf: continue
            if g["tank_too_small"]: events += self.once(f["name"], f"The tank of {f['name']} is too small for the way: build a bigger one or a pipe")
            if g["late"]: events += self.once(f["name"], f"{f['name']} runs dry before new fuel can be here. Take machines off until then")
            rows.append((f"fuel {f['name']}", now + g["leave_in"] / 60, number(k["round"]), None))
        for g in rigs:
            if g["rate"] <= 0: continue
            rows.append((f"move {g['name']}", now + max(0, g["left"] / g["rate"] - g.get("way", number(k["way"])) - number(k["move"])), number(k["move"]), g.get("at")))
        for item, ready, minutes, at in rows:
            t = r.tasks.get(self.fuel.get(item))
            if t and t.state != "done":
                if t.state == "open": t.ready = ready
            elif ready <= now + number(k["ahead"]):
                self.fuel[item] = f"keeper-{self.next}"
                self.next += 1
                r.add(k["kind"], item, id=self.fuel[item], minutes=minutes, ready=ready, priority=self.facts["priority"]["fuel"], **({"place": at} if at else {}))
        return events

    def asked_for(self):
        """Names on the board that this still looks at, for prune()."""
        units = [u for p in self.plans for u in p["units"]]
        return {*(i for u in units for i in (*u["ids"], *u["wait"])), *self.visit.values(), *self.rest.values(), *self.fuel.values(), *(i for f in self.fetch.values() for i in f["ids"])}

    # Surviving a restart, together with the board

    KEEP = ("lines", "orders", "age", "plans", "next", "asked", "visit", "fetch", "rest", "said", "stopped", "fuel")

    def dump(self): return json.dumps({**{k: getattr(self, k) for k in self.KEEP}, "steps": sorted(self.steps), "record": self.record.dump()})

    def load(self, text):
        d = json.loads(text)
        for k in self.KEEP: setattr(self, k, d[k])
        self.steps = set(d["steps"])
        self.record.load(d["record"])
