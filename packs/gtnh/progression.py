"""The plan from an empty world to the first LuV machines as data (progression.json) and the choice of the next tasks. Nothing here knows GTNH, any pack can bring its own file.

  python packs/gtnh/progression.py hv [--done stone,steam,lv,mv,hv_hull]   one age as a checklist
  python packs/gtnh/progression.py next --done stone,steam_boiler          tasks that can start now (add --workers 3)
  python packs/gtnh/progression.py path                                    longest chain to the end of the plan
  python packs/gtnh/progression.py parallel mv_silicon                     what others can do at the same time
  python packs/gtnh/progression.py check                                   errors in the file

--done takes milestone ids and whole ages.
"""
import argparse, json, sys
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).with_name("progression.json")
KINDS = ("infrastructure", "power", "processing", "tech", "exploration", "food", "optional")
TEXT, LISTS = ("id", "title", "why"), ("needs", "items", "quests", "links", "parallel")


def problems(data):
    """All errors in the file as text, empty when it is fine."""
    found, items, age_of = [], {}, {}
    order = list(data.get("ages", {}))
    for age in order:
        for m in data["ages"][age]:
            name = m.get("id", "?")
            if name in items:
                found.append(f"{name}: id used twice")
            items[name], age_of[name] = m, age
            found += [f"{name}: {k} is missing" for k in TEXT if not isinstance(m.get(k), str) or not m[k]]
            found += [f"{name}: {k} is no list" for k in LISTS if not isinstance(m.get(k), list)]
            found += [f"{name}: {k} is not true or false" for k in ("gate", "verified") if not isinstance(m.get(k), bool)]
            if m.get("kind") not in KINDS:
                found.append(f"{name}: unknown kind {m.get('kind')}")
            if m.get("who") not in ("lead", "worker"):
                found.append(f"{name}: who must be lead or worker")
            if type(m.get("hands", 1)) is not int or m.get("hands", 1) < 1:
                found.append(f"{name}: hands must be 1 or more")
            if m.get("gate") and m.get("kind") == "optional":
                found.append(f"{name}: an optional task can not be a gate")
            if m.get("verified") and not (m.get("quests") or m.get("links")):
                found.append(f"{name}: verified without a source")
    if found:
        return found
    for name, m in items.items():
        for n in m["needs"] + m["parallel"]:
            if n not in items:
                found.append(f"{name}: unknown id {n}")
        for n in m["needs"]:
            if n in items and order.index(age_of[n]) > order.index(age_of[name]):
                found.append(f"{name}: needs {n} from a later age")
            if n in items and items[n]["kind"] == "optional" and m["kind"] != "optional":
                found.append(f"{name}: needs the optional {n}")
    goal = data.get("goal", {})
    for n in [goal.get("circuit"), goal.get("end"), *goal.get("machines", []), *(x.get("milestone") for x in data.get("coils", []) + data.get("circuits", []))]:
        if n and n not in items:
            found.append(f"goal, coils or circuits: unknown id {n}")
    if found:
        return found
    for age in order:
        if not any(m["gate"] for m in data["ages"][age]):
            found.append(f"{age}: no gate")
    # walk as a run would: whatever never becomes free is in a cycle or behind one
    done, left = set(), dict(items)
    gates = {a: {m["id"] for m in data["ages"][a] if m["gate"]} for a in order}
    while True:
        free = [n for n, m in left.items() if set(m["needs"]) <= done and all(gates[a] <= done for a in order[:order.index(age_of[n])])]
        if not free:
            break
        done.update(free)
        for n in free:
            del left[n]
    found += [f"{n}: {'gate ' if m['gate'] else ''}can never start, cycle in its needs or before them" for n, m in left.items()]
    if not found:
        plan = Plan(data)
        found += [f"{n}: {p} is not parallel, one waits for the other" for n in items for p in items[n]["parallel"] if p not in plan.parallel(n)]
    return found


class Plan:
    def __init__(self, data):
        self.data, self.ages = data, data["ages"]
        self.order = list(self.ages)
        self.items = {m["id"]: m for a in self.order for m in self.ages[a]}
        self.age_of = {m["id"]: a for a in self.order for m in self.ages[a]}
        self.gates = {a: [m["id"] for m in self.ages[a] if m["gate"]] for a in self.order}
        # the gates of the age before stand in for all older ages
        self.before = {n: set(m["needs"]) | set(self.gates[self.order[i - 1]] if (i := self.order.index(self.age_of[n])) else ()) for n, m in self.items.items()}
        self.after = {n: {k for k in self.items if n in self.before[k]} for n in self.items}
        self.behind, self.chain = lru_cache(None)(self._behind), lru_cache(None)(self._chain)

    def _behind(self, name):
        """All that waits for it, optional tasks left out."""
        return frozenset(x for n in self.after[name] for x in (self.behind(n) | ({n} if self.items[n]["kind"] != "optional" else set())))

    def _chain(self, name):
        """Longest row of tasks from this one to the end, itself counted. This is the critical path."""
        return max(([name, *self.chain(n)] for n in sorted(self.after[name]) if self.items[n]["kind"] != "optional"), key=len, default=[name])

    def expand(self, done):
        """Ages in the list become all their tasks. Unknown names are an error, a typo must not pass as done."""
        out = set()
        for n in done:
            if n in self.ages:
                out.update(m["id"] for m in self.ages[n])
            elif n in self.items:
                out.add(n)
            else:
                raise KeyError(f"unknown milestone or age: {n}")
        return out

    def ready(self, done):
        done = self.expand(done)
        return [n for n in self.items if n not in done and all(set(self.gates[a]) <= done for a in self.order[:self.order.index(self.age_of[n])]) and set(self.items[n]["needs"]) <= done]

    def rank(self, name):
        """Small is first: needed before optional, long chain, many waiting, gate, older age."""
        m = self.items[name]
        return m["kind"] == "optional", -len(self.chain(name)), -len(self.behind(name)), not m["gate"], self.order.index(self.age_of[name]), name

    def next(self, done, workers=5, busy=()):
        """Tasks to start now, most urgent first, at most one for each worker. busy: already given out."""
        busy = self.expand(busy)
        return [self.items[n] for n in sorted((n for n in self.ready(done) if n not in busy), key=self.rank)][:max(0, workers)]

    def share(self, done, workers=5, busy=()):
        """(worker number, task id) for every worker. Left over workers join tasks that several can do."""
        tasks = self.next(done, workers, busy)
        out, room = [(i, m["id"]) for i, m in enumerate(tasks)], {m["id"]: m.get("hands", 1) - 1 for m in tasks}
        while len(out) < workers and any(room.values()):
            for n in [n for n in room if room[n]][:workers - len(out)]:
                out.append((len(out), n))
                room[n] -= 1
        return out

    def _all_before(self, name):
        seen, todo = set(), [name]
        while todo:
            for n in self.before[todo.pop()] - seen:
                seen.add(n)
                todo.append(n)
        return seen

    def parallel(self, name):
        """Tasks of the same age that neither wait for it nor hold it up."""
        mine = self._all_before(name)
        return [m["id"] for m in self.ages[self.age_of[name]] if m["id"] != name and m["id"] not in mine and name not in self._all_before(m["id"])]

    def path(self):
        return max((self.chain(n) for n in self.items if not self.before[n]), key=len)

    def checklist(self, age, done=()):
        done, free = self.expand(done), set(self.ready(done))
        out = [f"{age}: {sum(m['id'] in done for m in self.ages[age])} of {len(self.ages[age])} done, * = gate, > = can start now, ? = not confirmed"]
        for m in self.ages[age]:
            n = m["id"]
            out.append(f"[{'x' if n in done else ' '}]{'>' if n in free else ' '}{'*' if m['gate'] else ' '} {n}: {m['title']} ({m['kind']}, {m['who']}{', up to ' + str(m['hands']) if m.get('hands', 1) > 1 else ''}){'' if m['verified'] else ' ?'}")
            if m["items"]:
                out.append("         " + ", ".join(show(i) for i in m["items"]))
            if m["needs"] and n not in done:
                out.append("         after " + ", ".join(m["needs"]))
        return "\n".join(out)


def show(item):
    amount = f"{item['amount']} {item.get('unit', '')}".strip() + " " if "amount" in item else ""
    return ("about " if item.get("verified") is False else "") + (f"{item['name']} {amount}".strip() if item.get("unit") else f"{amount}{item['name']}")


def load(path=FILE):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if found := problems(data):
        raise ValueError("\n".join(found))
    return Plan(data)


def next(done, workers=5, busy=(), path=FILE):
    return load(path).next(done, workers, busy)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", help="an age, next, path, parallel or check")
    p.add_argument("name", nargs="?", help="milestone for parallel")
    p.add_argument("--done", default="", help="ids and ages, with commas")
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--file", default=FILE)
    a = p.parse_args(argv)
    done = [x.strip() for x in a.done.split(",") if x.strip()]
    try:
        plan = load(a.file)
        if a.what == "check":
            print(f"ok, {len(plan.items)} milestones, {sum(map(len, plan.gates.values()))} gates, longest chain {len(plan.path())}")
        elif a.what == "path":
            print("\n".join(f"{i:3} {n}: {plan.items[n]['title']}" for i, n in enumerate(plan.path(), 1)))
        elif a.what == "parallel":
            if a.name not in plan.items:
                raise KeyError(f"unknown milestone: {a.name}")
            print("\n".join(plan.parallel(a.name)))
        elif a.what == "next":
            for m in plan.next(done, a.workers):
                print(f"{m['id']}: {m['title']} ({m['who']}, up to {m.get('hands', 1)}), {len(plan.behind(m['id']))} wait, chain {len(plan.chain(m['id']))}\n    {m['why']}")
        elif a.what in plan.ages:
            print(plan.checklist(a.what, done))
        else:
            raise KeyError(f"unknown age or word: {a.what}, ages are {', '.join(plan.order)}")
    except (KeyError, ValueError, OSError) as e:
        print(e.args[0] if isinstance(e, KeyError) else e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
