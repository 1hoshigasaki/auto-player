"""Tests for record.py and steer.py, and the simulation of 80 coils with one furnace and one assembler (plant.py)."""
import json, re, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import plant
from plant import FACTS, play, roster, steer
from record import Record

DOC = HERE.parents[2] / "docs" / "gtnh-scaling.md"
SAMPLE = FACTS["sample"]
TWO = {"melt": dict(machine="furnace", eut=100, ticks=1200, volts=128, count=1, **{"in": {"dust": 2}, "out": {"ingot": 1}}),
       "press": dict(machine="press", eut=100, ticks=120, volts=128, count=1, **{"in": {"ingot": 4}, "out": {"plate": 1}})}
SMALL = {**FACTS, "machines": {"default": FACTS["machines"]["default"]}, "bring": {"dust": {"kind": "mine", "item": "ore"}},
         "power": {"mv": FACTS["power"]["mv"]}, "meanwhile": {"work": []}}


def team(n=2, lines=TWO, order={"plate": 100}, facts=SMALL):
    r = roster.Roster()
    for i in range(n): r.join(f"w{i+1}")
    s = steer.Steer(lines, order, r, "mv", facts)
    return r, s


def look(melt=(1, ()), press=(1, ()), counts=(1, 1), runs=(0, 0), supply=10000, draw=0, **more):
    rows = {n: dict(working=w, waits=list(waits), count=c, runs=k) for n, (w, waits), c, k in zip(("melt", "press"), (melt, press), counts, runs)}
    return dict(lines=rows, power=dict(supply=supply, draw=draw), **more)


def watch(s, seen, stock, until=10, since=0):
    """The same picture for some minutes. Returns all events."""
    events = []
    for now in range(since, until + 1):
        for w in s.roster.workers.values(): w.seen = now
        events += s.step(now, seen, stock)["events"]
    return events


def finish(r, now):
    """Do everything on the board."""
    while any(r.available(t, now) for t in r.tasks.values()):
        for t in list(r.tasks.values()):
            if r.available(t, now): t.state, t.finished = "done", now


class Measuring(unittest.TestCase):
    def fed(self):
        m = Record()
        for t in range(11): m.see(t, {"a": dict(runs=3 * t, working=1 if t < 5 else 0, count=2, waits=["tin"] if t >= 5 else [])}, dict(supply=500, draw=100 + 10 * (t < 5)), dict(count=1, jobs=3))
        return m

    def test_rate_share_waits_and_queue(self):
        m = self.fed(); l = m.line("a")
        self.assertEqual((l["rate"], l["busy"], l["waits"], l["minutes"]), (3, .25, ["tin"], 10))
        self.assertEqual(m.lasts("a", 60), 20)
        self.assertIsNone(Record().lasts("a", 60))
        self.assertEqual(m.cpus(), (10, 2))
        self.assertEqual((m.supply(), m.other({"a": 10})), (500, 100))

    def test_a_change_starts_the_measurement_again(self):
        m = self.fed()
        m.see(11, {"a": dict(runs=33, working=3, count=3)})
        self.assertEqual(m.line("a")["minutes"], 0)
        m.see(12, {"a": dict(runs=36, working=3, count=3)})
        self.assertEqual((m.line("a")["busy"], m.line("a")["rate"]), (1, 3))

    def test_counter_after_a_restart_and_old_looks(self):
        m = Record(keep=5)
        for t, n in enumerate([100, 102, 1, 3]): m.see(t, {"a": dict(runs=n, working=1, count=1)})
        self.assertEqual(m.line("a")["runs"], 5)
        for t in range(4, 30): m.see(t, {"a": dict(runs=3, working=0, count=1)})
        self.assertEqual((m.line("a")["busy"], len(m.seen)), (0, 6))


class Need(unittest.TestCase):
    def test_through_the_whole_chain(self):
        left, short = steer.need(TWO, {"plate": 100}, {"plate": 10, "ingot": 60, "dust": 100}, {"melt": 5})
        self.assertEqual(left, {"press": 90, "melt": 300})
        self.assertEqual(short, {"dust": 2 * 295 - 100})
        self.assertEqual(steer.need(TWO, {"plate": 100}, {"plate": 100})[0], {"press": 0, "melt": 0})
        self.assertEqual(steer.need(TWO, {"plate": 1}, piped=["dust"])[1], {})

    def test_a_loop_ends(self):
        lines = {"a": {"in": {"y": 1}, "out": {"x": 1}}, "b": {"in": {"x": 1}, "out": {"y": 1}}}
        self.assertEqual(steer.need(lines, {"x": 3})[0], {"a": 3, "b": 3})

    def test_lines_of_the_book(self):
        book = json.loads((HERE.parent / "lines.json").read_text(encoding="utf-8"))
        have = {"electric_blast_furnace": dict(count=1, coil="Nichrome", hatches=["EV"]), "vacuum_freezer": dict(count=1, hatches=["EV"]), "mixer": dict(count=1, volts=2048)}
        lines = steer.chain(book, "tpv", have)
        self.assertEqual(steer.need(lines, {"tpv_ingot": 640})[0], {"tpv_cool": 640, "tpv_ebf": 640, "tpv_mix": 92})
        for mine, name in (("mix", "tpv_mix"), ("melt", "tpv_ebf"), ("cool", "tpv_cool")):  # The sample is no other recipe than the book.
            for k in ("in", "out", "eut", "ticks", "machine"): self.assertEqual(SAMPLE["lines"][mine][k], lines[name][k], (name, k))


class Deciding(unittest.TestCase):
    def test_the_slowest_of_the_chain_and_not_the_first_that_waits(self):
        r, s = team()
        events = watch(s, look(press=(0, ["ingot"])), {"dust": 10**4})
        self.assertEqual([(e["line"], e["what"]) for e in events], [("melt", "more machines")])
        self.assertLessEqual(s.planned()[0]["melt"]["count"], 4)

    def test_missing_input_goes_up_the_line(self):
        r, s = team(order={"plate": 100})
        s.lines["press"]["ticks"] = 12000  # The press is the slowest, but the furnace before it stands idle for want of hands.
        events = watch(s, look(melt=(0, []), press=(0, ["ingot"])), {"dust": 10**4})
        self.assertEqual([e["line"] for e in events], ["melt"])
        self.assertIn("buses", events[0]["what"])
        finish(r, 10)
        events = watch(s, look(melt=(0, []), press=(0, ["ingot"])), {"dust": 10**4}, 60, 11)
        self.assertEqual([e["event"] for e in events], ["tell the lead"])  # Tried once, said once.

    def test_missing_raw_goods_are_brought_once(self):
        r, s = team()
        events = watch(s, look(melt=(0, ["dust"]), press=(0, ["ingot"])), {"dust": 100}, 4)
        self.assertEqual(events, [dict(event="bring", good="dust", count=700)])
        self.assertEqual([(t.kind, t.count) for t in r.tasks.values()], [("mine", 700)])
        finish(r, 5)
        self.assertEqual(s.step(5, look(), {"dust": 100})["effects"], [{"bring": "dust", "count": 700}])
        r, s = team(facts={**SMALL, "bring": {}})
        self.assertEqual([e["event"] for e in watch(s, look(), {"dust": 1}, 4)], ["tell the lead"])

    def test_short_queue(self):
        r, s = team(order={"plate": 4})
        self.assertEqual(watch(s, look(), {"dust": 100}, 60), [])
        self.assertEqual(r.tasks, {})

    def test_not_judged_before_it_was_watched(self):
        r, s = team()
        self.assertEqual(watch(s, look(), {"dust": 10**4}, 9), [])

    def test_no_second_order_while_one_is_open_or_after_it(self):
        r, s = team()
        watch(s, look(), {"dust": 10**4}, 10)
        n = len(r.tasks)
        self.assertGreater(n, 0)
        self.assertEqual(watch(s, look(), {"dust": 10**4}, 90, 11), [])
        self.assertEqual(len(r.tasks), n)
        finish(r, 90)
        effects = s.step(91, look(), {"dust": 10**4})["effects"]
        self.assertEqual(s.lines["melt"]["count"], 1 + len(effects))
        self.assertEqual(s.lines["melt"]["count"], 4)  # The most in a bank of the default kind.
        watch(s, look(melt=(4, ()), counts=(4, 1)), {"dust": 10**4}, 400, 92)
        self.assertEqual(s.lines["melt"]["count"] + s.planned()[0]["melt"]["count"] - 4, 4)
        self.assertEqual({p["what"] for p in s.plans} - {"higher tier"}, set())

    def test_power_first_when_the_grid_is_full(self):
        r, s = team()
        [e] = watch(s, look(supply=230, draw=200), {"dust": 10**4})
        self.assertGreater(e["power"], 0)
        plan = s.plans[0]["units"]
        self.assertIn("supply", plan[0]["effect"])
        machine = next(u for u in plan if "add" in u["effect"])
        self.assertIn(plan[0]["ids"][-1], r.tasks[machine["ids"][-1]].after)  # Parts and building go on, only the switch waits.
        self.assertNotIn(plan[0]["ids"][-1], r.tasks[machine["ids"][0]].after)

    def test_machines_that_wait_for_power(self):
        r, s = team()
        dark = look(melt=(.2, ["power"]), press=(0, ["ingot"]), supply=100, draw=100)
        self.assertEqual([e["what"] for e in watch(s, dark, {"dust": 10**4}, 60)], ["power"])
        self.assertTrue(all("supply" in u["effect"] for u in s.plans[0]["units"]))
        finish(r, 60)
        self.assertTrue(s.step(61, dark, {"dust": 10**4})["effects"])
        self.assertEqual(watch(s, look(melt=(1, []), supply=1000, draw=200), {"dust": 10**4}, 66, 62), [])  # Not a second time for what was seen before.

    def test_crafting_cpus(self):
        r, s = team(order={"plate": 1})
        busy = dict(cpu=dict(count=1, jobs=3))
        self.assertEqual([(e["what"], e["count"]) for e in watch(s, look(**busy), {"dust": 10**4}, 60)], [("crafting CPUs", 2)])
        finish(r, 60)
        self.assertEqual(s.step(61, look(**busy), {"dust": 10**4})["effects"], [{"cpus": 1}] * 2)
        self.assertEqual(watch(s, look(cpu=dict(count=3, jobs=3)), {"dust": 10**4}, 100, 62), [])

    def test_slower_than_the_sums(self):
        r, s = team()
        for t in range(21): s.record.see(t, look(runs=(t // 2, 0))["lines"])
        self.assertAlmostEqual(s.slower("melt"), 2)

    def test_a_failure_goes_to_the_lead(self):
        r, s = team()
        watch(s, look(), {"dust": 10**4})
        r.tasks[s.plans[0]["units"][0]["ids"][0]].state = "parked"
        self.assertEqual([e["event"] for e in s.step(11, look(), {"dust": 10**4})["events"]], ["tell the lead"])
        finish(r, 12)
        watch(s, look(), {"dust": 10**4}, 60, 12)
        self.assertEqual((s.plans, s.stopped), ([], ["melt"]))
        s.resume("melt")
        self.assertTrue(watch(s, look(), {"dust": 10**4}, 90, 61))

    def test_what_nobody_began_is_left_out_at_the_end(self):
        r, s = team()
        watch(s, look(), {"dust": 10**4})
        first = r.tasks[s.plans[0]["units"][0]["ids"][0]]
        r.take(r.workers["w1"], first, 10)
        watch(s, look(), {"dust": 10**4, "plate": 99}, 20, 11)
        self.assertEqual([u["state"] for u in s.plans[0]["units"]], ["open"] + ["left out"] * (len(s.plans[0]["units"]) - 1))

    def test_measured_times_replace_the_guess(self):
        r, s = team()
        steps = SMALL["machines"]["default"]["machine"]
        self.assertEqual(s.work(steps, "machine")[0][3], 10)
        r.add("machine_batch", "machine: parts", id="x", minutes=10)
        r.assign(0)
        r.deliver("w1" if r.workers["w1"].trip else "w2", "x", 33)
        self.assertEqual(s.work(steps, "machine")[0][3], 33)

    def test_restart(self):
        r, s = team()
        watch(s, look(), {"dust": 10**4})
        new, again = roster.Roster(), json.loads(s.dump())
        new.load(r.dump())
        t = steer.Steer({}, {}, new, "", SMALL)
        t.load(json.dumps(again))
        self.assertEqual(json.loads(t.dump()), again)
        self.assertEqual(watch(t, look(), {"dust": 10**4}, 30, 11), [])


class Visits(unittest.TestCase):
    def test_the_visit_comes_when_the_bank_runs_dry(self):
        facts = {**SMALL, "machines": {"default": {**SMALL["machines"]["default"], "brim": 64}}}
        r, s = team(lines={**TWO, "melt": {**TWO["melt"], "hand": True}}, facts=facts)
        seen = look()
        seen["lines"]["melt"]["lasts"] = [90, 120]
        s.step(0, seen, {"dust": 10**4}, scaling=False)
        [t] = r.tasks.values()
        self.assertEqual((t.kind, t.ready), ("fill_bank", 85))
        seen["lines"]["melt"]["lasts"] = [60, 100]
        s.step(10, seen, {"dust": 10**4}, scaling=False)
        self.assertEqual((len(r.tasks), t.ready), (1, 65))
        finish(r, 65)
        self.assertEqual(s.step(66, seen, {"dust": 10**4})["effects"], [{"fill": "melt"}])
        s.step(67, seen, {"dust": 1})
        self.assertEqual([t.kind for t in r.tasks.values()].count("fill_bank"), 1)  # Nothing to fill it with.


class EightyCoils(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.rows, cls.game = plant.table(), play(SAMPLE, 3)

    def test_scaling_beats_waiting(self):
        for r in self.rows: self.assertGreater(r["faster"], 2.2, r)
        self.assertEqual([r["scaling"] for r in self.rows], sorted((r["scaling"] for r in self.rows), reverse=True))

    def test_nobody_idles_while_work_exists(self):
        for n in (1, 3, 5):
            d = play(SAMPLE, n)
            self.assertEqual((d["wasted"], d["idle"]), (0, 0))
            self.assertGreater(d["kinds"]["meanwhile"], 0)

    def test_the_real_bottleneck_comes_first(self):
        built = [e["line"] for e in self.game["decided"] if e["event"] == "scale"]
        self.assertEqual((built[0], [n for n in dict.fromkeys(built)][:2]), ("melt", ["melt", "cool"]))
        self.assertNotIn("coil", [e.get("line") for e in self.game["decided"]])

    def test_the_grid_is_never_overloaded(self):
        p = self.game["plant"]
        self.assertLessEqual(p.peak, p.supply)
        self.assertGreater(p.supply, SAMPLE["supply"])

    def test_goods_are_neither_made_up_nor_lost(self):
        p, start = self.game["plant"], SAMPLE["stock"]
        dust = 7 * p.runs["mix"] + start["tpv_dust"]
        self.assertEqual(p.stock["titanium_dust"] + 3 * p.runs["mix"], start["titanium_dust"])
        self.assertEqual(dust, p.stock["tpv_dust"] + p.runs["melt"])
        self.assertGreaterEqual(p.runs["melt"], 640)
        self.assertTrue(all(n >= 0 for n in p.stock.values()))

    def test_a_long_order_stays_within_the_bank_and_does_not_swing(self):
        d = play({**SAMPLE, "order": {"tpv_coil": 400}, "stock": {k: 10 * v for k, v in SAMPLE["stock"].items()}}, 5)
        self.assertEqual(d["wasted"], 0)
        self.assertTrue(d["plant"].finished())
        for n, count in d["machines"].items(): self.assertLessEqual(count, steer.number({**FACTS["machines"]["default"], **FACTS["machines"].get(SAMPLE["lines"][n]["machine"], {})}["most"]))
        self.assertGreater(d["machines"]["melt"], 8)
        same = [(e["line"], e["what"], e["count"]) for e in d["decided"] if e["event"] == "scale"]
        self.assertEqual(len(same), len(set(same)))
        self.assertLessEqual(len(same), 8)

    def test_a_small_order_builds_nothing(self):
        d = play({**SAMPLE, "order": {"tpv_coil": 4}}, 3)
        self.assertEqual((d["decided"], d["kinds"]["scale"]), ([], 0))

    def test_without_standing_work_only_real_waits_are_left(self):
        d = play(SAMPLE, 5, facts={**FACTS, "meanwhile": {"work": []}})
        self.assertEqual(d["wasted"], 0)
        self.assertGreater(d["idle"], 0)

    def test_missing_dust_does_not_stop_the_building(self):
        d = play({**SAMPLE, "stock": {**SAMPLE["stock"], "titanium_dust": 30, "tpv_dust": 0}}, 3)
        self.assertEqual([e["event"] for e in d["decided"][:2]], ["bring", "scale"])
        self.assertLess(d["decided"][1]["at"], 15)

    def test_the_document_shows_these_results(self):
        found = re.findall(r"^\| (\d) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|$", DOC.read_text(encoding="utf-8"), re.M)
        self.assertEqual([[float(x) for x in r] for r in found], [[float(x) for x in r.values()] for r in self.rows])


class Together(unittest.TestCase):
    """Several orders, lines on the same machines, goods of new machines, and the fuel keeper."""
    BANK = {"a": {**TWO["melt"], "bank": "f"}, "b": {**TWO["melt"], "bank": "f", "in": {"sand": 1}, "out": {"glass": 1}}}

    def test_two_orders_add_up_and_the_urgent_one_is_ready_first(self):
        s = team()[1]; s.want("more", {"plate": 50}, priority=5)
        self.assertEqual(s.order, {"plate": 150})
        self.assertEqual(s.ready({"plate": 100}), ["more"])
        self.assertEqual(s.ready({"plate": 150}), ["more", "order"])
        self.assertEqual((s.collect("more"), s.order), ({"plate": 50}, {"plate": 100}))

    def test_lines_on_one_bank_know_each_other(self):
        self.assertEqual(steer.mates(self.BANK, "a"), ["a", "b"])
        self.assertEqual(steer.mates(TWO, "melt"), ["melt"])

    def test_a_builder_waits_for_the_coils_and_takes_them_out(self):
        facts = {**SMALL, "machines": {**SMALL["machines"], "furnace": {**FACTS["machines"]["electric_blast_furnace"], "goods": {"machine": {"coil": 16}}}}, "bring": {**SMALL["bring"], "coil": {"kind": "machine_batch", "item": "coils"}}}
        r, s = team(facts=facts, order={"plate": 2000}); stock = {"dust": 10**6}
        watch(s, look(press=(0, ["ingot"])), stock, 30)
        parts = [o for o in s.orders.values() if o["plan"]]
        self.assertTrue(parts); need = sum(o["goods"]["coil"] for o in parts)
        self.assertEqual(need % 16, 0)
        self.assertTrue(any(t.item == "coils" for t in r.tasks.values()))
        finish(r, 31); used = 0
        for now in range(32, 60):
            got = s.step(now, look(press=(0, ["ingot"])), {**stock, "coil": need - used})
            used += sum(e["use"]["coil"] for e in got["effects"] if "use" in e)
            finish(r, now)
        self.assertGreater(used, 0); self.assertLessEqual(used, need)

    def test_the_keeper_goes_before_the_fuel_ends(self):
        r, s = team(); s.facts = {**s.facts, "keeper": FACTS["keeper"], "priority": FACTS["priority"]}; r.kinds, s.roster.ages = {}, []
        fuel = [dict(name="boiler", litres=36000, rate=10, way=5)]  # One hour.
        s.record.see(0, {}, None, None); s.keeper(0, fuel); s.keeper(1, fuel)
        [t] = r.tasks.values()
        self.assertEqual(t.item, "fuel boiler"); self.assertLess(t.ready, 60)

    def test_all_of_it_survives_a_restart(self):
        s = team()[1]; s.want("more", {"plate": 5}, priority=3); s.steps = {"x"}
        t = team()[1]; t.load(s.dump()); self.assertEqual((t.orders, t.steps), (s.orders, s.steps))


class Facts(unittest.TestCase):
    def test_every_step_is_a_kind_of_the_catalogue(self):
        kinds = json.loads((HERE.parent / "tasks.json").read_text(encoding="utf-8"))["kinds"]
        def walk(x):
            if isinstance(x, dict):
                if "kind" in x: self.assertIn(x["kind"], kinds)
                if "minutes" in x: self.assertGreater(steer.number(x["minutes"]), 0)
                for v in x.values(): walk(v)
            elif isinstance(x, list):
                for v in x: walk(v)
        walk({k: v for k, v in FACTS.items() if k != "sample"})


if __name__ == "__main__": unittest.main()
