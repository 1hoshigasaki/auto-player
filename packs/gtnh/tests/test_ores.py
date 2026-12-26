from collections import Counter
from pathlib import Path
import json
import math
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]))
import ores


def rolled(one,rng):
    """One vein, dice by dice, as WorldgenGTOreLayer does it. All blocks count as stone."""
    west,east=-rng.randrange(one["size"]),16+rng.randrange(one["size"]); north,south=-rng.randrange(one["size"]),16+rng.randrange(one["size"])
    found=Counter()
    for cx in range(-2,3):
        for cz in range(-2,3):
            local=max(1,one["density"]//int(math.sqrt(2+cx*cx+cz*cz)))
            for x in range(max(west,cx*16+2),min(east,cx*16+18)):
                dx=max(1,max(abs(west-x),abs(east-x))//local)
                for z in range(max(north,cz*16+2),min(south,cz*16+18)):
                    dz=max(1,max(abs(south-z),abs(north-z))//local)
                    hit=lambda:rng.randrange(dz)==0 or rng.randrange(dx)==0
                    for layer in range(9):
                        if layer>=5 and hit(): found["primary"]+=1
                        elif 3<=layer<=6 and hit(): found["between"]+=1
                        elif layer<=3 and hit(): found["secondary"]+=1
                        elif rng.randrange(7)==0 and hit(): found["sporadic"]+=1
    return found


class Data(unittest.TestCase):
    data=ores.load()

    def test_references_hold(self):
        ids=[one["id"] for one in self.data["veins"]]; names=[one["name"] for one in self.data["veins"]]
        self.assertEqual((len(ids),len(names)),(len(set(ids)),len(set(names))))
        for one in self.data["veins"]:
            for ore in ores.ores_of(one): self.assertIn(ore,self.data["ores"])
            for place in one["dimensions"]: self.assertIn(place,self.data["dimensions"])
        for one in self.data["small_ores"]: self.assertIn(one["ore"],self.data["ores"])
        for age,facts in self.data["ages"].items():
            if isinstance(facts,dict):
                for name in facts["claim"]: self.assertTrue(any(ores.reached(age,self.data["dimensions"][place]["age"]) for place in ores.vein(name)["dimensions"]),(age,name))

    def test_links_exist_and_are_web_addresses(self):
        links=self.data["links"]
        for link in links.values(): self.assertTrue(link.startswith("https://"))
        def walk(part):
            if isinstance(part,dict):
                for key,value in part.items():
                    if key in("link","safety_link"):
                        for one in [value] if isinstance(value,str) else value: self.assertIn(one,links)
                    elif key!="links": walk(value)
            elif isinstance(part,list):
                for value in part: walk(value)
        walk(self.data)

    def test_best_routes_can_be_done(self):
        for ore,(route,_) in self.data["processing"]["best"].items(): self.assertGreater(sum(ores.yields(ore,"hv",route).values()),0,ore)

    def test_facts_of_known_veins(self):
        coal=ores.vein("coal")
        self.assertEqual((coal["y"],coal["weight"],coal["density"],coal["size"]),([30,80],80,5,32))
        self.assertEqual(ores.heights("coal","twilight"),[15,40])
        self.assertEqual(ores.vein("chalcopyrite and copper")["secondary"],"iron")


class Grid(unittest.TestCase):
    def test_both_patterns(self):
        self.assertEqual([n for n in range(-9,9) if ores.is_vein_chunk(n,1)],[-8,-5,-2,1,4,7])
        self.assertEqual([n for n in range(-9,9) if ores.is_vein_chunk(n,1,"mirrored")],[-7,-4,-1,1,4,7])
        for pattern in ("equal","mirrored"):
            self.assertEqual({ores.seed(i,pattern) for i in range(-20,20) if abs(ores.seed(i,pattern))<50},{n for n in range(-49,50) if ores.is_vein_chunk(n,1,pattern)})

    def test_spiral_misses_nothing_and_goes_outward(self):
        for pattern in ("equal","mirrored"):
            for place in ((0,0),(-500,333),(17,-8)):
                walk=ores.next_centres(*place,81,(),pattern)
                self.assertEqual(len(set(walk)),81)
                self.assertTrue(all(ores.is_vein_chunk(*chunk,pattern) for chunk in walk))
                near=min(walk,key=lambda chunk:math.dist(place,ores.centre(chunk)))
                self.assertEqual(math.dist(place,ores.centre(walk[0])),math.dist(place,ores.centre(near)))
                self.assertEqual(len({chunk[0] for chunk in walk}),9)

    def test_known_ones_are_skipped(self):
        first=ores.next_centres(0,0,3)
        self.assertEqual(ores.next_centres(0,0,3,first[:2])[0],first[2])
        self.assertEqual(ores.centre((1,-2)),(24,-24))


class Counts(unittest.TestCase):
    def test_same_as_rolling_the_dice(self):
        for name,times in (("coal",25),("redstone",60),("diamond",60)):
            rng=random.Random(5); one=ores.vein(name); rolls=Counter()
            for _ in range(times): rolls.update(rolled(one,rng))
            solid=ores.load()["generation"]["solid"]["value"]; mine=Counter()
            for kind,count in ores._count(one["size"],one["density"],-48,64).items():
                self.assertAlmostEqual(count/(rolls[kind]/times),1,delta=.13,msg=(name,kind)); mine[one[kind]]+=count*solid
            for ore,count in ores.expected(name).items(): self.assertAlmostEqual(count,mine[ore])

    def test_parts_never_exceed_the_whole(self):
        for name in ("coal","copper","diamond"):
            whole=sum(ores.expected(name).values()); parts=[sum(ores.expected(name,radius).values()) for radius in (4,8,16,24,56)]
            self.assertEqual(parts,sorted(parts)); self.assertAlmostEqual(parts[-1],whole)

    def test_odds(self):
        chances=ores.odds("overworld")
        self.assertAlmostEqual(sum(chances.values()),1,delta=.02)
        self.assertAlmostEqual(chances["gold"]/chances["copper"],2,places=5)
        self.assertNotIn("dolomite",chances); self.assertIn("dolomite",ores.odds("overworld",200))
        self.assertGreater(ores.odds("overworld",120)["cassiterite"],5*chances["cassiterite"])

    def test_identify(self):
        self.assertEqual(ores.identify({"ruby"})[0][0],"redstone")
        self.assertEqual(ores.identify({"asbestos","copper","iron"})[0][0],"garnettin")
        self.assertLess(ores.identify({"tin"})[0][1],.5)
        self.assertGreater(ores.indicator_smalls("copper",64,34),2)
        self.assertEqual(ores.indicator_smalls("copper",34,64),0)


class Metal(unittest.TestCase):
    def test_yields_by_age(self):
        self.assertEqual(ores.yields("chalcopyrite","stone"),{"copper":1})
        self.assertEqual(ores.yields("chalcopyrite","steam"),{"copper":3})
        self.assertEqual(ores.yields("cassiterite","stone"),{"tin":2})
        self.assertEqual(ores.yields("iron","mv"),{"iron":3})
        self.assertEqual(ores.yields("redstone","lv"),{"redstone":10})
        self.assertEqual(ores.yields("coal","lv"),{"coal":2})
        self.assertEqual(ores.yields("sheldonite","steam"),{"platinum":2} if not ores.load()["ores"]["sheldonite"].get("bricked_furnace") else {"platinum":3})

    def test_routes(self):
        gold=ores.yields("magnetite","lv","mercury")
        self.assertAlmostEqual(gold["iron"],2); self.assertAlmostEqual(gold["gold"],2*.7+2*.1111)
        self.assertAlmostEqual(ores.yields("nickel","lv","mercury")["platinum"],2*.7+2*.1111)
        self.assertAlmostEqual(ores.yields("galena","lv","mercury")["silver"],2*.99+2*.1111)
        with self.assertRaises(ValueError): ores.yields("coal","lv","mercury")
        with self.assertRaises(ValueError): ores.yields("iron","lv","gems")
        with self.assertRaises(KeyError): ores.yields("nothing")
        self.assertGreater(ores.yields("bauxite","hv","thermal")["gallium"],0); self.assertNotIn("gallium",ores.yields("bauxite","lv","thermal"))

    def test_nether_and_fortune(self):
        plain=ores.output({"redstone":100},"lv")["redstone"]
        self.assertAlmostEqual(ores.output({"redstone":100},"lv","nether")["redstone"],2*plain)
        self.assertAlmostEqual(ores.output({"redstone":100},"lv",level=3)["redstone"],2.2*plain)

    def test_sources(self):
        self.assertEqual(ores.sources("tin","stone")[0]["vein"],"garnettin")
        self.assertEqual({one["dimension"] for one in ores.sources("lead","lv")},{"twilight"})
        self.assertEqual(ores.sources("titanium","hv")[0]["dimension"],"moon"); self.assertEqual(ores.sources("titanium","lv"),[])
        self.assertAlmostEqual(ores.gives("ilmenite","titanium","hv"),2/5); self.assertEqual(ores.gives("magnetite","oxygen","mv"),0)
        self.assertEqual(ores.sources("copper","lv")[0]["dimension"],"nether")


class Digging(unittest.TestCase):
    def test_tools(self):
        self.assertAlmostEqual(ores.swing("iron_pickaxe"),8/20+.307)
        self.assertTrue(4000<ores.dig("copper")["per_hour"]<4800)  # Our worker measured 4400.
        self.assertTrue(ores.can_mine("bronze_pickaxe","redstone")); self.assertFalse(ores.can_mine("bronze_pickaxe","redstone",fresh=True)); self.assertTrue(ores.can_mine("iron_pickaxe","redstone",small=True))
        self.assertEqual(ores.best_tool("steam"),"obzinite_hammer"); self.assertEqual(ores.best_tool("steam",["iron_pickaxe","steel_hammer"]),"steel_hammer")
        self.assertLess(ores.dig("coal","steel_hammer")["seconds"],ores.dig("coal","iron_pickaxe")["seconds"]/3)

    def test_miner_reach(self):
        small,large=ores.miner("lv","coal"),ores.miner("hv","coal")
        self.assertLess(small["share"],.3); self.assertGreater(large["share"],.8)
        self.assertEqual((small["radius"],large["radius"],small["chunks"],large["chunks"]),(8,24,4,16))
        self.assertTrue(small["keep_loaded"]); self.assertEqual(small["blocks_per_hour"],450)
        self.assertAlmostEqual(large["items"],large["total"]*2.2)
        plant=ores.miner("plant1","nickel"); self.assertAlmostEqual(plant["items"],plant["total"]*6); self.assertFalse(plant["keep_loaded"]); self.assertEqual(plant["centres"],4)

    def test_plant_spot_covers_four_centres(self):
        for chunk in ((1,1),(-5,4),(-2,-8)):
            x,z=ores.plant_spot(chunk); left,top=(x//16)-3+(x%16>=8),(z//16)-3+(z%16>=8)
            for cx in (chunk[0],chunk[0]+3):
                for cz in (chunk[1],chunk[1]+3): self.assertTrue(ores.is_vein_chunk(cx,cz) and left<cx<left+5 and top<cz<top+5)

    def test_who_digs(self):
        self.assertEqual(ores.worker_or_miner("coal","hv")["who"],"miner")
        self.assertEqual(ores.worker_or_miner("coal","hv",loaded=False)["who"],"worker")
        self.assertEqual(ores.worker_or_miner("coal","hv",urgent=True)["who"],"worker")
        self.assertEqual(ores.worker_or_miner("coal","hv",top=20)["who"],"worker")
        slow=ores.load(); slow["timing"]["setup_miner"]=3600
        with patch.object(ores,"load",return_value=slow): self.assertEqual(ores.worker_or_miner("copper","lv","void_hammer",60,"nether")["who"],"worker")

    def test_going_down(self):
        self.assertEqual(ores.descend(64,24)["ladders"],20); self.assertEqual(ores.descend(100,20,"nether")["way"],"side tunnel")
        steps=ores.prospect((1,1),"steam",["finder"],["redstone"])["steps"]
        self.assertEqual([one["id"] for one in steps],["seen","finder","shaft"]); self.assertEqual(steps[1]["test"],["redstone"]); self.assertEqual(steps[2]["down_to"],8)

    def test_fields(self):
        self.assertEqual(ores.field(15,16),((1,2),(128,256))); self.assertEqual(ores.field(-1,0)[0],(-1,0))


class Trips(unittest.TestCase):
    def setUp(self):
        self.book=ores.Book()
        self.book.found((1,1),"copper"); self.book.found((4,1),"garnettin"); self.book.found((40,40),"copper"); self.book.found((-5,1),"redstone")

    def test_best_goes_by_ore_and_distance(self):
        self.assertEqual(ores.best({"copper":500},self.book,(0,0))["chunk"],(1,1))
        self.assertEqual(ores.best({"copper":500},self.book,(640,640))["chunk"],(40,40))
        self.assertIsNone(ores.best({"lead":10},self.book,(0,0)))
        for _ in range(5): self.book.found((1,1),"copper")  # Seen often is not worth more.
        self.book.dug((1,1),ores.expected("copper"))
        self.assertEqual(ores.best({"copper":500},self.book,(0,0))["chunk"],(40,40))

    def test_weak_tool_leaves_hard_ore(self): self.assertIsNone(ores.best({"redstone":100},self.book,(0,0),"iron_pickaxe"))

    def test_never_two_at_one_vein(self):
        plan=ores.trips({"copper":10**6,"tin":10**6,"redstone":10**6},self.book,{f"w{i}":(i*10,0) for i in range(5)})
        spots=[job["chunk"] for job in plan["jobs"].values()]
        self.assertEqual(len(spots),5); self.assertEqual(len(set(spots)),5)
        self.assertEqual(Counter(job["do"] for job in plan["jobs"].values()),{"dig":4,"prospect":1})
        self.assertEqual(set(plan["missing"]),{"copper","tin","redstone"})

    def test_short_list_sends_one(self):
        plan=ores.trips({"copper":50},self.book,{"a":(0,0),"b":(5,0)})
        self.assertEqual(Counter(job["do"] for job in plan["jobs"].values()),{"dig":1,"prospect":1}); self.assertEqual(plan["missing"],{})
        job=next(job for job in plan["jobs"].values() if job["do"]=="dig"); self.assertAlmostEqual(job["brings"]["copper"],50,delta=2)

    def test_claimed_vein_is_left_alone(self):
        self.assertTrue(self.book.claim((1,1),"a")); self.assertFalse(self.book.claim((1,1),"b"))
        self.assertEqual(ores.trips({"copper":50},self.book,{"b":(0,0)})["jobs"]["b"]["chunk"],(40,40))
        self.assertEqual(ores.trips({"copper":50},self.book,{"a":(0,0)})["jobs"]["a"]["chunk"],(1,1))
        self.book.release("a"); self.assertTrue(self.book.claim((1,1),"b"))

    def test_book_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"veins.json"; book=ores.Book(path,"mirrored")
            book.found((-1,4),"coal",y=50); book.dug((-1,4),{"coal":100}); book.found((1,4),None); book.found((1,1),"gold"); book.exhausted((1,1))
            again=ores.Book(path)
            self.assertEqual(again.pattern,"mirrored"); self.assertEqual(again.veins["overworld",-1,4]["dug"],{"coal":100})
            self.assertEqual(ores.best({"iron":10},again,(0,0)),None)
            self.assertEqual(set(again.known()),{(-1,4),(1,4),(1,1)}); self.assertNotIn((1,1),ores.next_centres(0,0,9,again.known(),"mirrored"))

    def test_wrong_places_are_refused(self):
        with self.assertRaises(ValueError): self.book.found((0,0),"coal")
        with self.assertRaises(ValueError): self.book.found((7,7),"nickel")
        with self.assertRaises(KeyError): self.book.found((7,7),"cheese")


if __name__=="__main__": unittest.main()
