"""Run the real Factory and Driver against a simulated furnace. Recipes copied from the live 1.14.5 pack."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch
import runner
from planner import BENCH, CRAFT, FURNACE, SMELT, Factory, Graph, requirements
from runner import Blocked, Driver, Halt

IRON,COPPER,TIN="minecraft:iron_ingot","minecraft:copper_ingot","gtceu:tin_ingot"
PLANKS,LOG="minecraft:oak_planks","minecraft:oak_log"
GOETHITE,MAGNETITE="gtceu:raw_goethite","gtceu:raw_magnetite"
STONE_PICK="minecraft:stone_pickaxe"


def craft(key,ingredients,out,count=1,width=0,height=0):
    return dict(id=key,type=CRAFT,width=width,height=height,out=[dict(items=[out],count=count)],
                **{"in":[dict(items=[i],count=1) if i else {"empty":True} for i in ingredients]})


def smelt(key,item,out,count=1):
    return dict(id=key,type=SMELT,ticks=200,out=[dict(items=[out],count=count)],
                **{"in":[dict(items=[item],count=1)]})


C,S,K="minecraft:cobblestone","minecraft:stone","minecraft:stick"
RECIPES=[
    smelt("gtceu:smelting/smelt_raw_goethite_ore_to_ingot",GOETHITE,IRON),
    smelt("gtceu:smelting/smelt_raw_magnetite_ore_to_ingot",MAGNETITE,IRON),
    smelt("minecraft:copper_ingot_from_smelting_raw_copper","minecraft:raw_copper",COPPER),
    smelt("gtceu:smelting/smelt_raw_cassiterite_ore_to_ingot","gtceu:raw_cassiterite",TIN,2),
    smelt("gtceu:smelting/smelt_dust_bronze_to_ingot","gtceu:bronze_dust","gtceu:bronze_ingot"),
    smelt("gtceu:smelting/smelt_dust_copper_to_ingot","gtceu:copper_dust",COPPER),
    smelt("minecraft:stone",C,S),
    craft("minecraft:oak_planks",[LOG],PLANKS,4),
    craft("minecraft:stick",[PLANKS]*2,K,4,1,2),
    craft("minecraft:iron_pickaxe",[IRON]*3+["",K,"","",K,""],"minecraft:iron_pickaxe",1,3,3),
    craft("gtceu:shaped/mortar_iron",["",IRON,"",S,IRON,S,S,S,S],"gtceu:iron_mortar",1,3,3),
    craft("gtceu:shaped/mortar_grind_copper",[COPPER,"gtceu:iron_mortar"],"gtceu:copper_dust",1,1,2),
    craft("gtceu:shaped/mortar_grind_tin",[TIN,"gtceu:iron_mortar"],"gtceu:tin_dust",1,1,2),
    craft("gtceu:shapeless/dust_bronze",["gtceu:copper_dust"]*3+["gtceu:tin_dust"],"gtceu:bronze_dust",3),
]


class Clock:
    now=1000.0
    def time(self): return self.now
    def monotonic(self): return self.now
    def sleep(self,seconds): self.now+=seconds


class Sim:
    """Vanilla sides. Up is input, north is fuel, down shows output plus fuel that cannot be extracted."""
    BURN={"minecraft:coal":1600,"minecraft:charcoal":1600,PLANKS:300}

    def __init__(self,clock,bag,ores=None):
        self.clock,self.bag=clock,Counter(bag)
        self.ores={k:list(v) for k,v in (ores or {}).items()}
        self.recipes={r["id"]:r for r in RECIPES}
        self.smelts={r["in"][0]["items"][0]:r["out"][0] for r in RECIPES if r["type"]==SMELT}
        self.input,self.fuel,self.output=[None,0],[None,0],[None,0]
        self.lit=self.progress=0
        self.last=clock.now
        self.receipt,self.events,self.sent={},[],Counter()
        self.pause_at=None

    def advance(self):
        ticks=int((self.clock.now-self.last)*20)
        self.last+=ticks/20
        if self.pause_at and self.clock.now>=self.pause_at: return
        for _ in range(ticks):
            product=self.smelts.get(self.input[0]) if self.input[1] else None
            ready=product and (not self.output[1] or self.output[0]==product["items"][0])
            if not self.lit and ready and self.fuel[1]:
                self.lit=self.BURN[self.fuel[0]]
                self.fuel[1]-=1
            if not self.lit:
                self.progress=0
                continue
            self.lit-=1
            if ready:
                self.progress+=1
                if self.progress==200:
                    self.progress=0
                    self.input[1]-=1
                    self.output=[product["items"][0],self.output[1]+product["count"]]

    def state(self):
        self.advance()
        paused=self.pause_at and self.clock.now>=self.pause_at
        return dict(status="hold" if paused else "ready",reason="Game paused" if paused else "",
            session="a",mode="survival",time=self.clock.now*1000,busy=False,events=self.events[:40],
            pos=[0,64,0],baritone=dict(active=False,state="Idle"),result=dict(self.receipt),
            nearby=[dict(block=FURNACE,pos=[1,64,0]),dict(block=BENCH,pos=[2,64,0])],
            items=[dict(slot=i,item=k,count=n) for i,(k,n) in enumerate(self.bag.items()) if n])

    def submit(self,action,session="",**a):
        self.advance()
        self.sent[action]+=1
        if action=="stop": return
        if action=="mine":
            ore=self.ores.get(a["block"])
            if ore:
                n=min(a["count"],ore[1])
                ore[1]-=n
                self.bag[ore[0]]+=n
            self.events.insert(0,dict(time=self.clock.now,text="Mining "+a["block"]))
            return
        try:
            self.receipt=dict(action=action,ok=True,time=self.clock.now,data=getattr(self,action)(a))
        except ValueError as e:
            self.receipt=dict(action=action,ok=False,time=self.clock.now,error=str(e))

    def survey(self,a):
        return dict(ores={ore:i for i,ore in enumerate(self.ores)},tiers={ore:2 for ore in self.ores})

    def equip(self,a):
        return dict(equipped=a["item"])

    def craft(self,a):
        recipe=self.recipes[a["recipe"]]
        need=requirements(recipe,self.bag)
        if need-self.bag: raise ValueError("Missing ingredients")
        if self.bag["gtceu:iron_mortar"] and need["gtceu:iron_mortar"]: del need["gtceu:iron_mortar"]
        self.bag-=need
        out=recipe["out"][0]
        self.bag[out["items"][0]]+=out["count"]
        return dict(crafted=out["items"][0])

    def inspect(self,a):
        slots=dict(up=[self.input],north=[self.fuel],down=[self.output,self.fuel])[a["side"]]
        return dict(block=FURNACE,tanks=[],items=[dict(slot=i,item=s[0],count=s[1],nbt="",
            extractable=a["side"]!="down" or s is self.output) for i,s in enumerate(slots) if s[1]])

    def insert(self,a):
        slot=dict(up=self.input,north=self.fuel)[a["side"]]
        n=min(a["count"],self.bag[a["item"]])
        if not n or (slot[1] and slot[0]!=a["item"]): raise ValueError("Port refused transfer")
        slot[:]=[a["item"],slot[1]+n]
        self.bag[a["item"]]-=n
        return dict(moved=n)

    def extract(self,a):
        slot=dict(up=self.input,north=self.fuel,down=self.output)[a["side"]]
        if slot[0]!=a["item"] or not slot[1]: raise ValueError("Port refused transfer")
        n=min(a["count"],slot[1])
        slot[1]-=n
        self.bag[a["item"]]+=n
        return dict(moved=n)


class TestProduction(TestCase):
    def setUp(self):
        self.clock=Clock()
        for p in (patch.object(runner,"time",self.clock),patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def factory(self,bag,ores=None,limit=100):
        self.sim=Sim(self.clock,{STONE_PICK:1,**bag},ores)
        factory=Factory(Graph(dict(recipes=RECIPES)),Driver(self.sim,limit))
        factory.home=[0,64,0]
        return factory

    def test_batch_fits_a_small_action_budget(self):
        self.factory({GOETHITE:8,PLANKS:8},limit=6).ensure(IRON,8)
        self.assertEqual(self.sim.bag[IRON],8)
        self.assertEqual(self.sim.bag[PLANKS],2)
        self.assertEqual(self.sim.sent["insert"],2)

    def test_budget_still_limits_world_changes(self):
        with self.assertRaisesRegex(Halt,"budget"):
            self.factory({GOETHITE:8,PLANKS:8},limit=2).ensure(IRON,8)

    def test_leftover_fuel_is_swapped(self):
        factory=self.factory({GOETHITE:1,"minecraft:coal":4})
        self.sim.fuel=[PLANKS,1]
        factory.ensure(IRON)
        self.assertEqual((self.sim.bag[IRON],self.sim.bag[PLANKS],self.sim.bag["minecraft:coal"]),(1,1,3))

    def test_other_machines_keep_their_contents(self):
        factory=self.factory({"minecraft:coal":1})
        self.sim.fuel=[PLANKS,1]
        with self.assertRaises(Blocked):
            factory.driver.refuel(dict(block="gtceu:lp_steam_solid_boiler",pos=[1,64,0]),"minecraft:coal",1)
        self.assertEqual(self.sim.fuel,[PLANKS,1])

    def test_pause_mid_smelt_then_resume(self):
        factory=self.factory({GOETHITE:4,PLANKS:8})
        self.sim.pause_at=self.clock.now+18
        with self.assertRaisesRegex(Halt,"paused"):
            factory.ensure(IRON,4)
        self.assertLess(self.clock.now,1022)
        self.sim.pause_at=None
        resumed=Factory(factory.graph,Driver(self.sim))
        resumed.ensure(IRON,4)
        self.assertEqual(self.sim.bag[IRON],4)
        self.assertEqual(self.sim.bag[GOETHITE]+self.sim.input[1]+self.sim.output[1],0)

    def test_unrelated_furnace_contents_are_left_alone(self):
        factory=self.factory({GOETHITE:1,PLANKS:2})
        self.sim.input=["minecraft:beef",3]
        with self.assertRaisesRegex(Blocked,"Nonempty input"):
            factory.ensure(IRON)
        self.assertEqual(self.sim.input,["minecraft:beef",3])

    def test_empty_ore_falls_back_then_stops(self):
        ores={"gtceu:goethite_ore":[GOETHITE,0],"gtceu:andesite_goethite_ore":[GOETHITE,1],
              "gtceu:magnetite_ore":[MAGNETITE,1]}
        factory=self.factory({PLANKS:8},ores)
        factory.ensure(IRON,2)
        self.assertEqual(self.sim.bag[IRON],2)
        with self.assertRaisesRegex(Blocked,"No suitable loaded ore"):
            factory.ensure(IRON,3)

    def test_live_inventory_to_iron_pick_and_bronze(self):
        ores={"minecraft:oak_log":[LOG,64],"minecraft:stone":[C,64],"gtceu:goethite_ore":[GOETHITE,20],
              "gtceu:copper_ore":["minecraft:raw_copper",20],"gtceu:granite_cassiterite_ore":["gtceu:raw_cassiterite",8]}
        factory=self.factory({"minecraft:wooden_pickaxe":1,IRON:2,LOG:1,"minecraft:dirt":6,C:32,GOETHITE:1,S:1},ores)
        factory.ensure("minecraft:iron_pickaxe")
        factory.ensure("gtceu:bronze_ingot")
        self.assertEqual(self.sim.bag["minecraft:iron_pickaxe"],1)
        self.assertGreaterEqual(self.sim.bag["gtceu:bronze_ingot"],1)
        self.assertGreater(factory.driver.remaining,40)
