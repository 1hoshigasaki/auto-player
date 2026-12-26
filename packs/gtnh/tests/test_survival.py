"""Go or no go, the armor order, and the facts behind them. See docs/gtnh-survival.md and docs/gtnh-magic.md."""
import copy, json, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import survival as s

MAGIC = json.loads((HERE / "magic.json").read_text(encoding="utf-8"))
MOON = {"wears": ["GalacticraftCore:item.oxygenMask", "oxygen_gear", "GalacticraftCore:item.oxygenTankLightFull:12", "tank_light", "parachute", "aug:nightvision"],
        "carries": {"oxygen_collector": 1, "oxygen_compressor": 1, "oxygen_distributor": 1, "oxygen_pipe": 10, "minecraft:leaves": 64, "generator": 1, "generator_fuel": 4, "battery": 2,
                    "food": 16, "crossbow": 1, "glowstone_torch": 64, "pickaxe": 1, "wrench": 1},
        "state": {"rocket_tier": 1, "fuel_percent": 100, "sky_clear": True, "air": 4000, "health": 20, "armor_charge_percent": 100, "can_land": True, "free_slots": 12, "moon_day": True}}


def kit(**change):
    k = copy.deepcopy(MOON)
    for part, v in change.items():
        if part == "wears": k[part] += v
        else: k[part].update(v)
    return k


def ids(answer): return {m["id"] for m in answer["missing"]}


class Vitals(unittest.TestCase):
    ANSWER = {"health": 18.0, "free": 11, "charge": 90, "wears": ["GalacticraftCore:item.oxygenMask:0", "aug:jetpack"] + [f"GalaxySpace:item.spacesuit_{p}:0" for p in ("helmet", "plate", "leg", "boots")],
              "space": {"units": [900, 800], "air": 765}, "blood": {"lp": 5000, "most": 10000}, "thaum": {"warp": 1, "sticky": 2, "temporary": 4, "wands": []}}
    def test_the_numbers_of_the_game_become_a_kit(self):
        k = s.kit(self.ANSWER, [dict(item="GalacticraftCore:item.parachute:0", count=1), dict(item="a:b:0", count=3), dict(item="a:b:0", count=4)], sky_clear=True)
        self.assertEqual(k["state"], dict(air=1700, lp=5000, orb_max=10000, armor_charge_percent=90, free_slots=11, health=18.0, warp=7, sky_clear=True))
        self.assertEqual((s.carried(k)["a:b"], s.carried(k)["parachute"]), (7, 1))
    def test_names_with_and_without_the_zero_are_the_same(self):
        w = s.worn(s.kit(self.ANSWER))
        self.assertTrue(w["oxygen_mask"] and w["aug:jetpack"] and w["spacesuit_set"])
        self.assertTrue(s.worn({"wears": ["GalacticraftCore:item.oxygenMask"]})["oxygen_mask"])
        self.assertFalse(s.worn({"wears": self.ANSWER["wears"][:-1]})["spacesuit_set"])
    def test_what_a_mod_could_not_tell_stays_unknown(self):
        self.assertEqual(s.kit({"space": "unknown, see the log", "blood": "unknown, see the log"})["state"], {})
        self.assertFalse(s.check("moon", s.kit({}))["go"])


class Space(unittest.TestCase):
    def test_a_full_kit_goes_to_the_moon(self):
        self.assertEqual((s.check("moon", MOON)["go"], ids(s.check("moon", MOON))), (True, set()))

    def test_every_single_point_stops_the_launch(self):
        for name in ("oxygen_gear", "parachute", "tank_light"):
            k = kit(); k["wears"].remove(name)
            self.assertFalse(s.check("moon", k)["go"], name)
        for name in MOON["carries"]:
            self.assertFalse(s.check("moon", kit(carries={name: 0}))["go"], name)

    def test_unknown_is_not_good_enough(self):
        for name in [n for n in MOON["state"] if n != "moon_day"]:
            k = kit(); del k["state"][name]
            a = s.check("moon", k)
            self.assertFalse(a["go"], name)
            self.assertIn("not known", a["missing"][0]["what"])

    def test_an_empty_bot_gets_a_reason_for_each_point(self):
        for goal in s.GOALS:
            a = s.check(goal, {})
            self.assertFalse(a["go"], goal)
            self.assertTrue(all(m["what"] and m["why"] for m in a["missing"]))

    def test_mars_needs_rocket_two_and_all_four_pads(self):
        self.assertEqual(ids(s.check("mars", MOON)), {"rocket", "padding_1"})
        pads = [f"GalacticraftMars:item.thermalPadding:{n}" for n in range(4)]
        self.assertIn("padding_1", ids(s.check("mars", kit(wears=pads[:3], state={"rocket_tier": 2}))))
        self.assertTrue(s.check("mars", kit(wears=pads, state={"rocket_tier": 2}))["go"])

    def test_first_pads_are_not_enough_from_tier_three(self):
        self.assertIn("padding_2", ids(s.check("callisto", kit(wears=["padding_t1"], state={"rocket_tier": 3}))))

    def test_the_space_suit_augment_replaces_neither_air_nor_warmth(self):
        k = kit(wears=["aug:spacesuit", "padding_t2"], state={"rocket_tier": 4})
        self.assertTrue(s.check("venus", k)["go"])
        self.assertEqual(ids(s.check("venus", kit(wears=["padding_t2"], state={"rocket_tier": 4}))), {"pressure"})
        k["wears"].remove("oxygen_gear")
        self.assertEqual(ids(s.check("venus", k)), {"gear"})

    def test_a_suit_with_a_missing_piece_is_no_suit(self):
        suit = s.DATA["sets"]["spacesuit_set"]["items"]
        self.assertFalse(s.worn({"wears": suit[:3]})["spacesuit_set"])
        self.assertTrue(s.worn({"wears": suit})["spacesuit_set"])

    def test_asteroids_need_flight(self):
        k = kit(wears=["padding_t2"], state={"rocket_tier": 3})
        self.assertEqual(ids(s.check("asteroids", k)), {"flight"})

    def test_ross128b_can_be_breathed(self):
        k = kit(state={"rocket_tier": 3, "air": 0}); k["wears"] = ["parachute"]; k["carries"].pop("oxygen_collector")
        self.assertTrue(s.check("ross128b", k)["go"])

    def test_healing_axe_counts_as_food(self):
        self.assertTrue(s.check("moon", kit(carries={"food": 0, "healing_axe": 1}))["go"])

    def test_air_time(self):
        self.assertEqual(s.air_time(1000), 450)
        self.assertEqual(s.air_time(4000), 1800)
        self.assertEqual([s.DATA["oxygen"]["tanks"][t] for t in ("tank_light", "tank_medium", "tank_heavy", "tank_super", "tank_ultra")], [1000 * 2 ** n for n in range(5)])

    def test_night_on_the_moon_is_advice_only(self):
        a = s.check("moon", kit(state={"moon_day": False}))
        self.assertTrue(a["go"])
        self.assertIn("day", [x["id"] for x in a["advice"]])

    def test_empty_air_sends_the_bot_into_the_rocket(self):
        self.assertIn("rocket", s.runs_out("moon", "air"))


class Rituals(unittest.TestCase):
    READY = {"carries": {"activation_crystal_awakened": 1, "master_ritual_stone": 1, "ritual_stone": 108, "meteor_catalyst": 1},
             "state": {"orb_max": 1000000, "lp": 400000, "sky_clear": True, "open_air_at_target": True, "distance": 144}}

    def test_the_meteor_price_comes_on_top_of_the_ritual(self):
        self.assertTrue(s.check("meteor", self.READY, "OWMeteorVersionTwo")["go"])
        self.assertEqual(ids(s.check("meteor", self.READY, "CallistoMeteor")), {"lp", "distance"})

    def test_a_small_orb_cannot_pay_a_big_meteor(self):
        k = copy.deepcopy(self.READY); k["state"].update(lp=10 ** 9, distance=999)
        self.assertEqual(ids(s.check("meteor", k, "SuperPlatinumGroupMetals")), {"orb"})

    def test_unknown_names_are_errors(self):
        for f in (lambda: s.check("pluto", {}), lambda: s.check("meteor", {}, "Nope"), lambda: s.next_upgrade("uxv")): self.assertRaises(ValueError, f)

    def test_too_much_warp_stops_forbidden_work(self):
        k = {"carries": {"sanitizing_soap": 4}, "state": {"warp": 51, "distance_to_base": 200}}
        self.assertEqual(ids(s.check("warp_work", k)), {"warp"})


class Armor(unittest.TestCase):
    def walk(self, age):
        has = []
        while (n := s.next_upgrade(age, has)):
            self.assertNotIn(n["id"], has)
            for need in n.get("needs", []): self.assertIn(need, has)
            has.append(n["id"])
        return has

    def test_the_order_for_each_age_ends(self):
        self.assertEqual(self.walk("hv")[:5], ["table", "pieces", "core_nano", "frames_hv", "fallprotection"])
        self.assertNotIn("jetpack", self.walk("hv"))
        self.assertIn("jetpack", self.walk("ev"))
        self.assertIn("spacesuit", self.walk("iv"))
        self.assertEqual(self.walk("zpm")[-1], "eldritchstriders")

    def test_nothing_mechanical_before_hv(self):
        self.assertEqual(self.walk("lv"), ["metal_armor", "heart_canisters"])

    def test_no_way_back_to_an_older_part(self):
        self.assertNotIn(s.next_upgrade("zpm", ["creativeflight", "table", "pieces", "core_living", "frames_zpm"])["id"], ("jetpack", "vectoredjetpack", "core_nano", "frames_hv"))

    def test_the_whole_order_fits_into_the_frames(self):
        for age, layout in s.ARMOR["layout"].items():
            has = self.walk("ev" if age == "hv" else age)
            gone = {a["replaces"] for i in has if (a := s.AUGMENTS.get(i)) and a.get("replaces")}
            for piece, frame in layout.items():
                fitted = [i for i in has if i in s.AUGMENTS and i not in gone and s.AUGMENTS[i]["piece"] == piece]
                self.assertTrue(s.fits(frame, fitted), (age, piece, frame, fitted))

    def test_slots_are_counted(self):
        self.assertFalse(s.fits("light", ["nightvision"]))
        self.assertTrue(s.fits("light", ["jetpack", "hazmat"]))
        self.assertFalse(s.fits("medium", ["jetpack"]))

    def test_augments_name_real_parts(self):
        self.assertTrue(set(s.DATA["order"]) <= set(s.AUGMENTS) | set(s.DATA["basics"]))
        for a in s.AUGMENTS.values():
            self.assertIn(a["slot"], s.SLOTS)
            self.assertIn(a["piece"], [*s.ARMOR["pieces"], "any"])


class Facts(unittest.TestCase):
    def test_every_goal_has_a_source_and_a_known_age(self):
        for n, g in s.GOALS.items():
            self.assertTrue(g["sources"], n)
            self.assertIn(g["age"], s.AGES)

    def test_pollution_is_no_danger(self):
        text = json.dumps({k: v for k, v in s.DATA.items() if k != "about"}).lower()
        self.assertNotIn("pollution", text)

    def test_bees_part_keeps_its_keys(self):
        self.assertLessEqual({"starts", "gate", "mandatory", "setup", "breeding", "machines", "worth_it_materials", "bot_notes", "dangers", "verdict"}, set(MAGIC["bees"]))

    def test_the_user_decided_on_two_mods(self):
        v = {m["name"].split(" (")[0]: m["verdict"] for m in MAGIC["mods"]}
        self.assertEqual((v["Thaumcraft 4"], v["Blood Magic"]), ("needed", "needed"))

    def test_plan_steps_come_in_order(self):
        for part in ("thaumcraft", "blood_magic"):
            seen = set()
            for step in MAGIC["plan"][part]:
                self.assertLessEqual(set(step["needs"]), seen | {x["id"] for x in MAGIC["plan"]["thaumcraft"]}, step["id"])
                self.assertTrue(step["sources"] and step["bot"], step["id"])
                seen.add(step["id"])

    def test_life_essence_sums(self):
        r = MAGIC["life_essence"]["rates"]
        self.assertEqual(r["into_altar_per_second"], 100 * 25 / 1.25)
        self.assertEqual(r["net_per_second"], (2500 - 200) / 1.25 - 0)
        self.assertEqual(MAGIC["life_essence"]["orb_fill_per_second"]["master"], 25 * 20)

    def test_meteor_table_adds_up(self):
        for m in MAGIC["meteors"]["table"]:
            self.assertLessEqual(m["ore_blocks"], m["blocks"])
        self.assertEqual(next(m for m in MAGIC["meteors"]["table"] if m["id"] == "OWMeteorVersionTwo")["ore_blocks"], 22198)


if __name__ == "__main__": unittest.main()
