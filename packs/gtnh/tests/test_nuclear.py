import importlib.util, random, unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gtnh_nuclear", HERE / "nuclear.py")
n = importlib.util.module_from_spec(spec)
spec.loader.exec_module(n)


def flow(fuel, hull=0): return n.flow(n.slots(n.layout_for(fuel)), fuel, hull)


class Wiki(unittest.TestCase):  # Vacuum_Reactor
    def test_power(self):
        for fuel, eut in [("thorium", 8720), ("uranium", 43600), ("excited_uranium", 1046400), ("core", 3200000)]: self.assertAlmostEqual(flow(fuel)["eut"], eut, delta=1, msg=fuel)

    def test_mox_close_to_the_explosion(self): self.assertAlmostEqual(flow("mox", 9900)["eut"], 108346, delta=1)

    def test_coolant_life(self):  # Mean life of a 360k cell.
        for fuel, mean in [("thorium", 1770), ("uranium", 442)]: self.assertAlmostEqual(n.cell_life(fuel)["mean"], mean, delta=1)
        self.assertAlmostEqual(n.cell_life("excited_uranium", "space_1080k")["mean"], 83, delta=1)

    def test_nothing_goes_into_the_hull(self):
        for fuel in n.DATA["rods"]: self.assertEqual(flow(fuel)["leak"], 0, fuel)


class Grid(unittest.TestCase):
    def test_layouts(self):
        self.assertEqual(Counter(n.slots("vacuum40")), {"F": 40, "C": 14})
        self.assertEqual(Counter(n.slots("core25")), {"F": 25, "C": 16, "R": 9, "P": 4})
        with self.assertRaises(ValueError): n.slots(["FFF"])
        with self.assertRaises(KeyError): n.layout_for("coal")

    def test_two_rods(self):  # Two single-cell-like quads side by side without coolant: all heat hits the hull.
        grid = "FF" + "." * 52; f = n.flow(grid, "uranium")
        self.assertEqual(f["eut"], 2 * 4 * 4 * 2 * 25)
        self.assertEqual(f["leak"], f["made"]); self.assertEqual(f["leak"], 2 * 4 * 40)

    def test_an_empty_slot_leaks(self):
        grid = list(n.slots("vacuum40")); worst = max(flow("uranium")["heat"].items(), key=lambda x: x[1])[0]; grid[worst] = "."
        self.assertGreater(n.flow("".join(grid), "uranium")["leak"], 0)


class Swap(unittest.TestCase):
    def test_ae2_is_fast_enough(self):
        for fuel, rod in n.DATA["rods"].items():
            if rod["bot"]: self.assertEqual(n.swap_way(fuel)["way"], "ae2", fuel)
        for fuel in ("core", "excited_uranium"): self.assertEqual(n.swap_way(fuel)["way"], "sfm")

    def test_runs_cold_for_hours(self):
        r = n.Plant("uranium").go(2 * 3600)
        self.assertEqual((r["peak"], r["lost"], r["exploded"], r["in_place"]), (0, 0, None, True))
        self.assertGreater(r["uptime"], .9); self.assertGreater(r["swapped"], 100); self.assertLess(r["freezer"], .7)

    def test_random_waits_never_mix_the_slots(self):
        life = n.DATA["rods"]["uranium"]["life_s"]; n.DATA["rods"]["uranium"]["life_s"] = 300
        try:
            for seed in range(8):
                r = n.Plant("uranium", dice=random.Random(seed)).go(1500)
                self.assertEqual((r["peak"], r["in_place"]), (0, True), seed); self.assertGreaterEqual(r["rods_out"], 80, seed); self.assertGreater(r["uptime"], .6)
        finally: n.DATA["rods"]["uranium"]["life_s"] = life

    def test_no_rods_left(self):
        life = n.DATA["rods"]["uranium"]["life_s"]; n.DATA["rods"]["uranium"]["life_s"] = 300
        try:
            r = n.Plant("uranium", rods=10).go(1000); self.assertFalse(r["running"]); self.assertEqual((r["peak"], r["in_place"]), (0, True))
        finally: n.DATA["rods"]["uranium"]["life_s"] = life


class Faults(unittest.TestCase):
    def test_each_fault_ends_in_a_cold_stop(self):
        for fault in ("freezer", "power", "import_stuck", "export_stuck", "stock"):
            for at in (100, 203, 410):
                r = n.Plant("uranium", faults={fault: at}).go(1800)
                self.assertFalse(r["running"], fault); self.assertEqual((r["peak"], r["lost"], r["exploded"]), (0, 0, None), fault)

    def test_unload_changes_nothing(self):
        p = n.Plant("uranium", faults={"unload": 50}); p.go(50); before = [list(s) for s in p.slot]; p.go(600); self.assertEqual(before, p.slot)

    def test_stuck_sensor_needs_the_monitor(self):
        for fuel in ("uranium", "hd_uranium", "thorium"):
            r = n.Plant(fuel, faults={"sensor_stuck": 10}).go(2 * 3600)
            self.assertIsNone(r["exploded"], fuel); self.assertTrue(r["alarm"]); self.assertFalse(r["running"]); self.assertLess(r["peak"], n.DATA["reactor"]["levels"]["hurts within 3 blocks"])
        self.assertIsNotNone(n.Plant("uranium", faults={"sensor_stuck": 10}, monitor=False).go(1800)["exploded"])


class Rules(unittest.TestCase):
    good = {"fuel": "uranium", "heat": 0, "coolant": 14, "rods": 40, "worst_cell": .3, "cold_spare": 28, "freezer_issues": 0, "freezer_power": True, "ae2": True, "chunks": True, "tps": 20, "store": .5, "layout_ok": True, "alarm": False, "restarted_s": 600}

    def test_good(self): self.assertEqual(n.may_run(self.good), {"ok": True, "stop": [], "soon": []})

    def test_each_bad_value_stops(self):
        for key, value in dict(heat=500, coolant=13, rods=39, worst_cell=.8, freezer_issues=3, freezer_power=False, ae2=False, chunks=False, tps=5, store=.96, layout_ok=False, alarm=True, restarted_s=5, fuel="mox").items():
            self.assertFalse(n.may_run({**self.good, key: value})["ok"], key)

    def test_unknown_is_bad(self):
        for key in self.good:
            if key in ("fuel", "cold_spare"): continue
            self.assertFalse(n.may_run({k: v for k, v in self.good.items() if k != key})["ok"], key)

    def test_warnings(self): self.assertEqual(len(n.may_run({**self.good, "heat": 20, "cold_spare": 3, "freezer_issues": 1})["soon"]), 3)


class Fuel(unittest.TestCase):
    def test_net_power(self):
        for fuel in ("thorium", "uranium", "hd_uranium", "naquadah"):
            p = n.power(fuel); self.assertLess(p["net"], p["gross"]); self.assertGreater(p["net"], .85 * p["gross"])
        self.assertIsNone(n.power("mox")["net"])

    def test_a_day_of_uranium(self):
        d, run = n.per_day("uranium"), n.power("uranium")["uptime"]; quads = 40 * 86400 / 20000 * run
        self.assertAlmostEqual(d["quads"], quads); self.assertAlmostEqual(d["net"]["uranium"], quads * (8 + 4 / 3), delta=.1)
        self.assertGreater(n.per_day("uranium", fluorine=False)["net"]["uranium"], 2 * d["net"]["uranium"])

    def test_cost(self): self.assertEqual({k: v for k, v in n.cost().items() if k in ("lead", "titanium", "advanced alloy", "advanced machine casing")}, {"lead": 342, "titanium": 180, "advanced alloy": 18, "advanced machine casing": 9})

    def test_veins(self):
        self.assertEqual({v["dimension"] for v in n.veins("uranium")}, {"mars", "phobos", "deimos"}); self.assertIn("nether", {v["dimension"] for v in n.veins("thorium", "ev")})
        self.assertGreater(n.ore_plan("thorium", 9)["thorium"]["veins"], 4 * n.ore_plan("hd_uranium", 1)["uranium"]["veins"])

    def test_forecast(self):
        use = n.per_day("uranium")["net"]["uranium"]
        f = n.forecast("uranium", 1, {"uranium": 10 * use}); self.assertAlmostEqual(f["days"], 10, delta=.3); self.assertEqual(f["do"], [])
        f = n.forecast("uranium", 1, {"uranium": 2 * use}); self.assertEqual((f["do"][0]["do"], f["do"][0]["urgent"], f["level"]), ("add plant", True, "stop new reactors"))
        site = {"vein": "uranium", "dimension": "deimos", "metal": "uranium", "left": 8 * use, "per_day": 2 * use}
        f = n.forecast("uranium", 1, {"uranium": 2 * use}, [site]); self.assertAlmostEqual(f["days"], 10, delta=.3); self.assertEqual(f["do"], [])
        f = n.forecast("uranium", 1, {"uranium": 9 * use}, [{**site, "left": use}]); self.assertEqual(f["do"][0]["do"], "move plant"); self.assertEqual(f["do"][0]["to"]["vein"], "uranium")


class Facts(unittest.TestCase):
    def test_links(self):
        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k == "src": self.assertTrue(set(v) <= set(n.DATA["links"]), v)
                    else: walk(v)
            elif isinstance(x, list): [walk(v) for v in x]
        walk(n.DATA)

    def test_sensor_matches_the_layout(self):
        text = {e["id"]: e["signal"] for e in n.DATA["control"]["sensor"]["emitters"]}
        self.assertEqual((text["coolant"], text["rods"]), ("stored >= 14", "stored >= 40"))


if __name__ == "__main__": unittest.main()
