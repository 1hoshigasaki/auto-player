"""Crops, oil berries, bonsai farms for power and banks of bricked blast furnaces. Facts sit in farm.json, boilers and turbines in power.py.

    python packs/gtnh/farm.py wood 288 --tier LV              farm, ovens, boilers and turbines for so many EU/t
    python packs/gtnh/farm.py farm --stats 31 31 --manager MV what one farm gives
    python packs/gtnh/farm.py steel 1000 --every 4            furnaces and what to put into each for a visit every 4 hours
    python packs/gtnh/farm.py rate oilBerry --stats 31 31 --tier MV --how farm      what one Industrial Farm (or --how sticks) grows
    python packs/gtnh/farm.py worth oilBerry --stats 31 31 --tier HV --how farm     its fuel, own use and net EU/t
    python packs/gtnh/farm.py breed oilBerry                  the crosses in order, --have for seeds that are there
    python packs/gtnh/farm.py rig 100 --tier MV               a drilling rig on a chunk that shows 100 L on the map
    python packs/gtnh/farm.py rank --stats 31 31 --tier MV    the crops worth growing, with their yield"""
import argparse, importlib.util, json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "farm.json").read_text(encoding="utf-8"))
_spec = importlib.util.spec_from_file_location("gtnh_power_for_farm", HERE / "power.py")
power = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(power)


# ---- crops ----

def nutrients(water=True, fertilizer=True, sky=True, humidity=0, biomes=0):
    """Nutrient points of a crop. humidity is 0 to 1, biomes how many of its liked biome tags fit."""
    c = DATA["crops"]
    wet = math.floor(max(0, min(1, (humidity - .5) / .3)) * c["humidity"] + 1e-9)
    return c["base"] + water * c["water"] + fertilizer * c["fertilizer"] + sky * c["sky"] + max(wet, min(c["biomes"], biomes) * c["biome"])


def points(growth, food, tier):
    """Growth points a crop gains in one cycle."""
    c = DATA["crops"]
    if food >= 2 * tier: return math.floor((c["speed"] + growth) * (1 + c["per_nutrient"] * food - c["per_tier"] * tier) + 1e-9)
    return math.floor(max(0, (c["speed"] + growth) * (1 + c["poor_nutrient"] * food - c["poor_tier"] * tier)) + 1e-9)


def bonsai(growth=1, gain=1, food=None, manager="LV"):
    """What one bonsai under a crop manager gives a second, on average."""
    c, b, m = DATA["crops"], DATA["bonsai"], DATA["manager"]
    if not (1 <= growth <= c["most"] and 1 <= gain <= c["most"]): raise ValueError("crop values go from 1 to 31")
    step = points(growth, nutrients() if food is None else food, b["tier"])
    if step <= 0: raise ValueError("this crop does not grow")
    ripe = math.ceil(b["points"] / step) * c["tick"]
    rounds = c["rounds"] ** b["tier"] * c["gain"] ** gain * (1 + m["bonus"] * m["tiers"][manager]["level"])
    out = {name: (d["amount"] + .01 * (gain + 1)) * d["chance"] * rounds / ripe for name, d in b["drops"].items()}
    return {"ripe": ripe, "a_second": out, "eu": m["harvest_eu"] * m["tiers"][manager]["volts"] / ripe}


def field(manager="LV", layers=1):
    """Crops around one manager. The middle column stays free for the manager and its cable."""
    m = DATA["manager"]
    if not 1 <= layers <= 2 * m["up_down"] + 1: raise ValueError(f"a manager reaches {2 * m['up_down'] + 1} levels")
    wide = 2 * (m["radius"] + m["per_level"] * m["tiers"][manager]["level"]) + 1
    return {"wide": wide, "crops": layers * (wide * wide - 1)}


def farm(growth=1, gain=1, manager="LV", layers=1, food=None):
    """One whole farm: logs and saplings a second and the EU/t its manager takes."""
    one, plot = bonsai(growth, gain, food, manager), field(manager, layers)
    return {**plot, "ripe": one["ripe"], "logs": plot["crops"] * one["a_second"]["log"], "saplings": plot["crops"] * one["a_second"]["sapling"],
            "eut": plot["crops"] * one["eu"] / power.TPS}


# ---- any crop ----

def crop(name):
    """A crop by its id or its name in the game."""
    crops = DATA["catalog"]["crops"]
    key = name.removeprefix("cropsnh:")
    if key in crops: return key, crops[key]
    for k, c in crops.items():
        if name.lower() in (k.lower(), c["name"].lower()): return k, c
    raise ValueError(f"no crop is called {name}")


def grown(name, growth=1, gain=1, food=None, bonus=1.0):
    """One plant: cycles until ripe and what one harvest gives on average. bonus multiplies the rounds."""
    c, (_, k) = DATA["crops"], crop(name)
    if not (1 <= growth <= c["most"] and 1 <= gain <= c["most"]): raise ValueError("crop values go from 1 to 31")
    step = points(growth, nutrients() if food is None else food, k["tier"])
    if step <= 0: raise ValueError(f"{k['name']} does not grow with so few nutrients")
    rounds = k.get("rounds", c["rounds"] ** k["tier"]) * c["gain"] ** gain * bonus
    drops = {}
    for item, n, chance in k["drops"]: drops[item] = drops.get(item, 0) + (n + .01 * (gain + 1)) * chance * rounds
    return {"cycles": math.ceil(k["points"] / step), "drops": drops}


def sticks(name, growth=1, gain=1, manager="LV", layers=1, food=None):
    """A field on crop sticks around one crop manager, per hour."""
    c, m, (key, k) = DATA["crops"], DATA["manager"], crop(name)
    if k.get("farm_only"): raise ValueError(f"{k['name']} only grows in the Industrial Farm")
    if manager not in m["tiers"]: raise ValueError(f"no crop manager of {manager} in the data, only {', '.join(m['tiers'])}")
    plot, level = field(manager, layers), m["tiers"][manager]["level"]
    one, seeds = grown(key, growth, gain, food, 1 + m["bonus"] * level), plot["crops"]
    ripe = one["cycles"] * c["tick"]
    return {"crop": key, "how": "sticks", "tier": manager, "seeds": seeds, "blocks": plot["wide"] ** 2 * 2 * layers, "hour": {i: n * seeds * 3600 / ripe for i, n in one["drops"].items()},
            "eut": seeds * m["harvest_eu"] * m["tiers"][manager]["volts"] / ripe / power.TPS, "water": seeds / c["tick"], "fertilizer_items": seeds * 3600 / c["tick"] / 100, "enriched": 0}


def industrial(name, growth=1, gain=1, tier="MV", place=0, upgrades=None):
    """One Industrial Farm, per hour. place is how many liked biome tags the spot has. Without upgrades it finds the set with the highest yield."""
    f, (key, k) = DATA["industrial_farm"], crop(name)
    if tier not in f["tiers"]: raise ValueError(f"the Industrial Farm starts in MV, not in {tier}")
    slots, level = f["tiers"].index(tier) + 1, f["tiers"].index(tier) + 2
    if k.get("seed_bed") and f["tiers"].index(k["seed_bed"]) + 1 > slots: raise ValueError(f"{k['name']} needs an Industrial Farm of {k['seed_bed']}")
    if upgrades is None:
        most = {u: min(v["most"], slots) for u, v in f["upgrades"].items()}
        sets = [{"growth": g, "fertilizer": z, "harvest": h, "biome": b} for g in range(most["growth"] + 1) for z in range(most["fertilizer"] + 1) for h in range(most["harvest"] + 1) for b in range(most["biome"] + 1) if g + z + h + b <= slots]
        return max((industrial(key, growth, gain, tier, place, s) for s in sets), key=lambda r: (sum(r["hour"].values()), -r["eut"]))
    n = {u: upgrades.get(u, 0) for u in f["upgrades"]}
    if sum(n.values()) > slots or any(v > f["upgrades"][u]["most"] for u, v in n.items()): raise ValueError(f"an Industrial Farm of {tier} takes {slots} upgrades")
    up = lambda what: sum(n[u] * v.get(what, 0) for u, v in f["upgrades"].items())
    fast = (1 + n["growth"] * f["upgrades"]["growth"]["speed"]) * (1 + n["fertilizer"] * f["upgrades"]["fertilizer"]["speed"])
    rounds = (1 + f["rounds_per_tier"] * level + n["fertilizer"] * f["upgrades"]["fertilizer"]["rounds"]) * (1 + n["harvest"] * f["upgrades"]["harvest"]["rounds"])
    one, seeds = grown(key, growth, gain, nutrients(biomes=place + n["biome"]), rounds), (2 * (3 + 2 * level) + 1) ** 2
    turn = one["cycles"] / f["ticks_a_cycle"] / fast * f["seconds"]
    drink = math.ceil(seeds * f["ticks_a_cycle"]) / f["seconds"]
    return {"crop": key, "how": "farm", "tier": tier, "upgrades": {u: v for u, v in n.items() if v}, "seeds": seeds, "blocks": f["wide"] * f["high"] * (f["ends"] + slots), "hour": {i: d * seeds * 3600 / turn for i, d in one["drops"].items()},
            "eut": f["eut"][slots - 1] * (1 + up("power")), "water": drink, "fertilizer_items": 0 if n["fertilizer"] else drink * 36, "enriched": drink if n["fertilizer"] else 0}


def rate(name, growth=1, gain=1, tier="MV", how="farm", layers=1, food=None, place=0):
    """What a field gives an hour, what it takes and how big it is. how: farm (Industrial Farm) or sticks (crop manager)."""
    if how == "farm": return industrial(name, growth, gain, tier, place)
    if how != "sticks": raise ValueError("how is farm or sticks")
    return sticks(name, growth, gain, tier, layers, nutrients(biomes=place) if food is None else food)


# ---- crops as fuel ----

CLEAN = {"sulfuric_light": ("light_fuel", "diesel"), "sulfuric_heavy": ("heavy_fuel", "semifluid"), "sulfuric_naphtha": ("naphtha", "gas"), "sulfuric_gas": ("refinery_gas", "gas")}


def oil_value(tier="HV"):
    """One litre of oil: fuel by generator kind and what the machines take. From HV on the tower keeps every part, before it only light fuel."""
    f, all_parts = DATA["fuel"], power.index(tier) >= power.index(DATA["fuel"]["tower"]["from"])
    r, s, back, mix = f["tower"] if all_parts else f["distillery"], f["desulfur"], f["hydrogen_back"], f["diesel"]
    made = {k: n / r["in"] for k, n in r["out"].items()}
    batches = sum(n / s["batch"][k] for k, n in made.items())
    own = f["extractor"]["eut"] * f["extractor"]["ticks"] / f["extractor"]["litres"] + r["eut"] * r["ticks"] / r["in"] + batches * (s["eut"] * s["ticks"] + s["hydrogen"] / back["hydrogen"] * back["eut"] * back["ticks"])
    fuels = {CLEAN[k][0]: n for k, n in made.items()}
    if all_parts:
        runs = min(fuels["light_fuel"] / mix["light"], fuels["heavy_fuel"] / mix["heavy"])
        fuels["light_fuel"] -= runs * mix["light"]; fuels["heavy_fuel"] -= runs * mix["heavy"]; fuels["diesel"] = runs * mix["out"]
        own += runs * mix["eut"] * mix["ticks"]
    return _fuel(fuels, own)


def log_value(tier="HV"):
    """One log through the pyrolyse oven, all charcoal to wood tar, then the tower: benzene, phenol and toluene as gas fuel."""
    if power.index(tier) < power.index("HV"): raise ValueError("the tower comes in HV, burn charcoal before it")
    w, d = DATA["fuel"]["wood_tar"], DATA["fuel"]["tar_tower"]
    tar = (w["tar"] + w["charcoal"] * w["charcoal_tar"]) / w["log"]
    own = w["eut"] * w["ticks"] / w["log"] + w["charcoal"] / w["log"] * w["charcoal_eut"] * w["charcoal_ticks"] + tar / d["in"] * d["eut"] * d["ticks"]
    return _fuel({k: tar * d["out"][k] / d["in"] for k in ("benzene", "phenol", "toluene")}, own)


def canola_value(tier="LV"):
    """One canola flower as biodiesel, glycerol burned too. The methanol is counted at what it costs from water and carbon dioxide."""
    c = DATA["fuel"]["canola"]
    part = c["litres"] / c["batch"]
    return _fuel({"bio_diesel": c["litres"], "glycerol": c["glycerol"] * part}, c["eut"] * c["ticks"] + part * (c["reactor_eut"] * c["reactor_ticks"] + c["methanol"] * c["methanol_eu"])) | {"methanol": c["methanol"] * part}


def _fuel(litres, own):
    litres = {k: n for k, n in litres.items() if n > 1e-9}
    kinds = {k: next(iter(power.DATA["fuels"][k]["kind"])) for k in litres}
    return {"litres": litres, "eu": sum(n * power.fuel_value(k, kinds[k]) for k, n in litres.items()), "own": own, "kinds": kinds}


def burned(value, tier):
    """EU after singleblock generators of that tier, before the own use."""
    g = power.DATA["generators"]
    return sum(n * power.fuel_value(k, value["kinds"][k]) * g[value["kinds"][k]]["efficiency"][tier] for k, n in value["litres"].items())


def worth(name, growth=1, gain=1, tier="HV", how="farm", layers=1, food=None, place=0):
    """What a field is worth: net EU/t for crops that burn, ore an hour for the metal crops, else its plain harvest."""
    got = rate(name, growth, gain, tier, how, layers, food, place)
    key, leaves = got["crop"], DATA["leaves"]
    if key in leaves["ores"]:
        s, (ores, acid, age) = leaves["synthesis"], leaves["ores"][key]
        leaf = max(got["hour"].values())
        return {**got, "ores": ores, "acid": acid, "from": age, "ore_hour": leaf / s["leaves"] * s["ore"], "acid_hour": leaf / s["leaves"] * s["acid_per_tier"] * power.index(age), "ore_eut": leaf / s["leaves"] * s["volts"] * power.volts(age) * (s["ticks"] + s["ticks_per_tier"] * power.index(age)) / 3600 / power.TPS, "with_ore_hour": leaf * 4}
    if key == "oilBerry": value, count = oil_value(tier), got["hour"]["Oil Berry"] * DATA["fuel"]["extractor"]["litres"]
    elif key == "canola": value, count = canola_value(tier), got["hour"]["Canola Flower"]
    elif key.startswith("bonsai") and key != "bonsaiSlimy": value, count = log_value(tier), max(got["hour"].values())
    else: return got
    ticks = 3600 * power.TPS
    net = count * (burned(value, tier) - value["own"]) / ticks - got["eut"]
    return {**got, "count_hour": count, "fuel_eut": count * value["eu"] / ticks, "own_eut": count * value["own"] / ticks + got["eut"], "net_eut": net, "per_1000_blocks": net * 1000 / got["blocks"], "litres_hour": {k: n * count for k, n in value["litres"].items()}}


def rig(shown, tier="MV", rig_tier="T1"):
    """A drilling rig: litres a tick at the start and all the oil under it. shown is the sum of the map values of its chunks, all alike."""
    power._positive(shown=shown)
    r = DATA["rig"]; low = r["ages"].index(r["tiers"][rig_tier]["age"]); now = r["ages"].index(tier)
    if now < low: raise ValueError(f"the {rig_tier} rig needs {r['tiers'][rig_tier]['age']}")
    speed, ticks = r["speed"] + r["speed_per_tier"] * (now - low), max(1, r["ticks"] >> now - low)
    each = shown / r["tiers"][rig_tier]["chunks"]
    start = 2 * shown * speed / ticks
    total = r["total"] * shown * each
    return {"start": start, "mean": start / 2, "total": total, "hours": total / (start / 2) / power.TPS / 3600, "eut": 7 << 2 * power.index(tier) if power.index(tier) else 7, "chunks": r["tiers"][rig_tier]["chunks"]}


# ---- breeding ----

def odds(parents, child):
    """How often a cross on sticks gives the child, once the coin fell on breeding: 1 for a fixed cross, less over a shared group."""
    crops, groups = DATA["catalog"]["crops"], DATA["pools"]["groups"]
    parents, child = [crop(p)[0] for p in parents], crop(child)[0]
    fixed = [k for k, c in crops.items() if not c.get("breeder_only") and "parents" in c and set(c["parents"]) <= set(parents)]
    if fixed: return fixed.count(child) / len(fixed)
    shared = [g for g in groups.values() if sum(p in g for p in parents) >= 2]
    return sum(1 / len(g) for g in shared if child in g) / len(shared) if shared else 0.0


def wait(parents, child):
    """Minutes until the child stands on one empty double stick between ripe parents, on average, when the stick is kept clear."""
    p, o = DATA["pools"], odds(parents, child)
    if not o: raise ValueError(f"{' and '.join(parents)} never give {child}")
    return DATA["crops"]["tick"] / 60 / (p["chance"] * (1 - p["spread"]) * o)


def breed(name, have=(), wild=True):
    """The crosses that lead to a crop, in order, with the fewest kinds. have: seeds that are there. wild: plants that can be put on crop sticks count as there."""
    crops, target = DATA["catalog"]["crops"], crop(name)[0]
    have = {crop(h)[0] for h in have}
    def ready(k): return k in have or (wild and "seed" in crops[k])
    order, start, busy = [], {}, set()
    def need(k):
        if k in start or any(s["crop"] == k for s in order): return
        if ready(k):
            start[k] = crops[k].get("seed", "seed in stock"); return
        c, pool = crops[k], "by_pool" in crops[k]
        parents = c["by_pool"] if pool else c.get("parents")
        if k in busy or not parents: raise ValueError(f"no way to {c['name']} from here")
        busy.add(k)
        for p in parents: need(p)
        busy.discard(k)
        step = {"crop": k, "name": c["name"], "parents": parents, "tier": c["tier"], "soil": c["soil"], "where": f"breeder {c.get('breeder', 'LV')}" if c.get("breeder_only") else "sticks"}
        if "below" in c: step["below"] = c["below"]
        if pool: step["one_in"] = round(1 / odds(parents, k))
        if "catalyst" in c: step["catalyst"] = c["catalyst"]
        order.append(step)
    need(target)
    return {"start": start, "steps": order}


def plan(goals=None, have=()):
    """One breeding order for several goals. A kind that is bred once is not bred again."""
    goals = goals or [g["crop"] for g in DATA["goals"]]
    have, start, steps = set(crop(h)[0] for h in have), {}, []
    for g in goals:
        way = breed(g, have)
        start.update({k: v for k, v in way["start"].items() if k not in have})
        steps += [{**s, "for": g} for s in way["steps"]]
        have |= {s["crop"] for s in way["steps"]}
    return {"start": start, "steps": steps}


def breeder_cost(name, growth=1, gain=1, resistance=1, tier="MV"):
    """Enriched fertilizer for one seed from the Crop Breeder and whether its tank holds it."""
    b, k = DATA["breeder"], crop(name)[1]
    litres = k["tier"] * b["fertilizer_per_tier"] + (growth + gain + resistance) * b["fertilizer_per_value"]
    return {"litres": litres, "fits": litres <= b["tank"][tier], "highest": min(DATA["crops"]["most"], (b["tank"][tier] - k["tier"] * b["fertilizer_per_tier"]) // b["fertilizer_per_value"] // 3)}


def rank(growth=31, gain=31, tier="MV"):
    """The crops worth growing with their yield in the biggest farm of that tier."""
    out = []
    for g in DATA["goals"]:
        try: got = worth(g["crop"], growth, gain, tier, "farm") if tier != "MV" or not g["crop"].startswith("bonsai") else rate(g["crop"], growth, gain, tier)
        except ValueError as e: out.append({**g, "no": str(e)}); continue
        out.append({**g, "hour": {k: round(v) for k, v in got["hour"].items()}, "steps": len(breed(g["crop"])["steps"]), **{k: round(got[k]) for k in ("net_eut", "ore_hour") if k in got}})
    return out


# ---- wood to power ----

def fuel_from(logs, oven="coke_oven"):
    """Ovens for so many logs a second and the burn ticks a second that come out, solid and liquid apart."""
    o, r = DATA["oven"][oven], power.DATA["railcraft"]
    solid = logs * o["charcoal"] / o["log"] * (1 - o["eats"])
    return {"ovens": power.up(logs * o["seconds"] / o["log"]), "charcoal": solid, "creosote": logs * o["creosote"] / o["log"],
            "solid": solid * r["burn_ticks"]["charcoal"], "liquid": logs * o["creosote"] / o["log"] * r["burn_per_litre"]["creosote"]}


def wood_power(eut, tier="LV", growth=1, gain=1, manager="LV", oven="coke_oven", high=False, layers=1, reserve=1.25, food=None):
    """The whole chain for so many EU/t, from the back: turbines, steam, boilers, fuel, ovens, farms.

    The reserve goes on the fuel, because a farm that is short once lets the boilers go cold."""
    power._positive(eut=eut)
    if reserve < 1: raise ValueError("a reserve below 1 lets the boilers go cold")
    turbine, boiler = power.generator("steam", tier, "steam"), power.railcraft(36, high)
    turbines = power.up(eut / turbine["eut"])
    steam = turbines * turbine["litres"]
    count = power.up(steam / boiler["steam"])
    burn = steam / boiler["steam"] * boiler["burn"] * reserve
    one = fuel_from(1, oven)
    logs = burn / (one["solid"] + one["liquid"])
    made, plot = fuel_from(logs, oven), farm(growth, gain, manager, layers, food)
    wet = min(count - 1, round(count * made["liquid"] / burn)) if made["liquid"] and count > 1 else 0
    notes = []
    if made["liquid"] and not wet: notes.append("One boiler burns one fuel. Keep the creosote in a tank or burn it in semifluid generators, and count on twice the wood")
    if high: notes.append(f"High pressure boilers need {boiler['warm'] / 3600:.1f} hours to get hot, then they must never go out")
    if growth > DATA["crops"]["weeds_from"]: notes.append("Weed-EX in the manager, or resistance as high as growth")
    return {"eut": turbines * turbine["eut"], "turbines": turbines, "steam": steam, "boilers": count, "liquid_boilers": wet, "water": steam / power.DATA["railcraft"]["steam_per_litre"],
            "logs": logs, "ovens": made["ovens"], "charcoal": made["charcoal"], "creosote": made["creosote"],
            "farms": power.up(logs / plot["logs"]), "crops": power.up(logs / plot["logs"] * plot["crops"]), "farm": plot, "own_use": power.up(logs / plot["logs"]) * plot["eut"], "notes": notes}


# ---- steel ----

def load(recipe):
    """The fullest load of the input slots: runs, what goes in, how long it burns."""
    b, r = DATA["bank"], DATA["bank"]["recipes"][recipe]
    runs = 0
    while sum(math.ceil(n * (runs + 1) / b["stack"]) for n in r["in"].values()) <= b["slots"]: runs += 1
    return {"recipe": recipe, "name": r["name"], "runs": runs, "put": {k: n * runs for k, n in r["in"].items()}, "steel": r["steel"] * runs, "hours": r["seconds"] * runs / 3600}


def bank(steel=None, hours=24, every=4, furnaces=None, fuels=("coal_coke", "coal_coke_block")):
    """Furnaces side by side for an amount of steel in some hours, looked after every few hours.

    Picks the recipe that makes the most steel between two visits with the fuels that are there."""
    b = DATA["bank"]
    power._positive(hours=hours, every=every)
    best = None
    for name, r in b["recipes"].items():
        if any(k not in fuels for k in r["in"] if not k.startswith("iron")): continue
        full = load(name)
        runs = min(full["runs"], power.up(every * 3600 / r["seconds"]))   # the last run may still burn when the worker comes
        done = min(runs, every * 3600 / r["seconds"]) * r["steel"]
        waste = sum(n * (9 if k.endswith("block") else 1) for k, n in r["in"].items() if not k.startswith("iron")) / r["steel"]
        key = (round(done, 6), -waste, full["hours"])
        if best is None or key > best[0]: best = (key, name, runs, done, full)
    if not best: raise ValueError(f"no recipe burns {', '.join(fuels)}")
    _, name, runs, done, full = best
    r = b["recipes"][name]
    rate = done / every
    if furnaces is None:
        need = power.up((steel or 0) / hours / rate)
        furnaces = next((n for n in b["steps"] if n >= need), 8 * math.ceil(need / 8))
    bricks = b["first"]["firebricks"] + sum(b["next"][i % 2] for i in range(furnaces - 1))
    return {"furnaces": furnaces, "recipe": name, "name": r["name"], "runs": runs, "put": {k: n * runs for k, n in r["in"].items()}, "lasts": runs * r["seconds"] / 3600, "can_last": full["hours"],
            "steel_per_hour": rate * furnaces, "hours": steel / (rate * furnaces) if steel else None, "firebricks": bricks, "iron_plates": b["plates_each"] * furnaces, "pollution": b["pollution"] * furnaces,
            "idle": max(0, 1 - runs * r["seconds"] / 3600 / every)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("wood", "farm", "steel", "rate", "worth", "breed", "rig", "rank", "plan")); p.add_argument("amount", nargs="?", help="EU/t, steel, litres on the map, or the crop")
    p.add_argument("--tier", default="LV"); p.add_argument("--manager", default="LV"); p.add_argument("--stats", nargs=2, type=int, default=(1, 1), metavar=("GROWTH", "GAIN"))
    p.add_argument("--oven", default="coke_oven", choices=tuple(DATA["oven"])); p.add_argument("--high", action="store_true"); p.add_argument("--layers", type=int, default=1)
    p.add_argument("--food", type=int, help="nutrients, else water, fertilizer and open sky"); p.add_argument("--every", type=float, default=4); p.add_argument("--hours", type=float, default=24)
    p.add_argument("--how", default="farm", choices=("farm", "sticks")); p.add_argument("--place", type=int, default=0, help="liked biome tags of the spot"); p.add_argument("--have", nargs="*", default=()); p.add_argument("--rig", default="T1")
    p.add_argument("--fuel", nargs="*", default=("coal_coke", "coal_coke_block")); p.add_argument("--furnaces", type=int)
    a = p.parse_args()
    if a.what in ("wood", "rate", "worth", "breed", "rig") and not a.amount: p.error("say how many EU/t, how many litres or which crop")
    if a.what in ("wood", "steel", "rig") and a.amount is not None:
        try: a.amount = float(a.amount)
        except ValueError: p.error(f"{a.amount} is not a number")
    if a.what in ("rate", "worth"): out = (rate if a.what == "rate" else worth)(a.amount, *a.stats, a.tier, a.how, a.layers, a.food, a.place)
    elif a.what == "breed": out = breed(a.amount, a.have)
    elif a.what == "plan": out = plan([a.amount] if a.amount else None, a.have)
    elif a.what == "rig": out = rig(a.amount, a.tier, a.rig)
    elif a.what == "rank": out = rank(*a.stats, a.tier)
    elif a.what == "farm": out = farm(*a.stats, a.manager, a.layers, a.food)
    elif a.what == "wood": out = wood_power(a.amount, a.tier, *a.stats, a.manager, a.oven, a.high, a.layers, food=a.food)
    else: out = bank(a.amount, a.hours, a.every, a.furnaces, a.fuel)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__": main()
