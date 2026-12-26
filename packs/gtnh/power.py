"""Power and machine sums for GregTech packs. All pack facts sit in power.json, this file only calculates.

Units: volts and EU/t per tick, litres and pollution per second, time in seconds unless the name says ticks."""
import json, math
from pathlib import Path

DATA = json.loads(Path(__file__).with_name("power.json").read_text(encoding="utf-8"))
TPS = 20


def use(path):
    """Switch to the power.json of another pack."""
    global DATA
    DATA = json.loads(Path(path).read_text(encoding="utf-8"))


def up(x):
    """Round up, but do not let float dust add one."""
    return math.ceil(round(x, 6))


def _positive(**named):
    for name, value in named.items():
        if value is None or not value > 0: raise ValueError(f"{name} must be above zero, got {value}")


# ---- tiers ----

def index(tier): return DATA["tiers"]["names"].index(tier)


def volts(tier): return DATA["tiers"]["volts"][index(tier)]


def tier_of(eut):
    """Lowest tier whose voltage covers this many EU/t in one amp."""
    for name, v in zip(DATA["tiers"]["names"], DATA["tiers"]["volts"]):
        if eut <= v: return name
    raise ValueError(f"{eut} EU/t is above every tier")


def output_loss(tier):
    """Extra EU a generator, transformer or buffer pays for each amp it sends."""
    return 2 ** max(0, index(tier) - 1)


# ---- recipes ----

def hatch_power(hatches):
    """Usable volts and amps of a multiblock from its plain energy hatches, for example ["HV", "HV"]."""
    if not hatches: raise ValueError("a multiblock needs an energy hatch")
    r, total = DATA["rules"]["hatch"], sum(volts(h) for h in hatches)
    return {"volts": total // len(hatches), "amps": r["amps_single"] if len(hatches) == 1 else r["amps_each"] * len(hatches), "sum": total}


def furnace_heat(coil, hatches):
    r = DATA["rules"]["heat"]
    return DATA["coils"][coil]["heat"] + r["per_tier"] * (index(tier_of(sum(volts(h) for h in hatches))) - index(r["from_tier"]))


def _log4(x):
    n = 0
    while x >= 4: x, n = x / 4, n + 1
    return n


def overclock(eut, ticks, machine_volts, amps=1, parallel=1, perfect=False, recipe_heat=None, machine_heat=None, discount=True, speed=1, eut_factor=1, single=False):
    """What a recipe really takes. single=True is a singleblock machine: only its own tier counts, not extra amps.
    ok is False when the machine cannot run it at all; why tells the reason."""
    _positive(eut=eut, ticks=ticks, machine_volts=machine_volts, amps=amps, parallel=parallel, speed=speed)
    r, h = DATA["rules"]["overclock"], DATA["rules"]["heat"]
    out = {"ok": False, "why": "", "eut": 0, "ticks": 0, "eu": 0, "overclocks": 0, "perfect": 0, "parallel": parallel}
    surplus = 0
    if recipe_heat is not None:
        if machine_heat is None: raise ValueError("machine_heat is missing")
        surplus = machine_heat - recipe_heat
        if surplus < 0: return dict(out, why=f"needs {recipe_heat} K, the furnace has {machine_heat} K: better coils or more hatches")
    if eut > machine_volts * 4 ** r["tier_skip"]: return dict(out, why="recipe is too many tiers above the machine voltage")
    base = eut * parallel * eut_factor * (h["discount"] ** (surplus // h["discount_every"]) if discount else 1)
    power = machine_volts * (min(amps, parallel) if single else amps)
    if power < math.ceil(round(base, 6)): return dict(out, why=f"needs {up(base)} EU/t, the machine gets {power}")
    count = _log4(power / max(base, r["min_base"]))
    if single: count = min(count, max(0, index(tier_of(machine_volts)) - max(1, index(tier_of(eut)))))
    hot = min(surplus // h["perfect_every"], count) if recipe_heat is not None else 0
    plain = count - hot
    exact = ticks / speed / r["perfect_speed"] ** hot / (r["perfect_speed"] if perfect else r["speed"]) ** plain
    real_eut, real = up(base * r["power"] ** count), max(1, int(exact + 1e-9) if count else up(exact))
    return dict(out, ok=True, eut=real_eut, ticks=real, eu=real_eut * real, overclocks=count, perfect=count if perfect else hot)


def parallels(eut, machine_volts, amps, maximum, eut_factor=1):
    """How many copies fit in the power. They are filled first, overclocks come from what is left."""
    _positive(eut=eut, machine_volts=machine_volts, amps=amps, eut_factor=eut_factor)
    return min(maximum, int(machine_volts * amps / (eut * eut_factor) + 1e-9))


def furnace(eut, ticks, recipe_heat, coil, hatches):
    """A blast furnace recipe with these coils and energy hatches."""
    p, heat = hatch_power(hatches), furnace_heat(coil, hatches)
    return dict(overclock(eut, ticks, p["volts"], p["amps"], recipe_heat=recipe_heat, machine_heat=heat), heat=heat)


def upkeep(issues):
    """Power use grows by this factor with open maintenance issues. None means the machine stops."""
    r = DATA["rules"]["maintenance"]
    return None if issues >= r["stops_at"] else 1 / (1 - r["per_issue"] * issues)


# ---- cables ----

def accepts(eut, tier, hatches=0):
    """Amps a consumer can take in: by its hatches, or by recipe power for a singleblock."""
    return DATA["parts"]["energy_hatch"]["amps_in"] * hatches if hatches else 2 * eut // volts(tier) + 1


def cable(eut, tier, material, blocks, hatches=0, bare=False):
    """One consumer at the end of a cable. Gives volts left, average and peak amps, EU/t at the source and the thickness to lay."""
    _positive(eut=eut)
    c, v, r = DATA["cables"][material], volts(tier), DATA["rules"]["cable"]
    loss = c["wire_loss" if bare else "loss"]
    if loss is None: raise ValueError(f"no loss value for {material} {'wire' if bare else 'cable'}")
    left, peak, why = v - loss * blocks, accepts(eut, tier, hatches), []
    if index(c["tier"]) < index(tier): why.append(f"{material} burns: made for {c['tier']}, gets {tier}")
    if left <= 0: return {"ok": False, "why": why + ["nothing arrives"], "volts": 0, "amps": None, "peak": peak, "source": None, "lost": None, "thickness": None}
    amps = eut / left
    if amps > peak + 1e-9: why.append(f"starves: gets at most {peak * left} EU/t of {eut}")
    thick = next((t for t in r["thickness"] if t * c["amps"] >= peak), None)
    if thick is None: why.append("no cable of this material is thick enough")
    return {"ok": not why, "why": why, "volts": left, "amps": amps, "peak": peak, "source": amps * v, "lost": amps * loss * blocks, "thickness": thick}


def reach(eut, tier, material, hatches=0, bare=False):
    """Longest cable in blocks that still feeds this machine without stopping."""
    loss = DATA["cables"][material]["wire_loss" if bare else "loss"]
    if loss is None: raise ValueError(f"no loss value for {material}")
    spare = volts(tier) - eut / accepts(eut, tier, hatches)
    if spare < 0: return -1
    return math.inf if not loss else int(spare / loss + 1e-9)


# ---- fuel ----

def fuel_value(fuel, kind):
    values = DATA["fuels"][fuel]["kind"]
    if kind not in values: raise ValueError(f"{fuel} does not burn in a {kind} generator, only in: {', '.join(values)}")
    return values[kind]


def generator(kind, tier, fuel):
    """A singleblock generator at full load: EU/t out and litres per second."""
    g = DATA["generators"][kind]
    if tier not in g["efficiency"]: raise ValueError(f"there is no {tier} {kind} generator")
    tank = g["tank"][tier] if isinstance(g["tank"], dict) else g["tank"]
    return {"eut": volts(tier), "litres": TPS * (volts(tier) + output_loss(tier)) / (g["efficiency"][tier] * fuel_value(fuel, g["fuel"])), "tank": tank, "pollution": g["pollution"].get(tier, 0)}


def engine(name, fuel, boosted=False):
    """A large engine at full load. dynamo is the EU/t its dynamo must take."""
    g = DATA["engines"][name]
    if g.get("only") and fuel not in g["only"]: raise ValueError(f"{name} does not burn {fuel}")
    b = g["boosted"] if boosted else g
    extra = {k: v for k, v in b.items() if k in ("oxygen", "liquid_oxygen")}
    return dict(extra, eut=b["eut"], dynamo=b["eut"], litres=TPS * b["eut"] / b["efficiency"] / fuel_value(fuel, g["fuel"]), lubricant=b.get("lubricant_per_h", g["lubricant_per_h"]) / 3600, pollution=g["pollution"])


def fuel_for(eu, kind, tier, fuel):
    """Litres that deliver this much EU out of singleblock generators."""
    g = generator(kind, tier, fuel)
    return eu / g["eut"] * g["litres"] / TPS


def fuel_for_batch(recipe, runs, kind, tier, fuel, issues=0):
    """Litres for a number of runs; recipe is the result of overclock or furnace."""
    if not recipe["ok"]: raise ValueError(recipe["why"])
    factor = upkeep(issues)
    if factor is None: raise ValueError("too many maintenance issues, repair first")
    return fuel_for(recipe["eu"] * runs * factor, kind, tier, fuel)


def tank_lasts(litres, rate): return math.inf if rate <= 0 else litres / rate


def refill(litres, rate, travel, refining=0, capacity=None, safety=None):
    """When to fetch fuel. travel is there and back, refining the time until new fuel is ready.
    level: go when the tank falls to this. now: go at once. late: it runs dry before new fuel comes."""
    safety = DATA["planning"]["safety_s"] if safety is None else safety
    lead = travel + refining
    lasts, level = tank_lasts(litres, rate), rate * (lead + safety)
    return {"level": level, "lasts": lasts, "leave_in": max(0, lasts - lead - safety), "now": lasts <= lead + safety, "late": lasts < lead, "tank_too_small": capacity is not None and level >= capacity}


# ---- whole grid ----

def demand(machine, source_tier=None):
    """EU/t one machine group takes at the generators, with cable loss, repairs and transformers.
    Keys: eut, tier, count, hatches (0 for a singleblock), cable, blocks, issues, name."""
    count, tier, hatches = machine.get("count", 1), machine["tier"], machine.get("hatches", 0)
    name, notes, factor = machine.get("name", "machine"), [], upkeep(machine.get("issues", 0))
    if factor is None: return 0, [f"{name}: too many maintenance issues, it is off"]
    need = machine["eut"] * factor
    if machine.get("cable"):
        c = cable(need, tier, machine["cable"], machine.get("blocks", 0), hatches)
        notes += [f"{name}: {w}" for w in c["why"]]
        if c["source"] is None: return 0, notes
        need = c["source"]
    elif hatches and need > accepts(need, tier, hatches) * volts(tier): notes.append(f"{name}: too few energy hatches")
    if source_tier and source_tier != tier:
        names, a, b = DATA["tiers"]["names"], index(source_tier), index(tier)
        for out in (names[b:a] if a > b else names[a + 1:b + 1]): need *= 1 + output_loss(out) / volts(out)
    return need * count, notes


def can_run(machines, generators, stored=0):
    """Can these machines run together? generators: list of {"tier", "count", "amps"}. stored is the EU in batteries.
    transformers names the voltages that need one: without it a higher source voltage explodes the machine."""
    live = [g for g in generators if g.get("count", 1) > 0]
    supply = sum(volts(g["tier"]) * g.get("count", 1) * g.get("amps", 1) for g in live)
    top = max((g["tier"] for g in live), key=index, default=None)
    need, problems, transformers = 0, [], set()
    for m in machines:
        n, notes = demand(m, top)
        need, problems = need + n, problems + notes
        transformers |= {f"{g['tier']} to {m['tier']}" for g in live if g["tier"] != m["tier"]}
    short = need - supply
    return {"ok": short <= 1e-9 and not problems, "need": need, "supply": supply, "spare": -short, "problems": problems, "transformers": sorted(transformers),
            "lasts": math.inf if short <= 1e-9 else stored / short / TPS}


def size_generators(machines, kind, tier, fuel, reserve=None, hours=1):
    """How many singleblock generators to build, with double reserve by default, and the fuel for so many hours."""
    reserve = DATA["planning"]["reserve"] if reserve is None else reserve
    if reserve < 1: raise ValueError("a reserve below 1 plans a power failure")
    parts, g = [demand(m, tier) for m in machines], generator(kind, tier, fuel)
    problems, need = [w for _, notes in parts for w in notes], sum(n for n, _ in parts)
    count = up(need * reserve / g["eut"])
    rate = need / g["eut"] * g["litres"]
    return {"count": count, "need": need, "eut": count * g["eut"], "litres": rate, "litres_full": count * g["litres"], "stock": rate * 3600 * hours, "pollution": g["pollution"] * count, "problems": problems}


def target(age, reserve=None):
    """EU/t to build in this age before going on: the planned machine list times the reserve."""
    reserve = DATA["planning"]["reserve"] if reserve is None else reserve
    return reserve * sum(m["eut"] * m["count"] for m in DATA["ages"][age]["machines"])


# ---- steam ----

def size_boilers(steam, boiler, reserve=None, fuel=None):
    """Boilers for so many litres of steam per second. Weak output (old solar boilers) counts, not the best one."""
    reserve, b = DATA["planning"]["reserve"] if reserve is None else reserve, DATA["boilers"][boiler]
    _positive(steam=steam)
    if reserve < 1: raise ValueError("a reserve below 1 plans a power failure")
    count = up(steam * reserve / b.get("steam_worst", b["steam"]))
    out = {"count": count, "steam": count * b["steam"], "water": count * b["steam"] / DATA["water"]["steam_per_litre"], "pollution": count * b["pollution"], "warm": b.get("warm")}
    if b.get("water"): out["water"] = count * b["water"]
    if fuel:
        f = b["fuel"].get(fuel)
        if not f: raise ValueError(f"no burn time known for {fuel} in {boiler}")
        out["fuel"] = count * (f["litres_per_s"] if "litres_per_s" in f else 1 / f["seconds"])
    return out


def railcraft(tanks, high=False, fuel=None):
    """A Railcraft boiler at full heat, its warm-up time and the burn ticks that the warm-up eats."""
    r = DATA["railcraft"]
    if tanks not in r["sizes"]: raise ValueError(f"no such boiler, sizes are {r['sizes']}")
    p = r["high" if high else "low"]
    def burn(heat): return tanks * (r["base_fuel"] * (1 - r["tank_factor"] * tanks) + r["heat_fuel"] * min(heat / r["reference_heat"], 1) + r["pressure_fuel"] * p["max_heat"] / r["high"]["max_heat"])
    top, per_s = p["max_heat"], TPS / p["cycle"]
    heat, ticks, eaten, part = r["cold"], 0, 0, (top - r["cold"]) / 500
    for i in range(500):
        mid = heat + (i + .5) * part
        t = part * tanks / (r["step"] * (1 + 3 * (top - mid) / top))
        ticks, eaten = ticks + t, eaten + burn(mid) * t / p["cycle"]
    water = tanks * top / r["reference_heat"] * per_s
    out = {"steam": water * r["steam_per_litre"], "water": water, "burn": burn(top) * per_s, "warm": ticks / TPS, "warm_burn": eaten}
    if fuel: out["fuel"] = out["burn"] / (r["burn_ticks"][fuel] if fuel in r["burn_ticks"] else r["burn_per_litre"][fuel])
    return out


def turbine(kind, flow, optimal, efficiency, overflow_tier=1, fuel=None):
    """A large turbine: EU/t from a flow in litres per TICK. Flow above the maximum is cut."""
    _positive(flow=flow, optimal=optimal, efficiency=efficiency)
    t = DATA["turbines"][kind]
    value = t["eu_per_litre"] or fuel_value(fuel, "gas")
    (a, b), (c, d) = t["max_flow"], t["overflow"]
    used = min(flow, optimal * (a * overflow_tier + b))
    if used <= optimal: factor = 1 - (optimal - used) / optimal
    else: factor = 1 - (used - optimal) / (optimal * (c * overflow_tier + d))
    return {"eut": int(used * value * efficiency * factor + 1e-9), "used": used, "factor": factor}


# ---- pollution ----

def pollution(per_second):
    """Level where a chunk settles if nothing spreads, and what it does there. Above the spread limit neighbours share it, so real levels are lower."""
    p = DATA["pollution"]
    if not p["on"]: return {"level": 0, "spreads": False, "effects": []}
    level = per_second * p["cycle_ticks"] / TPS / p["loss"]
    return {"level": level, "spreads": level > p["spread"], "effects": [e["does"] for e in p["effects"] if level >= e["from"]]}


# ---- which plant to build ----

def average(age): return target(age, 1)


def sunny(always_day=False, cool=None):
    """Part of the time a solar boiler is hot enough for full steam. Counted step by step as the game does it."""
    s = DATA["solar"]
    heat, hot, seen, dusk = s["cold"], 0, 0, s["night"]
    for step in range(4 * s["day_ticks"] // s["step"]):
        t = step * s["step"] % s["day_ticks"]
        heat = min(s["max"], heat + (s["warm_day"] if always_day or not dusk[0] <= t < dusk[1] else s["warm_night"])) - s["step"] / (cool or s["cool"])
        heat = max(s["cold"], heat)
        if step * s["step"] >= 2 * s["day_ticks"]: seen, hot = seen + 1, hot + (heat > s["steam_from"])
    return hot / seen


def tanks(litres, humidity=1):
    """Railcraft water tanks for so many litres a second. They need no power, so they also work in a blackout."""
    _positive(humidity=humidity)
    return up(litres / (DATA["water"]["railcraft_water_tank"] * humidity))


def solar(eut, tier="LV", always_day=False, distilled=False):
    """High pressure solar boilers for an average of eut, swapped before they weaken."""
    _positive(eut=eut)
    s, g, b = DATA["solar"], generator("steam", tier, "steam"), DATA["boilers"]["hp_solar"]
    sun = sunny(always_day)
    count = up(eut * g["litres"] / g["eut"] / (b["steam"] * sun))
    steam = count * b["steam"]
    swaps = 0 if distilled else count * sun * 24 / s["weak_h"]
    return {"count": {"solar_boiler": count, "steam_turbine": up(steam / g["litres"])}, "eut": count * b["steam"] * sun / g["litres"] * g["eut"], "sun": sun, "steam": steam, "water": steam / DATA["railcraft"]["steam_per_litre"],
            "cost": {k: n * count for k, n in s["cost"].items()}, "swaps_a_day": swaps, "swap_minutes": swaps * s["swap_s"] / 60}


def wood_steam(eut, tier="LV", high=False, source="field_lv"):
    """Bonsais, steam coke ovens and full Railcraft boilers, charcoal and creosote both burnt."""
    _positive(eut=eut)
    r, w, g, b = DATA["railcraft"], DATA["wood"], generator("steam", tier, "steam"), railcraft(36, high)
    turbines = up(eut / g["eut"])
    steam = turbines * g["litres"]
    logs = steam / b["steam"] * b["burn"] * w["burn_reserve"] / (r["burn_ticks"]["charcoal"] + 250 * r["burn_per_litre"]["creosote"])
    farms = fields(logs, source)
    return {"count": {"railcraft_boiler": max(2, up(steam / b["steam"])), "coke_oven": up(logs * 90), "steam_turbine": turbines, source: farms}, "eut": turbines * g["eut"], "logs": logs, "steam": steam, "water": steam / r["steam_per_litre"] + farms * w["sources"][source]["water"], "warm_h": b["warm"] / 3600}


def fields(logs, source, seeds="logs"):
    """Farms for so many logs a second, with bred seeds or the "first" ones. Only half of an unmeasured farm sum counts."""
    s = DATA["wood"]["sources"][source]
    return up(logs / s[seeds] / (1 if s.get("firm") else DATA["wood"]["field_safety"]))


def train(eut, age, nitro=False):
    """A whole wood to benzene (or nitrobenzene) plant that gives this much on average after its own use."""
    _positive(eut=eut)
    w = DATA["wood"]; s, g = w["steps"][age], w["steps"][age].get("nitro" if nitro else "generator")
    if g is None: raise ValueError(f"nitrobenzene is not planned for {age}: benzene first, the acid line comes in IV")
    py, ex, di = w["pyrolyse"], w["extract"], w["distillation_tower" if s["tower"] else "distillery"]
    tar = (py["wood_tar"] + py["charcoal"] / ex["charcoal"] * ex["wood_tar"]) / py["log"]  # Litres from one log.
    n = s.get("parallel", 1)
    oven = overclock(py["eu"], py["ticks"], s["volts"], amps=1 if n == 1 else 4, parallel=n, speed=1 if n > 1 else (1 + s["coil"]) / 2)
    small = overclock(ex["eu"], ex["ticks"], s["small"], single=True)
    still = overclock(di["eu"], di["ticks"], s["volts"], single=not s["tower"])
    for r in (oven, small, still):
        if not r["ok"]: raise ValueError(f"{age}: {r['why']}")
    benzene, phenol = tar * di["benzene"] / di["wood_tar"], tar * di.get("phenol", 0) / di["wood_tar"]
    own = oven["eu"] / (n * py["log"]) + py["charcoal"] / py["log"] * small["eu"] + tar / di["wood_tar"] * still["eu"]
    main = "nitrobenzene" if nitro else "benzene"
    if nitro: own += benzene * w["nitro"]["eu"]
    gross = (benzene * fuel_value(main, "gas") + phenol * fuel_value("phenol", "gas")) * g["efficiency"]
    farm, farms = w["sources"][s["source"]], 0
    while True:  # The farms draw power too, so they are paid for as well.
        logs = (eut + farms * farm.get("eut", 0)) * TPS / (gross - own)
        spare = logs * w["burn_reserve"]  # Machines get room, the fuel use is the average.
        if fields(spare, s["source"]) <= farms: break
        farms += 1
    count = {s["source"]: farms, s["oven"]: up(spare * oven["ticks"] / TPS / (n * py["log"])), "fluid_extractor": up(spare * py["charcoal"] / py["log"] * small["ticks"] / TPS),
             "distillation_tower" if s["tower"] else "distillery": up(spare * tar * still["ticks"] / TPS / di["wood_tar"])}
    if nitro: count["nitro"] = up(spare * benzene / w["nitro"]["litres_per_s"])
    made = logs * gross / TPS
    count["xl_gas_turbine" if g["eut"] > 50000 else "large_gas_turbine" if g["eut"] > 2048 else "generator"] = up(made / g["eut"])
    out = {"count": count, "eut": eut, "gross": made, "own_use": made - eut, "logs": logs, "fuel": main, "litres": logs * benzene, "generator": g["name"], "water": farms * farm.get("water", 0), "first_seeds": None if farm.get("firm") else fields(spare, s["source"], "first"),
           "spare": {k: logs * tar * di.get(k, 0) / di["wood_tar"] for k in ("toluene", "creosote", "dimethylbenzene")}}
    if nitro: out["water"] += logs * benzene * w["nitro"]["distilled_water"]; out["nitric_acid"] = logs * benzene * w["nitro"]["acid"]
    return out


def rig(field, name="T1", hatch=None):
    """A drilling rig on chunks that show so many litres per operation each: litres a second when full, on average, and how long it lasts."""
    o = DATA["oil"]; r = o["rig"][name]; above = index(hatch or r["tier"]) - index(r["tier"])
    if above < 0: raise ValueError(f"rig {name} needs at least {r['tier']}")
    speed, ticks = .5 + .25 * above, o["rig_ticks"] / 2 ** above
    full = math.floor(2 * field * r["chunks"] * speed + 1e-9) / ticks * TPS
    whole = 2000 * field ** 2 * r["chunks"]
    return {"full": full, "average": full / 2, "litres": whole, "hours": whole / (full / 2) / 3600 if full else 0}


def oil_power(eut, age, field=None, berries=False):
    """Oil for this average draw with the best fuel of the age: litres a second, generators, and rigs on common fields."""
    _positive(eut=eut)
    o = DATA["oil"]; fuel = {"LV": "light_fuel", "MV": "diesel_distillery"}.get(age, "cetane_boosted_diesel")
    big = index(age) >= index("EV")
    if big: e = engine("large_combustion", fuel, True); value, one = e["eut"] / e["litres"] * TPS, e["eut"]
    else:
        real = {"diesel_distillery": "diesel"}.get(fuel, fuel); g = generator("diesel", age, real); value, one = g["eut"] * TPS / g["litres"], g["eut"]
    real = {"diesel_distillery": "diesel"}.get(fuel, fuel)
    oil = eut * TPS / (value * o["eu"][fuel] / fuel_value(real, "diesel"))
    out = {"count": {"large_combustion_engine" if big else "generator": up(eut / one), "refinery": 1}, "eut": eut, "fuel": real, "oil": oil, "spout_h": o["spout"] / oil / 3600, "water": 0}
    if berries:
        b = o["berry"][age]
        n = up(oil / (b["litres"] * DATA["wood"]["field_safety"])); out["count"][b["field"]] = n; out["water"] = n * DATA["wood"]["sources"][b["field"]]["water"]; out["first_seeds"] = up(oil / (b["first"] * DATA["wood"]["field_safety"]))
    elif age != "LV":
        name = max((n for n, r in o["rig"].items() if index(r["tier"]) <= index(age)), key=lambda n: o["rig"][n]["chunks"])
        r = rig(field or o["usual_field"], name)
        out["count"]["rig"], out["rig"], out["field_h"] = up(oil / r["average"]), name, r["hours"]
    return out


def canola(eut, age):
    """Biodiesel from canola for this average draw, after its own use."""
    _positive(eut=eut)
    c, g = DATA["canola"], generator("diesel", age, "bio_diesel"); f = c["fields"][age]
    value = g["eut"] * TPS / g["litres"]; litres = eut * TPS / (value - c["own"]); half = DATA["wood"]["field_safety"]; n = up(litres / (f["litres"] * half))
    count = {f["field"]: n, "fluid_extractor": up(litres / c["flower"] * c["press_s"]), "chemical_reactor": up(litres / c["reactor"]) + 1, "electrolyzer": up(litres * c["hydrogen"] / c["electrolyzer"]), "generator": up(litres * value / TPS / g["eut"])}
    return {"count": count, "eut": eut, "litres": litres, "own_use": litres * c["own"] / TPS, "water": n * DATA["wood"]["sources"][f["field"]]["water"], "first_seeds": up(litres / (f["first"] * half))}


def oil_for_fuel(stock, age):
    """Litres of oil or of a cut that fuel may take: only what lies above a day of chemistry."""
    o = DATA["oil"]
    return max(0, stock - o["chemistry"][age] * 3600 * o["reserve_h"])


def option(name, eut, age, always_day=False):
    """One kind of plant for this average draw: what to build, ground, water, hands."""
    o = DATA["options"][name]
    if age not in o["ages"]: raise ValueError(f"{name} is no plant for {age}, only for {', '.join(o['ages'])}")
    late = "ready" in o and index(age) < index(o["ready"])
    if name == "hp_solar": out = solar(eut, age, always_day)
    elif name == "wood_steam": out = wood_steam(eut, age, *((False, "field_lv") if age == "LV" else (True, "field_mv")))
    elif name in ("benzene", "nitrobenzene"): out = train(eut, age, name == "nitrobenzene")
    elif name == "canola": out = canola(eut, age)
    elif name in ("oil", "oil_berry"): out = oil_power(eut, age, berries=name == "oil_berry")
    else:
        _positive(eut=eut)
        count = up(eut / o["eut"]); out = {"count": {"reactor": count}, "eut": count * o["eut"], "rods_a_day": count * 40 * 24 / o["fuel_h"], "water": 0}
    ground = {**DATA["floor"], **{k: v["floor"] for k, v in DATA["wood"]["sources"].items()}}
    floor = sum(ground[k] * n for k, n in out["count"].items())
    repairs = sum(out["count"].get(m, 0) for m in DATA["multiblocks"]) * 24 / DATA["rules"]["maintenance"]["mean_hours_between"]
    return dict(out, option=name, title=o["name"], floor=floor, per_block=out["eut"] / floor, ready=not late, alone_h=o["alone_h"], stall=o["stall"], missing=o["missing"], grows=o["grows"], repairs_a_day=repairs,
                hands=o["hands"] + repairs + (out["swap_minutes"] if name == "hp_solar" else 0))


def compare(age, need=None, always_day=False):
    """Every plant of this age side by side for an average draw, the ones that wait for a material last, few hands first."""
    need, rows = average(age) if need is None else need, []
    for name, o in DATA["options"].items():
        if age not in o["ages"] or name == "nitrobenzene" and "nitro" not in DATA["wood"]["steps"][age]: continue
        rows.append(option(name, need, age, always_day))
    return sorted(rows, key=lambda r: (not r["ready"], r["hands"], -r["per_block"]))


def path(age, humidity=1, always_day=False):
    """The decision for this age: two legs that each carry the average draw, what stays from before, the fallback, water, oil and when to go on."""
    p, need = DATA["paths"][age], average(age)
    legs = [dict(option(l["option"], need * l["share"], age, always_day), leg="AB"[i]) for i, l in enumerate(p["legs"])]
    water = sum(l["water"] for l in legs)
    build = {}
    for l in legs:
        for k, n in l["count"].items(): build[k] = build.get(k, 0) + n
    return {"age": age, "average": need, "target": target(age), "eut": sum(l["eut"] for l in legs), "legs": legs, "build": build, "keep": p["keep"], "fallback": p["fallback"], "extra": p.get("extra"), "why": p["why"], "switch": p["switch"],
            "water": {"litres": water, "pumps": up(water / (DATA["water"]["pump_t1"] * humidity)), "start_tanks": tanks(sum(l["water"] for l in legs if l["option"] == "hp_solar") or solar_water(), humidity)},
            "oil": {"source": DATA["oil"]["source"][age], "chemistry": DATA["oil"]["chemistry"][age], "reserve": DATA["oil"]["chemistry"][age] * 3600 * DATA["oil"]["reserve_h"], "tanks": DATA["oil"]["tanks"]}, "buffer": buffer(age)}


def solar_water():
    """Water of the solar boilers that LV built and that stay for the black start."""
    return solar(average("LV"))["water"]


def switch(age, eut, legs_run_h=0):
    """May the team leave this age as far as power goes? Both legs have to run for a day at the target."""
    why = ([f"{target(age) - eut:.0f} EU/t are missing"] if eut < target(age) else []) + ([f"both legs ran only {legs_run_h} of 24 h"] if legs_run_h < 24 else [])
    return {"ok": not why, "why": why, "next": DATA["paths"][age]["switch"]}


def buffer(age):
    """The store of this age and the seconds it holds the whole average draw. Fuel in the tank does the rest."""
    b = DATA["buffer"]
    eu = b["count"][age] * b["batteries"][age] if age in b["count"] else b["capacitors"][age] * DATA["parts"]["supercapacitor"]["capacity"][age]
    burn = DATA["generators"]["diesel"]["efficiency"][age] if index(age) < index("EV") else DATA["engines"]["large_combustion"]["boosted"]["efficiency"]
    diesel = average(age) * b["diesel_share"] * TPS * 3600 * b["fuel_h"] / fuel_value("diesel", "diesel") / burn
    return {"eu": eu, "seconds": eu / average(age) / TPS, "fuel_h": b["fuel_h"], "diesel": diesel}


def alarm(stored, fuel_h=math.inf, supply=None, need=None):
    """What to do at this level of the store (0 to 1), hours of fuel left, and supply against need. The strongest level wins."""
    b = DATA["buffer"]
    hit = [l for l in b["levels"] if stored < l["below"]]
    out = dict(do=hit[-1]["do"], what=hit[-1]["what"]) if hit else {"do": "ok", "what": ""}
    if out["do"] == "ok" and (fuel_h < b["low_fuel_h"] or supply is not None and need is not None and supply < need):
        out = {"do": "watch", "what": f"Fuel for {fuel_h:.1f} h left, look at the field and the ovens" if fuel_h < b["low_fuel_h"] else "More is drawn than made, the store is sinking"}
    return out


def black_start(): return list(DATA["black_start"]["steps"])
