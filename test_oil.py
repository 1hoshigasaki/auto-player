"""Oil: the trip with the pump, the drums at home and the fuel of the turbines."""
from collections import Counter
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

import lines
import oil
import works
from oil import ACID, CRUDE, FUEL, HYDROGEN, NAPHTHA, OXYGEN, PUMP, RACK, WHOLE, Oil
from runner import Blocked

D=works.DRUM


class World:
    """A pool, a bag, and blocks that hold liquid. Only what the bridge would do."""
    def __init__(self,pool=200):
        self.pool,self.blocks,self.tanks,self.solid=pool,{},{},set()
        self.bag=[]
        self.pos,self.log,self.front=[0,64,0],[],{}
        self.features={"well"}
        self.meanwhile=None
        self.coal,self.crowded=0,False
    def add(self,item,count=1,**more): self.bag.append(dict(item=item,count=count,**more))
    def state(self): return dict(pos=list(self.pos),items=[dict(r,slot=i) for i,r in enumerate(self.bag)])
    def stock(self): return Counter({r["item"]:0 for r in self.bag})+Counter(dict(sum((Counter({r["item"]:r["count"]}) for r in self.bag if not r.get("fluid")),Counter())))
    def use(self,item):
        row=next(r for r in sorted(self.bag,key=lambda r: bool(r.get("fluid"))) if r["item"]==item)  # The bridge takes an empty one first.
        row["count"]-=1
        if not row["count"]: self.bag.remove(row)
        return row
    def walk(self,pos,recover=False): self.pos=list(pos)
    def hop(self,x,z): self.pos=[x,64,z]
    def do(self,action,**a):
        at=tuple(a.get(k) for k in "xyz")
        self.log.append((action,at))
        if action=="well": return dict(top=[10,64,0],bottom=[10,30,0],pump=[13,30,0],side="east",depth=9,amount=self.pool)
        if action=="dig": self.solid.add(at)
        if action=="place":
            assert at not in self.blocks,at
            row=self.use(a["item"])
            self.blocks[at]=row["item"]
            self.tanks[at]=[row.get("fluid"),row.get("amount",0)]
        return {}
    def port(self,action,pos,side="up",item=None,slot=None,count=0):
        at=tuple(pos)
        self.log.append((action,at))
        assert at in self.blocks,(action,at)
        tank=self.tanks[at]
        if action=="inspect":
            self.pump()
            return dict(block=self.blocks[at],tanks=[dict(fluid=tank[0],amount=tank[1])],items=[dict(item="minecraft:coal",count=self.coal,extractable=True)] if self.blocks[at]==lines.HP_BOILER and self.coal else [])
        if action=="unbuild":
            assert self.blocks[at]==item and not (item==lines.HP_BOILER and self.coal)
            del self.blocks[at]
            self.add(item,**(dict(fluid=tank[0],amount=tank[1]) if tank[1] and item==D else {}))
        if action=="insert": self.coal=count
        if action=="extract": self.coal=0
        if action=="fill" and item==lines.FULL: tank[:]=["minecraft:water",tank[1]+1000]
        elif action=="fill":
            row=self.bag[slot]
            assert tank[0] in (None,row["fluid"])
            n=min(row["amount"],WHOLE-tank[1])
            tank[:]=[row["fluid"],tank[1]+n]
            row["amount"]-=n
            if not row["amount"]: row.pop("fluid"),row.pop("amount")
        if action=="drain":
            row=self.bag[slot]
            assert not row.get("fluid")
            if row["count"]>1:
                row["count"]-=1
                row=dict(item=D,count=1)
                self.bag.append(row)
            row.update(fluid=tank[0],amount=tank[1])
            tank[:]=[None,0]
        if action=="face": self.front[at]=side
        return {}
    def pump(self):
        at=(13,30,0)
        if self.blocks.get(at)==PUMP and self.blocks.get((14,30,0))==lines.TURBINE and self.tanks.get((15,30,0),[0,0])[1] and self.coal \
                and {(13,29,0),(13,28,0)}<=self.solid and self.blocks.get((12,30,0))==D and self.pool:
            drum=self.tanks[12,30,0]
            n=min(self.pool,20,(WHOLE-drum[1])//1000)
            drum[:]=[CRUDE,drum[1]+1000*n]
            self.pool-=n


def crew(world):
    data=dict(sites=[dict(block=CRUDE,pos=[40,24,-72])])
    chest=Counter()
    def fetch(item,n):
        if n:=min(n,chest[item]): world.add(item,n)
        chest[item]-=n
    def ensure(item,n=1,*_):
        if (short:=n-world.stock()[item])>0: world.add(item,short)
    def coal(n):
        assert route.rounding  # Or the boilers at home take all of it.
        ensure("minecraft:coal",n)
        if world.crowded:  # Put back into the chest while the coal was cooking.
            world.use(PUMP)
            chest[PUMP]+=1
    route=SimpleNamespace(rounding=False,data=data,keep=lambda **a: data.update(a),driver=world,liquids=SimpleNamespace(reserved=set()),
        plant=SimpleNamespace(spot=list,off_grid=nullcontext,block_at=lambda p: world.blocks.get(tuple(p))),
        works=SimpleNamespace(done=lambda n: False,fire=lambda *a: world.log.append(("fire",a))),log=SimpleNamespace(event=lambda *a,**k: None),
        coal=coal,fetch=fetch,owned=lambda: world.stock()+chest,stage="oil power",go_home=lambda: world.walk([0,64,0]),
        sink=lambda top,bottom: world.walk(bottom),
        factory=SimpleNamespace(suppliers={},home=[0,64,0],stock=world.stock,prepare={},ensure=ensure,batch=lambda goals: [ensure(*g) for g in goals.items()]))
    for at in (works.OIL_DRUM,works.NAPHTHA_DRUM,works.BURNER,works.ACID_DRUM): world.blocks[at],world.tanks[at]=D,[None,0]
    return Oil(route)


class TestOil(TestCase):
    def setUp(self):
        self.clock=0
        def tick(n): self.clock+=n
        for name,do in (("sleep",tick),("monotonic",lambda: self.clock)):
            p=patch.object(oil.time,name,do)
            p.start()
            self.addCleanup(p.stop)

    def test_one_trip_brings_five_full_drums_and_every_machine_back(self):
        w=World(pool=1000)
        o=crew(w)
        o.trip()
        self.assertEqual(sorted(o.data["rack"].values()),[[CRUDE,WHOLE]]*5)
        self.assertEqual({w.blocks[c] for c in RACK[:5]},{D})
        self.assertFalse([p for p in w.blocks if p[1]==30])
        self.assertEqual([w.stock()[i] for i in (PUMP,lines.TURBINE,lines.HP_BOILER)],[1,1,1])
        self.assertEqual((o.data["site"],o.data.get("dry",[])),(None,[]))
        self.assertEqual((w.front[13,30,0],w.front[14,30,0],w.front[15,30,0]),("west","west","east"))

    def test_nobody_leaves_without_the_pump(self):
        """It went back into the chest while the coal was cooking, and the bot walked to the pool with everything else."""
        w=World(pool=1000)
        w.crowded=True
        o=crew(w)
        o.trip()
        self.assertEqual(sorted(o.data["rack"].values()),[[CRUDE,WHOLE]]*5)
        self.assertEqual((o.busy,o.kept),(False,set()))

    def test_full_turbines_need_no_steam_after_a_restart(self):
        """The boilers were lit again and the bot waited beside them, with 16000 mB of naphtha in the turbines."""
        for primed,fires in ((False,1),(True,0)):
            w=World(pool=1000)
            o=crew(w)
            o.trip()
            o.save(primed=primed)
            with patch.object(o,"gather",lambda n: None): o.work()
            self.assertEqual(sum(a=="fire" for a,_ in w.log),fires)

    def test_a_used_well_with_holes_in_its_floor_works_again(self):
        """The hole of the pump and one beside the ladder were open, and the second visit ended at the first step."""
        w=World(pool=1000)
        o=crew(w)
        w.add("minecraft:cobblestone",5)
        holes,walk={(11,29,0),(13,29,0)},w.walk
        def step(pos,recover=False):
            if (under:=(pos[0],pos[1]-1,pos[2])) in holes and under not in w.blocks: raise Blocked("Walk failed")
            walk(pos,recover)
        w.walk=step
        o.trip()
        self.assertEqual([at for at,b in w.blocks.items() if b=="minecraft:cobblestone"],[(11,29,0)])
        self.assertTrue(any(f==CRUDE and n for f,n in o.data["rack"].values()))

    def test_a_well_that_still_gives_oil_is_not_forgotten(self):
        """The list of sights holds 512 places. The pool with a finished shaft had dropped out of it."""
        from oil import CRUDE, Oil
        o=Oil.__new__(Oil)
        near,far,empty=[-56,72,120],[-472,-40,56],[-90,30,20]
        o.route=SimpleNamespace(data=dict(sites=[dict(block=CRUDE,pos=far)],oil=dict(wells={str(near):{},str(empty):{}},dry=[empty])))
        o.factory=SimpleNamespace(home=[-98,64,22])
        self.assertEqual(o.pools(),[near,far])

    def test_an_empty_pool_is_not_visited_again(self):
        w=World(pool=80)
        o=crew(w)
        o.trip()
        self.assertEqual(sorted(n for f,n in o.data["rack"].values()),[0,0,0,16000,WHOLE])
        self.assertEqual(o.pools(),[])
        with self.assertRaises(Blocked): o.trip()

    def test_oil_goes_into_the_distillery_and_naphtha_to_the_turbines(self):
        w=World(pool=1000)
        o=crew(w)
        def refine(n):
            crude=w.tanks[works.OIL_DRUM]
            made=w.tanks[works.NAPHTHA_DRUM]
            used=min(crude[1],n*100,int((WHOLE-made[1])/1.5))
            crude[1]-=used
            made[:]=[FUEL,made[1]+int(1.5*used)]
            self.clock+=n
        with patch.object(oil.time,"sleep",refine): o.work()
        self.assertTrue(o.done())
        self.assertIn("fire",[a for a,_ in w.log])
        self.assertGreaterEqual(w.tanks[works.BURNER][1],oil.FIRST)
        self.assertEqual(o.route.liquids.reserved,{CRUDE,FUEL,NAPHTHA,HYDROGEN,OXYGEN,ACID})
        trips=sum(a=="well" for a,_ in w.log)
        with patch.object(oil.time,"sleep",refine): o.factory.prepare[works.EBF](dict(ticks=800,tickIn=[dict(eu=120)]),20)
        self.assertGreaterEqual(w.tanks[works.BURNER][1],48000)
        self.assertEqual(sum(a=="well" for a,_ in w.log),trips)
        self.assertFalse([r for r in w.bag if r["item"]==D])  # All of them stand on the rack again.

    def test_only_sulfide_is_thrown_away(self):
        for inside,after,kept,thrown in (((ACID,20000),(ACID,20000),0,0),((ACID,50000),(None,0),0,1),((NAPHTHA,12000),(None,0),12000,0),((None,0),(None,0),0,0)):
            with self.subTest(inside=inside):
                w=World()
                o,purged,do=crew(w),[],w.do
                w.bag.clear()
                w.add(D)
                w.blocks[works.ACID_DRUM],w.tanks[works.ACID_DRUM]=D,list(inside)
                def act(action,**a):
                    if action!="purge": return do(action,**a)
                    row=w.bag[a["slot"]]
                    purged.append(row.pop("fluid"))
                    row.pop("amount")
                w.do=act
                o.vent()
                self.assertEqual((w.blocks[works.ACID_DRUM],tuple(w.tanks[works.ACID_DRUM]),o.store(),purged),(D,after,kept,[ACID]*thrown))

    def test_naphtha_is_washed_before_the_new_generators_come(self):
        """The old turbines power the first wash. After it their places go to the new generators, and nothing foreign gets into those."""
        w=World(pool=1000)
        o=crew(w)
        o.trip()
        washer,splitter,on,burned=Counter(),Counter(),{works.STILL:True,works.SPLITTER:True},[]
        machines={works.WASHER:washer,works.SPLITTER:splitter}
        port,do=w.port,w.do
        def machine(action,pos,side="up",item=None,slot=None,count=0):
            if (tank:=machines.get(tuple(pos))) is None: return port(action,pos,side,item,slot,count)
            inputs=("minecraft:water",FUEL,HYDROGEN) if tuple(pos)==works.WASHER else ("minecraft:water",)
            if action=="inspect": return dict(tanks=[dict(fluid=f,amount=n) for f,n in tank.items() if n and (f in inputs)==(side=="up")])
            if action=="fill" and item==lines.FULL:
                w.use(item)
                tank["minecraft:water"]+=1000
            elif action=="fill":
                row=w.bag[slot]
                n=min(row["amount"],16000-tank[row["fluid"]])
                tank[row["fluid"]]+=n
                row["amount"]-=n
                if not row["amount"]: row.pop("fluid"),row.pop("amount")
            elif action=="drain":
                row=w.bag[slot]
                assert not row.get("fluid")
                if row["count"]>1:
                    row["count"]-=1
                    w.bag.append(row:=dict(item=D,count=1))
                fluid=next(f for f in (HYDROGEN,OXYGEN,ACID,NAPHTHA) if tank[f] and f not in inputs)
                row.update(fluid=fluid,amount=tank.pop(fluid))
        def act(action,**a):
            if action!="purge": return do(action,**a)
            row=w.bag[a["slot"]]
            self.assertIn(row.pop("fluid"),(OXYGEN,ACID))
            row.pop("amount")
        w.port,w.do=machine,act
        built=[]
        def build(name):
            built.append((name,o.store()))
            if name=="naphtha generators":
                self.assertGreaterEqual(o.store(),12000)
                fluid,n=w.tanks.pop(works.BURNER)  # Taken down with what was in it, and an empty one takes its place.
                if n: w.add(D,fluid=fluid,amount=n)
                w.tanks[works.BURNER]=[None,0]
        o.route.works=SimpleNamespace(done=lambda n: False,data={},build=build)
        o.route.switch=lambda pos,stand,state=True: on.__setitem__(tuple(pos),state)
        def run(n):
            self.clock+=n
            self.assertFalse(len(built)<2 and on[works.STILL] and on[works.SPLITTER] and washer[FUEL]>=12000 and washer[HYDROGEN]>=2000)
            crude,made=w.tanks[works.OIL_DRUM],w.tanks[works.NAPHTHA_DRUM]
            if on[works.STILL] and (used:=min(crude[1],n*50,int((WHOLE-made[1])/1.5))):
                crude[1]-=used
                made[:]=[FUEL,made[1]+int(1.5*used)]
            if on[works.SPLITTER] and splitter["minecraft:water"]:
                splitter.subtract({"minecraft:water":1000,HYDROGEN:-2000,OXYGEN:-1000})
            if washer[FUEL]>=12000 and washer[HYDROGEN]>=2000 and not washer[NAPHTHA]:
                washer.subtract({FUEL:12000,HYDROGEN:2000,NAPHTHA:-12000})
        w.tanks[works.BURNER]=[FUEL,5000]
        with patch.object(oil.time,"sleep",run):
            o.purify()
            self.assertEqual([n for n,_ in built],["naphtha washer","naphtha cables","naphtha generators","furnace cables"])
            self.assertEqual(w.tanks[works.BURNER][0],NAPHTHA)
            self.assertGreaterEqual(w.tanks[works.BURNER][1],oil.FIRST)
            # The machine row gets its share, and not again before the next look.
            o.factory.stations={}
            for fluid,ready in ((FUEL,()),(NAPHTHA,("row generators",))):  # First as it comes from the distillery, then clean.
                o.route.works.done=lambda n: n in ready
                o.looked=None
                w.blocks[works.ROW_DRUM],w.tanks[works.ROW_DRUM]=D,[None,0]
                o.row()
                self.assertEqual(w.tanks[works.ROW_DRUM][0],fluid)
                self.assertGreaterEqual(w.tanks[works.ROW_DRUM][1],oil.ROW_LOW[fluid])
            walked=list(w.pos)
            w.walk([0,0,0])
            o.row()
            self.assertEqual(w.pos,[0,0,0])
            # Sixty loads of aluminium at once, on one drum of oil.
            o.factory.prepare[works.EBF]=o.fuel
            o.fuel(dict(ticks=800,tickIn=[dict(eu=120)]),60)
        self.assertGreaterEqual(w.tanks[works.BURNER][1],19800)
        self.assertEqual(set(on.values()),{False})  # The furnace needs all four generators for itself.
        self.assertEqual(sum(a=="well" for a,_ in w.log),1)
        self.assertFalse([r for r in w.bag if r.get("fluid")])
        self.assertLessEqual({f for f,_ in o.data["rack"].values()},{None,CRUDE,HYDROGEN,NAPHTHA})


class TestInside(TestCase):
    def test_chemistry_takes_naphtha_from_the_drum_that_has_some(self):
        """The bot asked an empty drum forty times, for the generators had enough and half a drum stood at the machine row."""
        from oil import NAPHTHA, Oil, ROW_FEET
        for row,at in ((27600,works.ROW_DRUM),(500,works.BURNER)):
            o=Oil.__new__(Oil)
            drew,made=[],[]
            o.ample=lambda: (works.BURNER,(2,1,-4))
            o.level=lambda at,feet,**k: (NAPHTHA,row) if at==works.ROW_DRUM else (None,0)
            o.gather=lambda need,tanks=True: made.append((need,tanks))
            o.cells=lambda fluid,at,feet,count,more: (drew.append(at),more(count))
            o.some_naphtha(2000)
            self.assertEqual((drew,made),([at],[(4000,False)]))

    def test_a_row_does_not_count_on_what_is_in_the_generators(self):
        """They held 32000 mB, so nobody emptied the washer, and the bot drew from an empty drum until the run gave up."""
        o=crew(World(20))
        level,asked,poured={works.TALL_DRUM:741,works.BURNER:0},[],[]
        o.route.works.done=lambda n: True
        o.smelting=lambda: True
        o.won=lambda: 0
        o.level=lambda at,feet,**k: (NAPHTHA,level.get(at,0))
        o.rack=o.feed=lambda *a: None
        o.tap=lambda at,feet,side="down": self.assertGreater(level[at],0)
        o.store=lambda fluid=NAPHTHA: 0
        o.pick=lambda fluid=None: dict(item="drum",slot=0)
        def pour(row,at,feet): level[at]+=12000; poured.append(at)
        o.pour=pour
        def gather(need,tanks=True):
            asked.append(tanks)
            if len(asked)>3: level[works.BURNER]=12000  # The first washes run into the generators.
        o.gather=gather
        o.row(works.TALL_DRUM,works.TALL_FEET)
        self.assertEqual((asked[:4],set(poured)),([True,False,False,False],{works.TALL_DRUM}))
        level.update({works.TALL_DRUM:741,works.BURNER:0})
        o.seen.clear()
        o.gather=lambda need,tanks=True: None
        with self.assertRaisesRegex(Blocked,"No naphtha in the drums"): o.row(works.TALL_DRUM,works.TALL_FEET)

    def test_full_generators_count_as_naphtha(self):
        world=World(20)
        oil=crew(world)
        oil.save(clean=True,oil=0,raw=0)
        for x in works.STRONG_ROW: world.blocks[x,1,-8],world.tanks[x,1,-8]=works.TALL_GENERATOR,[NAPHTHA,8000]
        self.assertEqual(oil.inside(),0)  # Not built yet.
        oil.route.works.done=lambda n: n=="strong furnace"
        oil.serve=lambda want: self.fail("There was enough")
        oil.gather(25600)


class TestRubber(TestCase):
    def test_cables_are_coated_with_molten_rubber_once_the_melter_stands_beside_the_assembler(self):
        """A quarter of the resin for the turbines went into pressing plates from two ingots each."""
        from planner import ASSEMBLER, CRAFT, MELTER, RUBBER, Graph
        melt=dict(id=MELTER+"/extract_rubber_ingot",type=MELTER,ticks=1,**{"in":[dict(items=[RUBBER],count=1)],"out":[dict(fluids=["g:rubber"],count=144)]})
        wire=dict(items=["g:tin_single_wire"],count=1)
        coat=dict(id=ASSEMBLER+"/cover_tin",type=ASSEMBLER,ticks=100,tickIn=[dict(eu=7)],**{"in":[dict(fluids=["g:rubber"],count=144),wire],"out":[dict(items=["g:tin_single_cable"],count=1)]})
        hand=dict(id="g:tin_cable",type=CRAFT,**{"in":[wire,dict(items=["g:rubber_plate"],count=1)],"out":[dict(items=["g:tin_single_cable"],count=1)]})
        graph,power=Graph(dict(recipes=[melt,coat,hand])),dict(electric=True,volts=32)
        first=lambda stations: graph.options("g:tin_single_cable",Counter(),stations)[0]["id"]
        self.assertEqual(first({ASSEMBLER:power,MELTER:power}),"g:tin_cable")
        self.assertEqual(first({ASSEMBLER:dict(power,feeder=power),MELTER:power}),ASSEMBLER+"/cover_tin")

    def test_two_rubber_plates_still_come_from_the_machine(self):
        """A few plates are hammered to save steam, but nobody hammers rubber. The turbines stopped at the last part for that."""
        from planner import Factory, Graph
        from runner import Blocked
        sheet=dict(id="g:press/sheet",type="g:press",ticks=10,tickIn=[dict(eu=7)],**{"in":[dict(items=["g:rubber_ingot"],count=2)],"out":[dict(items=["g:rubber_plate"],count=1)]})
        def walk(*a,**k): raise Blocked("at the machine")
        bag=Counter({"g:rubber_ingot":8})
        driver=SimpleNamespace(features=set(),shafts=[],state=lambda: dict(items=[],pos=[0,64,0]),walk=walk,left=lambda i: None)
        factory=Factory(Graph(dict(recipes=[sheet])),driver)
        factory.stock=factory.holdings=lambda: Counter(bag)
        factory.home=[0,64,0]
        factory.stations["g:press"]=dict(electric=True,volts=32,own=True,pos=[1,64,0],stand=[0,64,0],block="g:press")
        with self.assertRaisesRegex(Blocked,"at the machine"): factory.ensure("g:rubber_plate",2)


if __name__=="__main__": main()
