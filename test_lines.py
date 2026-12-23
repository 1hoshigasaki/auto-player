"""Simulate the stone platform and the powered base with the rules read from GTCEu 7.5.1 and the pack's config."""
from collections import Counter
from math import dist, floor
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

import lines
import planner
import progress
import runner
from lines import CABLE, HP_BOILER, SIDES, TURBINE
from planner import BENCH, FURNACE, Factory, Graph
from progress import FULL, STONES, TRASH, Progress
from quests import Book
from runner import Blocked, Driver, Halt
from test_production import Clock
from test_progress import FULL_SET, RECIPES, World, parse

CIRCUIT="{Configuration:1}"
MORE='''
g:shaped/plate_steel <C 1x3> 1 g:iron_hammer, 2 g:steel_ingot => 1 g:steel_plate
g:bender/bend_steel_to_plate <g:bender 0x0> 1 g:steel_ingot => 1 g:steel_plate t56 eu24
g:bender/bend_with_fluid <g:bender 0x0> 1 g:steel_ingot => 1 g:steel_plate t1 eu1
g:bender/bend_too_strong <g:bender 0x0> 1 g:steel_ingot => 1 g:steel_plate t1 eu120
g:extractor/extract_tin_alloy_ingot <g:extractor 0x0> 1 g:tin_alloy_ingot => 1 g:nothing t87 eu30
g:assembler/coil_cupronickel <g:assembler 0x0> 8 g:cupronickel_double_wire, 8 g:bronze_foil => 1 g:cupronickel_coil_block t200 eu30
minecraft:torch <C 1x2> 1 minecraft:coal, 1 minecraft:stick => 4 minecraft:torch
'''
def powered():
    rows=[parse(line) for line in MORE.strip().splitlines()]
    rows[1]["in"].append(dict(items=["gtceu:programmed_circuit"],count=1,nbt=CIRCUIT,chance=0,maxChance=10000))
    rows[2]["in"].append(dict(fluids=["gtceu:steam"],count=10))
    rows[4]["out"]=[dict(fluids=["gtceu:tin_alloy"],count=144)]
    rows[5]["in"].append(dict(fluids=["gtceu:tin_alloy"],count=144))
    return rows


class Fire:
    def __init__(self): self.water=self.temp=self.fuel=self.burn=self.steam=self.cool=self.ticks=0; self.dry=False


class Powered(World):
    """The base at the origin, the platform some way off. Feet stand at y 64 on the lawn and 65 on the floor."""
    CORNER=[8,64,8]

    def __init__(self,clock,bag,**args):
        super().__init__(clock,bag,features=(*FULL_SET,"trash","platform","plant","raised","bridge"),**args)
        self.recipes={r["id"]:r for r in (*RECIPES,*powered())}
        self.hill=0  # Blocks to dig away. Half of them drop as dirt.
        self.floor,self.fronts,self.open,self.settings=set(),{},set(),{}
        self.pushes,self.liquid={},Counter()
        self.fires,self.tank,self.energy,self.stock,self.work_left={},0,0,{},{}
        self.river={(x,z) for x in range(3,7) for z in range(-60,60) if z!=11 or x<6}  # Narrower at one place.
        self.trashed,self.dropped,self.quarried=Counter(),Counter(),[]
        self.blocks.update({(1,64,0):BENCH,(0,64,1):FURNACE})
        from test_progress import Machine
        self.furnaces[0,64,1]=Machine()

    # Building

    def plot(self,count): return dict(corner=self.CORNER,place=90,dig=self.hill,size=count)
    def cells(self,x,y,z,count): return [(x+i,y,z+j) for i in range(count) for j in range(count)]
    def gaps(self,x,y,z,count,side="up"):
        if side=="up": return dict(missing=sum(c not in self.floor for c in self.cells(x,y,z,count)),above=self.hill)
        way,lane=SIDES[side],(0,1) if side in ("east","west") else (1,0)
        rows=[[(x+way[0]*i+lane[0]*j,y,z+way[2]*i+lane[1]*j) for j in (0,1)] for i in range(count)]
        self.strip=[c for row in rows for c in row]
        land=max((i+1 for i,row in enumerate(rows) if any((a,c) in self.river for a,_,c in row)),default=0)
        return dict(missing=sum(c not in self.floor for c in self.strip),above=0,land=land if land<count else -1)
    def submit(self,action,session="",**a):
        if action!="platform": return super().submit(action,session,**a)
        self.tick()
        self.sent[action]+=1
        text="Platform finished"
        self.bag["minecraft:dirt"]+=self.hill//2
        self.hill=0
        side=a.pop("side",None)
        if side: self.gaps(**a,side=side)
        for cell in self.strip if side else self.cells(**a):
            if cell in self.floor: continue
            rock=next((k for k in STONES if self.bag[k]),None)
            if not rock:
                text="Platform needs more blocks"
                break
            self.bag[rock]-=1
            self.floor.add(cell)
            self.clock.now+=1
        self.events[:0]=[dict(time=self.clock.now,text=text),dict(time=self.clock.now,text="Laying a platform")]

    def mine(self,block,count):
        if block=="minecraft:stone": self.quarried.append(tuple(self.pos))
        super().mine(block,count)

    def trash(self,item,count):
        assert item in TRASH,"Would destroy "+item
        n=min(count,self.bag[item])
        self.bag[item]-=n
        self.trashed[item]+=n
        return dict(discarded=n)

    def discard(self,item,count):
        got=super().discard(item,count)
        self.dropped[item]+=got["discarded"]
        return got

    def sees(self,pos):
        eye=(self.pos[0]+.5,self.pos[1]+1.62,self.pos[2]+.5)
        spots=[tuple(c+.5+.49*s for c,s in zip(pos,side)) for side in ((0,0,0),*SIDES.values())]
        for spot in spots:
            cells={tuple(floor(e+(g-e)*t/300) for e,g in zip(eye,spot)) for t in range(301)}
            if not any(c!=tuple(pos) and (c in self.blocks or c in self.floor) for c in cells): return dist(eye,spot)<5
        return False

    def place(self,item,x,y,z):
        if y!=65: return super().place(item,x,y,z)
        pos=(x,y,z)
        if (x,64,z) not in self.floor or pos in self.blocks: raise ValueError("Occupied or unsupported")
        if [x,z]==self.pos[::2]: raise ValueError("Standing in the way")
        if not self.sees(pos): raise ValueError("Cannot reach "+str(pos))
        dx,dz=self.pos[0]-x,self.pos[2]-z
        self.fronts[pos]=("east" if dx>0 else "west") if abs(dx)>abs(dz) else "south" if dz>0 else "north"
        if item==HP_BOILER: self.fires[pos]=Fire()
        self.stock[pos]=(Counter(),Counter())
        return self.put(item,pos)

    def connect(self,x,y,z,side):
        assert self.blocks.get((x,y,z))==CABLE
        if not self.sees((x,y,z)): raise ValueError("Machine must be visible and within reach")
        if not self.bag["gtceu:iron_wire_cutter"]: raise ValueError("Need a wire_cutter")
        there=self.blocks.get(tuple(a+b for a,b in zip((x,y,z),SIDES[side])))
        if not there: raise ValueError("Nothing to connect on this side")
        self.open.add(((x,y,z),side))
        return dict(connected=side)

    def output_fluids(self,x,y,z,side):
        assert side!=self.fronts[x,y,z]
        if not self.sees((x,y,z)): raise ValueError("Machine must be visible and within reach")
        if not self.bag["gtceu:iron_wrench"]: raise ValueError("Need a wrench")
        self.pushes[x,y,z]=side
        return dict(side=side)

    def circuit(self,x,y,z,count):
        self.settings[x,y,z]=count
        return dict(circuit=count)

    # Power

    def wired(self,pos):
        """Follow open cable sides from a machine back to the front of the turbine."""
        x,y,z=pos
        z,side=next(((z+d,s) for d,s in ((1,"north"),(-1,"south")) if ((x,y,z+d),s) in self.open),(0,""))
        if not side: return False
        while self.blocks.get((x,y,z))==CABLE and ((x,y,z),"west") in self.open: x-=1
        return self.blocks.get((x,y,z))==TURBINE and self.fronts[x,y,z]=="east"

    def tick(self):
        n=int((self.clock.now-self.last)*20)
        super().tick()
        if self.paused or not self.fires: return
        turbine=next((p for p,b in self.blocks.items() if b==TURBINE),None)
        for _ in range(n):
            for pos,b in self.fires.items():
                b.ticks+=1
                if not b.burn and b.fuel: b.fuel,b.burn=b.fuel-1,800
                if b.burn:
                    b.burn-=1
                    b.cool=45
                    if b.temp<1000 and b.ticks%12==0: b.temp+=1
                elif b.cool: b.cool-=1
                elif b.temp: b.temp,b.cool=b.temp-1,45
                if b.ticks%10==0:
                    if b.temp<100: b.dry=False
                    else:
                        wet=b.water>0
                        assert not (b.dry and wet),"Boiler exploded"
                        b.water-=wet
                        b.dry=not wet
                        if wet: b.steam=min(16000,b.steam+int(150*b.temp/1000))
                side=next((s for s,d in SIDES.items() if turbine and tuple(a+c for a,c in zip(pos,d))==turbine),None)
                if side and side!=self.fronts[pos]:
                    sent=min(b.steam,16000-self.tank)
                    self.tank+=sent
                    b.steam-=sent
            if self.tank>=64 and self.energy<=2048-32: self.tank,self.energy=self.tank-64,self.energy+32
            for pos,(inside,out) in self.stock.items():
                kind=self.blocks[pos].replace("gtceu:lv_","gtceu:")
                if kind not in lines.MACHINES or not +inside and pos not in self.work_left: continue
                name=dict(extractor="extractor/extract_tin_alloy_ingot",assembler="assembler/coil_cupronickel").get(
                    kind.split(":")[1],"bender/bend_steel_to_plate")
                r=self.recipes["gtceu:"+name]
                eu=r["tickIn"][0]["eu"]
                if pos not in self.work_left:
                    if any(self.settings.get(pos)!=1 if p.get("chance")==0 else self.liquid[pos]<p["count"] if p.get("fluids")
                           else inside[p["items"][0]]<p["count"] for p in r["in"]): continue
                    for p in r["in"]:
                        if p.get("fluids"): self.liquid[pos]-=p["count"]
                        elif p.get("chance")!=0: inside[p["items"][0]]-=p["count"]
                    self.work_left[pos]=r["ticks"]
                if self.wired(pos) and self.energy>=eu: self.energy,self.work_left[pos]=self.energy-eu,self.work_left[pos]-1
                else: self.work_left[pos]=min(r["ticks"],self.work_left[pos]+1)
                if self.work_left[pos]<=0 and not any(n for k,n in out.items() if k not in r["out"][0].get("items",[])):
                    del self.work_left[pos]
                    if r["out"][0].get("items"): out[r["out"][0]["items"][0]]+=1
                    else:  # Pushed into the neighbour on the chosen side.
                        there=tuple(a+b for a,b in zip(pos,SIDES[self.pushes[pos]]))
                        assert self.blocks[there]=="gtceu:lv_assembler"
                        self.liquid[there]+=144

    # Ports

    def inspect(self,x,y,z,side):
        pos=(x,y,z)
        if pos not in self.stock: return super().inspect(x,y,z,side)
        if not self.sees(pos): raise ValueError("Machine must be visible and within reach")
        view=dict(block=self.blocks[pos],items=[],tanks=[],getFrontFacing=self.fronts[pos])
        if b:=self.fires.get(pos):
            view.update(tanks=[dict(fluid="minecraft:water",amount=b.water)],steam=b.steam,getCurrentTemperature=str(b.temp),
                        getStatus="WORKING" if b.burn else "IDLE",items=[dict(item="minecraft:coal",count=b.fuel,extractable=False)] if b.fuel else [])
        else:
            view["items"]=[dict(item=k,count=n,nbt="",extractable=True) for k,n in (+self.stock[pos][side=="down"]).items()]
            view.update(circuit=self.settings.get(pos,0),getStatus="WORKING" if pos in self.work_left else "IDLE")
        return view

    def insert(self,x,y,z,side,item,count):
        pos=(x,y,z)
        if pos not in self.stock: return super().insert(x,y,z,side,item,count)
        n=min(count,self.bag[item])
        if not n or not self.sees(pos): raise ValueError("Port refused transfer")
        self.bag[item]-=n
        if pos in self.fires: self.fires[pos].fuel+=n
        else: self.stock[pos][0][item]+=n
        return dict(moved=n)

    def slot(self,pos,block,side,action):
        return self.stock[pos][side=="down"] if pos in self.stock else super().slot(pos,block,side,action)

    def fill(self,x,y,z,side,item):
        b=self.fires.get((x,y,z))
        if not b: return super().fill(x,y,z,side,item)
        if not self.bag[item]: raise ValueError("Missing "+item)
        if not b.water and b.temp>=90: raise ValueError("Refusing to refill a hot dry boiler")
        self.bag[item]-=1
        self.bag["minecraft:bucket"]+=1
        b.water=min(16000,b.water+1000)
        return dict(container="minecraft:bucket")

    def ae_info(self,x,y,z,side,item):
        acceptor=next((p for p,b in self.blocks.items() if b=="ae2:energy_acceptor"),None)
        on=bool(acceptor) and self.wired(acceptor) and dist(acceptor,(x,y,z))==1 and self.energy>0
        return dict(active=on,powered=on)


KIT={"minecraft:iron_pickaxe":2,"minecraft:stone_pickaxe":1,"gtceu:iron_mining_hammer":1,"minecraft:iron_shovel":1,"gtceu:iron_axe":1,
     "gtceu:iron_hammer":1,"gtceu:iron_file":1,"gtceu:iron_wrench":1,"gtceu:iron_wire_cutter":1,"minecraft:coal":64,
     "minecraft:bucket":4,TURBINE:1,HP_BOILER:3,CABLE:16,"gtceu:lv_bender":1,"gtceu:lv_macerator":1,"gtceu:lv_wiremill":1,"gtceu:lv_extractor":1,"gtceu:lv_assembler":1,"gtceu:lv_alloy_smelter":1,"gtceu:lv_compressor":1,"gtceu:lv_centrifuge":1,"gtceu:lv_polarizer":1,"gtceu:lv_lathe":1,"gtceu:iron_wrench":1,
     "gtceu:steel_ingot":20,"minecraft:stick":4}
POWER_STAGES=("platform","bridge","power","gtceu:lv_bender","gtceu:lv_macerator","gtceu:lv_wiremill","gtceu:lv_extractor","gtceu:lv_assembler","gtceu:lv_alloy_smelter","gtceu:lv_compressor","gtceu:lv_centrifuge","gtceu:lv_polarizer","gtceu:lv_lathe")


class TestPlant(TestCase):
    def setUp(self):
        self.clock=Clock()
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.save=Path(self.folder.name)/"runtime"/"progress.json"
        for module in (runner,progress,lines,planner):
            p=patch.object(module,"time",self.clock)
            p.start()
            self.addCleanup(p.stop)
        p=patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def open(self,world,limit=4000,through="lv"):
        route=Progress(Factory(Graph(dict(recipes=list(world.recipes.values()))),Driver(world,limit),None,Book(None)),self.save,1,through=through)
        route.factory.home=[0,64,0]
        route.keep(home=[0,64,0])
        route.driver.meanwhile=None
        return route

    def build(self,world,through="lv"):
        """Run the powered stages the way run() does, from whatever was saved."""
        route=self.open(world,through=through)
        route.recount()
        for name,done,work in route.powered_stages():
            if not done(): work()
            self.assertTrue(done(),name)
        return route

    def test_coils_are_made_with_metal_melted_next_door(self):
        world=Powered(self.clock,KIT)
        route=self.build(world)
        world.bag.update({"gtceu:cupronickel_double_wire":32,"gtceu:bronze_foil":32,"gtceu:tin_alloy_ingot":5})
        self.assertEqual(list(world.pushes.values()),["east"])
        route.factory.ensure("gtceu:cupronickel_coil_block",4)
        self.assertEqual((world.bag["gtceu:cupronickel_coil_block"],world.bag["gtceu:tin_alloy_ingot"]),(4,1))
        self.assertEqual(sum(world.liquid.values()),0)
        again=self.open(world)  # The pair is known after a restart.
        self.assertIn("feeder",again.factory.stations["gtceu:assembler"])

    def dry(self,world):
        """A finished plant without water or steam."""
        route=self.build(world)
        for fire in world.fires.values(): fire.water=fire.steam=fire.fuel=fire.burn=fire.temp=0
        world.tank=world.energy=0
        for place in (world.bag,*world.chests.values(),route.data.get("stored",{})):
            for item in ("minecraft:water_bucket","minecraft:bucket","gtceu:iron_plate"): place.pop(item,None)
        return route

    def test_boiler_water_comes_from_buckets_in_the_chests(self):
        world=Powered(self.clock,KIT)
        route=self.dry(world)
        world.bag["minecraft:water_bucket"]=n=4
        route.store({"minecraft:water_bucket":n})
        self.assertFalse(world.bag["minecraft:water_bucket"])
        before=world.sent["craft"]
        route.factory.ensure("gtceu:steel_plate",world.bag["gtceu:steel_plate"]+8)
        self.assertEqual(world.bag["minecraft:water_bucket"]+world.bag["minecraft:bucket"],n)
        self.assertEqual(world.sent["craft"],before)

    def test_new_buckets_never_wait_for_the_bender(self):
        world=Powered(self.clock,KIT)
        bend=parse("g:bender/bucket <g:bender 0x0> 3 g:iron_plate => 1 m:bucket t100 eu4")  # As in the pack.
        world.recipes[bend["id"]]=bend
        route=self.dry(world)
        world.bag.update({"minecraft:iron_ingot":64,"gtceu:iron_hammer":1})
        route.factory.ensure("gtceu:steel_plate",world.bag["gtceu:steel_plate"]+8)
        self.assertGreaterEqual(world.bag["minecraft:water_bucket"]+world.bag["minecraft:bucket"],4)
        self.assertIn("gtceu:bender",route.factory.stations)

    def test_the_bender_gets_its_metal_in_one_trip(self):
        world=Powered(self.clock,KIT)
        route=self.build(world)
        world.bag["gtceu:steel_ingot"]=60
        route.store({"gtceu:steel_ingot":60})
        trips=[]
        fetch=route.fetch
        def count(key,need):
            before=world.bag[key]
            fetch(key,need)
            if key=="gtceu:steel_ingot" and world.bag[key]>before: trips.append(world.bag[key]-before)
        route.fetch=count
        have=world.bag["gtceu:steel_plate"]
        route.factory.ensure("gtceu:steel_plate",have+45)
        self.assertEqual((trips,world.bag["gtceu:steel_plate"]),([45],have+45))

    def test_a_leftover_in_the_output_does_not_block_a_machine(self):
        world=Powered(self.clock,KIT)
        route=self.build(world)
        bender=next(p for p,b in world.blocks.items() if b=="gtceu:lv_bender")
        world.stock[bender][1]["gtceu:rubber_ingot"]=2
        route.factory.ensure("gtceu:steel_plate",8)
        self.assertEqual((world.bag["gtceu:steel_plate"],world.bag["gtceu:rubber_ingot"]),(8,2))

    def test_only_whole_ingots_are_melted(self):
        recipes=powered()
        source={r["id"]:r for r in recipes}
        coil=source["gtceu:assembler/coil_cupronickel"]
        self.assertEqual(planner.melted(coil,source)["melt"],dict(item="gtceu:tin_alloy_ingot",fluid="gtceu:tin_alloy",count=1,eu=30,ticks=87))
        coil["in"][-1]["count"]=100
        self.assertIsNone(planner.melted(coil,source))

    def test_a_machine_and_its_cables_are_planned_together(self):
        world=Powered(self.clock,KIT)
        route=self.build(world)
        plans=[]
        route.factory.unpack,route.factory.batch=lambda: None,lambda goals: plans.append(dict(goals))
        cables,machine=lines.slot(8,"gtceu:lv_bender")
        for c in cables[-2:]:  # The first row is full in the end.
            route.plant.data["placed"].pop(f"cable {c['at'][0]}")
            del world.blocks[tuple(route.plant.spot(c["at"]))]
        del world.blocks[tuple(route.plant.spot(machine["at"]))]
        rows=[(f"cable {c['at'][0]}",c) for c in cables]+[("another bender",machine)]
        route.plant.stockpile(rows)
        new=[n for n,_ in rows[:-1] if n not in route.plant.data["placed"]]
        self.assertTrue(new)
        self.assertEqual(plans,[{lines.CABLE:len(new),"gtceu:lv_bender":1}])

    def test_machines_leave_room_for_the_storage_network(self):
        spots=[lines.slot(lines.place_for(n),"x")[1]["at"] for n in range(lines.SLOTS+4)]
        network=[lines.slot(lines.SLOTS+i,"x")[1]["at"] for i in range(3)]
        self.assertFalse(set(spots)&set(network))
        self.assertEqual(len(set(spots)),len(spots))
        self.assertLess(lines.place_for(len(lines.MACHINES)+len(lines.LATER)),2*lines.SLOTS)

    def test_base_from_lawn_to_powered_bender(self):
        world=Powered(self.clock,KIT)
        route=self.build(world)
        bridge={(x,z) for x,_,z in world.floor if x<8}
        self.assertEqual((len(world.floor)-len(bridge),route.data["bridge"]["side"]),(256,"west"))
        lane=min(z for _,z in bridge)
        self.assertEqual(bridge,{(x,z) for x in range(3,8) for z in (lane,lane+1)})  # Over the river and not a block further.
        lamps=[p for p,b in world.blocks.items() if b==lines.TORCH]
        self.assertEqual(len(lamps),5)
        for x,_,z in (c for c in world.floor if c[0]>=8): self.assertLess(min(abs(x-p[0])+abs(z-p[2]) for p in lamps),14)
        self.assertEqual({world.fronts[p] for p in world.fires},{"west","north","south"})
        steel=lambda: route.owned()["gtceu:steel_ingot"]
        before=steel()
        route.factory.ensure("gtceu:steel_plate",8)
        self.assertEqual(world.bag["gtceu:steel_plate"],8)
        self.assertEqual(before-steel(),8)  # Half of what a hammer takes.
        # Two plates are quicker by hand than waiting for steam.
        fuel=world.bag["minecraft:coal"]  # A fire that still burns may use up what it holds.
        route.factory.ensure("gtceu:steel_plate",10)
        self.assertEqual(before-steel(),12)
        self.assertEqual(world.bag["minecraft:coal"],fuel)
        for _ in range(400):  # Nobody comes back for hours. The water has to outlast the heat.
            self.clock.now+=60
            world.tick()
        self.assertTrue(all(f.water and not f.temp for f in world.fires.values()))

    def test_no_bridge_without_a_river(self):
        world=Powered(self.clock,KIT)
        world.river=set()
        route=self.build(world)
        self.assertEqual((len(world.floor),route.data["bridge"]["length"]),(256,0))
        again=Powered(self.clock,KIT)
        again.gaps=lambda **a: dict(missing=9,above=0,land=-1)  # The far side is a cliff.
        route=self.open(again)
        route.keep(platform=dict(corner=again.CORNER,size=16,laid=True,done=True))
        route.bridge()
        self.assertTrue(route.data["bridge"]["done"])

    def test_boilers_stay_hot_while_electric_work_waits(self):
        world=Powered(self.clock,{**KIT,"minecraft:coal":300})
        route=self.build(world)
        route.electric=3*lines.STEAM_TANKS
        hot=[]
        for i in range(90):  # An hour and a half of other work with a round between the parts.
            self.clock.now+=60
            world.tick()
            route.rounds()
            if i>20: hot.append(min(f.temp for f in world.fires.values()))
        self.assertGreater(min(hot),400)
        self.assertGreater(route.owned()["minecraft:coal"],150)
        route.electric=0  # They stay hot without electric work too (user rule), until coal gets short.
        for _ in range(30):
            self.clock.now+=60
            world.tick()
            route.rounds()
        self.assertGreater(min(f.temp for f in world.fires.values()),400)
        world.bag["minecraft:coal"]=20
        for _ in range(30):
            self.clock.now+=60
            world.tick()
            route.rounds()
        self.assertEqual(route.owned()["minecraft:coal"],20)

    def test_cold_boilers_start_with_a_few(self):
        """Full tanks take ten minutes. The steam for the first plates is there much sooner."""
        plant=self.build(Powered(self.clock,KIT)).plant
        plate=dict(tickIn=[dict(eu=24)],ticks=76)
        look=lambda steam,heat: (plant.readings.update({i:(steam,2,9000) for i in range(3)}),plant.heat.update({i:heat for i in range(3)}))
        plant.readings.clear(); plant.heat.clear()
        look(0,120)
        self.assertEqual(plant.fits(plate),4)
        look(9000,400)
        self.assertEqual(plant.fits(plate),6)
        look(9000,900)
        self.assertEqual(plant.fits(plate),32)

    def test_every_pause_resumes(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                self.save.unlink(missing_ok=True)
                world=Powered(self.clock,KIT)
                world.random.seed(seed)
                world.pause_chance=.05
                for attempt in range(1000):
                    try:
                        self.build(world).factory.ensure("gtceu:steel_plate",8)
                        break
                    except Halt as e:
                        self.assertEqual(str(e),"Game paused")
                        world.paused=False
                self.assertGreater(attempt,0)
                counts=Counter(world.blocks.values())
                self.assertEqual((counts[TURBINE],counts[HP_BOILER],counts["gtceu:lv_bender"],counts[lines.TORCH]),(1,3,1,5))
                self.assertEqual(world.bag["gtceu:steel_plate"],8)

    def test_wrong_front_is_noticed(self):
        world=Powered(self.clock,KIT)
        route=self.open(world)
        route.platform()
        place=world.place
        def turned(item,x,y,z):
            got=place(item,x,y,z)
            if item==TURBINE: world.fronts[x,y,z]="north"
            return got
        world.place=turned
        with self.assertRaisesRegex(Halt,"faces north instead of east"): route.plant.build_power()

    def test_stone_is_kept_only_for_the_platform(self):
        world=Powered(self.clock,{**KIT,"minecraft:cobblestone":200,"minecraft:andesite":30,"minecraft:wheat_seeds":5,
                                  "gtceu:raw_tin":9,"minecraft:diamond":2})
        route=self.open(world)
        route.quarrying=True
        route.shed()
        self.assertEqual((world.bag["minecraft:cobblestone"],world.bag["minecraft:andesite"],world.bag["minecraft:wheat_seeds"]),(200,30,0))
        route.quarrying=False
        route.shed()
        self.assertLess(world.bag["minecraft:cobblestone"],80)
        self.assertFalse(world.bag["minecraft:andesite"])
        self.assertEqual((world.bag["gtceu:raw_tin"],world.bag["minecraft:diamond"]),(9,2))
        self.assertFalse(world.dropped)
        # Iron mined with a hammer brings stone along. None of it comes home.
        route.factory.outlook["gtceu:raw_goethite"]=64
        route.factory.sources["gtceu:raw_goethite"]=("gtceu:goethite_ore",2)
        world.pos=[0,64,0]
        world.bag["minecraft:cobblestone"]=0
        route.factory.gather("gtceu:raw_goethite",32,())
        self.assertGreater(world.trashed["minecraft:cobblestone"],0)
        self.assertLess(world.bag["minecraft:cobblestone"],80)

    def test_a_machine_placed_just_before_a_stop_is_not_made_twice(self):
        world=Powered(self.clock,KIT)
        route=self.build(world)
        placed=dict(route.plant.data["placed"])
        del placed["boiler 1"]
        route.plant.save(placed=placed,placing="boiler 1")
        world.pos=[0,64,0]
        plans=[]
        route.factory.unpack,route.factory.batch=lambda: None,plans.append
        route.plant.stockpile(lines.power_house().items())
        self.assertEqual(plans,[])

    def test_full_chests_are_cleaned_out(self):
        world=Powered(self.clock,KIT)
        route=self.open(world)
        route.store({"gtceu:steel_ingot":20})
        chest=next(iter(world.chests.values()))
        chest.update({"gtceu:tiny_dark_ash_dust":26*64,"minecraft:sandstone":5})
        world.bag["gtceu:lv_macerator"]=1
        with patch.object(progress,"CHESTS",1): route.store({"gtceu:lv_macerator":1})
        self.assertEqual(+chest,{"gtceu:steel_ingot":20,"gtceu:lv_macerator":1})
        self.assertEqual(world.trashed["gtceu:tiny_dark_ash_dust"],26*64)

    def test_quarry_is_away_from_base_and_platform(self):
        world=Powered(self.clock,KIT)
        self.open(world).platform()
        self.assertTrue(world.quarried)
        for spot in world.quarried:
            self.assertGreater(dist(spot[::2],(0,0)),30)
            self.assertGreater(dist(spot[::2],(16,16)),30)

    def test_hill_is_levelled_with_its_own_dirt(self):
        world=Powered(self.clock,KIT)
        world.hill=600
        self.open(world).platform()
        self.assertEqual((world.hill,len(world.floor)),(0,256))
        self.assertFalse(world.quarried)

    def test_server_without_trash_can(self):
        world=Powered(self.clock,{**KIT,"minecraft:cobblestone":200})
        def trash(item,count): raise ValueError("This server has no trash can")
        world.trash=trash
        self.open(world).shed()
        self.assertTrue(world.dropped["minecraft:cobblestone"])

    def test_ae2_network(self):
        world=Powered(self.clock,{**KIT,"ae2:energy_acceptor":1,"ae2:controller":1,"ae2:drive":1,"ae2:item_storage_cell_1k":1})
        route=self.build(world,"ae2")
        route.plant.network()
        self.assertIn("network",route.plant.data)
        drive=next(p for p,b in world.blocks.items() if b=="ae2:drive")
        self.assertEqual(world.stock[drive][0]["ae2:item_storage_cell_1k"],1)

    def test_steam_route_stays_on_the_lawn(self):
        world=Powered(self.clock,KIT)
        route=self.open(world)
        names=[s[0] for s in route.route()]
        self.assertGreater(names.index("platform"),names.index("gtceu:lp_steam_macerator"))
        self.assertEqual(names[names.index("platform"):][:len(POWER_STAGES)],list(POWER_STAGES))
        self.assertEqual(names.count("gtceu:lv_macerator"),1)
        route.driver.features-={"plant"}  # An older bridge keeps the old route.
        self.assertNotIn("platform",[s[0] for s in route.route()])


def recipe(id,uses,makes,ticks,eu,fluids=()):
    def rows(parts): return [{"fluids" if k in fluids else "items":[k],"count":n} for k,n in parts.items()]
    return {"id":id,"type":id.split("/")[0],"in":rows(uses),"out":rows(makes),"ticks":ticks,"tickIn":[dict(eu=eu)],"tickOut":[]}


class TestLines(TestCase):
    ROWS=[recipe("gtceu:vat/last",{"g:mid":2,"g:acid":1000},{"g:end":1,"g:acid_back":500},1200,480,("g:acid","g:acid_back")),
          recipe("gtceu:mill/first",{"g:ore":3},{"g:mid":1,"g:slag":1},600,7)]

    def test_rates_machines_and_power(self):
        with patch.dict(lines.LINES,{"demo":dict(product="g:end",steps=["gtceu:vat/last","gtceu:mill/first"])}):
            plan=lines.design(Graph(dict(recipes=self.ROWS)),"demo",4)
        first,last=plan["steps"]
        self.assertEqual((first["recipe"],first["count"],first["tier"],first["direct"]),("gtceu:mill/first",4,"lv",True))
        self.assertEqual((last["count"],last["tier"]),(4,"hv"))
        self.assertEqual(plan["inputs"],{"g:acid":4000,"g:ore":24})
        self.assertEqual(plan["left"],{"g:acid_back":2000,"g:slag":8})
        self.assertEqual(plan["power"],4*480+8*7/2)
        reasons=" ".join(lines.obstacles(plan,32,22.5))
        for word in ("480 EU/t machines","on average","no supply yet for"): self.assertIn(word,reasons)

    def test_missing_recipe_is_named(self):
        with self.assertRaisesRegex(Blocked,"no recipe gtceu:vacuum_freezer"): lines.design(Graph(dict(recipes=[])),"titanium")
        with self.assertRaises(ValueError): lines.design(Graph(dict(recipes=[])),"unknown")

    def test_tiers(self): self.assertEqual([lines.TIERS[lines.tier(e)] for e in (8,30,32,33,480,7680)],["ulv","lv","lv","mv","hv","iv"])
