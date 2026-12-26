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

    def test_coal_goes_first_until_there_is_plenty(self):
        smelt=lambda i,o,n: dict(id=o,type="minecraft:smelting",ticks=200,**{"in":[dict(items=[i],count=1)]},out=[dict(items=[o],count=n)])
        recipes={IRON:smelt(SAND,IRON,1),COAL:smelt("gtceu:raw_coal",COAL,2)}
        for coal,first in ((100,COAL),(300,IRON)):
            base=Base(self.clock,bag={SAND:384,"gtceu:raw_coal":384,COAL:coal})
            base.factory.graph.options=lambda key,*_: [recipes[key]] if key in recipes else []
            self.assertEqual(base.stew.choose()[0],first)

    def test_gems_that_nobody_needs_stay_raw(self):
        """233 diamonds lay in the chests while the furnaces cooked 50 more."""
        gem,raw="minecraft:diamond","gtceu:raw_diamond"
        recipe=dict(id="gem",type="minecraft:smelting",ticks=200,**{"in":[dict(items=[raw],count=1)]},out=[dict(items=[gem],count=1)])
        for held,wanted in ((20,gem),(233,None)):
            base=Base(Clock(),chest={gem:held,raw:60})
            base.factory.graph.options=lambda key,*_: [recipe] if key==gem else []
            row=base.stew.choose()
            self.assertEqual(row and row[0],wanted)

    def test_coal_can_start_without_coal(self):
        """Only planks, or a little coal. Metal has to wait, because the boilers come first."""
        log,planks=[stew.HOMEGROWN["wood"]+s for s in ("_log","_planks")]
        fire=stew.Stew.fire
        self.assertEqual(fire(COAL,[16]*6,200,Counter({COAL:12})),(COAL,[2]*6))
        self.assertEqual(fire(COAL,[16]*6,200,Counter({planks:20,log:23})),(planks,[11]*6))
        self.assertEqual(fire(COAL,[16]*6,200,Counter({planks:20,log:22}))[0],None)
        self.assertEqual(fire(IRON,[16]*6,200,Counter({COAL:43,log:99}))[0],None)

    def test_does_not_try_a_blocked_spot_again(self):
        base=Base(self.clock,bag={SAND:384,COAL:200,"minecraft:cobblestone":48})
        base.solid=[[2,66,-1]]
        for _ in range(3): base.stew.tend()
        self.assertEqual((base.placed,base.walks,base.stew.off),([],1,True))


class Bakery(Base):
    """The same base with an oven that takes from one crate and gives to the other, as long as its boilers have coal."""
    CRATE,OUT,BUS,CONTROL=[4,2,-12],[4,2,-10],[5,2,-12],[5,2,-11]
    RAW,MADE=SAND,IRON
    def __init__(self,clock,**k):
        super().__init__(clock,**k)
        self.loaded=0
        self.began,self.taken,self.coal=0,0,[0]*4
        self.on,self.lit=False,0  # Without steam the oven switches itself off.
        self.switch=self.start
        self.works=N(done=lambda name: name=="steam oven",kettles=lambda: [0,1,2,3],crates=lambda: (self.CRATE,self.OUT,[4,1,-11]),
                     steamy=lambda at: dict(pos=self.BUS,out=[5,2,-10],control=self.CONTROL))
        self.plant=N(powered=lambda: True,tend=self.fire)
        self.driver.walk=lambda *a,**k: None
        self.driver.meanwhile=None
        self.driver.transfer,self.driver.port=self.move,self.look
        self.roast=stew.Roast(self)
    def owned(self): return self.bag+self.chest+self.stew.cooking()+(self.roast.cooking() if hasattr(self,"roast") else Counter())
    def fire(self,b,coal):
        self.lit=self.lit or self.clock.now
        if coal>self.coal[b]: self.take(COAL,coal-self.coal[b])
        self.coal[b]=max(self.coal[b],coal)
        return 16000 if self.clock.now-self.lit>=600 else 3000
    def start(self,pos,stand,on=True):
        assert pos==self.CONTROL and self.clock.now-self.lit>=600
        self.on,self.began=on,self.clock.now
    def baked(self): return min(self.loaded,int((self.clock.now-self.began)//15*8)) if self.on else 0
    def look(self,action,pos,side):
        if pos in (self.BUS,[5,2,-10]): raise Blocked("Machine must be visible and within reach")  # Behind the crates.
        done=self.baked()
        n,item={tuple(self.CRATE):(self.loaded-done,self.RAW),tuple(self.OUT):(done-self.taken,self.MADE)}.get(tuple(pos),(0,self.RAW))
        return dict(isFormed="true",getStatus="SUSPEND" if not self.on else "WORKING" if done<self.loaded else "IDLE",isWorkingEnabled=str(self.on).lower(),items=[dict(item=item,count=n,extractable=True)] if n else [])
    def move(self,action,pos,side,item,n):
        assert n<=64
        if action=="insert":
            assert pos==self.CRATE
            self.take(item,n)
            self.loaded+=n
        else:
            assert n<=self.baked()-self.taken
            self.taken+=n
            self.bag[item]+=n


class RoastTests(TestCase):
    setUp=StewTests.setUp

    def test_a_crate_full_bakes_alone_and_comes_back(self):
        base=Bakery(self.clock,chest={SAND:600,COAL:400})
        base.roast.tend()
        self.assertEqual((base.loaded,base.owned()[IRON],base.owned()[SAND]),(600,600,0))
        # Ten minutes to heat up and 15 seconds for every eight. One coal lasts 40 seconds.
        self.assertEqual(base.coal,[45]*4)
        self.assertEqual((base.roast.data["due"],base.on),(1000+600,False))
        base.clock.now+=300
        base.roast.tend()
        self.assertFalse(base.on)
        base.clock.now+=300
        base.roast.tend()  # Hot now, so it starts.
        self.assertEqual((base.on,base.taken,base.roast.data["due"]),(True,0,1600+75*15+20))
        base.clock.now+=75*15+20
        base.roast.tend()
        self.assertEqual((base.chest[IRON],base.roast.data["key"],base.owned()[IRON]),(600,None,600))

    def test_a_job_waits_only_for_what_it_needs(self):
        base=Bakery(self.clock,chest={SAND:512,COAL:400})
        base.roast.tend()
        base.roast.collect(20)
        self.assertLess(self.clock.now,1000+600+90)
        self.assertGreaterEqual(base.bag[IRON],20)
        self.assertEqual((base.owned()[IRON],base.roast.data["key"]),(512,IRON))

    def test_not_lit_for_a_small_load_or_without_coal(self):
        for chest in ({SAND:200,COAL:400},{SAND:512,COAL:100}):
            base=Bakery(self.clock,chest=chest)
            base.roast.tend()
            self.assertEqual((base.loaded,base.coal,base.chest[COAL]),(0,[0]*4,chest[COAL]))

    def test_wrought_iron_is_baked_as_nuggets(self):
        """No furnace makes a wrought iron ingot from an iron ingot, so the first version never found a job."""
        nugget,cut,wrought="gtceu:wrought_iron_nugget","minecraft:iron_nugget","gtceu:wrought_iron_ingot"
        recipe=dict(id="w",type="minecraft:smelting",ticks=200,**{"in":[dict(items=[cut],count=1)]},out=[dict(items=[nugget],count=1)])
        for iron,made,found in ((400,0,nugget),(270,0,None),(900,64,None)):
            base=Bakery(self.clock,chest={IRON:iron,wrought:made})
            base.factory.graph.options=lambda key,*_: [recipe] if key==nugget else []
            self.assertEqual((base.roast.choose() or [None])[0],found)
        base=Bakery(self.clock,bag={wrought:0},chest={IRON:342,wrought:5,COAL:400})
        base.RAW,base.MADE=cut,nugget
        base.factory.graph.options=lambda key,*_: [recipe] if key==nugget else []
        def ensure(item,n):
            source,many,each={cut:(IRON,1,9),wrought:(nugget,9,1)}[item]
            while base.bag[item]<n:
                base.take(source,many)
                base.bag[item]+=each
        base.factory.ensure=ensure
        base.factory.bring=lambda item: base.fetch(item,999)
        base.driver.state=lambda: dict(items=[dict(slot=i) for i in range(24)],nearby=[])  # Room for six stacks, so two trips.
        base.roast.tend()
        self.assertEqual((base.loaded,base.owned()[nugget],base.chest[IRON]),(768,768,256))
        base.clock.now+=600
        base.roast.tend()
        base.clock.now+=96*15+30
        base.roast.tend()
        self.assertEqual((base.chest[wrought],base.owned()[nugget],base.roast.data["key"]),(5+85,3,None))
