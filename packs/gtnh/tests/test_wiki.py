"""The map of the wiki: everything it names exists, and what it hands out stays short. No network."""
import importlib.util, json, re, unittest
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
ROOT = PACK.parent.parent
spec = importlib.util.spec_from_file_location("library", ROOT / "library.py")
library = importlib.util.module_from_spec(spec)
spec.loader.exec_module(library)
load = lambda name: json.loads((PACK / name).read_text(encoding="utf-8"))
MAP, KINDS = load("wiki.json"), load("tasks.json")["kinds"]
STEPS = [m["id"] for rows in load("progression.json")["ages"].values() for m in rows]
AGES = library.profile("gtnh")["ages"]


class MapTest(unittest.TestCase):
    def test_every_kind_of_task_has_pages(self):
        self.assertEqual(set(KINDS) - set(MAP["kinds"]), set())
        for name, titles in MAP["kinds"].items():
            self.assertTrue(1 <= len(titles) <= library.PLACES, name)

    def test_only_mapped_pages_are_named(self):
        for part in ("must", "kinds", "milestones"):
            for name, titles in MAP[part].items():
                self.assertEqual(set(titles) - set(MAP["pages"]), set(), f"{part} {name}")
        self.assertEqual({c["title"] for c in MAP["cards"]} - set(MAP["pages"]), set())
        self.assertEqual(set(MAP["milestones"]) - set(STEPS), set())

    def test_no_page_twice(self):
        rest = [t for group in MAP["rest"].values() for t in group]
        self.assertEqual(len(rest), len(set(rest)))
        self.assertEqual(set(rest) & set(MAP["pages"]), set())
        self.assertEqual(set(MAP["rest"]), set(MAP["rest_about"]))

    def test_pages_are_well_formed(self):
        for title, p in MAP["pages"].items():
            self.assertIn(p["worth"], (1, 2, 3), title)
            self.assertIn(p["age"], AGES, title)
            self.assertTrue(p["topic"] and 5 < len(p["about"]) <= 100, title)
            for doc in p.get("docs", []):
                self.assertTrue((ROOT / doc).exists(), f"{title} {doc}")
            self.assertEqual(set(p.get("kinds", [])), {k for k, ts in MAP["kinds"].items() if title in ts}, title)

    def test_must_pages_up_to_ev_have_cards(self):
        self.assertEqual(set(MAP["must"]), set(AGES))
        cards = {c["title"] for c in MAP["cards"]}
        for age in ("stone", "steam", "lv", "mv", "hv", "ev"):
            self.assertEqual(set(MAP["must"][age]) - cards, set(), age)

    def test_cards_keep_the_limits(self):
        for c in MAP["cards"]:
            self.assertTrue(3 <= len(c["facts"]) <= 9 and sum(map(len, c["facts"])) <= library.CARD, c["title"])
            self.assertTrue(all(20 <= len(f) <= 260 for f in c["facts"] + c.get("checked", [])), c["title"])
            self.assertRegex(c["version"], r"^\d+$")

    def test_sheets_say_which_tab(self):
        for s in MAP["sheets"]:
            self.assertFalse(s["verified"])
            for t in s["tabs"]:
                self.assertTrue(re.fullmatch(r"\d+", t["gid"]) and t["tips"] and set(t["kinds"]) <= set(KINDS), t["tab"])


class BriefTest(unittest.TestCase):
    def setUp(self):
        self.lib = library.Library("gtnh", ":memory:", offline=True)

    def test_briefs_are_short_for_every_task(self):
        for name in [*KINDS, *STEPS]:
            for limit in (300, library.BRIEF):
                self.assertLessEqual(len(self.lib.brief(name, limit)), limit, name)

    def test_the_workbench_warns_of_the_stars(self):
        self.assertIn("nether star", self.lib.brief("hv_nasa"))

    def test_the_gate(self):
        self.assertEqual(self.lib.due("ev"), [])
        self.assertIn("Assembly Line", [d["title"] for d in self.lib.due("iv")])
        with self.assertRaises(library.Refused): self.lib.ready("iv")


if __name__ == "__main__":
    unittest.main()
