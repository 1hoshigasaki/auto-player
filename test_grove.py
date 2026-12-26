"""The tree farm on its dirt floor."""
from collections import Counter
from types import SimpleNamespace as N
from unittest import TestCase
from unittest.mock import patch

import grove
from planner import HOMEGROWN
from runner import Blocked


class Farm:
    """A field that turns dirt into floor. Turf gives one dirt each."""
    def __init__(self,saplings=5,corners=((-40,65,0),)):
        self.bag,self.pos=Counter({grove.SAPLING:saplings,"gtceu:iron_spade":1}),[0,64,0]
        self.data=dict(home=[-98,64,22],lawn=[-72,64,18],grove=[-61,65,11],platform=dict(corner=[-107,63,11],size=16,done=True),
                       stations={"g:press":dict(pos=[-71,65,19])},boilers={"g:a":[-68,64,10]})
        self.corners,self.floor,self.planted,self.taken,self.sent,self.quarrying=list(corners),0,[],[],[],False
        self.factory=N(stock=lambda: self.bag,ensure=lambda i,n=1: None,crowded=lambda: False,shovel="gtceu:iron_spade",shun=lambda *a: self.shunned.append(a),home=[-98,64,22])
        self.driver=N(features={"grove","soil"},state=lambda: dict(dimension="minecraft:overworld"),do=self.do,hop=self.hop,walk=lambda p,recover=False: self.hop(p[0],p[2]))
        self.logs,self.shunned={},[]
        self.log=N(event=lambda *a,**k: None)
        self.tidy=lambda *a: None
        self.park,self.unpark=lambda: {},lambda parked: None
        self.fetch=lambda *a: None
        self.go_home=lambda: None
        self.owned=lambda: self.bag
        self.grove=grove.Grove(self)

    def keep(self,**k): self.data.update(k)
    def hop(self,x,z): self.pos=[x,64,z]
    def do(self,action,**a):
        self.sent.append(action)
        if action=="plot": return dict(corner=list(self.corners.pop(0)))
        if action=="gaps":
            assert a["side"]=="down" and self.quarrying
            return dict(missing=256-self.floor,above=0)
        if action=="mine":
            if a["block"]==grove.LOG:
                assert self.driver.leash==grove.LEASH
                raise Blocked("Mining search exceeded 32 blocks")
            assert a["block"]==grove.TURF and self.pos[0]>0,self.pos  # Beyond the farm, seen from home.
            self.bag[grove.DIRT]+=a["count"]
        if action=="platform":
            n=min(self.bag[grove.DIRT],256-self.floor)
            self.floor+=n
            self.bag[grove.DIRT]-=n
        if action=="grove": return dict(logs=self.logs,saplings={},spots=[],site=[],taken=self.taken)
        if action=="place":
            self.bag[a["item"]]-=1
            self.planted.append([a[k] for k in "xyz"])


class TestGrove(TestCase):
    def setUp(self):
        p=patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(HOMEGROWN.update,wood="minecraft:oak")

    def test_lays_dirt_and_plants_in_rows(self):
        f=Farm()
        f.grove.tend()
        self.assertEqual((f.floor,f.data["farm"]),(256,dict(corner=[-40,65,0],laid=True)))
        self.assertEqual(f.planted,[[-38,66,2],[-35,66,2],[-32,66,2],[-29,66,2],[-26,66,2]])
        self.assertFalse(f.quarrying)
        # The next round only fills the gaps and does not lay the floor again.
        f.taken,f.planted,f.bag[grove.SAPLING],f.grove.sown=[[-38,66,2],[-30,66,2]],[],3,0
        f.sent.clear()
        f.grove.tend()
        self.assertEqual(f.planted,[[-35,66,2],[-32,66,2],[-26,66,2]])  # The old tree at -30 leaves no room at -29.
        self.assertNotIn("platform",f.sent)

    def test_a_full_bag_is_emptied_for_the_farm(self):
        """With 34 stacks of tools and cells the bot passed its own trees and set out for a wild one 370 blocks away."""
        f,full,back=Farm(),[True],[]
        f.logs={grove.LOG:40}
        f.factory.crowded=lambda: full[0]
        f.park=lambda: full.__setitem__(0,False) or {"gtceu:iron_saw":1}
        f.unpark=back.append
        do=f.driver.do
        def cut(action,**a):
            if action!="mine": return do(action,**a)
            f.bag[grove.LOG]+=a["count"]
        f.driver.do=cut
        self.assertTrue(f.grove.harvest(grove.LOG,5))
        self.assertEqual((f.bag[grove.LOG],back),(40,[{"gtceu:iron_saw":1}]))

    def test_a_harvest_counts_even_when_the_way_back_fails(self):
        """64 logs were in the bag, but the bot got stuck between the trunks and then walked 170 blocks to a wild tree."""
        for cut in (64,0):
            f=Farm()
            f.logs={grove.LOG:grove.RIPE+64}
            def mine(action,do=f.do,**a):
                if action!="mine": return do(action,**a)
                f.bag[grove.LOG]+=cut
            f.driver.do=mine
            def stuck(): raise Blocked("Stuck for 12 seconds")
            f.grove.sow=stuck
            self.assertEqual(f.grove.harvest(grove.LOG,1),cut>0)

    def test_planting_does_not_put_off_the_harvest(self):
        """The bot walked 350 blocks to wild rubber trees right after a look at its own farm."""
        f=Farm()
        f.grove.tend()
        f.logs={grove.LOG:6}
        f.sent.clear()
        f.grove.harvest(grove.LOG,8)
        self.assertIn("mine",f.sent)

    def test_spare_logs_go_through_the_centrifuge(self):
        """134 logs lay in storage while resin for the turbines was missing."""
        f,sent,up,down=Farm(),[],[],[dict(item="gtceu:sticky_resin",count=30,extractable=True)]
        f.bag[grove.LOG]=134
        f.driver.features|={"liquids"}
        f.driver.walk=lambda *a,**k: None
        f.driver.port=lambda action,pos,side,**k: dict(items=list(up if side=="up" else down))
        f.driver.transfer=lambda *a: sent.append((a[0],a[3],a[4]))
        f.liquids=N(clear=lambda *a,**k: sent.append("clear"))
        f.factory.stations,f.factory.running,f.factory.left={grove.CENTRIFUGE:dict(own=True,pos=[1,2,3],stand=[0,2,3])},{},{}
        with patch("grove.time.time",return_value=1000):
            f.grove.separate()
            self.assertEqual(sent,[("extract","gtceu:sticky_resin",30),"clear",("insert",grove.LOG,64)])
            self.assertEqual(f.data["separating"],1000+640)
            f.grove.separate()  # Runs by itself until then.
            self.assertEqual(len(sent),3)
        with patch("grove.time.time",return_value=2000):
            up.append(dict(item=grove.LOG,count=20,extractable=True))
            f.grove.separate()  # Slower than planned. What is in there stays.
            self.assertEqual((f.data["separating"],len(sent)),(2200,4))
            up.clear()
            f.factory.running={grove.CENTRIFUGE:5}
            f.data["separating"]=0
            f.grove.separate()
            self.assertEqual(len(sent),4)

    def test_the_bot_does_not_stand_where_a_tree_grows(self):
        f,walked=Farm(),[]
        f.grove.tend()
        spots=list(f.planted)
        f.driver.walk=lambda p,recover=False: walked.append(p)
        f.grove.harvest(grove.LOG,8)
        self.assertTrue(walked)
        for x,_,z in walked: self.assertFalse(any((x-1)%3==(a-1)%3 and z==c or [x,z]==[a,c] for a,_,c in spots))

    def test_a_full_bag_does_not_write_the_trees_off(self):
        """Cutting ended at once with 35 slots taken. 116 ripe logs then counted as out of reach, and the bot walked off for wild trees."""
        f=Farm(saplings=0)
        f.logs={grove.LOG:116}
        f.factory.crowded=lambda: True
        self.assertFalse(f.grove.harvest(grove.LOG,8))
        self.assertNotIn("mine",f.sent)
        self.assertEqual((f.data.get("snags",0),f.shunned),(0,[]))

    def test_logs_out_of_reach_do_not_lead_the_bot_away(self):
        f=Farm(saplings=0)
        f.logs={grove.LOG:6}
        for _ in range(3): self.assertFalse(f.grove.harvest(grove.LOG,8))
        self.assertEqual((f.sent.count("mine"),f.driver.leash),(1,180))
        self.assertEqual((f.data["snags"],f.shunned),(6,[(grove.LOG,[-61,65,11])]))
        # They do not count as grown trees after the rest either.
        f.grove.resting=0
        self.assertFalse(f.grove.harvest(grove.LOG,8))
        self.assertEqual(f.sent.count("mine"),1)

    def test_keeps_away_from_the_base(self):
        f=Farm(corners=((-66,65,10),(-100,65,-6),(-30,65,40)))
        f.grove.tend()
        self.assertEqual(f.data["farm"]["corner"],[-30,65,40])
        f=Farm(corners=((-66,65,10),)*4)
        f.grove.tend()
        self.assertNotIn("farm",f.data)
        self.assertEqual((f.planted,f.bag[grove.SAPLING]),([],5))
