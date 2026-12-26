"""What to build when something is too slow, instead of waiting for it. Only sums: the pack facts sit in power.json, the caller says what he sees.
steer.py asks this for every order and turns the answer into work.

  python packs/gtnh/scale.py 480 1200 --heat 4000 --coil TPV --hatches EV --count 1 --left 80 --spare 8000
"""
import argparse, importlib.util, json, math, sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("gtnh_power", Path(__file__).with_name("power.py"))
power = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(power)

BUSY = .8  # Below this share of its time at work a machine is not what holds things up.
BUILD = {"machine": 5, "hatches": 5, "coils": 10, "tier": 5}  # Minutes for one change. A guess, steer.py puts in what it measured.
BANK = 16  # Furnaces in one bank.
HATCHES = 2  # Plain energy hatches on one multiblock.
CLOSE = 1.2  # A way that takes up to this much longer than the quickest is good enough, so the one with less work wins.
MINUTE = power.TPS * 60
KIND = {"more machines": "machine", "one more hatch": "hatches", "stronger hatches": "hatches", "better coils": "coils", "higher tier": "tier"}


def run(job, **change):
    """One recipe on one machine of the job, with a change: hatches and coil for a multiblock, volts for a single machine."""
    j = {**job, **change}
    if j.get("fixed"): return dict(ok=True, ticks=j["ticks"], eut=j.get("eut", 0), eu=j.get("eut", 0) * j["ticks"])  # No tier makes it faster, for example a bricked blast furnace.
    if j.get("heat"): return power.furnace(j["eut"], j["ticks"], j["heat"], j["coil"], j["hatches"])
    if j.get("hatches"):
        p = power.hatch_power(j["hatches"])
        return power.overclock(j["eut"], j["ticks"], p["volts"], p["amps"], perfect=j.get("perfect", False))
    return power.overclock(j["eut"], j["ticks"], j["volts"], j.get("amps", 1), single=True)


def cause(busy, waits=(), jobs=0, cpus=None):
    """Why is it slow? The first of: no crafting CPU, no input, patterns that go out too slowly, the machine itself."""
    if cpus is not None and jobs > cpus: return dict(cause="cpu", do=f"{jobs-cpus} more crafting CPUs, a large job must not hold up small ones")
    if busy >= BUSY: return dict(cause="machine", do="ask options()")
    if waits: return dict(cause="input", do=f"look at what makes {', '.join(waits)}, a second machine here would wait too")
    if cpus is not None: return dict(cause="push", do="co-processors for the CPU, or more providers with the same pattern")
    return dict(cause="hands", do="nobody fills it: larger buses and chests, or a pipe")


def ready(units, each, spare, minutes, plant=None, hands=1):
    """When each of the changes is there, one after the other. Those that the grid cannot carry wait for power plants of the size plant."""
    out, work, built = [], 0, 0
    for i in range(1, units + 1):
        lacks = i * each - max(0, spare) - built
        if plant and lacks > 0:
            n = math.ceil(lacks / plant["eut"])
            built, work = built + n * plant["eut"], work + n * plant["minutes"]
        out.append(minutes + work / hands)
        work += minutes
    return out, work


def finish(left, ticks, count, times=(), after=None):
    """Minutes until the rest is done. At each of the times one more machine starts, or one of the old ones goes from ticks to after."""
    pace, at = (count / ticks if ticks else 0), 0
    for t in times:
        if left <= pace * (t - at) * MINUTE: break
        left, at = left - pace * (t - at) * MINUTE, t
        pace += 1 / ticks if after is None else 1 / after - (1 / ticks if ticks else 0)
    return at + left / pace / MINUTE if pace else math.inf


def options(job, spare, most=BANK, build=None, plant=None, hands=1, goods=None):
    """All ways to finish the rest sooner, the quickest first. spare is the EU/t that the grid has left.
    job: eut, ticks, count of machines, left runs, and heat, coil, hatches or volts, amps. top names the best tier and coil that can be built.
    plant is one power plant as eut and minutes. With it the minutes also hold the time to build what is short. hands is how many build.
    goods says what the things for one change cost, coils above all: {"machine": (runs of this very job that they take, minutes until they are made, for how many changes they are there already)}."""
    build = {**BUILD, **(build or {})}; now = run(job); n, top = job["count"], job.get("top", {})
    old = now["ticks"] if now["ok"] else None; draw = now["eut"] * n
    out = [dict(what="wait", count=n, minutes=round(finish(job["left"], old, n), 1), eut=draw, eu_each=now["eu"], short=0, work=0, units=0, each=0)]
    def row(what, r, count, units, minutes, **more):
        each = (r["eut"] * count - draw) / units
        times, work = ready(units, each, spare, minutes, plant, hands)
        runs, late, have = (goods or {}).get(KIND[what], (0, 0, 0))  # Coils that are melted in the same furnaces make the job longer first.
        paid = max(0, units - have); times = [t + max(0, i - have) * late for i, t in enumerate(times, 1)]
        ends = finish(job["left"] + paid * runs, old if more else r["ticks"], n, times, r["ticks"] if more else None)
        out.append(dict(what=what, count=count, minutes=round(ends, 1), eut=r["eut"] * count, eu_each=r["eu"], short=max(0, r["eut"] * count - draw - spare) if each > 0 else 0,
                        work=work, units=units, each=each, **more))
    if now["ok"]:
        carried = n + (int(max(0, spare) // now["eut"]) if now["eut"] else most)
        for k in sorted({min(k, most, n + job["left"]) for k in [carried] + [2 ** i for i in range(most.bit_length() + 1)]}):
            if k > n: row("more machines", now, k, k - n, build["machine"])
    def change(what, key, **more):
        r = run(job, **more)
        if n and r["ok"] and (not now["ok"] or r["ticks"] < now["ticks"] or r["ticks"] == now["ticks"] and r["eut"] < now["eut"]): row(what, r, n, n, build[key], **more)
    names = power.DATA["tiers"]["names"]
    def above(tier): return [t for t in names[power.index(tier) + 1:][:1] if power.index(t) <= power.index(top.get("tier", t))]  # Two tiers up nobody can build yet.
    if job.get("hatches"):
        have = job["hatches"]
        if len(have) < HATCHES: change("one more hatch", "hatches", hatches=[*have, have[-1]])  # Two of one tier run recipes of the next.
        for up in above(max(have, key=power.index)): change("stronger hatches", "hatches", hatches=[up] * len(have))
    elif not job.get("fixed"):
        for up in above(power.tier_of(job["volts"])): change("higher tier", "tier", volts=power.volts(up))
    if job.get("heat"):
        coils = list(power.DATA["coils"]); last = coils.index(top.get("coil", coils[-1]))
        for coil in coils[coils.index(job["coil"]) + 1:last + 1][:2]: change("better coils", "coils", coil=coil)
    if len(out) == 1 and not now["ok"]: raise ValueError(now["why"])
    return sorted(out, key=lambda o: (o["minutes"], o["work"], o["eu_each"]))


def best(ways):
    """The least work among those that are about as quick as the quickest."""
    quick = min(o["minutes"] for o in ways)
    return min((o for o in ways if o["minutes"] <= CLOSE * quick), key=lambda o: (o["work"], o["minutes"]))


def choose(job, spare, **more):
    """The best way that the grid can carry, and the best of all if more power would pay."""
    ways = options(job, spare, **more)
    now, dream = best([o for o in ways if not o["short"]]), best(ways)
    return dict(do=now, power_first=dream if dream["short"] and dream["minutes"] < .9 * now["minutes"] else None)


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("eut", type=int); p.add_argument("ticks", type=int)
    p.add_argument("--heat", type=int); p.add_argument("--coil", default="Cupronickel"); p.add_argument("--hatches", nargs="+"); p.add_argument("--volts", type=int, default=32)
    p.add_argument("--count", type=int, default=1); p.add_argument("--left", type=int, required=True); p.add_argument("--spare", type=int, required=True)
    a = vars(p.parse_args(args)); spare = a.pop("spare")
    if a["heat"] and not a["hatches"]: a["hatches"] = ["LV", "LV"]
    try: ways, pick = options(a, spare), choose(a, spare)
    except ValueError as e: sys.exit(str(e))
    for o in ways: print(f"{o['minutes']:8} min  {o['what']:17} x{o['count']:<3} {o['eut']:8} EU/t  {o['eu_each']:9} EU each  {' '.join(o.get('hatches',())) or o.get('coil') or o.get('volts','')}{'  needs '+str(o['short'])+' EU/t more power' if o['short'] else ''}")
    print("Do:", json.dumps(pick["do"]))
    if pick["power_first"]: print("Better with more power:", json.dumps(pick["power_first"]))


if __name__ == "__main__": main()
