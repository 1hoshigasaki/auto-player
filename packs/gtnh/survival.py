"""Go or no go: what a bot still lacks for a planet, a ritual or a fight, and its next armor upgrade. Facts sit in survival.json.

    python packs/gtnh/survival.py goals
    python packs/gtnh/survival.py check moon kit.json      go, or what is missing and why
    python packs/gtnh/survival.py check meteor kit.json --meteor CallistoMeteor
    python packs/gtnh/survival.py list mars                the whole list for a goal, with what to do when something runs out
    python packs/gtnh/survival.py next --age hv table pieces

A kit is {"wears": [names], "carries": {name: count}, "state": {name: value}}. Names are ours or item IDs of the game.
Fitted armor augments are worn as "aug:jetpack". What the kit does not say counts as missing: a guess is no reason to launch."""
import argparse, json, re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "survival.json").read_text(encoding="utf-8"))
AGES, GOALS, ARMOR = DATA["ages"], DATA["goals"], DATA["armor"]
AUGMENTS = {a["id"]: a for a in DATA["augments"]}
SLOTS = ("protection", "movement", "utility")
RITUAL_COST = 100000  # Start of the Mark of the Falling Tower, on top of the price of the meteor.


def plain(name):
    """Our name for an item ID. Tanks lose their damage number, all else keeps it."""
    known = DATA["items"]
    return known.get(name) or known.get(name.rsplit(":", 1)[0] if name.count(":") > 1 else name + ":0") or bare(name)


def bare(name):
    """The game says mod:item:0 where our table often says mod:item. Both are the same thing."""
    return name[:-2] if name.count(":") > 1 and name.endswith(":0") else name


def kit(vitals, items=(), **state):
    """The kit of a bot from the answer of its command vitals and the items of its state. What a mod did not tell stays unknown, and so does what only a look around can tell: pass that as state."""
    part = lambda name: vitals[name] if isinstance(vitals.get(name), dict) else {}
    space, blood, thaum, out = part("space"), part("blood"), part("thaum"), {}
    if "units" in space: out["air"] = sum(space["units"])
    for name, row, field in (("lp", blood, "lp"), ("orb_max", blood, "most"), ("armor_charge_percent", vitals, "charge"), ("free_slots", vitals, "free"), ("health", vitals, "health")):
        if field in row: out[name] = row[field]
    if "warp" in thaum: out["warp"] = sum(thaum.get(k, 0) for k in ("warp", "sticky", "temporary"))
    bag = Counter()
    for i in items:
        bag[i["item"]] += i["count"]
        if i.get("food"): bag["food"] += i["count"]
        if bare(i["item"]) in ("minecraft:cobblestone", "minecraft:dirt", "minecraft:netherrack", "minecraft:stone", "minecraft:end_stone"): bag["block"] += i["count"]
        if (i.get("tool") or {}).get("left", 1) <= 0: continue  # Broken.
        for word, form in DATA["words"].items():
            if word != "about" and (re.search(form, str(i.get("name", "")).lower()) or re.search(form, i["item"].lower())): bag[word] += i["count"]
    if "armor" in vitals:  # Each point takes 4% away. The mechanical armor has its own way and says at least 75.
        whole = sum(isinstance(w, str) and "Mech" in w for w in vitals.get("wears", [])) >= 4
        for p in vitals.get("power", []):
            if "boots" in str(p.get("item", "")).lower() and "eu" in p: out["boots_eu"] = p["eu"]
        out["armor_block_percent"] = max(75 if whole and out.get("armor_charge_percent", 0) > 5 else 0, min(80, 4 * vitals["armor"]))
    return {"wears": list(vitals.get("wears", [])), "carries": dict(bag), "state": {**out, **state}}


def worn(kit):
    """Names of what is worn. Sets count only when all their pieces are there."""
    raw, seen = list(kit.get("wears", [])), Counter()
    for n in raw: seen[plain(n)] += 1
    for name, s in DATA["sets"].items():
        parts = s.get("items") or [f"{s['item']}:{d}" for d in s["damage"]]
        got = {bare(n) for n in raw}
        if all(bare(p) in got for p in parts): seen[name] += 1
    return seen


def carried(kit):
    out = Counter()
    for n, k in kit.get("carries", {}).items(): out[plain(n)] += k
    return out


def air_time(units): return units * DATA["oxygen"]["ticks_per_unit"] / 20  # seconds


def facts(goal, meteor=None):
    """The goal with the numbers its checks refer to. Price and radius of a meteor come from magic.json."""
    if goal not in GOALS: raise ValueError(f"no goal called {goal}")
    g = dict(GOALS[goal])
    if goal == "meteor":
        if meteor:
            table = json.loads((HERE / "magic.json").read_text(encoding="utf-8"))["meteors"]["table"]
            hit = next((m for m in table if m["id"] == meteor), None)
            if not hit: raise ValueError(f"no meteor called {meteor}")
            g.update(cost=hit["lp"], radius=hit["radius"])
        g.update(cost_all=g["cost"] + RITUAL_COST, danger=8 * g["radius"], cost=max(g["cost"], RITUAL_COST))
    return g


def applies(when, g, wears):
    for key, want in (when or {}).items():
        if key == "_powered_armor":
            if not any(n.startswith("aug:") or n in ("mech_armor", "quantum_set", "nano_set") for n in wears): return False
        elif key == "pressure":
            if g.get(key, 0) < want: return False
        elif g.get(key) != want: return False
    return True


def lacks(need, g, wears, bag, state):
    """None when the need is met, else what to say about it."""
    for n in need.get("or_hold", []):
        if wears[n] or bag[n]: return None
    if "wear" in need or "hold" in need:
        names, n = need.get("wear") or need["hold"], need.get("count", 1)
        have = sum(wears[x] + (bag[x] if "hold" in need else 0) for x in names)
        return None if have >= n else f"{'wear' if 'wear' in need else 'take'} {n} of: {', '.join(names)} (has {have})"
    if "carry" in need:
        short = [f"{n - bag[x]} {x}" for x, n in need["carry"].items() if bag[x] < n]
        return "take " + ", ".join(short) if short else None
    if need.get("suit"):
        s = DATA["suits"]
        return None if any(wears[x] for x in s["one_piece"] + s["sets"]) else "wear a pressure suit: " + ", ".join(s["one_piece"] + s["sets"])
    key, value = need["state"], state.get(need["state"])
    if value is None: return f"{key} is not known, find out first"
    if "is" in need: return None if value is need["is"] else f"{key} must be {str(need['is']).lower()}"
    sign = "at_least" if "at_least" in need else "at_most"
    limit = need[sign]
    if isinstance(limit, str): limit = g[limit]
    fine = value >= limit if sign == "at_least" else value <= limit
    return None if fine else f"{key} is {value}, {sign.replace('_', ' ')} {limit} is needed"


def checks(goal, meteor=None, wears=()):
    g = facts(goal, meteor)
    rows = DATA["space_checks"] if g["kind"] == "space" else g["checks"]
    return g, [c for c in rows if applies(c.get("when"), g, wears)]


def check(goal, kit, meteor=None):
    """{"go", "missing": [what, why, id], "advice": [...], "dangers": [...]}"""
    wears, bag, state = worn(kit), carried(kit), kit.get("state", {})
    g, rows = checks(goal, meteor, wears)

    def look(rows):
        said = ((c, lacks(c["need"], g, wears, bag, state)) for c in rows)
        return [{"id": c["id"], "what": s, "why": c["why"]} for c, s in said if s]
    missing = look(rows)
    advice = look(c for c in DATA["space_advice"] if goal in c.get("only", [goal]) and applies(c.get("when"), g, wears)) if g["kind"] == "space" else []
    return {"goal": goal, "go": not missing, "missing": missing, "advice": advice, "dangers": g.get("dangers", [])}


def runs_out(goal, what):
    """What to do when a thing of the list runs out on the way."""
    return next(c["runs_out"] for c in checks(goal)[1] if c["id"] == what)


def fits(frame, augments):
    """True when the augments fit into the slots of one frame. Prismatic slots take any kind."""
    room, spare = ARMOR["frames"][frame], ARMOR["frames"][frame]["prismatic"]
    used = Counter(AUGMENTS[a]["slot"] for a in augments)
    return sum(max(0, used[s] - room[s]) for s in SLOTS) <= spare


def next_upgrade(age, has=()):
    """The next best armor step for this age, or None when all that is worth it is there. `has` holds IDs of the steps done."""
    if age not in AGES: raise ValueError(f"no age called {age}")
    now, has = AGES.index(age), set(has)
    for a in list(AUGMENTS.values()):  # A better augment used up the one before.
        if a["id"] in has and a.get("replaces"): has.add(a["replaces"])
    for old, new in (("core_quantum", "core_living"), ("core_nano", "core_quantum"), ("frames_iv", "frames_zpm"), ("frames_hv", "frames_iv")):
        if new in has: has.add(old)
    if now < AGES.index("hv"):
        for b in DATA["before"]:
            if AGES.index(b["age"]) <= now and b["id"] not in has and not b.get("optional"): return dict(b)
        return None
    skip = {a["replaces"] for a in AUGMENTS.values() if a.get("replaces") and a["id"] in has}
    for step in DATA["order"]:
        if step in has or step in skip: continue
        a = AUGMENTS.get(step)
        when = a["age"] if a else DATA["basics"][step][0]
        if AGES.index(when) > now: continue
        if a: return {k: a[k] for k in ("id", "age", "what", "piece", "slot", "eu", "why", "item", "needs")} | {"made": a.get("made", "recipe not read, see NEI")}
        return {"id": step, "age": when, "what": DATA["basics"][step][1], "why": "Augments of this step need it"}
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    s = p.add_subparsers(dest="do", required=True)
    s.add_parser("goals")
    for name in ("check", "list"):
        q = s.add_parser(name); q.add_argument("goal"); q.add_argument("--meteor")
        if name == "check": q.add_argument("kit")
    q = s.add_parser("next"); q.add_argument("--age", required=True); q.add_argument("has", nargs="*")
    a = p.parse_args(argv)
    if a.do == "goals": print("\n".join(f"{n}: {g['kind']}, {g['age']}" for n, g in GOALS.items()))
    elif a.do == "check": print(json.dumps(check(a.goal, json.loads(Path(a.kit).read_text(encoding="utf-8")), a.meteor), indent=1))
    elif a.do == "list":
        for c in checks(a.goal, a.meteor)[1]: print(f"{c['id']}: {json.dumps(c['need'])}\n   why: {c['why']}\n   runs out: {c['runs_out']}")
    else: print(json.dumps(next_upgrade(a.age, a.has), indent=1))


if __name__ == "__main__": main()
