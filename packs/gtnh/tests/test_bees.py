import importlib.util
import random
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("gtnh_bees", HERE / "bees.py")
bees = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bees)
F, C, M = "forestry.speciesForest", "forestry.speciesCommon", "forestry.speciesMarshy"
STEP = next(s for s in bees.STEPS if s.to == C and {s.a, s.b} == {F, M})


class DataTests(unittest.TestCase):
    def test_every_name_in_the_data_exists(self):
        for s in bees.STEPS:
            for u in (s.a, s.b, s.to): self.assertIn(u, bees.SPECIES)
            self.assertTrue(0 < s.chance <= 100, s)
        for h in bees.DATA["hives"]:
            for uid, chance, ignoble in h["drops"]: self.assertIn(uid, bees.SPECIES); self.assertTrue(0 < chance <= 100 and 0 <= ignoble < 1)

    def test_species_have_all_genes_and_a_climate(self):
        for u, s in bees.SPECIES.items():
            self.assertEqual(len(s["genes"]), len(bees.DATA["genes"]), u)
            self.assertIn(s["climate"][0], bees.TEMPS); self.assertIn(s["climate"][1], bees.WETS)
            for g in ("SPEED", "LIFESPAN", "FERTILITY"): self.assertIsInstance(bees.gene(bees.true(u), g), (int, float), u)
            temps, wets = bees.tolerated(u)
            self.assertIn(s["climate"][0], temps); self.assertIn(s["climate"][1], wets)

    def test_facts_that_were_checked_by_hand(self):
        self.assertEqual((STEP.chance, STEP.needs), (15, {}))
        star = bees.SPECIES[bees.find("Stardust")]
        self.assertEqual(star["genes"][0], "magicbees.speedBlinding")
        self.assertEqual(bees.value("SPEED", "gregtech.speedAccelerated"), 4)
        self.assertEqual(bees.DATA["rules"]["mode"], "HARD")
        self.assertNotIn("extrabees.species.titanium", bees.SPECIES)

    def test_sources_are_marked(self):
        for text in bees.DATA["sources"].values(): self.assertTrue(text.startswith("read: "))
        self.assertIn("guessed", bees.DATA)


class GeneTests(unittest.TestCase):
    def test_dominant_allele_works(self):
        fast, slow = "forestry.speedFastest", "forestry.speedSlowest"
        self.assertEqual(bees.active((fast, slow)), slow)
        self.assertEqual(bees.active((slow, fast)), slow)
        self.assertEqual(bees.active((fast, fast)), fast)

    def test_pure_parents_have_pure_children(self):
        rng, bee, house = random.Random(1), bees.true(F), bees.housing()
        for _ in range(200): self.assertEqual(bees.child(bee, bee, house, rng, lambda s: True), bee)

    def test_mutation_rate_matches_the_formula(self):
        rng, house, n = random.Random(2), bees.housing(), 20000
        hits = sum(bees.count(bees.child(bees.true(F), bees.true(M), house, rng, lambda s: s == STEP), C) > 0 for _ in range(n))
        p = .15 * .75
        self.assertAlmostEqual(hits / n, 1 - (1 - p) ** 2, delta=.01)

    def test_a_hybrid_gives_each_allele_half_the_time(self):
        rng, mix = random.Random(3), tuple((a[0], b[0]) for a, b in zip(bees.true(F), bees.true(M)))
        n = sum(bees.count(bees.child(mix, bees.true(F), bees.housing(), rng, lambda s: False), M) for _ in range(4000))
        self.assertAlmostEqual(n / 4000, .5, delta=.04)

    def test_no_mutation_without_its_condition(self):
        rng = random.Random(4)
        clay = next(s for s in bees.MAKES[bees.find("Clay")] if s.needs)
        kids = [k for _ in range(3000) for k in bees.litter(bees.true(clay.a), bees.true(clay.b), bees.housing(), rng)[1]]
        self.assertFalse(any(bees.count(k, clay.to) for k in kids))


class HousingTests(unittest.TestCase):
    def test_hard_mode_and_frames(self):
        plain, magic = bees.housing(), bees.housing("magic")
        self.assertAlmostEqual(plain["mutation"], .75)
        self.assertAlmostEqual(plain["lifespan"], 1.5)
        self.assertAlmostEqual(magic["mutation"], .75 * 1.8 ** 2)
        self.assertLess(bees.life(bees.true(F), magic), bees.life(bees.true(F), plain))
        self.assertAlmostEqual(bees.life(bees.true(F), plain), (20 * 1.5 * 550 + 100) / 20)

    def test_no_frames_can_spoil_a_princess(self):
        for kind in bees.HOUSES: self.assertLessEqual(bees.housing(kind)["mutation"] / .75, 10)

    def test_climate_of_both_parents_is_weighed(self):
        side = bees.princess_side(next(s for s in bees.MAKES["forestry.speciesSinister"] if "extrabees.species.basalt" in s[:2]))
        self.assertEqual(side["princess"], "extrabees.species.basalt")

    def test_home_names_flowers_and_suit(self):
        self.assertIn("water", bees.home(bees.find("Oil"))["flowers"])
        self.assertTrue(bees.hurts("forestry.effectAggressive")); self.assertFalse(bees.hurts("forestry.effectNone"))


class TreeTests(unittest.TestCase):
    def test_parents_come_first_and_nothing_twice(self):
        for t in ("Stardust", "Platinum", "Indium", "Naquadah", "Oil"):
            have = set(bees.wild())
            steps = bees.tree(bees.find(t))
            for s in steps:
                self.assertTrue({s.a, s.b} <= have, s); self.assertNotIn(s.to, have); have.add(s.to)
            self.assertEqual(steps[-1].to, bees.find(t))

    def test_age_limits_the_tree(self):
        with self.assertRaises(ValueError): bees.tree(bees.find("Stardust"), "mv")
        with self.assertRaises(ValueError): bees.tree(bees.find("Indium"), "ev")
        self.assertTrue(bees.tree(bees.find("Nickel"), "mv"))

    def test_nothing_mutates_in_a_bee_house(self):
        self.assertEqual(bees.DATA["housings"]["bee house"]["mutation"], 0)

    def test_a_line_already_there_shortens_the_tree(self):
        zinc = next(s.to for s in bees.tree(bees.find("Stardust")) if bees.SPECIES[s.to]["name"] == "Zinc")
        self.assertEqual(len(bees.tree(bees.find("Stardust"), have=[zinc])), 1)


class ChoiceTests(unittest.TestCase):
    def test_pairs_the_two_parents_first(self):
        p, d = bees.next_pair([bees.true(F)], Counter({bees.true(F): 9, bees.true(M): 9}), STEP, bees.goal(C))
        self.assertEqual((p[0][0], d[0][0]), (F, M))

    def test_takes_the_new_species_once_it_is_there(self):
        mix = ((C, F),) + bees.true(C)[1:]
        p, d = bees.next_pair([mix], Counter({bees.true(F): 9, bees.true(C): 1}), STEP, bees.goal(C))
        self.assertEqual(d, bees.true(C))

    def test_spare_drones_stay(self):
        self.assertIsNone(bees.next_pair([bees.true(F)], Counter({bees.true(M): 1}), STEP, bees.goal(C), {M: 1}))

    def test_last_princess_is_never_used(self):
        f, mix = bees.true(F), ((F, M),) + bees.true(F)[1:]
        self.assertFalse(bees.may_use(f, [f, mix], {F}))
        self.assertTrue(bees.may_use(f, [f, f], {F}))
        self.assertTrue(bees.may_use(mix, [f, mix], {F}))
        self.assertTrue(bees.may_use(f, [f], set()))

    def test_keep_and_throw_away(self):
        mix = ((F, M),) + bees.true(F)[1:]
        stay, go = bees.keep(Counter({bees.true(F): 80, mix: 3, bees.true(M): 5}), {F})
        self.assertEqual((stay[bees.true(F)], go[bees.true(F)], go[mix], go[bees.true(M)]), (64, 16, 3, 5))

    def test_line_is_pure_only_with_a_reserve(self):
        f = bees.true(F)
        self.assertTrue(bees.line_pure(f, [f] * 6, F)); self.assertFalse(bees.line_pure(f, [f] * 5, F))
        slow = bees.true("forestry.speciesEnded")
        self.assertFalse(bees.line_pure(slow, [slow] * 9, "forestry.speciesEnded"), "fertility 1 never grows")


class Box:
    """A chest that answers like the bridge, so advise can be played through."""

    def __init__(self, seed):
        self.rng, self.ladies, self.males, self.house, self.jobs, self.lost = random.Random(seed), [], Counter(), bees.housing(), Counter(), 0

    def rows(self):
        genes = lambda b: {g: list(a) for g, a in zip(bees.GENES, b)}
        out = [{"slot": i, "role": "princess", "count": 1, "analyzed": True, "genes": genes(b)} for i, b in enumerate(self.ladies)]
        self.shelf = list(self.males)
        return out + [{"slot": 1000 + i, "role": "drone", "count": self.males[d], "analyzed": True, "genes": genes(d)} for i, d in enumerate(self.shelf)]

    def step(self, target):
        job = bees.advise(self.rows(), target)
        self.jobs[job["do"]] += 1
        if job["do"] == "scoop":
            self.ladies.append(bees.true(job["species"])); self.males[bees.true(job["species"])] += 3
        elif job["do"] in ("grow", "pair"):
            q, d = self.ladies.pop(job["princess"]), self.shelf[job["drone"] - 1000]
            twin = any(bees.pure(p, q[0][0]) for p in self.ladies)
            if bees.pure(q) and not bees.pure(d, q[0][0]) and not twin and not job.get("risk"): self.lost += 1
            for i in job.get("throw", []): del self.males[self.shelf[i - 1000]]
            self.males[d] -= 1
            new = job.get("step", [None] * 3)
            p, more = bees.litter(q, d, self.house, self.rng, lambda s: [s.a, s.b, s.to] == new)
            self.ladies.append(p); self.males.update(more); self.males = +self.males
        return job["do"]


class AdviseTests(unittest.TestCase):
    def test_scans_first(self):
        self.assertEqual(bees.advise([{"slot": 4, "role": "drone", "count": 1, "analyzed": False}], C), {"do": "scan", "slots": [4]})

    def test_plays_to_the_end(self):
        for seed in range(6):
            for t in ("Common", "Industrious", "Ended"):
                box, uid = Box(seed), bees.find(t)
                for _ in range(1500):
                    if box.step(uid) == "done": break
                else: self.fail((t, seed, box.jobs))
                self.assertTrue(any(bees.pure(p, uid) for p in box.ladies)); self.assertEqual(box.lost, 0)


class SimulationTests(unittest.TestCase):
    def test_stardust(self):
        r = bees.study("Stardust", 6)
        self.assertTrue(100 < r["generations"] < 250, r)

    def test_platinum_with_magic_frames_is_faster(self):
        slow, fast = bees.study("Platinum", 2), bees.study("Platinum", 2, kind="magic")
        self.assertLess(fast["hours"], slow["hours"] / 2)

    def test_every_line_keeps_its_princess(self):
        yard, steps = bees.simulate("Oil", seed=5)
        for s in steps: self.assertTrue(bees.pure(yard.keeper[s.to], s.to), s)

    def test_estimate_is_near_the_simulation(self):
        steps = bees.tree(bees.find("Oil"))
        self.assertAlmostEqual(sum(n for _, n, _ in bees.estimate(steps)) / bees.study("Oil", 6)["generations"], 1, delta=.25)

    def test_speed_can_be_bred_into_a_species(self):
        fast = {a for a, v in bees.DATA["alleles"].items() if "speed" in a.lower() and v[0] >= 1.7}
        yard = bees.Yard(1)
        for u in (bees.find("Nickel"), bees.find("Stardust")): yard.scoop(u)
        nickel, star = bees.find("Nickel"), bees.find("Stardust")
        yard.breed(bees.Step(nickel, star, nickel, 0, {}), bees.goal(nickel, SPEED=fast))
        self.assertTrue(bees.pure(yard.keeper[nickel], nickel)); self.assertGreaterEqual(bees.gene(yard.keeper[nickel], "SPEED"), 1.7)


class PayTests(unittest.TestCase):
    def test_ages(self):
        self.assertFalse(bees.pays("ev")["osmium"]); self.assertTrue(bees.pays("iv")["osmium"])
        self.assertIn(bees.find("Nickel"), [r["species"] for r in bees.pays("hv")["platinum"]])

    def test_a_quick_allele_is_cheaper_than_stardust(self):
        rows = {uid: n for n, uid, _ in bees.fast()}
        self.assertLess(min(rows.values()), rows[bees.find("Stardust")])

    def test_faster_bees_give_more(self):
        u = bees.find("Platinum")
        self.assertGreater(sum(bees.output(u, allele="magicbees.speedBlinding").values()), sum(bees.output(u).values()))
        self.assertGreater(sum(bees.output(u, "industrial", 8).values()), sum(bees.output(u).values()))


if __name__ == "__main__":
    unittest.main()
