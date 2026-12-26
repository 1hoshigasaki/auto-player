from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import runner
import smelting
from foundry import capacity, construction_seconds
from planner import FURNACE, Factory, Graph
from progress import Progress
from runner import Blocked, Driver, Halt
from test_production import Clock, GOETHITE, IRON, RECIPES, Sim, STONE_PICK


class Bank(Sim):
    def __init__(self,clock):
        super().__init__(clock,{GOETHITE:48,STONE_PICK:1,"minecraft:coal":12,FURNACE:6})
        self.lanes={}
        self.pos=[0,64,0]

    def survey(self,a):
        return dict(site=dict(stand=[0,64,0],facing="north"))

    def state(self):
        s=super().state()
        s["world"],s["pos"]=runner.TEST_WORLD,list(self.pos)
        s["nearby"].extend(dict(block=FURNACE,pos=list(k)) for k in self.lanes)
        return s

    def submit(self,action,session="",**a):
        pos=tuple(a.get(k) for k in "xyz")
        if action=="place":
            assert pos not in self.lanes and self.bag[FURNACE]
            self.bag[FURNACE]-=1
            child=Sim(self.clock,{})
            child.bag=self.bag
            self.lanes[pos]=child
            self.receipt=dict(action=action,ok=True,time=self.clock.now,data=dict(pos=list(pos)))
        elif pos in self.lanes:
            lane=self.lanes[pos]
            lane.submit(action,session,**a)
            self.receipt=lane.receipt
        elif action=="return":
            self.pos=list(pos)
            self.events.insert(0,dict(time=self.clock.now,text=f"Returning to {pos}"))
        else: super().submit(action,session,**a)


class SmeltingTests(TestCase):
    def setUp(self):
        self.clock=Clock()
        self.world=Bank(self.clock)
        self.folder=TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for p in (patch.object(runner,"time",self.clock),patch.object(smelting,"time",self.clock),patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def open(self,budget=100):
        f=Factory(Graph(dict(recipes=RECIPES)),Driver(self.world,budget))
        f.home=[0,64,0]
        return Progress(f,Path(self.folder.name)/"save.json",kilns=6)

    def test_parallel_loads(self):
        start=self.clock.now
        self.open().factory.ensure(IRON,48)
        self.assertLess(self.clock.now-start,135)
        self.assertEqual(self.world.bag[IRON],48)
        self.assertEqual(self.world.bag[GOETHITE],0)
        self.assertEqual(len(self.world.lanes),6)

    def test_a_load_is_left_alone_and_collected_later(self):
        """Copper kept the bot at the furnaces for 100 seconds at a time, while a machine had long been done."""
        route=self.open()
        r=next(iter(route.factory.graph.options(IRON,self.world.bag,{})))
        start,ore=self.clock.now,self.world.bag[GOETHITE]
        self.assertTrue(route.smeltery.process(r,IRON,48,(),leave=True))
        self.assertLess(self.clock.now-start,40)  # With building the furnaces. Cooking takes 80.
        self.assertEqual((self.world.bag[IRON],self.world.bag[GOETHITE],route.owned()[IRON]),(0,ore-48,48))
        route.smeltery.collect()
        self.assertEqual(self.world.bag[IRON],0)  # Not done yet, and nobody needs it.
        self.clock.now=route.data["pot"]["due"]
        route.smeltery.collect()
        self.assertEqual((self.world.bag[IRON],route.data["pot"],route.owned()[IRON]),(48,None,48))

    def test_metal_from_a_load_that_is_needed_early(self):
        route=self.open()
        r=next(iter(route.factory.graph.options(IRON,self.world.bag,{})))
        route.smeltery.process(r,IRON,48,(),leave=True)
        self.clock.now+=70
        route.smeltery.collect(IRON)
        self.assertEqual(self.world.bag[IRON]+self.world.bag[GOETHITE],48)
        self.assertGreater(self.world.bag[IRON],20)
        route.factory.ensure(IRON,48)
        self.assertEqual(self.world.bag[IRON],48)

    def test_works_from_the_other_side_when_the_spot_is_built_over(self):
        route=self.open()
        row=[[-70,y,z] for y in (64,65) for z in (12,14,13)]
        route.data["smeltery2"]=dict(stand=[-72,64,13],positions=row,built=6,placing=None,pending=None)
        went=[]
        def walk(pos,recover=False):
            if pos==[-72,64,13]: raise Blocked("Walk failed")
            went.append(pos)
        with patch.object(route.driver,"walk",walk): route.smeltery.visit(route.data["smeltery2"])
        self.assertEqual(went,[[-68,64,13]])
        self.assertEqual(route.data["smeltery2"]["stand"],[-68,64,13])

    def test_a_blast_furnace_leaves_working_spots_free(self):
        route=self.open()
        route.data["smeltery2"]=dict(stand=[-72,64,13])
        self.assertTrue(route.blocks_way(dict(stand=[-72,64,10],back=[-72,64,11],facing="south")))
        self.assertFalse(route.blocks_way(dict(stand=[-80,64,10],back=[-80,64,11],facing="south")))

    def test_second_bank_for_a_big_load(self):
        self.world.bag.update({GOETHITE:144,FURNACE:6,"minecraft:coal":20})
        survey=self.world.survey
        self.world.survey=lambda a: dict(site=dict(stand=[0,64,10],facing="south")) if self.world.lanes else survey(a)
        f=Factory(Graph(dict(recipes=RECIPES)),Driver(self.world,300))
        f.home=[0,64,0]
        route=Progress(f,Path(self.folder.name)/"save.json",kilns=12)
        start=self.clock.now
        f.ensure(IRON,192)
        self.assertEqual(self.world.bag[IRON],192)
        self.assertEqual(len(self.world.lanes),12)
        self.assertEqual(len(route.smeltery.positions()),12)
        self.assertLess(self.clock.now-start,330)  # One furnace takes 1920 seconds.

    def test_capacity_follows_cost_demand_and_supply(self):
        from test_progress import RECIPES as early
        build=construction_seconds(Graph(dict(recipes=early)),6,{})
        self.assertGreaterEqual(build,3960/6+132*8)
        self.assertEqual(capacity(28,1,4,90,build),1)
        self.assertEqual(capacity(100,1,4,90,build),2)
        self.assertEqual(capacity(500,1,4,90,build),4)
        self.assertEqual(capacity(500,1,4,90,build,97),1)
        self.assertEqual(capacity(1,3,2,90,build),3)

    def test_restart_after_loading_two_furnaces(self):
        with self.assertRaisesRegex(Halt,"budget"): self.open(10).factory.ensure(IRON,48)
        self.clock.now+=24
        resumed=self.open()
        resumed.smeltery.recover()
        self.assertEqual(self.world.bag[IRON]+self.world.bag[GOETHITE],48)
        resumed.factory.ensure(IRON,48)
        self.assertEqual(self.world.bag[IRON],48)
        self.assertEqual(len(self.world.lanes),6)
