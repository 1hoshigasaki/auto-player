"""Move home to the platform, with drawers and chests in one wall, and place blast furnaces that share walls."""
from collections import Counter
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import depot
import works
from agenda import Agenda
from planner import BENCH, FURNACE
from progress import BRICKS, PBF, Progress, corner, structure
from runner import Halt
import test_progress
from test_progress import FULL_SET, START, World
from test_works import SIDES, Site, thin, go

BOX=depot.DRAWERS[1]


class Hall(World):
    """The test world with drawers. Each keeps two kinds, 1024 of each."""
    def __init__(self,*a,**k):
        super().__init__(*a,**k)
        self.boxes={}

    def put(self,item,pos):
        if item==depot.CRATE: self.boxes[tuple(pos)]=Counter()
        if self.blocks.get((pos[0],pos[1]-1,pos[2]))=="minecraft:chest": raise ValueError("Placement requires clear air over reachable solid ground")
        if item==BOX: self.boxes[tuple(pos)]=Counter()
        return super().put(item,pos)

    def inspect(self,x,y,z,side):
        block=self.blocks.get((x,y,z))
        if block not in (BOX,depot.CRATE): return super().inspect(x,y,z,side)
        self.port(x,y,z)
        return dict(block=block,tanks=[],items=[dict(slot=i,item=k,count=n,nbt="",extractable=True) for i,(k,n) in enumerate((+self.boxes[x,y,z]).items())])

    def slot(self,pos,block,side,action): return self.boxes[tuple(pos)] if block in (BOX,depot.CRATE) else super().slot(pos,block,side,action)

    def insert(self,x,y,z,side,item,count):
        if self.port(x,y,z)==BOX:
            box=+self.boxes[x,y,z]
            if item not in box and len(box)>=2 or box[item]>=1024: raise ValueError("Port refused transfer")
        if self.blocks[x,y,z]==depot.CRATE:
            box=+self.boxes[x,y,z]
            if sum(-(-n//64) for n in box.values())>=54 and not box[item]%64: raise ValueError("Port refused transfer")
        return super().insert(x,y,z,side,item,count)

    def unbuild(self,x,y,z,side,item):
        held=self.chests if item=="minecraft:chest" else self.boxes
        assert self.port(x,y,z)==item and not +held.pop((x,y,z))
        del self.blocks[x,y,z]
        self.bag[item]+=1
        return dict(removed=True,empty=False)


class Route(TestCase):
    """The setup of the other route tests, without repeating those tests here."""
    setUp=test_progress.TestRoute.setUp
    open=test_progress.TestRoute.open


class TestDepot(Route):
    def settle(self,stop=None):
        bag={**START,"minecraft:iron_pickaxe":1,"minecraft:crafting_table":2,FURNACE:13,depot.CRATE:4,BOX:len(depot.BOXES)}
        world=Hall(self.clock,bag,features=FULL_SET)
        world.blocks[1,64,0]="minecraft:chest"
        world.chests[1,64,0]=Counter({"minecraft:coal":300,"gtceu:clay_dust":20,"minecraft:cobblestone":500})
        route=self.open(world)
        route.keep(home=[0,64,0],chest=[1,64,0],stored={"minecraft:coal":300},platform=dict(corner=[20,63,0],size=16,done=True),
                   stations={"gtceu:compressor":dict(block="gtceu:lp_steam_compressor",pos=[0,65,1],own=True)})
        route.factory.home=[0,64,0]
        route.depot.save(drawer=BOX)
        return world,route

    def test_everything_moves_into_one_wall(self):
        world,route=self.settle()
        route.depot.build()
        self.assertTrue(route.depot.done())
        self.assertEqual(route.factory.home,[29,64,11])
        self.assertFalse(+world.chests[1,64,0])
        self.assertEqual(sum(b[k] for b in world.boxes.values() for k in ("minecraft:coal",)),300)
        self.assertEqual(route.data["stored"]["minecraft:coal"],300)
        self.assertEqual(route.data["stations"]["gtceu:compressor"]["stand"],[0,64,0])  # Still worked from the lawn.
        self.assertEqual(sum(b==depot.CRATE for b in world.blocks.values()),4)
        before=world.bag["minecraft:coal"]
        route.fetch("minecraft:coal",128)
        self.assertEqual((world.bag["minecraft:coal"]-before,route.data["stored"]["minecraft:coal"]),(128,172))
        route.keep(uncounted=True)
        route.recount()
        self.assertEqual(route.data["stored"]["minecraft:coal"],172)
        bank=route.smeltery.build()
        self.assertEqual((bank["built"],bank["stand"]),(6,[23,64,13]))

    def test_a_worn_tool_does_not_fill_the_storage(self):
        """The bag still showed a hammer that had just broken. All crates refused it, and the bot went mining for another crate."""
        world,route=self.settle()
        route.depot.build()
        crates,asked=len(route.chests()),[]
        route.add_chest=lambda: asked.append(route.storing)
        world.bag["gtceu:iron_hammer"]=1
        stock=route.factory.stock
        ghost=[2]
        def seen():
            out=stock()
            if ghost[0]:
                ghost[0]-=1
                out["gtceu:iron_hammer"]+=1
            return out
        route.factory.stock=seen
        world.bag["minecraft:egg"]=3
        route.store({"gtceu:iron_hammer":2,"minecraft:egg":3})
        self.assertEqual((asked,len(route.chests()),route.data["stored"]["gtceu:iron_hammer"],route.data["stored"]["minecraft:egg"]),([],crates,1,3))
        # Full for real: the next crate comes after storing, so that its parts can be fetched, and then takes the rest.
        for p in route.chests(): world.boxes[tuple(p)]=Counter({f"g:clutter{p}{i}":1 for i in range(54)})
        del route.add_chest
        make=route.add_chest
        def add():
            asked.append(route.storing)
            world.bag[depot.CRATE]+=1
            return make()
        route.add_chest=add
        world.bag["minecraft:apple"]=5
        route.store({"minecraft:apple":5})
        self.assertEqual((asked,len(route.chests()),route.data["stored"]["minecraft:apple"],world.bag["minecraft:apple"]),([False],crates+1,5,0))

    def test_the_first_wall_is_regrouped(self):
        """Single chests stood between the drawers, and the stop came while the old chests were being emptied."""
        for stop in (None,*range(1,16)):
            with self.subTest(stop=stop):
                self.save.unlink(missing_ok=True)
                world,route=self.settle()
                for x in (5,7,9,11): world.bag["minecraft:chest"]+=1; world.put("minecraft:chest",(20+x,64,14))
                for x,y in ((6,1),(8,1),(10,1),(6,2),(8,2),(10,2),(6,3),(8,3),(10,3),(8,4)): world.put(BOX,(20+x,63+y,14))
                world.bag[BENCH]+=1; world.put(BENCH,(26,64,10))
                world.chests[25,64,14]=Counter({"minecraft:dirt":70,"minecraft:diamond":38})
                world.chests[29,64,14]=Counter({f"gtceu:thing{i}":3 for i in range(27)})
                world.boxes[28,67,14]=Counter({"minecraft:apple":6})
                world.boxes[26,64,14]=Counter({"minecraft:coal":600})
                total=lambda: sum((*world.chests.values(),*world.boxes.values(),world.bag),Counter())
                before=total()
                route.keep(home=[28,64,11],lawn=[0,64,0],chest=[25,64,14],more_chests=[[27,64,14],[29,64,14],[31,64,14]],uncounted=True)
                route.depot.save(drawer=BOX,placed=16,home=[28,64,11],lawn=[0,64,0],old_chests=[[1,64,0]],holds={})
                route.factory.home=[28,64,11]
                left=[stop]
                def count(action,plain):
                    def do(*a,**k):
                        out=plain(*a,**k)
                        if left[0]:
                            left[0]-=1
                            if not left[0]: raise Halt("stop")
                        return out
                    return do
                world.place,world.unbuild=count("place",world.place),count("unbuild",world.unbuild)
                try: route.depot.build()
                except Halt:
                    route=self.open(world)
                    route.depot.build()
                self.assertTrue(route.depot.done())
                b=world.blocks
                self.assertEqual({(x-20,y-63) for (x,y,z),k in b.items() if k==BOX},{(x,y) for x in range(6,11) for y in (1,2,3)})
                self.assertEqual({(x-20,y-63) for (x,y,z),k in b.items() if k==depot.CRATE},{(12,1),(12,2),(12,3),(11,1)})
                self.assertEqual([p for p,k in b.items() if k=="minecraft:chest"],[(1,64,0)])
                after=total()
                for k in ("minecraft:dirt","minecraft:diamond","minecraft:apple","minecraft:coal","gtceu:thing5"): self.assertEqual(after[k],before[k],k)
                self.assertEqual(len(route.chests()),4)

    def test_old_chests_are_emptied_before_anything_else(self):
        """Nobody knows what is in them until then, such as the iron for spare hammers."""
        world,route=self.settle()
        order=[]
        route.depot.save(old_chests=[[1,64,0]],home=[29,64,11],lawn=[0,64,0],drawer=BOX,holds={})
        route.depot.carry=lambda: order.append("carry")
        route.smeltery.recover=route.exhume=route.recount=route.chart=lambda: None
        route.claim=lambda **k: order.append("claim")
        route.stages=lambda: iter(())
        try: route.run()
        except Exception as e: print("run ended",repr(e))
        self.assertEqual(order[:2],["carry","claim"])

    def test_a_stop_at_any_block_goes_on(self):
        for stop in (1,6,12,16,21):
            with self.subTest(stop=stop):
                self.save.unlink(missing_ok=True)
                world,route=self.settle()
                plain,left=route.driver.do,[stop]
                def do(action,**args):
                    out=plain(action,**args)
                    if action=="place":
                        left[0]-=1
                        if not left[0]: raise Halt("stop")
                    return out
                route.driver.do=do
                with self.assertRaises(Halt): route.depot.build()
                again=self.open(world)
                again.depot.build()
                self.assertTrue(again.depot.done())
                self.assertEqual(sum(b==BOX for b in world.blocks.values()),len(depot.BOXES))

    def test_wall_shared_blast_furnaces_are_complete(self):
        for facing in ("north","south","east","west"):
            fx,fz={"north":(0,-1),"south":(0,1),"east":(1,0),"west":(-1,0)}[facing]
            site=dict(stand=[0,64,0],back=[-fx,64,-fz],facing=facing,quad=True)
            world,used={},[]
            for i in range(4):
                stand,back,_=corner(site,i)
                for spot in (stand,back): self.assertNotIn(tuple(spot),world)
                rows=Progress.unit(site,i)
                used.append(len(rows)-1)
                for pos,item,_ in rows:
                    self.assertNotIn(tuple(pos),world)
                    world[tuple(pos)]=item
            for i in range(4):  # Every one is whole, and its core is open.
                rows=structure(*corner(site,i))
                self.assertEqual([p for p,b,_ in rows if world.get(tuple(p))!=b],[])
                (sx,sy,sz),_,front=corner(site,i)
                dx,dz={"north":(0,-1),"south":(0,1),"east":(1,0),"west":(-1,0)}[front]
                for y in (1,2,3): self.assertNotIn((sx+2*dx,sy+y,sz+2*dz),world)
            self.assertEqual(used,[32,20,20,12])
            self.assertEqual(sum(b==PBF for b in world.values()),4)


class TestQuad(Route):
    def test_old_furnaces_become_four_with_shared_walls(self):
        for stop,full in ((None,0),(1,0),(40,0),(66,0),(70,0),(130,0),(None,1),(40,1)):
            with self.subTest(stop=stop,full=full):
                self.save.unlink(missing_ok=True)
                clutter={f"g:clutter{i}":1 for i in range(36-len(START)-3)} if full else {}  # A full bag leaves no slot for the blocks.
                world=World(self.clock,{**START,**clutter,"minecraft:iron_pickaxe":1,BRICKS:20,PBF:2},features=(*FULL_SET,"unbuild"))
                old=[]
                for z in (30,40):
                    rows=structure([5,64,z],[4,64,z],"east")
                    world.blocks.update({tuple(p):b for p,b,_ in rows})
                    old.append(dict(block=PBF,pos=[6,65,z],stand=[4,64,z],own=True))
                contents={(6,65,30):Counter({"minecraft:iron_ingot":5,"minecraft:coal":10}),(6,65,40):Counter({"gtceu:steel_ingot":7})}
                left=[stop]
                def count():
                    if left[0]:
                        left[0]-=1
                        if not left[0]: raise Halt("stop")
                def unbuild(x,y,z,side,item):
                    if (x,y,z) not in world.blocks: return dict(removed=False,empty=True)
                    if sum(i["slot"]<36 for i in world.state()["items"])>=36: raise ValueError("Need an empty inventory slot")
                    assert world.blocks[x,y,z]==item and not +contents.get((x,y,z),Counter())
                    del world.blocks[x,y,z]
                    world.bag[item]+=1
                    count()
                    return dict(removed=True,empty=False)
                world.unbuild=unbuild
                def inspect(x,y,z,side):
                    if world.blocks.get((x,y,z))!=PBF: return World.inspect(world,x,y,z,side)
                    c=+contents.get((x,y,z),Counter())
                    want={"up":("minecraft:iron_ingot","minecraft:coal"),"down":("gtceu:steel_ingot",)}[side]
                    return dict(block=PBF,isFormed="true",slots=3,tanks=[],getStatus="IDLE",items=[dict(item=k,count=n,extractable=True,nbt="") for k,n in c.items() if k in want])
                def extract(x,y,z,side,item,count):
                    if world.blocks.get((x,y,z))!=PBF: return World.extract(world,x,y,z,side,item,count)
                    contents[x,y,z][item]-=count
                    world.bag[item]+=count
                    return dict(moved=count)
                def place(item,x,y,z,side="up"):
                    out=world.put(item,(x,y,z))
                    count()
                    return out
                world.inspect,world.extract,world.place=inspect,extract,place
                world.form=lambda: None
                def start():
                    route=self.open(world)
                    route.keep(home=[28,64,11],platform=dict(corner=[20,63,20],size=16,done=True))
                    route.factory.home=[28,64,11]
                    if full:
                        route.keep(chest=[28,64,13])
                        world.blocks[28,64,13]="minecraft:chest"
                        world.chests.setdefault((28,64,13),Counter())
                    route.lay=lambda *a: None
                    return route
                route=start()
                route.keep(stations={PBF:old[0]},extra_furnaces=[old[1]])
                self.assertEqual(route.bank.wants(),Counter({BRICKS:20,PBF:2}))
                if stop:
                    with self.assertRaises(Halt): route.bank.build()
                    route=start()
                    self.assertTrue(route.bank.moving())
                route.bank.build()
                self.assertTrue(route.bank.done())
                self.assertEqual(Counter(b for b in world.blocks.values() if b in (PBF,BRICKS)),route.bank.needed())
                self.assertEqual((world.bag[BRICKS],world.bag[PBF],world.bag["gtceu:steel_ingot"]),(0,0,7))
                self.assertEqual(len({tuple(s["pos"]) for s in (route.factory.stations[PBF],*route.data["extra_furnaces"])}),4)
                for s in (route.factory.stations[PBF],*route.data["extra_furnaces"]): self.assertEqual(world.blocks[tuple(s["pos"])],PBF)


class TestSteamWorks(TestCase):
    def test_grinder_and_oven_match_their_patterns(self):
        site=Site()
        for name,plan in works.PLANS.items():
            if name=="row turbines": site.machine_row()
            for s in plan(): site.step(s)
        b=site.blocks
        cube=lambda at,y: Counter(b.get((x,y,z)) for x in range(at,at+3) for z in (-12,-11,-10))
        whole=sum((cube(0,y) for y in (1,2,3)),Counter())
        self.assertEqual(whole,Counter({works.BRONZE:22,works.GRINDER:1,works.STEAM_IN:1,works.STEAM_OUT:1,works.STEAM_HATCH:1,None:1}))
        self.assertNotIn((1,2,-11),b)
        self.assertEqual(cube(5,1),Counter({works.FIREBOX:8,works.STEAM_HATCH:1}))
        self.assertEqual(cube(5,2),Counter({works.BRONZE:5,works.OVEN:1,works.STEAM_IN:1,works.STEAM_OUT:1,None:1}))
        self.assertNotIn((6,2,-11),b)
        self.assertEqual([b.get((x,3,-11)) for x in (5,6,7)],[works.BRONZE]*3)
        self.assertEqual(sum(cube(5,3).values())-cube(5,3)[None],3)
        self.assertEqual((site.front[2,2,-11],site.front[5,2,-11],site.front[0,1,-12],site.front[7,1,-12]),("east","west","north","north"))
        seen,todo=set(),[(3,1,-13)]
        back={"up":"down","down":"up","north":"south","south":"north","east":"west","west":"east"}
        while todo:
            p=todo.pop()
            for side in SIDES:
                q=go(p,side)
                if q in b and q not in seen and ((p,side) in site.open or (q,back[side]) in site.open):
                    seen.add(q)
                    if thin(b[q]): todo.append(q)
        self.assertLessEqual({(0,1,-12),(7,1,-12),*((x,1,-14) for x in works.KETTLES)},seen)

    def test_the_grinder_never_takes_ore(self):
        w=works.Works.__new__(works.Works)
        w.route=SimpleNamespace(data={},plant=SimpleNamespace(spot=list))
        grind=lambda item,kind=works.MACERATOR: {"type":kind,"in":[dict(items=[item],count=1)]}
        self.assertIsNone(w.larger(grind("gtceu:raw_tin"),64))
        self.assertIsNone(w.larger(grind("gtceu:cassiterite_ore"),64))
        self.assertIsNone(w.larger(grind("gtceu:copper_ingot"),4))
        self.assertIsNone(w.larger(grind("gtceu:copper_ingot","gtceu:bender"),64))
        self.assertEqual(w.larger(grind("minecraft:copper_ingot"),64)["pos"],[2,2,-12])


class TestLand(TestCase):
    def test_the_fullest_chunks_stay_loaded_within_the_limit(self):
        asked=[]
        def do(action,x,z):
            asked.append((x,z))
            return dict(loaded=True,problem="",used=len(asked),most=2)
        route=SimpleNamespace(data={},works=None,driver=SimpleNamespace(do=do),atlas=SimpleNamespace(gauge=lambda *a: None))
        route.keep=route.data.update
        places=[((x,64,0),"g:a","","") for x in (0,1,2,-1,-2,40)]+[((90,64,0),"minecraft:torch","","")]
        with patch("atlas.picture",lambda r: (places,{},{})):
            agenda=Agenda(route)
            self.assertFalse(agenda.anchored())
            agenda.anchor()
            self.assertTrue(agenda.anchored())
        self.assertEqual((asked,route.data["kept"]["chunks"]),([(8,8),(-8,8)],[[0,0],[-1,0]]))

