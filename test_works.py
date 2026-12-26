"""Build every structure of the blast furnace line in a small block world, and carry liquids in cells."""
from contextlib import nullcontext
from collections import Counter
from contextlib import redirect_stdout
import io
from math import dist, floor
from pathlib import Path
from types import SimpleNamespace
import runner
import re
import planner
from unittest import TestCase
from unittest.mock import Mock, patch

import lines
import works
from agenda import EARLY, WHY, Agenda
from atlas import Atlas
from liquids import Liquids
from planner import BURN, CRAFT, Factory, Graph, HOMEGROWN, UNIVERSAL, lasting, poured
from progress import Progress
from runlog import Quiet
from runner import Blocked, Halt, Left

SIDES={"north":(0,0,-1),"south":(0,0,1),"west":(-1,0,0),"east":(1,0,0),"up":(0,1,0),"down":(0,-1,0)}
REACH=4.5
go=lambda p,side: tuple(a+b for a,b in zip(p,SIDES[side]))
thin=lambda block: block.endswith(("_pipe","_cable","torch"))


class Site:
    def __init__(self):
        self.blocks,self.front,self.open,self.shut={},{},set(),set()
        self.floor={(x,0,z) for x in range(16) for z in range(16)}|{(x+a,0,z+b) for x,_,z in (*works.YARD,works.FIELD,works.WELL,works.EAST,works.EAST2) for a in range(works.WIDE) for b in range(works.WIDE)}

    def machine_row(self):
        """Its power house is not one of these plans."""
        self.blocks.update({tuple(p["at"]):p["block"] for p in (*lines.power_house().values(),*lines.second_house().values())})
        self.blocks.update({(x,1,4):lines.WIDE for x in range(5,15)}|{(6,1,3):"g:bender",(9,1,5):"g:lathe"})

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
                assert hold in self.blocks and (go(at,"up") not in self.blocks or thin(s["item"])) and self.sees(feet,hold),f"Nothing beside {s}"
                # The side it hangs on must face the bot.
                assert sum((f-h)*d for f,h,d in zip(feet,hold,SIDES[s["side"]]))>=1,f"Hidden side {s}"
            self.blocks[at]=s["item"]
        elif s["do"]=="take": assert self.blocks.pop(at)==s["item"],s
        elif s["do"]=="clear": self.blocks.pop(at,None)
        elif s["do"]=="tap": assert at in self.blocks,s
        elif s["do"]=="climb": assert s["feet"]==(at[0],at[1]-1,at[2]) and at not in self.blocks,s
        elif s["do"]=="face": self.front[at]=s["side"]
        elif s["do"]=="empty": assert self.blocks[at]==s["item"],s
        elif s["do"]=="connect":
            assert go(at,s["side"]) in self.blocks or (at,s["side"]) in self.open,f"Nothing to connect {s}"
            self.open.add((at,s["side"]))
        elif s["do"]=="shutter":
            assert (at,s["side"]) in self.open
            self.shut.add((at,s["side"]))


class TestWorks(TestCase):
    def test_the_machine_row_forgets_its_boilers_once_it_has_generators(self):
        data=dict(platform=dict(corner=[0,0,0]),plant=dict(second=True))
        looked=[]
        route=SimpleNamespace(data=data,driver=None,keep=lambda **a: data.update(a),factory=SimpleNamespace(both=0,stations={}),oil=SimpleNamespace(row=lambda: looked.append(1)))
        plant=lines.Plant(route)
        load=dict(ticks=1200,tickIn=[dict(eu=30)])
        self.assertEqual((len(plant.boilers()),plant.cold(),plant.fits(load)<64),(6,True,True))
        plant.start_engines()
        for p in (plant,lines.Plant(route)):  # The same after a restart.
            p.raise_power(load,64)
            p.keep_warm()
            self.assertEqual((p.boilers(),p.cold(),p.fits(load),route.factory.both),([],False,64,planner.BOTH*3))
        self.assertEqual(len(looked),2)

    def test_a_bot_in_its_own_way_comes_from_the_other_side(self):
        """It stopped at the near edge of its block, half over the place for the first gas turbine."""
        walked,placed=[],[]
        def do(action,**a):
            if len(walked)<3: raise Blocked("Placement requires clear air over reachable solid ground")
            placed.append((a["x"],a["y"],a["z"]))
        route=SimpleNamespace(data={},factory=SimpleNamespace(stock=lambda: Counter(g=1)),plant=SimpleNamespace(spot=lambda at: list(at)),
            keep=lambda **k: None,driver=SimpleNamespace(walk=lambda p,recover=False: walked.append(list(p)),do=do))
        w=works.Works(route)
        w.step("oil turbines",0,dict(do="place",at=(2,1,-8),item="g",feet=(2,1,-9),side="up"))
        self.assertEqual((walked,placed),([[2,1,-9],[2,1,-10],[2,1,-9]],[(2,1,-8)]))

    def test_a_build_goes_on_at_the_real_block_after_an_interruption(self):
        """The four turbines were back in a chest, so the bag held fewer than before, and the first one counted as placed."""
        first,second=works.PLANS["oil turbines"]()[10:12]
        for there,wanted in ((None,first),(first["item"],second)):
            began=[]
            route=SimpleNamespace(data=dict(works={"oil turbines":dict(step=10,left=4)}),keep=lambda **k: None,driver=SimpleNamespace(walk=lambda *a,**k: None),
                factory=SimpleNamespace(stock=lambda: Counter(),batch=lambda goals: None,ensure=lambda *a: None),plant=SimpleNamespace(spot=lambda at: at,block_at=lambda p: there))
            w=works.Works(route)
            def step(name,i,s):
                began.append(s)
                raise Blocked("enough")
            w.step=step
            with self.assertRaisesRegex(Blocked,"enough"): w.build("oil turbines")
            self.assertEqual((first["do"],began),("place",[wanted]))

    def test_everything_can_be_built_and_forms(self):
        site=Site()
        for name,plan in works.PLANS.items():
            for i,s in enumerate(plan() if name!="strong furnace" else ()):  # That one has a test of its own.
                if name=="row turbines" and not i: site.machine_row()
                if name=="old steam line" and not i: steam=dict(site.blocks),set(site.open)  # Until then the turbines need the boilers.
                with self.subTest(name=name,step=i):
                    site.step(s)
                    # The bot stops at the edge of a block, and then reaches into the next one. Older plans stand already.
                    if name=="water line" and s["do"]=="place": self.assertGreaterEqual(max(abs(s["at"][0]-s["feet"][0]),abs(s["at"][2]-s["feet"][2])),2,s)
        b,f=site.blocks,site.front
        # The electric blast furnace. Its core has to be air.
        self.assertEqual((b[6,1,-4],b[6,4,-5]),(works.EBF,works.MUFFLER))
        self.assertNotIn((6,2,-5),b)
        self.assertNotIn((6,3,-5),b)
        ring=[(x,y,z) for x in (5,6,7) for y in (2,3) for z in (-6,-5,-4) if (x,z)!=(6,-5)]
        self.assertEqual({b[p] for p in ring},{works.HOT_COIL})  # Every one of the old ones came out.
        hull=Counter(b[x,y,z] for x in (5,6,7) for y in (1,4) for z in (-6,-5,-4))
        self.assertGreaterEqual(hull[works.CASING],9)
        self.assertEqual((hull[works.ENERGY],hull[works.UPKEEP]),(2,1))
        self.assertEqual(set(hull),{works.CASING,works.ENERGY,works.UPKEEP,works.BUS_IN,works.BUS_OUT,works.EBF,works.MUFFLER})
        # Steam reaches every turbine, and each hatch gets two turbines.
        def joined(a,z,b=b,open=site.open):
            seen,todo=set(),[a]
            while todo:
                p=todo.pop()
                for side in SIDES:
                    q=go(p,side)
                    back={"up":"down","down":"up","north":"south","south":"north","east":"west","west":"east"}[side]
                    if q in b and q not in seen and ((p,side) in open or (q,back) in open):
                        seen.add(q)
                        if thin(b[q]): todo.append(q)
            return z<=seen
        self.assertTrue(joined((4,2,-8),{(x,1,-8) for x in range(4,8)}))
        w=works.Works.__new__(works.Works)
        boilers={tuple(k["at"]):k["front"] for k in w.field()}
        self.assertEqual((len(boilers),{b[p] for p in boilers}),(16,{works.KETTLE}))
        self.assertGreaterEqual(15*len(boilers),2*120)  # One load takes 120 EU a tick.
        self.assertTrue(joined((4,2,-8),set(boilers),*steam))
        for at,front in boilers.items(): self.assertEqual((f[at],go(at,front) in b),(front,True))
        # Water reaches every boiler at its front, where no steam comes out, and never touches the steam pipe.
        water={p for p,k in b.items() if k==works.WATER_PIPE}
        self.assertTrue(joined((-5,2,-22),set(boilers)|{(-5,1,-22)}))
        self.assertTrue(all((go(at,front),{"north":"south","south":"north"}[front]) in site.open for at,front in boilers.items()))
        self.assertFalse(any(b.get(go(p,side))==works.STEAM_PIPE for p,side in site.open if p in water))
        # The pump, from its front, which is the last of three rows.
        for z,rows in ((-23,("XXXX","  F ","  F ")),(-22,("XXHX","F  F","FFFF")),(-21,("SXXX","  F ","  F "))):
            for y,row in enumerate(rows,1):
                for x,c in enumerate(row,-7):
                    if c!=" ": self.assertEqual(b.get((x,y,z)),dict(X=works.DECK,F=works.FRAME,H=works.PUMP_HATCH,S=works.PUMP)[c],(x,y,z))
        self.assertEqual((f[-5,1,-22],f[-7,1,-21]),("up","south"))
        self.assertTrue(joined((5,1,-6),{(4,1,-8),(5,1,-8)}))
        # Clean naphtha reaches all four generators, and every one of them is open to the cable. Two gas turbines were not.
        burners={(x,1,-8) for x in range(4,8)}
        self.assertEqual({b[p] for p in burners},{works.GENERATOR})
        self.assertTrue(joined((2,2,-7),burners))
        self.assertTrue(joined((4,1,-7),burners|{works.SPLITTER}))
        hatches={(x,1,-6) for x in (5,6)}
        self.assertEqual({b[p] for p in hatches},{works.ENERGY})
        self.assertTrue(joined((3,1,-7),burners|hatches))  # Two hatches of two amperes for four generators.
        self.assertTrue(joined((1,2,-7),{works.WASHER,works.STILL}))
        self.assertEqual({b[x,1,-7] for x in (1,2,3,4,5)},{works.THICK})
        self.assertTrue(joined((3,1,4),{(4,1,4),(4,2,4)}))
        self.assertTrue(joined((5,1,4),{(4,1,4)}) and joined((5,2,4),{(4,2,4)}))
        self.assertEqual((f[4,1,4],f[4,2,4],works.KETTLE in {b.get((x,y,z)) for x in (3,4) for y in (1,2) for z in (3,4,5)}),("east","east",False))
        self.assertTrue(joined((6,1,-6),{(6,1,-8),(7,1,-8)}))
        self.assertEqual([f[x,1,-8] for x in range(4,8)],["south"]*4)
        self.assertEqual((f[5,1,-6],f[6,1,-6]),("north","north"))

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

    def test_the_oven_has_boilers_crates_and_an_open_aisle(self):
        site=Site()
        for s in works.PLANS["steam oven"](): site.step(s)
        b,f=site.blocks,site.front
        for z in (-12,-10):  # A bus trades with the block that it looks at.
            self.assertEqual((f[5,2,z],b[4,2,z]),("west",works.CRATE))
        for x in works.KETTLES:  # Steam never leaves by the front.
            self.assertEqual((b[x,1,-14],f[x,1,-14],b[x,1,-13]),(works.KETTLE,"north",works.STEAM_PIPE))
            self.assertIn(((x,1,-13),"north"),site.open)
        self.assertEqual((b[7,1,-12],f[7,1,-12]),(works.STEAM_HATCH,"north"))
        self.assertTrue({((x,1,-13),"east") for x in range(3,7)}|{((7,1,-13),"south")}<=site.open)
        w=works.Works.__new__(works.Works)
        w.route=SimpleNamespace(plant=SimpleNamespace(spot=list,off_grid=nullcontext,start_engines=lambda: None))
        self.assertEqual(w.crates(),([4,2,-12],[4,2,-10],[4,1,-11]))
        self.assertEqual([b[tuple(k["at"])] for k in w.kettles()],[works.KETTLE]*4)
        # With everything built, there is still a way on foot to all places where work goes on.
        for name in ("steam grinder","boiler field","water line","turbines","blast furnace power"):
            for s in works.PLANS[name](): site.step(s)
        free=lambda x,z: (x,0,z) in site.floor and (x,1,z) not in b and (x,2,z) not in b
        seen,todo=set(),[(0,-1)]
        while todo:
            x,z=todo.pop()
            for p in ((x+1,z),(x-1,z),(x,z+1),(x,z-1)):
                if p not in seen and free(*p): seen.add(p); todo.append(p)
        stands=[w.crates()[2],w.steamy(works.GRINDER_AT)["stand"],*(k["stand"] for k in (*w.kettles(),*w.field())),[6,1,-2]]
        self.assertLessEqual({(p[0],p[2]) for p in stands},seen)

    def test_a_rare_by_product_is_tried_until_it_comes(self):
        """Gallium comes out of one in three crushed ores. A load without any is no failure."""
        import planner
        key,ore="gtceu:gallium_dust","g:crushed"
        r={"id":planner.RARE[key],"type":"gtceu:thermal_centrifuge","ticks":400,"tickIn":[dict(eu=30)],"in":[dict(items=[ore],count=1)],
           "out":[dict(items=["g:refined"],count=1),dict(items=[key],count=1,chance=3333,maxChance=10000)]}
        graph=Graph(dict(recipes=[r]))
        self.assertAlmostEqual(planner.output_count(r,key),.2,2)
        self.assertEqual(planner.output_count({**r,"id":"g:other"},key),0)  # Nobody plans with other chances.
        job=graph.expand(key,2,Counter({ore:99}),{r["type"]:dict(electric=True,volts=32)})["jobs"][0]
        self.assertEqual((job["batches"],job["made"]),(11,2))
        bag,loads=Counter({ore:99}),[]
        driver=SimpleNamespace(features=set(),updated=True,station=lambda k: None,walk=lambda *a,**k: None,settle=lambda *a: None,reclaim=lambda *a: None)
        f=Factory(graph,driver)
        f.stock=f.holdings=lambda: Counter(bag)
        f.stations[r["type"]]=dict(block="g:tc",pos=[0,0,0],own=True,batch=64,mixed=True,electric=True,volts=32)
        def process(recipe,station,inputs,target,*rest):
            bag[ore]-=inputs[ore]
            loads.append(inputs[ore])
            bag[key]+=(won:=len(loads)==3)
            return int(won)
        driver.process=process
        f.ensure(key,1)
        self.assertEqual((loads,bag[key]),([6]*3,1))
        bag[key]=0
        with self.assertRaises(Blocked): f.ensure(key,1)

    def test_the_field_is_lit_for_a_whole_load(self):
        """A furnace that runs out of steam loses its progress, and cold boilers give nothing for ten minutes."""
        class Boilers:
            carry=4
            def __init__(self,heat,steam): self.heat,self.steam,self.coal,self.looks=heat,steam,[],0
            def look(self,b):
                self.looks+=1
                return 9000,5,self.heat,self.steam,True
            def tend(self,b,coal): self.coal.append((coal,self.carry))
        def lit(plant,ticks,eu,batches):
            w=works.Works.__new__(works.Works)
            waits=[]
            def meanwhile(limit,what):
                waits.append(what)
                plant.heat,plant.steam=1000,plant.steam+4000
                return True
            fetched=[]
            w.route=SimpleNamespace(plant=plant,fetch=lambda i,n: fetched.append(n),coal=lambda n: (self.assertFalse(plant.coal),dug.append(n)))
            w.factory=SimpleNamespace(stock=Counter)
            w.driver=SimpleNamespace(meanwhile=meanwhile)
            w.fire(dict(ticks=ticks,tickIn=[dict(eu=eu)]),batches)
            return waits,fetched
        dug=[]
        plant=Boilers(20,0)
        waits,fetched=lit(plant,320,100,21)
        self.assertEqual((waits,plant.carry),(["furnace steam"],4))  # Hot, and 64,000 mB for the start.
        self.assertEqual(plant.coal,[(25,12)]*16)  # 15 to heat up and 10 for the load.
        self.assertEqual((fetched,dug),([400],[320]))  # Five are in each boiler. The rest comes before the first one is lit.
        plant=Boilers(1000,16000)
        self.assertEqual(lit(plant,320,100,21)[0],[])
        self.assertEqual(plant.coal,[(10,12)]*16)
        self.assertEqual(lit(Boilers(1000,0),884,120,10)[0],["furnace steam"]*2)  # It takes a little more than they make.

    def test_the_oven_comes_early_and_the_rest_waits(self):
        route=SimpleNamespace(data={"queue":dict(order=["steam oven","blast furnace strip","lv_alloy_smelter"])},works=SimpleNamespace(stages=lambda: []))
        agenda=Agenda(route)
        agenda.tasks=lambda: [dict(name=n,done=lambda: False,work=lambda: None) for n in ("blast furnace strip","lv_alloy_smelter","turbines","steam oven")]
        self.assertEqual([s[0] for s in agenda.stages(EARLY)],["steam oven","blast furnace strip","lv_alloy_smelter"])
        self.assertEqual(set(WHY),{"steam grinder"})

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


def fields():
    """What the bridge accepts for each action, read from its source. Any other field gets the whole command refused."""
    text=(Path(__file__).parent/"src/main/java/dev/autoplayer/Command.java").read_text(encoding="utf8")
    found={}
    for names,body in re.findall(r'case ((?:"[a-z_]+",?)+)\s*->\s*(.*?);',text,re.S):
        for name in re.findall('"([a-z_]+)"',names):
            found.setdefault(name,[]).extend({*re.findall('"([a-z]+)"',row)}-{"action","session"} for row in re.findall(r"Set\.of\((.*?)\)",body,re.S))
    return found


class TestCommands(TestCase):
    def test_every_building_step_is_a_command_the_bridge_knows(self):
        """The run ended at the finished blast furnace, because maintenance was asked for with a side."""
        known=fields()
        self.assertIn(set("xyz"),known["maintain"])
        for name,plan in works.PLANS.items():
            bag,chest,walks,sent=Counter(),Counter(s["item"] for s in plan() if s["do"]=="place"),[],Counter()
            def do(action,**a):
                self.assertIn(set(a),known[action],action)
                sent[action]+=1
                if action=="place": bag[a["item"]]-=1
                if action=="maintain": return dict(left=int(sent[action]<2),missing=["crowbar"] if sent[action]<2 else [])
                return dict(block=next((s["item"] for s in plan() if s["do"]=="formed"),None),isFormed="true",items=[]) if action=="inspect" else {}
            def restock(item,n):
                walks.append(item)
                moved=min(n-bag[item],chest[item])
                bag[item]+=moved
                chest[item]-=moved
            made=[]
            route=SimpleNamespace(data=dict(platform=dict(corner=[0,0,0]),works={}),keep=lambda **a: route.data.update(a),oil=SimpleNamespace(level=lambda *a: (None,0)),plant=SimpleNamespace(spot=list,off_grid=nullcontext,start_engines=lambda: None,block_at=lambda p: None),
                factory=SimpleNamespace(stock=lambda: bag,restock=restock,ensure=lambda i,n=1: made.append(i)),
                driver=SimpleNamespace(do=do,walk=lambda *a,**k: None,port=lambda action,pos,side="up",**a: do(action,**dict(zip("xyz",pos)),side=side,**a)))
            w=works.Works.__new__(works.Works)
            w.route,w.factory,w.driver=route,route.factory,route.driver
            for i,s in enumerate(plan()): w.step(name,i,s)
            self.assertFalse(+bag+ +chest,name)
            self.assertEqual(len(walks),len(set(walks)),name)  # Every kind in one walk.
            self.assertEqual(made,["gtceu:iron_crowbar"] if sent["maintain"] else [],name)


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
        f.home,f.outlook["g:raw_tin"],f.sources["g:raw_tin"]=[0,64,0],300,("g:tin_ore",2)
        for spot,brings in (((30,40,0),64),((60,-8,0),256)):  # Far away the way costs more than the mining.
            f.spots={"g:tin_ore":spot}
            self.assertEqual((trip("g:raw_tin"),f.remote("g:raw_tin")),(brings,brings>64))
        f.outlook["g:raw_tin"]=90
        self.assertEqual(trip("g:raw_tin"),90)  # Never more than the plan needs.
        f.outlook.clear()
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
        f.jobs=[dict(item=f"g:{i}",recipe=i,batches=2,made=2) for i in ("board","plate","frame","wire")]
        f.todo,f.making,f.running={f"g:{i}":2 for i in ("board","plate","frame","wire")},{"g:dust"},{"m":2}
        self.assertEqual(f.early("g:dust"),"g:plate")  # The board needs the dust. The steam for the bender carries two more EU.
        f.running={"m":7}
        self.assertEqual(f.early("g:dust"),"g:frame")  # But not seven.
        self.assertEqual([f.carries(l) for l in ([24],[24,2],[2,24],[24,7],[24,2,2],[12,7],[12,8])],[True,True,True,False,False,True,False])
        self.assertEqual(f.early("g:dust",{"g:frame"}),"g:wire")
        self.assertIsNone(f.early("steam",{"g:frame"}))  # Another machine would use up what the first one waits for.
        self.assertEqual(f.early("small boiler",{"g:frame"}),"g:wire")  # A steam machine on its own boiler takes nothing from the turbines.
        jobs,f.jobs,f.todo=f.jobs,[dict(item="g:big",recipe="frame",batches=4,made=4)],{"g:big":4}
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

    def test_the_next_machine_starts_on_what_is_already_there(self):
        """270 of 400 rubber dust lay in a chest for minutes while the smelter that turns it into rubber stood still."""
        recipe=lambda id,kind,needs,out: {"id":id,"type":kind,"ticks":100,"tickIn":[dict(eu=2)],"in":[dict(items=[i],count=n) for i,n in needs.items()],"out":[dict(items=[out],count=1)]}
        graph=Graph(dict(recipes=[recipe("dust","m",{"g:log":1},"g:dust"),recipe("rubber","a",{"g:dust":3,"g:sulfur":1},"g:rubber")]))
        for dust,sulfur,lots in ((60,99,16),(30,99,10),(21,99,0),(60,5,0)):
            owned=Counter({"g:dust":dust,"g:sulfur":sulfur,"g:log":99})
            f=Factory(graph,SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(owned.items())])),
                      dict(m=dict(electric=True,volts=32,batch=64),a=dict(electric=True,volts=32,batch=16)))
            f.jobs=[dict(item="g:dust",recipe="dust",batches=99,made=99),dict(item="g:rubber",recipe="rubber",batches=40,made=40)]
            f.todo,f.making,f.running,f.rank={"g:rubber":40},{"g:dust"},{"m":2},{"g:rubber":0}
            self.assertEqual(f.early("g:dust"),"g:rubber" if lots else None)
            if not lots: continue
            f.ensure=lambda item,n: owned.update({item:lots,"g:dust":-3*lots,"g:sulfur":-lots})
            f.make_early("g:rubber")
            self.assertEqual((f.todo,f.taken["g:dust"],owned["g:dust"]),({"g:rubber":40-lots},3*lots,dust-3*lots))
            del f.ensure
            f.ensure("g:dust",dust)  # What was used up is not made again.
            self.assertFalse(f.taken)

    def test_parts_put_away_while_glue_is_made_come_back(self):
        """Two crates for the buses went into storage during three minutes of glue, and then the assembler could not be loaded."""
        chest,bag,put=Counter(),Counter({"g:hull":2,"g:crate":2,"g:resin":4}),[]
        driver=runner.Driver.__new__(runner.Driver)
        driver.resting={}
        driver.leave=driver.switch=None
        driver.state=lambda: dict(pos=[0,0,0],items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate((+bag).items())])
        driver.port=lambda *a,**k: dict(block="g:assembler",items=[],tanks=[])
        driver.walk=lambda *a,**k: put.append("back")
        def refill(item,n): bag[item]+=chest.pop(item)
        driver.refill=refill
        def supply(*a): chest["g:crate"]=bag.pop("g:crate")
        driver.liquids=SimpleNamespace(supply=supply,used=lambda *a: None)
        def transfer(action,pos,side,item,count):
            self.assertGreaterEqual(bag[item],count)
            put.append(item)
        driver.transfer,driver.finish=transfer,lambda job,tend,**k: put.append("run")
        recipe=dict(ticks=20,pour=dict(item="g:resin"),**{"in":[],"out":[dict(items=["g:bus"],count=1)]})
        driver.process(recipe,dict(block="g:assembler",pos=[0,0,0],stand=[0,0,0],own=True,mixed=True),{"g:hull":2,"g:crate":2,"g:resin":4},"g:bus",batches=2)
        self.assertEqual(put[-4:],["back","g:hull","g:crate","run"])

    def test_side_work_leaves_the_furnace_alone(self):
        """A look for leftovers of an earlier run took out the bronze that was cooking, and the bot waited 90 seconds for nothing."""
        for running,looks in (({},1),({planner.SMELT:0},0)):
            bag,taken=Counter({"g:dust":4}),[]
            def do(action,recipe=None,count=1,**a):
                bag["g:ingot"]+=count
                return dict(times=count)
            smelt={"id":"cook","type":planner.SMELT,"ticks":200,"tickIn":[],"in":[dict(items=["g:dust"],count=1)],"out":[dict(items=["g:ingot"],count=1)]}
            hand={"id":"g:ingot","type":CRAFT,"grid":[1,1],"in":[dict(items=["g:dust"],count=1)],"out":[dict(items=["g:ingot"],count=1)]}
            f=Factory(Graph(dict(recipes=[hand,smelt])),SimpleNamespace(features=set(),do=do,station=lambda kind: [0,0,0],reclaim=lambda *a: taken.append(a),
                state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(bag.items())])),{})
            f.running=running
            f.ensure("g:ingot",1)
            self.assertEqual(len(taken),looks)
        # And the same when the side work is a smelt itself. The bank may take it, the furnace of the job may not.
        f=Factory(Graph(dict(recipes=[smelt])),f.driver,{})
        f.running,f.workstation={planner.SMELT:0},lambda *a: [0,0,0]
        bag["g:ingot"]=0
        with self.assertRaisesRegex(Blocked,"in use"): f.ensure("g:ingot",1)
        def bank(r,key,n,path):
            bag[key]+=n
            return True
        f.parallel_smelts=bank
        f.ensure("g:ingot",1)
        self.assertEqual((bag["g:ingot"],taken),(1,[]))

    def test_spare_plates_wait_for_the_bender(self):
        """While coal was on its way, the bender was hidden, and 24 spare plates were to be hammered out of 48 steel."""
        made=lambda id,kind,n: {"id":id,"type":kind,"ticks":60,"tickIn":[dict(eu=8)] if kind=="b" else [],"in":[dict(items=["g:steel"],count=n)],"out":[dict(items=["g:plate"],count=1)]}
        bender=dict(b=dict(electric=True,volts=32))
        f=Factory(Graph(dict(recipes=[made("a_bent","b",1),made("hammered",CRAFT,2)])),SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=0,item="g:steel",count=64)])),dict(bender))
        f.graph.favourite=lambda key,stations=(): "a_bent" if "b" in stations else None
        f.spares={"g:plate":24}
        self.assertEqual(f.early("coal"),"g:plate")
        f.stations.clear()
        f.hidden=bender
        self.assertIsNone(f.early("coal"))
        f.hidden={}  # A base without a bender does it by hand.
        self.assertEqual(f.early("coal"),"g:plate")

    def test_more_of_a_part_means_new_ones_and_not_those_in_the_chest(self):
        bag,chest,made=Counter({"g:screw":2}),Counter({"g:screw":9,"g:nail":999}),[]
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(bag.items())])),{})
        def restock(item,n):
            moved=min(chest[item],max(0,n-bag[item]))
            chest[item]-=moved
            bag[item]+=moved
        def ensure(item,n):
            restock(item,n)
            made.append(max(0,n-bag[item]))
            bag[item]=max(bag[item],n)
        f.restock,f.ensure,f.holdings=restock,ensure,lambda: bag+chest
        f.todo={"g:screw":4,"g:nail":5}
        f.make_early("g:screw")
        self.assertEqual((made,bag["g:screw"]),([4],15))
        self.assertFalse(f.local)
        f.local=True
        with self.assertRaises(Blocked): f.gather("g:ore",1,())  # Not while a machine is waiting for the bot.
        f.bring("g:nail")  # Too many for the bag.
        self.assertEqual(bag["g:nail"],0)

    def test_the_bridge_accepts_every_part_that_hangs_on_a_side(self):
        """It has its own list, so a part missing there only shows up at the building site."""
        source=(Path(__file__).parent/"src/main/java/dev/autoplayer/Workshop.java").read_text(encoding="utf8")
        allowed=re.compile(source.split("LATERAL =")[1].split('compile(')[1].split('"')[1]+"$")
        hung={s["item"] for plan in works.PLANS.values() for s in plan() if s["do"]=="place" and s["side"]!="up"}
        hung.add(lines.crated(6,"m:machine")["riser"]["block"])
        self.assertEqual({i for i in hung if not allowed.match(i)},set())

    def test_a_starved_steam_machine_is_paused_until_a_whole_batch_fits(self):
        """Measured on the lawn: 6 mB a tick come in, 14 go out, and a machine that runs dry starts its 1120 ticks over."""
        gear=dict(ticks=560,tickIn=[dict(eu=7)])
        for features,done in ((("toggle",),True),((),False)):
            m=SimpleNamespace(steam=500,on=True,progress=1,status="WAITING",made=0,clock=0,least=[])
            def tick(n):
                for _ in range(n):
                    m.clock+=1/20
                    m.steam=min(16000,m.steam+6)
                    if m.made or not m.on: continue
                    if m.status=="WAITING" and m.steam>=1800:
                        m.status="WORKING"
                        m.least.append(m.steam)
                    if m.status=="WORKING":
                        if m.steam<14: m.status,m.progress=("WAITING",1)
                        else:
                            m.steam-=14
                            m.progress+=1
                            if m.progress>=1120: m.made,m.status=1,"IDLE"
            sent=[]
            def do(action,**args):
                sent.append(args["count"])
                m.on=args["count"]>0
            f=SimpleNamespace(drain=Factory.drain,stock=lambda: Counter({"gtceu:wood_mallet":1,"minecraft:coal":9}),stations=dict(k=dict(pos=[0,1,0])))
            driver=SimpleNamespace(features=features,walk=lambda *a,**k: None,do=do,state=lambda: tick(40),meanwhile=None)
            view=lambda pos: ({"gtceu:steam":m.steam},dict(block="smelter",getStatus=m.status if m.on else "SUSPEND",isWorkingEnabled=str(m.on).lower()))
            route=SimpleNamespace(factory=f,driver=driver,data=dict(boilers=dict(k=[0,0,0])),post=lambda p: p,tanks=view,boiler=lambda p: (9000,4,500,"WORKING"),
                                  log=SimpleNamespace(event=lambda *a,**k: None))
            route.switch=lambda *a: Progress.switch(route,*a)
            clock=SimpleNamespace(monotonic=lambda: m.clock,sleep=lambda n: None)
            with patch("progress.time",clock):
                try:
                    Progress.raise_steam(route,gear,1,"k")
                    tick(1300)
                except Blocked: pass
            self.assertEqual(bool(m.made),done)
            if done: self.assertEqual((sent,m.on,m.made),([0,1],True,1))

    def test_a_machine_that_gave_up_is_switched_on_again(self):
        """GregTech switches a machine off after five tries without power. The steam oven stood like that beside full boilers."""
        from runner import Driver
        started=[]
        views={(1,2,3):dict(block="oven",isWorkingEnabled="false"),(4,5,6):dict(block="hatch")}
        driver=SimpleNamespace(feeder=None,switch=lambda pos,stand: started.append(pos),port=lambda a,pos,side: views[tuple(pos)],log=SimpleNamespace(event=lambda *a,**k: None))
        Driver.awake(driver,dict(pos=[4,5,6],control=[1,2,3],stand=[0,0,0]),views[4,5,6])
        Driver.awake(driver,dict(pos=[1,2,3],stand=[0,0,0]),views[1,2,3])
        Driver.awake(driver,dict(pos=[4,5,6],stand=[0,0,0]),views[4,5,6])  # Nothing known, so it is left alone.
        driver.switch=None
        Driver.awake(driver,dict(pos=[1,2,3],stand=[0,0,0]),views[1,2,3])
        self.assertEqual(started,[[1,2,3]]*2)

    def test_what_lies_in_a_chest_decides_the_recipe(self):
        made=lambda id,need: {"id":id,"type":"m","ticks":100,"tickIn":[],"in":[dict(items=[need],count=1)],"out":[dict(items=["g:dust"],count=1)]}
        chest,asked=Counter({"g:zlog":150}),[]
        f=Factory(Graph(dict(recipes=[made("a_resin","g:resin"),made("b_log","g:zlog")])),SimpleNamespace(features=set(),state=lambda: dict(items=[])),dict(m=dict(own=True)))
        f.holdings=lambda: chest
        def requirements(r,stock):
            asked.append(r["id"])
            raise Halt("chosen")
        import planner
        with patch.object(planner,"lasting",lambda r: requirements(r,None)):
            with self.assertRaises(Halt): f.ensure("g:dust")
            f.holdings=lambda: chest+Counter({"g:resin":2})  # Enough for two, but not for nine.
            with self.assertRaises(Halt): f.ensure("g:dust",9)
            with self.assertRaises(Halt): f.ensure("g:dust",2)
            with patch.dict(planner.RESERVED,{"g:dust":{"g:resin":1}}),self.assertRaises(Halt): f.ensure("g:dust",2)
        self.assertEqual(asked,["b_log","b_log","a_resin","b_log"])
        # 64 logs took sixteen minutes while 37 spare resin lay in the chest.
        bag,loads=Counter({"g:resin":34,"g:zlog":64}),[]
        def process(r,station,req,key,fuel,batches,*_):
            loads.append((r["id"],batches))
            bag.subtract(req)
            bag[key]+=batches
            return batches
        f=Factory(f.graph,SimpleNamespace(features=set(),process=process,settle=lambda *a,**k: None,reclaim=lambda *a,**k: None,walk=lambda *a,**k: None,state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(bag.items()) if n])),
                  dict(m=dict(own=True,electric=True,volts=32,batch=64,pos=[0,0,0],stand=[0,0,1])))
        with patch.dict(planner.RESERVED,{"g:dust":{"g:resin":24}}): f.ensure("g:dust",30)
        self.assertEqual((loads,bag["g:resin"]),([("a_resin",10),("b_log",20)],24))

    def test_ingots_in_stock_do_not_double_the_rest(self):
        """24 ingots in stock put the plates first in the plan. They made the missing 48, and then the plan made 48 more."""
        made=lambda id,out,needs: {"id":id,"type":"m","ticks":100,"tickIn":[],"in":[dict(items=[i],count=n) for i,n in needs.items()],"out":[dict(items=[out],count=1)]}
        graph=Graph(dict(recipes=[made("plate","g:plate",{"g:bar":2}),made("bar","g:bar",{"g:dust":3}),
                                  made("cable","g:cable",{"g:plate":1}),made("motor","g:motor",{"g:plate":2,"g:cable":2}),made("hull","g:hull",{"g:motor":2,"g:plate":4})]))
        bag,output=Counter({"g:bar":8,"g:dust":600}),Counter()
        def process(r,station,req,key,fuel,batches,*_):
            bag.subtract(req)
            bag[key]+=batches
            output[key]+=batches
            return batches
        nothing=lambda *a,**k: None
        f=Factory(graph,SimpleNamespace(features=set(),process=process,settle=nothing,reclaim=nothing,walk=nothing,
                                        state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(bag.items()) if n])),
                  dict(m=dict(own=True,electric=True,volts=32,batch=64,pos=[0,0,0],stand=[0,0,1])))
        f.batch({"g:hull":1})
        self.assertEqual((bag["g:hull"],output["g:plate"],output["g:bar"],bag["g:bar"]),(1,12,16,0))

    def test_side_work_stays_in_its_machine(self):
        """The bronze was done, and the bot stood at the extractor for two more minutes because of some spare rubber dust."""
        made=lambda out,kind,needs,ticks: {"id":out,"type":kind,"ticks":ticks,"tickIn":[dict(eu=7)],"in":[dict(items=[i],count=n) for i,n in needs.items()],"out":[dict(items=[out],count=1)]}
        graph=Graph(dict(recipes=[made("g:plate","b",{"g:bar":1},400),made("g:dust","e",{"g:resin":1},4000),made("g:rod","w",{"g:bar":1},200),
                                  made("g:hull","m",{"g:plate":1,"g:dust":1,"g:rod":1},200)]))
        bag,events,clock=Counter({"g:bar":9,"g:resin":9}),[],[0]
        nothing=lambda *a,**k: None
        def process(r,station,req,key,fuel,batches,*_):
            bag.subtract(req)
            job=dict(recipe=r,station=station,inputs=req,target=key,batches=batches,ready=clock[0]+r["ticks"]/20)
            events.append("load "+key)
            if f.local: raise runner.Left(job)  # The plate is due before the dust.
            if key=="g:plate": f.make_early(f.early(key))
            return finish(job)
        def finish(job,tend=None,leave=True):
            clock[0]=max(clock[0],job["ready"])
            events.append("take "+job["target"])
            bag[job["target"]]+=job["batches"]
            return job["batches"]
        f=Factory(graph,SimpleNamespace(features=set(),process=process,finish=finish,settle=nothing,reclaim=nothing,walk=nothing,
                                        state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(bag.items()) if n])),
                  {k:dict(own=True,electric=True,volts=32,batch=64,pos=[i,0,0],stand=[i,0,1]) for i,k in enumerate("bewm")})
        with patch.object(planner.time,"monotonic",lambda: clock[0]): f.batch({"g:hull":1})
        self.assertEqual(events,["load g:plate","load g:dust","take g:plate","load g:rod","take g:rod","take g:dust","load g:hull","take g:hull"])
        self.assertEqual((bag["g:hull"],f.left,bag["g:resin"]),(1,{},8))

    def test_a_wait_ends_when_the_job_at_hand_is_due(self):
        clock,due=[0],[None]
        def tick(s): clock[0]+=s
        view=lambda *a: dict(items=[dict(item="g:dust",count=4,extractable=True)] if clock[0]>=100 else [])
        taken=[]
        driver=SimpleNamespace(rested=lambda *a: 0,port=view,state=lambda: None,awake=lambda *a: None,meanwhile=None,take=lambda *a: taken.append(a[-1]),
                               leave=lambda: due[0] is not None and clock[0]>=due[0])
        job=lambda: dict(recipe=dict(out=[dict(items=["g:dust"],count=1)]),station=dict(pos=[0,0,0]),inputs={},target="g:dust",batches=4,ready=100)
        with patch.object(runner.time,"monotonic",lambda: clock[0]),patch.object(runner.time,"sleep",tick):
            self.assertEqual((runner.Driver.finish(driver,job()),taken),(4,[4]))
            clock[0],due[0]=0,30
            with self.assertRaises(runner.Left) as left: runner.Driver.finish(driver,job())
            self.assertTrue(30<=clock[0]<32)
            self.assertEqual((runner.Driver.finish(driver,left.exception.job,leave=False),taken),(4,[4,4]))
            clock[0],due[0]=0,97  # The last seconds are cheaper than another walk.
            self.assertEqual(runner.Driver.finish(driver,job()),4)

    def test_the_blast_furnace_goes_on_alone_once_enough_is_out(self):
        """One ingot takes 9 nuggets. The bot stood 16 minutes beside a load that gave 183."""
        clock,taken,kept,asked=[0],[],[],[]
        def tick(s): clock[0]+=s
        def view(*a): return dict(items=[dict(item="g:nugget",count=min(183,3*int(clock[0]//16))-sum(taken),extractable=True)])
        driver=SimpleNamespace(rested=lambda *a: 0,port=view,state=lambda: None,awake=lambda *a: None,meanwhile=lambda s,t: asked.append(round(s)),take=lambda *a: taken.append(a[-1]),leave=None)
        job=dict(recipe=dict(ticks=320,out=[dict(items=["g:nugget"],count=3)]),station=dict(pos=[0,0,0],apart=True),inputs={},target="g:nugget",batches=61,ready=976)
        with patch.object(runner.time,"monotonic",lambda: clock[0]),patch.object(runner.time,"sleep",tick):
            self.assertEqual(runner.Driver.finish(driver,job,enough=9,keep=kept.append),sum(taken))
            self.assertTrue(48<=clock[0]<80 and asked==[48])
            sum_before=len(asked)
            slow=dict(job,ready=clock[0]+640,batches=40)
            before=clock[0]
            driver.port=lambda *a: dict(items=[dict(item="g:nugget",count=120,extractable=True)] if clock[0]-before>640 else [])
            self.assertEqual(runner.Driver.finish(driver,slow),120)
            self.assertIn(len(asked)-sum_before,range(8,12))  # It looks for something to do again every minute.
            taken.pop()
            clock[0],driver.port=before,view
            rest=kept.pop()
            self.assertEqual((3*rest["batches"]+sum(taken),rest["ready"]),(183,976))
            f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set()))
            f.left[(0,0,0)]=rest
            self.assertEqual(f.baking(),Counter({"g:nugget":183-sum(taken)}))
            self.assertEqual(runner.Driver.finish(driver,rest)+0*len(kept),taken[-1])
            self.assertEqual((sum(taken),kept),(183,[]))

    def test_a_machine_works_for_the_coming_stages(self):
        """A hundred rubber ingots take a while, and the alloy smelter stood idle until the day they were needed."""
        made=lambda id,kind,needs,out,eu,ticks: {"id":id,"type":kind,"ticks":ticks,"tickIn":[dict(eu=eu)],"in":[dict(items=[i],count=n) for i,n in needs.items()],"out":[dict(items=[out],count=1)]}
        graph=Graph(dict(recipes=[made("rubber","s",{"g:rubber_dust":3,"g:sulfur":1},"g:rubber",7,100),made("wire","w",{"g:copper":1},"g:wire",7,100),
                                  made("plate","b",{"g:bronze":1},"g:plate",24,76)]))
        owned=Counter({"g:rubber_dust":60,"g:sulfur":40,"g:copper":20,"g:bronze":32})
        f=Factory(graph,SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(owned.items())])),
                  dict(s=dict(electric=True,volts=32,batch=7),lawn=dict(slow=2,batch=4),w=dict(electric=True,volts=32,batch=64),b=dict(electric=True,volts=32,batch=64)))
        from chief import Chief
        route=SimpleNamespace(factory=f,through="lv",stage="")
        chief=Chief(route)
        chief.common_parts=lambda: set()
        chief.learn(dict(jobs=[dict(item="g:wire",made=90,type="w",recipe="wire",batches=90),dict(item="g:rubber",made=100,type="s",recipe="rubber",batches=100),
                               dict(item="g:tube",made=90,type="lawn",recipe="rubber",batches=90),dict(item="g:hull",made=4,type=CRAFT,recipe="wire",batches=4)]))
        self.assertEqual(list(f.coming.items()),[("g:rubber",100),("g:wire",90)])  # The machine with the most work goes first.
        f.making,f.running={"g:plate"},{"b":24}
        self.assertIsNone(f.early("g:plate"))  # The bender needs all the power there is.
        f.running={"b":7}
        self.assertIsNone(f.early("g:plate",seconds=10))  # Two of a hundred are not worth it.
        self.assertEqual((f.early("g:plate",seconds=25),f.extra),("g:rubber",{"g:rubber":5}))  # As much as the wait has time for.
        with patch.dict(planner.RESERVED,{"g:rubber":{"g:rubber_dust":48}}):
            self.assertEqual((f.early("g:plate",seconds=900),f.extra),("g:rubber",{"g:rubber":4}))  # Only from what is not reserved.
        with patch.dict(planner.RESERVED,{"g:rubber":{"g:rubber_dust":60}}): self.assertEqual(f.early("g:plate",seconds=900),"g:wire")
        f.stations["s"]["slow"]=2
        self.assertEqual(f.early("g:plate",seconds=100),"g:wire")  # Not the slow machine.
        del f.stations["s"]["slow"]
        f.cold=lambda: True
        self.assertIsNone(f.early("g:plate",seconds=60))
        self.assertEqual(f.early("g:plate",seconds=900),"g:rubber")
        f.cold=None
        self.assertEqual((f.early("g:plate"),f.extra),("g:rubber",{"g:rubber":7}))  # One load.
        seen=[]
        def ensure(item,n):
            seen.append(f.early(item))  # The bot waits for this one as well, and must not start another.
            owned[item]=n
        f.ensure=ensure
        f.make_early("g:rubber")
        self.assertEqual((seen,f.extra,f.coming["g:rubber"],f.making),([None],{},93,{"g:plate"}))
        f.jobs,f.todo=[dict(item="g:tyre",recipe="rubber",batches=20,made=20)],{"g:tyre":20}
        f.running={"b":7,"w":7}
        self.assertIsNone(f.early("g:plate",{"g:tyre"}))  # The job itself needs all of that rubber dust, and the wiremill runs.
        f.running={"b":7}
        self.assertEqual(f.early("g:plate",{"g:tyre"}),"g:wire")
        f.crowded=lambda: True
        self.assertIsNone(f.early("g:plate",{"g:tyre"}))

    def test_paper_comes_from_wood_once_the_bath_stands(self):
        """Eleven sugar cane took four minutes of walking, and the tree farm is next to the base."""
        bath=planner.UPGRADES["minecraft:paper"]
        part=lambda **k: dict(count=1,**k)
        graph=Graph(dict(recipes=[
            {"id":"hand","type":CRAFT,"in":[part(items=["gtceu:paper_dust"])],"out":[part(items=["minecraft:paper"])]},
            {"id":bath[1],"type":bath[0],"ticks":200,"tickIn":[dict(eu=4)],"in":[part(items=["gtceu:wood_dust"]),dict(fluids=["minecraft:water"],count=100)],"out":[part(items=["minecraft:paper"])]},
            {"id":"far","type":bath[0],"ticks":200,"tickIn":[dict(eu=4)],"in":[part(items=["gtceu:wood_dust"]),dict(fluids=["gtceu:distilled_water"],count=100)],"out":[part(items=["minecraft:paper"])]}]))
        best=lambda stations: [r["id"] for r in graph.options("minecraft:paper",Counter({"gtceu:wood_dust":9,"gtceu:paper_dust":9}),stations)]
        self.assertEqual(best({})[0],"hand")
        stations={bath[0]:dict(electric=True,volts=32,batch=64)}
        self.assertEqual(best(stations),[bath[1],"hand"])  # Nobody brings distilled water.
        r=graph.by_id[bath[1]]
        self.assertEqual((r["wash"],len(r["in"])),(100,1))
        f=Factory(graph,SimpleNamespace(features=set(),state=lambda: dict(items=[])),stations)
        self.assertEqual(f.load({**r,"wash":1000},stations[bath[0]],"minecraft:paper"),8)  # No more than the tank holds.

    def test_buckets_fill_a_machine_up_to_what_it_needs(self):
        from lines import FULL, Plant
        bag,tank,walks=Counter({FULL:1}),[0],[]
        def port(action,pos,side,**k):
            if action=="inspect": return dict(tanks=[dict(fluid="minecraft:water",amount=tank[0])])
            bag[k["item"]]-=1
            tank[0]+=1000
        plant=SimpleNamespace(route=SimpleNamespace(liquids=None),factory=SimpleNamespace(stock=lambda: bag),
                              driver=SimpleNamespace(port=port,walk=lambda *a,**k: None),pails=lambda: (walks.append(1),bag.update({FULL:4})))
        Plant.wash(plant,dict(pos=[0,0,0],stand=[0,0,1]),2500)
        self.assertEqual((tank[0],len(walks),bag[FULL]),(3000,1,2))

    def test_spare_parts_do_not_keep_the_job_waiting(self):
        """58 spare glass tubes took hours of steam, and 61 wood dust five minutes at the macerator."""
        from chief import Chief
        recipe=lambda id,kind,ticks,eu,made: {"id":id,"type":kind,"ticks":ticks,"tickIn":[dict(eu=eu)],"in":[dict(items=["g:sand"],count=1)],"out":[dict(items=[made],count=1)]}
        graph=Graph(dict(recipes=[recipe("s/tube","s",160,16,"g:tube"),recipe("e/dust","e",98,2,"g:dust"),recipe("e/wire","e",20,2,"g:wire"),recipe("b/ingot","b",20,2,"g:nugget")]))
        stations={"s":dict(slow=2),"e":dict(electric=True,volts=32),"b":dict(electric=True,volts=128,apart=True)}
        factory=SimpleNamespace(graph=graph,stations=stations,holdings=lambda: Counter({"g:sand":1000}),advisor=None)
        route=SimpleNamespace(factory=factory,log=Mock(),stage="",through="lv",smeltery=SimpleNamespace(positions=lambda: []))
        chief=Chief(route)
        spare={}
        for item in ("tube","dust","wire","nugget"):  # 12 spare plates of aluminium kept the bot at the blast furnace for 22 minutes.
            goals=Counter({"g:goal":1})
            chief.future=Counter({f"g:{item}":1000})
            plan=dict(jobs=[dict(item=f"g:{item}",made=1)])
            graph.by_item["g:goal"]=[{"id":"goal","type":CRAFT,"width":1,"height":1,"in":[dict(items=[f"g:{item}"],count=1)],"out":[dict(items=["g:goal"],count=1)]}]
            graph.by_id["goal"]=graph.by_item["g:goal"][0]
            graph.sound.clear()
            spare[item]=chief.amounts(goals,plan).get(f"g:{item}",0)
        self.assertEqual(spare,dict(tube=0,dust=122,wire=255,nugget=0))

    def test_metal_is_refilled_from_a_low_mark_to_a_high_one(self):
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set(),updated=True))
        f.gross=Counter({"g:raw_a":900,"g:raw_b":20})
        for owned,raws,want in ((199,["g:raw_a"],301),(200,["g:raw_a"],0),(0,["g:raw_c","g:raw_a"],500),(10,["g:raw_b"],86),(24,["g:raw_b"],0),(0,["g:raw_c"],0),(0,[],0)):
            with self.subTest(owned=owned,raws=raws): self.assertEqual(f.refill("g:x",owned,raws),want)

    def test_a_steam_press_takes_what_its_boiler_carries(self):
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set(),updated=True))
        press=lambda eu,ticks: dict(ticks=ticks,tickIn=[dict(eu=eu)],out=[dict(items=["g:x"],count=1)],**{"in":[dict(items=["g:y"],count=1)]})
        steam=dict(own=True,slow=2,batch=8)
        self.assertEqual(f.load(press(4,80),steam,"g:x"),29)
        self.assertEqual(f.load(press(2,80),steam,"g:x"),64)
        self.assertEqual(f.load(press(16,200),steam,"g:x"),1)  # A second one would run dry and start over.
        self.assertEqual(f.load(press(4,80),dict(own=True,batch=8),"g:x"),8)  # A blast furnace is no steam machine.

    def test_the_job_waits_in_the_drawers_during_a_trip(self):
        """A bag full of parts was full after 16 ores, in front of a tunnel with a hundred."""
        bag=Counter({**{f"g:part{i}":5 for i in range(20)},"gtceu:iron_mining_hammer":1})
        kept=Counter()
        route=Progress.__new__(Progress)
        route.storing=route.gathering=False
        route.data={"home":[0,64,0]}
        route.depot=SimpleNamespace(done=lambda: True)
        route.driver=SimpleNamespace(state=lambda: dict(items=[dict(slot=i) for i,n in enumerate(+bag)]))
        route.factory=SimpleNamespace(stock=lambda: Counter(bag),shovel="g:spade",digger=lambda t: "x",crowded=lambda: route.slots()>=33)
        def move(a,b,item,n): a[item]-=n; b[item]+=n
        route.store=lambda junk: [move(bag,kept,i,n) for i,n in list(junk.items())]
        route.fetch=lambda item,n: move(kept,bag,item,n) if n>0 else None
        before=+bag
        parked=route.park()
        self.assertEqual((route.slots(),len(parked)),(1,20))
        bag["g:raw_tin"]+=300
        for i in range(14): bag[f"g:raw_x{i}"]+=1
        route.unpark(parked)
        self.assertEqual(+bag,before)
        self.assertEqual(kept["g:raw_tin"],300)
        for i in range(20): bag[f"g:part{i}"]=0
        self.assertEqual(route.park(),{})  # Nearly empty anyway.

    def test_spare_hammers_wait_too_when_the_bag_stays_full(self):
        """Seven hammers kept the bag at 34 slots, and the bot passed 25 ripe trees."""
        bag=Counter({"gtceu:steel_mining_hammer":5,"g:spade":3,**{f"g:part{i}":1 for i in range(4)}})
        start=Counter(bag)
        for full,left in ((True,{"gtceu:steel_mining_hammer":1,"g:spade":1}),(False,{"gtceu:steel_mining_hammer":5,"g:spade":3})):
            bag.clear(); bag.update(start)
            route=Progress.__new__(Progress)
            route.storing=route.gathering=False
            route.data={"home":[0,64,0]}
            route.depot=SimpleNamespace(done=lambda: True)
            route.slots=lambda: 34
            route.factory=SimpleNamespace(stock=lambda: Counter(bag),shovel="g:spade",digger=lambda t: "x",crowded=lambda: full)
            route.store=lambda junk: bag.subtract(junk)
            parked=route.park()
            self.assertEqual((dict(+bag),+bag+Counter(parked)),(left,start))

    def test_a_full_bag_is_emptied_before_mining_what_lies_in_storage(self):
        """Iron ore was mined for a hammer beside 1063 iron ingots. With 35 slots taken nothing could be taken out."""
        bag,store,notes=Counter({"g:x":1}),Counter({"g:part":50}),[]
        taken=[35]
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set(),updated=True,state=lambda: dict(items=[dict(slot=i) for i in range(taken[0])],pos=[0,0,0]),
                                                          log=SimpleNamespace(event=lambda *a,**k: notes.append(k["text"]))))
        f.stock,f.holdings,f.home=lambda: Counter(bag),lambda: bag+store,[0,0,0]
        def restock(key,need):
            if taken[0]>=35: return
            n=min(need-bag[key],store[key]); bag[key]+=n; store[key]-=n
        packs=[]
        f.restock,f.pack=restock,lambda trail: packs.append(trail) or taken.__setitem__(0,20)
        f.gather=lambda *a: self.fail("went mining")
        f.sources["g:part"]=("g:part_ore",1)
        f.ensure("g:part",6)
        self.assertEqual((bag["g:part"],packs,len(notes)),(6,[("g:part",)],1))

    def test_a_short_transfer_is_written_down_as_it_was(self):
        """16 of 64 graphite came out. The bot gave up on storing everything else and wrote nothing down."""
        route=Progress.__new__(Progress)
        route.storing,route.idle,took=False,set(),[]
        route.data=dict(stored={"g:raw":300})
        route.keep=route.data.update
        route.go_home=lambda: None
        route.crew,route.depot=SimpleNamespace(crates=lambda: []),SimpleNamespace(where=lambda k: [[1,1,1]],data={"drawer":"g:drawer"})
        route.chests=lambda: []
        def port(action,pos,side,**a):
            if action=="inspect": return dict(block="g:drawer",items=[dict(item="g:raw",count=300,extractable=True)])
            took.append(a["count"])
            return dict(moved=64 if len(took)<3 else 16)
        route.driver=SimpleNamespace(port=port,state=lambda: dict(items=[dict(slot=i) for i in range(20)]))
        route.fetch("g:raw",256)
        self.assertEqual((took,route.data["stored"]),([64,64,64],{"g:raw":300-144}))

    def test_dust_ground_for_an_alloy_is_not_smelted_back(self):
        done=[]
        rows=[dict(id=k,type="minecraft:smelting",out=[dict(items=["minecraft:copper_ingot"],count=1)],**{"in":[dict(items=[k],count=1)]})
              for k in ("gtceu:copper_dust","gtceu:raw_copper")]
        for stock,used in ((dict([("gtceu:copper_dust",60)]),[]),({"gtceu:copper_dust":60,"gtceu:raw_copper":20},["gtceu:raw_copper"])):
            done.clear()
            factory=SimpleNamespace(early=lambda *a: None,idle={},collect_left=lambda which: False,running={},left={},stock=lambda: Counter(stock),outlook=Counter({"minecraft:copper_ingot":40}),stations={},refill=lambda *a: 0,
                                    graph=SimpleNamespace(options=lambda key,*a: rows if key=="minecraft:copper_ingot" else []))
            smeltery=SimpleNamespace(collect=lambda: None,number=6,busy=False,process=lambda r,*a,**k: done.append(r["id"]) or True)
            route=SimpleNamespace(crew=SimpleNamespace(sync=lambda: None,waiting=lambda: []),factory=factory,smeltery=smeltery,data={},skipped=set(),log=SimpleNamespace(event=lambda *a,**k: None))
            Progress.errand(route,"x",30)
            self.assertEqual(done,used)


class TestThrow(TestCase):
    def test_a_tool_that_is_already_gone(self):
        """A mortar broke in the last craft. Throwing it away failed and called off the copper dust."""
        for reason,fails in (("Nothing to throw away",False),("The screen is open",True)):
            def do(action,**a): raise Blocked(reason)
            route=SimpleNamespace(driver=SimpleNamespace(do=do,features=set()))
            if fails:
                with self.assertRaises(Blocked): Progress.throw(route,"gtceu:iron_mortar",1)
            else: self.assertEqual(Progress.throw(route,"gtceu:iron_mortar",1),1)


class TestPave(TestCase):
    def test_one_trip_for_all_floors(self):
        for above,trips in ((0,[158]),(3,[])):  # Trees are cleared first. The floors fetch their own rock then.
            trips_made,laid=[],[]
            driver=SimpleNamespace(do=lambda action,**a: dict(missing=80,above=above))
            route=SimpleNamespace(driver=driver,rock=lambda: 10,quarry=trips_made.append,lay=lambda a,name: laid.append(a["x"]),quarrying=False)
            Progress.pave(route,[dict(x=1),dict(x=2)],"strip")
            self.assertEqual((trips_made,laid,route.quarrying),(trips,[1,2],False))


class TestChain(TestCase):
    def test_a_stop_tells_what_the_item_was_for(self):
        def ensure(key,count,more=()):
            if not more: raise Blocked("No route")
            ensure(*more)
        try: ensure("g:circuit",4,("g:raw_coal",9))
        except Blocked as e: self.assertRegex(Progress.chain(e),"4 circuit > 9 raw_coal$")


class TestLargeLoad(TestCase):
    """The boilers of the blast furnace burn 240 coal before they give steam, and the first load was for one ingot."""
    def smelt(self,gems,planned,fails=False,apart=True):
        nugget,gem="g:nugget","g:gem"
        recipe=dict(id="melt",type="g:ebf",ticks=320,tickIn=[dict(eu=100)],**{"in":[dict(items=[gem],count=1)],"out":[dict(items=[nugget],count=3)]})
        bag,loads=Counter({gem:gems}),[]
        driver=Mock(features=set(),shafts=[])
        driver.state.return_value=dict(items=[],pos=[0,0,0],nearby=[])
        driver.reclaim.return_value=driver.settle.return_value=None
        driver.port.return_value=dict(items=[])
        def process(r,station,inputs,key,fuel,batches,*_,**__):
            loads.append(batches)
            bag.subtract({gem:batches})
            bag[key]+=3*batches
            return 3*batches
        driver.process=process
        f=Factory(Graph(dict(recipes=[recipe])),driver)
        f.stock=f.holdings=lambda: Counter(bag)
        f.stations["g:ebf"]=dict(block="g:bus",pos=(0,0,0),stand=(0,0,0),own=True,electric=True,volts=128,batch=64,mixed=True,control=(1,0,0),apart=apart)
        f.planned[nugget]=planned
        plain=f.ensure
        def ensure(key,count=1,trail=()):
            if key!=gem: return plain(key,count,trail)
            if fails and count>9: raise planner.Depleted(gem,"none left")
            bag[gem]=max(bag[gem],count)
        f.ensure=ensure
        f.ensure(nugget,9)
        return loads,f.planned[nugget]

    def test_one_load_for_everything_that_is_planned(self):
        self.assertEqual(self.smelt(3,288),([64],96))
        self.assertEqual(self.smelt(3,60),([20],0))
        self.assertEqual(self.smelt(3,0),([3],-9))
        self.assertEqual(self.smelt(3,288,fails=True)[0],[3])

    def test_no_trip_to_fill_up_a_fair_load(self):
        """43 gems were in the bag, and the bot went mining for 21 more."""
        self.assertEqual(self.smelt(43,288)[0],[43])
        self.assertEqual(self.smelt(15,288)[0],[64])

    def test_hot_ingots_are_cooled_in_portions(self):
        """47 lay ready in the furnace beside an empty bath, and the bot waited for the last 17."""
        for ready,loads in ((47,[47,16,1]),(0,[16,16,16,16])):
            hot,cold="gtceu:hot_kanthal_ingot","gtceu:kanthal_ingot"
            recipe=dict(id="cool",type="g:bath",ticks=400,tickIn=[dict(eu=120)],**{"in":[dict(items=[hot],count=1)],"out":[dict(items=[cold],count=1)]})
            bag,seen=Counter({hot:ready}),[]
            driver=Mock(features=set(),shafts=[],resting={})
            driver.state.return_value=dict(items=[],pos=[0,0,0],nearby=[])
            driver.reclaim.return_value=driver.settle.return_value=None
            driver.port.return_value=dict(items=[])
            def process(r,station,inputs,key,fuel,batches,*_,**__):
                seen.append(batches)
                bag.subtract({hot:batches})
                bag[key]+=batches
                return batches
            driver.process=process
            f=Factory(Graph(dict(recipes=[recipe])),driver)
            f.stock=f.holdings=lambda: Counter(bag)
            f.stations["g:bath"]=dict(block="g:bath",pos=(0,0,0),stand=(0,0,0),own=True,electric=True,volts=128,batch=64,mixed=True)
            plain=f.ensure
            def ensure(key,count=1,trail=()):
                if key!=hot: return plain(key,count,trail)
                bag[hot]=max(bag[hot],count)
            f.ensure=ensure
            f.todo=Counter({hot:64,cold:64})  # The hot ones are no step of their own.
            f.work_off(dict(jobs=[]))
            self.assertEqual(seen,loads)

    def test_pouring_does_not_wait_for_the_blast_furnace(self):
        recipe=dict(id="cast",type="g:asm",ticks=20,pour=dict(item="g:resin",source="g:melter/x",fluid="g:goo",amount=1,mb=1),**{"in":[dict(items=["g:wire"],count=1)],"out":[dict(items=["g:cable"],count=1)]})
        for apart in (True,False):
            bag,waited=Counter({"g:wire":4,"g:resin":4,planner.UNIVERSAL:1}),[]
            driver=Mock(features=set(),shafts=[])
            driver.state.return_value=dict(items=[],pos=[0,0,0],nearby=[])
            driver.reclaim.return_value=driver.settle.return_value=None
            def process(*_,**__):
                bag["g:cable"]+=1
                return 1
            driver.process=process
            f=Factory(Graph(dict(recipes=[recipe])),driver)
            f.stock=f.holdings=lambda: Counter(bag)
            f.stations.update({"g:asm":dict(block="g:asm",pos=(0,0,0),stand=(0,0,0),own=True,electric=True,volts=32,batch=1,feeder=dict(pos=(3,0,0),stand=(3,0,0))),"g:melter":dict(pos=(3,0,0),own=True,electric=True,volts=32)})
            f.left[(9,0,0)]=dict(target="g:nugget",station=dict(pos=(9,0,0),apart=apart),eu=100,ready=1e18,batches=5,recipe=recipe,kind="g:ebf")
            f.collect_left=lambda which,enough=None: waited.extend(j for j in f.left.values() if which(j)) or f.left.clear() if any(which(j) for j in f.left.values()) else False
            f.ensure("g:cable",1)
            self.assertEqual(bool(waited),not apart)

    def test_the_other_gem_in_the_chest_comes_before_a_trip(self):
        """95 green sapphires lay at home, and the bot went for blue ones."""
        nugget,ways=dict(items=["g:nugget"],count=3),[]
        for gem in ("blue","green"):
            ways.append(dict(id=gem,type="g:ebf",ticks=320,**{"in":[dict(items=["g:"+gem],count=1)],"out":[nugget]}))
            ways.append(dict(id="cook "+gem,type=planner.SMELT,ticks=200,**{"in":[dict(items=["g:raw_"+gem],count=1)],"out":[dict(items=["g:"+gem],count=1)]}))
        for held,first in (("g:raw_green","g:green"),("g:raw_blue","g:blue")):
            f=Factory(Graph(dict(recipes=ways)),Mock(features=set(),shafts=[]))
            f.stock=f.holdings=lambda: Counter({held:95})
            f.stations["g:ebf"]=dict(block="g:bus",pos=(0,0,0),stand=(0,0,0),own=True,electric=True,volts=128,batch=64,mixed=True,control=(1,0,0),apart=True)
            f.driver.state.return_value=dict(items=[],pos=[0,0,0],nearby=[])
            f.driver.reclaim.return_value=f.driver.settle.return_value=None
            plain=f.ensure
            def ensure(key,count=1,trail=()):
                if key!="g:nugget": raise Halt(key)
                return plain(key,count,trail)
            f.ensure=ensure
            with self.assertRaisesRegex(Halt,first): f.ensure("g:nugget",9)
            f.graph.favourite=lambda key,stations=(): "blue" if key=="g:nugget" else None
            plan=f.graph.expand("g:nugget",9,Counter({"g:raw_blue":2,held:95}),f.stations)
            self.assertEqual((plan["jobs"][-1]["recipe"],+plan["unresolved"]),(first[2:],{}))
        self.assertEqual(f.graph.expand("g:nugget",9,Counter(),f.stations)["jobs"][-1]["recipe"],"blue")

    def test_a_new_run_finds_the_load_of_the_last_one(self):
        """54 gems were still in the furnace, and the bot set out for two more."""
        recipe=dict(id="melt",type="g:ebf",ticks=320,**{"in":[dict(items=["g:gem"],count=1)],"out":[dict(items=["g:nugget"],count=3)]})
        for inside,status,baking in ((54,"WORKING",171),(0,"IDLE",0)):
            views={(0,0,0):dict(items=[dict(item="g:gem",count=inside)] if inside else []),(2,0,0):dict(items=[dict(item="g:nugget",count=6)]),(1,0,0):dict(getStatus=status,items=[])}
            f=Factory(Graph(dict(recipes=[recipe])),SimpleNamespace(features=set(),walk=lambda *a,**k: None,awake=lambda s: False,port=lambda op,pos,side: views[tuple(pos)]),
                      {"g:ebf":dict(pos=(0,0,0),out=(2,0,0),control=(1,0,0),stand=(0,0,0),own=True,apart=True)})
            f.look_inside()
            self.assertEqual(f.baking()["g:nugget"],baking)


class TestBogs(TestCase):
    def test_a_walk_sticks_only_once_at_a_place(self):
        """Two trips to the rubber trees lost a minute each at the same spot."""
        d=runner.Driver.__new__(runner.Driver)
        d.features,d.bogs,kept,sent={"trek"},[],[],[]
        d.mark=kept.append
        d.state=lambda: dict(pos=[-245,64,52])
        def do(action,x,z):
            sent.append(action)
            if action=="scout" and x==-392: raise Blocked("Walk failed at [-310, 62, 48]. Stuck for 45 seconds at -310, 62, 48")
        d.do=do
        d.leg(-392,82)
        self.assertEqual((sent,kept),(["scout","trek"],[[[-310,48]]]))
        sent.clear()
        d.leg(-392,82)
        d.leg(-245,200)  # Another way.
        self.assertEqual(sent,["trek","scout"])


class TestResin(TestCase):
    def test_a_walk_from_a_cave_digs_its_way_out(self):
        """Without digging the lead looked for a way through the caves and came down to y 4."""
        d=runner.Driver.__new__(runner.Driver)
        sent,where=[],dict(pos=[-179,55,4],dimension="minecraft:overworld")
        d.features,d.bogs={"trek"},[]
        d.state,d.do=lambda: where,lambda action,**k: sent.append(action) or {}
        d.leg(-100,20)
        where["pos"]=[-179,63,4]
        d.leg(-100,20)
        where.update(pos=[-179,40,4],dimension="minecraft:the_nether")
        d.leg(-100,20)
        self.assertEqual(sent,["trek","scout","scout"])

    def test_no_long_walk_for_the_last_of_it(self):
        """With 150 of 168 in hand, and later 103 of 142, the bot set out for trees 400 blocks away, while the farm grows more at the base."""
        resin,ring="gtceu:sticky_resin","g:ring"
        graph=Graph(dict(recipes=[dict(id="r",type=planner.CRAFT,**{"in":[dict(items=[resin],count=1)],"out":[dict(items=[ring],count=1)]})]))
        for held,farm,asked in ((150,True,[]),(150,False,[resin]),(80,True,[resin])):
            f=Factory(graph,SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=0,item=resin,count=held)])))
            f.farm,got=farm and (lambda *a: False),[]
            f.ensure=lambda item,n=1,trail=(): got.append(item)
            f.work_off=lambda plan: None
            f.batch({ring:168})
            self.assertEqual([i for i in got if i!=ring],asked)

    def test_one_trip_brings_all_the_resin(self):
        """The wild trees are 400 blocks away, and 64 logs a trip meant three such walks."""
        for wanted,errand,x,legs in ((168,False,0,[64,64,40]),(20,False,0,[20]),(900,False,0,[64]*4),(168,True,0,[1]),(20,False,500,[64]*3)):
            bag,got=Counter({planner.STEEL_HAMMER:2}),[]
            f=TestHammers.factory(self,{})
            f.stock=lambda: Counter(bag)
            f.errand=errand
            def do(action,block=None,count=0):
                if action=="mine":
                    got.append(count)
                    bag["gtceu:sticky_resin"]+=count
            f.driver.do=do
            f.driver.features={"longmine","axe","loadout","patient"}
            f.driver.state=lambda: dict(items=[],pos=[x,64,0])
            f.locate=lambda key,ore,tier: (ore,0)
            f.driver.updated,f.lumber,f.approach=True,lambda t: None,lambda o: None
            f.trip=lambda key,n,ahead=None: n
            f.outlook["gtceu:sticky_resin"]=wanted
            f.collect("gtceu:sticky_resin",1,())
            self.assertEqual(got,legs)


class TestHatchCables(TestCase):
    def test_both_cables_at_the_hatches_carry_four_amps(self):
        """The generators moved behind the hatches, and the double cable burned within minutes."""
        steps=works.PLANS["hatch cables"]()
        self.assertEqual([s["at"] for s in steps if s["do"]=="clear"],[(7,1,-7),(6,1,-7)])  # Nobody sees the inner one before.
        self.assertEqual({s["at"]:s["item"] for s in steps if s["do"]=="place"},dict.fromkeys(((6,1,-7),(7,1,-7)),works.THICK))
        self.assertIn(dict(do="connect",at=(6,1,-7),side="south",feet=(8,1,-7)),steps)


class TestOldSteamLine(TestCase):
    def test_naphtha_only_reaches_what_burns_it(self):
        """Seen in the game: old steam pipes full of naphtha, all the way to the boilers."""
        def reach(names):
            site=Site()
            for name in works.PLANS:
                if name in works.LATE or name not in names: continue
                if name=="row turbines": site.machine_row()
                for s in works.PLANS[name](): site.step(s)
            back=dict(up="down",down="up",north="south",south="north",east="west",west="east")
            todo,seen,ends=[(3,2,-8)],set(),set()
            while todo:
                p=todo.pop()
                if p in seen: continue
                seen.add(p)
                for side in SIDES:
                    n=go(p,side)
                    if ((p,side) in site.open or (n,back[side]) in site.open) and n in site.blocks:
                        if site.blocks[n]==works.STEAM_PIPE: todo.append(n)
                        elif not (site.blocks[n]==works.DRUM and side=="up"): ends.add(site.blocks[n])
            return len(seen),ends
        before=[n for n in works.PLANS if n not in works.LATE and n!="old steam line"]
        self.assertGreater(reach(before)[0],30)
        n,ends=reach([*before,"old steam line"])
        self.assertLess(n,12)
        self.assertEqual(ends-{works.GENERATOR},set())


class TestTallRow(TestCase):
    """A second power line for 128 volts. The machines of the first one would explode on it."""
    def route(self,**done):
        data=dict(works={n:dict(done=True) for n in done.get("built",())})
        weak=dict(block="g:lv_mixer",pos=[0,0,0],stand=[0,0,2],own=True,electric=True,volts=32)
        return SimpleNamespace(data=data,driver=None,keep=lambda **a: data.update(a),factory=SimpleNamespace(stations={"gtceu:mixer":weak},prepare={}),plant=SimpleNamespace(spot=list))

    def test_every_machine_looks_away_from_the_cable_and_nothing_weak_touches_it(self):
        site=Site()
        for name in works.LATE:
            for s in works.PLANS[name]() if name not in ("strong furnace","steam drum","hot coils") else (): site.step(s)
        self.assertEqual((site.blocks[11,1,-5],site.front[11,1,-5]),(works.TALL_GENERATOR,"east"))
        for item,n in works.TALL.values(): self.assertEqual((site.blocks[12+n,1,-6],site.front[12+n,1,-6]),(item,"north"))
        self.assertEqual(sorted(n for _,n in works.TALL.values()),list(range(len(works.TALL))))
        self.assertNotIn((16,2,-6),site.blocks)  # A drum there never got anything.
        self.assertEqual([b for b in site.blocks.values() if ":lv_" in b],[])

    def test_the_strong_furnace_never_touches_the_weak_line(self):
        site=Site()
        for name,plan in works.PLANS.items():
            if name=="row turbines": site.machine_row()
            for s in plan():
                site.step(s)
                if name!="strong furnace": continue
                strong={p for p,b in site.blocks.items() if b in (works.TALL_THICK,works.TALL_GENERATOR)}
                for p in strong:
                    for side in SIDES: self.assertFalse((b:=site.blocks.get(go(p,side),"")).startswith("gtceu:lv_") and "energy" not in b and "bus" not in b or b.startswith("gtceu:tin_"),(p,side,b))
        b=site.blocks
        self.assertEqual([b[x,1,-6] for x in (5,6)],[works.TALL_HATCH]*2)
        self.assertEqual([b[x,1,-8] for x in (2,4,5,6,7)],[works.GENERATOR]+[works.TALL_GENERATOR]*4)
        self.assertNotIn((3,1,-7),b)
        way={((x,1,-7),side) for x in (4,5,6,7) for side in ("north","west") if (x,side)!=(4,"west")}|{((x,1,-7),"south") for x in (5,6)}
        self.assertTrue(way<=site.open)
        self.assertEqual([site.front[x,1,-6] for x in (5,6)],["north"]*2)

    def test_the_next_machines_of_the_row_are_one_job(self):
        route=self.route()
        def expand(goals,count,owned,stations,limit):
            odd="gtceu:mv_laser_engraver" in goals
            return dict(unresolved={"gtceu:flawless_emerald_gem":1} if odd else {"minecraft:copper_ingot":3},stations=["gtceu:mixer"])
        route.factory.graph=SimpleNamespace(expand=expand)
        route.factory.suppliers={}
        route.log,route.owned=Quiet(),Counter
        route.agenda=SimpleNamespace(order=["mv_lathe","mv_cutter","mv_sifter","mv_laser_engraver","mv_ore_washer"])
        w=works.Works(route)
        own=works.parts("mv_lathe")
        self.assertEqual({k for k in w.together("mv_lathe",own)},{"gtceu:mv_lathe","gtceu:mv_cutter","gtceu:mv_sifter"})
        self.assertEqual(w.together("tall cables",own),own)
        route.agenda.order.insert(1,"strong furnace")  # Not a machine, and far more expensive than one.
        self.assertEqual(w.together("mv_lathe",own),own)

    def test_a_strong_recipe_goes_to_the_strong_machine(self):
        route=self.route(built=works.LATE)
        works.Works(route)
        mixer,splitter=route.factory.stations["gtceu:mixer"],route.factory.stations["gtceu:electrolyzer"]
        self.assertEqual([planner.strong(mixer,eu)["block"] for eu in (7,32,120)],["g:lv_mixer","g:lv_mixer","gtceu:mv_mixer"])
        self.assertEqual((splitter["volts"],splitter["room"]),(128,48000))
        recipes=[dict(id="gtceu:mixer/x",type="gtceu:mixer",ticks=10,tickIn=[dict(eu=eu)],**{"in":[dict(items=["g:a"],count=1)],"out":[dict(items=["g:x"],count=1)]}) for eu in (120,)]
        for stations,n in ((route.factory.stations,1),({"gtceu:mixer":dict(electric=True,volts=32)},0)):
            self.assertEqual(len(Graph(dict(recipes=recipes)).options("g:x",Counter(),stations)),n)

    def test_the_usual_recipe_counts_even_when_it_gives_oxygen_first(self):
        """Chromium was planned as a block out of ingots out of the same chromium."""
        key="gtceu:chromium_dust"
        r=dict(id=planner.PREFERRED[key],type="gtceu:electrolyzer",ticks=10,**{"in":[dict(items=["g:ruby"],count=6)],"out":[dict(fluids=["g:o"],count=3000),dict(items=[key],count=1)]})
        graph=Graph(dict(recipes=[r,dict(r,id="g:other")]))
        self.assertEqual([c["id"] for c in graph.candidates(key)],[r["id"]])

    def test_one_generator_carries_one_strong_machine(self):
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(log=Quiet(),features=set(),shafts=[]))
        tall=dict(grid="tall",both=128,volts=128,pos=[1,0,0])
        f.stations={"g:mix":dict(electric=True,volts=32,pos=[0,0,0],tall=tall),"g:split":dict(tall,pos=[2,0,0])}
        f.running={"g:mix":120}
        self.assertEqual(f.pull("tall"),120)
        f.running={"g:mix":16}
        self.assertEqual(f.pull("tall"),0)
        f.left={(2,0,0):dict(station=f.stations["g:split"],eu=60,ready=planner.time.monotonic()+99)}
        self.assertEqual((f.pull("tall"),f.burden(f.left.values())),(60,0))

    def test_a_load_makes_no_more_gas_than_the_drum_takes(self):
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(log=Quiet(),features=set(),shafts=[]))
        r={"id":"g:s","ticks":10,"in":[dict(items=["g:ruby"],count=6)],"out":[dict(items=["g:cr"],count=1),dict(fluids=["g:o"],count=16000)]}
        self.assertEqual([f.load(r,dict(electric=True,batch=64,**d),"g:cr") for d in ({},dict(room=64000))],[10,4])

    def test_the_gas_tank_is_emptied_before_it_is_full_and_never_of_fuel(self):
        """The electrolyzer stood with 48 buckets of oxygen under an empty drum."""
        from oil import Oil
        load=dict(out=[dict(fluids=["gtceu:oxygen"],count=3000)])
        for there,n,batches,top,want in (("gtceu:oxygen",0,10,True,[]),("gtceu:oxygen",18000,10,True,[]),
                ("gtceu:oxygen",48000,10,False,["tap","dump gtceu:oxygen"]),("gtceu:oxygen",19000,10,True,["unbuild","tap","dump gtceu:oxygen"])):
            with self.subTest(n=n,top=top):
                o,did,tank=Oil.__new__(Oil),[],[n]
                def port(a,*r,**k):
                    if a=="inspect": return dict(tanks=[dict(fluid=there,amount=tank[0],capacity=48000)])
                    did.append(a)
                def tap(*a):
                    did.append("tap")
                    tank[0]=0
                    return there
                o.driver=SimpleNamespace(port=port,walk=lambda *a,**k: None)
                o.route=SimpleNamespace(plant=SimpleNamespace(block_at=lambda pos: works.DRUM if top else None))
                o.spot,o.pick,o.tap,o.dump=list,lambda: None,tap,lambda f: did.append("dump "+f)
                o.vacate((1,1,3),(1,1,1),load,batches)
                self.assertEqual(did,want)
        there,tank[0]="gtceu:naphtha",48000
        did.clear()
        o.vacate((1,1,3),(1,1,1),dict(out=[dict(fluids=[there],count=1)]),1)
        self.assertNotIn("dump gtceu:naphtha",did)


class TestSpareDrum(TestCase):
    def test_a_drum_of_oil_is_emptied_only_when_the_other_one_takes_it_all(self):
        """No drum was empty and there was no steel for one. The bot walked to the full oxygen tank ten times for nothing."""
        for inside,want in ((38150,True),(50000,False)):
            with self.subTest(inside=inside):
                from oil import Oil
                o,bag,oil=Oil.__new__(Oil),[],[inside]
                data=dict(oil=dict(rack={"(5, 1, -1)":["gtceu:oil_medium",15500]}))
                o.route=SimpleNamespace(data=data,keep=lambda **a: data.update(a),plant=SimpleNamespace(spot=list))
                o.driver=SimpleNamespace(walk=lambda *a,**k: None,state=lambda: dict(items=bag),
                                         port=lambda *a,**k: bag.append(dict(slot=0,item=works.DRUM,count=1,fluid="gtceu:oil_medium",amount=15500)))
                o.level=lambda *a,**k: ("gtceu:oil_medium",oil[0])
                def pour(row,at,feet):
                    oil[0]+=row.pop("amount")
                    row.pop("fluid")
                o.pour=pour
                self.assertEqual((bool(o.pick()),oil[0],bool(o.data["rack"])),(want,inside+15500*want,not want))


class TestCells(TestCase):
    """Liquids are planned like everything else, in mB, and travel in cells."""
    recipe=dict(id="gtceu:arc_furnace/arc_copper_ingot",type="gtceu:arc_furnace",ticks=20,tickIn=[dict(eu=30)],
        **{"in":[dict(fluids=["g:oxygen"],count=63),dict(items=["g:copper"],count=1)],"out":[dict(items=["gtceu:annealed_copper_ingot"],count=1)]})

    def test_a_plan_asks_for_the_liquid_and_the_bag_knows_it(self):
        graph=Graph(dict(recipes=[self.recipe]))
        self.assertEqual(graph.celled,{"g:oxygen"})
        stations={"gtceu:arc_furnace":dict(electric=True,volts=128)}
        plan=lambda have: graph.expand({"gtceu:annealed_copper_ingot":10},1,Counter({"g:copper":10,**have}),stations)["unresolved"]
        self.assertEqual((plan({}),plan({"~g:oxygen":630})),({"~g:oxygen":630},{}))
        rows=[dict(slot=1,item=UNIVERSAL,count=1,fluid="g:oxygen",amount=700),dict(slot=2,item=UNIVERSAL,count=2)]
        f=Factory(graph,SimpleNamespace(log=Quiet(),features=set(),shafts=[],state=lambda: dict(items=rows)))
        self.assertEqual(f.stock(),Counter({"~g:oxygen":700,UNIVERSAL:2}))
        self.assertEqual(f.load(graph.by_id[self.recipe["id"]],dict(electric=True,batch=64),"gtceu:annealed_copper_ingot"),64)

    def test_a_machine_is_filled_from_cells_and_rid_of_what_was_in_it(self):
        tanks={"up":{"g:steam":300},"down":{"g:old":50}}
        cells=[dict(slot=n,item=UNIVERSAL,count=1) for n in range(3)]+[dict(slot=5,item=UNIVERSAL,count=1,fluid="g:oxygen",amount=1000)]
        def port(action,pos,side,item=None,slot=None,**k):
            tank=tanks[side]
            if action=="inspect": return dict(tanks=[dict(fluid=f,amount=n) for f,n in tank.items()],items=[],block="g:arc")
            row=next(r for r in cells if r["slot"]==slot)
            if action=="fill":
                fluid=row.pop("fluid")
                tank[fluid]=tank.get(fluid,0)+row.pop("amount")
            else:
                row["fluid"]=next(iter(tank))
                row["amount"]=tank.pop(row["fluid"])
        driver=SimpleNamespace(port=port,walk=lambda *a,**k: None,state=lambda: dict(items=cells),awake=lambda s: None)
        factory=SimpleNamespace(graph=SimpleNamespace(catalysts=set(),celled={"g:oxygen","g:steam"},poured=set()))
        l=Liquids(SimpleNamespace(factory=factory,driver=driver))
        rest=l.ready(dict(pos=[0,0,0],stand=[0,0,2]),{"~g:oxygen":630,"g:copper":10})
        self.assertEqual((rest,tanks),({"g:copper":10},{"up":{"g:oxygen":1000},"down":{}}))
        self.assertEqual({r.get("fluid") for r in cells},{"g:steam","g:old",None})
        # With the last liquid the machine starts at once, and its tank is empty before anyone looks.
        tanks["up"]={}
        cells.append(dict(slot=7,item=UNIVERSAL,count=1,fluid="g:oxygen",amount=1000))
        def eager(action,*a,**k):
            result=port(action,*a,**k)
            if action=="fill": tanks["up"]={}
            return result
        l.driver=SimpleNamespace(port=eager,walk=driver.walk,state=driver.state)
        l.ready(dict(pos=[0,0,0],stand=[0,0,2]),{"~g:oxygen":1000})
        self.assertFalse([r for r in cells if r.get("fluid")=="g:oxygen"])
        tanks["down"]={"g:plastic":216}
        r=dict(ticks=20,out=[dict(items=["~g:plastic"],count=216)])
        self.assertEqual((l.collect(r,dict(pos=[0,0,0],stand=[0,0,2]),"~g:plastic",1),tanks["down"]),(216,{}))


class TestSameTrip(TestCase):
    """A vein with more in it is dug on until the bag is full, without a walk home to tidy up."""
    def test_the_next_patch_needs_no_walk_home(self):
        key,ore="gtceu:raw_chalcopyrite","gtceu:chalcopyrite_ore"
        bagged=[25]
        state=lambda: dict(pos=[0,-20,200],items=[dict(slot=n,item=key,count=64) for n in range(bagged[0])])
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(log=Quiet(),features=set(),shafts=[],state=state))
        f.home,f.sources[key]=[0,64,0],(ore,2)
        f.hauls,f.ahead,f.fragile=lambda k: True,lambda k: 512,lambda: False
        f.look,f.visible=lambda: dict(ores={"a":5}),lambda *a: [(5,"a",2)]
        seen,home=[],[]
        f.tidy=lambda *a: home.append(1)
        def collect(k,n,trail):
            seen.append(f.onward)
            if f.tidy and not f.onward: f.tidy(True)
            bagged[0]+=2
        f.collect=collect
        f.go_on(key,())
        self.assertTrue(seen and all(seen))
        self.assertEqual((home,f.onward),([],False))
        self.assertGreaterEqual(bagged[0],30)


class TestNoFuel(TestCase):
    def test_without_wood_and_coal_the_bot_goes_for_coal(self):
        f=Factory(Graph(dict(recipes=[])),SimpleNamespace(log=Quiet(),features={"loadout"},shafts=[],state=lambda: dict(items=[])))
        f.single=f.had_hammer=True
        f.local=False
        owned=Counter()
        f.holdings=lambda: owned
        asks=lambda key="minecraft:iron_ingot",path=(): f.sooty("gtceu:rubber_planks",6,key,path)
        self.assertTrue(asks())
        self.assertFalse(asks("minecraft:coal"))  # The first pieces are smelted with planks.
        self.assertFalse(asks(path=("minecraft:coal","minecraft:iron_ingot")))
        owned["gtceu:rubber_log"]=2
        self.assertFalse(asks())
        owned.clear()
        f.failed_sources.add("minecraft:coal")
        self.assertFalse(asks())


class TestNeverEmpty(TestCase):
    """The blast furnace is what everything waits for. It gets what there is before anyone goes mining."""
    recipe=dict(id="gtceu:electric_blast_furnace/x",type="gtceu:electric_blast_furnace",ticks=400,tickIn=[dict(eu=30)],
        **{"in":[dict(items=["g:gem"],count=1)],"out":[dict(items=["g:nugget"],count=3)]})

    def factory(self,gems,coal=0):
        graph=Graph(dict(recipes=[self.recipe]))
        driver=SimpleNamespace(log=Quiet(),features={"loadout"},shafts=[],leave=None,meanwhile="work",state=lambda: dict(items=[]))
        f=Factory(graph,driver)
        f.stations={self.recipe["type"]:dict(electric=True,volts=128,apart=True,own=True,batch=64,pos=[0,0,0])}
        f.holdings=lambda: Counter({"g:gem":gems,"minecraft:coal":coal})
        f.single=f.had_hammer=True
        return f

    def test_part_of_a_load_goes_in_when_the_rest_needs_a_trip(self):
        one={"g:gem":1}
        self.assertEqual([self.factory(n).fair_part(one,60,64) for n in (59,60,20,15)],[59,0,20,0])

    def test_a_smaller_load_goes_in_when_a_part_for_more_is_missing(self):
        """60 aluminium dust lay in the chest. For four more the electrolyzer needed a drum, and the furnace stayed empty."""
        for gems,want,noted in ((60,[60],False),(40,[40],False),(5,[62],True)):
            f,asked=self.factory(gems),[]
            f.makeable,f.at_hand=lambda one,n: 62,lambda one,n: True
            f.driver.log=SimpleNamespace(event=lambda kind,text: None)
            def ensure(item,n):
                asked.append((n//3,f.most))
                if n//3>gems: raise Blocked("coal is not at hand")
            f.ensure=ensure
            self.assertEqual(bool(f.bake_ahead([dict(type=self.recipe["type"],recipe=self.recipe["id"],item="g:nugget",batches=62)])),not noted)
            self.assertEqual([n for n,_ in asked],want)
            self.assertEqual(asked[-1][1],want[-1])
            self.assertEqual((f.most,bool(f.unbaked)),(float("inf"),noted))

    def test_side_work_keeps_away_from_a_machine_that_someone_waits_at(self):
        """It took 24 dust out of the electrolyzer, and the one who waited there stood still until the time was up."""
        cut=dict(id="g:cut",type="g:cutter",ticks=10,**{"in":[dict(items=["g:rock"],count=3)],"out":[dict(items=["g:gem"],count=1)]})
        driver=SimpleNamespace(log=Quiet(),features=set(),shafts=[],state=lambda: dict(items=[]),walk=Mock(),reclaim=Mock(),process=Mock())
        f=Factory(Graph(dict(recipes=[cut])),driver,{"g:cutter":dict(own=True,batch=64,pos=[1,0,0],stand=[1,0,2])})
        f.stock=f.holdings=lambda: Counter({"g:rock":30})
        f.running={"g:cutter":30}
        with self.assertRaisesRegex(Blocked,"still at work"): f.ensure("g:gem",5)
        driver.reclaim.assert_not_called()
        driver.process.assert_not_called()

    def test_a_full_load_of_the_machine_before_it_is_asked_for(self):
        """With no dust there, eight at a time went through three machines."""
        f,asked=self.factory(0),[]
        cut=dict(id="g:cut",type="g:cutter",ticks=10,**{"in":[dict(items=["g:rock"],count=3)],"out":[dict(items=["g:gem"],count=1)]})
        f.graph.by_id["g:cut"]=cut
        f.stations["g:cutter"]=dict(batch=64,pos=[1,0,0])
        f.makeable,f.at_hand=lambda one,n: 62,lambda one,n: True
        f.ensure=lambda item,n: asked.append(n//3)
        jobs=[dict(type=self.recipe["type"],recipe=self.recipe["id"],item="g:nugget",batches=62),dict(type="g:cutter",recipe="g:cut",item="g:gem",batches=62)]
        self.assertTrue(f.bake_ahead(jobs))
        self.assertEqual(asked,[64//3])

    def test_the_furnace_is_filled_and_left_before_a_trip(self):
        f,seen=self.factory(40),[]
        def ensure(key,count,trail=()):
            seen.append((key,count,f.driver.leave(),f.driver.meanwhile,f.local))
            raise Left(dict(target=key))
        f.ensure=ensure
        jobs=[dict(type=self.recipe["type"],recipe=self.recipe["id"],item="g:nugget",batches=60)]
        self.assertTrue(f.bake_ahead(jobs))
        self.assertEqual(seen,[("g:nugget",120,True,None,True)])
        self.assertEqual((f.driver.leave,f.driver.meanwhile,f.local),(None,"work",False))
        f.left[0,0,0]=dict()
        self.assertFalse(f.bake_ahead(jobs))
        self.assertFalse(self.factory(3).bake_ahead(jobs))

    def test_coal_is_fetched_before_the_last_piece_is_gone(self):
        plan=dict(jobs=[dict(type=planner.SMELT)])
        for coal,asked in ((0,["minecraft:coal"]),(planner.PILE,[])):
            f,seen=self.factory(0,coal),[]
            f.ensure=lambda key,n,trail=(): seen.append(key)
            f.coal_up(plan)
            self.assertEqual(seen,asked)

    def test_raw_coal_counts_as_coal_from_the_mine(self):
        f=self.factory(0)
        went,bag=[],Counter()
        f.stock=lambda: bag
        def collect(key,n,trail): bag["gtceu:raw_coal"]+=40
        f.collect,f.go_on=collect,lambda key,trail: went.append(key)
        f.gather("minecraft:coal",32,())
        self.assertEqual(went,["minecraft:coal"])

    def test_a_full_bag_does_not_hide_the_raw_coal_at_the_base(self):
        """With 277 raw coal in the crates the bot walked 220 blocks to mine 190, because nothing fitted into its bag."""
        f=self.factory(0)
        bag,store,full=Counter(),Counter({"gtceu:raw_coal":277}),[True]
        f.home,f.unpack=[0,64,0],lambda: None
        f.stock,f.holdings,f.crowded=lambda: Counter(bag),lambda: bag+store,lambda: full[0]
        def restock(key,count):
            if full[0] or bag["gtceu:raw_coal"]: return
            bag["gtceu:raw_coal"]+=95
            store["gtceu:raw_coal"]-=95
        def smelt(*a): raise Blocked("smelting now")
        def mine(*a): self.fail("Went to mine beside a full chest")
        f.restock,f.gather,f.tidy=restock,mine,lambda *a: full.__setitem__(0,False)
        f.recovered.add("minecraft:coal")
        with patch.object(f.graph,"options",smelt),self.assertRaisesRegex(Blocked,"smelting now"): f.ensure("minecraft:coal",190)
        self.assertEqual(bag["gtceu:raw_coal"],95)


class TestOrder(TestCase):
    def test_an_order_builds_on_the_finished_tier(self):
        """The machines of LV and MV stood there, and an order for a generator was refused because nobody could build them."""
        import progress
        p=Progress.__new__(Progress)
        p.factory=SimpleNamespace(graph=None)
        def refuse(*a): raise Blocked("no assembler")
        with patch.object(progress,"reach",refuse):
            for done,through in ((("lv",),"lv"),(("lv","mv"),"mv")):
                p.data=dict(done=[i for t in done for i in planner.MILESTONES[t]])
                self.assertEqual(p.base_for("g:x"),through)
            p.data={}
            with self.assertRaises(Blocked): p.base_for("g:x")


class TestFire(TestCase):
    def test_nobody_walks_to_a_far_vein_for_one_coal(self):
        """The next hammer needed one coal. The veins near the base were empty, and the bot walked 200 blocks for it."""
        for drained,ticks,held,trip in ((True,1600,0,False),(True,1600,5,True),(True,1600*40,0,True),(False,1600,0,True)):
            with self.subTest(drained=drained,ticks=ticks,held=held):
                f=Factory(Graph(dict(recipes=[])),SimpleNamespace(log=Quiet(),features=set(),shafts=[]))
                f.stock,f.holdings=lambda: Counter(),lambda: Counter({"minecraft:coal":held})
                f.drained,asked,raw=({"coal":[[0,0,0]]} if drained else {}),[],Counter()
                f.ensure=lambda item,n: asked.append(item)
                f.stoke(ticks,raw)
                self.assertEqual((bool(asked),bool(raw)),(trip,not trip))


class TestHammers(TestCase):
    def factory(self,bag,electric=True,lefts=()):
        recipes=[dict(id=i,type=planner.CRAFT,**{"in":[],"out":[dict(items=[i],count=1)]}) for i in planner.HAMMERS]
        rows=[dict(slot=n,item=i,count=1,left=u) for n,(i,u) in enumerate(lefts)]
        driver=SimpleNamespace(log=Quiet(),features={"patient"},shafts=[],state=lambda: dict(items=rows,pos=[0,64,0]),
            left=lambda i: max((r["left"] for r in rows if r["item"]==i),default=None))
        f=Factory(Graph(dict(recipes=recipes)),driver)
        f.stations["gtceu:bender"]=dict(electric=electric)
        f.single=f.had_hammer=True
        f.home=[0,64,0]
        f.stock=f.holdings=lambda: Counter(bag)
        f.made=[]
        f.ensure=lambda item,n=1,trail=(): f.made.append((item,n))
        return f

    def test_steel_replaces_iron_once_a_bender_and_steel_are_there(self):
        """Iron ran out with 512 steel in the chests, and all iron hammers were worn out."""
        iron,steel=planner.HAMMER,planner.STEEL_HAMMER
        self.assertEqual(self.factory({"gtceu:steel_ingot":512}).hammer,steel)
        self.assertEqual(self.factory({"gtceu:steel_ingot":512},electric=False).hammer,iron)
        self.assertEqual(self.factory({"gtceu:steel_ingot":20}).hammer,iron)

    def test_both_kinds_dig_and_count(self):
        iron,steel=planner.HAMMER,planner.STEEL_HAMMER
        for bag,held,tier in (({iron:1},iron,3),({steel:1},steel,3),({iron:1,steel:1},steel,3),({},None,0)):
            f=self.factory(bag)
            self.assertEqual((f.digger(3),f.tier(Counter(bag))),(held,tier))
        self.assertTrue(self.factory({steel:1},lefts=[(steel,20)]).fragile())
        self.assertFalse(self.factory({steel:1},lefts=[(steel,3000)]).fragile())
        self.assertFalse(self.factory({steel:1,iron:1},lefts=[(steel,20),(iron,20)]).fragile())

    def test_a_long_haul_takes_one_steel_hammer_or_many_of_iron(self):
        iron,steel=planner.HAMMER,planner.STEEL_HAMMER
        f=self.factory({"gtceu:steel_ingot":512,steel:1},lefts=[(steel,1536)])
        f.outfit(150,())
        self.assertEqual(f.made,[])
        f.outfit(640,())
        self.assertEqual(f.made,[(steel,4)])
        f=self.factory({"gtceu:steel_ingot":512})
        f.retool()
        self.assertEqual(f.made,[(steel,1)])

    def test_a_new_hammer_when_the_last_one_broke_on_the_trip_before(self):
        """Both hammers broke on an iron trip. The next one was for coal, and the search for a pickaxe crashed."""
        steel=planner.STEEL_HAMMER
        f=self.factory({"gtceu:steel_ingot":512})
        f.spare(("minecraft:coal",))
        self.assertEqual(f.made,[(steel,1)])
        f=self.factory({})  # Nothing to make one from, and no tool.
        f.spare(("minecraft:coal",))
        self.assertEqual(f.made,[])


class TestStuckTunnel(TestCase):
    def test_goes_above_the_vein_and_digs_down(self):
        stuck,lost="Stuck for 45 seconds at 1, 62, 2","Baritone stopped before reaching the target"
        for y,reason,wanted in ((62,stuck,["hop","tunnel"]),(20,stuck,["tunnel","hop","tunnel"]),(20,lost,["tunnel"])):
            f,went=Factory(Graph(dict(recipes=[])),None),[]
            f.spots={"g:tin_ore":[-40,-8,72]}
            def do(action,**a):
                went.append(action)
                if went.count("tunnel")==1: raise Blocked("Tunnel ended at [1, 62, 2]. "+reason)
            f.driver=SimpleNamespace(features={"tunnel"},updated=True,do=do,state=lambda: dict(pos=[-91,y,26]),hop=lambda x,z: went.append("hop"))
            with redirect_stdout(io.StringIO()): f.approach("g:tin_ore")
            self.assertEqual(went,wanted)


class TestFreshGround(TestCase):
    def search(self,looked):
        f=Factory(Graph(dict(recipes=[])),None)
        f.home,f.looked,pos,went=[0,64,0],looked,[0,64,0],[]
        def hop(x,z): pos[:]=[x,64,z]; went.append((x,z))
        f.driver=SimpleNamespace(updated=True,state=lambda: dict(pos=list(pos)),hop=hop,walk=lambda p,recover=False: None)
        f.look=lambda: f.looked.append([pos[0],pos[2]])
        with redirect_stdout(io.StringIO()): f.search(lambda survey: [])
        return went

    def test_ore_is_only_looked_for_where_no_survey_reached(self):
        went=self.search([[0,0],[192,0],[192,192],[0,192]])
        self.assertEqual((len(went),len(set(went))),(16,16))
        for x,z in ((0,0),(192,0),(192,192),(0,192)): self.assertNotIn((x,z),went)
        self.assertLess(max(map(abs,went[0])),200)  # The nearest first.

    def test_nothing_is_left_to_see(self):
        self.assertEqual(self.search([[x*96,z*96] for x in range(-9,10) for z in range(-9,10)]),[])


class TestPatches(TestCase):
    def dig(self,patches,ahead=90,slots=8,away=100,fails=False):
        """A trip that finds these patches one after the other. Returns what each of them gave."""
        left,bag=list(patches),Counter()
        f=Factory.__new__(Factory)
        f.local=f.errand=f.hauling=False
        f.home,f.sources=[0,0,0],{"g:raw_sapphire":("g:sapphire_ore",2)}
        f.driver=SimpleNamespace(state=lambda: dict(pos=[away,0,0],items=[dict(slot=i) for i in range(slots)]))
        f.stock,f.hauls,f.fragile=lambda: bag,lambda k: True,lambda: False
        f.ahead=lambda k: ahead-bag[k]
        f.look=lambda: dict(ores={"g:sapphire_ore":left[0][0]} if left else {})
        f.visible=lambda s,o,m: [(1,"g:sapphire_ore",2)] if s["ores"] and m=="sapphire" else []
        got=[]
        def collect(key,count,trail):
            if got and fails: raise Blocked("no way")
            got.append(left.pop(0)[1])
            bag[key]+=got[-1]
        f.collect=collect
        f.gather("g:raw_sapphire",3,())
        self.assertFalse(f.hauling)
        return got

    def test_a_used_up_vein_is_left_for_good(self):
        """Two coal of 64, and after a restart the bot went back to the same vein. A worker did for 28 ores in four minutes."""
        for got,took,gone in ((2,30,True),(17,30,True),(28,30,False),(28,250,True),(40,250,False)):
            f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features=set(),updated=True))
            bag=Counter()
            f.stock,f.digger,f.forget=lambda: bag,lambda tier=1: "g:hammer",Mock()
            f.driver.features={"longmine"}
            f.driver.state=lambda: dict(pos=[-125,29,-119],items=[])
            clock=[0]
            def do(action,**k):
                clock[0]+=took
                bag["g:raw_coal"]+=got
            f.driver.do=do
            f.spots={"g:andesite_coal_ore":[-184,40,-119]}
            with patch("planner.time.monotonic",lambda: clock[0]): f.dig("g:andesite_coal_ore",64,{"g:raw_coal"},False)
            for block,at,out in (("g:coal_ore",[-120,24,-104],gone),("minecraft:deepslate_coal_ore",[-104,24,-120],gone),("g:tuff_coal_ore",[-200,-40,-140],gone),("g:coal_ore",[-120,24,-60],False),("g:tin_ore",[-120,24,-104],False)):
                with self.subTest(got=got,block=block,at=at): self.assertEqual(f.useless(dict(spots={block:at}),block),out)
            self.assertEqual(f.forget.called,gone)

    def test_a_long_haul_ends_when_the_vein_gets_slow(self):
        """940 coal in 23 minutes, the last of it three times slower than the first, while the blast furnace stood empty."""
        for pace,had,legs in ((35,0,10),(100,600,1),(100,0,10),(35,600,10)):
            f=Factory(Graph(dict(recipes=[])),SimpleNamespace(features={"longmine","loadout"},updated=True))
            bag,did,clock=Counter({"g:raw_coal":had}),[],[0]
            f.stock,f.digger,f.fragile=lambda: bag,lambda tier=1: "g:hammer",lambda: False
            f.driver.state=lambda: dict(pos=[-320,60,8],items=[])
            def do(action,**k):
                if action!="mine": return
                did.append(action)
                bag["g:raw_coal"]+=64
                clock[0]+=pace
            f.driver.do=do
            with self.subTest(pace=pace,had=had),patch("planner.time.monotonic",lambda: clock[0]):
                f.dig("g:coal_ore",640,{"g:raw_coal"},True)
                self.assertEqual((len(did),f.weary),(legs,pace==100))

    def test_the_next_patch_comes_along_on_a_long_trip(self):
        """Thirteen sapphires were brought home from a trip of four minutes, with the next patch 16 blocks on."""
        self.assertEqual(self.dig([(5,13),(16,20),(9,70),(5,9)]),[13,20,70])
        self.assertEqual(self.dig([(5,13),(90,20)]),[13])  # Too far away.
        self.assertEqual(self.dig([(5,13),(9,2),(9,40)]),[13,2])
        self.assertEqual(self.dig([(5,13),(9,20)],ahead=15),[13])
        self.assertEqual(self.dig([(5,13),(9,20)],slots=31),[13])
        self.assertEqual(self.dig([(5,13),(9,20)],away=9),[13])
        self.assertEqual(self.dig([(5,13),(9,20)],fails=True),[13])

    def test_outlook_moves_on_to_the_next_tier(self):
        for raw,through,seen in (({"lv":3,"mv":5},"mv",["lv"]),({"mv":5},"mv",["lv","mv"]),({},"hv",["lv","mv","hv"]),({},"steel",[None])):
            got=[]
            p=SimpleNamespace(crew=SimpleNamespace(sync=lambda: None,waiting=lambda: []),through=through,factory=SimpleNamespace(outlook=None),chief=Mock(),skipped=set(),whole_tier=lambda: {})
            with patch("progress.remaining",lambda _,h: got.append(h) or dict(raw={"x":raw.get(h,0)},jobs=[])): Progress.look_ahead(p)
            self.assertEqual((got,sum(p.factory.outlook.values())),(seen,raw.get(seen[-1],0)))


class TestCoal(TestCase):
    def test_boilers_get_one_large_batch_and_wait_for_what_cooks(self):
        """Side work cooked 16 coal at a time in one furnace for four minutes, next to six that were done."""
        for have,raw,busy,asked in ((0,300,False,144),(10,20,False,50),(0,0,False,48),(60,300,False,48),(60,300,"minecraft:coal",48),(0,300,"g:iron",144)):
            got=[]
            route=SimpleNamespace(smeltery=SimpleNamespace(busy=busy),owned=lambda: Counter({"gtceu:raw_coal":raw}),
                factory=SimpleNamespace(stock=lambda: Counter({"minecraft:coal":have}),ensure=lambda i,n: got.append(n)))
            Progress.coal(route,48)
            self.assertEqual(got,[asked],(have,raw,busy))
        route.smeltery.busy="minecraft:coal"
        with self.assertRaisesRegex(Blocked,"in the furnaces"): Progress.coal(route,48)


class TestCircuitStage(TestCase):
    def test_it_follows_the_first_mv_circuit_and_never_blocks_the_rest(self):
        said,built=[],[]
        def add(kind,block):
            if not built: raise Blocked("no quartzite")
        route=SimpleNamespace(plant=SimpleNamespace(add_machine=add,ready=lambda k: len(built)>1),log=SimpleNamespace(event=lambda *a,**k: said.append(k["text"])))
        name,done,work=Progress.circuit_stage(route)
        self.assertEqual((name,done()),("lv_circuit_assembler",False))
        work()
        self.assertEqual((done(),len(said)),(True,1))
        name,done,work=Progress.circuit_stage(route)
        built.extend("ab")
        self.assertTrue(done())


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
        data={}
        self.route=SimpleNamespace(factory=factory,driver=self.bench,data=data,keep=data.update,chief=SimpleNamespace(pick=lambda q,o,c=None: o[0][0]))
        self.liquids=Liquids(self.route)

    def test_glue_travels_in_a_cell(self):
        recipe=self.graph.by_id["g:a/hatch"]
        self.assertEqual((recipe["pour"]["amount"],recipe["in"][0]),(576,dict(items=["g:resin"],count=6)))
        self.liquids.supply(self.assembler,recipe,2)
        self.assertGreaterEqual(self.bench.tank["up"]["g:glue"],1152)
        self.assertEqual(self.bench.resin,20-12)
        # The load did not start. Its resin need not be fetched again, 400 blocks away.
        self.assertGreaterEqual(self.liquids.brewed()["g:resin"],11)
        self.liquids.used(recipe,2)
        self.assertLess(self.liquids.brewed()["g:resin"],2)

    def test_no_trip_for_resin_whose_glue_waits_in_the_assembler(self):
        """Twice the bot set out for trees 400 blocks away with 1,200 mB of glue in the machine."""
        import planner
        hatch=self.graph.by_id["g:a/hatch"]
        per=hatch["in"][0]["count"]
        for glue,asked in ((0,2*per),(2*per,0)):
            bag=Counter({i:9 for p in hatch["in"] for i in p.get("items",[]) if i!="g:resin"}|{UNIVERSAL:1,"g:resin":2*per-glue})
            f=Factory(self.graph,SimpleNamespace(features=set(),state=lambda: dict(items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(bag.items())])),
                      {hatch["type"]:dict(electric=True,volts=32,own=True),"gtceu:centrifuge":dict(electric=True,volts=32,own=True),planner.POURED["g:glue"].split("/")[0]:dict(own=True)})
            f.brewed=lambda: Counter({"g:resin":glue})
            wants=Counter()
            f.ensure=lambda i,n=1,trail=(): wants.update({i:n})
            f.work_off=lambda plan: None
            f.batch({hatch["out"][0]["items"][0]:2})
            self.assertEqual(wants["g:resin"],asked)

    def test_molten_tin_for_the_circuit_assembler(self):
        """It stands far from the melter. The metal goes through the tank of the assembler and travels in cells."""
        P="gtceu:circuit_assembler"
        melt=dict(id="gtceu:extractor/extract_tin_ingot",type="gtceu:extractor",ticks=1,**{"in":[dict(items=["gtceu:tin_ingot"],count=1)],"out":[dict(fluids=["gtceu:tin"],count=144)]})
        make=lambda kind,n: dict(id=f"{kind}/electronic_circuit_lv",type=kind,ticks=1,tickIn=[dict(eu=16)],**{"in":[dict(fluids=["gtceu:tin"],count=n),dict(items=["g:board"],count=1)],"out":[dict(items=["gtceu:basic_electronic_circuit"],count=2)]})
        hand=dict(id="gtceu:shaped/electronic_circuit_lv",type=CRAFT,**{"in":[dict(items=["g:board"],count=1)],"out":[dict(items=["gtceu:basic_electronic_circuit"],count=1)]})
        self.assertNotIn("pour",Graph(dict(recipes=[melt,make(P,72)])).by_id[P+"/electronic_circuit_lv"])  # Half an ingot would stay in the tank.
        graph=Graph(dict(recipes=[melt,make(P,144),hand]))
        recipe=graph.by_id[P+"/electronic_circuit_lv"]
        self.assertEqual((recipe["pour"]["cast"],recipe["in"][0]),(True,dict(items=["gtceu:tin_ingot"],count=1)))
        power,key=dict(electric=True,volts=32),"gtceu:basic_electronic_circuit"
        row={"gtceu:assembler":dict(power,feeder=power),"gtceu:extractor":power}
        self.assertEqual(graph.options(key,Counter(),row)[0]["id"],hand["id"])
        self.assertEqual(graph.options(key,Counter(),{**row,P:power})[0]["id"],recipe["id"])
        self.assertEqual(graph.options(key,Counter(),{**row,"gtceu:assembler":power,P:power})[0]["id"],hand["id"])  # Nothing melts.
        # Eight loads need more than one cell. The bench calls the assembler "a", and the circuit assembler is a third tank.
        bench,far,tin=self.bench,{},Counter({"gtceu:tin_ingot":20})
        near=bench.port
        def port(action,pos,side,**k):
            if pos!=["b"]: return near(action,pos,side,**k)
            home,bench.tank["down"]=bench.tank["down"],far
            try: return near(action,pos,side,**k)
            finally: bench.tank["down"]=home
        bench.port=port
        def melter(station,item,count,tend):
            self.assertIs(station,self.assembler)
            tin[item]-=count
            bench.tank["up"]["gtceu:tin"]=bench.tank["up"].get("gtceu:tin",0)+144*count
        bench.melt=melter
        self.assembler["feeder"]=dict(pos=["c"])
        self.route.factory.graph=graph
        self.route.factory.stock=lambda: tin
        self.liquids.supply(dict(pos=["b"],stand=[0,0,0]),recipe,8)
        self.assertEqual((far["gtceu:tin"],tin["gtceu:tin_ingot"],bench.tank["up"]),(1152,12,{}))

    def test_leftovers_are_cleared_and_catalysts_stay(self):
        self.bench.tank["up"]={"g:tin":24}
        self.liquids.supply(self.assembler,self.graph.by_id["g:a/hatch"],1)
        self.assertEqual((self.bench.purged,set(self.bench.tank["up"])),(["g:tin"],{"g:glue"}))
        self.bench.tank["up"]={"g:iron":100}
        self.liquids.clear(self.assembler)
        self.assertEqual((self.bench.purged,self.liquids.held()[0]["fluid"]),(["g:tin"],"g:iron"))
        self.assertEqual((self.liquids.role("g:iron"),lasting(self.graph.by_id["g:r/cat"])),("catalyst",["g:seed"]))


class TestSpareWays(TestCase):
    """542 raw almandine lay at home while the bot went out for sapphires four times."""
    def test_the_chests_come_before_the_mine(self):
        def r(name,into,n,out,made,eu=30):
            kind="gtceu:"+name.split("/")[0]
            if kind=="gtceu:smelting": kind="minecraft:smelting"
            if kind=="gtceu:shaped": kind="minecraft:crafting"
            return dict(id="gtceu:"+name,type=kind,ticks=20,tickIn=[] if ":" in kind and kind.startswith("minecraft") else [dict(eu=eu)],
                **{"in":[dict(items=["gtceu:"+into],count=n)],"out":[dict(items=["gtceu:"+out],count=made)]})
        graph=Graph(dict(recipes=[
            r("shaped/nugget_assembling_aluminium","aluminium_nugget",9,"aluminium_ingot",1),
            r("electric_blast_furnace/aluminium_from_sapphire_gem","sapphire_gem",1,"aluminium_nugget",3),
            r("smelting/smelt_raw_sapphire_ore_to_ingot","raw_sapphire",1,"sapphire_gem",1),
            r("electric_blast_furnace/blast_aluminium","aluminium_dust",1,"aluminium_ingot",1),
            r("electrolyzer/decomposition_electrolyzing_almandine","almandine_dust",20,"aluminium_dust",2),
            r("macerator/macerate_almandine_gem","almandine_gem",1,"almandine_dust",1),
            r("smelting/smelt_raw_almandine_ore_to_ingot","raw_almandine",1,"almandine_gem",3)]))
        power={"gtceu:"+k:dict(electric=True,volts=128) for k in ("electric_blast_furnace","electrolyzer","macerator")}
        def mine(n,have,stations=power):
            plan=graph.expand({"gtceu:aluminium_ingot":n},1,Counter({"gtceu:"+k:v for k,v in have.items()}),stations)
            return sum(v for k,v in (*plan["raw"].items(),*plan["unresolved"].items()) if k.endswith("raw_sapphire"))
        self.assertEqual(mine(4,dict(aluminium_nugget=18,raw_almandine=7)),0)   # 2 from nuggets, 2 from 21 gems.
        self.assertEqual(mine(6,dict(aluminium_nugget=18,raw_almandine=7)),6)   # Only the rest is mined.
        self.assertEqual(mine(4,dict(raw_almandine=7),{**power,"gtceu:electrolyzer":dict(electric=True,volts=8)}),12)

    def test_nobody_grinds_tools(self):
        """An aluminium screwdriver was to be made for the dust in it."""
        grind=dict(id="gtceu:macerator/macerate_hv_aluminium_screwdriver",type="gtceu:macerator",ticks=9,tickIn=[dict(eu=2)],
            **{"in":[dict(items=["gtceu:hv_aluminium_screwdriver"],count=1)],"out":[dict(items=["g:dust"],count=2)]})
        self.assertEqual(Graph(dict(recipes=[grind])).options("g:dust",Counter(),{"gtceu:macerator":dict(electric=True,volts=32)}),[])

    def test_nuggets_at_hand_do_not_wait_for_the_furnace(self):
        craft=dict(id="gtceu:shaped/nugget_assembling_aluminium",type="minecraft:crafting",ticks=0,
            **{"in":[dict(items=["gtceu:aluminium_nugget"],count=9)],"out":[dict(items=["gtceu:aluminium_ingot"],count=1)]})
        blast=dict(id="gtceu:electric_blast_furnace/blast_aluminium",type="gtceu:electric_blast_furnace",ticks=884,tickIn=[dict(eu=120)],
            **{"in":[dict(items=["gtceu:aluminium_dust"],count=1)],"out":[dict(items=["gtceu:aluminium_ingot"],count=1)]})
        f=Factory(Graph(dict(recipes=[craft,blast])),SimpleNamespace(log=Quiet(),features=set(),shafts=[]))
        f.stations={blast["type"]:dict(electric=True,apart=True,volts=128,pos=[0,0,0])}
        f.crowded=lambda: False
        f.jobs=[dict(item="gtceu:aluminium_ingot",recipe=r["id"],batches=n,made=n,type=r["type"]) for r,n in ((craft,2),(blast,30))]
        f.running={blast["type"]:120}
        for nuggets,some in ((20,2),(8,None)):
            f.todo={"gtceu:aluminium_ingot":32}
            f.holdings=lambda: Counter({"gtceu:aluminium_nugget":nuggets,"gtceu:aluminium_dust":30})
            self.assertEqual(f.early("g:x"),"gtceu:aluminium_ingot" if some else None)
            self.assertEqual(f.part.get("gtceu:aluminium_ingot"),some)


class TestMovable(TestCase):
    def test_the_server_lets_go_of_every_part_that_a_plan_takes_down(self):
        """The rebuilt blast furnace stood still half way, because its old energy hatch was not on the list in the mod."""
        import pathlib
        code=pathlib.Path(__file__).with_name("src").joinpath("main/java/dev/autoplayer/Workshop.java").read_text(encoding="utf-8")
        allowed=set(re.findall(r'"([a-z0-9_]+:[a-z0-9_]+)"',code.split("MOVABLE = Set.of(")[1].split("private static Map")[0]))
        taken={s["item"] for name in works.PLANS for s in works.PLANS[name]() if s["do"]=="take"}
        self.assertEqual(taken-allowed,set())


class TestHeat(TestCase):
    """One silicon dust lay in a furnace of 1800 degrees and the bot waited for it until it gave up."""
    def test_a_furnace_only_gets_what_its_coils_melt(self):
        bake=lambda key,out,heat: dict(id=key,type=works.EBF,heat=heat,ticks=100,tickIn=[dict(eu=120)],out=[dict(items=[out],count=1)],**{"in":[dict(items=[out+"_dust"],count=1)]})
        graph=Graph(dict(recipes=[bake("g:si","g:silicon",2273),bake("g:al","g:aluminium",1700)]))
        stock=Counter({"g:silicon_dust":1,"g:aluminium_dust":1})
        def missing(heat): return graph.expand({"g:silicon":1,"g:aluminium":1},1,Counter(stock),{works.EBF:dict(electric=True,volts=480,heat=heat)})["unresolved"]
        self.assertEqual((missing(1800),missing(2700)),({"g:silicon":1},{}))

    def test_copper_for_the_coils_comes_in_cells(self):
        """The melter only pushes into the weak assembler, and the coils take 120 EU a tick."""
        coil=dict(id="gtceu:assembler/coil_kanthal",type="gtceu:assembler",ticks=300,out=[dict(items=["g:coil"],count=1)],**{"in":[dict(fluids=["gtceu:copper"],count=144),dict(items=["g:wire"],count=8)]})
        melt=dict(id="gtceu:extractor/extract_copper_ingot",type="gtceu:extractor",ticks=20,out=[dict(fluids=["gtceu:copper"],count=144)],**{"in":[dict(items=["minecraft:copper_ingot"],count=1)]})
        r=Graph(dict(recipes=[coil,melt])).by_id[coil["id"]]
        self.assertTrue(r["pour"]["cast"])
        self.assertNotIn("melt",r)
