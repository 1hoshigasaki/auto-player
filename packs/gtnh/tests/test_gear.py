"""python packs/gtnh/tests/test_gear.py   Tools, fights, other ways to a good, and side products."""
from pathlib import Path
import json, os, sys, tempfile, unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
os.environ["AUTO_PLAYER_SOURCES"] = str(Path(tempfile.mkdtemp()) / "sources.json")
import ae2, fights, gear, sources, survival


def tool(kind, left=1000, most=1000, free=0, speed=5.0, **more): return dict(kind=kind, left=left, most=most, free=free, speed=speed, **more)


class Gear(unittest.TestCase):
    def test_a_hammer_for_everybody_once_the_forge_stands(self):
        for role in ("outside", "builder", "keeper"):
            self.assertNotIn("Hammer", gear.missing([], "steam", False, role))
            self.assertIn("Hammer", gear.missing([], "steam", True, role))
            self.assertNotIn("Pickaxe", gear.missing([], "steam", True, role))
        self.assertIn("LumberAxe", gear.missing([], "steam", True, "outside"))
        self.assertNotIn("LumberAxe", gear.missing([], "steam", True, "builder"))
        self.assertNotIn("Cleaver", gear.missing([], "hv", True, "outside", {"Cleaver"}))

    def test_repair_comes_first_then_what_is_free(self):
        jobs = gear.care([tool("Hammer", 100, 9000, 1)], "steam")
        self.assertEqual([j["do"] for j in jobs[:2]], ["repair", "add"])
        self.assertEqual((jobs[1]["item"], jobs[1]["count"]), ("minecraft:dye:4", 450))
        full = gear.care([tool("Hammer", 9000, 9000, 1, lapis=450)], "steam")
        self.assertEqual(full[0]["item"], "minecraft:redstone")
        for j in jobs: self.assertIn("Hammer", gear.say(j))

    def test_better_heads_only_when_it_is_worth_it(self):
        most, speed = gear.worth("Hammer", gear.head("mv"), gear.rod("mv"))
        self.assertEqual(gear.care([tool("Hammer", most, most, 0, speed)], "mv"), [])
        self.assertEqual(gear.care([tool("Hammer", 3500, 3500, 0, 2.8)], "mv")[0]["do"], "change")
        for a, b in zip(gear.AGES, gear.AGES[1:]): self.assertGreaterEqual(gear.head(b)["durability"], gear.head(a)["durability"])


class Sources(unittest.TestCase):
    OLD = dict(name="electrolyzer", now=4, rate=125, eut=30, build=10, steps=3)

    def test_the_old_way_is_counted_scaled_up_and_overclocked(self):
        got = sources.compare(dict(good="h", want=4000, options=[self.OLD, dict(name="siphon", rate=9000, eut=7680, build=900)]))
        self.assertEqual(got["do"], "scale")
        self.assertEqual(sources.compare(dict(good="h", want=400, options=[self.OLD]))["do"], "keep")

    def test_a_new_way_is_tried_small_and_the_game_counts_more_than_paper(self):
        job = dict(good="gas", want=40000, options=[dict(self.OLD, build=60), dict(name="siphon", rate=90000, eut=100, build=100)])
        self.assertEqual(sources.compare(job)["do"], "try")
        sources.note("gas", "siphon", dict(rate=90000, build=120, why="fine"))
        self.assertEqual(sources.compare(job)["do"], "switch")
        sources.note("gas", "siphon", dict(rate=100, build=9000, why="slow in truth"))
        got = sources.compare(job)
        self.assertEqual((got["do"], got["notes"]["siphon"]), ("scale", "slow in truth"))

    def test_nonsense_is_refused(self):
        for job in (dict(good="x", want=0, options=[self.OLD]), dict(good="x", want=5, options=[]), dict(good="x", want=5, options=[dict(name="a", rate=0)])):
            with self.assertRaises(ValueError): sources.compare(job)
        with self.assertRaises(ValueError): sources.note("x", "y", {})


class Fights(unittest.TestCase):
    def test_the_cage_is_closed_but_for_the_slit(self):
        c = fights.cage()
        wall = {tuple(b[1:]) for part in ("shell", "window") for b in c[part]}
        slit = tuple(c["slit"][0])
        room = {(x, y, 0) for x in range(3) for y in range(4)}
        holes = {(x + a, y + b, z + d) for x, y, z in room for a, b, d in ((1,0,0), (-1,0,0), (0,1,0), (0,-1,0), (0,0,1), (0,0,-1))} - room - wall
        self.assertEqual(holes, {slit})
        self.assertEqual(len(wall), 37)
        inside = [tuple(b[1:]) for part in ("body", "skulls", "last skull") for b in c[part]]
        self.assertEqual((len(inside), len(set(inside)), set(inside) <= room), (7, 7, True))
        need = next(x["need"]["carry"] for x in survival.GOALS["wither"]["checks"] if x["id"] == "cage")
        self.assertGreaterEqual(need[fights.WALL.rsplit(":", 1)[0]], len(wall))

    def test_every_fight_has_a_goal_that_exists_and_steps(self):
        for name, f in fights.DATA.items():
            self.assertTrue(f["steps"] and f["danger"] and f["sources"], name)
            if f["goal"]: self.assertIn(f["goal"], survival.GOALS, name)

    def test_what_a_bot_carries_counts_as_weapon_and_food(self):
        items = [dict(item="TConstruct:broadsword:0", name="Steel Broadsword", count=1, tool=dict(kind="Broadsword", left=5)), dict(item="x:bread:0", name="Bread", count=20, food=True),
                 dict(item="EnderIO:blockReinforcedObsidian:0", name="Reinforced Obsidian", count=40), dict(item="minecraft:skull:1", name="Skull", count=3)]
        kit = survival.kit(dict(health=40, armor=20, wears=[]), items, distance_to_base=300, way_up_known=True)
        self.assertEqual(survival.check("wither", kit)["missing"], [])
        items[0]["tool"]["left"] = 0
        self.assertEqual([m["id"] for m in survival.check("wither", survival.kit(dict(health=40, armor=20), items, distance_to_base=300, way_up_known=True))["missing"]], ["weapon"])


class SideProducts(unittest.TestCase):
    ACID = dict(name="acid", out={"acid": 1}, fluid_out={"steam": 1}); ACID["in"] = {"hydrogen": 1}
    GAS = dict(name="gas", out={"hydrogen": 1}, fluid_out={"oxygen": 1}); GAS["in"] = {"steam": 1}

    def test_a_ring_over_a_side_product_is_cut(self):
        self.assertEqual(ae2.alone([self.ACID, self.GAS]), {"acid": ["steam"]})
        self.assertEqual(ae2.alone([self.ACID, self.GAS], ["oxygen"]), {"acid": ["steam"], "gas": ["oxygen"]})

    def test_the_pattern_says_what_to_leave_out(self):
        got = ae2.patterns(ae2.facts("gtnh"), [dict(machine="m", count=1, recipes=[self.ACID])], [self.GAS])[0]["patterns"][0]
        self.assertEqual((got["fluid_outputs"], got["drop"], got["goes_back"]), ({}, ["-steam"], ["steam"]))


if __name__ == "__main__": unittest.main()
