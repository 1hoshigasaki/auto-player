"""Is another way to a good really better than more of what we have? The lead asks this, for any good at all.

    python packs/gtnh/sources.py compare '{"good":"hydrogen","want":4000,"options":[{"name":"electrolyzers","now":4,"rate":125,"eut":30,"build":10,"steps":3},{"name":"gas siphon","rate":9000,"eut":7680,"build":900}]}'
    python packs/gtnh/sources.py note hydrogen "gas siphon" '{"build":1400,"rate":7000,"why":"the space station took two days"}'
    python packs/gtnh/sources.py hints hydrogen | notes [GOOD]

want and rate count for one minute. For each option: rate and eut of one unit, build = minutes of work for one, now = how many stand, hands = minutes of
work a day for each unit, steps = how many times it can be overclocked (each doubles the rate for four times the power, or say "perfect" for the same energy),
inputs = {good: amount a minute for one unit}, prices = {good: minutes of work for one}. first = minutes once, for research, a station or a road.
power = minutes of work that one more EU/t costs us now, days = how long it has to pay (7).

What stands is counted scaled up and overclocked, so a new way has to beat the best form of the old one, not its present form. What somebody measured in the
game (note) beats every number that is only read. A new way that nobody has tried is never built in full: one unit first, and the old one keeps running."""
from pathlib import Path
import json, math, os, sys, time

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
FILE = Path(os.environ.get("AUTO_PLAYER_SOURCES") or HERE.parents[1] / "runtime" / "gtnh" / "sources.json")
FIELDS = ("rate", "eut", "build", "hands", "first")  # What can be measured.
UNSURE, WIN = 1.5, .8  # Building takes longer than one thinks. A change has to save a fifth.


def notes():
    try: return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}


def note(good, name, seen):
    """What the game said. Numbers replace what was read, why is text for people."""
    row = {k: float(seen[k]) for k in FIELDS if isinstance(seen.get(k), (int, float)) and math.isfinite(seen[k]) and seen[k] >= 0}
    if not row and not seen.get("why"): raise ValueError("Give a number of " + ", ".join(FIELDS) + ", or why")
    all_ = notes()
    all_.setdefault(str(good)[:60], {})[str(name)[:60]] = {**all_.get(good, {}).get(name, {}), **row, "why": str(seen.get("why", ""))[:300], "t": int(time.time())}
    FILE.parent.mkdir(parents=True, exist_ok=True)
    new = FILE.with_suffix(".new")
    new.write_text(json.dumps(all_, indent=1), encoding="utf-8")
    new.replace(FILE)
    return all_[good][name]


def ways(o, want, power, days, seen):
    """Each form of one option as a row, what is there included."""
    o = {**o, **{k: seen[k] for k in FIELDS if k in seen}}
    if not o.get("rate", 0) > 0: raise ValueError(f"{o.get('name')} needs a rate over 0")
    now, sure = o.get("now", 0), bool(o.get("now")) or "rate" in seen
    for k in range(int(o.get("steps", 0)) + 1):
        rate, eut = o["rate"] * 2 ** k, o.get("eut", 0) * (2 if o.get("perfect") else 4) ** k
        units = max(math.ceil(want / rate - 1e-9), 1)
        build = o.get("build", 0) * max(0, units - now) + (0 if now else o.get("first", 0))
        feed = sum(n * 2 ** k * units * o.get("prices", {}).get(g, 0) for g, n in o.get("inputs", {}).items()) * 1440 * days
        more = max(0, eut * units - o.get("eut", 0) * now)
        cost = build * (1 if sure else UNSURE) + o.get("hands", 0) * units * days + feed + more * power
        yield dict(name=o["name"], units=units, overclocked=k, eut=eut * units, build=round(build), cost=round(cost, 1), stands=bool(now), tried=sure)


def compare(job):
    """{"do": keep, scale, try or switch, "why", "rows"}. try means one unit first."""
    want, power, days = float(job["want"]), float(job.get("power", .05)), float(job.get("days", 7))
    if not (want > 0 and math.isfinite(want) and power >= 0 and days > 0) or not job.get("options"): raise ValueError("Needs want, and at least one option")
    said = notes().get(job["good"], {})
    rows = sorted((min(ways(o, want, power, days, said.get(o["name"], {})), key=lambda r: r["cost"]) for o in job["options"]), key=lambda r: r["cost"])
    old, new = next((r for r in rows if r["stands"]), None), next((r for r in rows if not r["stands"]), None)
    text = lambda r: f"{r['units']} x {r['name']}" + (f" overclocked {r['overclocked']} times" if r["overclocked"] else "") + f", {r['cost']:.0f} minutes of work in all"
    if old and (not new or new["cost"] > WIN * old["cost"]):
        now = next(o.get("now", 0) for o in job["options"] if o["name"] == old["name"])
        do = "keep" if old["units"] <= now and not old["overclocked"] else "scale"
        why = text(old) + (f". {text(new)} does not save enough" if new else "")
    else:
        do = "switch" if new["tried"] else "try"
        why = text(new) + (f" against {text(old)}" if old else "") + ("" if new["tried"] else ". Nobody has tried it: build one, note what it really took and gives, then compare again") + (". The old one runs until the new one has given the full rate for an hour" if old else "")
    return {"good": job["good"], "do": do, "why": why, "rows": rows, "notes": {k: v["why"] for k, v in said.items() if v.get("why")}}


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    try:
        if len(args) == 2 and args[0] == "compare": out = compare(json.loads(args[1]))
        elif len(args) == 4 and args[0] == "note": out = note(args[1], args[2], json.loads(args[3]))
        elif len(args) == 2 and args[0] == "hints": out = DATA["hints"].get(args[1].lower(), "Nothing is written down for this. Look into NEI and the wiki, then compare")
        elif args[:1] == ["notes"] and len(args) <= 2: out = notes().get(args[1], {}) if len(args) == 2 else notes()
        else: sys.exit(__doc__)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as e: sys.exit(f"Refused: {e}")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__": main()
