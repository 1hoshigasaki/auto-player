"""The furnaces above the banks, against a small model of a furnace."""
from collections import Counter
from types import SimpleNamespace as N
from unittest import TestCase
from unittest.mock import patch

import stew
from planner import FURNACE
from runner import Blocked

IRON,SAND,COAL="minecraft:iron_ingot","gtceu:raw_basaltic_mineral_sand","minecraft:coal"
BANKS={"smeltery":dict(stand=[0,64,0],built=6,positions=[[2,y,z] for y in (64,65) for z in (-1,0,1)]),
       "smeltery2":dict(stand=[9,64,0],built=6,positions=[[11,y,z] for y in (64,65) for z in (-1,0,1)])}


class Clock:
    now=1000.
    def time(self): return self.now
    monotonic=time
    def sleep(self,s): self.now+=s


class Base:
    """Bag, chest and furnaces that burn 10 seconds per ore."""
    def __init__(self,clock,bag=(),chest=()):
        self.clock,self.bag,self.chest,self.data=clock,Counter(dict(bag)),Counter(dict(chest)),{}
        self.oven,self.placed,self.walks,self.solid={},[],0,set()
        recipe=dict(id="iron",type="minecraft:smelting",ticks=200,**{"in":[dict(items=[SAND],count=1)]},out=[dict(items=[IRON],count=1)])
        self.factory=N(stock=lambda: self.bag,holdings=self.owned,crowded=lambda: False,stations={},ensure=self.ensure,
            graph=N(options=lambda key,*_: [recipe] if key==IRON else []))
        self.driver=N(state=lambda: dict(items=[dict(slot=i) for i in range(12)],nearby=[dict(block="stone",pos=p) for p in self.solid]),do=self.do,port=self.port,
            refuel=lambda s,f,n: self.take(f,n),transfer=self.transfer)
        self.smeltery=N(NAMES=("smeltery","smeltery2"),busy=False,saved=BANKS.get,visit=self.visit,check=lambda p: self.port("inspect",p,"up"))
        self.plant,self.log=N(powered=lambda: True),N(event=lambda *a,**k: None)
        self.stew=stew.Stew(self)

    def keep(self,**k): self.data.update(k)
    def owned(self): return self.bag+self.chest+self.stew.cooking()
    def visit(self,bank): self.walks+=1
    def go_home(self): pass
    def ensure(self,item,n):
        assert item==FURNACE
        self.take("minecraft:cobblestone",8*n)
        self.bag[FURNACE]+=n
    def take(self,item,n):
        have=self.bag+self.chest
        assert have[item]>=n,item
        first=min(n,self.bag[item])
        self.bag[item]-=first
        self.chest[item]-=n-first
    def fetch(self,item,n):
        n=max(0,min(n,self.chest[item]))
        self.chest[item]-=n
        self.bag[item]+=n
    def store(self,junk):
        for k,n in junk.items(): self.take(k,n); self.chest[k]+=n
    def do(self,action,item,**at):
        assert action=="place"
        self.take(item,1)
        self.placed.append(list(at.values()))
    def cooked(self,pos):
        n,since=self.oven.get(tuple(pos),(0,0))
        return n,min(n,int((self.clock.now-since)//10))
    def port(self,action,pos,side):
        n,done=self.cooked(pos)
        items=[dict(item=SAND,count=n-done,extractable=True)] if side=="up" else [dict(item=IRON,count=done,extractable=True)]
        return dict(block=FURNACE,items=[i for i in items if i["count"]])
    def transfer(self,action,pos,side,item,n):
        have,done=self.cooked(pos)
        if action=="insert":
            self.take(item,n)
            self.oven[tuple(pos)]=(n,self.clock.now)
        else:
            assert n<=done
            self.bag[item]+=n
            self.oven[tuple(pos)]=(have-n,self.oven[tuple(pos)][1]+10*n)


class StewTests(TestCase):
    def setUp(self):
        self.clock=Clock()
        for p in (patch.object(stew,"time",self.clock),patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def test_cooks_a_stack_each_and_comes_back_when_it_is_done(self):
        base=Base(self.clock,chest={SAND:512,COAL:200,"minecraft:cobblestone":48})
        base.stew.tend()
        self.assertEqual(base.placed,[[2,66,-1],[2,66,0],[2,66,1],[11,66,-1],[11,66,0],[11,66,1]])
        self.assertEqual([base.oven[tuple(p)][0] for p in base.placed],[64]*6)
        self.assertEqual((base.owned()[IRON],base.owned()[SAND]),(384,128))  # On its way counts, so nobody mines it again.
        walks=base.walks
        base.clock.now+=300
        base.stew.tend()
        self.assertEqual(base.walks,walks)
        base.clock.now+=341
        base.stew.tend()
        self.assertEqual(base.chest[IRON],384)
        self.assertEqual((base.owned()[IRON],base.owned()[SAND]),(512,0))  # The rest is in the fire.

    def test_a_job_takes_what_it_needs_and_leaves_the_rest_cooking(self):
        base=Base(self.clock,bag={SAND:384,COAL:200,"minecraft:cobblestone":48})
        base.stew.tend()
        base.stew.collect(20)
        self.assertGreaterEqual(base.bag[IRON],20)
        self.assertLess(base.bag[IRON],60)
        self.assertEqual(base.owned()[IRON],384)
        self.assertEqual(base.stew.data["key"],IRON)

    def test_boilers_keep_their_coal_and_small_change_is_left_alone(self):
        for bag in ({SAND:300,COAL:35},{SAND:40,COAL:200}):
            base=Base(self.clock,bag={**bag,"minecraft:cobblestone":48})
            base.stew.tend()
            self.assertEqual((base.oven,base.bag[SAND],base.bag[COAL]),({},bag[SAND],bag[COAL]))

    def test_works_with_the_furnaces_there_is_stone_for(self):
        base=Base(self.clock,bag={SAND:384,COAL:200,"minecraft:cobblestone":17})
        base.stew.tend()
        self.assertEqual((len(base.placed),base.owned()[IRON]),(2,128))

    def test_does_not_try_a_blocked_spot_again(self):
        base=Base(self.clock,bag={SAND:384,COAL:200,"minecraft:cobblestone":48})
        base.solid=[[2,66,-1]]
        for _ in range(3): base.stew.tend()
        self.assertEqual((base.placed,base.walks,base.stew.off),([],1,True))
