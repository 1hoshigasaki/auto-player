import importlib.util, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gtnh_farm", HERE / "farm.py")
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)


class Crops(unittest.TestCase):
    def test_nutrients(self):
        self.assertEqual(f.nutrients(biomes=2), 55)  # the most the wiki allows
        self.assertEqual(f.nutrients(biomes=5), 55)
        self.assertEqual(f.nutrients(humidity=.8), 41)
        self.assertEqual(f.nutrients(False, False, False), 5)

    def test_growth(self):
        self.assertEqual(f.points(1, 27, 1), 15)
        self.assertEqual(f.points(31, 55, 1), 135)
        self.assertEqual(f.points(31, 0, 16), 0)

    def test_better_seeds_and_managers_give_more(self):
        a, b, c = f.farm(), f.farm(31, 31), f.farm(31, 31, "HV")
        self.assertLess(a["logs"], b["logs"]); self.assertLess(b["logs"], c["logs"])
        self.assertEqual([f.field(t)["wide"] for t in ("LV", "MV", "HV")], [11, 15, 19])
        self.assertEqual(f.field("LV", 5)["crops"], 600)
        for bad in (lambda: f.field("LV", 6), lambda: f.bonsai(32, 1), lambda: f.bonsai(1, 0)):
            with self.assertRaises(ValueError): bad()


class Catalog(unittest.TestCase):
    def test_every_crop_is_whole(self):
        crops = f.DATA["catalog"]["crops"]
        self.assertEqual(len(crops), 179)
        for k, c in crops.items():
            self.assertTrue(1 <= c["tier"] <= 16 and c["points"] > 0 and c["drops"], k)
            self.assertTrue("seed" in c or "parents" in c, k)
            for p in c.get("parents", []) + c.get("by_pool", []): self.assertIn(p, crops)
        for members in f.DATA["pools"]["groups"].values():
            for m in members: self.assertIn(m, crops)

    def test_names(self):
        self.assertEqual(f.crop("Oil Berry")[0], f.crop("cropsnh:oilBerry")[0])
        with self.assertRaises(ValueError): f.crop("oil tree")

    def test_goals_and_ores_exist(self):
        for g in f.DATA["goals"]: f.crop(g["crop"])
        for k in f.DATA["leaves"]["ores"]: f.crop(k)
        self.assertEqual(len(f.rank()), len(f.DATA["goals"]))


class Yield(unittest.TestCase):
    def test_oil_berry_on_sticks(self):  # by hand: 37 * 155 // 100 = 57 points, 22 cycles, 224 plants
        one = f.grown("oilBerry", 31, 31, 27)
        self.assertEqual(one["cycles"], 22)
        self.assertAlmostEqual(one["drops"]["Oil Berry"], 2.32 * .95 ** 8 * 1.03 ** 31)
        self.assertAlmostEqual(f.rate("oilBerry", 31, 31, "MV", "sticks")["hour"]["Oil Berry"] / 720, 16.8, 1)

    def test_same_as_the_bonsai_sums(self):
        self.assertAlmostEqual(f.rate("bonsaiOak", 31, 31, "HV", "sticks")["hour"]["Oak Log"] / 3600, f.farm(31, 31, "HV")["logs"])

    def test_industrial_farm(self):
        a, b = f.rate("oilBerry", 31, 31), f.rate("oilBerry", 31, 31, "HV")
        self.assertEqual((a["seeds"], a["blocks"], a["eut"], a["upgrades"]), (225, 60, 180, {"fertilizer": 1}))
        self.assertAlmostEqual(a["hour"]["Oil Berry"] / 720, 43.8, 1)
        self.assertGreater(b["hour"]["Oil Berry"], 3 * a["hour"]["Oil Berry"])
        for bad in (lambda: f.rate("oilBerry", tier="LV"), lambda: f.rate("titania", tier="HV"), lambda: f.rate("titania", tier="HV", how="sticks"), lambda: f.industrial("oilBerry", upgrades={"growth": 2}), lambda: f.rate("oilBerry", how="greenhouse")):
            with self.assertRaises(ValueError): bad()

    def test_a_fitting_biome_helps(self):
        for how in ("farm", "sticks"): self.assertGreater(f.rate("oilBerry", 31, 31, "MV", how, place=1)["hour"]["Oil Berry"], f.rate("oilBerry", 31, 31, "MV", how)["hour"]["Oil Berry"])


class Fuel(unittest.TestCase):
    def test_a_litre_of_oil(self):
        self.assertAlmostEqual(f.oil_value("HV")["eu"], 892)
        self.assertAlmostEqual(f.oil_value("MV")["eu"], 305)
        self.assertLess(f.oil_value("HV")["own"], 50)
        self.assertAlmostEqual(f.log_value()["litres"]["benzene"], 87.5)
        with self.assertRaises(ValueError): f.log_value("MV")

    def test_farms_pay(self):
        for c in ("oilBerry", "canola"):
            self.assertGreater(f.worth(c, tier="MV")["net_eut"], 0)
            self.assertGreater(f.worth(c, 31, 31, "MV")["net_eut"], 5500)  # the whole MV target
        self.assertGreater(f.worth("canola", 31, 31, "MV")["net_eut"], f.worth("oilBerry", 31, 31, "MV")["net_eut"])  # no tower yet
        self.assertLess(f.worth("canola", 31, 31, "HV")["net_eut"], f.worth("oilBerry", 31, 31, "HV")["net_eut"])

    def test_metal_crops(self):
        w = f.worth("tine", 31, 31, "MV")
        self.assertAlmostEqual(w["ore_hour"], w["hour"]["Tine Twig"]); self.assertAlmostEqual(w["acid_hour"], w["ore_hour"] * 96)

    def test_rig_as_on_the_wiki(self):  # table of the Fluid Drilling Rig: 100 L/op gives 12.5 L/t, 20 million L
        r = f.rig(100)
        self.assertEqual((r["start"], r["mean"], r["total"], r["eut"]), (12.5, 6.25, 20_000_000, 112))
        self.assertEqual(f.rig(100, "HV")["start"], 37.5)
        with self.assertRaises(ValueError): f.rig(100, "MV", "T2")
        self.assertGreater(f.rate("oilBerry", 31, 31)["hour"]["Oil Berry"] * 100 / 72000, 3 * r["start"])


class Breeding(unittest.TestCase):
    def test_every_crop_can_be_reached_in_order(self):
        for k in f.DATA["catalog"]["crops"]:
            way = f.breed(k); there = set(way["start"])
            for s in way["steps"]:
                self.assertTrue(set(s["parents"]) <= there, (k, s["crop"])); there.add(s["crop"])
            self.assertIn(k, there)

    def test_oil_berry(self):
        steps = f.breed("oilBerry")["steps"]
        self.assertEqual(len(steps), 8)
        self.assertEqual((steps[-1]["crop"], steps[-1]["where"]), ("oilBerry", "breeder MV"))
        self.assertEqual(len(f.breed("oilBerry", have=("withereed", "soulSandLily"))["steps"]), 1)

    def test_odds(self):
        self.assertEqual(f.odds(["vine", "pumpkin"], "stoneLily"), 1)
        self.assertEqual(f.odds(["stoneLily", "sandLily"], "basaltLily"), 1 / 16)
        self.assertEqual(f.odds(["soulSandLily", "withereed"], "oilBerry"), 0)
        self.assertAlmostEqual(f.wait(["stoneLily", "sandLily"], "basaltLily"), 20.5, 1)
        with self.assertRaises(ValueError): f.wait(["soulSandLily", "withereed"], "oilBerry")

    def test_plan_breeds_nothing_twice(self):
        steps = [s["crop"] for s in f.plan()["steps"]]
        self.assertEqual(len(steps), len(set(steps)))

    def test_breeder_tank(self):
        self.assertFalse(f.breeder_cost("oilBerry", 31, 31, 31)["fits"]); self.assertTrue(f.breeder_cost("oilBerry", 31, 31, 31, "HV")["fits"])
        top = f.breeder_cost("oilBerry")["highest"]
        self.assertTrue(f.breeder_cost("oilBerry", top, top, top)["fits"])


class Wood(unittest.TestCase):
    def test_quest_example(self):  # "Two Big Ovens": 19 coke ovens hold two low pressure boilers
        out = f.wood_power(288, reserve=1)
        self.assertEqual((out["turbines"], out["boilers"], out["liquid_boilers"]), (9, 2, 1))
        self.assertLessEqual(out["ovens"], 19)

    def test_first_seeds_are_enough_for_lv(self):
        self.assertEqual(f.wood_power(288)["farms"], 1)

    def test_fuel_covers_boilers(self):
        for oven in f.DATA["oven"]:
            for high in (False, True):
                out = f.wood_power(1000, oven=oven, high=high)
                got = f.fuel_from(out["logs"], oven)
                need = out["steam"] / f.power.railcraft(36, high)["steam"] * f.power.railcraft(36, high)["burn"]
                self.assertGreaterEqual(got["solid"] + got["liquid"], need)
                self.assertGreaterEqual(out["farms"] * out["farm"]["logs"], out["logs"] - 1e-9)
                self.assertGreaterEqual(out["boilers"] * f.power.railcraft(36, high)["steam"], out["steam"])

    def test_one_boiler_warns_about_creosote(self):
        self.assertIn("creosote", " ".join(f.wood_power(32)["notes"]))


class Steel(unittest.TestCase):
    def test_eight_furnaces(self):
        out = f.bank(furnaces=8, every=4)
        self.assertEqual((out["firebricks"], out["iron_plates"], out["pollution"]), (180, 224, 1600))
        self.assertAlmostEqual(out["steel_per_hour"], 120)
        self.assertEqual(out["idle"], 0)

    def test_loads_fit(self):
        for name, r in f.DATA["bank"]["recipes"].items():
            full = f.load(name)
            self.assertGreater(full["runs"], 0)
            self.assertLessEqual(sum(-(-n // 64) for n in full["put"].values()), 3)

    def test_grows_with_the_order(self):
        self.assertEqual(f.bank(500)["furnaces"], 8)
        self.assertEqual(f.bank(5000)["furnaces"], 16)
        self.assertEqual(f.bank(steel=10000)["furnaces"], 32)

    def test_long_absence_is_told(self):
        self.assertGreater(f.bank(100, every=24)["idle"], 0)

    def test_uses_the_fuel_there_is(self):
        self.assertEqual(f.bank(100, fuels=("charcoal",))["recipe"], "blocks_charcoal")
        with self.assertRaises(ValueError): f.bank(100, fuels=("lava",))


if __name__ == "__main__": unittest.main()
