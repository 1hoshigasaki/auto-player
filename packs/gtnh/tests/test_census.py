"""The survey of run.py: a census of the mod in the words of Bridge. The clients here are made up, the form is that of core/Tally.java."""
import sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rehearsal import run

EBF = "MTEElectricBlastFurnace"


def multi(kind, x, **more): return {**dict(id="gregtech:gt.blockmachines:1000", kind=kind, at=[x, 64, 0], formed=True, on=True, busy=True, runs=0, makes=[]), **more}
def chunk(x, z=0, **more): return dict(at=[x, z], **more)
def net(stock, nodes=50, stores=((12, -2),), id="n", **more): return dict(id=id, nodes=nodes, powered=True, stores=[list(c) for c in stores], stock=stock, slots=[10, 63], **more)


class World:
    """A world by chunks. shown: None, or the chunks that are loaded."""
    def __init__(self): self.rows, self.shown, self.failed = {}, None, []
    def put(self, x, z=0, **more): self.rows[x, z] = chunk(x, z, **more)
    def census(self, range_, at):
        x, z, n = at[0] // 16, at[2] // 16, range_ // 16
        square = [(x + a, z + b) for a in range(-n, n + 1) for b in range(-n, n + 1)]
        dark = [c for c in square if self.shown is not None and c not in self.shown]
        return dict(dark=[list(c) for c in dark], chunks=[self.rows[c] for c in square if c in self.rows and c not in dark], failed=self.failed)
    def around(self, *middles): self.shown = {(m + a, b) for m in middles for a in range(-8, 9) for b in range(-8, 9)}  # View distance 8.


class Fake:
    def __init__(self, world, pos=(0, 64, 0), dim="0", features=("census",)): self.world, self.s, self.bad, self.asked = world, dict(status="ready", pos=list(pos), dimension=dim, features=list(features)), None, []
    def state(self): return self.s
    def census(self, range, at):
        self.asked.append(at)
        if self.bad: raise self.bad
        return self.world.census(range, at)


class Census(unittest.TestCase):
    def setUp(self):
        self.w, self.c = World(), run.Clients({})
        self.a = Fake(self.w)
        self.c.clients, self.c.home, self.t = {"a": self.a}, [10, 5], 1e6
        clock = mock.patch.object(run.time, "time", lambda: self.t); clock.start(); self.addCleanup(clock.stop)

    def look(self, later=60):
        self.t += later
        return self.c.look()

    def test_without_a_home_nothing_is_counted(self):
        self.c.home = None
        w = self.look()
        self.assertEqual((self.a.asked, set(w)), ([], {"bots", "deaths"}))

    def test_a_round_once_a_minute_covers_the_plan(self):
        self.look(); n = len(self.a.asked)
        self.look(20); self.look(20); self.assertEqual(len(self.a.asked), n)
        self.look(20); self.assertEqual(len(self.a.asked), 2 * n)
        self.assertEqual(n, 3)
        self.assertTrue(self.c.places["all"] <= set(self.c.chunks))
        self.assertTrue({(x, z) for x in range(-4, 5) for z in range(-4, 5)} <= set(self.c.chunks))

    def test_home_moves_the_plan(self):
        self.c.home = [-1000, 2000]; self.w.put(-63 + 50, 125, blocks={"m:1": 2})
        self.assertEqual(self.look()["blocks"], {"m:1": 2})

    def test_the_nearest_bot_counts_and_another_one_steps_in(self):
        self.c.clients["b"] = b = Fake(self.w, (800, 64, 0)); self.look()
        self.assertEqual((len(self.a.asked), len(b.asked)), (1, 2))
        b.bad = ValueError("No census within 15 seconds")
        self.assertIn("blocks", self.look())
        self.assertEqual((len(self.a.asked), len(b.asked)), (4, 3))

    def test_an_old_bridge_and_another_dimension_are_not_asked(self):
        self.c.clients = {"old": Fake(self.w, features=()), "moon": Fake(self.w, dim="28")}
        self.assertNotIn("blocks", self.look())
        self.assertEqual([c.asked for c in self.c.clients.values()], [[], []])

    def test_parts_overlap_and_nothing_counts_twice(self):
        for x in range(-4, 52): self.w.put(x, blocks={"m:1": 1}, power=dict(plants=1, full=32, made=1, drawn=2))
        w = self.look(); w = self.look()
        self.assertEqual((w["blocks"], w["power"], w["gauges"]["power made"]), ({"m:1": 56}, dict(supply=56 * 32, draw=112), 56 * 32))

    def test_one_walk_opens_all_fields_for_good(self):
        self.w.put(0, blocks={"m:1": 1}, stock={"Coal": 5}); self.w.put(40, blocks={"m:1": 2})
        self.w.around(0)
        w = self.look()
        self.assertFalse({"blocks", "stock", "power"} & set(w))  # The storage and most of the base were never seen.
        self.assertEqual(w["machines"], {})
        for x, _ in w["unseen"]: self.w.around(x // 16); w = self.look()
        self.assertEqual((w["unseen"], w["blocks"]), ([], {"m:1": 3}))
        self.w.around(24)
        for _ in range(30): w = self.look()  # Half an hour in the middle: what is not loaded stands still.
        self.assertEqual((w["unseen"], w["blocks"], w["stock"]), ([], {"m:1": 3}, {"coal": 5}))
        self.a.bad = OSError()
        for _ in range(9): w = self.look()
        self.assertIn("blocks", w)
        for _ in range(3): w = self.look()
        self.assertFalse({"blocks", "stock"} & set(w))
        self.a.bad = None
        w = self.look()  # Nobody looked for too long. The middle is seen again, the ends could have changed.
        self.assertNotIn("blocks", w)
        self.assertTrue(w["unseen"])

    def test_the_middle_alone_says_what_it_can(self):
        """Somebody stays at the storage from the start. Nothing else was ever loaded."""
        self.w.put(12, -2, network=net({"Coal": 5}), seeds=["cropsnh:wheat"], reactors=[dict(at=[1, 2, 3], heat=600, most=10000, on=True)])
        self.w.around(8)
        w = self.look()
        self.assertEqual((w["stock"], w["storage"], w["seeds"], w["gauges"]), ({"coal": 5}, (10, 63), ["wheat"], {"reactor alarm": 1}))
        self.assertFalse({"blocks", "power"} & set(w))
        self.w.put(12, -2, stock={"Coal": 5})  # Chests alone could also stand at home, and nobody has been there.
        self.assertNotIn("stock", self.look())

    def test_a_machine_needs_only_its_own_halls(self):
        self.w.put(26, 2, machines=[multi("MTEVacuumFreezer", 420, hatches=[512]), multi(EBF, 424, hatches=[512])]); self.w.put(0, machines=[multi("MTEDistillationTower", 1, hatches=[128])])
        self.w.around(0); self.look()
        self.w.around(10); self.look()
        self.w.around(20); self.look()
        self.w.around(30); w = self.look()
        self.assertEqual(set(w["machines"]), {"vacuum_freezer", "electric_blast_furnace", "distillation_tower"})
        self.c.chunks[18, -1] = (0, True, {})  # Chemistry has blast furnaces and freezers too.
        self.w.around(0); self.assertEqual(self.look()["machines"], {})

    def test_an_old_look_outside_the_plan_counts_as_not_known(self):
        self.w.put(3, 8, blocks={"m:1": 1}); self.assertEqual(self.look()["blocks"], {"m:1": 1})
        self.c.chunks[3, 8] = (0, True, self.c.chunks[3, 8][2]); self.w.shown = {c for c in self.c.chunks if c != (3, 8)}
        self.assertNotIn("blocks", self.look())

    def test_a_loaded_backup_forgets_all(self):
        self.a.s["gameTime"] = 90000; self.look()
        self.w.around(0); self.assertIn("blocks", self.look())
        self.a.s["gameTime"] = 20000; self.assertNotIn("blocks", self.look())

    def test_machines(self):
        single = lambda v: dict(id="x", kind="basicmachine.electrolyzer", at=[1, 1, 1], busy=False, volts=v, makes=[])
        self.w.put(1, machines=[multi(EBF, 1, hatches=[512, 512], coil=3601), multi(EBF, 3, hatches=[512, 512], coil=3601, formed=False), single(32), single(128)])
        self.w.put(30, machines=[multi(EBF, 2, hatches=[128, 128], coil=1801), single(128), multi("MTESomething", 9)])
        self.assertEqual(self.look()["machines"], {"electric_blast_furnace": dict(count=2, hatches=["MV", "MV"], coil="Cupronickel"), "electrolyzer": dict(count=3, volts=128)})

    def test_all_machines_are_in_lines_json(self):
        book = run.json.loads((run.HERE / "lines.json").read_text(encoding="utf-8"))
        self.assertEqual(set(run.Clients.KIND.values()), {*book["machines"], *book["later"]["machines"]})

    def test_all_places_are_in_the_plan(self):
        for k, v in self.c.places.items(): self.assertTrue(v, k)
        keys = set(run.json.loads((run.HERE / "base.json").read_text(encoding="utf-8"))["machines"])
        self.assertEqual({k for v in run.Clients.PLAN.values() for k in v} - keys, set())

    def test_runs_go_to_the_line_that_the_machine_works_on(self):
        name, r = next((n, r) for n, r in self.c.recipes.items() if r["machine"] == "electric_blast_furnace" and self.c.recipe(r["machine"], r["out"]) == n)
        out = [g.replace("_", " ").title() for g in r["out"]]
        self.w.put(1, machines=[multi(EBF, 1, runs=100, makes=out)]); self.w.put(30, machines=[multi(EBF, 2, runs=50, busy=False)])
        self.look()
        self.w.put(1, machines=[multi(EBF, 1, runs=103, busy=False, low=True)]); self.w.put(30, machines=[multi(EBF, 2, runs=60, busy=False)])
        want = {name: dict(runs=3, working=0, count=2, waits=["power"])}
        self.assertEqual(self.look()["lines"], want)
        self.assertEqual(self.look()["lines"], want)
        self.w.around(0); w = self.look()  # One of the two is not loaded. It stands, but it does not work.
        self.assertEqual((w["lines"], w["machines"]["electric_blast_furnace"]["count"]), ({}, 2))
        self.assertIsNone(self.c.recipe("electric_blast_furnace", ["Nobody Makes This"]))

    def test_chests_in_the_storage_and_at_home(self):
        self.w.put(0, stock={"Steel Ingot": 5, "HSS-S Ingot": 2}, slots=[4, 54]); self.w.put(12, -2, stock={"Steel Ingot": 1, "Polyethylene Sheet": 3}, slots=[1, 27]); self.w.put(40, stock={"Steel Ingot": 900}, slots=[1, 27])
        w = self.look()
        self.assertEqual((w["stock"], w["storage"]), (dict(steel_ingot=6, hss_s_ingot=2, hsss_ingot=2, polyethylene_sheet=3, polyethylene_plate=3), (5, 81)))

    def test_the_network_counts_once_and_alone(self):
        self.w.put(0, stock={"Coal": 5}, network=net({"Coal": 1}, nodes=4, id="small")); self.w.put(12, -2, network=net({"Coal": 7})); self.w.put(40, network=net({"Coal": 7}))
        self.assertEqual(self.look()["stock"], {"coal": 7})
        self.w.put(12, -2, network=dict(id="n", nodes=60, powered=False, stores=[[12, -2]]))
        self.assertNotIn("stock", self.look())

    def test_a_network_with_drives_in_the_dark_is_not_low(self):
        both = [(12, -2), (13, -2)]
        self.w.put(12, -2, network=net({"Coal": 9}, stores=both)); self.assertEqual(self.look()["stock"], {"coal": 9})
        self.w.shown = {(x, z) for x in range(-20, 13) for z in range(-20, 20)}
        self.w.put(12, -2, network=net({"Coal": 4}, nodes=70, stores=both[:1]))
        for _ in range(20): w = self.look()
        self.assertEqual(w["stock"], {"coal": 9})
        self.w.shown = None
        self.assertEqual(self.look()["stock"], {"coal": 4})

    def test_a_network_that_cannot_be_read(self):
        self.w.put(0, stock={"Coal": 5}); self.w.failed = ["AE2 network"]
        self.assertNotIn("stock", self.look())
        self.w.failed = []; self.assertEqual(self.look()["stock"], {"coal": 5})

    def test_power_and_reactor(self):
        reactor = lambda heat: [dict(at=[1, 2, 3], heat=heat, most=10000, on=True)]
        self.w.put(30, -1, power=dict(plants=2, full=128, made=60, drawn=0), stored=[7, 9], reactors=reactor(499)); self.w.put(2, power=dict(plants=0, full=0, made=0, drawn=40))
        w = self.look()
        self.assertEqual((w["power"], w["gauges"]), (dict(supply=128, draw=40), {"power made": 128, "power stored": 7, "reactor alarm": 0}))
        self.w.put(30, -1, reactors=reactor(500))
        w = self.look()
        self.assertEqual((w["gauges"], "power" in w), ({"reactor alarm": 1}, False))  # Without a generator there may be a kind of power that nobody sees.

    def test_fuel_counts_from_the_last_filling_and_while_loaded(self):
        def fuel(n, later=60):
            self.w.put(30, -1, machines=[dict(id="g", kind="generator", at=[1, 1, 1], burns="Benzene")], tanks={"Benzene": [100, 1000]}); self.w.put(16, -1, tanks={"Benzene": [n, 99000], "Water": [5, 10]})
            return self.look(later)["fuel"]
        self.assertEqual(fuel(50000), [])
        self.assertEqual(fuel(49700, 300), [])
        self.assertEqual(fuel(49400, 300), [dict(name="Benzene", litres=49500, rate=1, capacity=100000)])
        self.assertEqual(fuel(90000), [])
        for n in range(11): got = fuel(89940 - 60 * n)
        self.assertEqual(got[0]["rate"], 1)
        self.w.around(30); self.assertEqual(fuel(80000), [])

    def test_a_rig_that_is_done(self):
        self.w.put(1, machines=[multi("MTEOreDrillingPlant1", 5, empty=True), multi("MTEOreDrillingPlant1", 6)])
        self.assertEqual(self.look()["rigs"], [dict(name="rig at 5 64 0", left=0, rate=1, at=[5, 64, 0])])


if __name__ == "__main__": unittest.main()
