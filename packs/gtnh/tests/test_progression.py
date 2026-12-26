import contextlib, copy, importlib.util, io, json, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gtnh_progression", HERE.parent / "progression.py")
pro = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pro)


def task(name, *needs, gate=False, kind="processing", **more):
    return {"id": name, "title": name, "kind": kind, "who": "worker", "needs": list(needs), "items": [], "gate": gate, "why": "test", "quests": [], "links": ["x"], "parallel": [], "verified": True, **more}


def small():
    """Long chain a b c, short one d, optional o, and a second age behind the gate c."""
    return {"ages": {"one": [task("d"), task("a", hands=3), task("b", "a"), task("c", "b", gate=True), task("o", kind="optional")], "two": [task("e", gate=True), task("f", "e")]}}


def ids(tasks):
    return [m["id"] for m in tasks]


class CheckTest(unittest.TestCase):
    def bad(self, change, word):
        data = small()
        self.assertEqual(pro.problems(data), [])
        change(data["ages"])
        found = pro.problems(data)
        self.assertTrue(any(word in x for x in found), found)

    def test_cycle_and_the_gate_behind_it(self):
        self.bad(lambda a: a["one"][1]["needs"].append("b"), "gate can never start")

    def test_unknown_need(self):
        self.bad(lambda a: a["one"][1]["needs"].append("nope"), "unknown id nope")

    def test_double_id(self):
        self.bad(lambda a: a["two"].append(task("a")), "used twice")

    def test_need_from_a_later_age(self):
        self.bad(lambda a: a["one"][0]["needs"].append("e"), "later age")

    def test_optional_can_not_hold_up_the_rest(self):
        self.bad(lambda a: a["one"][0]["needs"].append("o"), "optional o")
        self.bad(lambda a: a["one"][4].update(gate=True), "can not be a gate")

    def test_age_without_gate(self):
        self.bad(lambda a: a["two"][0].update(gate=False), "two: no gate")

    def test_wrong_fields(self):
        self.bad(lambda a: a["one"][0].update(kind="magic"), "unknown kind")
        self.bad(lambda a: a["one"][0].update(who="cat"), "lead or worker")
        self.bad(lambda a: a["one"][0].pop("why"), "why is missing")
        self.bad(lambda a: a["one"][0].update(links=[]), "without a source")
        self.bad(lambda a: a["one"][0].update(hands=0), "hands")

    def test_false_parallel(self):
        self.bad(lambda a: a["one"][1].update(parallel=["c"]), "not parallel")


class NextTest(unittest.TestCase):
    def setUp(self):
        self.plan = pro.Plan(small())

    def test_longest_chain_first_optional_last(self):
        self.assertEqual(ids(self.plan.next([])), ["a", "d", "o"])

    def test_critical_path_beats_many_short_ones(self):
        data = {"ages": {"one": [task("wide")] + [task(f"w{i}", "wide") for i in range(6)] + [task("l1"), task("l2", "l1"), task("l3", "l2", gate=True)]}}
        self.assertEqual(ids(pro.Plan(data).next([]))[:2], ["l1", "wide"])

    def test_workers_and_busy(self):
        self.assertEqual(ids(self.plan.next([], workers=1)), ["a"])
        self.assertEqual(self.plan.next([], workers=0), [])
        self.assertEqual(ids(self.plan.next([], busy=["a"])), ["d", "o"])

    def test_gate_holds_the_next_age(self):
        self.assertNotIn("e", ids(self.plan.next(["a", "b"])))
        self.assertEqual(ids(self.plan.next(["a", "b", "c"]))[0], "e")

    def test_age_name_means_all_of_it(self):
        self.assertEqual(ids(self.plan.next(["one"])), ["e"])

    def test_typo_in_done_is_an_error(self):
        with self.assertRaises(KeyError):
            self.plan.next(["aa"])

    def test_share_fills_up_with_tasks_for_several(self):
        got = [n for _, n in self.plan.share([], 5)]
        self.assertEqual((got.count("a"), len(got)), (3, 5))
        self.assertEqual(len(self.plan.share(["a", "d", "o"], 5)), 1)

    def test_parallel_and_path(self):
        self.assertEqual(self.plan.parallel("a"), ["d", "o"])
        self.assertEqual(self.plan.path(), ["a", "b", "c", "e", "f"])


class FileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(pro.FILE.read_text(encoding="utf-8"))
        cls.plan = pro.Plan(cls.data)

    def before(self, late, early):
        self.assertIn(early, self.closure(late), f"{early} must come before {late}")

    def closure(self, name):
        """Own walk through the raw file, so that a mistake in Plan shows."""
        ages, seen, todo = list(self.data["ages"]), set(), [name]
        raw = {m["id"]: (i, m) for i, a in enumerate(ages) for m in self.data["ages"][a]}
        while todo:
            i, m = raw[todo.pop()]
            for n in m["needs"] + ([g["id"] for g in self.data["ages"][ages[i - 1]] if g["gate"]] if i else []):
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen

    def test_file_is_clean(self):
        self.assertEqual(pro.problems(self.data), [])
        self.assertEqual(list(self.data["ages"]), ["stone", "steam", "lv", "mv", "hv", "ev", "iv", "luv"])

    def test_order_that_runs_get_wrong(self):
        for late, early in [("steam_rubber", "steam_nether"), ("steam_nether", "steam_steel"), ("steam_boiler", "stone_water"), ("lv_ebf", "lv_twilight"), ("lv_ebf", "lv_power"), ("lv_good_circuit", "lv_ebf"), ("mv_kanthal", "mv_hatches"), ("mv_hatches", "mv_silicon"),
                            ("mv_stainless", "mv_hatches"), ("mv_hv_circuit", "mv_kanthal"), ("hv_ev_circuit", "hv_cleanroom"), ("hv_freezer", "hv_ev_circuit"), ("hv_rocket", "hv_iv_circuit"), ("hv_moon", "hv_oxygen_gear"), ("hv_titanium", "hv_moon"), ("ev_rocket", "hv_moon_dungeon"),
                            ("ev_rocket", "ev_nano"), ("ev_first_tungstensteel", "ev_tpv"), ("ev_tungstensteel", "ev_mars"), ("iv_hull", "ev_graphene"), ("iv_circuit_assembler", "iv_parts"), ("iv_rocket", "ev_mars_dungeon"), ("iv_naquadah", "iv_rocket"), ("iv_line", "iv_quantum_mainframe")]:
            with self.subTest(late=late):
                self.before(late, early)

    def test_circuits_have_a_step_each(self):
        """The longest chain of MV, HV and EV. Each circuit is built from the one before."""
        chain = ["mv_chips", "mv_integrated", "mv_good_integrated", "mv_hv_circuit"], ["hv_cleanroom", "hv_integrated_processor", "hv_processor_assembly", "hv_ev_circuit", "hv_iv_circuit"], \
            ["ev_radon", "ev_circuit_assembler", "ev_nano_processor", "ev_nano_assembly", "ev_nano_supercomputer", "ev_nano"], ["iv_quantum", "iv_quantum_supercomputer", "iv_quantum_mainframe", "iv_line", "luv_parts"]
        for row in chain:
            for early, late in zip(row, row[1:]):
                self.before(late, early)
        self.assertLessEqual({c["milestone"] for c in self.data["circuits"]}, set(self.plan.items))

    def test_way_to_the_first_luv_machine(self):
        self.assertEqual(self.data["goal"]["end"], "luv_assembler")
        for early in ("iv_hsss", "iv_ruridit", "iv_rhodium_palladium", "iv_solder", "iv_samarium", "iv_cables", "iv_line", "luv_line_supply", "luv_parts", "luv_hull"):
            self.before("luv_assembler", early)
        self.before("luv_superconductor", "iv_hsss_coils")  # 6000 K, HSS-G stops at 5401.
        self.before("luv_energy_hatch", "iv_naquadah")

    def test_lines_of_a_step_exist(self):
        lines = json.loads(pro.FILE.with_name("lines.json").read_text(encoding="utf-8"))["lines"]
        self.assertGreater(sum(bool(m.get("lines")) for m in self.plan.items.values()), 40)
        for m in self.plan.items.values():
            self.assertLessEqual(set(m.get("lines", [])), set(lines), m["id"])

    def test_pollution_is_off_in_this_run(self):
        self.assertIn("Off in this run", self.data["run"]["pollution"])
        for m in self.plan.items.values():
            self.assertNotIn("scrubber", json.dumps(m).lower(), m["id"])
            self.assertNotIn("it pollutes", m["why"], m["id"])

    def test_infrastructure_comes_first(self):
        for age, tasks in self.data["ages"].items():
            kinds = {m["kind"] for m in tasks if m["gate"]}
            self.assertIn("infrastructure", kinds, age)
            if age != "stone":
                self.assertIn("power", {m["kind"] for m in tasks}, age)

    def test_coils_and_circuits_in_order(self):
        coils = self.data["coils"]
        self.assertEqual([c["heat"] for c in coils], [1801, 2701, 3601, 4501, 5401, 6301])
        for a, b in zip(coils, coils[1:]):
            self.before(b["milestone"], a["milestone"])
        order = [c["milestone"] for c in self.data["circuits"]]
        self.assertEqual(order, sorted(order, key=lambda n: self.plan.order.index(self.plan.age_of[n])))

    def test_every_source_is_a_link(self):
        for m in self.plan.items.values():
            self.assertTrue(m["quests"] or m["links"], m["id"])
            for link in m["links"] + [q["link"] for q in m["quests"]]:
                self.assertTrue(link.startswith("https://") and " " not in link, link)

    def test_a_crew_can_play_it_to_the_end(self):
        """Six bots, one turn for each task: all is done once, nobody waits forever, no need is broken."""
        done, turns = set(), 0
        while len(done) < len(self.plan.items):
            now = ids(self.plan.next(done, 6))
            self.assertTrue(now, "stuck")
            for n in now:
                self.assertLessEqual(set(self.plan.items[n]["needs"]), done)
            done.update(now)
            turns += 1
        self.assertGreaterEqual(turns, len(self.plan.path()))
        self.assertLess(turns, len(self.plan.items) / 2)

    def test_command_line(self):
        def run(*args):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                return pro.main(list(args)), out.getvalue(), err.getvalue()
        code, out, _ = run("lv", "--done", "stone,steam,lv_roof")
        self.assertEqual(code, 0)
        self.assertIn("[x] * lv_roof", out)
        self.assertIn("[ ]>* lv_turbine", out)
        self.assertEqual(run("next", "--done", "nothing")[0], 1)
        self.assertEqual(run("uv")[0], 1)
        broken = copy.deepcopy(self.data)
        broken["ages"]["stone"][0]["needs"] = ["stone_veins"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "p.json")
            p.write_text(json.dumps(broken), encoding="utf-8")
            code, _, err = run("check", "--file", str(p))
        self.assertEqual(code, 1)
        self.assertIn("never start", err)


if __name__ == "__main__":
    unittest.main()
