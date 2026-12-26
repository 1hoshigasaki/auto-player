"""The portal and the sulfur trip against a small fake world."""
from collections import Counter
from contextlib import redirect_stdout
import io
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import fieldbook
import nether
from nether import BUCKET, LAVA, LIGHTER, NETHER, OBSIDIAN, OVERWORLD, PICK, ROCK, SULFUR, WATER, Nether, frame, inside
from runner import Blocked, Halt

SITE=dict(stand=[0,64,-20],corner=[-1,64,-22],right="east",cast=[0,64,-21])
VEIN=[90,22,40]


class World:
    features={"nether"}

    def __init__(self,**bag):
        self.pos,self.dimension,self.session=[0,64,0],OVERWORLD,"s1"
        self.bag=Counter({"minecraft:iron_ingot":60,ROCK:80,PICK:1,LIGHTER:1})
        self.blocks,self.lit,self.crossed={},False,""
        self.shafts=[dict(top=[5,64,5],bottom=[5,20,5])]
        self.log=SimpleNamespace(event=lambda *a,**k: None)
        self.bridge=SimpleNamespace(state=self.snapshot)
        self.used,self.chest=[],Counter()
        self.break_at,self.centred=None,True
        self.near_vein=False

    def snapshot(self): return dict(session=self.session_now,crossed=self.crossed,status="ready",dimension=self.dimension,pos=list(self.pos))
    @property
    def session_now(self): return getattr(self,"live",self.session)
    def state(self):
        if self.session_now!=self.session: raise Halt("Stopped or changed world")
        return self.snapshot()

    def through(self):
        """What standing in the portal does."""
        cell=inside(SITE) if self.dimension==OVERWORLD else [10,70,-3]
        if self.pos!=cell or self.dimension==OVERWORLD and not self.lit: return
        self.crossed=self.session
        self.live=self.session+"+"
        self.dimension=NETHER if self.dimension==OVERWORLD else OVERWORLD
        self.pos=[10,70,-3] if self.dimension==NETHER else inside(SITE)

    def command(self,action,**a):
        self.pos=[a[k] for k in "xyz"]
        self.through()
        if self.session_now!=self.session: raise Halt("Stopped or changed world")

    def walk(self,pos,recover=False):
        assert not(self.dimension==NETHER and self.shafts)
        self.centred=self.pos!=list(pos)
        self.pos=list(pos)
        if self.dimension==NETHER:
            self.through()
            if self.session_now!=self.session: raise Halt("Close the in-game menu")
    def hop(self,x,z): self.pos=[x,64,z]

    def do(self,action,**a):
        self.used.append(action)
        if self.break_at==len(self.used): raise Halt("Low health")
        if action=="gate": return dict(SITE)
        if action=="survey":
            if self.dimension==OVERWORLD: return dict(lava=[-40,64,90])
            near=abs(self.pos[0]-VEIN[0])<60
            return dict(ores={"gtceu:netherrack_sulfur_ore":2} if near else {},spots={"gtceu:netherrack_sulfur_ore":VEIN},amounts={"gtceu:netherrack_sulfur_ore":300})
        if action=="lava":
            assert self.pos==[-40,64,90]
            self.bag[BUCKET]-=1; self.bag[LAVA]+=1
            assert self.bag[BUCKET]>=0
        elif action=="cast":
            assert self.pos==SITE["stand"] and self.bag[WATER] and self.bag[LAVA]
            self.bag[LAVA]-=1; self.bag[BUCKET]+=1; self.blocks[tuple(a[k] for k in "xyz")]=OBSIDIAN
            assert self.centred
            self.centred=False
        elif action=="mine": self.dig(a["block"],1)
        elif action=="place":
            at=tuple(a[k] for k in "xyz")
            assert at not in self.blocks and self.bag[a["item"]]>0
            assert "side" in a or (at[0],at[1]-1,at[2]) in self.blocks or at[1]==64
            if "side" in a: assert (at[0]-nether.SIDES[a["side"]][0],at[1],at[2]) in self.blocks
            self.bag[a["item"]]-=1; self.blocks[at]=a["item"]
        elif action=="ignite":
            assert sum(b==OBSIDIAN for b in self.blocks.values())==10
            self.lit=True
        elif action in ("tunnel","walk"): self.pos=[a[k] for k in "xyz"]
        elif action=="trek": self.pos=[a["x"],self.pos[1],a["z"]]

    def dig(self,ore,count,*_):
        if ore==OBSIDIAN:
            del self.blocks[tuple(SITE["cast"])]
            self.bag[OBSIDIAN]+=1
        else:
            assert self.dimension==NETHER and self.pos==VEIN
            self.bag[SULFUR]+=count


class Route:
    def __init__(self,world,data=None):
        self.driver,self.data,self.home=world,data if data is not None else {},[0,64,0]
        self.factory=SimpleNamespace(suppliers={},home=self.home,outlook=Counter(),pack=self.pack,stock=lambda: Counter(world.bag),
            ensure=self.ensure,spare=lambda *a: None,shed=lambda: None,dig=world.dig,search=lambda match: [])
        self.nether=Nether(self)
    def keep(self,**v): self.data.update(v)
    def pack(self,trail): pass
    def go_home(self):
        self.nether.homeward()
        self.driver.pos=list(self.home)
    def ensure(self,item,count=1,trail=()):
        bag=self.driver.bag
        if item==WATER and not bag[WATER]:  # Tidying up at the base.
            self.driver.chest[LAVA]+=bag.pop(LAVA,0)
        if bag[item]<count: bag[item]+=self.driver.chest.pop(item,0)
        if bag[item]>=count: return
        if item in self.factory.suppliers: self.factory.suppliers[item](count)
        elif item==BUCKET:
            bag["minecraft:iron_ingot"]-=3*(count-bag[item]); bag[item]=count
        elif item==WATER: bag[BUCKET]-=1; bag[WATER]+=1
        assert bag[item]>=count,item


class TestNether(TestCase):
    def run_quietly(self,work):
        now=[0.0]
        with redirect_stdout(io.StringIO()), patch.object(nether.time,"sleep",lambda s: now.__setitem__(0,now[0]+s)), \
                patch.object(nether.time,"monotonic",lambda: now[0]): return work()

    def test_frame_has_ten_obsidian_and_every_block_hangs_on_something(self):
        for right in nether.SIDES:
            rows=frame(dict(SITE,right=right))
            self.assertEqual(sum(item==OBSIDIAN for _,item,_ in rows),10)
            self.assertEqual(len({tuple(p) for p,_,_ in rows}),14)
            self.assertNotIn(inside(dict(SITE,right=right)),[p for p,_,_ in rows])

    def test_builds_a_portal_and_brings_sulfur_home(self):
        world=World(); route=Route(world)
        self.run_quietly(lambda: route.factory.suppliers[SULFUR](86))
        self.assertGreaterEqual(world.bag[SULFUR],nether.LOAD)
        self.assertEqual((world.dimension,world.pos),(OVERWORLD,[0,64,0]))
        self.assertTrue(world.shafts)
        casts=world.used.count("cast")
        self.assertEqual(world.used.count("lava"),10)
        world.bag[SULFUR]=0
        self.run_quietly(lambda: route.factory.suppliers[SULFUR](20))  # The portal stands already.
        self.assertEqual((casts,world.used.count("cast"),world.used.count("place")),(10,10,14))

    def test_goes_on_after_a_stop_anywhere(self):
        probe=World(); self.run_quietly(lambda: Route(probe).factory.suppliers[SULFUR](86))
        for step in range(1,len(probe.used)+1):
            world,data=World(),{}
            world.break_at=step
            try: self.run_quietly(lambda: Route(world,data).factory.suppliers[SULFUR](86))
            except Halt: pass
            world.break_at=None
            world.session=world.session_now
            for item in (OBSIDIAN,LAVA): world.chest[item]+=world.bag.pop(item,0)  # A new run tidies up first.
            route=Route(world,data)
            if world.dimension==NETHER: world.shafts=[1]  # A new run loads them again.
            def again():
                route.nether.homeward()
                route.ensure(SULFUR,86)
            self.run_quietly(again)
            self.assertEqual(world.dimension,OVERWORLD,step)
            self.assertEqual(world.used.count("place")-(probe.used[step-1]=="place"),14,step)

    def test_a_save_waits_while_another_program_reads_the_file(self):
        tries=[]
        def replace(path):
            tries.append(path)
            if len(tries)<4: raise PermissionError("Access is denied")
        with patch.object(fieldbook.time,"sleep",lambda s: None): fieldbook.swap(SimpleNamespace(replace=replace),"save.json")
        self.assertEqual(len(tries),4)

    def test_an_older_bridge_says_why_there_is_no_sulfur(self):
        world=World(); world.features=set()
        with self.assertRaisesRegex(Blocked,"only in the Nether"): Route(world).factory.suppliers[SULFUR](1)


class TestLooking(TestCase):
    def test_the_search_widens_and_never_looks_twice(self):
        import nether
        start,here,looked=[6,69,5],[6,14,5],[]
        for _ in range((2*nether.RINGS+1)**2-1):
            looked.append([here[0],here[2]])
            to=nether.Nether.onward(start,here,looked)
            self.assertNotIn(list(to),looked)
            here=[to[0],14,to[1]]
        self.assertEqual({max(abs(x-6),abs(z-5)) for x,z in looked[:9]},{0,120})  # Everything near comes first.
        self.assertIsNone(nether.Nether.onward(start,here,looked+[[here[0],here[2]]]))


class TestApproach(TestCase):
    def test_from_above_it_digs_down_to_the_vein(self):
        """A trek ended above 145 ores. Nothing was in reach, and the trip went on to two ores 100 blocks away."""
        for blocked,ends,to,sent in ((1,[40,70,-40],[40,24,-40],["tunnel","trek","tunnel"]),(0,None,[40,24,-40],["tunnel"]),
                                     (1,[40,26,-40],[40,24,-40],["tunnel","trek"]),(1,[80,70,0],[80,nether.LEVEL,0],["tunnel","trek"]),(9,None,[40,24,-40],["tunnel","trek"])):
            got,pos=[],[[0,70,0]]
            def do(action,**a):
                got.append(action)
                if len(got)<=blocked: raise Blocked("lava")
                pos[0]=[a["x"],a["y"],a["z"]] if action=="tunnel" else ends
            n=nether.Nether.__new__(nether.Nether)
            n.driver=SimpleNamespace(do=do,state=lambda: dict(pos=pos[0]))
            n.approach(to)
            self.assertEqual(got,sent)

    def test_two_ores_far_away_are_not_worth_it(self):
        spots={"a_sulfur_ore":[72,40,-120],"b_sulfur_ore":[10,20,0],"c_sulfur_ore":[90,20,0]}
        n=nether.Nether.__new__(nether.Nether)
        n.driver=SimpleNamespace(do=lambda a: dict(ores=dict.fromkeys(spots,1),spots=spots,amounts=dict(a_sulfur_ore=2,b_sulfur_ore=2,c_sulfur_ore=90)),state=lambda: dict(pos=[0,20,0]))
        self.assertEqual({r[0][0] for r in n.veins()},{"b","c"})
        spots["d_quartzite_ore"]=[20,30,0]
        n.goal=nether.QUARTZITE
        self.assertEqual([r[0] for r in n.veins()],["d_quartzite_ore"])


class TestZinc(TestCase):
    """The first trip brought 252 raw sulfur and no zinc, and the second one turned around in the portal."""
    def nether(self,own):
        bag,trips=Counter({SULFUR:254}),[]
        factory=SimpleNamespace(suppliers={},stock=lambda: bag)
        n=Nether(SimpleNamespace(factory=factory,driver=SimpleNamespace()))
        def trip(goal,count):
            trips.append((goal,count))
            if goal==nether.ZINC and not own: raise Blocked("none in sight")
            bag[nether.ZINC]+=5
        n.trip=trip
        return factory.suppliers[nether.ZINC],trips

    def test_its_own_ore_comes_first(self):
        get,trips=self.nether(True)
        get(9)
        self.assertEqual(trips,[(nether.ZINC,9)])

    def test_otherwise_it_comes_with_sulfur(self):
        get,trips=self.nether(False)
        with redirect_stdout(io.StringIO()): get(9)
        self.assertEqual(trips,[(nether.ZINC,9),(SULFUR,318),(SULFUR,318)])
