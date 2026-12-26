"""What a bot should do next with its own tools, and which new ones the maker owes to whom.

    python packs/gtnh/gear.py next steam '[{"kind":"Hammer","left":300,"most":3500,"free":1}]' [--forge] [--role outside]
    python packs/gtnh/gear.py about hammer

Tools come from "tool" of the items in /state: kind, left, most, free, level, mines, speed, lapis, redstone. Everything here is advice from the wiki.
What a bot sees in NEI or on the tool itself counts more."""
from pathlib import Path
import json, sys

DATA = json.loads((Path(__file__).resolve().parent / "gear.json").read_text(encoding="utf-8"))
AGES, KINDS = DATA["ages"], DATA["kinds"]
DIG = ("Pickaxe", "Hammer", "Excavator", "LumberAxe", "Shovel", "Hatchet")


def upto(age, when): return AGES.index(when) <= AGES.index(age)


def head(age):
    """The best material that this age makes without a detour."""
    return max((h for h in DATA["heads"] if upto(age, h["age"])), key=lambda h: h["durability"] * h["speed"])


def rod(age): return max((r for r in DATA["rods"] if upto(age, r[1])), key=lambda r: r[2])


def worth(kind, h, r):
    """(durability, speed) of a tool that is all of one head material, by the sums of the wiki."""
    n, s, k = h["durability"], h["speed"], r[2]
    if kind == "Hammer": return n * 3 * k * 3, s * 3 * 2 / 15
    if kind == "LumberAxe": return n * 2 * k * k * 45 / 32, s * 2 * .2
    return n * k, s


def wanted(age, forge, role=""):
    """Kinds that a bot of this role should own now."""
    return [k for k, v in KINDS.items() if upto(age, v["from"]) and (forge or v["station"] == "tool station") and not (forge and v.get("until_forge")) and role in v.get("roles", [role])]


def missing(tools, age, forge=False, role="", team=()):
    """New tools for the maker. One cleaver is enough for the team."""
    own = {t["kind"] for t in tools}
    return [k for k in wanted(age, forge, role) if k not in own and not (k == "Cleaver" and "Cleaver" in team) and not (k == "Broadsword" and own & {"Rapier", "Cutlass", "Longsword"})]


def care(tools, age, trip=False):
    """What the owner does next with the own tools, the most urgent first: repair, add, change. Empty when all is well."""
    todo, limit = [], DATA["repair"]["trip" if trip else "at"]
    for t in sorted(tools, key=lambda t: t["left"] / max(1, t["most"])):
        if t["kind"] not in KINDS and t["kind"] not in DIG: continue
        full = t["left"] / max(1, t["most"])
        if full <= limit: todo.append({"do": "repair", "tool": t["kind"], "why": f"{full:.0%} left. {DATA['repair']['why']}"})
    for t in tools:
        if t.get("free", 0) < 1: continue
        rows = DATA["adds"]["dig" if t["kind"] in DIG else "shoot" if "bow" in t["kind"].lower() else "fight"]
        add = next((a for a in rows if t.get(a["what"], 0) < a["most"] and (a["what"] != "moss" or upto(age, "lv"))), None)
        if add: todo.append({"do": "add", "tool": t["kind"], "item": add["id"], "count": add["most"] - t.get(add["what"], 0), "why": add["why"]})
    h, r = head(age), rod(age)
    for t in tools:
        if t["kind"] not in ("Hammer", "Pickaxe", "LumberAxe"): continue
        most, speed = worth(t["kind"], h, r)
        if most * speed >= DATA["better"] ** 2 * t["most"] * t.get("speed", speed) and most >= t["most"]:
            todo.append({"do": "change", "tool": t["kind"], "to": h["name"], "rod": r[0], "made": h["made"], "why": f"About {most:.0f} blocks instead of {t['most']}. Repair it in full first. Levels and what was added stay"})
    return todo


def say(job):
    """One job as a line for a brief."""
    if job["do"] == "repair": return f"Repair the {job['tool']}: tinker with the tool first and the material of its head after it. {job['why']}"
    if job["do"] == "add": return f"Put {job['count']} {job['item']} on the {job['tool']}. {job['why']}"
    return f"Give the {job['tool']} a head of {job['to']} and a rod of {job['rod']} ({job['made']}). {job['why']}"


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    if len(args) == 2 and args[0] == "about":
        k = next((k for k in KINDS if k.lower() == args[1].lower()), None)
        print(json.dumps(KINDS.get(k) or {"kinds": list(KINDS)}, indent=1))
    elif len(args) >= 3 and args[0] == "next" and args[1] in AGES:
        tools, role = json.loads(args[2]), args[args.index("--role") + 1] if "--role" in args else ""
        for k in missing(tools, args[1], "--forge" in args, role): print(f"Ask for a new {k}: {', '.join(KINDS[k]['parts'])}")
        for j in care(tools, args[1]): print(say(j))
    else: sys.exit(__doc__)


if __name__ == "__main__": main()
