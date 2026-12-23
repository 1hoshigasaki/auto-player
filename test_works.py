"""Build every structure of the blast furnace line in a small block world, and carry liquids in cells."""
from collections import Counter
from math import dist, floor
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import works
from agenda import Agenda
from atlas import Atlas
from liquids import Liquids
from planner import BURN, CRAFT, Factory, Graph, HOMEGROWN, UNIVERSAL, lasting, poured
from progress import Progress
from runner import Blocked

SIDES={"north":(0,0,-1),"south":(0,0,1),"west":(-1,0,0),"east":(1,0,0),"up":(0,1,0),"down":(0,-1,0)}
REACH=4.5
go=lambda p,side: tuple(a+b for a,b in zip(p,SIDES[side]))
thin=lambda block: block.endswith(("_pipe","_cable","torch"))


class Site:
    def __init__(self):
        self.blocks,self.front,self.open,self.shut={},{},set(),set()
        self.floor={(x,0,z) for x in range(16) for z in range(16)}|{(x+a,0,z+b) for x,_,z in works.YARD for a in range(works.WIDE) for b in range(works.WIDE)}

    def sees(self,feet,pos):
        eye=(feet[0]+.5,feet[1]+1.62,feet[2]+.5)
        for side in ((0,0,0),*SIDES.values()):
            spot=tuple(c+.5+.49*s for c,s in zip(pos,side))
            if dist(eye,tuple(c+.5 for c in pos))>REACH: return False
            for t in range(401):
                at=tuple(e+(g-e)*t/400 for e,g in zip(eye,spot))
                cell=tuple(map(floor,at))
                if cell==tuple(pos): continue
                block="floor" if cell in self.floor else self.blocks.get(cell)
                if block and (not thin(block) or all(.25<c-floor(c)<.75 for c in at)): break
            else: return True
        return False

    def step(self,s):
        at,feet=s["at"],s["feet"]
        assert (feet[0],0,feet[2]) in self.floor,f"No floor at {feet}"
        assert feet not in self.blocks and (feet[0],2,feet[2]) not in self.blocks,f"No room at {feet} for {s}"
        if s["do"]!="formed": assert self.sees(feet,at),f"Hidden or too far {s}"
        if s["do"]=="place":
            below=(at[0],at[1]-1,at[2])
            assert at not in self.blocks and at[:1]+at[2:]!=feet[:1]+feet[2:],s
            if s["side"]=="up": assert below in self.floor or below in self.blocks,f"Nothing below {s}"
            else:
                hold=go(at,{"north":"south","south":"north","east":"west","west":"east"}[s["side"]])
                assert hold in self.blocks and go(at,"up") not in self.blocks and self.sees(feet,hold),f"Nothing beside {s}"
            self.blocks[at]=s["item"]
        elif s["do"]=="face": self.front[at]=s["side"]
        elif s["do"]=="connect":
            assert go(at,s["side"]) in self.blocks,f"Nothing to connect {s}"
            self.open.add((at,s["side"]))
        elif s["do"]=="shutter":
            assert (at,s["side"]) in self.open
            self.shut.add((at,s["side"]))


class TestWorks(TestCase):
    def test_everything_can_be_built_and_forms(self):
        site=Site()
        for name,plan in works.PLANS.items():
            for i,s in enumerate(plan()):
                with self.subTest(name=name,step=i): site.step(s)
        b,f=site.blocks,site.front
        # The pump seen from behind its controller. Columns count to the left of a machine that looks north.
        rows=[["XXXX","##F#","##F#"],["XXHX","F##F","FFFF"],["SXXX","##F#","##F#"]]
        kinds=dict(X=works.DECK,F=works.FRAME,H=works.PUMP_HATCH,S=works.PUMP)
        for back,layers in enumerate(rows):
            for y,row in enumerate(layers):
                for i,c in enumerate(row):
                    if c!="#": self.assertEqual(b.get((3-i,1+y,-12-back)),kinds[c],(back,y,i))
        self.assertEqual((f[1,1,-13],f[3,1,-14]),("up","north"))
        # The boiler, 3 wide with 4 layers.
        lower=Counter(b[x,1,z] for x in (1,2,3) for z in (-9,-8,-7))
        upper=Counter(b[x,y,z] for x in (1,2,3) for y in (2,3,4) for z in (-9,-8,-7))
        self.assertGreaterEqual(lower[works.FIREBOX],3)
        self.assertEqual([lower[k] for k in (works.MUFFLER,works.UPKEEP,works.FLUID_IN,works.BUS_IN)],[1,1,1,1])
        self.assertGreaterEqual(upper[works.BRONZE],20)
        self.assertEqual(set(lower),{works.FIREBOX,works.MUFFLER,works.UPKEEP,works.FLUID_IN,works.BUS_IN})
        self.assertEqual(set(upper),{works.BRONZE,works.CORE,works.FLUID_OUT,works.BOILER})
        self.assertEqual([b[2,y,-8] for y in (2,3)],[works.CORE]*2)
        self.assertEqual(b[2,2,-7],works.BOILER)
        # The electric blast furnace. Its core has to be air.
        self.assertEqual((b[6,1,-4],b[6,4,-5]),(works.EBF,works.MUFFLER))
        self.assertNotIn((6,2,-5),b)
        self.assertNotIn((6,3,-5),b)
        ring=[(x,y,z) for x in (5,6,7) for y in (2,3) for z in (-6,-5,-4) if (x,z)!=(6,-5)]
        self.assertEqual({b[p] for p in ring},{works.COIL})
        hull=Counter(b[x,y,z] for x in (5,6,7) for y in (1,4) for z in (-6,-5,-4))
        self.assertGreaterEqual(hull[works.CASING],9)
        self.assertEqual((hull[works.ENERGY],hull[works.UPKEEP]),(2,1))
        self.assertEqual(set(hull),{works.CASING,works.ENERGY,works.UPKEEP,works.BUS_IN,works.BUS_OUT,works.EBF,works.MUFFLER})
        # Water runs from the pump to the boiler, steam to every turbine, and each hatch gets two turbines.
        def joined(a,z):
            seen,todo=set(),[a]
            while todo:
                p=todo.pop()
                for side in SIDES:
                    q=go(p,side)
                    back={"up":"down","down":"up","north":"south","south":"north","east":"west","west":"east"}[side]
                    if q in b and q not in seen and ((p,side) in site.open or (q,back) in site.open):
                        seen.add(q)
                        if thin(b[q]): todo.append(q)
            return z<=seen
        self.assertTrue(joined((1,1,-13),{(2,1,-9)}))
        self.assertTrue(joined((3,2,-8),{(x,1,-8) for x in range(4,8)}))
        self.assertTrue(joined((5,1,-6),{(4,1,-8),(5,1,-8)}))
        self.assertTrue(joined((6,1,-6),{(6,1,-8),(7,1,-8)}))
        self.assertFalse(joined((5,1,-6),{(6,1,-8)}))
        self.assertEqual([f[x,1,-8] for x in range(4,8)],["south"]*4)
        self.assertEqual((f[2,1,-9],f[3,2,-8],f[5,1,-6],f[6,1,-6]),("north","east","north","north"))
        self.assertIn(((2,1,-10),"south"),site.shut)

    def test_base_map_answers_without_reading_everything(self):
        atlas=Atlas("w",":memory:")
        many=[((x,64,z),"g:pipe","far line","") for x in range(100,160) for z in range(60)]
        atlas.update([((0,64,0),"g:bender","machine row","bends"),*many],{"chests":{"m:iron":5},"bag":{"m:iron":2}},{"g:rod_mold":(1,"mold","g:extruder")})
        atlas.gauge("machine row power",22.5,"EU/t","estimate")
        atlas.tell("machine row","Built")
        brief=atlas.brief("g:bender now")
        self.assertEqual(brief["areas"]["far line"]["blocks"],3600)
        self.assertEqual((list(brief["opened"]),brief["stock"]["m:iron"]),(["machine row"],7))
        self.assertEqual(brief["readings"]["machine row power"]["source"],"estimate")
        self.assertIn("g:rod_mold",brief["already_owned_molds_and_catalysts"])
        self.assertLess(len(str(brief)),1500)
        self.assertEqual(atlas.near(0,0,3)[0][:4],(0,64,0,"g:bender"))
        self.assertEqual(atlas.verify([dict(pos=[0,64,0],block="m:chest")],[0,64,1])[0][2],"m:chest")

    def test_queue_respects_what_has_to_stand_before(self):
        asked=[]
        def pick(question,options,context=None):
            asked.append([v for v,_ in options])
            return options[-1][0]  # A model with its own taste.
        route=SimpleNamespace(chief=SimpleNamespace(pick=pick),keep=lambda **k: None,data={},works=None)
        agenda=Agenda(route)
        t=lambda name,after=(),reason=None: dict(name=name,tier="lv",after=after,done=lambda: False,work=print,why="",block=lambda: reason)
        agenda.tasks=lambda: [t("a"),t("b",["a"]),t("c"),t("d",["x"]),t("x",reason="no oil")]
        agenda.plan()
        self.assertEqual(agenda.order,["c","a","b"])
        self.assertEqual([s[0] for s in agenda.stages()],["c","a","b"])


GLUE=dict(id="g:c/sep",type="gtceu:centrifuge",ticks=1,**{"in":[dict(items=["g:resin"],count=1)],
    "out":[dict(items=["g:dust"],count=3),dict(fluids=["g:glue"],count=100)]})
HATCH=dict(id="g:a/hatch",type="gtceu:assembler",ticks=1,**{"in":[dict(fluids=["g:glue"],count=576),dict(items=["g:hull"],count=1)],"out":[dict(items=["g:hatch"],count=1)]})


class Bench:
    """Two machines with a tank each, and a bag."""
    def __init__(self):
        self.slots,self.tank={0:dict(item=UNIVERSAL)},{"up":{},"down":{}}
        self.resin,self.purged,self.log=20,[],[]
    def state(self): return dict(pos=[0,0,0],items=[dict(slot=i,count=1,**r) for i,r in self.slots.items()])
    def walk(self,*a,**k): pass
    def port(self,action,pos,side,item=None,slot=None):
        tank=self.tank["up" if pos==["a"] else "down"]
        if action=="inspect": return dict(tanks=[dict(fluid=f,amount=n) for f,n in tank.items()],items=[])
        self.log.append(action)
        cell=self.slots[slot]
        assert cell["item"]==item
        if action=="fill":
            tank[cell["fluid"]]=tank.get(cell["fluid"],0)+cell["amount"]
            self.slots[slot]=dict(item=item)
        else:
            assert not cell.get("fluid")
            f,n=next(iter(tank.items()))
            taken=min(1000,n)
            tank[f]=n-taken
            if not tank[f]: del tank[f]
            self.slots[slot]=dict(item=item,fluid=f,amount=taken)
    def do(self,action,item,slot):
        assert action=="purge"
        self.purged.append(self.slots[slot]["fluid"])
        self.slots[slot]=dict(item=item)
    def process(self,recipe,station,inputs,target,batches=1,tend=None):
        self.resin-=inputs["g:resin"]
        self.tank["down"]["g:glue"]=self.tank["down"].get("g:glue",0)+100*batches


class TestFuel(TestCase):
    def test_any_plank_of_the_pack_burns_but_plates_do_not(self):
        craft=lambda id,uses,makes: dict(id=id,type=CRAFT,**{"in":[dict(items=uses,count=1)],"out":[dict(items=[makes],count=4)]})
        rows=[craft("a",["minecraft:oak_planks","g:fir_planks","g:wood_plate"],"minecraft:stick"),craft("b",["g:fir_log"],"g:fir_planks"),
              craft("c",["g:fir_log"],"g:bark"),craft("d",["g:pulp"],"g:wood_plate")]
        self.addCleanup(BURN.pop,"g:fir_planks",None)
        Graph(dict(recipes=rows))
        self.assertEqual([k for k in BURN if k.startswith("g:")],["g:fir_planks"])
        with patch.dict(HOMEGROWN,wood="g:fir"): self.assertEqual(Factory.fuel(1000,Counter()),("g:fir_planks",4))


class TestTrips(TestCase):
    def test_staples_fill_the_bag_and_the_rest_comes_by_the_stack(self):
        state=dict(items=[dict(slot=i,item="g:tool",count=1) for i in range(6)])
        driver=SimpleNamespace(features={"longmine","loadout","single","trash"},state=lambda: state,updated=True)
        f=Factory(Graph(dict(recipes=[])),driver)
        f.had_hammer,f.hauling=True,True
        f.gross.update({"g:raw_tin":277,"g:raw_lead":4})
        trip=lambda k: f.trip(k,2,f.ahead(k))
        self.assertEqual([trip(k) for k in ("g:raw_tin","minecraft:coal","g:raw_lead","minecraft:sand")],[640,640,192,2])
        f.errand=True  # A short trip while a machine runs has to come back soon.
        self.assertEqual(f.ahead("g:raw_tin"),0)
        f.errand,f.had_hammer=False,False
        self.assertEqual(f.ahead("g:raw_tin"),0)

    def test_a_broken_hammer_ends_the_trip(self):
        """With iron at the base the next tool is a hammer, never a pickaxe, and nothing is dug by hand."""
        from planner import HAMMER,PICKS
        done=[]
        driver=SimpleNamespace(features={"single","loadout"},state=lambda: dict(items=[],pos=[0,0,0]),updated=True,
                               do=lambda *a,**k: done.append(a[0]))
        for iron,tool in ((40,HAMMER),(5,PICKS[0])):
            f=Factory(Graph(dict(recipes=[])),driver)
            f.had_hammer=True
            f.sources["g:raw_coal"]=("g:coal_ore",1)
            f.holdings=lambda: Counter({"minecraft:iron_ingot":iron})
            f.stock=lambda: Counter()
            f.locate=lambda key,ore,tier: (ore,tier)
            f.spare=f.outfit=lambda *a: None
            made=[]
            f.ensure=lambda item,n=1,trail=(): made.append(item)
            f.collect("g:raw_coal",64,())
            self.assertEqual(made,[tool])
        self.assertNotIn("mine",done)


class TestPace(TestCase):
    def test_waiting_time_goes_into_the_rest_of_the_job(self):
        made=lambda id,kind,needs,out,eu=0: {"id":id,"type":kind,"ticks":100,"tickIn":[dict(eu=eu)],"in":[dict(items=[i],count=1) for i in needs],"out":[dict(items=[out],count=1)]}
        graph=Graph(dict(recipes=[made("dust","m",["g:log"],"g:dust",2),made("board",CRAFT,["g:dust"],"g:board"),made("frame",CRAFT,["g:rod"],"g:frame"),
                                  made("wire","w",["g:ingot"],"g:wire",7),made("plate","b",["g:ingot"],"g:plate",24)]))
        owned=Counter({"g:log":9,"g:rod":9,"g:ingot":9})
        electric=dict(electric=True,volts=32)
        f=Factory(graph,SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(owned.items())])),dict(m=electric,w=electric,b=electric))
        f.jobs=[dict(item=f"g:{i}",recipe=i,batches=2) for i in ("board","plate","frame","wire")]
        f.todo,f.making,f.running={f"g:{i}":2 for i in ("board","plate","frame","wire")},{"g:dust"},{"m":2}
        self.assertEqual(f.early("g:dust"),"g:frame")  # The board needs the dust, and the bender more power than is left.
        self.assertEqual(f.early("g:dust",{"g:frame"}),"g:wire")
        self.assertIsNone(f.early("steam",{"g:frame"}))  # Another machine would use up what the first one waits for.
        jobs,f.jobs,f.todo=f.jobs,[dict(item="g:big",recipe="frame",batches=4)],{"g:big":4}
        for spare,found in ((6,None),(5,"g:frame")):  # The job itself still needs four of the nine rods.
            f.spares={"g:frame":spare}
            self.assertEqual(f.early("steam",{"g:big"}),found)
        self.assertEqual(f.early("steam"),"g:big")  # The job goes before anything spare.
        f.jobs,f.todo,f.spares=jobs,{f"g:{i}":2 for i in ("board","plate","frame","wire")},{}
        def ensure(item,n): owned[item]=n
        f.ensure=ensure
        f.make_early("g:frame")
        self.assertEqual((owned["g:frame"],list(f.todo),f.making),(2,["g:board","g:plate","g:wire"],{"g:dust"}))
        def fail(item,n):
            owned[item]+=1
            raise Blocked("no")
        f.ensure=fail
        with self.assertRaises(Blocked): f.make_early("g:wire")
        self.assertEqual(f.todo,{"g:wire":1,"g:board":2,"g:plate":2})

    def test_spare_parts_do_not_keep_the_job_waiting(self):
        """58 spare glass tubes took hours of steam, and 61 wood dust five minutes at the macerator."""
        from chief import Chief
        recipe=lambda id,kind,ticks,eu,made: {"id":id,"type":kind,"ticks":ticks,"tickIn":[dict(eu=eu)],"in":[dict(items=["g:sand"],count=1)],"out":[dict(items=[made],count=1)]}
        graph=Graph(dict(recipes=[recipe("s/tube","s",160,16,"g:tube"),recipe("e/dust","e",98,2,"g:dust"),recipe("e/wire","e",20,2,"g:wire")]))
        stations={"s":dict(slow=2),"e":dict(electric=True,volts=32)}
        factory=SimpleNamespace(graph=graph,stations=stations,holdings=lambda: Counter({"g:sand":1000}),advisor=None)
        route=SimpleNamespace(factory=factory,log=Mock(),stage="",through="lv",smeltery=SimpleNamespace(positions=lambda: []))
        chief=Chief(route)
        spare={}
        for item in ("tube","dust","wire"):
            goals=Counter({"g:goal":1})
            chief.future=Counter({f"g:{item}":64})
            plan=dict(jobs=[dict(item=f"g:{item}",made=1)])
            graph.by_item["g:goal"]=[{"id":"goal","type":CRAFT,"width":1,"height":1,"in":[dict(items=[f"g:{item}"],count=1)],"out":[dict(items=["g:goal"],count=1)]}]
            graph.by_id["goal"]=graph.by_item["g:goal"][0]
            spare[item]=chief.amounts(goals,plan).get(f"g:{item}",0)
        self.assertEqual(spare,dict(tube=0,dust=24,wire=63))

    def test_a_steam_press_takes_what_its_boiler_carries(self):
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set(),updated=True))
        press=lambda eu,ticks: dict(ticks=ticks,tickIn=[dict(eu=eu)],out=[dict(items=["g:x"],count=1)],**{"in":[dict(items=["g:y"],count=1)]})
        steam=dict(own=True,slow=2,batch=8)
        self.assertEqual(f.load(press(4,80),steam,"g:x"),29)
        self.assertEqual(f.load(press(2,80),steam,"g:x"),64)
        self.assertEqual(f.load(press(16,200),steam,"g:x"),8)  # Never less than before.
        self.assertEqual(f.load(press(4,80),dict(own=True,batch=8),"g:x"),8)  # A blast furnace is no steam machine.

    def test_dust_ground_for_an_alloy_is_not_smelted_back(self):
        done=[]
        rows=[dict(id=k,type="minecraft:smelting",out=[dict(items=["minecraft:copper_ingot"],count=1)],**{"in":[dict(items=[k],count=1)]})
              for k in ("gtceu:copper_dust","gtceu:raw_copper")]
        for stock,used in ((dict([("gtceu:copper_dust",60)]),[]),({"gtceu:copper_dust":60,"gtceu:raw_copper":20},["gtceu:raw_copper"])):
            done.clear()
            factory=SimpleNamespace(early=lambda *a: None,stock=lambda: Counter(stock),outlook=Counter({"minecraft:copper_ingot":40}),stations={},
                                    graph=SimpleNamespace(options=lambda key,*a: rows if key=="minecraft:copper_ingot" else []))
            smeltery=SimpleNamespace(number=6,busy=False,process=lambda r,*a: done.append(r["id"]) or True)
            route=SimpleNamespace(factory=factory,smeltery=smeltery,data={},skipped=set(),log=SimpleNamespace(event=lambda *a,**k: None))
            Progress.errand(route,"x",30)
            self.assertEqual(done,used)


class TestChain(TestCase):
    def test_a_stop_tells_what_the_item_was_for(self):
        def ensure(key,count,more=()):
            if not more: raise Blocked("No route")
            ensure(*more)
        try: ensure("g:circuit",4,("g:raw_coal",9))
        except Blocked as e: self.assertRegex(Progress.chain(e),"4 circuit > 9 raw_coal$")


class TestLiquids(TestCase):
    def setUp(self):
        import planner
        self.addCleanup(planner.POURED.pop,"g:glue",None)
        planner.POURED["g:glue"]="g:c/sep"
        self.graph=Graph(dict(recipes=[GLUE,HATCH,dict(id="g:r/cat",type="g:reactor",ticks=1,**{"in":[dict(fluids=["g:iron"],count=100,chance=0),
            dict(items=["g:seed"],count=1,chance=0)],"out":[dict(items=["g:x"],count=1)]})]))
        self.bench=Bench()
        def ensure(item,n=1): self.bench.slots[max(self.bench.slots)+1]=dict(item=item)
        self.assembler,centrifuge=dict(pos=["a"],stand=[0,0,0]),dict(pos=["c"],stand=[0,0,0],batch=8)
        factory=SimpleNamespace(graph=self.graph,stations={"gtceu:assembler":self.assembler,"gtceu:centrifuge":centrifuge},prepare={},
                                ensure=ensure,stock=lambda: Counter({"g:resin":self.bench.resin}))
        self.route=SimpleNamespace(factory=factory,driver=self.bench,chief=SimpleNamespace(pick=lambda q,o,c=None: o[0][0]))
        self.liquids=Liquids(self.route)

    def test_glue_travels_in_a_cell(self):
        recipe=self.graph.by_id["g:a/hatch"]
        self.assertEqual((recipe["pour"]["amount"],recipe["in"][0]),(576,dict(items=["g:resin"],count=6)))
        self.liquids.supply(self.assembler,recipe,2)
        self.assertGreaterEqual(self.bench.tank["up"]["g:glue"],1152)
        self.assertEqual(self.bench.resin,20-12)

    def test_leftovers_are_cleared_and_catalysts_stay(self):
        self.bench.tank["up"]={"g:tin":24}
        self.liquids.supply(self.assembler,self.graph.by_id["g:a/hatch"],1)
        self.assertEqual((self.bench.purged,set(self.bench.tank["up"])),(["g:tin"],{"g:glue"}))
        self.bench.tank["up"]={"g:iron":100}
        self.liquids.clear(self.assembler)
        self.assertEqual((self.bench.purged,self.liquids.held()[0]["fluid"]),(["g:tin"],"g:iron"))
        self.assertEqual((self.liquids.role("g:iron"),lasting(self.graph.by_id["g:r/cat"])),("catalyst",["g:seed"]))
