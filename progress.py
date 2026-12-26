"""Carry a Survival world from first tools through a selected milestone with resumable stages.

    python progress.py            show what is done and what comes next
    python progress.py plan       list raw materials for the remaining stages
    python progress.py run        continue, retrying a few times after a problem
    python progress.py run --wait keep going after a pause instead of stopping
    python progress.py platform   mine stone and lay a flat floor for machines
    python progress.py line titanium
                                  machines, power and feedstock for a production line
    python progress.py make ITEM --count 4
                                  do everything needed for one item and make it
"""
import argparse
import desk
import json
import os
from collections import Counter
from math import ceil, dist
from pathlib import Path
import sys
import time
import traceback
from urllib.error import HTTPError

from client import Bridge
from nether import ITEMS as NETHER_ITEMS, Nether
from planner import AXE, BENCH, BURN, CRAFT, FURNACE, GEMS, HAMMER, HAMMERS, HAUL, LADDER, METALS, MILESTONES, PICKS, REMOTE, SHOVEL, SMELT, SURFACE, TOOLS, WORN, Factory, Graph, output_count, refined, requirements, strong
from advisor import Advisor, PROVIDERS
import fieldbook
from quests import Book, DEFAULT
from runner import TEST_WORLD, Blocked, Driver, Halt, bag, burns, spent
from smelting import Smeltery
from stew import Roast, Stew
MALLET="gtceu:wood_mallet"
from foundry import Foundry
from chief import Chief
import lines
from grove import Grove, SAPLINGS
from bank import Bank
from depot import CRATE, Depot
from oil import Oil, PUMP as OIL_PUMP
from outpost import Outposts
from oven import CREOSOTE, Oven
from works import Works
from agenda import EARLY, Agenda
from atlas import Atlas, picture, readings
from liquids import Liquids
import works
from lines import Plant
from runlog import RUNS, Quiet, RunLog

SAVE=Path(__file__).with_name("runtime")/"progress.json"
BOILER,COMPRESSOR="gtceu:lp_steam_solid_boiler","gtceu:lp_steam_compressor"
PBF,BRICKS="gtceu:primitive_blast_furnace","gtceu:firebricks"
BUCKET,FULL="minecraft:bucket","minecraft:water_bucket"
TOOLKIT=["gtceu:iron_"+t for t in ("mortar","hammer","file","wrench","saw","screwdriver")]
STEEL,CHEST="gtceu:steel_ingot","minecraft:chest"
# A low pressure boiler drains 1 mB every 10 ticks while above 100 degrees. A coal burns 1600 ticks and
# cooling from 500 takes about 18400 more. Refilling a hot dry boiler explodes, so always keep this in hand.
COOLING,PER_FUEL=1900,160
COAL_LOT=144  # Coal to cook at a time when the boilers run low.
LOAD=4  # Coal for a boiler at a time, 5 minutes of heat.
WARM=30000  # Steam still to be used in a stage that makes it worth keeping the electric base hot.
BUCKETS=2
# Rock the bridge agrees to throw away, and how much to keep for furnaces, pistons and climbing out of holes.
SHORT=30  # Below this a tunnel with a mining hammer is quicker. A shaft takes 3 seconds a block, a tunnel 55 for 80 blocks down, and its stairs stay too.
DEEP,LONGEST=24,90  # A shaft saves time for ore at least this far down, and needs a ladder for each block.
CHESTS=6  # Storage chests at the base.
LOOSE=128
PRESSED=320  # From five stacks on, raw ore that is hardly used gets pressed into blocks.
SPARE,FETCH=25,60  # Seconds of machine time worth starting a smelt or a mining trip for.
POT=512  # Ore that goes into the furnace banks at once and is left alone there.
PARK=14  # Slots in use from which the bag is emptied before a trip while a machine runs.
RUBBLE={"minecraft:cobblestone":64,"minecraft:dirt":16,"minecraft:granite":0,"minecraft:diorite":0,"minecraft:andesite":0,
        "minecraft:tuff":0,"minecraft:cobbled_deepslate":0,"gtceu:marble_cobblestone":0}
STEAM={"gtceu:"+name:"gtceu:lp_steam_"+name for name in ("alloy_smelter","extractor","macerator")}
# Other worthless drops. The bridge has the same list and refuses anything else.
TRASH=[*RUBBLE,*("minecraft:"+n for n in ("stone","coarse_dirt","rooted_dirt","gravel","sand","red_sand","calcite","deepslate","basalt",
        "smooth_basalt","blackstone","netherrack","mud","snowball","wheat_seeds","rotten_flesh","poisonous_potato","spider_eye",
        "sandstone","soul_soil","mangrove_roots","oak_sapling")),
       "gtceu:rubber_sapling","gtceu:tiny_dark_ash_dust","gtceu:netherrack_dust",
       *("gtceu:"+n for n in ("marble","red_granite","basalt","red_granite_cobblestone","basalt_cobblestone")),
       *(f"gtceu:{size}{rock}_dust" for size in ("","small_","tiny_") for rock in
         ("stone","granite","diorite","andesite","tuff","basalt","marble","red_granite","deepslate"))]
# What a platform is laid from. Ordinary mining throws the same rock away.
STONES=["minecraft:"+n for n in ("cobblestone","cobbled_deepslate","andesite","diorite","granite","tuff","stone","deepslate","dirt")]
CIRCUIT="gtceu:basic_electronic_circuit"
CUTTER="gtceu:iron_wire_cutter"
MOLDS=["gtceu:block_casting_mold","gtceu:ball_casting_mold","gtceu:plate_casting_mold"]
TARGETS=("iron","tools","steel","steam","circuit","lv","mv","hv","hv machines","ae2")


def structure(stand,back,facing,height=4,bricks=BRICKS,controller=PBF,lid=False):
    """Blocks of the furnace as (position, block, standing position), back row first so nothing hides a face.
    With a lid the core is closed at the top. That block hangs on the back wall."""
    fx,fz={"north":(0,-1),"south":(0,1),"east":(1,0),"west":(-1,0)}[facing]
    rows=[]
    for depth,feet in ((3,stand),(2,stand),(1,back)):
        for lat in (-1,1,0):
            for y in range(height):
                if depth==2 and lat==0 and y and not (lid and y==height-1): continue  # Hollow core
                pos=[stand[0]+fx*depth-fz*lat,stand[1]+y,stand[2]+fz*depth+fx*lat]
                rows.append((pos,controller if (depth,lat,y)==(1,0,1) else bricks,feet))
    return rows


def corner(site,i):
    """Where to stand for furnace i of four that share walls, as (stand, back, facing). Two side by side, two more behind them.
    All four touch one column in the middle, and more pairs can follow along the side."""
    fx,fz={"north":(0,-1),"south":(0,1),"east":(1,0),"west":(-1,0)}[site["facing"]]
    side,behind=2*(i%2),i>1
    move=lambda p,d: [p[0]+fx*d-fz*side,p[1],p[2]+fz*d+fx*side]
    if not behind: return move(site["stand"],0),move(site["back"],0),site["facing"]
    return move(site["stand"],6),move(site["stand"],7),{"north":"south","south":"north","east":"west","west":"east"}[site["facing"]]


class Progress:
    def __init__(self,factory,save=SAVE,steel=1,through="hv",kilns=0,max_blast=None,goal=None):
        self.factory,self.driver,self.path,self.steel=factory,factory.driver,Path(save),steel
        if steel<1 or through not in TARGETS: raise ValueError("Invalid production target")
        self.goal=goal  # Item and count to make at the end, or nothing.
        self.stage=None
        self.data=json.loads(self.path.read_text()) if self.path.exists() else {}
        self.through=self.base_for(*goal) if goal else through
        world=self.driver.state().get("world") or TEST_WORLD
        if self.data.get("world",world)!=world: raise Halt("Saved progress belongs to "+self.data["world"])
        self.data["world"]=world
        self.log=getattr(self.driver,"log",None) or Quiet()
        self.factory.owned=True
        self.factory.home=self.data.get("home") or factory.home
        self.factory.stations.update(self.data.get("stations",{}))
        self.factory.prepare["gtceu:compressor"]=self.raise_steam
        self.factory.suppliers[FULL]=self.water
        for kind in STEAM:
            if kind in self.data.get("boilers",{}): self.register_steam(kind)
        self.wanted=self.route_items()
        self.storing=self.expanding=False
        self.ends=[]  # When each running machine is due, the job at hand first.
        self.idle=set()
        self.factory.tidy=self.tidy
        self.factory.restock=self.restock
        self.smeltery=Smeltery(self,max(kilns,len(self.data.get("smeltery",{}).get("positions",[]))))
        if self.driver.updated: self.factory.parallel_smelts=self.smeltery.process
        self.max_blast=max_blast
        self.steel_ahead=0
        self.foundry=None
        self.factory.had_hammer="mining tools" in self.data.get("done",[])
        self.claimed=None
        if "claim" in self.driver.features: self.factory.claim=self.claim
        self.stew,self.roast=Stew(self),Roast(self)
        self.tier_costs=None
        self.driver.reserved=lambda: [*self.smeltery.positions(),*self.stew.data.get("built",())]
        self.driver.standing=self.standing
        self.factory.shed,self.factory.holdings=self.shed,self.owned
        if {"longmine","loadout"}<=self.driver.features: self.factory.pack,self.factory.unpack=self.pack,self.unpack
        self.factory.remember,self.factory.recall=self.remember,self.recall
        self.factory.failed_ores.update({k:list(v) for k,v in self.data.get("dry",{}).items()})
        self.factory.looked=self.data.get("looked",[])
        self.factory.drained.update({k:list(v) for k,v in self.data.get("drained",{}).items()})
        self.factory.barren.update({k:list(v) for k,v in self.data.get("barren",{}).items()})
        self.factory.forget=self.forget
        self.no_shaft=set()
        self.driver.shafts=self.data.get("shafts",[])
        self.driver.bogs=list(self.data.get("bogs",[]))
        self.driver.mark=lambda spots: self.keep(bogs=spots)
        if "shaft" in self.driver.features: self.factory.descend=self.descend
        self.gathering=False
        self.skipped=set()
        self.idle_note=""  # The last reason for waiting, so that the log has each one once.
        if "longmine" in self.driver.features: self.driver.meanwhile=self.meanwhile
        self.quarrying=False  # Stone is only worth carrying while a platform is being built.
        self.plant=Plant(self)
        self.driver.pour_water=self.plant.wash
        self.driver.leave=self.overdue
        self.driver.refill=self.restock
        if "toggle" in self.driver.features: self.driver.switch=self.switch
        self.driver.feeder=lambda station: self.factory.wake(next((k for k,s in self.factory.stations.items() if isinstance(s,dict) and s.get("pos")==station["pos"]),None),station)
        self.grove=Grove(self)
        self.oven=Oven(self)
        self.works=Works(self)
        self.depot=Depot(self)
        self.bank=Bank(self)
        self.liquids=Liquids(self)
        self.oil=Oil(self)
        self.agenda=Agenda(self)
        self.atlas=Atlas(self.data["world"],":memory:" if type(self.log) is Quiet else self.path.with_name("atlas.db"))
        self.factory.suppliers[CREOSOTE]=self.oven.creosote
        self.factory.farm=self.grove.harvest
        self.factory.quarry=self.cobble
        self.nether=Nether(self)
        self.chief=Chief(self)
        from crew import Crew  # Workers are built on this class.
        self.outposts=Outposts(self)
        self.crew=Crew(self)
        self.factory.helped=self.crew.digs
        self.factory.amounts,self.factory.between=self.chief.amounts,self.rounds
        self.warmed=None
        self.electric=0  # Steam in mB that the electric machines will take in this stage.
        self.rounding=False

    def chart(self,name=None):
        """Bring the map of the base up to date. It only informs decisions, so a problem with it never stops a run."""
        try:
            self.atlas.update(*picture(self))
            if name and name not in self.data.get("done",[]): self.atlas.tell("",f"Finished {name}")
            readings(self)
            state=self.driver.state()
            for pos,block,there in self.atlas.verify(state["nearby"],state["pos"]): print("Expected",block,"at",pos,"but found",there,flush=True)
        except Halt: raise
        except Exception as e: print("The map of the base was not updated.",type(e).__name__,e,flush=True)
        if self.log.desk: self.publish(self.log.desk)

    def publish(self,desk):
        """The same for the people at the website, with every pump."""
        try:
            desk.survey(picture(self)[0])
            for w in self.oil.data.get("wells",{}).values():
                here=(self.oil.data.get("site") or {}).get("pump")==w["pump"]
                desk.rig(w["pump"],"pump",OIL_PUMP,target="oil",state="pumping" if here else "dug, no pump there now",remaining=f"{w['amount']} buckets when found",note="Shaft at "+" ".join(map(str,w["top"])))
            if self.works.done("water line"): desk.rig(self.works.spot((-7,1,-21)),"pump","gtceu:primitive_pump",target="water",state="running",note="For all boilers")
            self.outposts.show()
        except Exception as e: print("The website did not get the map.",type(e).__name__,e,flush=True)

    def keep(self,**values):
        self.data.update(values)
        self.path.parent.mkdir(exist_ok=True)
        temporary=self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data,indent=2))
        fieldbook.swap(temporary,self.path)

    def remember(self,survey):
        """Keep where each ore was seen. Only rough section centers, checked again on arrival."""
        state=self.driver.state()
        fieldbook.record(self.data,"survey",survey,state)
        if survey.get("spots") and state.get("dimension","minecraft:overworld")=="minecraft:overworld":  # Older bridges tell no places to come back to.
            x,_,z=map(int,state["pos"])
            if not any(dist((x,z),p)<16 for p in self.factory.looked): self.factory.looked.append([x,z])
            self.data["looked"]=self.factory.looked
        self.keep()

    def standing(self):
        """Every place the bot works from."""
        places=[self.factory.home]
        for key in ("smeltery","smeltery2","furnace","expansion"):
            row=self.data.get(key) or {}
            places+=[row.get("stand"),row.get("back")]
        places+=[s.get("stand") for s in self.data.get("extra_furnaces",[])]
        places+=self.data.get("annex",{}).values()
        places.append((self.data.get("gate") or {}).get("stand"))
        return [p for p in places if p]

    def forget(self):
        """Surface blocks do not grow back, so a place without them stays that way after a restart. Ore may need a better pick."""
        self.keep(dry={k:v for k,v in self.factory.failed_ores.items() if k in SURFACE},barren=self.factory.barren,drained=self.factory.drained)

    def recall(self,match):
        here=self.driver.state()["pos"]
        return [p for p in fieldbook.destinations(self.data.get("sites",[]),match,here) if dist(p,here[::2])>32]

    @staticmethod
    def chain(stop):
        """What was being made for what when it stopped, from the milestone down to the missing item."""
        rows,step=[],stop.__traceback__
        while step:
            f=step.tb_frame
            if f.f_code.co_name=="ensure" and "key" in f.f_locals: rows.append(f"{f.f_locals.get('count')} {f.f_locals['key'].split(':')[-1]}")
            elif not step.tb_next or f.f_code.co_name!="ensure": rows.append(f"{f.f_code.co_name}:{step.tb_lineno}")
            step=step.tb_next
        return " > ".join(rows)[-400:]

    def notebook(self,stop=None):
        """Write what is known for people to read, and keep the last few stops."""
        if stop:
            try: pos=self.driver.bridge.state().get("pos")
            except OSError: pos=None
            stops=[*self.data.get("stops",[]),dict(action=self.driver.last_action,pos=pos,stage=self.stage,why=str(stop)[:160],chain=self.chain(stop))]
            self.log.event("note",text="Stopped while making "+self.chain(stop))
            self.data["stops"]=stops[-12:]
        self.keep()
        fieldbook.write(self.path.with_name(self.path.stem+"-notebook.md"),self.data)

    def held(self,*items):
        stock=self.factory.stock()
        return all(stock[i] for i in items)

    def base_for(self,item,count=1):
        """The part of the route that an order builds on. A finished tier has machines that the first steps of the route know nothing of."""
        try: return reach(self.factory.graph,item,count)
        except Blocked:
            tier=next((t for t in ("hv","mv","lv") if set(MILESTONES[t])<=set(self.data.get("done",[]))),None)
            if not tier: raise
            return tier

    def armed(self): return bool(self.factory.striker(self.factory.stock())) and self.held(self.factory.shovel)

    def route_items(self):
        """Everything the route makes or uses. Anything else in the bag is only taking up space."""
        graph=self.factory.graph
        goals={**dict.fromkeys([*PICKS[:3],*TOOLKIT,HAMMER,*(h for h in HAMMERS if h in graph.by_item),self.factory.shovel,AXE,BENCH,FURNACE,CHEST,BUCKET,BOILER,COMPRESSOR,BRICKS,PBF,STEEL,LADDER],1)}
        if self.goal: goals[self.goal[0]]=self.goal[1]
        if self.through not in ("iron","tools","steel"):
            goals.update(dict.fromkeys([*STEAM.values(),*MOLDS,CUTTER,CIRCUIT],1))
            for tier in ("lv","mv","hv","hv machines","ae2"):
                if TARGETS.index(tier)<=TARGETS.index(self.through): goals.update(dict.fromkeys(MILESTONES[tier],1))
            goals.update(dict.fromkeys([lines.HP_BOILER,lines.CABLE,lines.TORCH,*lines.MACHINES.values()],1))
            if "liquids" in self.driver.features:
                for name in works.PLANS:
                    if name not in works.LATE or self.beyond("mv"): goals.update(works.parts(name))
                goals.update({"gtceu:coke_oven_bricks":25,"gtceu:coke_oven":1,"gtceu:coke_gem":1,**dict.fromkeys(works.TOOLS,1)})
        wanted={*goals,*NETHER_ITEMS,*BURN,FULL,*METALS,"minecraft:oak_log","gtceu:rubber_log","minecraft:coal","minecraft:redstone","minecraft:diamond"}
        if "grove" in self.driver.features: wanted|=set(SAPLINGS)  # Or they vanish from the books in a chest.
        for job in graph.expand(goals,1,Counter(),{"gtceu:compressor":{},PBF:{},**STEAM},limit=900)["jobs"]:
            wanted|={job["item"],*requirements(graph.by_id[job["recipe"]],Counter())}
        for goal in (*METALS,*GEMS):
            wanted|={i for r in graph.by_item.get(goal,[]) if r["type"]==SMELT
                     for i in r["in"][0]["items"] if refined(i)}
        return wanted

    def look_ahead(self):
        """Raw totals for everything still to do in this tier. Later recipes are too speculative to stock up for."""
        self.crew.sync()
        first,last=TARGETS.index("lv"),TARGETS.index(self.through)
        for horizon in (TARGETS[first:last+1] or [None]):  # Once a tier is done, trips are sized for the next one.
            plan=remaining(self,horizon if horizon in MILESTONES else None)
            if any(n>0 for n in plan["raw"].values()): break
        self.factory.outlook=Counter({k:n for k,n in plan["raw"].items() if n>0})
        for job in plan["jobs"]:
            if job["item"] in METALS: self.factory.outlook[job["item"]]+=job["made"]
        self.factory.planned=Counter()
        for job in plan["jobs"]: self.factory.planned[job["item"]]+=job["made"]
        self.chief.learn(plan)
        self.factory.gross=self.whole_tier()
        self.steel_ahead=sum(j["made"] for j in plan["jobs"] if j["item"]==STEEL)
        self.skipped.clear()

    def beyond(self,tier): return TARGETS.index(self.through)>TARGETS.index(tier)

    def whole_tier(self):
        """Raw totals of all machines up to LV from nothing. A trip for these is worth a full bag."""
        goals=Counter(lines.MACHINES.values())+Counter(MILESTONES["lv"])+Counter({lines.HP_BOILER:3,BRICKS:64,HAMMER:12})
        if "liquids" in self.driver.features:
            for name in works.PLANS.keys()-works.LATE.keys(): goals.update(works.parts(name))
        goals={k:n for k,n in goals.items() if k in self.factory.graph.by_item}
        stations={**self.factory.stations,"gtceu:compressor":{},PBF:{},**STEAM}
        same=[{k:[bool(s.get(i)) if i=="feeder" else s.get(i) for i in ("electric","volts","feeder")] if isinstance(s,dict) else None
               for k,s in stations.items()},goals]
        if not self.tier_costs or self.tier_costs[0]!=same:  # It only changes with a new machine.
            self.tier_costs=same,self.factory.graph.expand(goals,1,Counter(),stations,limit=1800)["raw"]
        return self.tier_costs[1]

    def start_steel(self,stage):
        """A steel ingot takes 90 seconds. Load the furnaces now, so they work while the bot makes everything else."""
        if ":" in stage: self.feed_foundry()

    def feed_foundry(self):
        """Steel is always needed later, so the blast furnaces never stop before there is a good stock of it."""
        if not self.foundry: return
        short=self.chief.steel_goal(self.steel_ahead)-self.owned()[STEEL]
        if short<=0: return
        self.foundry.forecast=short
        # With 483 ingots in stock the bot once left a job three times in a night to mine coal for more.
        self.foundry.top_up(trips=not self.rounding and self.steel_ahead>self.owned()[STEEL])
        self.go_home()

    def rounds(self):
        """Look after what runs by itself, between two parts of a job. Boilers stay hot and blast furnaces full."""
        if self.rounding or self.gathering or self.driver.state().get("dimension","minecraft:overworld")!="minecraft:overworld": return
        now,self.rounding=time.monotonic(),True
        try:
            self.crew.serve()
            if self.foundry and now>=self.foundry.due: self.feed_foundry()
            self.grove.tend()
            self.grove.separate()
            self.oven.tend()
            self.smeltery.collect()
            for cooker in (self.stew,self.roast): cooker.tend()
            coal=sum(self.owned()[k] for k in ("minecraft:coal","gtceu:raw_coal"))
            if (self.electric>=WARM or coal>=48) and not self.oil.packed() and self.plant.powered() and (self.warmed is None or now-self.warmed>240):
                self.plant.keep_warm()
                self.warmed=time.monotonic()
        except Halt: raise
        except Blocked as e:
            print("Round left unfinished.",e,flush=True)
            self.log.event("note",text=f"Round left unfinished. {e}")
        finally: self.rounding=False

    def claim(self,force=False):
        """Collect finished quests. The book pays in ore, ingots and parts that the route needs anyway."""
        if "claim" not in self.driver.features: return
        if not force and self.claimed is not None and time.monotonic()-self.claimed<60: return
        self.claimed=time.monotonic()
        try: result=self.driver.do("claim")
        except Halt: raise
        except Blocked as e:
            print("Quest rewards unavailable.",e,flush=True)
            self.driver.features.discard("claim")
            return
        if result["gained"]: print("Quest rewards",result["gained"],flush=True)
        if result["waiting"]: print(result["waiting"],"rewards wait for bag space",flush=True)
        self.first_quest(result)

    def first_quest(self,result):
        """The base is often built before the book is opened. Its first real quest wants the log and bench again."""
        if self.data.get("first_quest") or "home" not in self.data: return
        quests=[q for q in self.factory.book.quests.values() if BENCH in q["items"] and q["id"] in result["open"]]
        self.keep(first_quest=True)
        if not quests: return
        print("Showing the quest book a bench and six logs",flush=True)
        self.factory.ensure("minecraft:oak_log",6)
        self.factory.ensure(BENCH)
        self.factory.ensure("minecraft:oak_log",6)
        self.claim(force=True)

    def sink(self,top,bottom):
        """Dig a ladder shaft and stand at its bottom. One that is there already is climbed down."""
        if any(s["top"]==top and s["bottom"]==bottom for s in self.driver.shafts):
            self.driver.walk(top,recover=True)
            self.driver.do("return",**dict(zip("xyz",bottom)))
            return
        self.driver.do("loadout")
        for _ in range(3):  # A walk ends on entering the block, and the bot slides on for a moment.
            self.driver.walk(top)
            time.sleep(1)
            if self.driver.state()["pos"][::2]==top[::2]: break
        else: raise Blocked("Could not stand on the column")
        try: self.driver.do("shaft",**dict(zip("xyz",bottom)))
        finally:  # Keep a half finished one too. It is still a way up.
            x,y,z=self.driver.bridge.state().get("pos",top)
            if [x,z]==top[::2] and y<top[1]-3:
                self.driver.shafts.append(dict(top=top,bottom=[x,y,z]))
                self.keep(shafts=self.driver.shafts)

    def descend(self,ore,count,trail):
        """Go down a ladder shaft to deep ore. Falls back to Baritone's own staircase when anything is in the way."""
        spot=self.factory.spots.get(ore)
        if not spot or count<16 or ore in self.no_shaft or LADDER in trail or "shaft" in self.no_shaft: return
        surface=max(self.driver.state()["pos"][1],self.factory.home[1] if self.factory.home else 0)
        down=self.driver.state()["pos"][1]-spot[1]
        if not DEEP<=down<=LONGEST: return  # Already near it, or too deep.
        known=next((s for s in self.driver.shafts if dist(s["bottom"][::2],spot[::2])<=24
                    and abs(s["bottom"][1]-spot[1])<=16),None)
        try:
            if known:
                self.driver.walk(known["top"],recover=True)
                self.driver.do("return",**dict(zip("xyz",known["bottom"])))
                return
            if down>SHORT and "tunnel" in self.driver.features and self.factory.single and self.factory.striker(self.factory.stock()): return
            need=min(LONGEST,surface-spot[1]+8)
            wood=self.factory.graph.expand(LADDER,need,self.factory.stock(),self.factory.stations)
            if wood["unresolved"] or set(+wood["raw"])-{"minecraft:oak_log","gtceu:rubber_log"}:
                self.no_shaft.add("shaft")  # This pack wants more than wood for a ladder.
                return
            self.factory.ensure(LADDER,need,trail)
            self.driver.hop(spot[0],spot[2])
            plan=self.driver.do("probe",x=spot[0],y=spot[1],z=spot[2])
            top,bottom=plan["top"],plan["bottom"]
            bottom[1]=max(bottom[1],top[1]-self.factory.stock()[LADDER])
            if top[1]-bottom[1]<DEEP: raise Blocked("Only a short shaft is safe here")
            self.sink(top,bottom)
        except Halt: raise
        except Blocked as e:
            print("No shaft for",ore,"·",e,flush=True)
            self.log.event("note",text=f"No shaft for {ore}. {e}")
            self.no_shaft.add(ore)

    def meanwhile(self,seconds,product):
        """Do other needed work while a machine runs, then return to it. True when something got done."""
        if self.gathering or seconds<SPARE: return False
        spot,worked=self.driver.state()["pos"],False
        end=min([time.monotonic()+seconds,*self.ends[-1:]])  # Side work of side work also ends when the job at hand is due.
        if end-time.monotonic()<SPARE: return False
        jobs=self.data.get("jobs",[])
        self.keep(jobs=jobs+[dict(product=product,at=spot,due=round(time.time()+seconds))])
        self.ends.append(end)
        try:
            while end-time.monotonic()>=SPARE and self.errand(product,end-time.monotonic()): worked=True
        finally:
            self.ends.pop()
            self.keep(jobs=jobs)
        self.driver.walk(spot,recover=True)
        return worked

    def overdue(self):
        """The job at hand waits for what was only started to fill the time."""
        return self.factory.local and not self.factory.errand and bool(self.ends) and time.monotonic()>=self.ends[-1]

    def errand(self,product,left):
        """One useful job from the material outlook. Smelt what is in the bag first, then fetch more nearby."""
        self.crew.sync()  # What a worker brought can be of use at once.
        factory,stock=self.factory,self.factory.stock()
        def attempt(key,work):
            try:
                if work(): return True
            except Halt: raise
            except Blocked as e:
                print("Left for later.",e,flush=True)
                self.log.event("note",text=f"Left {key} for later. {e}")
            self.skipped.add(key)
            return False
        if factory.collect_left(lambda job: job["ready"]<=time.monotonic()): return True
        # A worker without tools stands still, and the next round can be ten minutes away.
        bender="gtceu:bender"
        if ("tools" not in self.skipped and bender not in factory.running and not any(job["kind"]==bender for job in factory.left.values())
                and self.crew.waiting() and attempt("tools",self.crew.between)): return True
        # The next parts of the job itself come before anything for later.
        if item:=factory.early(product,self.skipped,not self.smeltery.busy,left):
            print("Meanwhile making",item,flush=True)
            self.log.event("note",text="Meanwhile making "+item)
            if attempt(item,lambda: factory.make_early(item)): return True
        if not self.smeltery.busy: self.smeltery.collect()
        if self.smeltery.number and not self.smeltery.busy and not self.data.get("pot"):
            stored=Counter(self.data.get("stored",{}))
            for key in (*METALS,*GEMS):
                if key==product or key in self.skipped or stock[key]>=64: continue
                rows=factory.graph.options(key,stock,factory.stations)
                wanted=64-stock[key]-(stored[key] if key!="minecraft:coal" else 0) if key in GEMS else max(factory.outlook[key],
                    factory.refill(key,stock[key]+stored[key],{i for r in rows if r["type"]==SMELT for i in r["in"][0].get("items",[]) if refined(i)}))
                mined=any(refined(i) for r in rows if r["type"]==SMELT for i in r["in"][0].get("items",[]))
                for r in rows:
                    if r["type"]!=SMELT or len(r["in"])!=1: continue
                    raw=max(r["in"][0]["items"],key=lambda i: stock[i]+stored[i])
                    if raw.endswith("_dust") and mined: continue  # Ground on purpose, for an alloy.
                    ready=min(wanted,POT if key in METALS else 64,(stock[raw]+stored[raw])*output_count(r,key))
                    if ready<6: continue
                    if stored[raw]: self.fetch(raw,ceil(ready/output_count(r,key))-stock[raw])
                    print("Meanwhile smelting",key,flush=True)
                    self.log.event("note",text="Meanwhile smelting "+key)
                    if attempt(key,lambda: self.smeltery.process(r,key,ready,(),leave=True)): return True
                    break
        if factory.idle and (why:="; ".join(f"{k.split(':')[-1]} {v}" for k,v in factory.idle.items()))!=self.idle_note:
            self.idle_note=why
            self.log.event("note",text=f"Nothing to make beside {product.split(':')[-1]} for {left:.0f} s. {why}")
        if left<FETCH: return False
        # A hammer that breaks down there leaves no way back. A new one has to wait, because its machine may be running.
        if factory.fragile() and (factory.single and factory.had_hammer or factory.stock()["minecraft:iron_ingot"]<3): return False
        # Keep room for what the machine returns and for the parts of the current stage.
        self.tidy()
        if self.slots()>24 and not self.depot.done(): return False
        self.go_home()
        rows=[r for r in factory.in_sight(factory.look(),self.owned()) if r[1] not in self.skipped]
        if factory.advisor and factory.advisor.mode in ("jobs","shadow"):
            began=time.monotonic()
            rows=factory.advisor.errands(rows,dict(target=self.through,stage=self.stage,
                waiting_for=product,seconds_left=int(left),inventory=dict(factory.stock())),self.log)
            self.driver.state()  # F8 or a session change while awaiting advice must still stop us.
            if left-(time.monotonic()-began)<FETCH: return False
        for _,key,n in rows:
            if self.crew.digs(key): continue
            def fetch():
                before=factory.stock()
                if key not in GEMS: factory.outlook[key]=max(factory.outlook[key],n)
                factory.gather(key,1,())
                return any(factory.stock()[k]>before[k] for k in (key,GEMS.get(key,key)))
            print("Meanwhile fetching",key,flush=True)
            self.log.event("note",text="Meanwhile fetching "+key)
            parked=self.park()
            if self.slots()>24:
                self.unpark(parked)
                return False
            self.gathering=factory.errand=True
            try: found=attempt(key,fetch)
            finally: self.gathering=factory.errand=False
            self.unpark(parked)
            if found: return True
        return False

    def prepare_stage(self,name):
        """Use one milestone's bill of materials to batch mining and leave spare tools at the base."""
        goals={name:self.goal[1] if self.goal and name==self.goal[0] else 1}
        for kind,machine in STEAM.items():
            if name==machine and kind not in self.data.get("boilers",{}): goals[BOILER]=1
        graph=self.factory.graph
        self.unpack()
        plan=graph.expand(goals,1,self.factory.stock(),self.factory.stations,limit=600)
        self.factory.demand=plan["raw"].copy()
        for job in plan["jobs"]: self.factory.demand[job["item"]]+=job["made"]
        all_inputs=graph.expand(goals,1,Counter(),self.factory.stations,limit=600)
        self.electric=sum(lines.steam_for(graph.by_id[j["recipe"]])*j["batches"] for j in plan["jobs"]
                          if self.factory.stations.get(j["type"],{}).get("electric"))
        active={*goals,*all_inputs["raw"],*all_inputs["tool_estimate"],*BURN,*METALS,
                PICKS[2],PICKS[3],*HAMMERS,self.factory.shovel,AXE,LADDER,BUCKET,FULL,CHEST,STEEL,"minecraft:oak_log","gtceu:rubber_log","minecraft:cobblestone"}
        for job in all_inputs["jobs"]:
            active.update([job["item"],*requirements(graph.by_id[job["recipe"]],Counter())])
        self.idle=self.wanted-active
        self.tidy()

    def restock(self,key,need):
        """Bring back what this runner stored. Ore for a missing metal or gem counts too."""
        self.fetch(key,need-self.factory.stock()[key])
        if (key in METALS or key in GEMS) and self.factory.stock()[key]<need and not self.factory.crowded(): self.smeltery.collect(key)
        for cooker in (self.stew,self.roast):
            if cooker.data.get("key")==key and self.factory.stock()[key]<need and not self.factory.crowded(): cooker.collect(need)
        if key not in METALS and key not in GEMS: return
        for r in self.factory.graph.by_item.get(key,[]):
            if r["type"]!=SMELT: continue
            for raw in r["in"][0].get("items",[]):
                if raw not in self.data.get("stored",{}): continue
                stock=self.factory.stock()
                short=ceil((need-stock[key])/output_count(r,key))-stock[raw]
                if short>0: self.fetch(raw,short)

    def booked(self,item,moved):
        """Write down what went into storage."""
        stored=self.data.get("stored",{})
        stored[item]=stored.get(item,0)+moved
        self.keep(stored=stored)

    def fetch(self,key,need):
        """Retrieve only items stored by this runner, from its own recorded chests."""
        stored=self.data.get("stored",{})
        if self.storing or key not in stored: return
        self.go_home()
        for pos in (*self.crew.crates(),*self.depot.where(key),*self.chests()):  # The crates of the workers have to stay empty.
            if need<=0: break
            view=self.driver.port("inspect",pos,"up")
            if view["block"] not in (CHEST,CRATE,self.depot.data.get("drawer")): raise Halt("Storage chest missing")
            available=sum(s["count"] for s in view["items"] if s["item"]==key and s["extractable"])
            room=64*(35-sum(i["slot"]<36 for i in self.driver.state()["items"]))
            while (count:=min(64,need,stored[key],available,room))>0:
                moved=self.driver.port("extract",pos,"up",item=key,count=count)["moved"]
                need,available,room=need-moved,available-moved,room-moved
                stored[key]-=moved
                self.keep(stored=stored)
                if moved<count:  # The bag had less room than it looked. That is no reason to give up on the rest of the job.
                    self.idle.discard(key)
                    return
        # Whatever is still wanted is not there any more. Someone else took it.
        if need>0 and room>0 or not stored[key]: del stored[key]
        self.keep(stored=stored)
        self.idle.discard(key)

    def chests(self):
        return [p for p in (self.data.get("chest"),*self.data.get("more_chests",[])) if p]

    def owned(self):
        """What is in the bag plus what this runner stored."""
        return self.factory.stock()+Counter(self.data.get("stored",{}))+self.smeltery.cooking()+self.stew.cooking()+self.roast.cooking()

    def shed(self):
        """Trash surplus rock. A mining hammer makes more of it than any chest can hold."""
        if "spent" in self.driver.features:
            for stack in self.driver.state()["items"]:
                if stack["slot"]<36 and spent(stack): self.throw(stack["item"],1)
        if "trash" in self.driver.features:
            for item,n in self.factory.stock().items():
                if item not in TRASH or self.quarrying and item in STONES: continue
                keep=self.cobbles if item=="minecraft:cobblestone" else RUBBLE.get(item,64 if item in self.wanted else SAPLINGS.get(item,0) if "grove" in self.driver.features else 0)
                extra=n-max(keep,self.factory.need[item])
                while extra>=(16 if keep else 1): extra-=self.throw(item,min(64,extra))
            return
        if "discard" not in self.driver.features: return
        for item,n in self.factory.stock().items():
            extra=n-max(RUBBLE.get(item,n),self.factory.need[item])
            while extra>=(16 if RUBBLE.get(item) else 1):
                extra-=self.driver.do("discard",item=item,count=min(64,extra))["discarded"]

    @property
    def cobbles(self):
        """Eight for every furnace that is still to be placed, on top of the usual stack."""
        return 64+8*sum(n-self.smeltery.saved(name).get("built",0) for name,n in self.smeltery.sizes.items())

    def throw(self,item,count):
        """Use the pack's trash can. Without one, plain rock can still be dropped on the ground."""
        try: return self.driver.do("trash",item=item,count=count)["discarded"]
        except Halt: raise
        except Blocked as e:
            if "Nothing to throw away" in str(e): return count  # A tool that broke in the last craft was still on the list.
            if "no trash can" not in str(e): raise
            print("Throwing rock on the ground instead.",e,flush=True)
            self.driver.features.discard("trash")
            return self.driver.do("discard",item=item,count=count)["discarded"] if item in RUBBLE else count

    # The bridge. Swimming between two bases costs seconds on every one of hundreds of trips.

    def bridge(self):
        """Two blocks wide at the height of the platform, from its edge to the first dry ground towards the lawn base."""
        self.go_home()
        plan=self.data.get("bridge")
        if not plan:
            (cx,y,cz),size=self.data["platform"]["corner"],self.data["platform"]["size"]
            hx,_,hz=self.factory.home
            found=[]
            ways=(("east",hx-cx-size+1),("west",cx-hx),("south",hz-cz-size+1),("north",cz-hz))
            for way,run in sorted(ways,key=lambda row: -row[1]):  # Along the longer distance first.
                if run<1 or found: continue
                for row in range(1,size-2):  # The corners carry torches.
                    at={"east":(cx+size,y,cz+row),"west":(cx-1,y,cz+row),"south":(cx+row,y,cz+size),"north":(cx+row,y,cz-1)}[way]
                    start=dict(zip("xyz",at))
                    land=self.driver.do("gaps",**start,count=min(64,run),side=way)["land"]
                    aside=abs(at[2]-hz) if way in ("east","west") else abs(at[0]-hx)
                    if land>=0: found.append((land+aside/2,land,start,way))
            if not found:
                self.log.event("note",text="No place for a bridge between the platform and the base")
                self.keep(bridge=dict(done=True,length=0))
                return
            _,land,start,way=min(found,key=lambda row: row[0])
            plan=dict(start=start,side=way,length=land)
            self.keep(bridge=plan)
        if plan["length"]: self.lay(dict(plan["start"],count=plan["length"],side=plan["side"]),"bridge")
        self.keep(bridge=dict(plan,done=True))
        self.shed()

    # The platform. Mining stone for it is a job of its own.

    def platform(self,size=lines.SIZE):
        """Lay a lit floor for the powered base near the lawn base, one block above the highest ground there."""
        if "raised" not in self.driver.features: raise Blocked("Building a platform needs the updated bridge. Run update-bridge.ps1 first.")
        self.recount()
        self.go_home()
        plan=self.data.get("platform")
        if not plan or plan["size"]<size and not plan.get("done"):
            found=self.driver.do("plot",count=size)
            if not found: raise Blocked(f"No ground without buildings for {size} by {size} within 40 blocks of the base")
            plan=dict(corner=found["corner"],size=size)
            self.keep(platform=plan)
        size=plan["size"]
        if not plan.get("laid"): self.lay(dict(zip("xyz",plan["corner"]),count=size),"platform")
        plan["laid"]=True  # From here on, torches would count as something in the way.
        self.keep(platform=plan)
        self.plant.light(size)
        self.keep(platform=dict(plan,done=True))
        self.shed()

    def lay(self,area,name):
        """Lay rock over an area until nothing is missing. Fetches more when the bag runs out."""
        self.quarrying=True
        try:
            before=None
            for _ in range(40):
                left=self.driver.do("gaps",**area)
                if not left["missing"] and not left["above"]: return
                rock=self.rock()
                short=rock<min(left["missing"],64)
                if before==left and not short:
                    raise Blocked(f"The {name} at {[area[k] for k in 'xyz']} makes no progress. Left {left}")
                # Clear trees first. A bag of rock lays most of a floor, so fetch more only when it is nearly gone.
                if short and (not left["above"] or before==left):
                    before=None
                    self.quarry(min(left["missing"],HAUL)+8-rock)
                    continue
                before=left
                self.go_home()
                self.driver.do("platform",**area)
                self.go_home()
            raise Blocked(f"The {name} is taking too long")
        finally: self.quarrying=False

    def pave(self,areas,name):
        """Lay several floors with the rock of a single trip. One stack took three and a half minutes, most of it on ladders."""
        gaps=[self.driver.do("gaps",**a) for a in areas]
        short=sum(g["missing"] for g in gaps)-self.rock()
        if short>0 and not any(g["above"] for g in gaps):
            self.quarrying=True
            try: self.quarry(min(short+self.rock(),HAUL)+8-self.rock())
            finally: self.quarrying=False
        for a in areas: self.lay(a,name)

    def rock(self):
        stock=self.factory.stock()
        return sum(stock[k] for k in STONES)

    def cobble(self,count):
        """Stone for a recipe. Never from below the platform, where Baritone would find the nearest."""
        if self.quarrying or not self.depot.settled(): return False
        before,self.quarrying=self.rock(),True
        try: self.quarry(max(count,64))
        finally: self.quarrying=False
        return self.rock()>before

    def quarry(self,count):
        """Mine plain stone on purpose, well away from the base so that nothing there loses its ground."""
        factory=self.factory
        if not factory.digger(): factory.ensure(PICKS[1])
        factory.spare((),WORN+count)
        factory.retool()
        self.pack(tuple(STONES))
        x,_,z=factory.home
        corner=self.data["platform"]["corner"]
        # The bottom of an own ladder shaft is dry rock below every river. Open ground can turn out to be a lake.
        # One next to the base is the best of all when it goes far below everything that stands there.
        shafts=[s for s in self.driver.shafts if dist(s["bottom"][::2],(x,z))<=96 and (factory.home[1]-s["bottom"][1]>=20
                or min(dist(s["bottom"][::2],(x,z)),dist(s["bottom"][::2],corner[::2]))>=24)]
        spots=[*sorted(shafts,key=lambda s: dist(s["top"][::2],(x,z))),
               *sorted(((x+dx,z+dz) for dx,dz in ((56,0),(0,56),(-56,0),(0,-56))),key=lambda p: -dist(p,corner[::2]))]
        spent=self.data.get("quarried",[])  # Places that gave nothing.
        reason=""
        print("Quarrying",count,"stone",flush=True)
        for spot in spots:
            mark=list(spot["top"]) if isinstance(spot,dict) else list(spot)
            if mark in spent: continue
            before=self.rock()
            try:
                if isinstance(spot,dict):
                    self.driver.hop(*spot["top"][::2])
                    self.driver.walk(spot["top"],recover=True)
                    self.driver.do("loadout")
                    self.driver.do("return",**dict(zip("xyz",spot["bottom"])))
                else:
                    self.driver.hop(*spot)
                    self.driver.do("loadout")
                factory.dig("minecraft:stone",count,set(STONES),True)
            except Halt: raise
            except Blocked as e: reason=str(e)
            if self.rock()>before: break
            spent=[*spent,mark]
            self.keep(quarried=spent)
            self.go_home()
        else: raise Blocked("No quarry near the base gives stone. "+reason)
        self.go_home()

    def tidy(self,away=False,trail=()):
        """Put junk in a chest at the base before the bag fills. Unwanted drops would otherwise block pickup."""
        self.shed()
        used=sum(i["slot"]<36 for i in self.driver.state()["items"])
        roomy="longmine" in self.driver.features  # Long trips need more free slots at the start.
        home=getattr(self.factory,"home",None)
        far=away and roomy and home and dist(self.driver.state()["pos"],home)>REMOTE  # Going home and back costs minutes.
        if self.storing or used<(31 if far else 24 if roomy else 28 if away else 22) or not self.factory.digger(3) and not self.depot.done(): return
        # Neither goes into a chest. 1000 mB in a cell passed for 16 slots of rubbish, and the bag stayed full.
        stock=Counter({i:n for i,n in self.factory.stock().items() if i[0]!="~" and not burns(i)})
        trail=(*trail,*self.oil.kept)  # The pump once went back into the chest, and the bot left without it.
        # Some dirt is kept for climbing out of holes.
        junk={i:n-16*(i=="minecraft:dirt") for i,n in stock.items()
              if (i not in self.wanted or i in self.idle) and i not in trail}
        # Raw ore for later stages is only in the way until a furnace is free. ensure() fetches it back.
        if roomy:
            busy={*trail,*(i for k in trail for r in self.factory.graph.by_item.get(k,[]) if r["type"]==SMELT
                           for i in r["in"][0].get("items",[]))}
            junk.update({i:n for i,n in stock.items() if refined(i) and i not in busy})
        junk={i:n for i,n in junk.items() if n>0}
        if roomy and away and not self.gathering:  # An errand has to bring back what the machine's owner had.
            # Useful things fill a bag too. Anything put away here is fetched again by ensure().
            slots=used-sum(ceil(n/64) for n in junk.values())
            least=1 if self.factory.crowded() else 32  # Small stacks only when nothing else fits.
            tools={*PICKS,SHOVEL,self.factory.shovel,*HAMMERS,AXE,LADDER}
            for item,n in sorted(stock.items(),key=lambda kv: -kv[1]):
                if slots<=22: break
                if n<least or item in junk or item in trail or item in RUBBLE: continue
                if item.endswith(TOOLS) or item in tools: continue
                junk[item]=n
                slots-=ceil(n/64)
        self.store(junk)

    def slots(self): return sum(i["slot"]<36 for i in self.driver.state()["items"])

    def park(self):
        """Leave the parts of the job in the drawers during a trip. With them in the bag, it was full after a dozen ores."""
        if not self.depot.done() or self.slots()<=PARK: return {}
        before=self.factory.stock()
        self.pack(())
        if self.factory.crowded():  # Seven hammers and three spades came along to the trees.
            extra={i:n-1 for i,n in self.factory.stock().items() if n>1 and i in (*HAMMERS,self.factory.shovel,LADDER)}
            if extra: self.store(extra)
        return dict(before-self.factory.stock())

    def unpark(self,parked):
        """Back in the bag comes exactly what was there. The ore makes room for it."""
        if not parked: return
        if self.slots()+len(parked)>32: self.store({i:n for i,n in self.factory.stock().items() if refined(i)})
        for item,n in parked.items(): self.fetch(item,n-self.factory.stock()[item])

    def pack(self,trail):
        """Before a haul, leave crafting tools and clutter at the base so that the bag is free for ore."""
        if self.storing or self.gathering or not self.data.get("home"): return
        keep={*HAMMERS,self.factory.shovel,PICKS[2],PICKS[3],AXE,LADDER,"minecraft:oak_log","gtceu:rubber_log","minecraft:dirt","minecraft:cobblestone",*BURN,*trail}
        if not self.factory.digger(3): keep|=set(PICKS)
        spare={i:n for i,n in self.factory.stock().items() if i not in keep and i not in METALS}
        if len(spare)>=4: self.store(spare)

    def unpack(self):
        """Bring the crafting tools back before the next recipe."""
        tools=[i for i,n in self.data.get("stored",{}).items() if n and i.endswith(TOOLS) and i not in HAMMERS and i in self.wanted]
        if self.storing or not tools: return
        self.go_home()
        if self.factory.crowded(): self.tidy(True)
        for item in tools:
            if not self.factory.stock()[item]: self.fetch(item,1)

    def store(self,junk):
        """Put these in the chests at the base. Anything on the route is written down and can be fetched again."""
        junk={i:n for i,n in junk.items() if i[0]!="~" and not burns(i)}  # Full cells stay in the bag, hot ingots in the furnace.
        if not junk: return
        self.storing=True
        try:
            self.go_home()
            if not self.chests(): self.add_chest()
            queue,left=self.chests(),Counter()
            self.keep(uncounted=True)
            for item,n in junk.items():
                n=min(n,self.factory.stock()[item])
                n-=self.depot.put(item,n)
                while n>0:
                    try: moved=self.driver.port("insert",queue[0],"up",item=item,count=min(64,n))["moved"]
                    except Halt: raise
                    except Blocked:  # Full, or gone. A tool that just wore out can still be on the list of the bag.
                        view=self.driver.port("inspect",queue[0],"up")
                        if view["block"] not in (CHEST,CRATE): raise Halt("Storage chest missing")
                        if self.factory.stock()[item]<n:
                            n=self.factory.stock()[item]
                            continue
                        if len(view["items"])<view.get("slots",0): break  # There is room, so it is this item. It stays in the bag.
                        moved=0
                    if moved<=0:
                        queue.pop(0)
                        if not queue: queue=self.purge()
                        if queue: continue
                        left[item]=n
                        queue=self.chests()[-1:]
                        break  # Other things may still fit in a drawer.
                    self.booked(item,moved)
                    n-=moved
            self.keep(uncounted=False)
            if left and not self.expanding:
                # Not before this is over. Nothing can be fetched while things are being stored, and a trip needs an empty bag.
                self.storing,self.expanding=False,True
                try:
                    try: made=self.squeeze()
                    except Halt: raise
                    except Blocked as e: made=print("Could not press the ore.",e,flush=True)
                    made or self.add_chest()
                finally: self.expanding=False
                self.store({i:min(n,self.factory.stock()[i]) for i,n in left.items() if self.factory.stock()[i]})
        except Halt: raise
        except Blocked as e: print("Could not store everything.",e,flush=True)
        finally: self.storing=False

    def purge(self):
        """Throw away worthless things that ended up in the chests. Returns the chests that have room again."""
        if "trash" not in self.driver.features: return []
        cleaned=[]
        for pos in self.chests():
            for i in self.driver.port("inspect",pos,"up")["items"]:
                item=i["item"]
                if item not in TRASH or item in self.wanted or not i["extractable"]: continue
                if sum(s["slot"]<36 for s in self.driver.state()["items"])>=36: return cleaned
                left=i["count"]
                try:
                    while left>0:
                        moved=self.driver.port("extract",pos,"up",item=item,count=min(64,left))["moved"]
                        if self.throw(item,moved)<moved: return cleaned
                        left-=moved
                except Halt: raise
                except Blocked as e:  # An older server has a shorter list.
                    print("Could not throw away",item,"·",e,flush=True)
                    return cleaned
                if pos not in cleaned: cleaned.append(pos)
        return cleaned

    def recount(self):
        """A stop between moving an item and writing it down leaves the list wrong. Look in the chests."""
        if not self.data.get("uncounted"): return
        self.go_home()
        import crew
        stored=Counter(self.depot.count())  # Everything. A part that is no longer on the list would be made again.
        for pos in self.chests():
            for i in self.driver.port("inspect",pos,"up")["items"]:
                stored[i["item"]]+=i["count"]
        for pos in self.crew.crates():
            for i in self.driver.port("inspect",pos,"up")["items"]:
                if not crew.tool(i["item"]): stored[i["item"]]+=i["count"]
        self.crew.counted()
        self.keep(stored=dict(stored),uncounted=False)

    def presses(self):
        """Raw ore that no staple is made of, with the recipe that turns nine into a block. Only where the block gives all nine back."""
        from crew import forms
        graph=self.factory.graph
        staples={i for k in (*METALS,*GEMS) for i in forms(graph,k)}
        found={}
        for block,rows in graph.by_item.items():
            raw=block.removesuffix("_block")
            if raw==block or not refined(raw) or raw in staples: continue
            r=next((r for r in rows if r["type"]==CRAFT and requirements(r,Counter({raw:9}))=={raw:9}),None)
            if r and any(r2["type"]==CRAFT and requirements(r2,Counter({block:1}))=={block:1} for r2 in graph.by_item.get(raw,[])): found[raw]=r["id"]
        return found

    def squeeze(self):
        """Raw ore that no staple is made of goes into blocks, nine in one. Nothing is lost, and the crates have room again.
        1500 graphite from the coal veins had taken 24 slots, and with a full bag the bot could not even take out copper for a new crate."""
        stored,presses,did=self.data.get("stored",{}),self.presses(),False
        for raw,n in sorted(stored.items(),key=lambda kv: -kv[1]):
            if n<PRESSED: break
            if raw not in presses: continue
            block=raw+"_block"
            # Two stacks stay loose, or a plan that needs some would send the bot to a mine.
            while (left:=self.data["stored"].get(raw,0)-LOOSE)>=9 and (free:=34-self.slots())>0:
                self.fetch(raw,min(left,64*free,448))
                self.go_home()
                while (k:=self.factory.stock()[raw]//9): self.driver.do("craft",recipe=presses[raw],count=min(7,k))
                if not (n:=self.factory.stock()[block]): break
                self.storing=False
                self.store({block:n,raw:self.factory.stock()[raw]})
                did=True
        return did

    def add_chest(self):
        """Place another chest beside the base. Two next to each other join, which only adds room."""
        spot=self.depot.spare_chest() if self.depot.settled() else None
        if len(self.chests())>=CHESTS and not spot: raise Blocked("Storage full")
        self.factory.ensure(CRATE if spot else CHEST)
        self.go_home()
        known=self.chests()
        if spot: pos=self.driver.do("place",item=CRATE,**dict(zip("xyz",spot))).get("pos",spot)
        else: pos=not known and self.driver.station(CHEST) or self.driver.build(CHEST)
        self.keep(**({"more_chests":[*known[1:],pos]} if known else {"chest":pos}))
        return pos

    def stages(self):
        route=self.route()
        if not self.goal: return route
        item,count=self.goal
        # Something the route makes anyway can be needed more than once.
        return [s for s in route if s[0]!=item]+[
            (item,lambda: self.factory.stock()[item]>=count,lambda: (self.factory.batch if self.factory.unpack else self.factory.bulk)({item:count}))]

    def route(self):
        done=self.data.get("done",[])
        stages=[
            ("base",lambda: "home" in self.data,self.base),
            ("iron pickaxe",lambda: bool(self.factory.digger(3)),lambda: self.factory.digger(3) or self.factory.ensure(PICKS[2])),  # A new hammer may just have been made.
            ("mining tools",lambda: self.armed() or "mining tools" in done and "loadout" not in self.driver.features,
                lambda: self.factory.bulk({HAMMER:1,self.factory.shovel:1})),
            ("axe",lambda: self.held(AXE) or "axe" in done or "axe" not in self.driver.features,
                lambda: self.factory.bulk({AXE:1})),
            ("hand tools",lambda: self.held(*TOOLKIT) or "hand tools" in done,
                lambda: self.factory.bulk(dict.fromkeys(TOOLKIT,1))),
            ("bronze machines",lambda: "bronze machines" in done or self.held(BOILER,COMPRESSOR),
                lambda: self.factory.bulk({BOILER:1,COMPRESSOR:1})),
            ("steam",lambda: "gtceu:compressor" in self.data.get("stations",{}),self.steam),
            ("firebricks",lambda: "firebricks" in done or self.held(PBF) and self.factory.stock()[BRICKS]>=32,
                self.firebricks),
            ("blast furnace",lambda: PBF in self.data.get("stations",{}),self.blast_furnace),
            ("steel",self.steel_ready,self.make_steel),
        ]
        if self.through=="iron": return stages[:2]
        if self.through=="tools": return stages[:5]
        if self.through=="steel": return stages
        def product(item):
            def ready():
                return self.held(item) or item in done or bool(self.driver.station(item))
            # Every part at once needs a bag that empties itself on the way.
            make=self.factory.batch if self.factory.unpack else None
            return item,ready,(lambda: make({item:1})) if make else lambda: self.factory.ensure(item)
        for kind,block in STEAM.items():
            if kind=="gtceu:extractor": stages.append(product(MOLDS[0]))  # Glass block for the extractor.
            stages.append((block,lambda k=kind: k in self.factory.stations,lambda k=kind: self.add_steam(k)))
        if self.through=="steam": return stages
        stages.extend(product(i) for i in (CUTTER,*MOLDS[1:],CIRCUIT))
        if self.through=="circuit": return stages
        for tier in ("lv","mv","hv","hv machines","ae2"):
            # The circuits of this tier were made already when their assembler stands.
            if tier=="mv" and "well" in self.driver.features and self.plant.ready("gtceu:circuit_assembler"): stages.extend(self.oil_stages())
            for i in MILESTONES[tier]:
                if i==CIRCUIT or i==lines.MACHINES["gtceu:macerator"] and "plant" in self.driver.features: continue
                stages.append(product(i))
                if i==works.EBF:  # Also there when it already stands in its line.
                    stages[-1]=(i,lambda ready=stages[-1][1]: ready() or self.works.done("blast furnace power"),stages[-1][2])
                if i==lines.TURBINE and "plant" in self.driver.features: stages.extend(self.powered_stages())
                if i=="gtceu:good_electronic_circuit" and "liquids" in self.driver.features: stages.append(self.circuit_stage())
                if i=="gtceu:good_electronic_circuit" and "well" in self.driver.features: stages.extend(self.oil_stages())
            if tier=="ae2" and "plant" in self.driver.features:
                stages.append(("ae2 network",lambda: "network" in self.plant.data,self.plant.network))
            if tier==self.through: break
        return stages

    def powered_stages(self):
        """The lawn was good enough for steam. From the first turbine on, machines stand on stone."""
        yield "platform",lambda: self.data.get("platform",{}).get("done",False),self.platform
        if "anchor" in self.driver.features: yield "loaded base",self.agenda.anchored,self.agenda.anchor
        if "bridge" in self.driver.features:
            yield "bridge",lambda: self.data.get("bridge",{}).get("done",False),self.bridge
        yield "power",self.plant.powered,self.plant.build_power
        if "unbuild" in self.driver.features:  # Before more machines, because every one of them needs both all the time.
            yield "platform home",self.depot.done,self.depot.build
            yield "blast furnace quad",self.bank.done,self.bank.build
        for kind,block in ((k,lines.MACHINES[k]) for k in lines.in_order(self.data.get("plant",{}).get("machines",{}))):
            yield block,lambda k=kind: self.plant.ready(k),lambda k=kind,b=block: self.plant.add_machine(k,b)
            if kind=="gtceu:centrifuge" and "liquids" in self.driver.features: yield from self.agenda.stages(EARLY)
        if "liquids" in self.driver.features:
            yield from self.agenda.stages()

    def circuit_stage(self,kind="gtceu:circuit_assembler"):
        """Right after the first MV circuits (fixed rule), because every later circuit then costs about half. Without a way to its parts the rest goes on."""
        block,tried=lines.LATER[kind],[]
        def build():
            try: self.plant.add_machine(kind,block)
            except Halt: raise
            except Blocked as e:
                tried.append(str(e))
                print("Circuit assembler later.",e,flush=True)
                self.log.event("note",text=f"Circuit assembler later. {e}")
        return block.split(":")[1],lambda: self.plant.ready(kind) or bool(tried),build

    def oil_stages(self):
        """Oil power comes right after the MV circuits. On steam the first 30 aluminium alone take 800 coal,
        with oil less than one drum. Without a way to it the rest goes on with steam."""
        tried=[]
        def attempt(name,work):
            def go():
                for n in range(3):  # Something small may fail once. The next try goes on where it stopped.
                    if tried: return
                    try: return work()
                    except Halt: raise
                    except Blocked as e:
                        if n==2: tried.append(name)
                        print("Oil power later." if n==2 else "Once more.",e,flush=True)
                        self.log.event("note",text=f"{name} {'later' if n==2 else 'once more'}. {e}")
            return go
        yield "oil turbines",lambda: self.works.done("oil turbines") or bool(tried),attempt("oil turbines",lambda: self.works.build("oil turbines"))
        yield "oil power",lambda: self.oil.done() or bool(tried),attempt("oil power",self.oil.work)
        yield "row turbines",lambda: self.works.done("row turbines") or not self.oil.done() or bool(tried),attempt("row turbines",lambda: self.works.build("row turbines"))
        yield "clean naphtha",lambda: self.oil.data.get("clean") or not self.oil.done() or bool(tried),attempt("clean naphtha",self.oil.purify)
        yield "furnace cables",lambda: self.works.done("furnace cables") or not self.oil.data.get("clean") or bool(tried),attempt("furnace cables",lambda: self.works.build("furnace cables"))
        yield "closer generators",lambda: self.works.done("closer generators") or not self.works.done("furnace cables") or bool(tried),attempt("closer generators",lambda: self.works.build("closer generators"))
        yield "hatch cables",lambda: self.works.done("hatch cables") or not self.works.done("closer generators") or bool(tried),attempt("hatch cables",lambda: self.works.build("hatch cables"))
        yield "old steam line",lambda: self.works.done("old steam line") or not self.works.done("closer generators") or bool(tried),attempt("old steam line",lambda: self.works.build("old steam line"))
        yield "row generators",lambda: self.works.done("row generators") or not self.oil.data.get("clean") or bool(tried),attempt("row generators",lambda: self.works.build("row generators"))

    def steel_ready(self):
        # A previous stock milestone can have been consumed by later crafts. An old boolean is not a quantity.
        return self.factory.stock()[STEEL]>=self.steel or (
            self.through!="steel" and self.data.get("steel_target",0)>=self.steel)

    def run(self):
        if self.data.get("gate",{}).get("far"): self.nether.homeward()  # A pause can end on the other side.
        self.exhume()
        self.warm()
        self.smeltery.recover()
        self.recount()
        if self.depot.settled() and self.data["depot"].get("old_chests"): self.depot.carry()  # Until then nobody knows what is in them.
        if self.bank.moving(): self.bank.build()  # The old blast furnaces are gone already.
        self.claim(force=True)
        if "liquids" in self.driver.features and self.plant.powered(): self.agenda.plan()
        self.chart()
        for name,done,work in self.stages():
            self.stage=name
            if name=="steel" and self.max_blast:
                # After a restart no stage has forecast the materials yet, and trips would be tiny.
                if not self.factory.outlook: self.look_ahead()
                self.start_foundry()
            if not done():
                print("Stage",name,flush=True)
                self.log.event("stage",name=name)
                if ":" in name: self.prepare_stage(name)
                started=time.monotonic()
                self.claim(force=True)
                self.factory.need.clear()
                self.look_ahead()
                self.renew(name)
                self.start_steel(name)
                self.crew.serve()  # The first round can be many minutes away.
                self.grove.scout()
                self.grove.tend()
                work()
                if name in ("firebricks","blast furnace"):
                    self.keep(furnace_seconds=self.data.get("furnace_seconds",0)+time.monotonic()-started)
                if not done(): raise Blocked("Stage finished without its result. Check "+name)
            self.chart(name)
            if name=="steel" and self.data.get("steel_target",0)<self.steel:
                self.keep(steel_target=self.steel)
            # Record it even when already done. Later stages use up what this one made.
            finished=self.data.get("done",[])
            if name not in finished: self.keep(done=finished+[name])
            self.log.event("done",name=name)
            self.factory.had_hammer|=name=="mining tools"
        self.claim(force=True)

    def exhume(self):
        """Get the items back after a death. The graves mod keeps them where the player died."""
        grave=self.driver.state().get("death")
        if "dive" not in self.driver.features or not grave or grave in self.data.get("graves",[]): return
        # Remember it first. Two deaths at the same grave are worse than the loss.
        self.keep(graves=[*self.data.get("graves",[]),grave][-10:])
        print("Fetching the grave at",grave,flush=True)
        self.log.event("note",text=f"Died at {grave}. Fetching the items")
        x,y,z=grave
        for there in (lambda: self.driver.hop(x,z),lambda: self.driver.walk(grave,recover=True)):
            try: there()
            except Halt: raise
            except Blocked as e: print("Trying from here.",e,flush=True)
            for _ in range(2):
                try:
                    self.driver.do("dive",x=x,y=y,z=z)
                    return self.quench()
                except Halt: raise
                except Blocked as e:
                    print("Grave not reached.",e,flush=True)
                    if "air" not in str(e): break
                    time.sleep(6)
        self.log.event("note",text="Gave up on the grave")
        # A lake on the way is no danger at the grave. It may go again on the next trip, but not for ever.
        here=self.driver.state()["pos"]
        far=max(abs(here[0]-x),abs(here[2]-z))>48
        tries=self.data["tries"]+1 if self.data.get("lost")==grave else 1
        if far and tries<3: self.keep(graves=[g for g in self.data["graves"] if g!=grave],lost=grave,tries=tries)

    def warm(self):
        """Hot ingots that lie in a machine that cannot cool them. Written down as [position, side, item, stand]."""
        for pos,side,item,stand in self.data.get("warm",[]):
            self.driver.walk(stand,recover=True)
            self.driver.take(pos,side,item,0)
        if self.data.get("warm"): self.keep(warm=[])

    def quench(self):
        """Hot ingots out of a grave go into the bath at once. They killed the bot, and they would do it again."""
        hot={i:n for i,n in bag(self.driver.state()).items() if burns(i)}
        bath=self.factory.stations.get("gtceu:chemical_bath")
        if not hot or not bath: return
        cools=[r for r in self.factory.graph.by_id.values() if r["type"]=="gtceu:chemical_bath" and any(i in hot for p in r["in"] for i in p.get("items",()))]
        bath=strong(bath,max((e.get("eu",0) for r in cools for e in r.get("tickIn",[])),default=0))  # In a bath that is too weak they just lie there.
        self.driver.walk(bath["stand"],recover=True)
        for item,n in hot.items(): self.driver.port("insert",bath["pos"],bath.get("input","up"),item=item,count=min(64,n))
        self.plant.wash(bath,min(8000,100*sum(hot.values())))

    def renew(self,stage):
        """Tools break in the middle of the route. Replace the mining hammer and shovel before the next stage."""
        if stage=="mining tools" or not self.factory.had_hammer or "loadout" not in self.driver.features: return
        if self.armed(): return
        print("Replacing worn out mining tools",flush=True)
        self.log.event("note",text="Replacing worn out mining tools")
        self.factory.bulk({self.factory.hammer:1,self.factory.shovel:1})

    # Stages

    def base(self):
        factory=self.factory
        if not factory.digger():
            factory.ensure(PICKS[0])
        factory.workstation(BENCH,())
        if not factory.digger(2):
            factory.ensure(PICKS[1])
        factory.workstation(FURNACE,())
        self.keep(home=factory.home)

    def go_home(self):
        if self.data.get("gate",{}).get("far"): self.nether.homeward()
        self.driver.walk(self.factory.home,recover=True)
        self.crew.sync()  # It passes here about once a minute. A worker that unloads waits for the board to change.

    def water(self,count):
        if count>BUCKETS: raise Blocked("Collect water in batches of two buckets")
        self.factory.ensure(BUCKET,count-self.factory.stock()[FULL])
        self.go_home()
        self.driver.draw(count-self.factory.stock()[FULL])
        self.go_home()

    def register_steam(self,kind):
        self.factory.prepare[kind]=lambda recipe,n:self.raise_steam(recipe,n,kind)

    def post(self,boiler):
        """Where to stand for a boiler. The ones that did not fit at home have a spot of their own."""
        kind=next((k for k,pos in self.data.get("boilers",{}).items() if pos==boiler),None)
        return self.data.get("annex",{}).get(kind,self.data.get("lawn") or self.factory.home)

    def annex(self,kind,nearby):
        """Home is built up. Use a spot that already serves another boiler, or the nearest flat one."""
        reason=""
        known=[]
        for stand in self.data.get("annex",{}).values():
            if stand not in known: known.append(stand)
        for stand in (*known,None):
            if stand is None:
                self.go_home()
                site=self.site()
                if not site: break
                stand=site["stand"]
            self.driver.walk(stand,recover=True)
            self.keep(placing=dict(kind=kind,before=nearby(),stand=stand),annex={**self.data.get("annex",{}),kind:stand})
            try: return self.driver.build(BOILER)
            except Halt: raise
            except Blocked as e: reason=str(e)
            self.keep(annex={k:v for k,v in self.data["annex"].items() if k!=kind})
        raise Blocked("No room for another boiler near the base. "+reason)

    def add_steam(self,kind):
        """A dedicated boiler below each workstation avoids sharing steam with an idle machine."""
        if not self.driver.updated: raise Blocked("Update the bridge before adding steam machines")
        machine=STEAM[kind]
        self.go_home()
        boilers=dict(self.data.get("boilers",{}))
        if not self.driver.station(machine):
            # Work out the whole total first. Part by part means a new smelt for every ingot or two of bronze.
            # A boiler can stand already when the last run ended before saving it.
            self.factory.batch({**({} if kind in boilers or self.data.get("placing") else {BOILER:1}),machine:1})
        if kind not in boilers:
            def nearby():
                return [r["pos"] for r in self.driver.state()["nearby"] if r["block"]==BOILER]
            pending=self.data.get("placing")
            if pending and pending["kind"]!=kind: raise Blocked("Check pending boiler placement first")
            if pending and pending.get("stand"): self.driver.walk(pending["stand"],recover=True)
            placed=[p for p in nearby() if p not in pending["before"]] if pending else []
            if len(placed)>1: raise Blocked("Multiple new boilers nearby. Check the saved layout.")
            if not placed:
                self.factory.ensure(BOILER)
                self.go_home()
                self.keep(placing=dict(kind=kind,before=nearby()))
            if placed: boilers[kind]=placed[0]
            else:
                try: boilers[kind]=self.driver.build(BOILER)
                except Halt: raise
                except Blocked as e:
                    if "No clear supported site" not in str(e): raise
                    boilers[kind]=self.annex(kind,nearby)
            self.keep(boilers=boilers,placing=None)
        boiler=boilers[kind]
        self.refill(4000,boiler)
        stand=self.post(boiler)
        above=[boiler[0],boiler[1]+1,boiler[2]]
        if self.driver.station(machine)!=above:
            self.factory.ensure(machine)
            self.driver.walk(stand,recover=True)
            self.driver.do("place",item=machine,**dict(zip("xyz",above)))
        view=self.driver.port("inspect",above,"up")
        if view["block"]!=machine: raise Halt("Unexpected steam workstation")
        station=dict(block=machine,pos=above,own=True,mixed=True,batch=4,slow=2,
                     molds=kind=="gtceu:alloy_smelter")
        if stand!=self.factory.home or self.data.get("lawn"): station["stand"]=stand
        self.factory.stations[kind]=station
        self.keep(stations={**self.data.get("stations",{}),kind:station})
        self.register_steam(kind)

    def steam(self):
        """Boiler below, compressor on top. The boiler pushes steam upwards by itself."""
        if not self.driver.updated: raise Blocked("The boiler needs the updated bridge. Run update-bridge.ps1 first.")
        self.factory.bulk({BUCKET:max(0,BUCKETS-self.factory.stock()[FULL])})
        self.go_home()
        if "boiler" not in self.data:
            # A pause can land between placing and saving, so look before building.
            self.keep(boiler=self.driver.station(BOILER) or self.driver.build(BOILER))
        self.refill(4000)
        above=[self.data["boiler"][0],self.data["boiler"][1]+1,self.data["boiler"][2]]
        self.go_home()
        if self.driver.station(COMPRESSOR)!=above:
            self.driver.do("place",item=COMPRESSOR,**dict(zip("xyz",above)))
        station=dict(block=COMPRESSOR,pos=above,own=True,mixed=True,batch=8,slow=2)
        self.factory.stations["gtceu:compressor"]=station
        self.keep(stations={**self.data.get("stations",{}),"gtceu:compressor":station})

    def tanks(self,pos):
        view=self.driver.port("inspect",pos,"up")
        return {t["fluid"]:t["amount"] for t in view["tanks"]},view

    def boiler(self,pos=None):
        pos=pos or self.data["boiler"]
        self.driver.walk(self.post(pos),recover=True)
        tanks,view=self.tanks(pos)
        if view["block"]!=BOILER: raise Halt("Boiler missing at "+str(pos))
        fuel=sum(i["count"] for i in view["items"] if i["item"] in ("minecraft:coal","minecraft:charcoal"))
        return tanks.get("minecraft:water",0),fuel,int(view.get("getCurrentTemperature",999)),view.get("getStatus")

    def refill(self,target,pos=None):
        pos=pos or self.data["boiler"]
        while (level:=self.boiler(pos))[0]<target:
            stock=self.factory.stock()
            if not stock[FULL]:
                self.factory.ensure(BUCKET)
                self.driver.draw(self.factory.stock()[BUCKET])
                level=self.boiler(pos)
            if level[0]==0 and level[2]>=90:
                raise Blocked("The boiler is dry and hot. Water would make it explode. Wait until it cools down.")
            self.driver.port("fill",pos,"up",item=FULL)

    def raise_steam(self,recipe,batches,kind="gtceu:compressor"):
        """Feed the paired boiler and check the steam buffer before and during processing."""
        per=recipe["ticks"]*2*max([e.get("eu",0) for e in recipe.get("tickIn",[])],default=0)
        # A machine that runs dry starts the batch again from the beginning, so all it takes has to be there before.
        need=min(15000,ceil(batches*max(per,self.factory.drain(recipe)))+300)
        boiler=self.data["boiler"] if kind=="gtceu:compressor" else self.data["boilers"][kind]
        pos=self.factory.stations[kind]["pos"]
        self.driver.walk(self.post(boiler),recover=True)
        deadline=time.monotonic()+1500
        while True:
            tanks,view=self.tanks(pos)
            have,status,on=tanks.get("gtceu:steam",0),view.get("getStatus"),view.get("isWorkingEnabled")!="false"
            if have>=need: break
            if status=="WAITING" and on and "toggle" in self.driver.features:
                # It lost its progress and would burn whatever comes in on the first part of the batch, again and again.
                self.switch(pos,self.post(boiler),False)
                self.log.event("note",text=f"Paused the starved {view['block']} until it has {need} mB of steam")
            if time.monotonic()>deadline: raise Blocked(f"Only {have} of {need} mB steam after 25 minutes")
            water,fuel,*_=self.boiler(boiler)
            if water<COOLING+PER_FUEL*(LOAD+1):
                self.refill(4000,boiler)
                continue
            if fuel<2:
                stock=self.factory.stock()
                item=next((f for f in ("minecraft:coal","minecraft:charcoal") if stock[f]),None)
                if not item:
                    self.coal(8)
                    self.driver.walk(self.post(boiler),recover=True)
                    continue
                # What burns and waits stays inside the water reserve even if this script stops. A cold boiler takes minutes to heat.
                self.driver.port("insert",boiler,"up",item=item,count=min(LOAD-fuel,stock[item]))
            if status=="WORKING": break  # It has what it needs. Only the fire had to be looked after.
            if self.driver.meanwhile:
                began=time.monotonic()
                # This boiler has nothing to do with the turbines, so electric machines may run. It makes 5 mB a tick.
                worked=self.meanwhile(max(60,min(240,(need-have)//100)),"small boiler")
                deadline+=time.monotonic()-began
                if worked: continue
            for _ in range(5):
                time.sleep(2)
                self.driver.state()
        if not on: self.switch(pos,self.post(boiler))

    def switch(self,pos,stand,on=True):
        """A machine that finds no power five times in a row switches itself off for good. Only a soft mallet starts it again."""
        if not self.factory.stock()[MALLET]: self.factory.ensure(MALLET)
        self.driver.walk(stand,recover=True)
        self.driver.do("toggle",**dict(zip("xyz",pos)),count=int(on))

    def coal(self,count):
        """This pack has no furnace recipe for charcoal, so the boiler and steel both wait for real coal."""
        have=self.factory.stock()
        if have["minecraft:charcoal"]>=count: return
        if have["minecraft:coal"]<count:
            # The bank next door is done long before a single furnace, and the side work ends sooner this way.
            if self.smeltery.busy=="minecraft:coal": raise Blocked("The coal is still in the furnaces")
            # The boilers ask again and again. All furnaces together cook this much in a minute.
            count=max(count,have["minecraft:coal"]+min(COAL_LOT,2*self.owned()["gtceu:raw_coal"]))
        self.factory.ensure("minecraft:coal",count)

    def firebricks(self):
        """In quarters, because clay for the whole furnace would fill the bag."""
        bricks=self.bricks_needed()
        for n in (8,16,24,33):
            if self.foundry: self.foundry.top_up()
            if not self.held(PBF): self.factory.bulk({BRICKS:min(n,bricks+1)})
        self.factory.bulk({PBF:1})
        self.factory.ensure(BRICKS,bricks)

    def blocks_way(self,site):
        """The second blast furnace once stood where the bot works the second furnace bank."""
        units=range(4) if site.get("quad") else (0,)
        walls={tuple(p) for i in units for p,*_ in self.unit(site,i)}
        if floor:=self.data.get("platform",{}).get("corner"):  # The platform and the strip north of it are planned already.
            if any(-1<=x-floor[0]<=lines.SIZE and -17<=z-floor[2]<=lines.SIZE for x,_,z in walls): return True
        return any((x,y+h,z) in walls for x,y,z in self.standing() for h in (0,1))

    def site(self,shared=False):
        """A flat place for a blast furnace. Look a little further out when the base is built up."""
        x,_,z=self.factory.home
        for dx,dz in ((0,0),(24,0),(0,24),(-24,0),(0,-24)):
            try:
                if dx or dz: self.driver.hop(x+dx,z+dz)
            except Halt: raise
            except Blocked: continue
            survey=self.driver.do("survey")
            for site in (dict(survey["quad"],quad=True) if shared and survey.get("quad") else None,survey.get("site")):
                if site and not self.blocks_way(site): return site
        self.go_home()

    @staticmethod
    def unit(site,i):
        """Blocks of furnace i of a group, without the walls that it shares with the ones before it."""
        shared={tuple(p) for n in range(i) for p,*_ in structure(*corner(site,n))}
        return [r for r in structure(*corner(site,i)) if tuple(r[0]) not in shared]

    def bricks_needed(self):
        bank=self.data.get("bank")
        return len(self.unit(bank["site"],bank["built"]))-1 if bank and bank["built"]<4 else 32

    def blast_furnace(self,extra=False):
        key="expansion" if extra else "furnace"
        if not self.data.get(key):
            self.go_home()
            bank=self.data.get("bank")  # Furnaces that share walls, up to four around one column.
            site=dict(bank["site"],unit=bank["built"]) if extra and bank and bank["built"]<4 else self.site(shared=not extra or not bank)
            if site and site.get("quad") and "unit" not in site: self.keep(bank=dict(site=site,built=0))
            if not site: raise Blocked("No flat 3 by 3 space near the base. Clear one within 40 blocks.")
            self.keep(**{key:dict(site,placed=0)})
        plan=self.data[key]
        unit=plan.get("unit",0)
        controller=self.erect(key,self.unit(plan,unit),PBF)
        if plan.get("quad"): self.keep(bank=dict(self.data["bank"],built=unit+1))
        station=dict(block=PBF,pos=controller,stand=corner(plan,unit)[1],own=True,clean=True,batch=8)
        if extra:
            self.keep(extra_furnaces=self.data.get("extra_furnaces",[])+[station],expansion=None)
            return
        self.factory.stations[PBF]=station
        self.keep(stations={**self.data["stations"],PBF:station})

    def erect(self,key,rows,block,behind=None):
        """Place a structure block by block, from where a stop left it. Returns the position of its controller.
        A block without ground under it hangs on its neighbour, whose side is behind."""
        plan=self.data[key]
        floor=min(pos[1] for pos,*_ in rows)
        there={tuple(pos) for pos,*_ in rows}
        if "left" in plan and self.factory.stock()[rows[plan["placed"]][1]]<plan["left"]:
            plan=dict(plan,placed=plan["placed"]+1)  # Placed just before an interruption, but not saved.
        for i,(pos,item,feet) in enumerate(rows[plan["placed"]:],plan["placed"]):
            self.driver.walk(feet,recover=i==plan["placed"])
            self.keep(**{key:dict(plan,placed=i,left=self.factory.stock()[item])})
            hangs=pos[1]>floor and (pos[0],pos[1]-1,pos[2]) not in there
            self.driver.do("place",item=item,**dict(zip("xyz",pos)),**(dict(side=behind) if hangs else {}))
        self.keep(**{key:dict({k:v for k,v in plan.items() if k!="left"},placed=len(rows))})
        controller=next(pos for pos,item,_ in rows if item==block)
        for _ in range(20):
            view=self.driver.port("inspect",controller,"up")
            if view.get("isFormed")=="true": break
            time.sleep(1)
        else: raise Blocked(f"{block} at {controller} did not form. Front faces {view.get('getFrontFacing')}")
        if "slots" not in view: raise Blocked("This bridge cannot reach the furnace slots. Update it first.")
        return controller

    def start_foundry(self):
        self.foundry=Foundry(self,self.max_blast)
        self.factory.suppliers[STEEL]=self.foundry.ensure
        # Never size the steel works from speculative late-game recipes beyond the first powered gate.
        estimate=remaining(self,horizon="lv")
        need=sum(j["made"] for j in estimate["jobs"] if j["item"]==STEEL)
        self.foundry.forecast=need
        if self.data.get("expansion"): self.blast_furnace(extra=True)
        target=self.foundry.plan(need)
        while len(self.foundry.stations())<target:
            # Leave a real load working during construction, then re-evaluate observed supply speed.
            self.foundry.ensure(self.factory.stock()[STEEL]+1)
            if self.foundry.plan(self.foundry.forecast)<=len(self.foundry.stations()): break
            self.firebricks()
            self.blast_furnace(extra=True)
            target=self.foundry.plan(self.foundry.forecast)

    def make_steel(self):
        if self.foundry:
            self.factory.ensure(STEEL,self.steel)
            return
        while (held:=self.factory.stock()[STEEL])<self.steel:
            need=min(8,self.steel-held)
            self.factory.ensure("minecraft:iron_ingot",need)
            self.coal(2*need)
            self.factory.ensure(STEEL,held+need)


def show(progress):
    print("Target",*(progress.goal or [progress.through]),"· starting steel stock",progress.steel)
    ready=True
    for name,done,_ in progress.stages():
        ok=done()
        print(("done " if ok else "next " if ready else "     ")+name)
        ready=ready and ok
    for job in progress.data.get("jobs",[]):
        print("Running",job["product"],"at",job["at"],"· ready in",max(0,round(job["due"]-time.time())),"s")
    print("Home",progress.factory.home,"· bridge","updated" if progress.driver.updated else "needs update-bridge.ps1")


def reach(graph,item,count=1):
    """The last part of the route that has to exist before this item can be made."""
    if item not in graph.by_item: raise ValueError(f"No recipe makes {item}. Use an ID such as gtceu:lv_machine_hull")
    known={"gtceu:compressor":{},PBF:{},**STEAM}
    plan=graph.expand(item,count,Counter(),known,limit=1800)
    needed={s for s in plan["stations"] if s not in (BENCH,FURNACE)}
    if missing:=needed-set(known): raise Blocked(f"{item} needs "+", ".join(sorted(missing))+
        ", which the bot cannot build and power yet")
    lost=[k for k in plan["unresolved"] if k not in METALS and not refined(k)]
    if lost: raise Blocked(f"No route yet for {', '.join(lost[:6])}, needed for {item}")
    return "steam" if needed&set(STEAM) else "steel" if needed else "tools"


def remaining(progress,horizon=None):
    """Estimate future crafts using the same stages as run. The initial steel stock is available to recipes."""
    goals=Counter()
    stock=progress.owned()
    pending=[]
    for name,done,_ in progress.stages():
        if not done(): pending.append(name)
        if horizon and name==MILESTONES[horizon][-1]: break
    if "base" in pending:
        for item in (BENCH,FURNACE):
            if not progress.driver.station(item): goals[item]=1
        for i in (0,1):
            if not any(stock[p] for p in PICKS[i:]): goals[PICKS[i]]=1
    if "iron pickaxe" in pending: goals[PICKS[2]]=1
    if "mining tools" in pending: goals.update((HAMMER,progress.factory.shovel))
    if "axe" in pending: goals[AXE]=1
    if "hand tools" in pending: goals.update(TOOLKIT)
    if "steam" in pending:
        goals[BUCKET]=max(0,BUCKETS-stock[FULL])
        if "boiler" not in progress.data: goals[BOILER]=1
        goals[COMPRESSOR]=1
    if "firebricks" in pending: goals.update({BRICKS:32,PBF:1})
    for kind,block in STEAM.items():
        if block in pending and kind not in progress.data.get("boilers",{}): goals[BOILER]+=1
    if "power" in pending: goals.update({lines.HP_BOILER:3,lines.CABLE:len(lines.MACHINES)+1})
    for name in pending:
        if name not in works.PLANS: continue
        for item,n in progress.works.wants(name).items(): goals[item]+=n
    if "second turbine" in pending: goals.update(progress.plant.still_missing())
    if "blast furnace quad" in pending: goals.update(progress.bank.wants())
    if "platform home" in pending: goals.update(progress.depot.wants())
    if "coke oven" in pending: goals.update({"gtceu:coke_oven_bricks":25,"gtceu:coke_oven":1})
    goals.update(name for name in pending if ":" in name and not (name==works.EBF and "blast furnace power" in pending))
    if progress.goal and progress.goal[0] in pending: goals[progress.goal[0]]=progress.goal[1]
    stations={**progress.factory.stations,"gtceu:compressor":{},PBF:{}}
    if progress.through not in ("iron","tools","steel"): stations.update(STEAM)
    def expand():
        return progress.factory.graph.expand(goals,1,stock,stations,limit=1800)
    if "steel" in pending:
        held=stock.pop(STEEL,0)
        demand=sum(j["made"] for j in expand()["jobs"] if j["item"]==STEEL)
        stock[STEEL]=held
        if demand<progress.steel: goals[STEEL]=progress.steel-demand
    return expand()


def plan(progress):
    result=remaining(progress)
    print("Estimate for",*(progress.goal or [progress.through]),"excluding fuel, tool wear and travel")
    print("Steel to smelt",sum(j["made"] for j in result["jobs"] if j["item"]==STEEL))
    for title in ("raw","unresolved"):
        print(title)
        for item,n in sorted(result[title].items()): print(f"  {n:4} {item}")
    print("smelts",sum(j["batches"] for j in result["jobs"] if j["type"]=="minecraft:smelting"))
    print("Required stations",", ".join(result["stations"]))
    if result["fluid_demand_mb"]: print("Process fluids (mB)",dict(result["fluid_demand_mb"]))


def connect(args,advisor=None,log=None):
    bridge=Bridge(args.port)
    state=bridge.state()
    if not state.get("catalog",{}).get("ready"): raise Blocked("Join the test world and wait for the recipe index")
    driver=Driver(bridge,args.limit)
    if log:
        driver.log=log
        if log.desk:
            from crew import ore_named
            log.desk.attach(driver,state.get("world") or TEST_WORLD,log,ore_named)
    if not driver.updated and args.action=="run":
        if input(f"This bridge cannot name the world. Is {TEST_WORLD} open? [y/N] ").lower()!="y":
            raise Halt("Open the test world first")
    layout=json.loads(args.layout.read_text(encoding="utf-8-sig")) if args.layout else {}
    factory=Factory(Graph(bridge.catalog()),driver,layout.get("stations"),Book(None if args.no_quests else args.game),advisor)
    if state.get("session")!=driver.session: raise Halt("Session changed during scan")
    factory.home=args.home or layout.get("home")
    save=args.save or (SAVE.with_name("server-progress.json") if state.get("remote") else SAVE)
    if getattr(args,"worker",None):
        from crew import Worker
        return Worker(factory,save,args.worker,through=args.through)
    return Progress(factory,save,args.steel,args.through,args.kilns,args.max_blast_furnaces,
                    (args.item,args.count) if args.item else None)


def wait_ready(args,session,minutes=720):
    """Wait out a pause. A new session means F8, stop or another world, and ends the run."""
    bridge,deadline=Bridge(args.port),time.monotonic()+minutes*60
    while time.monotonic()<deadline:
        snapshot=bridge.state()
        if session and session!=snapshot.get("session"):
            if session not in (snapshot.get("revived"),snapshot.get("crossed")): raise Halt("Stopped by F8 or a world change")
            session=snapshot["session"]  # Died and respawned, or went through a portal.
        if snapshot["status"]=="ready": return session
        time.sleep(3)
    raise Halt("Still paused")


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action",nargs="?",choices=("status","plan","run","make","platform","line"),default="status")
    p.add_argument("item",nargs="?",help="Item to make, for example gtceu:lv_machine_hull. Also works with plan and status. For line, one of "+", ".join(lines.LINES))
    p.add_argument("--rate",type=float,default=1,help="Products per minute for line. Fluids count in mB")
    p.add_argument("--size",type=int,default=lines.SIZE,help="Side of the platform in blocks (5 to 24)")
    p.add_argument("--count",type=int,default=1,help="How many of the item to have at the end")
    p.add_argument("--port",type=int,default=8787)
    p.add_argument("--home",nargs=3,type=int,metavar=("X","Y","Z"),help="Standing spot beside your bench and furnace")
    p.add_argument("--limit",type=int,default=4000,help="Maximum world-changing commands across pauses")
    p.add_argument("--through",choices=TARGETS,default="hv",help="Last requested milestone (default hv)")
    p.add_argument("--steel",type=int,default=1,help="Starting steel stock. Later recipes make more on demand")
    p.add_argument("--kilns",type=int,choices=(0,2,3,4,5,6,8,10,12),default=12,help="Ordinary furnaces to build for parallel smelts")
    p.add_argument("--max-blast-furnaces",type=int,choices=range(1,9),default=4,
                   help="Ceiling on automatic expansion. Existing furnaces are always reused")
    p.add_argument("--layout",type=Path,help="Existing stations and optional home position")
    p.add_argument("--game",type=Path,default=DEFAULT)
    p.add_argument("--no-quests",action="store_true")
    p.add_argument("--provider",choices=["local",*PROVIDERS],default="local")
    p.add_argument("--advice",choices=("shadow","jobs","recipes","lead"),default="shadow",
                   help="Compare job advice without acting on it, apply job advice, rank recipes, or let the model decide amounts, upgrades and order")
    p.add_argument("--model",default=os.getenv("AUTO_PLAYER_MODEL"))
    p.add_argument("--calls",type=int,default=4)
    p.add_argument("--save",type=Path,help="Progress file (default runtime/progress.json, or server-progress.json on the private server)")
    p.add_argument("--worker",help="Do tasks from the board of the lead under this name instead of following the route. See crew.py")
    p.add_argument("--retries",type=int,default=3,help="Tries after a problem without finishing another stage. 0 stops at once")
    p.add_argument("--wait",action="store_true",help="Resume after a pause or after surfacing for air")
    args=p.parse_args()
    if args.limit<1 or args.steel<1 or args.calls<0 or args.count<1 or args.retries<0: p.error("Use positive limits and a nonnegative call budget")
    if args.worker and (args.action!="run" or not args.worker.isalnum()): p.error("Use --worker with run and a name of letters and digits")
    if args.action=="make" and not args.item: p.error("Name the item to make")
    if args.action=="run" and args.item: p.error("Use make to produce an item")
    if args.action=="platform" and (args.item or not 5<=args.size<=24): p.error("Give only --size from 5 to 24")
    if args.action=="line":
        if args.item not in lines.LINES or args.rate<=0: p.error("Name a line with a positive rate. Known lines are "+", ".join(lines.LINES))
        lines.describe(lines.design(Graph(Bridge(args.port).catalog()),args.item,args.rate),lines.VOLTS,lines.SUPPLY)
        return
    args.lay=args.action=="platform"
    if args.action in ("make","platform"): args.action="run"
    if args.item and ":" not in args.item: args.item="gtceu:"+args.item
    if args.action!="run":
        {"status":show,"plan":plan}[args.action](connect(args))
        return
    advisor=None
    if args.provider!="local":
        if not args.model or not os.getenv(PROVIDERS[args.provider][0]):
            p.error("Set the selected provider's API key and --model")
        advisor=Advisor(args.provider,args.model,args.calls,args.advice)
    session=Bridge(args.port).state().get("session")
    if not session: raise Halt("Open the test world before starting a run")
    log=RunLog(RUNS/f"worker-{args.worker}" if args.worker else RUNS,through=f"{args.count} {args.item}" if args.item else args.through,steel=args.steel,port=args.port)
    log.desk=desk.Desk(f"Worker-{args.worker}",desk.LEAD,"worker",["mine","collect"]) if args.worker else desk.Desk(desk.LEAD,role="lead")
    print("Recording to",log.path,flush=True)
    try: result=play(args,advisor,session,log)
    except (Exception,KeyboardInterrupt) as e:
        log.event("end",result="Interrupted" if isinstance(e,KeyboardInterrupt) else f"Stopped. {e or type(e).__name__}")
        raise
    log.event("end",result=result)
    print("Run python runlog.py for a summary")


def play(args,advisor,session,log):
    """Run until the target. A pause with --wait and a few failures in a row only interrupt it."""
    failures,reached,odd=0,None,[]
    while True:
        progress=None
        try:
            progress=connect(args,advisor,log)
            if session not in (None,progress.driver.session): raise Halt("Stopped by F8 or a world change")
            session=progress.driver.session
            progress.platform(args.size) if getattr(args,"lay",False) else progress.run()
            print("Completed",f"{args.count} {args.item}" if args.item else args.through,"· commands remaining",progress.driver.remaining)
            progress.notebook()
            return f"Completed {args.count} {args.item}" if args.item else "Completed through "+args.through
        except Halt as e:
            if not args.wait or str(e) not in ("Game paused","Low air","Close the in-game menu","Waiting for respawn","Low health","Player burning"):
                if progress: progress.notebook(e)
                raise
            if progress: session=progress.driver.session  # New after the runner ended a trip itself.
            print("Waiting.",e,flush=True)
            log.event("pause",reason=str(e))
            if progress: args.limit=progress.driver.remaining
            session=wait_ready(args,session)
        except (TypeError,AttributeError,IndexError,SystemError) as e:
            # Once the interpreter itself tripped over a line that had run thousands of times, and the night was over.
            traceback.print_exc()
            if not progress or str(e) in odd or len(odd)>=5: raise  # A real mistake comes back.
            odd.append(str(e))
            session,args.limit=progress.driver.session,progress.driver.remaining
            log.event("retry",reason=f"Unexpected {type(e).__name__}. {e}",attempt=len(odd))
            time.sleep(5)
        except (Blocked,ValueError,KeyError) as e:
            if not progress: raise
            session=progress.driver.session
            progress.notebook(e)
            if not isinstance(e,Blocked): raise
            # Start over from the saved stage. That also forgets which ores seemed unreachable.
            failures,reached=0 if len(progress.data.get("done",[]))!=reached else failures,len(progress.data.get("done",[]))
            failures+=1
            args.limit=progress.driver.remaining
            if failures>args.retries or args.limit<=0: raise
            print(f"Problem {failures} of {args.retries} before giving up.",e,flush=True)
            log.event("retry",reason=str(e),attempt=failures)
            time.sleep(15)


if __name__=="__main__":
    sys.modules["progress"]=sys.modules[__name__]  # Else crew.py would load all of this a second time.
    try: main()
    except (Blocked,ValueError,KeyError,OSError,HTTPError) as e: sys.exit(f"Stopped. {e}")
    except KeyboardInterrupt: sys.exit("Interrupted")
