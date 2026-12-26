import importlib.util, json, math, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gtnh_power", HERE / "power.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class WikiExamples(unittest.TestCase):
    def test_aluminium_in_the_blast_furnace(self):  # Electric_Blast_Furnace
        r = p.furnace(120, 1200, 1300, "Nichrome", ["HV"])
        self.assertEqual((r["heat"], r["eut"], r["ticks"], r["perfect"], r["eu"]), (3701, 434, 300, 1, 130200))

    def test_one_plain_overclock(self):  # Multiblock_Machines
        r = p.overclock(128, 1200, 512)
        self.assertEqual((r["eut"], r["ticks"], r["eu"]), (512, 600, 307200))

    def test_volcanus(self):  # Multiblock_Machines: 8 parallel, 220 % speed, 90 % EU, one heat overclock
        want = {14400: (14400, 200, 0), 57600: (57600, 50, 1), 230400: (230400, 25, 1)}
        for power, (eut, ticks, hot) in want.items():
            r = p.overclock(2000, 440, 2048, power / 2048, 8, recipe_heat=3000, machine_heat=5000, discount=False, speed=2.2, eut_factor=.9)
            self.assertEqual((r["eut"], r["ticks"], r["perfect"]), (eut, ticks, hot))

    def test_generator_fuel(self):  # Singleblock_Generators: EU burnt per second and steam use
        for kind, tier, eu in [("gas", "LV", 694), ("diesel", "MV", 2888), ("gas", "HV", 12141), ("gas", "EV", 68533), ("diesel", "EV", 63261), ("diesel", "IV", 328320)]:
            fuel = "benzene" if kind == "gas" else "diesel"
            self.assertAlmostEqual(p.generator(kind, tier, fuel)["litres"] * p.fuel_value(fuel, kind), eu, delta=2)
        for tier, steam in [("LV", 1540), ("MV", 6933), ("HV", 30960)]: self.assertAlmostEqual(p.generator("steam", tier, "steam")["litres"], steam, delta=1)

    def test_railcraft_table(self):  # Railcraft_Boiler
        for tanks, high, warm, burn, water, steam in [(1, False, 226, 13.4, 1.25, 200), (12, False, 2712, 144, 15, 2400), (36, False, 8135, 324, 45, 7200), (8, True, 3657, 240, 40, 6400), (36, True, 16454, 828, 180, 28800)]:
            r = p.railcraft(tanks, high)
            self.assertAlmostEqual(r["warm"], warm, delta=warm * .005)
            self.assertAlmostEqual(r["burn"], burn, delta=.6)
            self.assertAlmostEqual(r["water"], water)
            self.assertAlmostEqual(r["steam"], steam)

    def test_large_turbines(self):  # Large_Steam_Turbine, and the overflow table of the Gas Turbine quest
        self.assertEqual(p.turbine("steam", 4800, 4800, 1.75)["eut"], 4200)
        self.assertEqual(p.turbine("steam", 1600, 1600, .95)["eut"], 760)
        for tier, flow, gain in [(1, 1.5, 1.12), (2, 3, 1.8), (3, 4.5, 2.52)]:
            full = p.turbine("gas", 1000, 1000, 1, tier, "benzene")["eut"]
            self.assertAlmostEqual(p.turbine("gas", 1000 * flow, 1000, 1, tier, "benzene")["eut"] / full, gain, delta=.02)

    def test_tin_cable(self):  # Electricity
        self.assertEqual(p.cable(20, "LV", "Tin", 10)["volts"], 22)
        self.assertEqual(p.cable(20, "LV", "Tin", 31)["volts"], 1)
        self.assertFalse(p.cable(20, "LV", "Tin", 32)["ok"])
        self.assertEqual(p.cable(20, "LV", "Tin", 16, bare=True)["volts"], 0)

    def test_output_loss(self):  # Singleblock_Generators
        self.assertEqual([p.volts(t) + p.output_loss(t) for t in ("LV", "MV", "HV", "EV", "IV", "LuV")], [33, 130, 516, 2056, 8208, 32800])


class Recipes(unittest.TestCase):
    def test_hatches(self):
        self.assertEqual(p.hatch_power(["LV"]), {"volts": 32, "amps": 1, "sum": 32})
        self.assertEqual(p.hatch_power(["LV", "LV"]), {"volts": 32, "amps": 4, "sum": 64})
        self.assertFalse(p.furnace(120, 100, 1000, "Cupronickel", ["LV"])["ok"])
        self.assertTrue(p.furnace(120, 100, 1000, "Cupronickel", ["LV", "LV"])["ok"])

    def test_heat(self):
        self.assertEqual([p.furnace_heat("Cupronickel", h) for h in (["LV"], ["LV"] * 2, ["MV"] * 2, ["HV"] * 2)], [1701, 1801, 1901, 2001])
        r = p.furnace(120, 100, 1750, "Cupronickel", ["LV"])
        self.assertIn("1750", r["why"])

    def test_perfect_costs_no_extra(self):
        plain, perfect = p.overclock(30, 400, 128), p.overclock(30, 400, 128, perfect=True)
        self.assertEqual((plain["eu"], perfect["eu"]), (24000, 12000))

    def test_ulv_counts_as_lv(self): self.assertEqual(p.overclock(8, 100, 32)["overclocks"], 0)

    def test_singleblock_ignores_amps(self):
        self.assertEqual(p.overclock(30, 400, 32, 16, single=True)["overclocks"], 0)
        self.assertEqual(p.overclock(30, 400, 32, 16)["overclocks"], 2)
        self.assertEqual(p.overclock(30, 400, 512, single=True)["overclocks"], 2)
        self.assertFalse(p.overclock(120, 400, 32, 16, single=True)["ok"])

    def test_too_high_recipe(self): self.assertIn("tiers", p.overclock(480, 100, 32, 100)["why"])

    def test_tick_floor(self): self.assertEqual(p.overclock(30, 3, 8192)["ticks"], 1)

    def test_parallels(self): self.assertEqual([p.parallels(120, 512, 4, m) for m in (8, 64)], [8, 17])

    def test_bad_input(self):
        for bad in (0, -5):
            with self.assertRaises(ValueError): p.overclock(bad, 100, 32)


class Cables(unittest.TestCase):
    def test_first_furnace_starves_on_a_long_cable(self):
        self.assertEqual(p.reach(120, "LV", "Tin", hatches=2), 2)
        self.assertTrue(p.cable(120, "LV", "Tin", 2, hatches=2)["ok"])
        self.assertIn("starves", p.cable(120, "LV", "Tin", 3, hatches=2)["why"][0])
        self.assertEqual(p.reach(120, "LV", "Tin", hatches=3), 12)

    def test_loss_is_paid_at_the_source(self):
        c = p.cable(24, "LV", "Tin", 8)
        self.assertEqual((c["volts"], c["amps"], c["source"], c["lost"], c["thickness"]), (24, 1, 32, 8, 2))

    def test_wrong_tier_burns(self): self.assertIn("burns", p.cable(100, "MV", "Tin", 1)["why"][0])

    def test_unknown_loss_is_not_guessed(self):
        with self.assertRaises(ValueError): p.cable(100, "IV", "Graphene", 1)

    def test_superconductor(self): self.assertEqual(p.reach(100, "MV", "SuperconductorMV", bare=True), math.inf)


class Fuel(unittest.TestCase):
    def test_batch(self):
        r = p.furnace(120, 1200, 1300, "Nichrome", ["HV"])
        litres = p.fuel_for_batch(r, 64, "diesel", "HV", "diesel")
        self.assertAlmostEqual(litres, 130200 * 64 * 516 / 512 / .85 / 480, places=3)
        self.assertAlmostEqual(p.fuel_for_batch(r, 64, "diesel", "HV", "diesel", issues=5), litres * 2, places=3)

    def test_wrong_fuel(self):
        with self.assertRaises(ValueError): p.generator("diesel", "LV", "heavy_fuel")
        with self.assertRaises(ValueError): p.engine("extreme_combustion", "diesel")

    def test_engine_boost(self):
        plain, boost = p.engine("large_combustion", "cetane_boosted_diesel"), p.engine("large_combustion", "cetane_boosted_diesel", True)
        self.assertAlmostEqual(plain["litres"], 40.96)
        self.assertAlmostEqual(boost["litres"], 81.92)
        self.assertEqual((boost["dynamo"], boost["oxygen"]), (6144, 40))

    def test_refill(self):
        r = p.refill(10000, 2, 600, 1200, safety=600)
        self.assertEqual((r["level"], r["lasts"], r["leave_in"], r["now"], r["late"]), (4800, 5000, 2600, False, False))
        self.assertTrue(p.refill(4800, 2, 600, 1200, safety=600)["now"])
        self.assertFalse(p.refill(4800, 2, 600, 1200, safety=600)["late"])
        self.assertTrue(p.refill(3000, 2, 600, 1200, safety=600)["late"])
        self.assertTrue(p.refill(4000, 2, 600, 1200, capacity=4000, safety=600)["tank_too_small"])
        self.assertFalse(p.refill(100, 0, 600)["now"])
        self.assertEqual(p.refill(1, 1, 0)["level"], 600)


class Grid(unittest.TestCase):
    ebf = {"name": "EBF", "eut": 120, "tier": "LV", "hatches": 2}

    def test_enough_and_not_enough(self):
        self.assertTrue(p.can_run([self.ebf], [{"tier": "LV", "count": 4}])["ok"])
        r = p.can_run([self.ebf], [{"tier": "LV", "count": 3}], stored=48000)
        self.assertFalse(r["ok"])
        self.assertAlmostEqual(r["lasts"], 100)

    def test_repairs_and_cables_count(self):
        self.assertFalse(p.can_run([dict(self.ebf, issues=1)], [{"tier": "LV", "count": 4}])["ok"])
        self.assertFalse(p.can_run([dict(self.ebf, cable="Tin", blocks=10)], [{"tier": "LV", "count": 40}])["ok"])
        self.assertTrue(p.can_run([dict(self.ebf, issues=6)], [{"tier": "LV"}])["problems"])

    def test_transformer(self):
        r = p.can_run([self.ebf], [{"tier": "MV", "count": 1}])
        self.assertEqual(r["transformers"], ["MV to LV"])
        self.assertAlmostEqual(r["need"], 123.75)

    def test_no_generators(self): self.assertFalse(p.can_run([self.ebf], [])["ok"])

    def test_size(self):
        r = p.size_generators([self.ebf], "diesel", "LV", "light_fuel")
        self.assertEqual((r["count"], r["eut"]), (8, 256))
        self.assertAlmostEqual(r["litres"], 120 / 32 * 20 * 33 / .95 / 305)
        self.assertEqual(p.size_generators([self.ebf], "diesel", "LV", "light_fuel", reserve=1)["count"], 4)
        with self.assertRaises(ValueError): p.size_generators([self.ebf], "diesel", "LV", "light_fuel", reserve=.5)

    def test_boilers(self):
        steam = 4 * p.generator("steam", "LV", "steam")["litres"]
        r = p.size_boilers(steam, "hp_coal", fuel="charcoal")
        self.assertEqual(r["count"], 42)
        self.assertAlmostEqual(r["water"], 42 * 300 / 160)
        self.assertAlmostEqual(r["fuel"], 42 / 160)
        self.assertEqual(p.size_boilers(400, "solar")["count"], 20)
        self.assertEqual(p.size_boilers(19200, "large_bronze", reserve=1)["water"], 120)

    def test_railcraft_fuel(self): self.assertAlmostEqual(p.railcraft(36, fuel="charcoal")["fuel"], .2025, places=4)

    def test_targets_grow(self):
        t = [p.target(a) for a in p.DATA["ages"]]
        self.assertEqual(t[0], 1320)
        self.assertEqual(t, sorted(set(t)))

    def test_pollution(self):
        self.assertEqual(p.pollution(55)["level"], 0)  # Off in this run.
        p.DATA["pollution"]["on"] = True
        self.addCleanup(p.DATA["pollution"].update, on=False)
        self.assertAlmostEqual(p.pollution(55)["level"], 600000)
        self.assertEqual(p.pollution(55)["effects"], ["weakness, slowness, slow mining"])
        self.assertEqual(p.pollution(20)["effects"], [])


class Path(unittest.TestCase):
    AGES = [a for a in p.DATA["paths"] if a != "note"]

    def test_each_leg_alone_carries_the_average(self):
        self.assertEqual(self.AGES, list(p.DATA["ages"]))
        for a in self.AGES:
            d = p.path(a)
            self.assertEqual(len(d["legs"]), 2)
            for l in d["legs"]: self.assertGreaterEqual(l["eut"], p.average(a) - 1e-6, (a, l["option"]))
            self.assertGreaterEqual(d["eut"], p.target(a) - 1e-6)
            self.assertTrue(all(n > 0 for n in d["build"].values()))

    def test_nothing_waits_for_a_later_age(self):
        for a in self.AGES:
            for l in p.path(a)["legs"]: self.assertTrue(l["ready"], (a, l["option"]))
            f = p.path(a)["fallback"]
            self.assertTrue(p.option(f, p.average(a), a)["ready"], (a, f))
        self.assertFalse(p.option("uranium", 44160, "EV")["ready"])
        with self.assertRaises(ValueError): p.option("uranium", 14880, "HV")
        with self.assertRaises(ValueError): p.option("nitrobenzene", 44160, "EV")

    def test_solar_boiler(self):
        self.assertEqual(p.sunny(True), 1)
        self.assertTrue(.88 < p.sunny() < .95)
        self.assertTrue(.65 < p.sunny(cool=10) < .75)  # The simple one cools faster.
        d = p.solar(660)
        self.assertEqual(d["cost"]["silver"], 9 * d["count"]["solar_boiler"])
        self.assertLess(p.solar(660, always_day=True)["count"]["solar_boiler"], d["count"]["solar_boiler"])
        self.assertEqual(p.solar(660, distilled=True)["swaps_a_day"], 0)
        self.assertGreater(p.solar(2760, "MV")["swap_minutes"], 45)

    def test_wood(self):
        d = p.train(2760, "MV")
        self.assertAlmostEqual(d["litres"] / d["logs"], 87.5)  # 16 logs, 20 charcoal and 1,500 L tar, 40 % of the tar.
        self.assertGreater(d["gross"], d["eut"])
        self.assertGreater(p.train(2760, "HV")["count"]["pyrolyse_oven"], 0)
        self.assertGreater(p.train(14880, "HV")["logs"], p.train(14880, "EV")["logs"] * 1.3)  # The large turbine gives far more from one log.
        self.assertLess(p.train(122880, "IV", True)["logs"], p.train(122880, "IV")["logs"] / 2)
        self.assertEqual(p.fields(180, "tree_growth_simulator"), 1)
        self.assertEqual(p.fields(11.32, "field_mv"), 2)  # Half of an unmeasured sum.

    def test_a_steam_plant_agrees_with_the_boiler_table(self):
        d = p.wood_steam(660)
        self.assertEqual((d["count"]["railcraft_boiler"], d["count"]["steam_turbine"]), (5, 21))

    def test_oil(self):
        r = p.rig(50)
        self.assertEqual((r["full"], r["average"], r["litres"]), (125, 62.5, 5000000))
        self.assertAlmostEqual(r["hours"], 22.22, places=2)
        self.assertGreater(p.rig(50, hatch="HV")["full"], r["full"])
        with self.assertRaises(ValueError): p.rig(50, "T2", "MV")
        self.assertAlmostEqual(p.oil_power(14880, "HV")["oil"], 294, delta=1)
        self.assertNotIn("rig", p.oil_power(14880, "HV", berries=True)["count"])

    def test_canola(self):
        d = p.canola(2760, "MV")
        self.assertAlmostEqual(d["litres"] * 320 * .9 / 20 - d["own_use"], 2760, delta=2760 * .02)
        self.assertGreater(d["first_seeds"], d["count"]["field_mv"])

    def test_farms_agree_with_the_crop_sums(self):
        spec = importlib.util.spec_from_file_location("gtnh_farm", HERE / "farm.py")
        farm = importlib.util.module_from_spec(spec)
        import sys
        sys.path.insert(0, str(HERE)); self.addCleanup(sys.path.remove, str(HERE))
        spec.loader.exec_module(farm)
        dry = farm.nutrients(fertilizer=False)
        for age, n in (("MV", "field_mv"), ("HV", "field_hv")):
            s = p.DATA["wood"]["sources"][n]
            for key, v in (("logs", 31), ("first", 1)): self.assertAlmostEqual(farm.farm(v, v, age, food=dry)["logs"], s[key], delta=s[key] * .02)
            self.assertAlmostEqual(farm.sticks("oilBerry", 31, 31, age, food=dry)["hour"]["Oil Berry"] / 36, p.DATA["oil"]["berry"][age]["litres"], delta=4)

    def test_chemistry_comes_before_fuel(self):
        day = p.path("HV")["oil"]["reserve"]
        self.assertEqual(day, 70 * 86400)
        self.assertEqual(p.oil_for_fuel(day, "HV"), 0)
        self.assertEqual(p.oil_for_fuel(day + 5, "HV"), 5)

    def test_compare(self):
        for a in self.AGES:
            rows = p.compare(a)
            self.assertGreaterEqual(len(rows), 3)
            self.assertEqual([r["ready"] for r in rows], sorted((r["ready"] for r in rows), reverse=True))
            for r in rows:
                self.assertGreaterEqual(r["eut"], p.average(a) - 1e-6)
                self.assertTrue(r["stall"] and r["missing"] and r["grows"] and r["floor"] > 0)
        self.assertEqual(p.compare("LV", 100)[0]["count"]["steam_turbine"], 4)
        with self.assertRaises(ValueError): p.compare("LV", 0)

    def test_reactors_agree_with_the_nuclear_study(self):
        rods = json.loads((HERE / "nuclear.json").read_text(encoding="utf-8"))["rods"]
        for n in ("thorium", "uranium", "hd_uranium"):
            o = p.DATA["options"][n]
            self.assertAlmostEqual(o["fuel_h"], rods[n]["life_s"] / 3600, delta=.1)
            self.assertTrue(.88 < o["eut"] / (21800 * rods[n]["energy"]) < 1)  # 40 quad rods: 8,720 gross for thorium with 0.4.

    def test_water(self):
        self.assertEqual((p.tanks(216), p.tanks(216, .6)), (9, 15))
        self.assertGreater(p.path("LV", humidity=.5)["water"]["start_tanks"], p.path("LV")["water"]["start_tanks"])

    def test_alarm(self):
        self.assertEqual([p.alarm(s)["do"] for s in (.9, .8, .4, .2, .01)], ["ok", "watch", "reserve", "shed", "black_start"])
        self.assertEqual(p.alarm(1, fuel_h=1)["do"], "watch")
        self.assertEqual(p.alarm(1, supply=10, need=20)["do"], "watch")
        self.assertEqual(p.alarm(1, fuel_h=9, supply=20, need=20)["do"], "ok")
        self.assertEqual(p.alarm(.2, fuel_h=1)["do"], "shed")

    def test_store_and_switch(self):
        for a in self.AGES: self.assertGreater(p.buffer(a)["seconds"], 300)
        self.assertFalse(p.switch("LV", 1000, 30)["ok"])
        self.assertFalse(p.switch("LV", 1320, 3)["ok"])
        self.assertTrue(p.switch("LV", 1320, 24)["ok"])
        self.assertTrue(p.black_start())


class Facts(unittest.TestCase):
    def test_every_fact_has_a_link(self):
        d, links = p.DATA, p.DATA["links"]
        rows = [(s, n, v) for s in ("rules", "parts", "cables", "coils", "boilers", "generators", "engines", "turbines", "fuels", "later", "ages", "options") for n, v in d[s].items()]
        rows += [(s, i, v) for s in ("rotors", "explosions") for i, v in enumerate(d[s])] + [(s, s, d[s]) for s in ("tiers", "water", "railcraft", "pollution", "solar_panels", "perfect_overclock", "solar", "wood", "oil", "floor", "canola", "buffer", "black_start")]
        rows += [("paths", a, v) for a, v in d["paths"].items() if a != "note"]
        for section, name, v in rows:
            self.assertTrue(v.get("src"), (section, name))
            for key in v["src"]: self.assertTrue(links[key].startswith("https://"), key)

    def test_names_fit_together(self):
        d = p.DATA
        for g in d["generators"].values(): self.assertTrue(any(g["fuel"] in f["kind"] for f in d["fuels"].values()))
        for a in d["ages"].values():
            for f in a["fuels"]: self.assertIn(f, d["fuels"])
        for c in d["cables"].values(): self.assertIn(c["tier"], d["tiers"]["names"])

    def test_rotor_table(self):
        for r in p.DATA["rotors"]: self.assertAlmostEqual(p.turbine("steam", r["flow"], r["flow"], r["efficiency"])["eut"], r["eut"], delta=r["eut"] * .01 + 1)


if __name__ == "__main__": unittest.main()
