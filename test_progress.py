"""Simulate the whole route to steel. Recipes come from the live 1.14.5 pack, machine rules from GTCEu 7.5.1."""
from collections import Counter
import json
from math import dist, floor
from pathlib import Path
import random
import re
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import progress
import foundry
import grove
import bank
import oven
import runner
import smelting
from planner import BENCH, CRAFT, FURNACE, HAMMER, HOMEGROWN, SMELT, TOOLS, Factory, Graph, choose, requirements
from progress import BOILER, BRICKS, COMPRESSOR, FULL, PBF, STEEL, Progress, structure
from quests import Book
from runner import Astray, Blocked, Driver, Halt
from test_production import Clock

LIVE='''
m:oak_planks <C 0x0> 1 m:oak_log => 4 m:oak_planks
m:stick <C 1x2> 2 m:oak_planks => 4 m:stick
m:crafting_table <C 2x2> 4 m:oak_planks => 1 m:crafting_table
m:wooden_pickaxe <C 3x3> 3 m:oak_planks, 2 m:stick => 1 m:wooden_pickaxe
m:stone_pickaxe <C 3x3> 3 m:cobblestone, 2 m:stick => 1 m:stone_pickaxe
m:iron_pickaxe <C 3x3> 3 m:iron_ingot, 2 m:stick => 1 m:iron_pickaxe
m:furnace <C 3x3> 8 m:cobblestone => 1 m:furnace
m:ladder <C 3x3> 7 m:stick => 3 m:ladder
m:chest <C 3x3> 8 m:oak_planks => 1 m:chest
m:stone <S 0x0> 1 m:cobblestone => 1 m:stone
a:charcoal_from_charcoal_blocks <C 0x0> 1 a:charcoal_block => 1 m:charcoal
m:brick <S 0x0> 1 m:clay_ball => 1 m:brick
m:bricks <C 2x2> 4 m:brick => 1 m:bricks
m:clay <C 2x2> 4 m:clay_ball => 1 m:clay
m:piston <C 3x3> 3 m:oak_planks, 4 m:cobblestone, 1 m:iron_ingot, 1 m:redstone => 1 m:piston
g:smelting/smelt_raw_goethite_ore_to_ingot <S 0x0> 1 g:raw_goethite => 1 m:iron_ingot
g:smelting/smelt_raw_magnetite_ore_to_ingot <S 0x0> 1 g:raw_magnetite => 1 m:iron_ingot
m:copper_ingot_from_smelting_raw_copper <S 0x0> 1 m:raw_copper => 1 m:copper_ingot
g:smelting/smelt_raw_cassiterite_ore_to_ingot <S 0x0> 1 g:raw_cassiterite => 2 g:tin_ingot
g:smelting/smelt_raw_tin_ore_to_ingot <S 0x0> 1 g:raw_tin => 1 g:tin_ingot
g:smelting/smelt_dust_copper_to_ingot <S 0x0> 1 g:copper_dust => 1 m:copper_ingot
g:smelting/smelt_dust_tin_to_ingot <S 0x0> 1 g:tin_dust => 1 g:tin_ingot
g:smelting/smelt_dust_bronze_to_ingot <S 0x0> 1 g:bronze_dust => 1 g:bronze_ingot
g:smelting/smelt_raw_coal_ore_to_ingot <S 0x0> 1 g:raw_coal => 2 m:coal
g:smelting/smelt_raw_redstone_ore_to_ingot <S 0x0> 1 g:raw_redstone => 5 m:redstone
g:smelting/fireclay_brick <S 0x0> 1 g:compressed_fireclay => 1 g:firebrick
g:shaped/mortar_iron <C 3x3> 2 m:iron_ingot, 5 m:stone => 1 g:iron_mortar
g:shaped/hammer_iron <C 3x3> 6 m:iron_ingot, 1 m:stick => 1 g:iron_hammer
g:shaped/mining_hammer_iron <C 3x3> 6 g:iron_plate, 1 g:iron_file, 1 m:stick, 1 g:iron_hammer => 1 g:iron_mining_hammer
g:shaped/spade_iron <C 3x3> 3 g:iron_plate, 1 g:iron_file, 2 m:stick, 1 g:iron_hammer => 1 g:iron_spade
m:iron_shovel <C 1x3> 1 m:iron_ingot, 2 m:stick => 1 m:iron_shovel
g:shaped/axe_iron <C 3x3> 2 g:iron_plate, 1 m:iron_ingot, 1 g:iron_hammer, 1 g:iron_file, 2 m:stick => 1 g:iron_axe
g:shaped/file_iron <C 1x3> 2 g:iron_plate, 1 m:stick => 1 g:iron_file
g:shaped/wrench_iron <C 3x3> 4 g:iron_plate, 1 g:iron_hammer => 1 g:iron_wrench
g:shaped/saw_iron <C 3x2> 2 g:iron_plate, 2 m:stick, 1 g:iron_file, 1 g:iron_hammer => 1 g:iron_saw
g:shaped/screwdriver_iron <C 3x3> 1 g:iron_file, 2 g:iron_rod, 1 g:iron_hammer, 1 m:stick => 1 g:iron_screwdriver
g:shaped/plate_iron <C 1x3> 1 g:iron_hammer, 2 m:iron_ingot => 1 g:iron_plate
g:shaped/stick_iron <C 2x2> 1 g:iron_file, 1 m:iron_ingot => 1 g:iron_rod
g:shaped/bolt_saw_iron <C 2x2> 1 g:iron_saw, 1 g:iron_rod => 2 g:iron_bolt
g:shaped/screw_iron <C 2x2> 1 g:iron_file, 2 g:iron_bolt => 1 g:iron_screw
g:shaped/iron_bucket <C 3x2> 3 g:iron_plate, 1 g:iron_hammer => 1 m:bucket
g:shaped/mortar_grind_copper <C 1x2> 1 m:copper_ingot, 1 g:iron_mortar => 1 g:copper_dust
g:shaped/mortar_grind_tin <C 1x2> 1 g:tin_ingot, 1 g:iron_mortar => 1 g:tin_dust
g:shaped/mortar_grind_bronze <C 1x2> 1 g:bronze_ingot, 1 g:iron_mortar => 1 g:bronze_dust
g:shapeless/dust_bronze <C 0x0> 3 g:copper_dust, 1 g:tin_dust => 3 g:bronze_dust
g:shaped/plate_bronze <C 1x3> 1 g:iron_hammer, 2 g:bronze_ingot => 1 g:bronze_plate
g:shaped/small_bronze_pipe <C 3x1> 1 g:iron_wrench, 1 g:bronze_plate, 1 g:iron_hammer => 1 g:bronze_small_fluid_pipe
g:shaped/bronze_hull <C 3x3> 8 g:bronze_plate, 1 g:iron_hammer => 1 g:bronze_machine_casing
g:shaped/steam_boiler_coal_bronze <C 3x3> 5 g:bronze_plate, 1 g:iron_wrench, 2 m:bricks, 1 m:furnace => 1 g:lp_steam_solid_boiler
g:shaped/steam_compressor_bronze <C 3x3> 6 g:bronze_small_fluid_pipe, 2 m:piston, 1 g:bronze_machine_casing => 1 g:lp_steam_compressor
g:shapeless/brick_block_to_dust <C 0x0> 1 g:iron_mortar, 1 m:bricks => 1 g:brick_dust
g:shapeless/clay_block_to_dust <C 0x0> 1 g:iron_mortar, 1 m:clay => 1 g:clay_dust
g:shapeless/fireclay_dust <C 0x0> 1 g:brick_dust, 1 g:clay_dust => 2 g:fireclay_dust
g:shaped/casing_primitive_bricks <C 2x2> 4 g:firebrick => 1 g:firebricks
g:shaped/bronze_primitive_blast_furnace <C 3x3> 1 g:iron_hammer, 3 g:iron_rod, 2 g:iron_screw, 1 g:iron_plate, 1 g:firebricks, 1 g:iron_screwdriver => 1 g:primitive_blast_furnace
g:compressor/compressed_fireclay <g:compressor 0x0> 1 g:fireclay_dust => 1 g:compressed_fireclay t80 eu4
g:compressor/bricks <g:compressor 0x0> 4 m:brick => 1 m:bricks t300 eu2
g:compressor/clay <g:compressor 0x0> 4 m:clay_ball => 1 m:clay t300 eu2
g:extractor/extract_primitive_bricks <g:extractor 0x0> 1 g:firebricks => 4 g:firebrick t300 eu2
g:primitive_blast_furnace/steel_from_coal_gem <g:primitive_blast_furnace 0x0> 1 m:iron_ingot, 2 m:coal => 1 g:steel_ingot, 2 g:tiny_dark_ash_dust t1800 eu0
g:primitive_blast_furnace/steel_from_charcoal_gem <g:primitive_blast_furnace 0x0> 1 m:iron_ingot, 2 m:charcoal => 1 g:steel_ingot, 2 g:tiny_ash_dust t1800 eu0
'''


def full(name): return name.replace("m:","minecraft:",1) if name.startswith("m:") else name.replace("g:","gtceu:",1)


def parse(line):
    key,kind,w,h,parts,made,ticks,eu=re.fullmatch(
        r"(\S+) <(\S+) (\d)x(\d)> (.*) => (.*?)(?: t(\d+) eu(\d+))?",line).groups()
    kind={"C":CRAFT,"S":SMELT}.get(kind,full(kind))
    row=dict(id=full(key),type=kind,width=int(w),height=int(h),out=[dict(items=[full(i)],count=int(n))
             for n,i in (p.split() for p in made.split(", "))],tickIn=[dict(eu=int(eu))] if eu and int(eu) else [])
    row["in"]=[]
    for n,i in (p.split() for p in parts.split(", ")):
        if kind==CRAFT: row["in"]+=[dict(items=[full(i)],count=1) for _ in range(int(n))]
        else: row["in"].append(dict(items=[full(i)],count=int(n)))
    if kind!=CRAFT: row["ticks"]=int(ticks or 200)
    return row


RECIPES=[parse(line) for line in LIVE.strip().splitlines()]


JUNK=["minecraft:dirt","minecraft:granite","minecraft:diorite","minecraft:andesite","minecraft:gravel","minecraft:sand",
      "minecraft:flint","gtceu:marble_cobblestone","gtceu:stone_dust","gtceu:granite_dust","gtceu:raw_pyrite",
      "gtceu:raw_nickel","minecraft:oak_sapling","minecraft:apple","minecraft:tuff"]


# Id, items to show, reward. The root is FTB's bench quest and gates the rest, as in the pack.
QUESTS=[("root",{BENCH:1,"minecraft:oak_log":6},{}),("iron",{"gtceu:raw_goethite":1},{"gtceu:raw_magnetite":32}),
        ("bronze",{"gtceu:bronze_ingot":1},{"minecraft:clay_ball":32})]
NEW=("claim","loadout","longmine","discard")
FULL_SET=(*NEW,"shaft","axe","tunnel","patient")
FULL_SET=(*FULL_SET,"crafts")
PICK="minecraft:iron_pickaxe"


LOG="gtceu:rubber_log"


class Machine:
    """One input and one output list, ticked at 20 per second."""
    def __init__(self): self.input,self.output,self.fuel,self.steam,self.left,self.lit,self.job=Counter(),Counter(),Counter(),0,0,0,None


class Boiler:
    def __init__(self): self.water=self.temp=self.fuel=self.burn=self.dry=self.ticks=self.cool=0


class World:
    """A flat world with a base at the origin, clay and tin only found by scouting."""
    GROUND=63
    BURN={"minecraft:coal":1600,"minecraft:charcoal":1600,"minecraft:oak_planks":300}

    def __init__(self,clock,bag,coal=True,updated=True,name="Auto Player Test",jitter=0,features=()):
        self.clock,self.bag,self.updated,self.name=clock,Counter(bag),updated,name
        self.pos,self.jitter,self.random=[0,64,0],jitter,random.Random(4)
        self.blocks,self.recipes={},{r["id"]:r for r in RECIPES}
        self.by_type={}
        for r in RECIPES: self.by_type.setdefault(r["type"],[]).append(r)
        self.furnaces={}
        self.press,self.blast=Machine(),Machine()
        self.depth={"gtceu:goethite_ore":24,"gtceu:granite_copper_ore":30}
        self.ladders,self.arrived,self.dug,self.broken=[],None,[],0
        self.close_bank=False
        self.stranded=0  # Times the only pickaxe broke away from the base.
        self.worn=0  # Uses of the iron pickaxe in hand.
        self.places={"minecraft:clay":[-120,56,100],"gtceu:cassiterite_ore":[150,56,0]}
        self.pace=(5,1.5)  # Seconds for a journey and for each block mined.
        self.boiler,self.last=Boiler(),clock.now
        self.receipt,self.events,self.sent,self.wear=dict(),[],Counter(),Counter()
        self.facing=None
        self.paused=False
        self.pause_chance=self.peak=0
        self.chests={}
        self.features,self.quests,self.trips=list(features),{q[0]:q for q in QUESTS},[]
        self.finished=[]
        near=lambda x,z,reach: lambda p: dist(p[::2],(x,z))<=reach
        self.sources={"minecraft:oak_log":("minecraft:oak_log",0,1,near(0,0,110)),
            "gtceu:goethite_ore":("gtceu:raw_goethite",2,1,near(20,0,110)),
            "gtceu:granite_copper_ore":("minecraft:raw_copper",2,1,near(0,0,300)),
            "gtceu:cassiterite_ore":("gtceu:raw_cassiterite",3,1,near(150,0,96)),
            "gtceu:tuff_redstone_ore":("gtceu:raw_redstone",3,1,near(0,0,300)),
            "minecraft:clay":("minecraft:clay_ball",0,4,near(-120,100,90))}
        if coal: self.sources["gtceu:andesite_coal_ore"]=("gtceu:raw_coal",1,1,near(0,0,300))

    # Simulation

    def tick(self):
        n=int((self.clock.now-self.last)*20)
        self.last+=n/20
        if self.paused: return
        for _ in range(n):
            self.heat()
            for f in self.furnaces.values():
                self.work(f,SMELT,1,lambda r,f=f: self.burning(f))
                f.lit=max(0,f.lit-1)
            self.work(self.press,"gtceu:compressor",2,self.pressure)
            self.work(self.blast,PBF,1,lambda r: bool(self.facing))

    def heat(self):
        b=self.boiler
        b.ticks+=1
        if not b.burn and b.fuel: b.fuel,b.burn=b.fuel-1,1600
        if b.burn:
            b.burn-=1
            b.cool=45
            if b.temp<500 and b.ticks%24==0: b.temp+=1
        elif b.cool: b.cool-=1
        elif b.temp: b.temp,b.cool=b.temp-1,45
        if b.ticks%10: return
        if b.temp<100:
            b.dry=False
            return
        wet=b.water>0
        b.water-=wet
        if b.dry and wet: raise AssertionError("Boiler exploded")
        b.dry=not wet
        if wet and COMPRESSOR in self.blocks.values(): self.press.steam=min(16000,self.press.steam+int(120*b.temp/500/2))

    def burning(self,f):
        if not f.lit and f.fuel:
            item=next(iter(+f.fuel))
            f.fuel=f.fuel-Counter([item])
            f.lit=self.BURN[item]
        return bool(f.lit)

    @property
    def chest(self): return sum(self.chests.values(),Counter())

    @property
    def furnace(self): return next(iter(self.furnaces.values()))

    def pressure(self,recipe):
        cost=recipe["tickIn"][0]["eu"]
        if self.press.steam<cost: return False
        self.press.steam-=cost
        return True

    def work(self,m,kind,slow,power):
        if not m.job and not any(m.input.values()): return
        if kind==SMELT and m.job and requirements(m.job,m.input)-m.input: m.job=None
        if not m.job:
            m.job=next((r for r in self.by_type.get(kind,[]) if not requirements(r,m.input)-m.input),None)
            if not m.job: return
            m.left=m.job["ticks"]*slow
            if kind!=SMELT: m.input-=requirements(m.job,m.input)  # GT machines consume at the start.
        if not power(m.job): return
        m.left-=1
        if m.left<=0:
            if kind==SMELT: m.input-=requirements(m.job,m.input)
            for o in m.job["out"]: m.output[o["items"][0]]+=o["count"]
            m.job=None

    def stacks(self):
        for k,n in (+self.bag).items():
            size=1 if k.endswith((*TOOLS,"_pickaxe","_bucket")) else 64
            while n>0:
                yield k,min(n,size)
                n-=size

    def slots(self):
        return sum(-(-n//(1 if k.endswith((*TOOLS,"_pickaxe","_bucket")) else 64)) for k,n in self.bag.items() if n>0)

    def check(self):
        slots=self.slots()
        self.peak=max(self.peak,slots)
        assert slots<=36,f"Bag overflowed {self.bag}"

    # Bridge

    def state(self):
        self.tick()
        self.notice()
        s=dict(status="hold" if self.paused else "ready",reason="Game paused" if self.paused else "",session="a",
            mode="survival",time=self.clock.now*1000,busy=False,events=self.events[:40],pos=list(self.pos),
            baritone=dict(active=False,state="Idle"),result=dict(self.receipt),
            nearby=[dict(block=b,pos=list(p)) for p,b in self.blocks.items()
                    if b!=BRICKS and dist(p,self.pos)<5.3],
            items=[dict(slot=i,item=k,count=n,**({"left":250-self.worn} if k==PICK and "patient" in self.features else {}))
                   for i,(k,n) in enumerate(self.stacks())])
        if self.updated: s["world"]=self.name
        if self.features: s["features"]=self.features
        return s

    def submit(self,action,session="",**a):
        self.tick()
        self.sent[action]+=1
        if action=="stop": return
        if self.random.random()<self.pause_chance: self.paused=True
        if action in ("walk","return","scout","mine","shaft","tunnel"):
            self.clock.now+=(self.pace[0]+a["count"]*self.pace[1] if action=="mine" else
                             1+dist(self.pos[::2],(a["x"],a["z"]))/4.3)
            if action=="mine": self.mine(**a)
            elif action=="shaft": self.shaft(**a)
            elif action=="tunnel":
                self.dug.append((a["x"],a["y"],a["z"]))
                self.clock.now+=dist(self.pos,self.dug[-1])
                self.wear_pick(40)
                self.pos=list(self.dug[-1])
            else:
                assert dist(self.pos[::2],(a["x"],a["z"]))<=256,"Target too far"
                if tuple(a.get(k) for k in "xyz") in self.ladders: self.arrived=next(b for b,y in self.depth.items() if abs(y-a["y"])<=16)
                self.pos=[a["x"],a.get("y",64),a["z"]]
            self.events.insert(0,dict(time=self.clock.now,text={"mine":"Mining ","scout":"Walking ","shaft":"Digging ","tunnel":"Digging "}.get(action,"Walking ")+str(self.sent)))
            return
        try: self.receipt=dict(action=action,ok=True,time=self.clock.now,data=getattr(self,action)(**a))
        except ValueError as e: self.receipt=dict(action=action,ok=False,time=self.clock.now,error=str(e))

    def mine(self,block,count):
        if block=="minecraft:stone": gain,tier,per,ok="minecraft:cobblestone",1,1,True
        else:
            gain,tier,per,near=self.sources[block]
            ok=near(self.pos)
        assert ok,"Asked Baritone for a block that is not loaded: "+block
        if tier>1: assert any(self.bag["minecraft:"+p+"_pickaxe"] for p in ("stone","iron")[tier-2:]) or "single" in self.features and self.bag["gtceu:iron_mining_hammer"],"Wrong pick"
        if self.features:  # The bridge stops while two slots are still free.
            assert count<=64
            count=min(count,max(0,34-self.slots())*64//per)
        self.trips.append((block,count))
        if block!="minecraft:clay" and block!="minecraft:oak_log": self.wear_pick(count)
        self.bag[gain]+=count*per
        if "shaft" in self.features and block in self.depth:
            self.pos[1]=self.depth[block]
            self.clock.now+=0 if self.arrived==block else 60  # Baritone's own staircase down and up.
        if self.features and self.bag["gtceu:iron_mining_hammer"] and block.endswith("_ore"): self.bag["minecraft:cobblestone"]+=2*count
        for junk in self.random.sample(JUNK,3):
            if self.bag[junk] or not self.features or self.slots()<35: self.bag[junk]+=self.random.randint(1,9)
        self.check()
        self.pos=[self.pos[0]+12,self.pos[1],self.pos[2]+9]
        self.arrived=None

    def wear_pick(self,uses):
        if "patient" not in self.features or not self.bag[PICK]: return
        self.worn+=uses
        if self.worn>=250:
            self.worn,self.bag[PICK]=0,self.bag[PICK]-1
            self.broken+=1
            self.stranded+=not self.bag[PICK]

    def survey(self):
        data=dict(ores={k:i for i,(k,v) in enumerate(self.sources.items()) if v[3](self.pos)},
                  tiers={k:v[1] for k,v in self.sources.items()})
        if self.close_bank and not any(p[2]==-3 for p in self.blocks):  # As in the live world, 3 blocks from the base.
            return dict(data,water=[30,64,-20],site=dict(stand=[0,64,-1],back=[0,64,0],facing="north"))
        z=next(z for z in (8,-8,16,-16,24) if not any(8<p[0]<13 and abs(p[2]-z)<2 for p in self.blocks))
        if {"shaft","tunnel"}&set(self.features):
            data["spots"]={k:[56,y,24] for k,y in self.depth.items()}|{k:p for k,p in self.places.items() if k in data["ores"]}
        if "tunnel" in self.features: data["amounts"]=dict.fromkeys(data["ores"],200)
        if self.updated: data.update(water=[30,64,-20],site=dict(stand=[8,64,z],back=[7,64,z],facing="east"))
        return data

    def probe(self,x,y,z): return dict(top=[x+1,64,z],bottom=[x+1,y,z])

    def shaft(self,x,y,z):
        assert self.pos==[x,64,z],"Not on the column"
        assert self.bag["minecraft:ladder"]>=64-y,"Not enough ladders"
        self.bag["minecraft:ladder"]-=64-y
        self.clock.now+=2*(64-y)
        self.pos=[x,y,z]
        self.ladders.append((x,y,z))

    def bucket(self):
        if dist(self.pos,(30,64,-20))>2: raise ValueError("No visible water source within reach")
        if not self.bag["minecraft:bucket"]: raise ValueError("Missing bucket")
        self.bag["minecraft:bucket"]-=1
        self.bag[FULL]+=1
        return dict(filled=FULL)

    def discard(self,item,count):
        assert item in progress.RUBBLE
        n=min(count,self.bag[item])
        self.bag[item]-=n
        return dict(discarded=n)

    def notice(self):
        """FTB watches the bag, but only for quests whose prerequisites are done."""
        for key,needs,pays in self.quests.values():
            if key!="root" and "root" in self.quests and "root" not in self.finished: break
            if key not in self.finished and all(self.bag[i]>=n for i,n in needs.items()): self.finished.append(key)

    def loadout(self): return dict(pickaxe="iron")

    def claim(self):
        gained=Counter()
        self.notice()
        for key in self.finished: gained.update(self.quests.pop(key)[2])
        self.finished=[]
        self.bag.update(gained)
        self.check()
        return dict(gained=gained,waiting=0,completed=0,open=list(self.quests)[:1])

    def equip(self,item): return dict(equipped=item)

    def craft(self,recipe,count=1):
        out,done=self.craft_one(recipe),1
        while done<count:
            try: self.craft_one(recipe)
            except ValueError: break
            done+=1
        return dict(out or {},times=done)

    def craft_one(self,recipe):
        r=self.recipes[recipe]
        need=requirements(r,self.bag)
        if need-self.bag: raise ValueError("Missing ingredients for "+recipe)
        if max(r["width"],r["height"])>2 and not any(b==BENCH and dist(p,self.pos)<5 for p,b in self.blocks.items()):
            raise ValueError("Need a reachable crafting table")
        for item in list(need):
            if item.endswith(TOOLS):
                self.wear[item]+=1
                if self.wear[item]%128: del need[item]
        self.bag-=need
        out=r["out"][0]
        full=Counter(self.bag)
        self.bag[out["items"][0]]+=out["count"]
        over,self.bag=self.slots()>36,full
        if over:
            self.bag+=need
            raise ValueError("Bag is full")
        self.bag[out["items"][0]]+=out["count"]
        return dict(crafted=out["items"][0])

    def build(self,item):
        for pos in ((1,64,0),(0,64,1),(-1,64,0),(0,64,-1),(1,64,1),(-1,64,-1)):
            at=(self.pos[0]+pos[0],64,self.pos[2]+pos[2])
            if at not in self.blocks: return self.put(item,at)
        raise ValueError("No clear supported site within reach")

    def place(self,item,x,y,z):
        """The bridge's own rule. The top face below must be in reach and in sight, and the spot free."""
        pos=(x,y,z)
        feet=[p+self.random.uniform(-self.jitter,self.jitter) if i!=1 else p for i,p in enumerate(self.pos)]
        eye=(feet[0]+.5,feet[1]+1.62,feet[2]+.5)
        below=(x,y-1,z)
        if pos in self.blocks or y>64 and below not in self.blocks: raise ValueError("Occupied or unsupported")
        if dist(eye,[c+.5 for c in below])>=4.5: raise ValueError("Out of reach")
        if all(feet[i]+.2<c+1 and feet[i]+.8>c for i,c in ((0,x),(2,z))) and y<feet[1]+1.8: raise ValueError("Standing in the way")
        target=(x+.5,y,z+.5)
        for step in range(400):
            t=step/400
            cell=tuple(floor(e+(g-e)*t) for e,g in zip(eye,target))
            if cell==below: break
            if cell in self.blocks or cell[1]<=self.GROUND: raise ValueError(f"{cell} hides the face")
        if item==PBF: self.front=[c-p for c,p in zip(target,eye)]
        return self.put(item,pos)

    def put(self,item,pos):
        if not self.bag[item]: raise ValueError("Missing "+item)
        self.bag[item]-=1
        self.blocks[pos]=item
        if item=="minecraft:chest": self.chests[pos]=Counter()
        if item==FURNACE: self.furnaces[pos]=Machine()
        if item==PBF or item==BRICKS: self.form()
        return dict(placed=item,pos=list(pos))

    def form(self):
        """The pattern from GTMultiMachines, looking from the front with the controller in the front row."""
        c=next((p for p,b in self.blocks.items() if b==PBF),None)
        if not c: return
        away=(1,0) if abs(self.front[0])>abs(self.front[2]) and self.front[0]>0 else None
        if not away: return
        for depth,layers in enumerate((("XXX","XYX","XXX","XXX"),("XXX","X X","X X","X X"),("XXX",)*4)):
            for y,row in enumerate(layers):
                for lat,want in enumerate(row):
                    got=self.blocks.get((c[0]+depth,c[1]-1+y,c[2]+lat-1))
                    if got!={"X":BRICKS,"Y":PBF," ":None}[want]: return
        self.facing="east"

    def port(self,x,y,z):
        block=self.blocks.get((x,y,z))
        if dist((x,y,z),self.pos)>5: raise ValueError("Machine must be visible and within reach")
        return block

    def inspect(self,x,y,z,side):
        block=self.port(x,y,z)
        b,rows,tanks,extra=self.boiler,[],[],{}
        def add(bag,out): rows.extend(dict(slot=len(rows),item=k,count=n,nbt="",extractable=out) for k,n in (+bag).items())
        if block==FURNACE:
            f=self.furnaces[x,y,z]
            if side=="up": add(f.input,True)
            elif side=="down":
                add(f.output,True)
                add(f.fuel,False)
            else: add(f.fuel,True)
        elif block=="minecraft:chest": add(self.chests[x,y,z],True)
        elif block==BOILER:
            add(Counter({"minecraft:coal":b.fuel}),False)
            tanks=[dict(fluid="minecraft:water",amount=b.water)]
            extra=dict(getCurrentTemperature=str(b.temp),getStatus="WORKING" if b.burn else "IDLE")
        elif block==COMPRESSOR:
            add(self.press.input,False)
            add(self.press.output,True)
            tanks=[dict(fluid="gtceu:steam",amount=self.press.steam)]
            extra=dict(getStatus="WORKING" if self.press.job else "IDLE")
        elif block==PBF:
            add(self.blast.input if side=="up" else self.blast.output,True)
            extra=dict(isFormed=str(bool(self.facing)).lower(),slots=3,getStatus="WORKING" if self.blast.job else "IDLE")
        return dict(block=block,items=rows,tanks=tanks,**extra)

    def slot(self,pos,block,side,action):
        if block==FURNACE:
            f=self.furnaces[pos]
            return dict(up=f.input,down=f.output,north=f.fuel)[side]
        if block=="minecraft:chest": return self.chests[pos]
        machine={COMPRESSOR:self.press,PBF:self.blast}[block]
        return machine.input if action=="insert" or block==PBF and side=="up" else machine.output

    def insert(self,x,y,z,side,item,count):
        block=self.port(x,y,z)
        n=min(count,self.bag[item])
        if not n: raise ValueError("Port refused transfer")
        self.bag[item]-=n
        if block=="minecraft:chest":
            chest=self.chests[x,y,z]
            room=max(0,64*(27-sum(-(-c//64) for c in chest.values()))+-chest[item]%64)
            self.bag[item]+=max(0,n-room)
            n=min(n,room)
            if not n: raise ValueError("Port refused transfer")
            chest[item]+=n
            return dict(moved=n)
        if block==BOILER: self.boiler.fuel+=n
        else:
            slot=self.slot((x,y,z),block,side,"insert")
            if block==FURNACE and +slot and item not in +slot: raise ValueError("Port refused transfer")
            slot[item]+=n
        return dict(moved=n)

    def extract(self,x,y,z,side,item,count):
        slot=self.slot((x,y,z),self.port(x,y,z),side,"extract")
        n=min(count,slot[item])
        if not n: raise ValueError("Port refused transfer")
        slot[item]-=n
        self.bag[item]+=n
        return dict(moved=n)

    def fill(self,x,y,z,side,item):
        assert self.port(x,y,z)==BOILER
        if not self.bag[item] or self.boiler.water>15000: raise ValueError("Fluid transfer refused")
        self.bag[item]-=1
        self.bag["minecraft:bucket"]+=1
        self.boiler.water+=1000
        return dict(container="minecraft:bucket")


START={"minecraft:wooden_pickaxe":1,"minecraft:stone_pickaxe":1,"minecraft:iron_ingot":2,"minecraft:oak_log":1,
       "minecraft:dirt":6,"minecraft:cobblestone":32,"gtceu:raw_goethite":1,"minecraft:stone":1}


class TestRoute(TestCase):
    def setUp(self):
        self.clock=Clock()
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.save=Path(self.folder.name)/"runtime"/"progress.json"
        for p in (patch.object(runner,"time",self.clock),patch.object(progress,"time",self.clock),
                  patch.object(foundry,"time",self.clock),patch.object(grove,"time",self.clock),patch.object(oven,"time",self.clock),patch.object(bank,"time",self.clock),patch.object(smelting,"time",self.clock),patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def open(self,world,limit=4000,steel=4,kilns=0):
        return Progress(Factory(Graph(dict(recipes=RECIPES)),Driver(world,limit),None,Book(None)),self.save,steel,
                        through="steel",kilns=kilns)

    def busy(self,world,**args):
        """A runner with LV sized demand after steel, which overfills the bag unless ore goes into chests."""
        route=self.open(world,kilns=6,**args)
        plain=route.look_ahead
        def more():
            plain()
            for k,n in {"minecraft:iron_ingot":60,"minecraft:copper_ingot":60,"minecraft:redstone":40,"minecraft:coal":64}.items():
                route.factory.outlook[k]+=max(0,n-route.owned()[k])
        route.look_ahead=more
        return route

    def test_other_work_happens_while_machines_run(self):
        minutes,ahead={},{}
        for queue in (False,True):
            self.save.unlink(missing_ok=True)
            world,start=World(self.clock,START,features=NEW),self.clock.now
            world.pace=(25,3)
            route=self.busy(world,steel=16)
            if not queue: route.driver.meanwhile=None
            route.run()
            minutes[queue],ahead[queue]=self.clock.now-start,route.owned()["minecraft:iron_ingot"]
            self.assertFalse(route.data.get("jobs"))
        # Most of the extra work is for later stages, so a small delay now is a fair price for it.
        self.assertLess(minutes[True],minutes[False]*1.1)
        self.assertGreater(ahead[True],ahead[False]+20)

    def test_deep_ore_gets_a_reused_ladder_shaft(self):
        world=World(self.clock,START,features=(*NEW,"shaft","axe"))
        world.pace=(25,3)
        route=self.busy(world,steel=16)
        route.run()
        self.assertEqual(world.bag["gtceu:iron_axe"],1)
        self.assertEqual(len(world.ladders),1)  # Both ores sit in the same place.
        self.assertGreater(sum(a[0]=="gtceu:goethite_ore" for a in world.trips),1)
        self.assertEqual([list(p) for p in world.ladders],[s["bottom"] for s in route.data["shafts"]])

    def test_bank_beside_the_base_is_not_its_furnace(self):
        world=World(self.clock,START,features=NEW)
        world.close_bank=True
        route=self.busy(world)
        look=world.inspect
        def inspect(x,y,z,side):  # From the base, other blocks hide the bank.
            if z==-3 and world.pos==route.factory.home: raise ValueError("Machine must be visible and within reach")
            return look(x,y,z,side)
        world.inspect=inspect
        state=world.state
        def nearest_last(): return dict(s:=state(),nearby=sorted(s["nearby"],key=lambda r: r["pos"][2]))
        world.state=nearest_last
        route.run()
        self.assertEqual(route.data["smeltery"]["positions"][0][2],-3)
        self.assertGreaterEqual(world.bag[STEEL],4)

    def test_spare_pickaxe_and_rich_veins(self):
        world=World(self.clock,START,features=[f for f in FULL_SET if f!="shaft"])
        world.pace=(25,3)
        self.busy(world,steel=16).run()
        self.assertGreater(world.broken,0)
        self.assertEqual(world.stranded,0)
        self.assertGreaterEqual(world.bag[PICK],1)
        self.assertTrue(world.dug)

    def test_broken_mining_tools_are_replaced(self):
        hammer,shovel="gtceu:iron_mining_hammer","minecraft:iron_shovel"
        world=World(self.clock,START,features=FULL_SET)
        self.open(world).run()
        # On a resumed run, after the crafting hammer broke as well.
        for item in (hammer,shovel,"gtceu:iron_hammer"): world.bag[item]=0
        self.open(world).run()
        self.assertTrue(world.bag[hammer] and world.bag[shovel])
        # In the middle of a run, before the next stage starts.
        route=self.open(world,steel=8)
        world.bag[hammer]=0
        route.factory.had_hammer=True
        route.renew("mining tools")
        self.assertFalse(world.bag[hammer])  # That stage makes its own.
        route.renew("steel")
        self.assertTrue(world.bag[hammer])

    def test_hammer_is_remade_from_iron_in_the_bag(self):
        hammer="gtceu:iron_mining_hammer"
        for iron,made in ((17,0),(18,1)):  # Six for the crafting hammer and twelve for the plates.
            world=World(self.clock,{**START,PICK:1,"gtceu:iron_file":1,"minecraft:iron_shovel":1,"gtceu:iron_axe":1,
                                    "minecraft:iron_ingot":iron},features=FULL_SET)
            route=self.open(world)
            route.factory.had_hammer=True
            route.factory.retool()
            self.assertEqual(world.bag[hammer],made)

    def test_bulk_haul_carries_spares_and_leaves_tools(self):
        hammer,file="gtceu:iron_mining_hammer","gtceu:iron_file"
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world,kilns=12)
        route.run()
        world.bag["minecraft:iron_ingot"]=64
        for k in list(world.sources):
            if k!="gtceu:granite_copper_ore": del world.sources[k]
        route.factory.outlook["minecraft:copper_ingot"]=route.factory.outlook["minecraft:raw_copper"]=200
        route.factory.sources["minecraft:raw_copper"]=("gtceu:granite_copper_ore",2)
        world.trips.clear()
        seen=[]
        dig=world.mine
        def mine(block,count):
            seen.append(Counter(world.bag))
            dig(block,count)
            world.pos=[world.pos[0]-12,world.pos[1],world.pos[2]-9]
        world.mine=mine
        route.factory.gather("minecraft:raw_copper",8,())
        self.assertEqual([n for _,n in world.trips][:3],[64,64,64])  # One expedition.
        self.assertGreater(seen[0][hammer],1)
        self.assertGreater(seen[0][PICK],1)
        for tool in (file,"gtceu:iron_hammer","gtceu:iron_wrench","gtceu:iron_saw","minecraft:wooden_pickaxe"):
            self.assertFalse(seen[0][tool],tool)
        self.assertGreaterEqual(world.bag["minecraft:raw_copper"],192)
        # The next recipe gets them back instead of making new ones.
        route.unpack()
        self.assertTrue(world.bag[file] and world.bag["gtceu:iron_wrench"])
        self.assertFalse([i for i,n in route.data["stored"].items() if n and i.endswith(TOOLS)])

    def test_no_haul_strips_the_bag_on_an_errand(self):
        route=self.open(World(self.clock,START,features=FULL_SET))
        self.assertTrue(route.factory.hauls("minecraft:raw_copper"))
        self.assertFalse(route.factory.hauls("minecraft:oak_log"))
        route.factory.errand=True
        self.assertFalse(route.factory.hauls("minecraft:raw_copper"))

    def test_random_pauses_with_hauls_and_two_banks(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                self.save.unlink(missing_ok=True)
                world=World(self.clock,START,features=FULL_SET)
                world.random.seed(seed)
                world.pause_chance=.02
                for attempt in range(3000):
                    try:
                        route=self.busy(world,steel=8)
                        route.smeltery=smelting.Smeltery(route,12)
                        route.factory.parallel_smelts=route.smeltery.process
                        route.driver.reserved=route.smeltery.positions
                        route.run()
                        break
                    except Halt as e:
                        self.assertEqual(str(e),"Game paused")
                        world.paused=False
                self.assertGreaterEqual(world.bag[STEEL],8)
                self.assertTrue(world.bag["gtceu:iron_mining_hammer"])

    def test_wandering_too_far_ends_the_trip_and_not_the_run(self):
        for gain in (0,5):
            world=World(self.clock,START,features=FULL_SET)
            now=dict(session="a",active=False)
            state,submit=world.state,world.submit
            def changed():
                s=state()
                return dict(s,session=now["session"],baritone=dict(active=now["active"],state="Moving" if now["active"] else "Idle"))
            def send(action,session="",**a):
                if action=="mine":
                    now["active"]=True
                    world.bag["minecraft:oak_log"]+=gain
                    world.pos=[190,64,0]
                elif action=="stop": now.update(session="b",active=False)
                else: submit(action,session,**a)
            world.state,world.submit=changed,send
            driver=Driver(world,50)
            if gain: driver.do("mine",block="minecraft:oak_log",count=32)
            else:
                with self.assertRaisesRegex(Blocked,"180 blocks") as caught: driver.do("mine",block="minecraft:oak_log",count=32)
                self.assertNotIsInstance(caught.exception,Halt)
            self.assertEqual(driver.session,"b")
            driver.state()  # Still in control.
            now["session"]="c"  # F8.
            with self.assertRaises(Halt): driver.state()

    def test_notebook_goes_straight_back(self):
        world=World(self.clock,START,features=FULL_SET)
        def find():
            world.pos=[0,64,0]
            route=self.open(world)
            route.factory.home=[0,64,0]
            before=world.sent["scout"]
            route.factory.gather("minecraft:clay_ball",8,())
            return world.sent["scout"]-before,route
        first,_=find()
        second,route=find()  # A fresh process with only the saved file.
        self.assertGreater(first,1)
        self.assertEqual(second,1)
        route.notebook(Blocked("Walk failed"))
        text=self.save.with_name("progress-notebook.md").read_text()
        self.assertIn("minecraft:clay",text)
        self.assertIn("Walk failed",text)
        # Once mined out, it is forgotten on the next visit.
        world.pos=[-120,64,100]
        del world.sources["minecraft:clay"]
        route.factory.look()
        self.assertFalse([s for s in route.data["sites"] if s["block"]=="minecraft:clay"])

    def test_diving_for_clay(self):
        for gains,mined,dives in (([0,0],0,2),([20,0,24,30],74,4)):
            world=World(self.clock,START,features=FULL_SET)
            driver=Driver(world,50)
            state,left,calls,wet=world.state,list(gains),[],[0]
            def seen():  # Up for two snapshots, then down again until the player stands on the shore.
                wet[0]+=wet[0]>0
                if world.pos==[30,64,-20]: wet[0]=0
                s=state()
                return dict(s,status="hold",reason="Low air") if wet[0] and wet[0]%16<8 else s
            def mine(block,count):
                calls.append(block)
                world.bag["minecraft:clay_ball"]+=left.pop(0)
                world.pos,wet[0]=[34,60,-20],1
            world.state,world.mine=seen,mine
            driver.do("mine",block="minecraft:clay",count=64)
            self.assertEqual((world.bag["minecraft:clay_ball"],len(calls)),(mined,dives))

    def test_a_flooded_tunnel_is_left_on_a_pillar(self):
        """The shore was in sight but not in reach, and every other way out ended under water again."""
        world=World(self.clock,START,features=FULL_SET)
        driver=Driver(world,50)
        done,rounds=[],[False,True]
        def walk(pos): raise Blocked("Baritone stopped before reaching the target")
        driver.walk=walk
        driver.tower=lambda y: done.append(("tower",y)) or rounds.pop(0)
        driver.climb_out=lambda x,z: False
        driver.do=lambda action,**a: done.append((action,a)) or dict(water=[30,63,-20])
        driver.breathe()
        self.assertEqual([d for d in done if d[0]!="survey"],[("tower",64),("tower",64),("return",dict(x=30,y=63,z=-20))])

    def test_ore_under_water_is_given_up_after_one_dive(self):
        world=World(self.clock,START,features=FULL_SET)
        driver=Driver(world,50)
        calls=[]
        def command(action,**a):
            calls.append(action)
            raise Halt("Low air")
        driver.command,driver.breathe=command,lambda: world.state()
        driver.dive("mine",block="gtceu:tin_ore",count=64)
        self.assertEqual(len(calls),1)

    def test_steps_aside_when_a_chest_hides_the_boiler(self):
        world=World(self.clock,START,features=FULL_SET)
        world.pos=[0,64,0]
        world.blocks.update({(1,64,1):BOILER,(1,64,0):"minecraft:chest",(0,64,1):"minecraft:chest"})
        look=world.inspect
        def inspect(x,y,z,side):
            if world.pos==[0,64,0]: raise ValueError("Machine must be visible and within reach")
            return look(x,y,z,side)
        world.inspect=inspect
        driver=Driver(world,50)
        self.assertEqual(driver.port("inspect",(1,64,1),"up")["block"],BOILER)
        self.assertNotIn(tuple(world.pos),world.blocks)
        world.inspect=lambda **a: (_ for _ in ()).throw(ValueError("Machine must be visible and within reach"))
        with self.assertRaisesRegex(Blocked,"visible"): driver.port("inspect",(1,64,1),"up")
        self.assertLess(world.sent["walk"],8)

    def test_stored_dust_is_loaded_in_batches(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        route.run()
        dust="gtceu:fireclay_dust"
        world.bag[dust]=16
        route.wanted.add(dust)
        route.store({dust:16})
        self.assertFalse(world.bag[dust])
        loads=[]
        insert=world.insert
        def counted(x,y,z,side,item,count):
            if item==dust and world.blocks.get((x,y,z))==COMPRESSOR: loads.append(count)
            return insert(x,y,z,side,item,count)
        world.insert=counted
        route.factory.ensure("gtceu:compressed_fireclay",world.bag["gtceu:compressed_fireclay"]+16)
        self.assertEqual(loads,[16])

    def test_firebricks_get_all_their_clay_pressed_first(self):
        """The press is a walk away. One brick at a time took a round trip each."""
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        route.run()
        dust,brick="gtceu:fireclay_dust","gtceu:firebrick"
        world.bag["gtceu:compressed_fireclay"]=0
        world.bag[dust]=24
        world.bag["minecraft:coal"]+=16
        route.wanted.add(dust)
        route.store({dust:24})
        loads=[]
        insert=world.insert
        def counted(x,y,z,side,item,count):
            if item==dust and world.blocks.get((x,y,z))==COMPRESSOR: loads.append(count)
            return insert(x,y,z,side,item,count)
        world.insert=counted
        route.factory.ensure(brick,world.bag[brick]+24)
        self.assertEqual(loads,[24])

    def test_parts_for_a_row_of_crafts_are_made_together(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        route.run()
        wall=parse("g:shaped/wall <C 2x2> 1 g:compressed_fireclay, 1 m:stick => 1 g:wall")
        world.recipes[wall["id"]]=wall
        with patch(__name__+".RECIPES",[*RECIPES,wall]): route=self.open(world)
        for place in (world.bag,*world.chests.values(),route.data["stored"]): place.pop("gtceu:compressed_fireclay",None)
        world.bag.update({"gtceu:fireclay_dust":8,"minecraft:stick":8})
        loads=[]
        insert=world.insert
        def counted(x,y,z,side,item,count):
            if world.blocks.get((x,y,z))==COMPRESSOR and item.endswith("dust"): loads.append(count)
            return insert(x,y,z,side,item,count)
        world.insert=counted
        route.factory.ensure("gtceu:wall",6)
        self.assertEqual(world.bag["gtceu:wall"],6)
        self.assertEqual(loads,[6])

    def test_no_trip_for_what_lies_in_the_chests(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        route.run()
        for full in (False,True):
            raw,made="gtceu:raw_tin","gtceu:tin_ingot"
            for place in (world.bag,*world.chests.values(),route.data["stored"]):
                for item in (raw,made): place.pop(item,None)
            world.bag[raw]=20
            route.store({raw:20})
            route.factory.demand[made]=route.factory.outlook[made]=60  # The stage needs more, but not now.
            if full:
                slots=lambda: sum(i["slot"]<36 for i in world.state()["items"])
                n=0
                while slots()<36:
                    world.bag[f"gtceu:thing_{n}"]=1
                    route.wanted.add(f"gtceu:thing_{n}")
                    n+=1
            trips=[]
            mine=world.mine
            def counted(block,count):
                if "tin" in block: trips.append(block)
                return mine(block,count)
            world.mine=counted
            route.factory.ensure(raw,5)
            route.factory.ensure(made,1)
            world.mine=mine
            self.assertGreaterEqual(world.bag[made],1)
            self.assertEqual(trips,[],full)

    def test_parts_still_to_be_made_count_for_a_batch(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        route.run()
        dust,made="gtceu:fireclay_dust","gtceu:compressed_fireclay"
        parts=route.factory.graph.expand(dust,16,Counter())["jobs"][-1]
        recipe=route.factory.graph.by_id[parts["recipe"]]
        for part in recipe["in"]: world.bag[part["items"][0]]+=part.get("count",1)*parts["batches"]
        world.bag[dust]=0
        self.assertEqual(route.factory.makeable({dust:1},8),8)
        self.assertEqual(route.factory.makeable({"gtceu:nothing":1},8),1)
        loads=[]
        insert=world.insert
        def counted(x,y,z,side,item,count):
            if item==dust and world.blocks.get((x,y,z))==COMPRESSOR: loads.append(count)
            return insert(x,y,z,side,item,count)
        world.insert=counted
        route.factory.ensure(made,world.bag[made]+16)
        self.assertEqual(loads,[16])

    def test_slipping_off_the_column_does_not_end_the_run(self):
        world=World(self.clock,START,features=(*NEW,"shaft","axe"))
        route=self.open(world)
        route.run()
        ore=next(iter(world.depth))
        walk,rest=route.driver.walk,progress.time.sleep
        for slips in (1,99):
            world.bag["minecraft:oak_log"]+=32
            world.pos=[0,64,0]
            route.factory.spots[ore]=[40,20,40]
            route.no_shaft.clear()
            route.driver.shafts.clear()
            world.ladders.clear()
            top=world.probe(40,20,40)["top"]
            left=[slips]
            moving=[False]
            def slippery(pos,recover=False):
                walk(pos,recover)
                moving[0]=list(pos)==top and left[0]>0
            def settle(seconds):
                rest(seconds)
                if moving[0]:
                    moving[0]=False
                    left[0]-=1
                    world.pos=[top[0],top[1],top[2]+1]
            route.driver.walk=slippery
            with self.subTest(slips=slips),patch("progress.time.sleep",settle):
                route.descend(ore,32,())
                self.assertEqual(bool(world.ladders),slips==1)
                self.assertEqual(ore in route.no_shaft,slips==99)

    def test_climbs_out_of_a_pit_that_walking_cannot_leave(self):
        world=World(self.clock,START,features=FULL_SET)
        pit=[-80,60,30]
        world.pos=pit[:]
        driver=Driver(world,50)
        do=driver.do
        def stuck(action,**a):
            if action=="scout" and world.pos==pit: raise Blocked("Walk failed at pit. Baritone stopped before reaching the target")
            return do(action,**a)
        driver.do=stuck
        driver.hop(0,30)
        self.assertEqual(world.pos[::2],[0,30])
        self.assertEqual(world.sent["return"],1)
        world.pos=pit[:]
        world.probe=lambda **a: (_ for _ in ()).throw(ValueError("No safe place for a shaft here"))
        with self.assertRaisesRegex(Blocked,"Walk failed"): driver.hop(0,30)

    def test_furnaces_are_filled_before_long_work(self):
        works=foundry.Foundry.__new__(foundry.Foundry)
        iron,coal="minecraft:iron_ingot","minecraft:coal"
        inside={"empty":(Counter(),0),"low":(Counter({iron:4,coal:8}),1),"full":(Counter({iron:30,coal:60}),1)}
        works.stations=lambda: list(inside)
        works.collect=lambda s: inside[s]
        works.forecast,works.seconds=200,90
        loads=[]
        works.load=lambda s,items,n: loads.append((s,n))
        fetched=[]
        class Factory:
            def ensure(self,item,n): fetched.append((item,n))
        works.factory=Factory()
        works.route=SimpleNamespace(owned=Counter)
        works.top_up()
        self.assertEqual(loads,[("empty",64),("low",64),("full",64)])
        self.assertEqual(fetched,[(coal,128+120+68),(iron,64+60+34)])  # One trip for both.
        self.assertGreater(works.due,self.clock.now+1800)  # Not before the emptiest one runs low.
        loads.clear()
        works.forecast=50  # 36 are on their way, so only 14 more are needed.
        works.top_up()
        self.assertEqual(loads,[("empty",14)])
        def short(*a): raise Blocked("Insufficient iron and coal for the furnace")
        works.load=short
        works.top_up()

    def test_the_bag_is_tidied_without_a_digging_tool(self):
        """The last hammer broke on a coal trip. 320 raw graphite then stayed in the bag and nothing else fitted."""
        for settled,wanted in ((True,[{"gtceu:raw_graphite":320}]),(False,[])):
            stored=[]
            route=SimpleNamespace(shed=lambda: None,storing=False,gathering=False,wanted=set(),idle=set(),store=stored.append,
                driver=SimpleNamespace(features={"longmine"},state=lambda: dict(items=[dict(slot=n) for n in range(35)])),
                depot=SimpleNamespace(done=lambda: settled),oil=SimpleNamespace(kept={"gtceu:lv_pump"}),
                factory=SimpleNamespace(digger=lambda t: None,stock=lambda: Counter({"gtceu:raw_graphite":320,"gtceu:lv_pump":1}),crowded=lambda: True,
                                        graph=SimpleNamespace(by_item={}),shovel="s"))
            progress.Progress.tidy(route,True)
            self.assertEqual(stored,wanted)

    def test_a_liquid_in_a_cell_is_not_sixteen_slots_of_junk(self):
        """Nine stacks of copper stayed in a full bag, because 1000 mB of naphtha seemed to make room enough."""
        stored,copper=[],"minecraft:copper_ingot"
        route=SimpleNamespace(shed=lambda: None,storing=False,gathering=False,wanted={copper},idle=set(),store=stored.append,
            driver=SimpleNamespace(features={"longmine"},state=lambda: dict(items=[dict(slot=n) for n in range(36)])),
            depot=SimpleNamespace(done=lambda: True),oil=SimpleNamespace(kept=()),
            factory=SimpleNamespace(digger=lambda t: "h",stock=lambda: Counter({copper:576,"~gtceu:naphtha":1000}),crowded=lambda: True,
                                    graph=SimpleNamespace(by_item={}),shovel="s"))
        progress.Progress.tidy(route,True)
        self.assertEqual(stored,[{copper:576}])

    def test_a_broken_hammer_does_not_strand_the_bot_in_a_mine(self):
        world=World(self.clock,START,features=FULL_SET)
        driver=Driver(world,50)
        world.pos=[-54,53,-41]
        steps=[]
        def do(action,**a):
            steps.append((action,a.get("y")))
            if action=="probe": return dict(top=[-51,64,-40])
            if action=="return":
                if world.pos[1]<60: raise Blocked("Walk failed at [-54, 53, -41]. Stuck for 45 seconds at -54, 53, -41")
                world.pos=[a["x"],a["y"],a["z"]]
        def tower(y):
            steps.append(("tower",y))
            world.pos=[-54,y,-41]
            return True
        driver.do,driver.tower=do,tower
        driver.walk([-94,64,22],recover=True)
        self.assertEqual((world.pos,steps),([-94,64,22],[("return",64),("probe",33),("tower",65),("return",64)]))
        world.pos=[0,63,0]  # On the surface it is something else.
        driver.do=lambda *a,**k: (_ for _ in ()).throw(Blocked("Walk failed at the river"))
        with self.assertRaisesRegex(Blocked,"river"): driver.walk([-94,64,22],recover=True)

    def test_slipping_at_the_shore_gets_a_second_try(self):
        world=World(self.clock,START,features=FULL_SET)
        driver=self.open(world).driver
        for fails,filled in ((2,4),(3,0)):
            steps,left=[],[fails]
            def do(action,**a):
                if action=="survey": return dict(water=[1,63,1])
                if action=="return" and left[0]:
                    left[0]-=1
                    raise Blocked("Walk failed at [1, 63, 2]. Destination reached")
                steps.append(action)
                if action=="bucket":
                    world.bag["minecraft:water_bucket"]+=1
                    if steps.count("bucket")==4: raise Blocked("Bucket did not fill")  # It did, only later than the answer.
            with patch.object(driver,"do",do):
                if filled: driver.draw(4)
                else:
                    with self.assertRaises(Blocked): driver.draw(4)
            self.assertEqual(steps.count("bucket"),filled)

    def test_no_way_through_a_shaft_from_the_open(self):
        """A shaft on a hill starts above the plain beside it. Underground the ladders are the way up."""
        world=World(self.clock,START,features=FULL_SET)
        driver=self.open(world).driver
        driver.shafts=[dict(top=[-6,85,30],bottom=[-6,62,30])]
        for ground,used in ((64,[]),(85,[[-6,62,30],[-6,85,30]])):
            went,world.pos=[],[-42,63,37]
            def do(action,**a):
                if action=="probe": return dict(top=[-42,ground,37])
                went.append([a[k] for k in "xyz"])
            with patch.object(driver,"do",do): driver.surface()
            self.assertEqual(went,used)
        went,plain=[],world.state
        def stuck(action,**a):
            went.append(action)
            raise Blocked("Walk failed")
        for sky,tries in ((True,0),(False,1),(False,1)):  # The bridge knows better, and a lost shaft is tried once.
            with patch.object(driver,"do",stuck),patch.object(driver,"state",lambda: {**plain(),"open":sky}): driver.surface()
            self.assertEqual(len(went),tries)
        driver.shafts=[dict(top=[-13,97,51],bottom=[-13,15,51])]
        for y,rides in ((80,0),(30,2)):  # Just below the top under a tree, and deep in the mine.
            went.clear()
            with patch.object(driver,"do",lambda action,**a: went.append(action)), \
                 patch.object(driver,"state",lambda: {**plain(),"pos":[-10,y,50],"open":False}): driver.surface()
            self.assertEqual(len(went),rides)

    def test_a_worn_out_file_counts_as_gone(self):
        """GregTech refused a file with three uses left, and the bot kept trying with it."""
        row=lambda slot,item,left: dict(slot=slot,item=item,count=1,left=left)
        items=[row(0,"gtceu:iron_file",3),row(1,"gtceu:iron_saw",185),row(2,"minecraft:iron_pickaxe",3),row(3,"gtceu:iron_file",60)]
        self.assertEqual(runner.bag(dict(items=items)),Counter({"gtceu:iron_file":1,"gtceu:iron_saw":1,"minecraft:iron_pickaxe":1}))
        world=World(self.clock,START,features=(*FULL_SET,"spent"))
        route=self.open(world)
        state=world.state
        world.state=lambda: dict(state(),items=items)
        thrown=[]
        route.throw=lambda item,n: thrown.append(item) or n
        route.shed()
        self.assertEqual(thrown,["gtceu:iron_file"])

    def test_cold_furnaces_get_what_is_here_before_a_mining_trip(self):
        works=foundry.Foundry.__new__(foundry.Foundry)
        iron,coal="minecraft:iron_ingot","minecraft:coal"
        chest=Counter({iron:137,coal:218})
        inside={i:Counter() for i in range(4)}
        works.stations=lambda: list(inside)
        works.collect=lambda s: (inside[s].copy(),int(bool(inside[s])))
        works.forecast,works.seconds=600,90
        steps=[]
        def load(s,items,n):
            steps.append((s,n))
            add=foundry.shortage(items,n,0)
            chest.subtract(add)
            inside[s]+=add
        works.load=load
        class Factory:
            def ensure(self,item,n):
                if chest[item]<n: steps.append("trip")
                chest[item]=max(chest[item],n)
        works.factory=Factory()
        works.route=SimpleNamespace(owned=chest.copy)
        works.top_up()
        self.assertEqual(steps[:5],[(0,28),(1,27),(2,27),(3,27),"trip"])
        self.assertEqual([foundry.fed(i) for i in inside.values()],[64]*4)
        # A round between two parts of a job never starts a trip. What lies at the base is loaded all the same.
        for i in inside.values(): i.clear()
        chest.clear()
        chest.update({iron:50,coal:foundry.PILE+4})
        steps.clear()
        works.top_up(trips=False)
        self.assertEqual((steps,chest[coal]),([],foundry.PILE+4))  # A pile stays there for everything else that has to be smelted.
        chest[coal]=foundry.PILE+40
        works.top_up(trips=False)
        self.assertNotIn("trip",steps)
        self.assertEqual(sum(foundry.fed(i) for i in inside.values()),20)

    def test_steel_for_the_next_machine_is_started_first(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        class Works:
            forecast,filled,due=0,[],0
            def stations(self): return [1,2]
            def top_up(self,trips): self.filled.append(self.forecast),self.trips.append(trips)
            trips=[]
        route.go_home=lambda: None
        route.steel_ahead=26
        route.start_steel("gtceu:lv_wiremill")  # No steel works yet.
        route.foundry=Works()
        route.start_steel("steam")
        route.start_steel("gtceu:lv_wiremill")
        self.assertEqual(route.foundry.filled,[512])  # A stock for later, not only what the plan knows of.
        world.bag["gtceu:steel_ingot"]=200
        route.rounds()
        self.assertEqual((route.foundry.filled,route.foundry.trips),([512,312],[True,False]))  # Only for steel that a plan waits for.
        route.foundry.due=self.clock.now+500
        route.rounds()
        world.bag["gtceu:steel_ingot"]=512
        route.start_steel("gtceu:lv_wiremill")
        self.assertEqual(route.foundry.filled,[512,312])
        route.gathering,route.foundry.due=True,0
        world.bag["gtceu:steel_ingot"]=0
        route.rounds()  # Not in the middle of an errand.
        self.assertEqual(route.foundry.filled,[512,312])

    def test_trees_out_of_reach_are_not_tried_twice(self):
        world=World(self.clock,START,features=FULL_SET)
        factory=self.open(world).factory
        factory.farm=None
        def lost(*a): raise Astray("Mining search exceeded 180 blocks")
        factory.dig=lost
        factory.look=lambda: factory.spots.update({LOG:[8,64,8]}) or dict(ores={LOG:6},tiers={LOG:0},spots=dict(factory.spots))
        with self.assertRaises(Astray): factory.collect(LOG,4,())
        self.assertEqual(factory.failed_ores,{LOG:[[8,64,8]]})
        self.assertEqual(factory.visible(factory.look(),LOG,LOG),[])

    def test_used_up_places_are_remembered_and_the_search_widens(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world)
        clay="minecraft:clay"
        nothing=lambda survey: []
        route.factory.home=[0,64,0]
        self.assertEqual(route.factory.search(nothing,clay),[])
        first=world.sent["scout"]
        self.assertGreater(first,24)
        route.factory.failed_ores[clay]=[[8,56,8]]
        route.factory.failed_ores["gtceu:tin_ore"]=[[8,56,8]]
        route.forget()
        route=self.open(world)  # After a restart.
        route.factory.home=[0,64,0]
        self.assertEqual(route.factory.failed_ores,{clay:[[8,56,8]]})
        self.assertEqual(route.factory.search(nothing,clay),[])
        self.assertLess(world.sent["scout"]-first,24)  # Only new ground, not the ring again.
        before=world.sent["scout"]
        self.assertEqual(route.factory.search(nothing),[])  # Ore is looked for everywhere again.
        self.assertGreaterEqual(world.sent["scout"]-before,16)

    def test_walks_to_a_distant_clay_patch_before_mining(self):
        world=World(self.clock,START,features=FULL_SET)
        world.pos=[0,64,0]
        factory=self.open(world).factory
        factory.spots={"minecraft:clay":[72,40,24]}
        factory.approach("minecraft:clay")
        self.assertEqual(world.pos[::2],[72,24])
        factory.approach("minecraft:clay")
        self.assertEqual(world.sent["scout"],1)

    def test_never_builds_where_the_bot_stands(self):
        world=World(self.clock,START,features=FULL_SET)
        world.pos=[0,64,0]
        world.bag["minecraft:chest"]+=3
        driver=Driver(world,50)
        driver.standing=lambda: [[0,64,0],[1,64,1]]
        built=[tuple(driver.build("minecraft:chest")) for _ in range(3)]
        self.assertFalse({(0,64,0),(1,64,1),(1,64,0),(0,64,1),(2,64,1),(1,64,2),(-1,64,0),(0,64,-1)}&set(built))
        self.assertEqual(len(set(built)),3)

    def test_no_pickaxe_or_shovel_after_the_first_hammer(self):
        world=World(self.clock,START,features=(*FULL_SET,"single"))
        made=[]
        craft=world.craft
        def counted(recipe,count=1):
            made.append(recipe)
            return craft(recipe,count)
        world.craft=counted
        route=self.open(world,steel=8)
        route.run()
        hammer=next(i for i,r in enumerate(made) if "mining_hammer" in r)
        self.assertLessEqual(sum("pickaxe" in r for r in made[:hammer]),1)
        self.assertFalse([r for r in made[hammer:] if "pickaxe" in r])
        self.assertFalse([r for r in made if "shovel" in r])
        self.assertTrue(world.bag["gtceu:iron_spade"] and world.bag["gtceu:iron_mining_hammer"])
        # A resumed run without any pickaxe goes on with the hammer.
        for item in list(world.bag):
            if item.endswith("_pickaxe"): world.bag[item]=0
        made.clear()
        self.open(world,steel=world.bag[STEEL]+4).run()
        self.assertFalse([r for r in made if "pickaxe" in r])

    def test_no_deep_shaft_with_a_mining_hammer(self):
        """A ladder shaft 80 blocks down took four minutes, a tunnel to the same depth 50 seconds."""
        for hammer,down,digs in ((1,50,False),(1,28,True),(0,50,True)):
            with self.subTest(hammer=hammer,down=down):
                asked=[]
                def do(action,**a):
                    asked.append(action)
                    raise Blocked("far enough")
                route=SimpleNamespace(no_shaft=set(),driver=SimpleNamespace(state=lambda: dict(pos=[0,64,0]),shafts=[],features={"tunnel","shaft"},do=do,hop=lambda *a: None),
                    factory=SimpleNamespace(spots={"g:ore":[40,64-down,0]},home=[0,64,0],striker=Factory.striker,single=True,stock=lambda: Counter({HAMMER:hammer}),stations={},ensure=lambda *a: None,
                                            graph=SimpleNamespace(expand=lambda *a: dict(unresolved={},raw=Counter()))),log=SimpleNamespace(event=lambda *a,**k: None))
                Progress.descend(route,"g:ore",64,())
                self.assertEqual(asked==["probe"],digs)

    def test_towers_out_of_a_flooded_pit(self):
        world=World(self.clock,START,features=(*FULL_SET,"climb"))
        pit=[-80,54,30]
        world.pos=pit[:]
        world.bag["minecraft:cobblestone"]=40
        driver=Driver(world,50)
        do,seen=driver.do,[]
        def flooded(action,**a):
            seen.append(action)
            if action=="climb":
                world.pos=[pit[0],a["y"],pit[2]]
                return {}
            if world.pos==pit and action in ("scout","return","walk"): raise Blocked("Walk failed at pit. Baritone stopped before reaching the target")
            return do(action,**a)
        driver.do=flooded
        driver.hop(0,30)
        self.assertEqual(world.pos[::2],[0,30])
        self.assertEqual(seen.count("climb"),1)
        self.assertLess(seen.index("equip"),seen.index("climb"))
        world.pos,world.bag["minecraft:cobblestone"]=pit[:],2
        with self.assertRaisesRegex(Blocked,"Walk failed"): driver.hop(0,30)

    def test_flooded_clay_dig_starts_again_from_the_top(self):
        for wet,tries in ((2,3),(9,4)):
            world=World(self.clock,START,features=(*FULL_SET,"climb"))
            route=self.open(world)
            driver,start=route.driver,world.pos[:]
            seen=[]
            def do(action,**a):
                seen.append(action)
                if action=="mine":
                    if seen.count("mine")>wet: world.bag["minecraft:clay_ball"]+=4*a["count"]
                    else: world.pos=[start[0]+18,53,start[2]]
                return {}
            driver.do=do
            driver.climb_out=lambda x,z: seen.append("out") or True
            driver.hop=lambda x,z: world.pos.__setitem__(slice(None),start)
            route.factory.dig("minecraft:clay",9,["minecraft:clay_ball"],False)
            self.assertEqual(seen.count("mine"),tries)
            self.assertEqual(seen.count("out"),tries-1)

    def test_goes_on_after_a_death_and_fetches_the_grave(self):
        # The new session after a death may be used. Any other new session still ends the run.
        states=[dict(session="a",status="hold",reason="Waiting for respawn"),dict(session="b",revived="a",status="ready")]
        args=SimpleNamespace(port=1)
        with patch("progress.Bridge",return_value=SimpleNamespace(state=lambda: states.pop(0))):
            self.assertEqual(progress.wait_ready(args,"a"),"b")
            states[:]=[dict(session="b",revived="",status="ready")]
            with self.assertRaisesRegex(Halt,"F8"): progress.wait_ready(args,"a")
        world=World(self.clock,START,features=(*FULL_SET,"climb","dive"))
        route=self.open(world)
        driver,seen=route.driver,[]
        snapshot=driver.state
        driver.state=lambda: dict(snapshot(),death=[-173,52,254])
        driver.hop=lambda x,z: seen.append(("hop",x,z))
        driver.do=lambda action,**a: seen.append((action,a["y"]))
        route.exhume()
        route.exhume()
        self.assertEqual(seen,[("hop",-173,254),("dive",52)])

    def test_a_grave_it_never_came_near_gets_another_try(self):
        """Vines in a lake held the worker 80 blocks away, and that counted as the only try."""
        world=World(self.clock,START,features=(*FULL_SET,"climb","dive"))
        route=self.open(world)
        driver,seen=route.driver,[]
        snapshot,grave=driver.state,[world.pos[0]+90,52,world.pos[2]]
        driver.state=lambda: dict(snapshot(),death=grave)
        def fail(*a,**k): raise Blocked("No open way to the grave from here")
        driver.hop=driver.walk=fail
        driver.do=lambda action,**a: seen.append(action) or fail()
        for _ in range(5): route.exhume()
        self.assertEqual(len(seen),6)  # Two places in each of three tries.
        near=[world.pos[0]+9,52,world.pos[2]]
        driver.state=lambda: dict(snapshot(),death=near)
        for _ in range(3): route.exhume()
        self.assertEqual(len(seen),8)  # That close it is the grave itself, so once is enough.

    def test_digs_through_a_swamp_when_walking_fails(self):
        world=World(self.clock,START,features=(*FULL_SET,"climb","trek"))
        world.pos=[72,64,178]
        driver=Driver(world,50)
        do,seen=driver.do,[]
        def swamp(action,**a):
            seen.append(action)
            if action=="trek":
                world.pos=[a["x"],64,a["z"]]
                return {}
            if action=="scout": raise Blocked("Walk failed at [72, 64, 178]. Baritone stopped before reaching the target")
            return do(action,**a)
        driver.do=swamp
        driver.hop(-27,65)
        self.assertEqual(world.pos[::2],[-27,65])
        self.assertEqual(seen,["scout","trek"])

    def test_goes_around_when_even_digging_gets_nowhere(self):
        """Under mangroves it hung for ten minutes, and 40 blocks to the side was open water."""
        world=World(self.clock,START,features=(*FULL_SET,"climb","trek"))
        world.pos=[-83,62,301]
        driver,seen=Driver(world,50),[]
        def swamp(action,**a):
            seen.append(action)
            if world.pos[0]>-100 and (action=="trek" or a["z"]<250): raise Blocked("Walk failed at [-83, 62, 301]. Stuck for 45 seconds at -83, 62, 301")
            if action=="scout" and a["x"]>-83: raise Blocked("Walk failed at [-83, 62, 301]. Baritone stopped before reaching the target")
            world.pos=[a["x"],62,a["z"]]
            return {}
        driver.do=swamp
        driver.hop(-91,157)
        self.assertEqual(world.pos[::2],[-91,157])
        self.assertEqual(seen[:2],["scout","trek"])
        self.assertLessEqual(len(seen),5)

    def test_leaves_a_shaft_sideways_before_mining(self):
        world=World(self.clock,START,features=FULL_SET)
        driver=Driver(world,50)
        world.pos=[-126,24,-66]
        snapshot,sent=driver.state,[]
        driver.state=lambda: dict(snapshot(),**({"ladder":"south"} if world.pos==[-126,24,-66] else {}))
        def command(action,**a):
            sent.append((action,a))
            if action=="tunnel": world.pos=[a["x"],a["y"],a["z"]]
            s=driver.state()
            return {},s,s
        driver.command=command
        driver.do("mine",block="gtceu:coal_ore",count=64)
        self.assertEqual(sent,[("tunnel",dict(x=-119,y=24,z=-66)),("tunnel",dict(x=-121,y=24,z=-74)),("mine",dict(block="gtceu:coal_ore",count=64))])
        world.pos=[-126,24,-66]
        sent.clear()
        driver.do("tunnel",x=-160,y=20,z=-70)
        self.assertEqual([a["x"] for _,a in sent],[-133,-131,-160])

    def test_tree_farm_is_planted_and_cut_before_any_trip(self):
        world=World(self.clock,START,features=(*FULL_SET,"trash","grove"))
        route=self.open(world)
        driver,sent=route.driver,[]
        do,logs=driver.do,{}
        spots=[dict(pos=[-60+5*i,64,40],stand=[-61+5*i,64,40]) for i in range(8)]
        def farm(action,**a):
            if action=="place" and "sapling" not in a["item"]: return do(action,**a)
            if action in ("place","mine","grove"): sent.append((action,a))
            if action=="trash":
                world.bag[a["item"]]-=a["count"]
                return dict(discarded=a["count"])
            if action=="grove": return dict(logs=logs,saplings={},spots=spots,site=spots)
            if action=="place":
                world.bag[a["item"]]-=1
                return {}
            if action=="mine" and logs:
                world.bag[a["block"]]+=a["count"]
                world.bag["gtceu:rubber_sapling"]+=2
                logs.clear()
                return {}
            return do(action,**a)
        driver.do=farm
        route.keep(home=[-72,64,18])
        route.factory.home=[-72,64,18]
        world.bag.update({"minecraft:oak_sapling":3,"gtceu:rubber_sapling":5})
        planks=dict(items=["minecraft:oak_planks","gtceu:rubber_planks"],count=1)
        self.assertEqual(choose(planks,Counter()),"minecraft:oak_planks")
        route.shed()
        self.assertIn("gtceu:rubber_sapling",route.wanted)
        self.assertEqual((world.bag["minecraft:oak_sapling"],world.bag["gtceu:rubber_sapling"]),(0,5))
        route.grove.tend()
        self.assertEqual(Counter(a["item"] for op,a in sent if op=="place"),{"gtceu:rubber_sapling":5})
        self.assertEqual(route.data["grove"],[-61,64,40])
        self.assertEqual(choose(planks,Counter()),"gtceu:rubber_planks")
        # Nothing has grown yet, so the farm says no and the usual trip follows.
        self.clock.now+=600
        self.assertFalse(route.grove.harvest("gtceu:sticky_resin",16))
        self.clock.now+=600
        # The axe was left at the base for a haul. It comes along first.
        world.bag["gtceu:iron_axe"]=1
        route.store({"gtceu:iron_axe":1})
        self.assertFalse(world.bag["gtceu:iron_axe"])
        logs["gtceu:rubber_log"]=20
        sent.clear()
        route.factory.gather("gtceu:rubber_log",16,())
        self.assertEqual([a for op,a in sent if op=="mine"],[dict(block="gtceu:rubber_log",count=20)])
        self.assertEqual(sum(op=="place" for op,_ in sent),2)
        self.assertTrue(world.bag["gtceu:iron_axe"])
        HOMEGROWN["wood"]="minecraft:oak"

    def test_coke_oven_is_closed_and_its_coke_goes_into_steel(self):
        rows=structure([2,64,7],[2,64,6],"south",height=3,bricks=oven.BRICK,controller=oven.OVEN,lid=True)
        self.assertEqual(Counter(b for _,b,_ in rows),{oven.BRICK:25,oven.OVEN:1})
        placed=set()
        for pos,_,feet in rows:
            x,y,z=pos
            # Every block stands on another one, or hangs on the wall behind it.
            self.assertTrue(y==64 or (x,y-1,z) in placed or (x,y,z+1) in placed)
            placed.add((x,y,z))
        self.assertNotIn((2,65,9),placed)
        world=World(self.clock,START,features=(*FULL_SET,"veins"))
        route=self.open(world)
        with self.assertRaisesRegex(Blocked,"coke oven first"): route.oven.creosote(1)
        route.keep(oven=dict(placed=26,stand=[2,64,6],pos=[2,65,8]))
        inside,tank=Counter(),[0]
        def port(op,pos,side,item=None,count=0):
            if op=="inspect":
                items=[dict(item=k,count=n,extractable=side!="up") for k,n in inside.items() if n and (k==oven.COAL)==(side=="up")]
                return dict(block=oven.OVEN,isFormed="true",items=items,tanks=[dict(fluid="gtceu:creosote",amount=tank[0])] if side!="up" else [])
            if op=="insert":
                world.bag[item]-=count
                inside[oven.COKE]+=count
                tank[0]+=500*count
            elif op=="extract":
                inside[item]-=count
                world.bag[item]+=count
            elif op=="drain":
                tank[0]-=1000
                world.bag[item]-=1
                world.bag[oven.CREOSOTE]+=1
            return dict(moved=count)
        route.driver.port=port
        world.bag.update({oven.COAL:60,oven.BUCKET:2})
        route.oven.creosote(2)
        self.assertEqual((world.bag[oven.CREOSOTE],world.bag[oven.COKE],world.bag[oven.COAL],tank[0]),(2,4,56,0))
        route.oven.tend()
        self.assertEqual(world.bag[oven.COAL],32)

    def test_steel_uses_coke_before_coal(self):
        iron,coal,coke=foundry.IRON,foundry.COAL,foundry.COKE
        self.assertEqual(foundry.fed(Counter({iron:10,coal:5,coke:3})),5)
        self.assertEqual(foundry.shortage(Counter(),32,0),{iron:32,coal:64})
        self.assertEqual(foundry.shortage(Counter(),32,10),{iron:32,coke:10,coal:44})
        self.assertEqual(foundry.shortage(Counter({iron:8,coal:17}),32,0),{iron:24,coal:47})
        self.assertEqual(foundry.shortage(Counter({iron:32,coal:64}),32,9),{})

    def test_takes_clay_from_the_river_first(self):
        world=World(self.clock,START,features=(*FULL_SET,"scoop"))
        route=self.open(world)
        driver,sent=route.driver,[]
        do=driver.do
        rich=[True]
        def river(action,**a):
            if action in ("scoop","mine"): sent.append((action,a))
            if action=="scoop":
                world.bag["minecraft:clay_ball"]+=4*a["count"]*rich[0]
                return {}
            if action=="survey": return dict(do(action,**a),river=dict(pos=[-60,60,40],amount=9))
            return do(action,**a)
        driver.do=river
        route.factory.gather("minecraft:clay_ball",48,())
        self.assertEqual(sent,[("scoop",dict(block="minecraft:clay",count=12))])
        # An empty bed is only tried once. Then the clay on land has to do.
        rich[0]=False
        for _ in range(2): route.factory.gather("minecraft:clay_ball",48,())
        self.assertEqual([a for a,_ in sent],["scoop","scoop","mine","mine"])

    def test_dry_patch_does_not_rule_out_the_next(self):
        factory=Factory(Graph(dict(recipes=RECIPES)),None)
        factory.failed_ores["minecraft:clay"]=[[-60,56,20]]
        def seen(x): return factory.visible(dict(ores={"minecraft:clay":9},tiers={"minecraft:clay":0},spots={"minecraft:clay":[x,56,-8]}),
                                            "minecraft:clay","clay")
        self.assertFalse(seen(-56))
        self.assertTrue(seen(-248))

    def test_richer_vein_beats_a_nearer_one(self):
        survey=dict(ores={"gtceu:tin_ore":1,"gtceu:deepslate_tin_ore":4},amounts={"gtceu:tin_ore":3,"gtceu:deepslate_tin_ore":300},
                    tiers={"gtceu:tin_ore":3,"gtceu:deepslate_tin_ore":3})
        factory=Factory(Graph(dict(recipes=RECIPES)),None)
        self.assertEqual(factory.visible(survey,"gtceu:tin_ore","tin")[0][1],"gtceu:deepslate_tin_ore")
        del survey["amounts"]
        self.assertEqual(factory.visible(survey,"gtceu:tin_ore","tin")[0][1],"gtceu:tin_ore")

    def test_make_one_item_from_nothing(self):
        world=World(self.clock,START,features=FULL_SET)
        route=self.open(world,kilns=6)
        route=Progress(route.factory,self.save,goal=("minecraft:piston",5),kilns=6)
        self.assertEqual(route.through,"tools")
        route.run()
        self.assertGreaterEqual(world.bag["minecraft:piston"],5)
        self.assertNotIn(BOILER,world.blocks.values())

    def test_queue_survives_random_pauses(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                self.save.unlink(missing_ok=True)
                world=World(self.clock,START,features=NEW)
                world.random.seed(seed)
                world.pause_chance=.02
                for attempt in range(3000):
                    try:
                        self.busy(world).run()
                        break
                    except Halt as e:
                        self.assertEqual(str(e),"Game paused")
                        world.paused=False
                self.assertGreaterEqual(world.bag[STEEL],4)

    def test_live_inventory_to_steel(self):
        world=World(self.clock,START,jitter=.2)
        self.open(world).run()
        self.assertGreaterEqual(world.bag[STEEL],4)
        self.assertTrue(world.facing)
        self.assertEqual(list(world.blocks.values()).count(BRICKS),32)
        self.assertGreater(world.chest["minecraft:granite"],0)
        self.assertFalse(set(world.chest)-set(JUNK))
        # Everything burning now must be able to finish and cool without running dry.
        self.clock.now+=3600
        world.tick()
        self.assertGreater(world.boiler.water,0)

    def test_new_bridge_makes_fewer_trips_and_uses_quests(self):
        trips={}
        for features in ((),NEW):
            self.save.unlink(missing_ok=True)
            world=World(self.clock,START,features=features)
            route=self.open(world,steel=16)
            route.factory.book.quests={"root":dict(id="root",items=["minecraft:crafting_table"])}
            route.run()
            trips[features]=len(world.trips)
            self.assertGreaterEqual(world.bag[STEEL],16)
            self.assertFalse(features and world.quests)
        self.assertLess(trips[NEW],trips[()]*.4)

    def test_new_bridge_survives_random_pauses(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                self.save.unlink(missing_ok=True)
                world=World(self.clock,START,features=NEW)
                world.random.seed(seed)
                world.pause_chance=.03
                for attempt in range(3000):
                    try:
                        self.open(world).run()
                        break
                    except Halt as e:
                        self.assertEqual(str(e),"Game paused")
                        world.paused=False
                self.assertGreaterEqual(world.bag[STEEL],4)

    def test_no_coal_stops_with_the_machines_ready(self):
        world=World(self.clock,START,coal=False)
        with self.assertRaisesRegex(Blocked,"No loaded source of minecraft:coal"): self.open(world).run()
        self.assertIn(COMPRESSOR,world.blocks.values())
        self.assertEqual(world.boiler.fuel,0)

    def test_legacy_steel_checkpoint_resumes_to_larger_stock(self):
        world=World(self.clock,START)
        self.open(world,steel=16).run()
        legacy=json.loads(self.save.read_text())
        legacy.pop("steel_target")
        self.save.write_text(json.dumps(legacy))
        self.open(world,steel=20).run()
        self.assertEqual(world.bag[STEEL],20)
        self.assertEqual(Counter(world.blocks.values())[PBF],1)
        route=self.open(world,steel=20)
        self.assertEqual(route.data["steel_target"],20)
        world.bag[STEEL]-=1
        self.assertFalse(route.steel_ready())
        campaign=Progress(route.factory,self.save)
        self.assertTrue(campaign.steel_ready())
        stages=[name for name,_,_ in campaign.stages()]
        self.assertLess(stages.index("steel"),stages.index(progress.CIRCUIT))
        self.assertEqual(stages[-1],"gtceu:advanced_integrated_circuit")
        self.assertEqual(stages.count(progress.CIRCUIT),1)

    def test_iron_stop_and_remaining_steel_plan(self):
        world=World(self.clock,START)
        early=Progress(self.open(world).factory,self.save,through="iron")
        early.run()
        self.assertEqual(early.data["done"],["base","iron pickaxe"])
        self.assertEqual(world.bag["minecraft:iron_pickaxe"],1)
        self.assertNotIn(BOILER,world.blocks.values())
        world.bag[STEEL]=3
        estimate=progress.remaining(self.open(world,steel=8))
        self.assertEqual(sum(j["made"] for j in estimate["jobs"] if j["item"]==STEEL),5)

    def test_automatic_foundry_real_slots(self):
        world=World(self.clock,START)
        route=self.open(world,steel=5)
        route.max_blast=4
        route.run()
        self.assertEqual(world.bag[STEEL],5)
        self.assertEqual(len(route.foundry.stations()),1)
        self.assertEqual(world.bag["gtceu:tiny_dark_ash_dust"],10)

    def test_coke_leaves_another_ash(self):
        """The ash of coke stopped every round, so three of the four blast furnaces were not looked after."""
        from foundry import Foundry
        row=lambda i: dict(item=i,count=3,extractable=True)
        recipes=[dict(type=t,out=[dict(items=[STEEL]),dict(items=[ash])]) for t,ash in ((PBF,"gtceu:tiny_dark_ash_dust"),(PBF,"gtceu:ash_dust"),("x","g:slag"))]
        for item,fine in (("gtceu:ash_dust",True),("g:slag",False)):
            taken=[]
            foundry=Foundry.__new__(Foundry)
            foundry.visit,foundry.forecast=lambda s: dict(items=[]),0
            foundry.factory=SimpleNamespace(graph=SimpleNamespace(by_item={STEEL:recipes}),demand=Counter())
            foundry.driver=SimpleNamespace(port=lambda *a: dict(items=[row(STEEL),row(item)]),transfer=lambda *a: taken.append(a[3]))
            if fine:
                foundry.collect(dict(pos=[0,0,0]))
                self.assertEqual(taken,[STEEL,item])
            else:
                with self.assertRaisesRegex(Blocked,"Unknown output"): foundry.collect(dict(pos=[0,0,0]))

    def test_interrupted_anywhere_then_resumed(self):
        """Stop after every few commands, as F8 would, and start a new process each time."""
        world=World(self.clock,START)
        for attempt in range(400):
            try:
                self.open(world,limit=9).run()
                break
            except Halt as e:
                self.assertIn("budget",str(e))
        self.assertGreaterEqual(world.bag[STEEL],4)
        self.assertEqual(Counter(world.blocks.values())[PBF],1)
        self.assertEqual(Counter(world.blocks.values())[FURNACE],1)

    def test_paused_after_a_command_then_resumed(self):
        for seed in range(5):
            with self.subTest(seed=seed):
                self.save.unlink(missing_ok=True)
                world=World(self.clock,START)
                world.random.seed(seed)
                world.pause_chance=.04
                for attempt in range(3000):
                    try:
                        self.open(world).run()
                        break
                    except Halt as e:
                        self.assertEqual(str(e),"Game paused")
                        world.paused=False
                blocks=Counter(world.blocks.values())
                self.assertGreaterEqual(world.bag[STEEL],4)
                self.assertEqual((blocks[BOILER],blocks[COMPRESSOR],blocks[PBF],blocks[BRICKS]),(1,1,1,32))

    def test_dry_hot_boiler_is_never_refilled(self):
        world=World(self.clock,{**START,"minecraft:iron_pickaxe":1,BOILER:1,COMPRESSOR:1,FULL:2,
                                **{t:1 for t in progress.TOOLKIT}})
        route=self.open(world)
        route.base()
        route.keep(boiler=world.build(BOILER)["pos"])
        world.boiler.temp,world.boiler.water,world.boiler.dry,world.boiler.cool=300,0,True,45
        with self.assertRaisesRegex(Blocked,"explode"): route.refill(1000)
        self.assertEqual(world.bag[FULL],2)
        self.clock.now+=1200
        route.refill(1000)
        self.assertEqual(world.boiler.water,1000)

    def test_other_worlds_and_old_bridge(self):
        with self.assertRaisesRegex(Halt,"Auto Player Test"): self.open(World(self.clock,START,name="My save"))
        world=World(self.clock,START,updated=False)
        near=world.sources["gtceu:cassiterite_ore"]
        world.sources["gtceu:cassiterite_ore"]=(*near[:3],lambda p: True)
        world.sources["minecraft:clay"]=(*world.sources["minecraft:clay"][:3],lambda p: True)
        with self.assertRaisesRegex(Blocked,"update-bridge"): self.open(world).run()
        self.assertEqual((world.bag[BOILER],world.bag[COMPRESSOR]),(1,1))

    def test_structure_from_every_side(self):
        for facing in ("north","south","east","west"):
            rows=structure([0,64,0],{"north":[0,64,1],"south":[0,64,-1],"east":[-1,64,0],"west":[1,64,0]}[facing],facing)
            self.assertEqual(len({tuple(p) for p,_,_ in rows}),33)
            for seed in range(40):
                world=World(self.clock,{BRICKS:32,PBF:1},jitter=.2)
                world.random.seed(seed)
                for pos,block,feet in rows:
                    world.pos=list(feet)
                    world.place(block,*pos)
