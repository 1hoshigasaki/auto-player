"""Tests for roster.py and tasks.json, with a second small simulation of crop breeding for the hours in the catalogue."""
from collections import Counter
from pathlib import Path
from statistics import median
import json
import random
import re
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import roster
from roster import Refused, Roster, sample, simulate

FILE=HERE.parent/"tasks.json"
DOC=HERE.parents[2]/"docs"/"gtnh-workers.md"
KINDS={"dig":dict(tools=["pick"],slots=20,fills=10,still=6,batch=dict(size=100),minutes=20,goes_with=["look"]),"look":dict(minutes=5,slots=1,goes_with=["look"]),
       "tidy":dict(frees=True,minutes=5),"cook":dict(minutes=10,needs={"stove":1},waits=True,still=8)}
MANAGER=(0,0,0,1,2,3,4)
BY_HAND=(-2,-1,0,1,2)
CYCLE=12.8/60  # Minutes


def points(growth,nutrients,tier):
    """Growth in one cycle, the formula of the wiki."""
    return int((6+growth)*(1+.05*nutrients-.1*tier)) if nutrients>=2*tier else int(max(0,(6+growth)*(1+.2*nutrients-.4*tier)))


def breed(tier,duration,rng,offsets=MANAGER,parents=1,visit=0,sticks=4,nutrients=27):
    """Hours and rounds from 1/1/1 to 31/31/31. The best plants stand free, their neighbours are double sticks, and somebody looks
    every so many minutes. Nutrients of 27 are full water and fertilizer under open sky, without a fitting biome."""
    best,rounds=[(1,1,1)]*parents,0
    ripe=lambda s: -(-.8*duration//points(s[0],nutrients,tier))*CYCLE
    at=ripe(best[0])
    while min(best[0])<31:
        last,kids=0,[]
        for _ in range(sticks):
            wait=1
            while rng.random()>=1/6: wait+=1  # One in three cycles tries, and half of these copy.
            kid=tuple(min(31,max(1,sum(p[i] for p in best)//parents+rng.choice(offsets))) for i in range(3))
            kids.append(kid)
            last=max(last,wait*CYCLE+ripe(kid))
        best=sorted(kids+best,key=lambda s: (sum(s),s),reverse=True)[:parents]
        at,rounds=at+(-(-last//visit)*visit if visit else last),rounds+1
    return at/60,rounds


def breeding_hours(tier,duration,runs=200,**more):
    """The usual case and the one that nine in ten stay below."""
    rows=sorted(breed(tier,duration,random.Random(i),**more)[0] for i in range(runs))
    return round(median(rows),1),round(rows[int(runs*.9)],1)


def team(n=1,**more):
    r=Roster(KINDS,{"stove":1},**more)
    for i in range(n): r.join(f"w{i+1}",tools=("pick",))
    return r


class Assigning(unittest.TestCase):
    def test_priority_then_way(self):
        r=team()
        r.add("look",place=(50,0,0),id="near")
        r.add("look",place=(900,0,0),id="far",priority=1)
        self.assertEqual(r.assign(0)["w1"][0],"far")
        r=team()
        r.add("look",place=(900,0,0),id="far")
        r.add("look",place=(50,0,0),id="near")
        self.assertEqual(r.assign(0)["w1"][0],"near")

    def test_work_behind_it_counts(self):
        r=team(batching=False)
        r.add("look",place=(10,0,0),id="plain")
        r.add("look",place=(20,0,0),id="key")
        r.add("dig",count=100,after=["key"],id="next",minutes=60)
        r.add("dig","b",count=100,after=["next"],id="last",minutes=60)
        self.assertEqual(r.behind(r.tasks["key"]),120)
        self.assertEqual(r.assign(0),{"w1":["key"]})

    def test_nobody_has_the_same_task_or_place(self):
        r=team(3)
        r.add("dig","tin",300,place=(100,0,0))
        got=r.assign(0)
        self.assertEqual(len(got),1)  # Three bags of one vein, but only one worker fits in there.
        r.add("dig","tin",100,place=(500,0,0))
        self.assertEqual(len(r.assign(1)),1)
        taken=[i for w in r.workers.values() for i in w.trip]
        self.assertEqual(len(taken),len(set(taken)))

    def test_machines_are_reserved(self):
        r=team(3)
        for i in range(3): r.add("cook",str(i),id=f"c{i}")
        first=r.assign(0)
        self.assertEqual(len(first),1)
        self.assertEqual(r.why_idle("w2",0) if "w1" in first else r.why_idle("w1",0),Counter({"taken":len(*first.values()),**({"machine in use":3-len(*first.values())} if len(*first.values())<3 else {})}))
        r=team(3)
        r.capacity["stove"]=2
        for i in range(3): r.add("cook",str(i),id=f"c{i}")
        self.assertEqual(len(r.assign(0)),2)

    def test_one_reservation_for_two_free_workers_at_once(self):
        r=team(2,batching=False)
        r.add("cook","a",id="a")
        r.add("cook","b",id="b")
        self.assertEqual(len(r.assign(0)),1)
        for name in r.workers: r.beat(name,5)
        r.deliver(*[(w.name,w.trip[0]) for w in r.workers.values() if w.trip][0],5)
        self.assertEqual(len(r.assign(5)),1)

    def test_specialist_gets_the_only_task_he_can_do(self):
        r=Roster(KINDS)
        r.join("all",tools=("pick",),pos=(0,0,0))
        r.join("plain",pos=(90,0,0))
        r.add("look",id="look",priority=5)
        r.add("dig",count=100,id="dig")
        self.assertEqual(r.assign(0),{"all":["dig"],"plain":["look"]})

    def test_missing_tool_skill_and_bag(self):
        r=Roster(KINDS)
        r.join("bare",slots=10)
        r.add("dig",count=100)
        self.assertEqual(r.why_idle("bare",0),Counter({"no pick":1}))
        r.workers["bare"].tools=("pick",)
        self.assertEqual(r.why_idle("bare",0),Counter({"bag too small":1}))
        r.add("look",skills=["fight"],id="f")
        self.assertEqual(r.why_idle("bare",0)["cannot fight"],1)
        self.assertEqual(r.assign(0),{})

    def test_age_and_time(self):
        r=Roster({"look":dict(ages=["b","c"],minutes=1)},ages=["a","b","c","d"],age="a")
        r.join("w")
        r.add("look",ready=20)
        self.assertEqual(r.why_idle("w",0),Counter({"not ready yet":1}))
        self.assertEqual(r.why_idle("w",20),Counter({"wrong age":1}))
        r.age="c"
        r.beat("w",20)
        self.assertEqual(len(r.assign(20)),1)

    def test_wait_counts_from_the_end_of_the_work_before(self):
        r=team()
        r.add("look","a",id="a")
        r.add("look","b",id="b",after=["a"],wait=30)
        r.assign(0)
        r.beat("w1",7)
        r.deliver("w1","a",7)
        self.assertEqual(r.why_idle("w1",36),Counter({"not ready yet":1}))
        r.beat("w1",37)
        self.assertEqual(r.assign(37),{"w1":["b"]})

    def test_asking_twice_adds_only_the_rest(self):
        r=team()
        a=r.add("dig","tin",100)
        self.assertEqual(r.add("dig","tin",100),a)
        self.assertEqual(len(r.add("dig","tin",150)),2)
        self.assertEqual(sum(t.count for t in r.tasks.values()),150)

    def test_large_orders_become_bags(self):
        r=team()
        ids=r.add("dig","tin",250,id="tin")
        self.assertEqual([r.tasks[i].count for i in ids],[100,100,50])
        self.assertAlmostEqual(r.tasks[ids[2]].work,10)
        for i in ids[:2]: r.tasks[i].state="done"
        self.assertFalse(r.done("tin"))
        r.tasks[ids[2]].state="done"
        self.assertTrue(r.done("tin"))

    def test_wrong_orders_are_refused(self):
        r=team()
        self.assertRaises(Refused,r.add,"dance")
        self.assertRaises(Refused,r.add,"dig",count=0)
        self.assertRaises(Refused,r.add,"look",needs={"stove":2})
        r.add("look",id="x")
        self.assertRaises(Refused,r.add,"look",id="x")


class Trips(unittest.TestCase):
    def test_neighbours_go_along(self):
        r=team()
        r.add("dig","tin",100,place=(800,0,0),id="main",priority=5)
        r.add("look",place=(820,0,40),id="beside")
        r.add("look",place=(-800,0,0),id="behind")
        r.add("cook",id="other kind")
        self.assertEqual(r.assign(0)["w1"],["main","beside"])

    def test_bag_and_time_limit_a_trip(self):
        r=team()
        for i in range(3): r.add("dig",str(i),100,place=(100,0,i),id=f"d{i}")
        self.assertEqual(len(r.assign(0)["w1"]),1)  # 20 slots each, 36 in the bag.
        r=team()
        for i in range(30): r.add("look",str(i),place=(100,0,i))
        trip=r.assign(0)["w1"]
        self.assertEqual(sum(r.tasks[i].work for i in trip),roster.TRIP)

    def test_long_work_does_not_go_along_when_others_wait(self):
        for n in (1,2):
            r=team(n)
            r.add("look","main",place=(100,0,0),id="main",priority=5)
            r.add("look","short",place=(101,0,0),id="short",minutes=9)
            r.add("look","long",place=(102,0,0),id="long",minutes=30)
            r.add("look","after",id="after",after=["main"])
            if n==2: r.workers["w2"].seen=-99  # Not there, so the first one could take everything.
            self.assertEqual(sorted(r.assign(0)["w1"]),["long","main","short"] if n==1 else ["main","short"])

    def test_a_taken_place_does_not_go_along(self):
        r=team(2)
        r.add("dig","tin",200,place=(100,0,0),id="tin",priority=5)
        [first]=r.assign(0)
        r.add("look",place=(110,0,0),id="beside")
        r.workers["w1" if first=="w2" else "w2"].slots=99
        self.assertEqual(list(r.assign(1).values()),[["beside"]])
        self.assertIn("somebody is there",r.why_idle("w1" if first=="w2" else "w2",1))

    def test_free_workers_come_before_longer_trips(self):
        r=team(2)
        r.add("dig","tin",100,place=(800,0,0),id="a")
        r.add("look",place=(820,0,0),id="b")
        self.assertEqual({len(v) for v in r.assign(0).values()},{1})


class Fairness(unittest.TestCase):
    def test_low_priority_is_not_forgotten(self):
        """Every ten minutes something more important arrives, and one worker does one task in ten minutes."""
        r=team(batching=False)
        r.add("look","dull",place=(100,0,0),id="dull",priority=0)
        for i in range(60):
            r.add("look","new",id=f"n{i}",priority=8)
            [[id]]=r.assign(10*i).values()
            if id=="dull": break
            r.beat("w1",10*i+10)
            r.deliver("w1",id,10*i+10)
        self.assertEqual(id,"dull")
        self.assertGreater(i,2)
        self.assertLessEqual(10*i,roster.STARVED)

    def test_urgent_still_goes_first(self):
        r=team()
        r.add("look",id="old")
        r.assign(0)
        r=team()
        r.add("look",id="old")
        r.tasks["old"].since=0
        r.workers["w1"].seen=999
        r.add("tidy",id="fire",priority=9)
        self.assertEqual(r.assign(1000)["w1"],["fire"])


class Storage(unittest.TestCase):
    def test_full_storage_stops_what_fills_it(self):
        r=team(2)
        r.add("dig",count=100,id="dig",priority=8)
        r.storage(5,100)
        self.assertEqual(r.assign(0),{})
        self.assertEqual(r.why_idle("w1",0),Counter({"storage is full":1}))
        self.assertEqual([e["event"] for e in r.check(0)],["storage is full"])
        r.add("tidy",id="tidy")
        self.assertEqual(list(r.assign(0).values()),[["tidy"]])
        self.assertEqual(r.check(0),[])
        r.storage(20,100)  # Between the limits it stays closed.
        self.assertEqual(r.assign(1),{})
        r.storage(30,100)
        self.assertEqual(list(r.assign(1).values()),[["dig"]])

    def test_room_is_promised_only_once(self):
        r=team(3)
        for i in range(3): r.add("dig",str(i),100,place=(100*i,0,0))
        r.storage(25,60)
        self.assertEqual(len(r.assign(0)),2)  # 10 slots each.
        self.assertEqual(len(r.assign(1)),0)

    def test_simulated_storage_never_overflows(self):
        r=team(3)
        for i in range(12): r.add("dig",str(i),100,place=(100*i,0,0))
        r.storage(40,60)
        seen=[]
        keep=r.storage
        r.storage=lambda free,total: (seen.append(free),keep(free,total))
        d=simulate(r,drain=.5)
        self.assertEqual(d["left"],0)
        self.assertGreaterEqual(min(seen),0)


class Trouble(unittest.TestCase):
    def go(self,r,until,since=0,**more):
        """Beats and checks for each half minute."""
        events=[]
        for i in range(since*2,until*2):
            r.beat("w1",i/2,**{k:v(i/2) for k,v in more.items()})
            events+=[(e["event"],i/2) for e in r.check(i/2)]
        return events

    def test_escalation(self):
        r=team(2)
        r.add("dig",count=100,place=(0,0,0),id="t")
        r.workers["w2"].pos=(9999,0,0)
        self.assertEqual(r.assign(0),{"w1":["t"]})
        found=[]
        for i in range(80):
            for name in ("w1","w2"): r.beat(name,i/2,pos=(1,0,1),action="dig") if name=="w1" else r.beat(name,i/2)
            found+=[e for e in r.check(i/2) if e["event"]!="idle"]
            r.assign(i/2)
        self.assertEqual([e["event"] for e in found[:3]],["retry","other way","given back"])
        self.assertEqual(found[0]["why"],"stands in the same place")
        # The other one took it at once and says nothing of what it gains, so it ends with the lead.
        self.assertEqual(found[-1]["event"],"tell the lead")
        self.assertEqual(found[-1]["tried"],["w1","w2"])
        self.assertEqual(r.tasks["t"].state,"parked")
        self.assertEqual(r.assign(50),{})
        r.reopen("t")
        self.assertEqual(r.tasks["t"].state,"open")

    def test_two_failures_are_enough(self):
        r=team(3)
        r.add("dig",count=100,id="t")
        events=[]
        for at in (0,1):
            [name]=[n for n,ids in r.assign(at).items() if ids==["t"]]
            events.append(r.give_back(name,"t",at,"no way")["event"])
        self.assertEqual(events,["given back","tell the lead"])
        self.assertEqual(r.assign(2),{})

    def test_alone_goes_to_the_lead(self):
        r=team()
        r.add("dig",count=100,id="t")
        r.assign(0)
        self.assertEqual([e for e,_ in self.go(r,12,pos=lambda t:(0,0,0),action=lambda t:"dig")],["retry","other way","tell the lead"])

    def test_worker_hears_what_to_do(self):
        r=team()
        r.add("dig",count=100,id="t")
        r.assign(0)
        heard=[o["do"] for i in range(24) for o in [*r.beat("w1",i/2,pos=(0,0,0)),*(r.check(i/2) and [])]]
        self.assertEqual(heard[:2],["retry","other way"])
        self.assertEqual(heard[-1],"drop")

    def test_walking_in_circles(self):
        r=team()
        r.add("dig",count=100,place=(400,0,0),id="t")
        r.assign(0)
        ring=[(0,0,0),(40,0,0),(40,0,40),(0,0,40)]
        events=self.go(r,9,pos=lambda t: ring[int(t*2)%4])
        self.assertEqual(events[0][0],"retry")
        self.assertLess(events[0][1],7)

    def test_two_goals_in_turn_are_no_progress(self):
        r=team()
        r.add("dig",count=100,place=(400,0,0),id="t")
        r.assign(0)
        spots=[(0,0,0),(60,0,0)]
        events=self.go(r,20,pos=lambda t: spots[int(t*2)%2],to=lambda t: spots[(int(t*2)+1)%2])
        self.assertIn("tell the lead",[e for e,_ in events])

    def test_goods_in_and_out_of_a_chest_are_no_progress(self):
        r=team()
        r.add("dig",count=100,id="t")
        r.assign(0)
        events=self.go(r,40,made=lambda t: 5+int(t*2)%2,pos=lambda t:(int(t*2)*9%200,0,0))
        self.assertEqual(events[-1][0],"tell the lead")

    def test_real_work_is_left_alone(self):
        r=team()
        r.add("dig",count=100,place=(3000,0,0),id="t",minutes=30)
        r.assign(0)
        walk=lambda t:(min(3000,250*t),0,0)
        self.assertEqual(self.go(r,40,pos=walk,made=lambda t: max(0,int(t-12)),action=lambda t:"dig"),[])

    def test_waiting_at_a_machine_is_allowed(self):
        r=team()
        r.add("cook",id="c")
        r.assign(0)
        self.assertEqual(self.go(r,7,pos=lambda t:(0,0,0)),[])
        self.assertEqual(self.go(r,10,since=7,pos=lambda t:(0,0,0))[0],("retry",8))

    def test_progress_starts_the_ladder_again(self):
        r=team()
        r.add("dig",count=100,id="t",minutes=500)
        r.assign(0)
        self.assertEqual(self.go(r,5,pos=lambda t:(0,0,0))[0][0],"retry")
        self.go(r,6,since=5,made=lambda t:1)
        self.assertEqual(self.go(r,11,since=6,made=lambda t:1,pos=lambda t:(0,0,0))[0][0],"retry")

    def test_silent_worker_is_replaced(self):
        r=team(2)
        r.add("dig",count=100,place=(100,0,0),id="t")
        [name]=r.assign(0)
        other="w2" if name=="w1" else "w1"
        r.deliver(name,"t",2,40)
        for i in range(12): r.beat(other,i/2)
        events=[e for e in r.check(6) if e["event"]=="handed over"]
        self.assertEqual((events[0]["worker"],events[0]["tasks"]),(name,["t"]))
        self.assertEqual(r.assign(6),{other:["t"]})
        self.assertAlmostEqual(r.tasks["t"].work,12)  # Only the rest.
        self.assertEqual(r.beat(name,7),[dict(do="drop",task="t")])
        self.assertFalse(r.deliver(name,"t",7))  # Not its task any more.
        self.assertTrue(r.deliver(name,"t",7,60))  # But goods are goods.
        self.assertEqual(r.tasks["t"].state,"done")
        self.assertEqual(r.beat(other,8),[dict(do="drop",task="t")])
        self.assertEqual(r.workers[other].trip,[])

    def test_idle_worker_says_why(self):
        r=team()
        r.add("dig",count=100,after=["never"])
        r.assign(0)
        r.beat("w1",5)
        self.assertEqual(r.check(5),[dict(event="idle",worker="w1",why={"waits for other work":1})])

    def test_restart(self):
        r=team(2)
        r.add("dig","tin",300,place=(1,2,3),id="t")
        r.add("cook",id="c")
        r.assign(0)
        r.storage(5,100)
        new=team(0)
        new.load(r.dump())
        self.assertEqual(new.dump(),r.dump())
        self.assertEqual(new.used(),r.used())
        self.assertEqual(new.assign(1),r.assign(1))


class Background(unittest.TestCase):
    def test_only_for_somebody_with_nothing_else(self):
        r=Roster({"real":{},"spare":{"background":True,"goes_with":["real"]}})
        r.join("a")
        r.add("spare",id="s",priority=8)
        r.add("real",id="x")
        self.assertEqual(r.assign(0),{"a":["x"]})
        r.join("b")
        self.assertEqual(r.assign(0),{"b":["s"]})


class Catalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads(FILE.read_text(encoding="utf-8"))
        cls.table=roster.table(cls.data)

    def test_every_kind_is_complete(self):
        kinds,ages=self.data["kinds"],self.data["ages"]
        for name,k in kinds.items():
            with self.subTest(name):
                for key in ("title","inputs","food","armour","steps","done","progress","danger","goes_with","sources","notes"): self.assertTrue(k[key],key)
                for key in ("tools","minutes","still","batch"): self.assertIn(key,k)
                self.assertLessEqual(ages.index(k["ages"][0]),ages.index(k["ages"][-1]))
                self.assertEqual([g for g in k["goes_with"] if g not in kinds],[])
                self.assertTrue(all(d["what"] and d["do"] for d in k["danger"]))
                self.assertTrue(all(s.startswith("https://") for s in k["sources"]))
                self.assertLessEqual(k.get("slots",0),36)
                for v in (k["minutes"],k["still"],k["batch"]["size"]): self.assertTrue(v["value"]>0 and (v["verified"] is False or v.get("link")))

    def test_the_target_depends_on_the_version(self):
        v=self.data["kinds"]["crop_breeding"]["versions"]
        self.assertEqual(v["2.9"]["target"],dict(growth=31,gain=31,resistance=31))
        self.assertEqual(v["2.8"]["target"]["resistance"],0)

    def test_growth_formula_against_the_table_of_the_wiki(self):
        for growth,nutrients,tier,cycle in ((1,5,1,8),(31,5,4,14),(16,17,9,17),(31,41,8,83),(31,55,16,79),(1,5,5,0)):
            self.assertEqual(points(growth,nutrients,tier),cycle)

    def test_breeding_hours(self):
        rows=self.data["kinds"]["crop_breeding"]["hours"]
        self.assertGreaterEqual(len(rows),4)
        for row in rows:
            usual,most=breeding_hours(row["tier"],row["points"],visit=15)
            self.assertEqual([usual,most],row["manager_hours"],row["crop"])
        rounds=median(breed(1,1000,random.Random(i))[1] for i in range(100))
        self.assertEqual(rounds,self.data["kinds"]["crop_breeding"]["visits"]["rounds"]["value"])

    def test_by_hand_takes_much_longer(self):
        hand=self.data["kinds"]["crop_breeding"]["by_hand"]
        rows=[breed(hand["tier"],hand["points"],random.Random(i),BY_HAND,2,15) for i in range(200)]
        self.assertEqual((round(median(h for h,_ in rows),1),median(n for _,n in rows)),(hand["hours"],hand["rounds"]))

    def test_one_parent_without_a_manager_never_gets_better(self):
        o=self.data["kinds"]["crop_breeding"]["breeding"]["offsets"]
        self.assertEqual(max(o["medium_one_parent"]+o["low_one_parent"]),0)
        self.assertEqual(tuple(o["manager"]),MANAGER)
        self.assertEqual(tuple(o["medium_two_parents"]),BY_HAND)

    def test_sample_board_is_done_in_order(self):
        for n in (1,5):
            r=sample(self.data,n)
            d=simulate(r)
            self.assertEqual(d["left"],0)
            self.assertEqual([e for e in d["events"] if e["event"]!="idle"],[])

    def test_more_workers_are_faster_but_less_busy(self):
        rows=self.table
        self.assertEqual([r["workers"] for r in rows],[1,2,3,5])
        hours=[r["hours"] for r in rows]
        self.assertEqual(hours,sorted(hours,reverse=True))
        self.assertGreater(rows[1]["faster"],1.6)
        self.assertGreater(rows[2]["faster"],rows[1]["faster"]+.3)
        for r in rows: self.assertLessEqual(r["faster"],r["workers"]*1.05)
        self.assertLess(rows[3]["faster"]/5,rows[2]["faster"]/3)

    def test_neighbours_on_one_trip_save_time(self):
        for r in self.table:
            self.assertLess(r["trips"],r["single_trips"])
            self.assertLessEqual(r["hours"],r["single_hours"])
        self.assertLess(self.table[0]["hours"],self.table[0]["single_hours"])

    def test_a_worker_that_vanishes_costs_time_but_no_task(self):
        r=sample(self.data,3)
        d=simulate(r,silent={"worker-2":100})
        self.assertEqual(d["left"],0)
        self.assertTrue(any(e["event"]=="handed over" and e["worker"]=="worker-2" for e in d["events"]))
        self.assertGreater(d["minutes"],simulate(sample(self.data,3))["minutes"])

    def test_the_document_shows_these_results(self):
        rows=re.findall(r"^\| (\d) \| ([\d.]+) \| ([\d.]+) \| (\d+)% \| (\d+) \| ([\d.]+) \| (\d+) \|$",DOC.read_text(encoding="utf-8"),re.M)
        self.assertEqual([[float(x) for x in r] for r in rows],[[float(x) for x in r.values()] for r in self.table])
        for c in self.data["kinds"]["crop_breeding"]["hours"]: self.assertIn("| {} | {} | {}, {} |".format(c["crop"].capitalize(),c["tier"],*c["manager_hours"]),DOC.read_text(encoding="utf-8"))


class Later(unittest.TestCase):
    def board(self): r=roster.Roster(); r.join("a"); r.join("b"); return r
    def test_finished_work_leaves_the_board_and_still_counts(self):
        r=self.board(); r.add("k","x",id="one",minutes=5); r.add("k","y",id="two",after=("one",)); r.assign(0); r.deliver(r.tasks["one"].by,"one",6)
        self.assertEqual(r.prune(10),set()); self.assertEqual(r.prune(70),{"one"})
        self.assertTrue(r.done("one")); self.assertEqual(r.finished("one"),6); self.assertTrue(r.available(r.tasks["two"],70))
        with self.assertRaises(roster.Refused): r.add("k","x",id="one")
        s=self.board(); s.load(r.dump()); self.assertTrue(s.done("one"))
    def test_only_one_worker_and_a_reason_to_wait(self):
        r=self.board(); [i]=r.add("k","armor of a",only="a"); t=r.tasks[i]
        self.assertEqual(r.why_not(t,r.workers["b"],0),"belongs to somebody else"); self.assertEqual(r.why_not(t,r.workers["a"],0),"")
        r.hold=lambda t,w: "no air"; self.assertEqual(r.why_not(t,r.workers["a"],0),"no air")

if __name__=="__main__": unittest.main()
