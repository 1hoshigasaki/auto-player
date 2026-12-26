"""Run the real Factory and Driver against a simulated furnace. Recipes copied from the live 1.14.5 pack."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch
import runner
import types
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


class TestTable(TestCase):
    def test_it_crafts_at_the_table_after_putting_things_away(self):
        """The bag was full, the last thing went into the drawer at the far end, and the table was out of reach from there."""
        from types import SimpleNamespace
        bag,home,where=Counter({IRON:3,K:2}),[0,64,0],[[9,64,9]]
        def do(action,**a):
            self.assertEqual((action,where[0]),("craft",home))
            bag.update({"minecraft:iron_pickaxe":1})
            return {}
        d=SimpleNamespace(features=(),do=do,left=lambda i: 0,station=lambda b: [1,64,0],walk=lambda pos,recover=False: where.__setitem__(0,list(pos)),
            state=lambda: dict(pos=where[0],items=[]))
        f=Factory(Graph(dict(recipes=RECIPES)),d)
        f.home,f.stock=home,lambda: Counter(bag)
        f.unpack,f.crowded=lambda: None,lambda: True
        f.tidy=lambda *a,**k: where.__setitem__(0,[2,64,4])
        f.ensure("minecraft:iron_pickaxe",1)
        self.assertEqual(bag["minecraft:iron_pickaxe"],1)

    def test_a_load_behind_another_one_takes_longer(self):
        from types import SimpleNamespace
        bake=lambda key,ticks,eu: dict(id=key,type="g:ebf",ticks=ticks,tickIn=[dict(eu=eu)],out=[dict(items=[key],count=1)],**{"in":[dict(items=[key+"_dust"],count=1),dict(items=["g:circuit"],count=1,chance=0)]})
        f=Factory(Graph(dict(recipes=[bake("g:al",884,120),bake("g:steel",1100,480)])),SimpleNamespace(features=(),
            port=lambda *a: dict(items=[dict(item="g:al_dust",count=13),dict(item="g:al_dust",count=16),dict(item="g:steel_dust",count=1)])))
        station=dict(pos=[0,0,0],control=[1,0,0],volts=480)
        self.assertAlmostEqual(f.ahead_of("g:ebf",station,{"g:steel_dust":1}),29*22.1)
        self.assertEqual(f.ahead_of("g:ebf",dict(pos=[0,0,0]),{}),0)


class TestSqueeze(TestCase):
    def test_spare_ore_is_pressed_before_another_crate(self):
        from types import SimpleNamespace
        from progress import Progress
        raw,block="gtceu:raw_graphite","gtceu:raw_graphite_block"
        graph=Graph(dict(recipes=[*RECIPES,craft("press",[raw]*9,block,1,3,3),dict(craft("open",[block],raw,9))]))
        stored,bag,home=Counter({raw:700,GOETHITE:900,"gtceu:raw_opal":400}),Counter(),[]
        p=Progress.__new__(Progress)
        p.data=dict(stored=stored)
        p.slots,p.storing=lambda: 30,False
        def fetch(key,n):
            stored[key]-=n
            bag[key]+=n
        def do(action,recipe,count):
            self.assertEqual((action,recipe),("craft","press"))
            bag.subtract({raw:9*count})
            bag[block]+=count
        def store(junk):
            for i,n in junk.items():
                stored[i]+=n
                bag[i]-=n
        p.fetch,p.go_home,p.store=fetch,lambda: home.append(1),store
        p.factory=SimpleNamespace(graph=graph,stock=lambda: bag)
        p.driver=SimpleNamespace(do=do)
        self.assertTrue(p.squeeze())
        self.assertEqual((stored[raw]+9*stored[block],stored[GOETHITE],stored["gtceu:raw_opal"]),(700,900,400))
        self.assertLess(stored[raw],128+9)
        self.assertFalse(p.squeeze())


class TestFurnaceCare(TestCase):
    def test_a_furnace_that_switched_itself_off_is_started_again(self):
        """It stood still for half an hour with two kinds of dust in it."""
        from types import SimpleNamespace
        bake=lambda key,ticks,eu: dict(id=key,type="g:ebf",ticks=ticks,tickIn=[dict(eu=eu)],out=[dict(items=[key],count=1)],**{"in":[dict(items=[key+"_dust"],count=1)]})
        views={(0,0,0):dict(items=[dict(item="g:steel_dust",count=1),dict(item="g:al_dust",count=27)]),(1,0,0):dict(getStatus="SUSPEND",items=[]),(2,0,0):dict(items=[])}
        woken,off=[],[True]
        def awake(station):
            if not off[0]: return None
            off[0]=False
            woken.append(1)
            return True
        port=lambda op,pos,side: dict(views[tuple(pos)],isWorkingEnabled=str(not off[0]).lower())
        driver=SimpleNamespace(features=(),walk=lambda *a,**k: None,state=lambda: dict(pos=[0,0,0]),awake=awake,port=port)
        f=Factory(Graph(dict(recipes=[bake("g:al",884,120),bake("g:steel",1100,480)])),driver)
        f.stations["g:ebf"]=dict(pos=[0,0,0],out=[2,0,0],control=[1,0,0],stand=[0,0,0],own=True,apart=True,volts=480)
        fed=[]
        def feed(r,n):
            self.assertTrue(off[0])  # Before it goes on again.
            fed.append((r["id"],n))
        f.prepare["g:ebf"]=feed
        with patch("planner.time.monotonic",lambda: clock[0]):
            clock=[0]
            f.look_inside()
            job=f.left[(0,0,0)]
            self.assertEqual((len(woken),job["target"],job["batches"]),(1,"g:al",27))
            self.assertEqual(sorted(fed),[("g:al",27),("g:steel",1)])
            self.assertAlmostEqual(job["ready"],27*22.1+55)
            off[0]=True
            f.look_inside()
            self.assertEqual(len(woken),1)
            clock[0]=400
            f.look_inside()
            self.assertEqual(len(woken),2)
            self.assertAlmostEqual(job["ready"],400+27*22.1+55)

    def test_a_furnace_that_gave_up_gets_fuel_before_it_goes_on(self):
        """After a restart the bot switched it on every 40 seconds for a quarter of an hour, and nobody brought naphtha."""
        done=[]
        view=dict(block="g:ebf",isWorkingEnabled="false")
        d=types.SimpleNamespace(fuelling=False,port=lambda *a,**k: view,switch=lambda *a: done.append("on"),log=types.SimpleNamespace(event=lambda *a,**k: None))
        station=dict(pos=[0,0,0],control=[1,0,0],stand=[2,0,0])
        def refuel(s):
            done.append("fuel")
            return Driver.awake(d,s)
        d.feeder=refuel
        self.assertTrue(Driver.awake(d,station))
        self.assertEqual(done,["fuel","on"])
        Driver.awake(d,dict(pos=[0,0,0],stand=[2,0,0]))  # Any other machine has nothing to burn.
        self.assertEqual(done,["fuel","on","on"])


class TestHotIngots(TestCase):
    """62 hot kanthal ingots in the bag took two hearts a second. The bot died beside the furnace."""
    HOT="gtceu:hot_kanthal_ingot"
    def driver(self,there=62,health=20):
        world=types.SimpleNamespace(bag=0,furnace=there,bath=0,pos=[0,0,0],walks=0)
        d=object.__new__(Driver)
        d.resting,d.world_=({},world)
        d.state=lambda: dict(pos=list(world.pos),health=health,items=[dict(item=self.HOT,count=world.bag,slot=0)] if world.bag else [])
        def walk(p,recover=False): world.pos=list(p); world.walks+=bool(world.bag)
        d.walk=walk
        def port(op,pos,side="up",item=None,count=0):
            if op=="inspect": return dict(items=[dict(item=self.HOT,count=world.furnace,extractable=True)] if world.furnace else [])
            if op=="extract": n=min(count,world.furnace); world.furnace-=n; world.bag+=n
            else: n=min(count,world.bag); world.bag-=n; world.bath+=n
            return dict(moved=n)
        d.port=port
        return d,world

    def test_they_wait_in_the_furnace_and_go_straight_to_the_bath(self):
        d,w=self.driver()
        w.pos=[1,0,0]
        d.take([5,0,0],"down",self.HOT,62)
        self.assertEqual((w.bag,d.rested(self.HOT),d.rested(self.HOT,(5,0,0)),d.rested("other")),(0,62,62,0))
        d.take([5,0,0],"down",self.HOT,62)  # Looking twice does not make more of them.
        self.assertEqual(d.rested(self.HOT),62)
        w.pos=[9,0,0]
        d.transfer("insert",[9,0,1],"up",self.HOT,40)
        self.assertEqual((w.bag,w.bath,w.furnace,d.rested(self.HOT),w.pos,w.walks),(0,40,22,22,[9,0,0],1))
        d.transfer("insert",[9,0,1],"up",self.HOT,22)
        self.assertEqual((w.bath,d.resting),(62,{}))

    def test_not_with_little_health(self):
        d,w=self.driver(health=9)
        d.take([5,0,0],"down",self.HOT,62)
        with patch.object(runner.time,"sleep"),patch.object(runner.time,"monotonic",side_effect=range(0,1000,50)),self.assertRaises(Blocked): d.transfer("insert",[9,0,1],"up",self.HOT,62)
        self.assertEqual(w.bag,0)

    def test_ingots_from_a_grave_go_into_the_bath_that_can_cool_them(self):
        """The first try put them into the bath for 32 volts, where they just lay."""
        from progress import Progress
        strong=dict(block="mv",pos=[9,0,1],stand=[9,0,0],volts=128)
        weak=dict(block="lv",pos=[2,0,1],stand=[2,0,0],volts=32,tall=strong)
        recipe={"id":"cool","type":"gtceu:chemical_bath","in":[dict(items=[self.HOT],count=1)],"out":[],"tickIn":[dict(eu=120)]}
        d,w=self.driver()
        w.bag,w.furnace=62,0
        washed,saved=[],{}
        p=types.SimpleNamespace(driver=d,plant=types.SimpleNamespace(wash=lambda b,n: washed.append((b["block"],n))),data=dict(warm=[[[5,0,0],"up",self.HOT,[5,0,1]]]),keep=saved.update,
                                factory=types.SimpleNamespace(stations={"gtceu:chemical_bath":weak},graph=types.SimpleNamespace(by_id={"cool":recipe})))
        Progress.quench(p)
        self.assertEqual((w.bag,w.bath,w.pos,washed),(0,62,[9,0,0],[("mv",6200)]))
        w.furnace=62
        Progress.warm(p)
        self.assertEqual((d.rested(self.HOT),w.bag,saved),(62,0,{"warm":[]}))

    def test_only_ingots_straight_from_the_furnace_burn(self):
        self.assertEqual([runner.burns(i) for i in (self.HOT,"gtceu:kanthal_ingot","gtceu:hot_silicon_ingot","gtceu:hot_iron_dust")],[True,False,True,False])
