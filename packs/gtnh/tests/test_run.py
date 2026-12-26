"""The loop of a run (run.py) against a real office and a made-up world (rehearsal.py), and what goes with it: kinds, briefs, commands, rounds."""
import json, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import rehearsal
from rehearsal import KINDS, Office, PACK, World, run

R = run.roster


class Table:
    """An office, a world and a run, with a clock that the test moves."""
    def __init__(self, workers=2):
        self.t, self.folder = [1_000_000.0], Path(tempfile.mkdtemp())
        self.office, self.world, self.log = Office(":memory:", lambda: self.t[0]), World(lambda: self.t[0]), []
        self.office.join("Lead", can=[], role="lead")
        self.run = self.make()
        self.names = [f"w{i + 1}" for i in range(workers)]
        for n in self.names: self.office.join(n, run.NAME, can=sorted(KINDS))
        self.live()

    def make(self): return run.Run(self.office, self.world, self.folder, lambda: self.t[0], lead="Lead", log=self.log.append)
    def live(self, **more): self.world.bots = {n: dict(pos=[0, 64, 0], dim="home", made=0, **more) for n in self.names}
    def go(self, minutes=1):
        for _ in range(minutes):
            self.t[0] += 60
            line = self.run.step()
        return line
    def mine(self, name): return [x for x in self.office.tasks("open", name) + self.office.tasks("taken", name)]


class Case(unittest.TestCase):
    def setUp(self): self.x = Table(); self.addCleanup(shutil.rmtree, self.x.folder, True); self.o, self.r = self.x.office, self.x.run


class Work(Case):
    def test_everybody_gets_a_task_with_its_brief(self):
        line = self.x.go()
        for n in self.x.names:
            t = self.x.mine(n)[0]
            self.assertTrue(t["args"]["brief"]["steps"] and t["args"]["brief"]["rules"])
        self.assertIn("2 at work, 0 idle", line)
        self.assertEqual((self.x.folder / "status.txt").read_text(encoding="utf-8").strip(), line)

    def test_a_silent_worker_loses_its_task_and_does_not_get_it_back(self):
        self.x.go()
        t = self.x.mine("w1")[0]; self.o.take("w1", t["id"])
        del self.x.world.bots["w1"]
        self.x.t[0] += 600; self.x.go(4)
        self.assertEqual(self.x.mine("w1"), [])
        self.assertNotEqual(self.o.task(t["id"])["agent"], "w1")

    def test_without_a_view_nobody_loses_a_task(self):
        self.x.go()
        t = self.x.mine("w1")[0]; self.o.take("w1", t["id"])
        self.x.world.blind = True
        self.assertIn("no view of the world", self.x.go(90))
        self.assertEqual(self.o.task(t["id"])["agent"], "w1")

    def test_missing_goods_are_fetched_first(self):
        self.x.go()
        t = self.x.mine("w1")[0]; self.o.take("w1", t["id"])
        self.o.hand_back("w1", t["id"], "no iron", 0, {"Iron Ingot": 30})
        self.x.go()
        task = self.r.roster.tasks[t["args"]["id"]]
        [fetch] = [i for i in task.after if i.startswith("fetch-iron_ingot")]
        self.assertEqual(self.r.roster.why_not(task, self.r.roster.workers["w2"], self.r.now), "waits for other work")
        self.assertIn("30 Iron Ingot", self.r.roster.tasks[fetch].info["text"])

    def test_a_task_of_a_person_goes_on_the_board_and_an_unknown_one_does_not(self):
        n = self.o.assign("You", "Look at the roof", "checkup", {}, None, 9)
        self.o.join("Dancer", can=["dance"])
        odd = self.o.assign("You", "Dance", "dance", {}, None, 9)
        self.x.go()
        self.assertIn(self.o.task(n)["agent"], self.x.names)
        self.assertIsNone(self.o.task(odd)["agent"])

    def test_an_order_that_nothing_makes_is_refused_with_a_reason(self):
        n = self.o.assign("You", "Order", "order", {"goods": {"moon cheese": 4}}, run.NAME)
        self.x.go()
        self.assertEqual((self.o.task(n)["state"], self.o.task(n)["result"]), ("failed", "No line makes moon_cheese"))

    def test_two_failures_rest_and_then_it_is_tried_again(self):
        self.x.go()
        t = self.r.roster.tasks["stone_start/1"]; t.state = "parked"
        self.x.go(); self.assertEqual(t.state, "parked")
        for _ in range(62): self.x.go()
        self.assertNotEqual(t.state, "parked")

    def test_who_gets_nowhere_twice_begins_with_something_small(self):
        self.x.go(); r = self.r; r.dull["w1"] = 2
        big, w = R.Task("big", "checkup", priority=6), r.roster.workers
        self.assertIn("nowhere", r.hold(big, w["w1"])); self.assertEqual(r.hold(big, w["w2"]), "")
        w["w2"].seen = -99; self.assertEqual(r.hold(big, w["w1"]), "")  # Alone it is still better than nobody.


class Own(Case):
    """Tools, side lines and what the lead has to think about."""
    def work(self, kind): return [t for t in self.r.roster.tasks.values() if t.kind == kind]

    def test_tools_are_ordered_once_and_care_is_left_to_the_owner(self):
        r = self.r; self.x.go()
        r.done.update(stone_tinkers=1, steam_forge=1); r.age = "steam"
        self.x.live(gear=[dict(kind="Broadsword", left=5, most=100, free=0, speed=1)])
        self.x.go(5)
        self.assertEqual(sorted(t.item for t in self.work("tool_make")), [f"Hammer for {n}" for n in self.x.names])
        self.assertEqual(sorted(t.only for t in self.work("tool_care")), self.x.names)
        self.assertIn("Repair the Broadsword", self.work("tool_care")[0].info["text"])

    def test_a_side_line_stops_at_the_end_of_the_age(self):
        r = self.r; self.x.go()
        r.done["lv_breed"] = 1; r.plan.order.index(r.age)
        for t in r.roster.tasks.values(): t.state = "done"
        r.sideline(r.now)
        self.assertEqual([t.info["side"] for t in self.work("crop_breeding")], ["crops bonsaiOak"])
        self.work("crop_breeding")[0].state = "done"; r.side.append("crops bonsaiOak")
        r.sideline(r.now)
        self.assertEqual([t for t in self.work("crop_breeding") if t.state != "done"], [])

    def test_the_lead_is_asked_once_in_each_age(self):
        r = self.r; r.age = "ev"; seen = []
        r.tell = lambda about, text, **k: seen.append(about)
        r.review(1); r.review(2)
        self.assertEqual(seen, ["sources ev", "stock ev", "move ev"])

    def test_what_is_kept_comes_back_after_a_restart(self):
        self.r.side, self.r.owed, self.r.reviewed = ["crops x"], {"w1 Hammer": ["a", 5]}, ["stone"]
        self.x.go(); again = self.x.make()
        self.assertEqual((again.side, again.owed, again.reviewed), (["crops x"], {"w1 Hammer": ["a", 5]}, ["stone"]))

    def test_only_the_lead_compares_ways(self):
        self.assertTrue(run.allowed("Lead", ["sources", "compare", "{}"])); self.assertFalse(run.allowed("Worker-1", ["sources", "compare", "{}"]))
        self.assertFalse(run.allowed("Lead", ["sources", "compare", "{}", "x"]))
        self.assertTrue(run.allowed("Worker-1", ["--port", "8791", "tinker", "1"]))


class Restart(Case):
    def test_a_crash_between_office_and_disk_posts_nothing_twice(self):
        self.x.go()
        def stop(): raise RuntimeError("crash")
        self.r.save = stop
        for n in self.x.names:
            for t in self.x.mine(n): self.o.take(n, t["id"]); self.o.finish(n, t["id"], "done")
        with self.assertRaises(RuntimeError): self.x.go()
        self.x.run = self.x.make(); self.x.go(2)
        ids = [t["args"]["id"] for s in ("open", "taken") for t in self.o.tasks(s)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_loaded_backup_takes_the_run_back_too(self):
        self.x.go(40); at = self.x.t[0]; self.r.done["stone_start"] = at + 1
        self.x.go(20)
        self.r.rolls.loaded("You", at, "a.zip", "fire", "The roof was open and it rained")
        self.x.go()
        self.assertNotIn("stone_start", self.r.done)
        self.assertTrue(self.x.log and any(x["log"] == "tell" and x["about"].startswith("load") for x in self.x.log))
        ids = [t["args"].get("id") for s in ("open", "taken") for t in self.o.tasks(s) if t["boss"] == run.NAME]
        self.assertEqual(len(ids), len(set(ids)))


class Ages(Case):
    def test_the_step_waits_for_checklist_stock_and_power(self):
        r = self.r; self.x.go()
        r.done.update(dict.fromkeys(r.plan.gates["stone"], 1)); r.done.update({s: 1 for e in PACK["infrastructure"]["stone"] for s in e.get("steps", ())})
        r.stock, r.world = {}, dict(blocks={}, gauges={"water made": 99}, power=dict(supply=100, draw=80))
        text = "\n".join(r.missing(r.now))
        self.assertIn("rewards", text); self.assertIn("copper_ingot in storage", text); self.assertIn("half of the power", text)
        r.confirmed["stone rewards"] = 1; r.stock = dict.fromkeys(run.READY["stock"]["stone"], 64); r.world["power"]["draw"] = 50
        self.assertEqual(r.missing(r.now), [])

    def test_every_thing_on_a_checklist_can_be_worked_on(self):
        for age, rows in PACK["infrastructure"].items():
            for e in rows:
                self.assertTrue(e.get("steps") or e.get("task") in KINDS, (age, e["id"]))
                for s in e.get("steps", ()): self.assertIn(s, self.r.plan.items)

    def test_every_step_has_a_kind_that_is_allowed_in_its_age(self):
        ages = run.TASKS["ages"]
        for name, m in self.r.plan.items.items():
            kind = run.WAYS["steps"].get(name, {}).get("kind", run.WAYS["kinds"][m["kind"]])
            a = KINDS[kind].get("ages", [ages[0], ages[-1]])
            self.assertTrue(ages.index(a[0]) <= ages.index(self.r.plan.age_of[name]) <= ages.index(a[-1]), (name, kind))


class Danger(Case):
    def test_no_trip_without_a_known_kit(self):
        self.x.go(); r = self.r
        t = r.roster.tasks["moon"] = R.Task("moon", "space_trip", "Moon", info=dict(goal="moon"))
        r.verdicts = {}
        self.assertIn("no go", r.hold(t, r.roster.workers["w1"]))
        r.repair(r.now)
        self.assertEqual(sorted(o.only for o in r.roster.tasks.values() if o.info.get("vitals")), self.x.names)

    def test_a_death_holds_dangerous_trips_until_a_lesson_is_written(self):
        self.x.go(); r = self.r; w = r.roster.workers["w1"]
        self.x.world.dead.append(dict(t=self.x.t[0], who="w1", world="W", cause="lava", pos=[1, 2, 3], dim=0, by=""))
        self.x.go()
        t = R.Task("x", next(k for k, v in KINDS.items() if v.get("risky")))
        self.assertIn("lesson", r.hold(t, w))
        r.cases.learn(r.cases.open()[0]["id"], "Lead", "Close lava with stone before going on"); self.x.go()
        self.assertNotIn("lesson", r.hold(t, w))


class Words(unittest.TestCase):
    def test_a_place_counts_only_in_one_form(self):
        good = dict(at=[1, 2], ground=dict(humidity=80, same=90, water=0, rain=True))
        self.assertEqual(run.site(json.dumps(good))["at"], [1, 2])
        for bad in ("__import__('os')", "[]", json.dumps({**good, "at": ["1", 2]}), json.dumps({**good, "ground": {}}), json.dumps(good).replace("80", "NaN")): self.assertIsNone(run.site(bad))

    def test_the_automation_rule_is_in_the_briefs(self):
        for kind in ("build_plot", "connect", "maintenance", "fuel_keeper", "lead"): self.assertTrue(any("OpenComputers" in x for x in run.rules(kind)), kind)

    def test_a_worker_only_speaks_for_itself_and_only_its_commands(self):
        yes = [("Worker-1", ["as", "Worker-1", "take", "3"]), ("Worker-1", ["--port", "8791", "mine", "minecraft:log", "4"]), ("Worker-1", ["--port", "8791", "vitals"]), ("Worker-2", ["--port", "8792", "platform", "1"])]
        no = [("Worker-1", ["as", "Worker-2", "take", "3"]), ("Worker-1", ["as", "Worker-1", "assign", "x"]), ("Worker-1", ["--port", "8792", "state"]), ("Worker-1", ["--port", "8791", "platform", "1"]), ("Worker-3", ["--port", "8793", "launch", "1"]), ("Nobody", ["as", "Nobody", "inbox"]), ("Worker-1", []), ("Worker-1", "as Worker-1 inbox")]
        for w, c in yes: self.assertTrue(run.allowed(w, c), (w, c))
        for w, c in no: self.assertFalse(run.allowed(w, c), (w, c))

    def test_the_library_takes_no_options_from_a_worker(self):
        ok = lambda *w: run.allowed("Worker-1", ["--pack", "gtnh", *w])
        for w in (["brief", "bees"], ["read", "Miner"], ["card", "Miner"], ["card", "Miner", "one", "two", "three", "--by", "Worker-1"], ["learned", "lv", "Miner", "a note", "--by", "Worker-1"]): self.assertTrue(ok(*w), w)
        for w in (["read"], ["brief", "bees", "--recipes", "C:/secret.json"], ["card", "Miner", "one"], ["card", "Miner", "one", "--by", "Worker-2"], ["card", "Miner", "--by", "Worker-2", "x", "--by", "Worker-1"], ["learned", "lv", "Miner", "x"],
                  ["learned", "--by", "Worker-1"], ["read", "Miner", "--by", "Lead"], ["code", "x"], ["folder", "game", "saves"], ["note", "a"]): self.assertFalse(ok(*w), w)
        self.assertFalse(run.allowed("Worker-1", ["--pack", "community-modern", "read", "x"])); self.assertFalse(run.allowed("Worker-1", ["--port", "8791", "card", "x"]))

    def test_a_brief_brings_the_wiki(self):
        self.assertIn("Bee Breeding Guide", run.brief("bees")["wiki"])
        self.assertIn("Rockets", run.wiki("machine_batch", "hv_nasa"))
        self.assertLessEqual(max(len(run.wiki(k)) for k in KINDS), 1800)
        with mock.patch.object(run, "LIB", mock.Mock(brief=mock.Mock(side_effect=OSError), map={})): self.assertIn("No word", run.brief("bees")["wiki"])

    def test_every_command_of_the_team_exists(self):
        import client, re as rx
        text = Path(client.__file__).read_text(encoding="utf-8")
        for name, words in run.TASKS["team"]["roles"]["commands"].items():
            if name == "library": self.assertEqual([w for w in words if f'"{w}"' not in (Path(client.__file__).parent / "library.py").read_text(encoding="utf-8")], [])
            elif name != "office": self.assertEqual([w for w in words if w not in client.NEW and f'"{w}"' not in text], [], name)

    def test_crosses_name_the_block_below(self):
        x = Table(1); self.addCleanup(shutil.rmtree, x.folder, True)
        rows = x.run.crosses(99)
        self.assertTrue(any(r.startswith("Basalt Lily: Stone Lily + Sand Lily") and "basalt below the empty stick" in r for r in rows))
        x.run.world = {"seeds": ["stoneLily", "nonsense"]}
        self.assertFalse(any(r.startswith("Stone Lily:") for r in x.run.crosses(99)))


class Rounds(unittest.TestCase):
    JOBS = run.NUCLEAR["jobs"]
    def board(self):
        r = R.Roster({"k": {"minutes": 20}})
        for n in "ab": r.join(n)
        return r
    def look(self, r, now, **more):
        for w in r.workers.values(): w.seen = max(w.seen, now) if w.name not in more.get("gone", ()) else -99
        return r.rounds(self.JOBS, now, "k", "reactor", alarm=more.get("alarm", False))
    def test_each_job_comes_back_after_its_hours_and_stays_with_one_owner(self):
        r = self.board(); first = self.look(r, 0)
        self.assertEqual((len(first), len({r.tasks[i].only for i in first})), (4, 1))
        self.assertEqual(self.look(r, 1), [])
        for i in first: r.tasks[i].state, r.tasks[i].finished = "done", 2
        self.assertEqual(self.look(r, 61), []); [hourly] = self.look(r, 62)
        self.assertIn("read heat", r.tasks[hourly].item)
        r2 = self.board(); r2.load(r.dump()); self.assertEqual((r2.owner, r2.turn), (r.owner, r.turn))
    def test_an_alarm_is_urgent_and_a_silent_owner_is_replaced(self):
        r = self.board(); self.look(r, 0); old = r.owner["k"]
        [a] = self.look(r, 1, alarm=True)
        self.assertEqual(r.tasks[a].priority, R.URGENT)
        self.look(r, 9, gone=[old])
        self.assertNotEqual(r.owner["k"], old); self.assertNotEqual(r.tasks[a].only, old)


class Home(unittest.TestCase):
    def test_the_world_is_told_where_home_is_before_it_looks(self):
        """Without it the census never counts."""
        t, told = Table(), []; look = t.world.look
        t.world.look = lambda: (told.append(t.world.home), look())[1]
        t.run.step(); t.run.home = [40, -8]; t.run.step()
        self.assertEqual(told, [None, [40, -8]])


class Walk(unittest.TestCase):
    def test_an_unseen_part_sends_somebody_once_in_a_while(self):
        t = Table(); r = t.run; r.world = {"unseen": [[8, -8], [264, -8]]}
        mine = lambda: [x for x in r.roster.tasks.values() if x.info.get("entry") == "survey"]
        r.age = "steam"; r.walk(5000); self.assertEqual(mine(), [])
        r.age = "lv"; r.walk(5000); r.walk(5060); [a] = mine(); self.assertIn("264, -8", a.info["text"])
        a.state = "done"; r.walk(5120); self.assertEqual(len(mine()), 1)
        r.walk(7000); self.assertEqual(len(mine()), 2)
        r.world = {}; r.walk(99999); self.assertEqual(len(mine()), 2)


class WholeRun(unittest.TestCase):
    def test_stone_and_steam_with_stalls_crashes_and_deaths(self):
        d = rehearsal.play(seed=5, until="lv", trouble={**rehearsal.TROUBLE, "crash": 120, "dead": .2}, most=120)
        self.assertEqual((d["age"], d["twice"]), ("lv", 0), d["status"])
        self.assertGreater(d["crashes"], 5)
        self.assertLess(d["idle"], 2); self.assertLess(d["still"], 14)


if __name__ == "__main__": unittest.main()
