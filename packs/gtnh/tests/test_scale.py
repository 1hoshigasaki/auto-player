import importlib.util, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gtnh_scale", HERE / "scale.py")
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

JOB = dict(eut=1920, ticks=1400, heat=3000, coil="Nichrome", hatches=["EV"], count=1, left=80)


class Scale(unittest.TestCase):
    def test_a_long_queue_gets_a_bank(self):
        got = s.choose(JOB, 10**6)
        self.assertNotEqual(got["do"]["what"], "wait")
        waiting = next(o for o in s.options(JOB, 10**6) if o["what"] == "wait")
        self.assertLess(got["do"]["minutes"], waiting["minutes"] / 2)

    def test_a_short_queue_is_not_worth_a_furnace(self):
        self.assertEqual(s.choose({**JOB, "left": 2}, 10**6)["do"]["what"], "wait")

    def test_power_comes_first_when_there_is_none(self):
        got = s.choose(JOB, 0)
        self.assertEqual(got["do"]["what"], "wait")
        self.assertGreater(got["power_first"]["short"], 0)

    def test_more_furnaces_cost_no_more_power_for_each_ingot_but_overclocks_do(self):
        ways = s.options(JOB, 10**6); each = {o["what"]: o["eu_each"] for o in ways}
        self.assertEqual(each["more machines"], each["wait"]); self.assertGreater(each["stronger hatches"], each["wait"])

    def test_the_cause_comes_before_the_machine(self):
        self.assertEqual(s.cause(.3, ["rhodium"])["cause"], "input")
        self.assertEqual(s.cause(1, ["rhodium"])["cause"], "machine")
        self.assertEqual(s.cause(1, jobs=3, cpus=2)["cause"], "cpu")
        self.assertEqual(s.cause(.3, cpus=2)["cause"], "push")
        self.assertEqual(s.cause(.3)["cause"], "hands")

    def test_a_single_machine(self):
        self.assertEqual(s.choose(dict(eut=30, ticks=1200, volts=32, count=1, left=100), 200)["do"]["count"] > 1, True)

    def test_machines_help_before_the_last_one_stands(self):
        # 100 runs of a minute. The second machine joins after 10 minutes, the third after 20: 10 + 20 + 70 / 3.
        self.assertAlmostEqual(s.finish(100, 1200, 1, [10, 20]), 20 + 70 / 3)
        self.assertAlmostEqual(s.finish(5, 1200, 1, [10, 20]), 5)
        self.assertAlmostEqual(s.finish(100, 1200, 2, [10], 600), 10 + 80 / 3)  # One of two gets twice as fast.

    def test_two_hatches_run_recipes_of_the_next_tier(self):
        ways = s.options({**JOB, "eut": 7680}, 10**6)
        self.assertEqual(next(o for o in ways if o["what"] == "wait")["minutes"], float("inf"))
        pick = s.choose({**JOB, "eut": 7680, "top": {"tier": "EV", "coil": "Nichrome"}}, 10**6)["do"]
        self.assertEqual((pick["what"], pick["hatches"], pick["eut"]), ("one more hatch", ["EV", "EV"], 7296))  # 5% off for the spare heat.
        with self.assertRaises(ValueError): s.options({**JOB, "heat": 9000}, 10**6)

    def test_a_single_machine_of_a_higher_tier(self):
        job = dict(eut=30, ticks=1200, volts=32, count=1, left=100)
        up = next(o for o in s.options(job, 200) if o["what"] == "higher tier")
        self.assertEqual((up["volts"], up["eut"], up["minutes"]), (128, 120, 52.5))
        self.assertNotIn("higher tier", [o["what"] for o in s.options({**job, "top": {"tier": "LV"}}, 200)])

    def test_never_more_than_the_bank_holds(self):
        for n in (1, 3, 7, 8): self.assertLessEqual(max(o["count"] for o in s.options({**JOB, "count": n, "left": 9999}, 10**6, most=8)), 8)

    def test_power_plants_cost_time_and_hands_save_it(self):
        plant = dict(eut=2048, minutes=30)
        def eight(**more): return next(o for o in s.options({**JOB, "left": 999}, 0, plant=plant, **more) if o["count"] == 8)
        free = next(o for o in s.options({**JOB, "left": 999}, 10**6, plant=plant) if o["count"] == 8)
        self.assertLess(free["minutes"], eight(hands=3)["minutes"]); self.assertLess(eight(hands=3)["minutes"], eight()["minutes"])
        self.assertEqual(eight()["work"], 7 * 5 + 7 * 30)

    def test_a_grid_that_is_short_already(self): self.assertEqual(s.choose(JOB, -500)["do"]["what"], "wait")


if __name__ == "__main__": unittest.main()
