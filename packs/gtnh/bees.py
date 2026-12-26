"""Bees: the breeding tree to a species, which pair next, what to keep, and how long it takes. Facts sit in bees.json.

    python packs/gtnh/bees.py tree Platinum                steps, what each needs, generations and hours
    python packs/gtnh/bees.py tree Stardust --house magic --visit 20
    python packs/gtnh/bees.py home Oil                     climate, flowers and housing of a species
    python packs/gtnh/bees.py pays --age ev                which species are worth a hive in this age
    python packs/gtnh/bees.py fast --age ev                the cheapest bees with a quick speed allele
    python packs/gtnh/bees.py sim Stardust --runs 20       breeds it with real genetics and counts"""
import argparse, json, random, re
from collections import Counter, namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "bees.json").read_text(encoding="utf-8"))
SPECIES, RULES, GUESS = DATA["species"], DATA["rules"], DATA["guessed"]
AGES = ["steam", "lv", "mv", "hv", "ev", "iv", "luv", "zpm", "uv"]
GENES = ["SPECIES"] + DATA["genes"]
AT = {g: i for i, g in enumerate(GENES)}
TEMPS, WETS = DATA["climate"]["temperature"], DATA["climate"]["humidity"]
Step = namedtuple("Step", "a b to chance needs")
STEPS = [Step(m[0], m[1], m[2], m[3], m[4] if len(m) > 4 else {}) for m in DATA["mutations"]]
MAKES, PAIRS = {}, {}
for _s in STEPS:
    MAKES.setdefault(_s.to, []).append(_s)
    PAIRS.setdefault(frozenset((_s.a, _s.b)), []).append(_s)

# Sets of frames. Magic ones come from MagicBees and need Thaumcraft. All stay under the factor 10 that can spoil a pristine princess.
HOUSES = {"plain": ("apiary", ["impregnated"] * 3), "magic": ("apiary", ["metabolic", "metabolic", "necrotic"]),
          "frenzy": ("apiary", ["frenzy"]),  # Exactly 10, so one alone. It costs 1,000 LP each time and never wears out.
          "alveary": ("alveary", []), "industrial": ("industrial apiary", [])}
DONOR = "forestry.speciesForest"  # Common in the wild and fertility 3, so its line always stays to mend the ones with fertility 1.
RESERVE = 6  # Pure drones that stay in the chest for each line still needed.


def age_ok(age, limit): return AGES.index(age) <= AGES.index(limit)


def find(name):
    """A species by its whole ID or by its name. GregTech's wins when two mods share a name."""
    if name in SPECIES: return name
    hits = [u for u, s in SPECIES.items() if s["name"].lower() == name.lower()]
    if not hits: raise ValueError(f"no bee called {name}")
    return min(hits, key=lambda u: ["gregtech", "forestry", "extrabees", "magicbees", "gtpp"].index(SPECIES[u]["mod"]))


def name(uid):
    s = SPECIES[uid]
    twins = sum(o["name"] == s["name"] for o in SPECIES.values()) > 1
    return s["name"] + (f" ({s['mod']})" if twins else "")


# ---- genes ----

def value(gene, allele):
    v = DATA["alleles"].get(allele)
    return v[0] if v else allele


def dominant(allele):
    if allele in SPECIES: return bool(SPECIES[allele]["dominant"])
    v = DATA["alleles"].get(allele)
    return bool(v and v[1])


def active(pair): return pair[0] if dominant(pair[0]) or not dominant(pair[1]) else pair[1]


def true(uid):
    """The pure genome of a species as it leaves a mutation: both alleles from its template."""
    return tuple((a, a) for a in [uid] + SPECIES[uid]["genes"])


def gene(bee, which): return value(which, active(bee[AT[which]]))


def pure(bee, uid=None): return bee[0][0] == bee[0][1] and uid in (None, bee[0][0])


def count(bee, uid): return (bee[0][0] == uid) + (bee[0][1] == uid)


def line_pure(princess, drones, uid):
    """A line is safe when princess and at least RESERVE drones are pure and it grows by itself."""
    good = sum(n for d, n in Counter(drones).items() if pure(d, uid) and gene(d, "FERTILITY") >= 2)
    return pure(princess, uid) and gene(princess, "FERTILITY") >= 2 and good >= RESERVE


# ---- housing ----

def housing(kind="plain"):
    """Factors of a housing with its frames and the hard mode of the pack. Production adds up, the rest multiplies."""
    house, frames = HOUSES[kind]
    h = DATA["housings"][house]
    out = {"house": house, "frames": frames, "mutation": h["mutation"], "lifespan": h["lifespan"] * RULES["lifespan"],
           "production": h["production"] + RULES["production"], "base": h["base"]}
    if h["mutation"] and max(1, h["mutation"]) and frames:
        for f in frames:
            f = DATA["frames"][f]
            out["mutation"] *= f["mutation"]; out["lifespan"] *= f["lifespan"]; out["production"] += f["production"]
    if out["mutation"] > 10: raise ValueError("over 10 the princess can turn ignoble")
    out["mutation"] *= RULES["mutation"]
    return out


def life(bee, house, speed=0):
    """Seconds from putting princess and drone in to princess and drones coming out."""
    ticks = gene(bee, "LIFESPAN") * house["lifespan"] * RULES["bee_tick"]
    if speed: return (RULES["mate_ticks"] / 2 ** speed + max(100, ticks / 2 ** speed)) / 20
    return (RULES["mate_ticks"] + max(1, ticks)) / 20


def tolerated(uid):
    """Temperatures and humidities a pure bee of this species works in."""
    s, out = SPECIES[uid], []
    for i, scale, which in ((0, TEMPS, "TEMPERATURE_TOLERANCE"), (1, WETS, "HUMIDITY_TOLERANCE")):
        at, rule = scale.index(s["climate"][i]), value(which, s["genes"][AT[which] - 1])
        way, n = (rule.split("_") + ["0"])[:2]
        low = at - int(n) if way in ("BOTH", "DOWN") else at
        high = at + int(n) if way in ("BOTH", "UP") else at
        out.append([x for j, x in enumerate(scale) if low <= j <= high])
    return out


def home(uid):
    """Where a species lives and what must stand around it."""
    s = SPECIES[uid]
    g = dict(zip(DATA["genes"], s["genes"]))
    temps, wets = tolerated(uid)
    yes = lambda a: a == "forestry.boolTrue"
    return {"temperature": temps, "humidity": wets, "flowers": DATA["flowers"].get(g["FLOWER_PROVIDER"], g["FLOWER_PROVIDER"]),
            "at_night_too": yes(g["NOCTURNAL"]), "in_rain": yes(g["TOLERANT_FLYER"]), "without_sky": yes(g["CAVE_DWELLING"]),
            "effect": g["EFFECT"].split(".")[-1], "suit": hurts(g["EFFECT"])}


SAFE = "effectNone effectBeatific effectFertile effectExploration effectFestiveEaster effectSnowing effectCleansing effectDigSpeed effectMoveSpeed effectMachineBoost birthday fireworks".split()


def hurts(effect): return effect.split(".")[-1] not in SAFE


def princess_side(step):
    """Which parent goes in as princess, and the climates where it works and the mutation may happen."""
    best = None
    for p, d in ((step.a, step.b), (step.b, step.a)):
        temps, wets = tolerated(p)
        temps = [t for t in temps if t in step.needs.get("temperature", TEMPS)]
        wets = [w for w in wets if w in step.needs.get("humidity", WETS)]
        if "NETHER" in step.needs.get("biome", []): temps, wets = [t for t in temps if t == "HELLISH"], [w for w in wets if w == "ARID"]
        elif not step.needs.get("biome"): temps = [t for t in temps if t != "HELLISH" or "HELLISH" in step.needs.get("temperature", [])] or temps
        g = true(p)
        rank = (bool(temps and wets), min(2, gene(g, "FERTILITY")), -gene(g, "LIFESPAN"))
        if best is None or rank > best[0]: best = (rank, p, d, temps, wets)
    return {"princess": best[1], "drone": best[2], "temperature": best[3], "humidity": best[4], "fits": best[0][0]}


# ---- the tree ----

def step_age(step):
    """The age that can fulfil what a mutation asks for. Judged, not read."""
    ages = ["lv"]
    if "dimension" in step.needs: ages.append(GUESS["dimension_age"].get(str(step.needs["dimension"][0]), "uv"))
    if "NETHER" in step.needs.get("biome", []): ages.append(GUESS["nether_age"])
    for block in step.needs.get("under", []):
        ages += [a for k, a in GUESS["block_age"].items() if k in block]
    return max(ages, key=AGES.index)


def step_cost(step, house):
    """Expected generations: until the first hit, then to a pure line. Fitted to the simulation with two working princesses."""
    p = min(1, step.chance / 100 * house["mutation"])
    kids = 1 + max(2, min(3, value("FERTILITY", SPECIES[step.a]["genes"][2])))
    hit = 1 - (1 - min(1, 1.1 * p)) ** (2 * kids)
    n = 1 / hit + 8.5 + 4 * (value("FERTILITY", SPECIES[step.to]["genes"][2]) < 2)
    w = step.needs
    return n + 10 * ("NETHER" in w.get("biome", [])) + 30 * ("dimension" in w) + 60 * (bool(w.get("dates")) or bool(w.get("person"))) + 3 * ("moon" in w)


def wild():
    """Species that need no breeding: hive -> the age it is reached. Drones from the villager count too."""
    out = {}
    for h in DATA["hives"]:
        for uid, chance, _ in h["drops"]:
            if uid in SPECIES: out[uid] = max(out.get(uid, 0), chance)
    for uid in DATA["trade"]["drones"]: out.setdefault(uid, 50)
    return out


def tree(target, age="uv", kind="plain", have=()):
    """The cheapest set of steps to a species, parents first. A species used twice is bred once."""
    house, base = housing(kind), {**{u: 0 if c >= 50 else 5 for u, c in wild().items() if age_ok(GUESS["wild_age"].get(u, "lv"), age)}, **{u: 0 for u in have}}
    if not house["mutation"]: raise ValueError("nothing mutates in a bee house")
    usable = [s for s in STEPS if s.to not in base and not s.needs.get("person") and age_ok(step_age(s), age)]
    costs, pick, best = {_key(s): step_cost(s, house) for s in usable}, {}, dict(base)
    moved = True
    while moved:
        moved = False
        for s in usable:
            if s.a in best and s.b in best:
                c = best[s.a] + best[s.b] + costs[_key(s)]
                if c < best.get(s.to, 1e9) - 1e-9: best[s.to], pick[s.to], moved = c, s, True
    if target not in best: raise ValueError(f"no way to {name(target)} by {age.upper()}")

    def walk(uid, choice, out, path=()):
        if uid in base: return out
        if uid in path: return None  # A circle.
        s = choice.get(uid)
        if s is None: return None
        for p in (s.a, s.b):
            if p not in {x.to for x in out} and walk(p, choice, out, path + (uid,)) is None: return None
        if s not in out: out.append(s)
        return out
    total = lambda steps: sum(costs[_key(s)] for s in steps) + sum(base.get(u, 0) for u in {p for s in steps for p in (s.a, s.b)})
    steps = walk(target, pick, [])
    # Sharing parents can beat the sum of two cheap ones, so try every other mutation for each species in the tree.
    better = True
    while better:
        better = False
        for uid in [s.to for s in steps]:
            for s in MAKES[uid]:
                if s not in usable or s == pick[uid] or s.a not in best or s.b not in best: continue
                other = walk(target, {**pick, uid: s}, [])
                if other is not None and total(other) < total(steps) - 1e-9:
                    pick, steps, better = {**pick, uid: s}, other, True
    return steps


def _key(s): return s.a, s.b, s.to



# ---- which pair next ----

def goal(target, **genes):
    """What a finished bee must have. Fertility under 2 never gives a spare drone, so it is always part of the goal."""
    want = {"SPECIES": {target}, "FERTILITY": {a for a, v in DATA["alleles"].items() if "fertility" in a.lower() and v[0] >= 2}}
    for g, alleles in genes.items(): want[g] = set(alleles)
    return want


def good(bee, want): return {g: sum(a in ok for a in bee[AT[g]]) for g, ok in want.items()}


def finished(bee, want): return all(n == 2 for n in good(bee, want).values())


def hit_chance(princess, drone, step):
    """How likely a mutation is even tried with the right pair: primary of one with secondary of the other."""
    pair = {step.a, step.b}
    return (({princess[0][0], drone[0][1]} == pair) + ({drone[0][0], princess[0][1]} == pair)) / 2


def _worth(p, d):
    """Expected worth of a trait in a daughter: one good allele counts .75, two count 1. p and d are the good alleles of the parents."""
    p, d = p / 2, d / 2
    return .75 * (p + d) - .5 * p * d


def next_pair(princesses, drones, step, want, spare=None):
    """The best (princess, drone) for this step, or None. spare: species -> drones that must stay.

    Princesses are the working ones only. The keeper of a line never leaves its line: see keepers()."""
    spare = spare or {}
    left = Counter(drones)
    total = Counter()
    for d, n in left.items(): total[d[0][0]] += n * pure(d)
    may = [d for d in left if not pure(d) or total[d[0][0]] > spare.get(d[0][0], 0)]
    best = None
    found = any(count(b, step.to) for b in list(princesses) + may)
    for p in princesses:
        gp = good(p, want)
        for d in may:
            if found:
                gd = good(d, want)
                score = sum((1.3 if g == "SPECIES" else 1) * _worth(gp[g], gd[g]) for g in want) + .3 * hit_chance(p, d, step)
            else:
                fits = sum(a in (step.a, step.b) for a in d[0])
                if not fits or pure(p) and pure(d, p[0][0]): continue
                # First the chance of a mutation now, then daughters that carry both parents.
                score = hit_chance(p, d, step) + .1 * (fits + sum(a in (step.a, step.b) for a in p[0])) + .1 * (len({*p[0], *d[0]} & {step.a, step.b}) == 2) + .02 * min(3, gene(p, "FERTILITY"))
            if best is None or score > best[0]: best = (score, p, d)
    return best and best[1:]


def keep(drones, needed, want=None, most=64):
    """Splits drones into what stays and what goes. Pure ones of needed lines stay up to a stack, and all that carry a wanted species."""
    stay, go, seen = Counter(), Counter(), Counter()
    target = next(iter(want["SPECIES"])) if want else None
    for d, n in sorted(Counter(drones).items(), key=lambda x: (-gene(x[0], "FERTILITY"), x[0])):
        if pure(d) and d[0][0] in needed or target and count(d, target):
            room = max(0, most - seen[d[0]])
            stay[d] += min(n, room); go[d] += n - min(n, room); seen[d[0]] += min(n, room)
        else: go[d] += n
    return +stay, +go


def may_use(princess, princesses, needed):
    """A princess may go into a cross only when it is not the last pure one of a line that is still needed."""
    s = princess[0][0]
    return not pure(princess) or s not in needed or sum(pure(p, s) for p in princesses) > 1


def keepers(princesses, needed): return {u: next(p for p in princesses if pure(p, u)) for u in needed if any(pure(p, u) for p in princesses)}


def from_row(row):
    """A bee as bee_bag and bee_read of the bridge report it, or None before its analysis."""
    return tuple(tuple(row["genes"][g]) for g in GENES) if row.get("analyzed") else None


def advise(rows, target, age="uv", kind="plain"):
    """The next job from what lies in the chests. rows: bees as the bridge reports them, each with its own "slot".

    Jobs: scan, scoop a species, grow a line, pair for a step, done. "risk" means bee_put needs side down."""
    blind = [r["slot"] for r in rows if r["role"] != "frame" and not r.get("analyzed")]
    if blind: return {"do": "scan", "slots": blind}
    ladies = [(r["slot"], from_row(r)) for r in rows if r["role"] == "princess"]
    males, where = Counter(), {}
    for r in rows:
        if r["role"] == "drone": males[from_row(r)] += r["count"]; where[from_row(r)] = r["slot"]
    line = lambda u: next(((s, b) for s, b in ladies if pure(b, u) and gene(b, "FERTILITY") >= 2), None)
    own = lambda u: [d for d in males if pure(d, u) and gene(d, "FERTILITY") >= 2]
    amount = lambda u: sum(males[d] for d in own(u))
    if line(target) and amount(target) >= RESERVE: return {"do": "done"}
    seen = {b[0][0] for _, b in ladies}
    steps = tree(target, age, kind, [u for u in seen if line(u) and amount(u) >= RESERVE and u != target])
    step = steps[0] if steps else Step(target, target, target, 0, {})
    needed = {p for s in steps for p in (s.a, s.b)} | {DONOR}
    for u in (DONOR, step.a, step.b):
        if u == DONOR or gene(true(u), "FERTILITY") >= 2 or line(u) and own(u):
            if not line(u) or not own(u): return {"do": "scoop", "species": u}
            if amount(u) < 3: return {"do": "grow", "species": u, "princess": line(u)[0], "drone": where[own(u)[0]]}
        elif not sum(males[d] for d in males if count(d, u)): return {"do": "scoop", "species": u}
        else: step = Step(u, u, u, 0, {})  # First mend its fertility.
        if step.to == u: break
    kept = {line(u)[0] for u in needed if line(u) and u != step.to}
    crew = [(s, b) for s, b in ladies if s not in kept and may_use(b, [x for _, x in ladies], needed - {step.to})]
    if not crew: return {"do": "scoop", "species": DONOR}
    want = goal(step.to)
    ready = [(s, b) for s, b in crew if finished(b, want)]
    mates = Counter({d: n for d, n in males.items() if finished(d, want)})
    if ready and mates: return {"do": "grow", "species": step.to, "princess": ready[0][0], "drone": where[next(iter(mates))]}
    pair = next_pair([b for _, b in crew], males, step, want, {u: 1 for u in (step.a, step.b, DONOR) if u != step.to})
    if not pair: return {"do": "scoop", "species": step.a}
    slot = next(s for s, b in crew if b == pair[0])
    stay, go = keep(males, needed | {target}, want)
    return {"do": "pair", "step": [step.a, step.b, step.to], "needs": step.needs, "princess": slot, "drone": where[pair[1]],
            "risk": pure(pair[0]) and not pure(pair[1], pair[0][0][0]), "throw": [where[d] for d in go if d not in stay and d != pair[1]]}


# ---- real genetics ----

def _mutated(one, two, house, rng, allowed):
    """Forestry's mutateSpecies: the template of a new species, or None."""
    pair = (one[0][0], two[0][1]) if rng.random() < .5 else (two[0][0], one[0][1])
    if pair[0] == pair[1]: return None
    tries = [s for s in PAIRS.get(frozenset(pair), ()) if allowed(s)]
    rng.shuffle(tries)
    for s in tries:
        if rng.random() * 100 < s.chance * house["mutation"]: return true(s.to)
    return None


def child(queen, mate, house, rng, allowed):
    one, two = _mutated(queen, mate, house, rng, allowed) or queen, _mutated(mate, queen, house, rng, allowed) or mate
    out = []
    for x, y in zip(one, two):
        a, b = x[rng.random() < .5], y[rng.random() < .5]
        out.append((a, b) if rng.random() < .5 else (b, a))
    return tuple(out)


def litter(queen, mate, house, rng, allowed=lambda s: not s.needs):
    """One princess and the drones of one queen."""
    return child(queen, mate, house, rng, allowed), [child(queen, mate, house, rng, allowed) for _ in range(max(1, gene(queen, "FERTILITY")))]


class Yard:
    """Some apiaries of one bot: every line has a keeper, the rest breed. Time runs in generations."""

    def __init__(self, seed=0, kind="plain", workers=2, visit=0, speed=0):
        self.rng, self.house, self.workers, self.visit, self.speed = random.Random(seed), housing(kind), workers, visit * 60, speed
        self.drones, self.keeper = Counter(), {}
        self.generations, self.seconds, self.wild, self.ready = 0, 0.0, 0, {}
        self.log = []
        self.scoop(DONOR)

    def scoop(self, uid):
        """A line from the wild: a pure princess and drones from some hives."""
        self.drones[true(uid)] += RESERVE + 2
        self.wild += 1
        if gene(true(uid), "FERTILITY") >= 2: self.keeper[uid] = true(uid)
        else: self.convert(uid, 8)  # It would never give a spare drone, so it gets a better fertility first.

    def fresh(self):
        self.wild += 1
        return true(DONOR)

    def wait(self, bees):
        spent = max(life(b, self.house, self.speed) for b in bees)
        self.seconds += max(spent, self.visit)
        self.generations += 1

    def tend(self, needed):
        """Keepers mate with a drone of their own line in every round and give f - 1 spare drones."""
        for u in needed:
            q = self.keeper.get(u)
            if q is None: continue
            mate = next((d for d in self.drones if pure(d, u) and self.drones[d] > 0), None)
            if mate is None: continue
            if self.drones_of(u) >= 64: continue
            self.drones[mate] -= 1
            self.keeper[u], more = litter(q, mate, self.house, self.rng)
            assert pure(self.keeper[u], u)
            self.drones.update(more)
        self.drones = +self.drones

    def drones_of(self, u): return sum(n for d, n in self.drones.items() if pure(d, u))

    def convert(self, uid, more=16):
        """A line from drones alone, as the villager sells them, on any princess from a hive."""
        self.drones[true(uid)] += more
        self.breed(Step(uid, uid, uid, 0, {}), goal(uid))

    def breed(self, step, want, most=4000):
        """Works on one step until its line is pure and safe. Returns the generations it took."""
        start, clock, need = self.generations, self.seconds, [u for u in sorted({step.a, step.b, DONOR}) if u in self.keeper]
        side = princess_side(step)["princess"] if step.a != step.b else step.a
        crew = [self.fresh() for _ in range(self.workers)]
        while True:
            for p in crew:
                if finished(p, want) and sum(n for d, n in self.drones.items() if finished(d, want)) >= RESERVE:
                    self.keeper[step.to] = p
                    self.drones, _ = keep(self.drones, set(self.keeper))
                    # The other workers go back to the chest as spare princesses, so later steps need fewer hives.
                    self.wild -= len(crew) - 1
                    self.log.append((step, self.generations - start))
                    # When independent branches run side by side, a step only waits for its own two parents.
                    self.ready[step.to] = max(self.ready.get(step.a, 0), self.ready.get(step.b, 0)) + self.seconds - clock
                    return self.generations - start
            if self.generations - start > most: raise RuntimeError(f"stuck at {name(step.to)}")
            nxt, busy = [], []
            for p in crew:
                pair = next_pair([p], +self.drones, step, want, {u: 1 for u in need if u != step.to})
                if pair is None: nxt.append(p); continue
                self.drones[pair[1]] -= 1
                q, more = litter(p, pair[1], self.house, self.rng, lambda s: s == step or not s.needs)
                self.drones.update(more)
                busy.append(p); nxt.append(q)
            crew = nxt
            self.tend(need)
            self.drones, _ = keep(self.drones, set(self.keeper), want)
            self.wait(busy or [true(side)])


def simulate(target, kind="plain", age="uv", seed=0, workers=2, visit=0, traits=None, speed=0):
    """Breeds a target from wild hives. traits: gene -> alleles the last step must also reach."""
    target = find(target)
    steps, yard = tree(target, age, kind), Yard(seed, kind, workers, visit, speed)
    wilds = {p for s in steps for p in (s.a, s.b)} - {s.to for s in steps}
    hives = {u for h in DATA["hives"] for u, _, _ in h["drops"]}
    for u in sorted(wilds - {DONOR}):
        if u in hives: yard.scoop(u)
        else: yard.convert(u)
    for i, s in enumerate(steps):
        yard.breed(s, goal(s.to, **(traits or {}) if s.to == target else {}))
        still = {p for t in steps[i + 1:] for p in (t.a, t.b)} | {target}
        assert still & set(x.to for x in steps[:i + 1]) <= set(yard.keeper), "a line was lost"
    return yard, steps


def study(target, runs=10, **kw):
    """Average and spread of several simulated runs."""
    done = [simulate(target, seed=i, **kw)[0] for i in range(runs)]
    g, h = sorted(y.generations for y in done), sorted(y.seconds / 3600 for y in done)
    return {"runs": runs, "generations": sum(g) / runs, "generations_90": g[int(.9 * (runs - 1))], "hours": sum(h) / runs, "hours_90": h[int(.9 * (runs - 1))],
            "hours_side_by_side": sum(max(y.ready.values()) for y in done) / runs / 3600,
            "princesses": sum(y.wild for y in done) / runs}


def estimate(steps, kind="plain", visit=0, speed=0):
    """Expected generations and hours without a simulation, one step after the other."""
    house, out = housing(kind), []
    for s in steps:
        bare = Step(s.a, s.b, s.to, s.chance, {})
        n = step_cost(bare, house)
        out.append((s, n, n * max(visit * 60, life(true(princess_side(s)["princess"]), house, speed)) / 3600))
    return out


# ---- what pays ----

def fast(least=1.7, age="uv"):
    """Species with a quick speed allele, cheapest first. Crossed once into a producer it stays there for good."""
    out = []
    for uid in SPECIES:
        if gene(true(uid), "SPEED") < least: continue
        try: out.append((round(sum(n for _, n, _ in estimate(tree(uid, age)))), uid, gene(true(uid), "SPEED")))
        except ValueError: continue
    return sorted(out)


def output(uid, kind="alveary", upgrades=0, speed=0, allele=None):
    """Items an hour of a pure bee. allele: a better speed allele bred into it."""
    s, h = SPECIES[uid], housing(kind)
    made = 4 * 1.2 ** upgrades if kind == "industrial" and upgrades else h["production"]
    pace = value("SPEED", allele or s["genes"][0])
    out = Counter()
    for item, chance in [(i, c * 1.5) for i, c in s["products"]] + [(i, c) for i, c in s.get("specialties", [])]:
        # Both species alleles are the same, so the second one adds the half chance as its own roll.
        whole = item in [i for i, _ in s["products"]]
        rolls = [chance / 1.5, chance / 3] if whole else [chance]
        for c in rolls: out[item] += _roll(c, made + h["base"], pace) * 3600 * 20 / RULES["bee_tick"] * 2 ** speed
    return dict(out)


def _roll(chance, total, pace): return 0 if total <= 0 else 2.8 * (chance * 100) ** .52 * total ** .52 * pace ** .37 / 100


TARGETS = {"oil": ["gt:OIL", "eb:OIL"], "resin": ["gt:STICKY", "eb:RESIN", "ItemList.IC2_Resin.get(1, [])"], "platinum": ["gt:PLATINUM", "eb:PLATINUM"], "osmium": ["gt:OSMIUM"],
           "iridium": ["gt:IRIDIUM"], "palladium": ["gt:PALLADIUM"], "tungsten": ["gt:TUNGSTEN", "eb:TUNGSTEN"], "indium": ["gt:INDIUM"], "naquadah": ["gt:NAQUADAH"]}


def pays(age="uv", kind="alveary"):
    """For each wanted material: the species that give it, the cheapest tree and combs an hour. Only what the age can breed."""
    out = {}
    for what, combs in TARGETS.items():
        rows = []
        for uid, s in SPECIES.items():
            if not any(i in combs for i, _ in s["products"] + s.get("specialties", [])): continue
            try: steps = tree(uid, age)
            except ValueError: continue
            rate = sum(n for i, n in output(uid, kind).items() if i in combs)
            gens = sum(n for _, n, _ in estimate(steps))
            tiers = {r["tier"].lower() for c in combs for r in DATA["combs"].get(c, []) if r.get("tier") and any(i == c for i, _ in s["products"] + s.get("specialties", []))}
            rows.append({"species": uid, "steps": len(steps), "generations": round(gens), "an_hour": round(rate, 2), "comb_tier": sorted(tiers, key=lambda t: AGES.index(t) if t in AGES else 0)[-1:] or ["?"]})
        out[what] = sorted(rows, key=lambda r: r["generations"] / max(.01, r["an_hour"]))
    return out


def words(needs):
    """What a mutation asks for, as one line."""
    out = []
    for k, v in needs.items():
        if k == "under": out.append("under the hive " + " + ".join(v))
        elif k == "dimension": out.append(f"in {v[1]} ({v[0]})")
        elif k == "biome_id": out.append(f"in biome {v[1]}")
        elif k == "secret": continue
        else: out.append(k.replace("_", " ") + " " + (" or ".join(map(str, v)) if isinstance(v, list) else str(v)))
    return ", ".join(out)


def main(args=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    for cmd in ("tree", "sim"):
        p = sub.add_parser(cmd)
        p.add_argument("species"); p.add_argument("--age", default="uv", choices=AGES); p.add_argument("--house", default="plain", choices=list(HOUSES))
        p.add_argument("--visit", type=float, default=0, help="minutes between two visits of the bot")
        if cmd == "sim": p.add_argument("--runs", type=int, default=10); p.add_argument("--workers", type=int, default=2); p.add_argument("--speed", type=int, default=0, help="speed upgrade of an industrial apiary")
    p = sub.add_parser("home"); p.add_argument("species")
    p = sub.add_parser("fast"); p.add_argument("--age", default="uv", choices=AGES)
    p = sub.add_parser("pays"); p.add_argument("--age", default="uv", choices=AGES)
    a = ap.parse_args(args)
    if a.do == "tree":
        rows = estimate(tree(find(a.species), a.age, a.house), a.house, a.visit)
        for s, n, h in rows:
            side = princess_side(s)
            print(f"{name(side['princess'])} + {name(side['drone'])} = {name(s.to)}  {s.chance:g}%  {n:.0f} generations, {h:.1f} h"
                  + (f"  [{words(s.needs)}]" if words(s.needs) else "") + ("" if side["fits"] else "  (climate must be changed)"))
        print(f"{len(rows)} steps, {sum(r[1] for r in rows):.0f} generations, {sum(r[2] for r in rows):.0f} hours")
    elif a.do == "sim": print(json.dumps(study(a.species, a.runs, kind=a.house, age=a.age, workers=a.workers, visit=a.visit, speed=a.speed)))
    elif a.do == "home": print(json.dumps(home(find(a.species)), indent=1))
    elif a.do == "fast":
        for n, uid, v in fast(age=a.age)[:6]: print(f"{name(uid)}: speed {v}, {n} generations")
    else:
        for what, rows in pays(a.age).items():
            print(what + (": nothing yet" if not rows else ""))
            for r in rows[:4]: print(f"  {name(r['species'])}: {r['steps']} steps, {r['generations']} generations, {r['an_hour']} an hour, comb needs {r['comb_tier'][0].upper()}")


if __name__ == "__main__": main()
