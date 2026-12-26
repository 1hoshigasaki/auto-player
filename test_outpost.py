"""Tests for the miners outside of the base."""
from collections import Counter
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import outpost
import works
from oil import NAPHTHA
from outpost import CRATE, GENERATOR, MINER, Outposts, collect


class World:
    """Blocks are placed without looking at the way there."""
    def __init__(self):
        self.features={"anchor","liquids"}
        self.blocks,self.done,self.bag,self.box,self.tank={},[],Counter(),Counter(),0
        self.meanwhile,self.open=None,True
        self.works=True
        self.corner=[-186,70,6]
    def state(self): return dict(pos=[0,64,0],items=[])
    def hop(self,x,z): self.done.append(("hop",x,z))
    def outside(self): return self.open
    def surface(self): self.done.append(("surface",))
    def walk(self,pos,recover=False): self.done.append(("walk",*pos))
    def do(self,action,**a):
        self.done.append((action,a))
        if action=="probe": return dict(top=[a["x"],71,a["z"]])
        if action=="plot": return dict(corner=self.corner) if self.corner else {}
        if action=="gaps": return dict(missing=0 if any(d[0]=="platform" for d in self.done) else 25,above=0)
        if action=="anchor": return dict(problem="",most=25)
        if action=="place":
            assert self.bag[a["item"]]>0,a
            self.bag[a["item"]]-=1
            self.blocks[a["x"],a["y"],a["z"]]=a["item"]
        return {}
    def port(self,action,pos,side="up",item=None,slot=None,count=0):
        block=self.blocks[tuple(pos)]
        self.done.append((action,block,side))
        if action=="fill": self.tank+=8000
        if action!="inspect": return {}
        if block==works.DRUM: return dict(tanks=[dict(fluid=NAPHTHA,amount=self.tank)])
        if block==CRATE: return dict(items=[dict(item=i,count=n) for i,n in self.box.items() if n])
        return dict(getStatus="WORKING" if self.works else "IDLE",items=[],isDone="false",getEnergyStored=9)
    def transfer(self,action,pos,side,item,n):
        assert n<=min(64,self.box[item])
        self.box[item]-=n
        self.bag[item]+=n


def team(world,sites):
    data=dict(sites=sites,oil=dict(clean=True))
    def ensure(item,n=1,*_): world.bag[item]=max(n,world.bag[item])
    route=SimpleNamespace(data=data,driver=world,keep=lambda **a: data.update(a),go_home=lambda: None,rock=lambda: 64,
        crew=SimpleNamespace(data=dict(tasks=[dict(item="gtceu:raw_ruby")]),workers=lambda: {"1":data.get("worker",{})}),
        plant=SimpleNamespace(block_at=lambda p: world.blocks.get(tuple(p))),log=SimpleNamespace(desk=None,event=lambda *a,**k: world.done.append((a,k))),
        oil=SimpleNamespace(data=data["oil"],pick=lambda f: None,drums=lambda f: [dict(item=works.DRUM,slot=1,amount=8000)]),
        factory=SimpleNamespace(graph=SimpleNamespace(by_item={}),outlook=Counter(),home=[-98,64,22],ensure=ensure,stock=lambda: world.bag,batch=lambda goals: [ensure(*g) for g in goals.items()]))
    return Outposts(route)


def seam(block,x,y,z): return dict(block=block,pos=[x,y,z],kind="section")
RUBY=[seam("gtceu:deepslate_ruby_ore",-184,-24,8),seam("gtceu:deepslate_ruby_ore",-184,-40,8)]


class TestOutposts(TestCase):
    def setUp(self):
        p=patch("outpost.WANT",3)  # Several of them, whatever this pack is set to.
        p.start()
        self.addCleanup(p.stop)

    def test_the_ore_that_is_missing_decides_where(self):
        posts=team(World(),[*RUBY,*(seam("gtceu:opal_ore",-184,y,40) for y in range(0,80,16)),seam("gtceu:ruby_ore",-98,0,22),seam("gtceu:ruby_ore",-900,0,22)])
        rows=posts.columns()
        self.assertEqual([r[1] for r in rows],[(-12,0),(-12,2)])  # Neither under the base nor far away.
        self.assertEqual(rows[0][2],["gtceu:raw_ruby"])

    def test_what_a_miner_digs_already_counts_for_little(self):
        coal=seam("gtceu:coal_ore",-184,0,72)
        iron=lambda z: [seam(f"gtceu:{k}_ore",-184,0,z) for k in ("hematite","goethite","yellow_limonite","magnetite")]
        posts=team(World(),[*iron(8),*iron(40),coal])
        posts.factory.outlook["gtceu:raw_coal"]=300
        posts.route.data["outposts"]=[dict(id=1,chunk=[-12,0],done=True,proven=True,ores=["gtceu:raw_hematite","gtceu:raw_goethite","gtceu:raw_yellow_limonite","gtceu:raw_magnetite"]),
                                      dict(id=2,chunk=[-12,2],ores=[])]
        built=[]
        with patch.object(posts,"raise_one",lambda post: (built.append(post["chunk"]),posts.change(post,done=True,corner=[0,0,0]))),patch.object(posts,"able",lambda: True):
            posts.build()
        self.assertEqual(built[0],[-12,4])

    def test_one_is_built_and_runs_before_the_next_ones(self):
        w=World()
        posts=team(w,[*RUBY,seam("gtceu:ruby_ore",-184,0,72)])
        posts.build()
        self.assertEqual({tuple(p):b for p,b in w.blocks.items()},{(-184,71,8):MINER,(-185,71,8):GENERATOR,(-183,71,8):CRATE,(-185,72,8):works.DRUM})
        for step in (("face",GENERATOR,"east"),("output_items",MINER,"east"),("output_fluids",works.DRUM,"down")): self.assertIn(step,w.done)
        self.assertEqual((len(posts.standing()),posts.ready()),(1,True))
        posts.build()  # Asked again after a restart.
        self.assertEqual(len(posts.all),1)
        posts.route.data["worker"]=dict(posts={"1":dict(t=1,left=0,empty=False)})
        self.assertFalse(posts.ready())  # A worker was there.

    def test_the_miner_gets_its_fuel_right_from_the_washer(self):
        w=World()
        posts=team(w,RUBY)
        rows,oil=[],posts.route.oil
        oil.drums,oil.ample,oil.level=lambda f: rows,lambda: ((0,0,0),(0,0,0)),lambda *a: (NAPHTHA,0)
        oil.feed,oil.wash=lambda: 0,lambda: rows.append(dict(item=works.DRUM,slot=1,amount=12000))
        posts.fetch_fuel()
        self.assertEqual(len(rows),1)

    def test_without_oil_the_bot_fetches_some_once(self):
        """All drums were empty, and it walked from one to the other for ten minutes."""
        posts=team(World(),RUBY)
        crude,rows,trips,oil=[0],[],[],posts.route.oil
        oil.drums,oil.ample,oil.level=lambda f: rows if f==NAPHTHA else [],lambda: ((0,0,0),(0,0,0)),lambda *a: (NAPHTHA,0)
        oil.feed,oil.crude=lambda: 0,lambda: crude[0]
        oil.wash=lambda: 1760 if not crude[0] else rows.append(dict(item=works.DRUM,slot=1,amount=12000)) or 0
        oil.trip=lambda: (trips.append(1),crude.__setitem__(0,64000))
        posts.fetch_fuel()
        self.assertEqual((len(trips),len(rows)),(1,1))

    def test_an_interruption_does_not_place_anything_twice(self):
        w=World()
        w.works=False
        posts=team(w,RUBY)
        with patch.object(outpost.time,"sleep"),self.assertRaisesRegex(outpost.Blocked,"does not start"): posts.build()
        w.works=True
        w.bag.clear()
        posts.build()
        self.assertEqual((len(w.blocks),len(posts.standing()),len(posts.all)),(4,1,1))

    def test_it_looks_for_ground_from_above_and_not_from_a_cave(self):
        w=World()
        w.open=False
        team(w,RUBY).build()
        names=[d[0] for d in w.done]
        self.assertLess(names.index("surface"),names.index("plot"))
        self.assertLess(w.done.index(("walk",-184,71,8)),names.index("plot"))

    def test_another_place_when_there_is_no_open_ground(self):
        w=World()
        w.corner=[-150,70,6]
        posts=team(w,RUBY)
        posts.build()
        self.assertEqual((posts.all,posts.route.data["no_miner"],posts.ready()),([],[[-12,0]],True))

    def test_the_board_sends_someone_when_the_crate_is_worth_it(self):
        posts=team(World(),RUBY)
        posts.build()
        post,now=posts.standing()[0],outpost.time.time()
        with patch.object(outpost.time,"time",lambda: now+200*8): self.assertEqual(posts.tasks(set()),[])
        with patch.object(outpost.time,"time",lambda: now+400*8):
            self.assertEqual(posts.tasks(set())[0]["post"],1)  # The first one is looked at early.
            self.assertEqual(posts.tasks({"gtceu:raw_ruby"})[0]["post"],1)
            posts.route.data["worker"]=dict(posts={"1":dict(t=now+390*8,left=0,empty=False)})
            self.assertEqual(posts.tasks({"gtceu:raw_ruby"}),[])
        self.assertTrue(posts.standing()[0]["proven"])
        self.assertEqual(posts.thirsty(),[])
        with patch.object(outpost.time,"time",lambda: now+20000): self.assertEqual(posts.thirsty(),[posts.standing()[0]])
        posts.route.data["worker"]=dict(posts={"1":dict(t=now,left=0,empty=True)})
        with patch.object(outpost.time,"time",lambda: now+20000): self.assertEqual((posts.thirsty(),posts.tasks(set())),([],[]))

    def test_a_worker_takes_what_fits_and_tells_the_rest(self):
        w=World()
        posts=team(w,RUBY)
        posts.build()
        w.box=Counter({"gtceu:raw_ruby":200,"gtceu:raw_opal":30})
        kept={}
        worker=SimpleNamespace(driver=w,boss=lambda: posts.route.data,data={},keep=lambda **a: kept.update(a),slots=lambda: 30+sum(-(-n//64) for i,n in w.bag.items() if "raw" in i))
        collect(worker,dict(post=1))
        self.assertEqual((kept["posts"]["1"]["left"],w.box["gtceu:raw_opal"]),(30,30))
        with self.assertRaises(outpost.Blocked): collect(worker,dict(post=9))


class TestChecklist(TestCase):
    def test_what_the_age_lacks_comes_before_the_way_to_the_next_one(self):
        from agenda import Agenda
        said,data=[],dict(world="w")
        route=SimpleNamespace(data=data,keep=lambda **a: data.update(a),beyond=lambda t: True,plant=SimpleNamespace(ready=lambda k: True),
            outposts=SimpleNamespace(standing=lambda: []),log=SimpleNamespace(event=lambda k,text: said.append(text)),chief=SimpleNamespace(pick=lambda q,options,c: options[0][0]))
        agenda=Agenda(route)
        task=lambda name,**more: dict(name=name,tier="mv",after=[],done=lambda: False,work=lambda: None,why="",**more)
        agenda.tasks=lambda: iter([task("mv_distillery"),task("ore miners",fills=("lv/miner",))])
        with patch("library.standing",return_value={"gtceu:coke_oven":1}):
            agenda.plan()
            agenda.plan()
        self.assertEqual(agenda.order,["ore miners","mv_distillery"])
        self.assertEqual(len(said),1)  # Not again before something changed.
        self.assertIn("First miner on a vein (lv)",said[0])
        with patch("library.standing",side_effect=OSError("gone")): agenda.plan()
        self.assertEqual(agenda.order,["mv_distillery","ore miners"])
