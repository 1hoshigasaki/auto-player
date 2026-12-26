"""Replay the exported pack recipes from the old 16-steel checkpoint.

This is a material-balance simulation. Deposits are accessible, steam stays full,
recipes finish immediately and tools do not wear out. TestRoute covers timed
batches, navigation, steam reserves and interruptions in the earlier stages.
"""
from collections import Counter
from contextlib import redirect_stdout
import gzip
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from nether import SULFUR, Nether
from planner import UNIVERSAL, BENCH, CRAFT, FURNACE, HARVEST, MILESTONES, PICKS, PREFERRED, TOOLS
from planner import UNIVERSAL, Factory, Graph, output_count, requirements
from progress import BOILER, BUCKET, CHEST, CIRCUIT, COMPRESSOR, FULL, MOLDS, PBF, STEAM
from progress import STEEL, TOOLKIT, Progress, reach, remaining
from runlog import Quiet
from runner import Driver, Blocked

CATALOG=Path(os.getenv("AUTO_PLAYER_TEST_CATALOG",Path(__file__).resolve().parents[1]/".cache/auto-player/catalog.json.gz"))


class Workshop:
    CHESTS=1

    draw=Driver.draw

    def build(self,block): return self.do("build",item=block)["pos"]

    def __init__(self,graph):
        self.home=[0,64,0]
        self.graph=graph
        self.blocks={(1,64,0):BENCH,(0,64,1):FURNACE,(-1,64,0):BOILER,(-1,65,0):COMPRESSOR,(8,65,0):PBF}
        self.inv=Counter({STEEL:16,PICKS[0]:1,PICKS[1]:1,"minecraft:cobblestone":32,"minecraft:dirt":16,"minecraft:coal":5,PICKS[2]:1,BUCKET:2,**dict.fromkeys(TOOLKIT,1)})
        self.updated=True
        self.features,self.shafts,self.meanwhile=set(),[],None
        self.peak=0
        self.commands=Counter()
        self.crafts=Counter()
        self.water=Counter()
        self.molds=Counter()
        self.chest=Counter()
        self.sources={b:(k,t) for k,(b,t) in HARVEST.items()}
        self.sources['minecraft:gravel']=('minecraft:flint',0)
        self.sources['gtceu:rubber_log']=('gtceu:sticky_resin',0)  # And the log itself.

    def state(self):
        return dict(pos=self.home,world="Auto Player Test",nearby=[dict(block=v,pos=list(k)) for k,v in self.blocks.items()],items=[dict(slot=i,item=k,count=v) for i,(k,v) in enumerate((+self.inv).items())])

    def walk(self,*a,**kw):pass

    def hop(self,*a):pass

    def station(self,block):return next((list(k) for k,v in self.blocks.items() if v==block),None)

    def reclaim(self,*a):pass

    def settle(self,*a):pass

    def port(self,op,pos,side,**kw):
        block=self.blocks[tuple(pos)]
        if op=='inspect':
            if block==CHEST:return dict(block=block,items=[dict(item=k,count=n,extractable=True) for k,n in (+self.chest).items()])
            if block==BOILER:return dict(block=block,items=[],tanks=[dict(fluid="minecraft:water",amount=self.water[tuple(pos)])],getCurrentTemperature='0')
            return dict(block=block,items=[dict(item=k,count=n,extractable=True) for k,n in (+self.molds).items()] if block==STEAM['gtceu:alloy_smelter'] else [],tanks=[dict(fluid="gtceu:steam",amount=16000)])
        self.commands[op]+=1
        if op=='fill':
            assert self.inv[FULL]>0
            self.inv[FULL]-=1;self.inv[BUCKET]+=1;self.water[tuple(pos)]+=1000
            return {}
        if block==CHEST:
            n=kw['count']*(1 if op=='insert' else -1)
            self.chest[kw['item']]+=n;self.inv[kw['item']]-=n
            return dict(moved=abs(n))
        raise AssertionError(op)

    def transfer(self,op,pos,side,item,count):
        if self.blocks[tuple(pos)]==CHEST:
            self.port(op,pos,side,item=item,count=count)
            return
        assert self.blocks[tuple(pos)]==STEAM['gtceu:alloy_smelter']
        n=count*(1 if op=='insert' else -1)
        self.molds[item]+=n;self.inv[item]-=n
        assert self.inv[item]>=0 and self.molds[item]>=0

    def process(self,r,station,req,key,fuel,batches,fuel_count,tend):
        assert self.blocks[tuple(station['pos'])]==station['block']
        assert req==Counter({k:v*batches for k,v in requirements(r,self.inv).items()})
        if r["type"] in STEAM:
            x,y,z=station["pos"]
            assert self.blocks[x,y-1,z]==BOILER
            assert self.water[x,y-1,z]>=4000
        self.commands['batch']+=1
        for p in r["in"]:
            if p.get('chance')==0: assert self.molds[p['items'][0]]==1
            assert 'fluids' not in p
        if fuel: req[fuel]+=fuel_count
        self.produce(r,req,key,batches)
        return batches*output_count(r,key)

    def produce(self,r,req,key,n):
        assert not(req-self.inv),(r["id"],req-self.inv)
        self.inv-=req
        self.inv[key]+=n*output_count(r,key)
        self.crafts[key]+=n*output_count(r,key)
        self.inv[BUCKET]+=req[FULL]
        self.check()

    def check(self):
        self.peak=max(self.peak,len(+self.inv))
        assert self.peak<=36,self.inv
        assert len(+self.chest)<=27*self.CHESTS

    def do(self,op,**a):
        self.commands[op]+=1
        if sum(self.commands.values())>25000:raise RuntimeError("budget")
        if op=='survey':return dict(water=[2,64,1],ores={k:1 for k in self.sources},tiers={k:t for k,(_,t) in self.sources.items()})
        if op=='equip':return {}
        if op=='bucket':
            assert self.inv[BUCKET]>0
            self.inv[BUCKET]-=1;self.inv[FULL]+=1
            return {}
        if op in ('build','place'):
            at=(len(self.blocks),64,3) if op=='build' else (a['x'],a['y'],a['z'])
            assert self.inv[a['item']] and at not in self.blocks
            self.inv[a['item']]-=1;self.blocks[at]=a['item']
            return dict(pos=list(at))
        if op=='mine':
            key=self.sources[a['block']][0]
            self.inv[key]+=a['count']
            if key=='gtceu:sticky_resin': self.inv['gtceu:rubber_log']+=a['count']
            self.check()
            return {}
        assert op=='craft',op
        r=self.graph.by_id[a['recipe']]
        assert r["type"]==CRAFT
        req=requirements(r,self.inv)
        assert not(req-self.inv)
        self.produce(r,Counter({k:n for k,n in req.items() if not k.endswith(TOOLS)}),r['out'][0]['items'][0],1)
        return {}

    def setup(self,path):
        path.write_text(json.dumps(dict(home=self.home,done=['mining tools','hand tools','bronze machines','steam','firebricks','blast furnace','steel'],boiler=[-1,64,0],stations={'gtceu:compressor':dict(block=COMPRESSOR,pos=[-1,65,0],own=True),PBF:dict(block=PBF,pos=[8,65,0],own=True,batch=8)})))

class Equipped(Workshop):
    """The current bridge. A bag that empties itself, several chests and metal put away earlier."""
    CHESTS=4

    def __init__(self,graph):
        super().__init__(graph)
        self.features={"longmine","loadout"}
        self.log=Quiet()
        self.blocks[3,64,0]=CHEST
        self.chest.update({"minecraft:copper_ingot":110,"gtceu:tin_ingot":142,"minecraft:iron_ingot":186,STEEL:100})

    def setup(self,path):
        super().setup(path)
        path.write_text(json.dumps(dict(json.loads(path.read_text()),chest=[3,64,0],stored=dict(self.chest))))

    def do(self,op,**a):
        if op not in ("loadout","trash"): return super().do(op,**a)
        self.commands[op]+=1
        if op=="trash": self.inv[a["item"]]-=a["count"]
        return {}


class Crowded(Workshop):
    """No boiler fits at home any more, two fit at the first flat spot and the rest at the second."""
    SITES=[[20,64,0],[40,64,0]]

    def __init__(self,graph):
        super().__init__(graph)
        self.pos=self.home

    def state(self):
        s=super().state()
        return dict(s,pos=self.pos,nearby=[r for r in s["nearby"] if abs(r["pos"][0]-self.pos[0])<=8])

    def walk(self,pos,recover=False): self.pos=list(pos)

    def near(self,pos): assert abs(pos[0]-self.pos[0])<=8,(pos,self.pos)

    def station(self,block): return next((r["pos"] for r in self.state()["nearby"] if r["block"]==block),None)

    def port(self,op,pos,side,**kw):
        self.near(pos)
        return super().port(op,pos,side,**kw)

    def process(self,r,station,*a):
        self.near(station["pos"])
        return super().process(r,station,*a)

    def boilers(self,x): return [p for p,b in self.blocks.items() if b==BOILER and abs(p[0]-x)<=8]

    def do(self,op,**a):
        if op=="survey" and self.pos[0]<20:
            return dict(super().do(op,**a),site=dict(stand=next(s for s in self.SITES if len(self.boilers(s[0]))<2),back=[0,64,0],facing="east"))
        if op=="build" and a["item"]==BOILER:
            n=len(self.boilers(self.pos[0]))
            if self.pos==self.home or n>1: raise Blocked("No clear supported site within reach. Too full")
            return super().do("place",item=BOILER,x=self.pos[0]+2*n+1,y=64,z=0)
        if op=="place": self.near((a["x"],a["y"],a["z"]))
        return super().do(op,**a)


@skipUnless(CATALOG.is_file(),"Set AUTO_PLAYER_TEST_CATALOG to a 1.14.5 recipe export (.json.gz)")
class LiveCatalogRoute(TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(CATALOG) as source: cls.graph=Graph(json.load(source))
        # The trip itself is covered in test_nether.
        def deliver(self,goal,count): self.driver.inv[goal]=max(count,self.driver.inv[goal])
        trip=patch.object(Nether,"trip",deliver)
        trip.start()
        cls.addClassCleanup(trip.stop)


    def test_fresh_plan_cannot_recycle_its_own_firebricks(self):
        world=Workshop(self.graph)
        world.inv.clear()
        world.blocks.clear()
        with TemporaryDirectory() as folder:
            route=Progress(Factory(self.graph,world),Path(folder)/"save.json",through="circuit")
            plan=remaining(route)
            self.assertFalse(plan["unresolved"])
            self.assertGreaterEqual(plan["raw"]["minecraft:clay_ball"],528)
            self.assertEqual(sum(j["made"] for j in plan["jobs"] if j["item"]==STEEL),28)

    def test_no_plastic_of_the_endgame_for_a_cell(self):
        """A bender makes sixteen fluid cells from one plate of a plastic that only much later machines make."""
        stations={"gtceu:bender":dict(electric=True,volts=32),"gtceu:primitive_blast_furnace":{}}
        made={j["item"] for j in self.graph.expand(UNIVERSAL,1,Counter({STEEL:9}),stations)["jobs"]}
        self.assertIn("gtceu:steel_plate",made)
        self.assertFalse([i for i in made if "benzimidazole" in i or "silicone" in i or "styrene" in i])

    def test_goals_say_what_is_missing(self):
        self.assertEqual(reach(self.graph,"minecraft:bucket"),"tools")
        self.assertEqual(reach(self.graph,"gtceu:lp_steam_macerator"),"tools")
        self.assertEqual(reach(self.graph,"gtceu:steel_ingot",4),"steel")
        with self.assertRaisesRegex(Blocked,"cannot build and power yet|No route yet"): reach(self.graph,"ae2:controller")
        with self.assertRaisesRegex(ValueError,"No recipe"): reach(self.graph,"gtceu:does_not_exist")

    def test_steam_machines_move_to_a_flat_spot_when_home_is_full(self):
        world=Crowded(self.graph)
        with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            save=Path(folder)/"progress.json"
            world.setup(save)
            route=Progress(Factory(self.graph,world),save,through="circuit")
            route.run()
            self.assertEqual(world.inv[CIRCUIT],1)
            self.assertEqual(sorted(route.data["annex"].values()),[[20,64,0],[20,64,0],[40,64,0]])
            self.assertEqual([len(world.boilers(x)) for x in (0,20,40)],[1,2,1])
            self.assertIn([20,64,0],route.standing())
            Progress(Factory(self.graph,world),save,through="lv").run()  # Used again after a restart.
            self.assertEqual(Counter(world.blocks.values())[BOILER],4)

    def test_parts_are_made_in_whole_batches(self):
        loads=[]
        for whole in (False,True):
            world=Equipped(self.graph)
            with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
                save=Path(folder)/"save.json"
                world.setup(save)
                route=Progress(Factory(self.graph,world),save,through="lv")
                if not whole: route.factory.batch=lambda goals,f=route.factory: [f.ensure(k,n) for k,n in goals.items()]
                route.run()
                self.assertTrue(set(MILESTONES["lv"])<=set(route.data["done"]))
            loads.append((world.commands["batch"],world.commands["extract"]))
        self.assertLess(loads[1][0],loads[0][0]*.6)
        self.assertLess(loads[1][1],loads[0][1])

    def test_raw_gems_put_away_are_written_down(self):
        with TemporaryDirectory() as folder:
            route=Progress(Factory(self.graph,Workshop(self.graph)),Path(folder)/"save.json",through="lv")
            for gem in ("coal","redstone","diamond"): self.assertIn("gtceu:raw_"+gem,route.wanted)

    def test_real_recipes_from_legacy_steel_to_lv(self):
        self.assertFalse(set(PREFERRED.values())-self.graph.by_id.keys())
        world=Workshop(self.graph)
        with TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            save=Path(folder)/"progress.json"
            world.setup(save)
            route=Progress(Factory(self.graph,world),save,through="circuit")
            estimate=remaining(route)
            self.assertFalse(estimate["unresolved"])
            self.assertEqual(sum(j["made"] for j in estimate["jobs"] if j["item"]==STEEL),12)
            route.run()
            self.assertEqual(world.inv[CIRCUIT],1)
            self.assertEqual(world.crafts[STEEL],12)
            self.assertEqual(Counter(world.blocks.values())[BOILER],4)
            self.assertFalse(+world.molds)
            for mold in MOLDS:
                self.assertEqual(world.crafts[mold],1)
                self.assertEqual(world.inv[mold]+world.chest[mold],1)
            # A fresh process must reuse placed pairs, recover stored parts and make more circuits.
            route=Progress(Factory(self.graph,world),save,through="lv")
            route.run()
            self.assertTrue(set(MILESTONES["lv"])<=set(route.data["done"]))
            for item in ("gtceu:lv_steam_turbine","gtceu:lv_macerator","gtceu:electric_blast_furnace"):
                self.assertEqual(world.inv[item]+world.chest[item],1)
            self.assertGreater(world.crafts[CIRCUIT],1)
            self.assertEqual(Counter(world.blocks.values())[BOILER],4)
            self.assertLess(world.peak,36)
            # Any item can be the goal, and more of one that was made before.
            route=Progress(Factory(self.graph,world),save,goal=("gtceu:lv_machine_hull",3))
            self.assertEqual(route.through,"steam")
            route.run()
            self.assertEqual(world.inv["gtceu:lv_machine_hull"],3)
            with self.assertRaisesRegex(Blocked,"working gtceu:assembler station for gtceu:diode"):
                Progress(Factory(self.graph,world),save).run()
            self.assertNotIn("gtceu:aluminium_ingot",json.loads(save.read_text())["done"])
