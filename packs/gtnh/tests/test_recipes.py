import gc,gzip,importlib.util,json,os,random,re,tempfile,time,unittest
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def module(name):
    spec=importlib.util.spec_from_file_location("gtnh_"+name,ROOT/f"{name}.py"); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
R,ORES,LINES=module("recipes"),module("ores"),module("lines")
REAL=Path(os.environ.get("AUTOPLAYER_CATALOGUE",Path(tempfile.gettempdir())/"cat.json"))  # An export of the current pack, never part of the repo.

# A made-up export in the form of the 1.7.10 bridge.
def p(names,n=1,**k):
    names=[names] if isinstance(names,str) else list(names)
    return {("fluids" if names[0].startswith("fluid:") else "items"):names,"count":n,**k}
def gt(id,kind,ins,outs,eu=30,ticks=200,**k):
    return {"id":id,"type":"gregtech:gt.recipe."+kind,"in":ins,"out":outs,"tickIn":[{"eu":eu,"voltage":eu,"amps":1}] if eu else [],"tickOut":[],"ticks":ticks,**k}
def craft(id,ins,out): return {"id":id,"type":"minecraft:crafting","in":ins,"out":[out],"width":3,"height":3}
def smelt(id,a,b): return {"id":id,"type":"minecraft:smelting","in":[p(a)],"out":[p(b)],"ticks":200}
KEEP=dict(chance=0,maxChance=10000)
CIRCUIT=lambda n:p(f"gregtech:gt.integrated_circuit:{n}",**KEEP)


def toy():
    return {"skipped":3,"recipes":[
        smelt("s1","x:raw:1","x:ingot:1"),smelt("s2","x:dust:1","x:ingot:1"),
        gt("m1","macerator",[p("x:raw:1")],[p("x:dust:1",2),p("x:stone:0",1,chance=5000,maxChance=10000)],eu=2,ticks=400),
        gt("m2","macerator",[p("x:ingot:1")],[p("x:dust:1")],eu=2,ticks=100),
        craft("c1",[p("x:ingot:1")]*9,p("x:block:1")),craft("c2",[p("x:block:1")],p("x:ingot:1",9)),
        gt("b1","metalbender",[p("x:ingot:1"),CIRCUIT(1)],[p("x:plate:1")],eu=24,ticks=50),
        craft("h1",[p("x:tool:12"),p("x:ingot:1"),{"empty":True},p("x:ingot:1")],p("x:plate:1")),
        craft("t1",[p("x:ingot:1")]*6+[p("x:stick:32767")],p("x:tool:12")),
        craft("w1",[p(["x:log:32767"])],p("x:stick:0",4)),
        craft("g1",[p("x:plate:1")]*8+[p("x:board:0")],p("x:machine:0")),
        gt("a1","assembler",[p("x:plate:1",2),p("fluid:glue",100)],[p("x:board:0")],eu=30),
        gt("r1","macerator",[p("x:machine:0")],[p("x:dust:1",8)],eu=2),
        gt("f1","extractor",[p("x:log:5")],[p("fluid:glue",50)],eu=2)],
        "names":{"x:raw:1":{"name":"Raw Tin","ore":["rawOreTin"]},"x:ingot:1":{"name":"Tin Ingot","ore":["ingotTin"]},"x:dust:1":{"name":"Tin Dust","ore":["dustTin"]},"x:plate:1":{"name":"Tin Plate","ore":["plateTin"]},
            "x:block:1":{"name":"Block","ore":["blockTin"]},"x:tool:12":{"name":"Hammer","ore":["craftingToolHardHammer"]},"x:log:5":{"name":"Log","ore":["logWood"]},"x:machine:0":{"name":"Machine"}}}


def replay(test,plan,have=()):
    """Do the jobs in the order of their start times with nothing but the shopping list. Written without a look at how the plan was counted."""
    book=plan.book; bag=Counter()
    for part in (plan.raw,plan.unknown,plan.used): bag.update(part)
    bag.update(plan.first); debt=set(plan.circulate)  # What goes round is used load by load, so within one job it may be owed.
    for job in sorted(plan.jobs,key=lambda j:(j["start"],j["end"],j["group"])):
        for n in job["after"]: test.assertLessEqual(plan.jobs[n]["end"],job["start"]+.11,job["makes"])
        r=next(r for r in (book.recipes[k] for k in book.makers[book.index[job["makes"]]]) if r.id==job["recipe"]); picks=plan.state.picks[job["item"]]
        for (g,n,kind),i in zip(r.ins,picks):
            test.assertIn(i,book.groups[g]); take=n*job["runs"] if kind==R.USED else n if kind==R.KEPT else job["runs"]/book.uses[i]
            if i not in debt: test.assertGreater(bag[i],take-1e-3,f"{job['makes']} lacks {book.names[i]}")
            if kind!=R.KEPT: bag[i]-=take
            if kind==R.USED and r.type=="minecraft:crafting" and i in book.keeps: bag[book.keeps[i]]+=take
        for i,n in r.outs: bag[i]+=n*job["runs"]
    for i,n in bag.items(): test.assertGreater(n,-1e-3,"owed at the end: "+book.names[i])
    for i,n in plan.want.items(): test.assertGreater(bag[i],n-1e-3)


def plan(data,want,have=None,tier="lv",**k): return R.Planner(R.Book.of(data),tier,**k).plan(want,have)
def by(plan,name): return next(j for j in plan.jobs if j["makes"]==name)


class Reading(unittest.TestCase):
    def test_streaming_in_tiny_pieces_and_gzip(self):
        with tempfile.TemporaryDirectory() as d:
            plain,packed=Path(d)/"a.json",Path(d)/"b.json.gz"; text=json.dumps(toy(),indent=1); plain.write_text(text,encoding="utf8")
            with gzip.open(packed,"wt",encoding="utf8") as f: f.write(text)
            for size in (1,7,1<<20):
                rows=list(R.stream(plain,size)); self.assertEqual([r[1] for r in rows if r[0]=="recipes"],toy()["recipes"]); self.assertIn(("skipped",3),rows)
                self.assertEqual({r[1]:r[2] for r in rows if r[0]=="names"},toy()["names"])
            for path in (plain,packed):
                book=R.Book.load(path); self.assertEqual((book.profile,book.skipped,len(book.recipes)),("gt5",3,14)); replay(self,R.Planner(book,"lv").plan({"x:machine:0":1}))
            plain.write_text(text[:-30]); self.assertRaises(ValueError,lambda:list(R.stream(plain,50)))

    def test_no_names_of_a_pack_in_the_logic(self):
        self.assertEqual(re.findall(r"gtceu|gregtech|minecraft:|IC2|ingot[A-Z]|craftingTool",(ROOT/"recipes.py").read_text(encoding="utf8")),[])

    def test_any_damage_and_no_damage(self):
        b=R.Book.of(toy()); stick=next(r for r in b.recipes if r.id=="w1"); self.assertEqual([b.names[i] for i in b.groups[stick.ins[0][0]]],["x:log:5"])
        d=toy(); d["recipes"].append(craft("z",[p("x:plate")],p("x:thing:0")))  # Without a number, 0 is meant. There is no plate 0, only plate 1.
        self.assertEqual(plan(d,{"x:thing:0":1}).missing["unknown"],{"x:plate:0":1})

    def test_ore_names(self):
        d={"recipes":[gt("a","assembler",[p("a:ingot:0")],[p("a:gear:0")]),craft("b",[p("a:ingot:0")],p("a:cup:0")),craft("c",[{"ore":"ingotTin","count":1}],p("a:bowl:0")),smelt("s","b:raw:0","b:ingot:7")],
           "names":{"b:ingot:7":{"name":"Other Tin","ore":["ingotTin"]},"a:ingot:0":{"name":"Tin","ore":["ingotTin"]},"b:raw:0":{"name":"Raw","ore":["rawOreTin"]}}}
        self.assertEqual(plan(d,{"a:gear:0":3}).shopping,{"b:raw:0":3})  # A machine takes the ingot of another mod.
        self.assertEqual(plan(d,{"a:bowl:0":3}).shopping,{"b:raw:0":3})
        self.assertEqual(plan(d,{"a:cup:0":3}).missing["unknown"],{"a:ingot:0":3})  # The workbench only takes what the recipe lists.

    def test_circuit_is_a_setting_and_a_mold_stays(self):
        d=toy(); d["recipes"].append(gt("e","extruder",[p("x:ingot:1",2),p("x:mold:3",**KEEP)],[p("x:rod:1")])); d["recipes"].append(craft("mo",[p("x:plate:1")]*4,p("x:mold:3")))
        one=plan(d,{"x:rod:1":50}); self.assertEqual(by(one,"x:mold:3")["runs"],1); self.assertEqual(by(one,"x:rod:1")["keeps"],["x:mold:3"]); self.assertEqual(by(one,"x:plate:1")["circuit"],1); replay(self,one)
        self.assertNotIn("x:mold:3",[j["makes"] for j in plan(d,{"x:rod:1":50},{"x:mold:3":1}).jobs])

    def test_display_name_and_unknown(self):
        self.assertEqual(plan(toy(),{"tin plate":1}).jobs[-1]["makes"],"x:plate:1")
        with self.assertRaisesRegex(R.NoWay,"not in the export"): plan(toy(),{"x:nothing":1})


class Choosing(unittest.TestCase):
    def test_grinds_ore_but_never_a_machine(self):
        dear=R.settings(); dear["profiles"]["gt5"]["raw"].insert(0,["x:raw:1",6])
        one=R.Planner(R.Book.of(toy(),dear),"lv").plan({"x:ingot:1":64}); self.assertEqual(one.shopping,{"x:raw:1":32}); replay(self,one)
        self.assertEqual(plan(toy(),{"x:ingot:1":64}).shopping,{"x:raw:1":64})  # Cheap ore is not worth the time in the macerator.
        book=R.Book.of(toy()); self.assertEqual([r.id for r in book.recipes if r.bad],["c2","r1"]); self.assertEqual(book.recipes[12].bad,"recycling")
        self.assertNotIn("x:machine:0",R.Planner(book,"lv").plan({"x:dust:1":8},{"x:machine:0":5}).show())

    def test_nothing_from_itself(self):
        d={"recipes":[smelt("a","x:dust:1","x:ingot:1"),gt("b","macerator",[p("x:ingot:1")],[p("x:dust:1",3)])],"names":{"x:ingot:1":{"name":"i","ore":["ingotTin"]},"x:dust:1":{"name":"d","ore":["dustTin"]}}}
        with self.assertRaisesRegex(R.NoWay,"only be made from itself"): plan(d,{"x:ingot:1":1})
        self.assertEqual(plan(d,{"x:ingot:1":3},{"x:ingot:1":2,"x:dust:1":1}).named(plan(d,{"x:ingot:1":3},{"x:ingot:1":2,"x:dust:1":1}).used),{"x:ingot:1":2,"x:dust:1":1})

    def test_random_packs_never_run_in_circles(self):
        rnd=random.Random(5); made=0
        for _ in range(40):
            things=[f"x:t:{i}" for i in range(14)]+[f"fluid:f{i}" for i in range(4)]; rows=[]
            for k in range(40):
                ins=[p(rnd.sample(things[:14],rnd.choice((1,1,2))) if rnd.random()<.8 else rnd.choice(things[14:]),rnd.choice((1,2,3,9)),**(KEEP if rnd.random()<.1 else {})) for _ in range(rnd.choice((1,1,2,3)))]
                outs=[p(rnd.choice(things),rnd.choice((1,2,4,9)),**(dict(chance=2500,maxChance=10000) if n and rnd.random()<.5 else {})) for n in range(rnd.choice((1,1,2,3)))]
                rows.append(craft(f"c{k}",ins,outs[0]) if rnd.random()<.3 else gt(f"g{k}",rnd.choice(("mixer","assembler","chemicalreactor")),ins,outs,rnd.choice((8,30,100)),rnd.choice((20,400))))
            names={"x:t:0":{"name":"a","ore":["rawOreA"]},"x:t:1":{"name":"b","ore":["rawOreB"]}}
            planner=R.Planner(R.Book.of({"recipes":rows,"names":names}),"mv")
            for goal in planner.book.names:
                i=planner.book.index[goal]
                self.assertFalse(planner.state.picks[i] and planner.loops(planner.state,planner.state.picks[i],i))
                if planner.state.cost[i]<R.inf: replay(self,planner.plan({goal:rnd.choice((1,10,200))},{rnd.choice(things):20} if rnd.random()<.5 else None)); made+=1
        self.assertGreater(made,200)

    def test_cheaper_way_that_only_shows_late(self):
        """A nugget costs less than what it is made from, so one pass from cheap to dear is not enough."""
        d={"recipes":[smelt("a","x:raw:1","x:ingot:1"),gt("n","mixer",[p("x:ingot:1")],[p("x:bit:1",90)],eu=2,ticks=2),gt("g","assembler",[p("x:bit:1")],[p("x:gear:0")],eu=2,ticks=2),gt("h","assembler",[p("x:raw:2")],[p("x:gear:0")],eu=2,ticks=2)],
           "names":{"x:raw:1":{"name":"r","ore":["oreTin"]},"x:raw:2":{"name":"s","ore":["rawOreLead"]}}}
        one=plan(d,{"x:gear:0":90}); self.assertEqual(one.shopping,{"x:raw:1":1}); self.assertIn("mostly less raw material",by(one,"x:gear:0")["why"])

    def test_stock_first_and_only_as_long_as_it_lasts(self):
        d=toy(); d["recipes"]+=[gt("alt","assembler",[p("x:scrap:0")],[p("x:board:0")]),gt("sc","mixer",[p("x:raw:1",10)],[p("x:scrap:0")])]; self.assertNotIn("x:scrap:0",by(plan(d,{"x:board:0":4}),"x:board:0")["uses"])
        self.assertEqual(by(plan(d,{"x:board:0":4},{"x:scrap:0":10}),"x:board:0")["uses"],{"x:scrap:0":4})
        few=plan(d,{"x:board:0":40},{"x:scrap:0":10,"x:plate:1":30,"an:unknown:3":4}); self.assertEqual(by(few,"x:board:0")["uses"],{"x:plate:1":80,"fluid:glue":4000}); self.assertEqual(by(few,"x:plate:1")["amount"],64); replay(self,few)  # 50 are needed, that nearly fills a load.

    def test_reasons(self):
        self.assertRegex(by(plan(toy(),{"x:plate:1":64}),"x:plate:1")["why"],r"^best of 2 ways: .* for crafting from Tin Ingot, mostly less raw material$")
        self.assertIn("1 recycling ways left out",by(plan(toy(),{"x:dust:1":64}),"x:dust:1")["why"])


class Machines(unittest.TestCase):
    def test_by_hand_without_a_bender(self):
        one=plan(toy(),{"x:plate:1":64},machines={"macerator":"lv"}); hand=by(one,"x:plate:1"); self.assertTrue(hand["hand"]); self.assertEqual(hand["uses"],{"x:ingot:1":128}); self.assertEqual(hand["tools"],["x:tool:12"])
        self.assertEqual(by(one,"x:tool:12")["runs"],1); self.assertEqual(one.missing["needs"],[]); replay(self,one)
        self.assertEqual(by(plan(toy(),{"x:plate:1":200},machines={}),"x:tool:12")["runs"],4)  # 64 crafts from one tool.

    def test_says_what_is_missing(self):
        one=plan(toy(),{"x:machine:0":1},machines={"metalbender":"lv"}); self.assertEqual([m.split(".")[-1] for m in one.missing["needs"]],["assembler (lv)","extractor (ulv)"])
        self.assertEqual(plan(toy(),{"x:machine:0":1},without=["assembler"]).missing["needs"],["gregtech:gt.recipe.assembler (lv)"])

    def test_tier_heat_and_clean_room(self):
        d={"recipes":[gt("e","blastfurnace",[p("minecraft:sand:0")],[p("x:steel:0")],eu=480,special=1700,ticks=1000),gt("c","circuitassembler",[p("minecraft:sand:0")],[p("x:chip:0")],eu=120,conditions=["cleanroom"])],"names":{}}
        with self.assertRaisesRegex(R.NoWay,"needs hv power"): plan(d,{"x:steel:0":1},tier="lv")
        self.assertEqual(plan(d,{"x:steel:0":1},tier="mv").missing["needs"],[])  # Two hatches carry it one tier up.
        self.assertIn("1700 K, there is 900",plan(d,{"x:steel:0":1},tier="hv",machines={"blastfurnace":{"tier":"hv","heat":900}}).missing["needs"][0])
        self.assertEqual(plan(d,{"x:steel:0":1},tier="hv",machines={"blastfurnace":{"tier":"hv","heat":1801}}).missing["needs"],[])
        self.assertEqual(plan(d,{"x:chip:0":1},tier="mv").missing["needs"],["cleanroom"]); self.assertEqual(plan(d,{"x:chip:0":1},tier="mv",allow=["cleanroom"]).missing["needs"],[])

    def test_overclock_batches_and_two_machines(self):
        lv,hv=(plan(toy(),{"x:plate:1":128},tier="hv",machines={"metalbender":{"tier":t,"count":c}}) for t,c in (("lv",1),("hv",2)))
        a,b=by(lv,"x:plate:1"),by(hv,"x:plate:1"); self.assertEqual((a["loads"],a["per_load"],a["seconds"]),(2,64,320)); self.assertEqual(b["seconds"],64*12.5/20); self.assertEqual(b["eu"],24*16)

    def test_last_load_is_filled(self):
        for n,runs in ((7,70),(12,128)): j=by(plan(toy(),{"x:machine:0":n}),"x:plate:1"); self.assertEqual((j["runs"],j["loads"]),(runs,2))  # 70 leaves the second load almost empty, 120 nearly fills it.


IRON,GEM,CHARGED="{00000000aa}","{00000000bb}","{00000000cc}"
WRENCH="gregtech:gt.metatool.01:16"
def marks():
    """The form with NBT marks. Two wrenches that differ only in their metal, and buckets that stay."""
    return {"recipes":[smelt("s","x:raw:1","x:ingot:1"),craft("wi",[p("x:ingot:1")]*5,p(WRENCH,nbt=IRON)),craft("wd",[p("minecraft:dirt:0")],p(WRENCH,nbt=GEM)),
        craft("pipe",[p(WRENCH),p("x:ingot:1")],p("x:pipe:0")),craft("mud",[p(["minecraft:water_bucket:0","x:bottle:0"]),p("minecraft:dirt:0")],p("x:mud:0")),
        gt("fill","canner",[p("minecraft:bucket:0"),p("fluid:water",1000)],[p("minecraft:water_bucket:0")]),craft("bu",[p("x:ingot:1")]*3,p("minecraft:bucket:0")),
        gt("charge","canner",[p("x:cell:0",nbts=[""])],[p("x:cell:0",nbt=CHARGED)]),craft("ce",[p("x:ingot:1")],p("x:cell:0")),craft("need",[p("x:cell:0",nbt=CHARGED)],p("x:laser:0")),craft("any",[p("x:cell:0")],p("x:lamp:0"))],
        "names":{"x:raw:1":{"name":"Raw","ore":["rawOreIron"]},"x:ingot:1":{"name":"Iron","ore":["ingotIron"]},WRENCH:{"name":"Wrench","ore":["craftingToolWrench"],"max":1,"keeps":WRENCH},
            WRENCH+IRON:{"name":"Iron Wrench","ore":["craftingToolWrench"],"material":"Iron","max":1,"keeps":WRENCH+IRON,"uses":10},WRENCH+GEM:{"name":"Diamond Wrench","ore":["craftingToolWrench"],"material":"Diamond","max":1,"keeps":WRENCH+GEM,"uses":500},
            "minecraft:water_bucket:0":{"name":"Water Bucket","max":1,"keeps":"minecraft:bucket:0"},"minecraft:bucket:0":{"name":"Bucket","max":16},"x:mud:0":{"name":"Mud","max":8}}}


class Marks(unittest.TestCase):
    def test_wrench_with_a_mark_fits_and_lasts_as_long_as_it_says(self):
        one=plan(marks(),{"x:pipe:0":25}); self.assertEqual(one.missing["unknown"],{}); self.assertEqual(by(one,"x:pipe:0")["tools"],[WRENCH+IRON]); self.assertEqual(by(one,WRENCH+IRON)["runs"],3)
        self.assertEqual(one.shopping,{"x:raw:1":40}); replay(self,one)
        self.assertNotIn(WRENCH+IRON,[j["makes"] for j in plan(marks(),{"x:pipe:0":25},{WRENCH:1}).jobs])  # The bag may name it without its mark.

    def test_no_diamond_tools(self):
        self.assertEqual([j["makes"] for j in plan(marks(),{WRENCH:1}).jobs][-1],WRENCH+IRON)  # Any wrench, but not the cheap one of diamond.
        with self.assertRaisesRegex(R.NoWay,"not wanted"): plan(marks(),{WRENCH+GEM:1})
        self.assertEqual(by(plan(marks(),{"x:pipe:0":5},{WRENCH+GEM:3}),"x:pipe:0")["tools"],[WRENCH+IRON])  # Not even when one lies there.
        free=R.settings(); free["profiles"]["gt5"]["ban"]=[]; self.assertEqual(by(R.Planner(R.Book.of(marks(),free),"lv").plan({"x:pipe:0":5}),"x:pipe:0")["tools"],[WRENCH+GEM])

    def test_bucket_stays(self):
        one=plan(marks(),{"x:mud:0":40}); self.assertEqual(by(one,"x:mud:0")["also"],{"minecraft:bucket:0":40}); self.assertEqual(by(one,"x:mud:0")["per_load"],1); self.assertEqual(by(one,"minecraft:bucket:0")["amount"],1); replay(self,one)
        bare=R.settings(); bare["profiles"]["gt5"]["returns"]={}; self.assertEqual(by(R.Planner(R.Book.of(marks(),bare),"lv").plan({"x:mud:0":40}),"minecraft:bucket:0")["amount"],1)  # From the export, not from our list.
        bottle=marks(); bottle["recipes"][5]["in"][0]["items"]=["x:nowhere:0"]; bottle["names"]["x:bottle:0"]={"name":"b","ore":["logWood"]}
        self.assertEqual(by(plan(bottle,{"x:mud:0":4}),"x:mud:0")["also"],{})  # The other choice leaves nothing.

    def test_mark_asked_for_or_none(self):
        laser=plan(marks(),{"x:laser:0":2}); self.assertEqual(by(laser,"x:laser:0")["uses"],{"x:cell:0"+CHARGED:2}); self.assertEqual(by(laser,"x:cell:0"+CHARGED)["uses"],{"x:cell:0":2}); replay(self,laser)
        lit={"x:cell:0"+CHARGED:4}; self.assertEqual(by(plan(marks(),{"x:lamp:0":2},lit),"x:lamp:0")["uses"],{"x:cell:0"+CHARGED:2})
        d=marks(); d["recipes"]=[r for r in d["recipes"] if r["id"]!="ce"]; self.assertEqual(plan(d,{"x:laser:0":2}).missing["unknown"],{"x:cell:0":2})  # A charged cell is no empty one.
        d=marks(); d["recipes"]+=[gt("e","canner",[p("x:cell:0",nbts=[""])],[p("x:can:0")]),craft("m",[p(["x:cell:0","x:cell:0"],nbts=["",CHARGED])],p("x:both:0"))]
        self.assertEqual(by(plan(d,{"x:can:0":2},lit),"x:can:0")["uses"],{"x:cell:0":2}); self.assertEqual(by(plan(d,{"x:both:0":2},lit),"x:both:0")["uses"],{"x:cell:0"+CHARGED:2})

    def test_better_tool_when_it_pays(self):
        d=marks(); steel="{00000000dd}"; d["recipes"]+=[craft("ws",[p("x:ingot:1")]*9,p(WRENCH,nbt=steel)),craft("carve",[p("x:chisel:0"),p("x:ingot:1")],p("x:art:0")),craft("ch",[p("x:ingot:1")],p("x:chisel:0"))]
        d["names"][WRENCH+steel]={"name":"Steel Wrench","material":"Steel","max":1,"keeps":WRENCH+steel,"uses":40}; d["names"]["x:chisel:0"]={"name":"Chisel","keeps":"x:chisel:0","uses":3}
        one=plan(d,{"x:pipe:0":60}); self.assertEqual(by(one,"x:pipe:0")["tools"],[WRENCH+steel]); self.assertEqual(by(one,WRENCH+steel)["runs"],2); replay(self,one)
        art=plan(d,{"x:art:0":7}); self.assertEqual(by(art,"x:chisel:0")["runs"],3); replay(self,art)  # A tool without a tool name.

    def test_modern_pack_keeps_filled_and_empty_apart(self):
        full="{Fluid:water}"; d={"recipes":[{"id":"gtceu:shaped/lamp","type":"minecraft:crafting","in":[p("gtceu:fluid_cell")],"out":[p("gtceu:lamp")]},{"id":"gtceu:canner/fill","type":"gtceu:canner","in":[p("minecraft:dirt")],"out":[p("gtceu:fluid_cell",nbt=full)],"tickIn":[],"tickOut":[],"ticks":5}]}
        self.assertEqual(plan(d,{"gtceu:lamp":1},{"gtceu:fluid_cell"+full:5}).missing["unknown"],{"gtceu:fluid_cell":1})


class Flow(unittest.TestCase):
    def test_by_product_saves_work(self):
        d={"recipes":[gt("a","mixer",[p("minecraft:sand:0")],[p("x:a:0"),p("x:b:0",2)]),gt("b","mixer",[p("minecraft:dirt:0")],[p("x:b:0",4)]),craft("g",[p("x:a:0")]+[p("x:b:0")]*4,p("x:goal:0"))],"names":{}}
        one=plan(d,{"x:goal:0":10}); self.assertEqual(one.shopping,{"minecraft:dirt:0":5,"minecraft:sand:0":10}); self.assertEqual(one.named(one.left),{}); replay(self,one)
        self.assertEqual(len(one.groups[0]),2)  # Neither waits for the other.

    def test_empty_cells_come_back(self):
        d={"recipes":[craft("e",[p("minecraft:sand:0")],p("x:cell:0")),gt("f","canner",[p("x:cell:0"),p("fluid:water",1000)],[p("x:full:0")]),gt("u","chemicalreactor",[p("x:full:0"),p("minecraft:dirt:0")],[p("x:goal:0"),p("x:cell:0")])],"names":{}}
        one=plan(d,{"x:goal:0":640}); self.assertEqual(by(one,"x:cell:0")["amount"],64); self.assertEqual(one.named(one.circulate),{"x:cell:0":64}); replay(self,one)
        self.assertEqual(by(plan(d,{"x:goal:0":5}),"x:cell:0")["amount"],5)
        with_bucket={"recipes":[craft("m",[p("minecraft:water_bucket:0"),p("minecraft:dirt:0")],p("x:mud:0"))],"names":{}}
        self.assertEqual(plan(with_bucket,{"x:mud:0":4}).named(plan(with_bucket,{"x:mud:0":4}).left),{"minecraft:bucket:0":4})

    def test_metal_won_back_from_its_salt(self):
        d={"recipes":[gt("dear","electrolyzer",[p("x:raw:9",50)],[p("x:mg:0")]),gt("kroll","blastfurnace",[p("x:mg:0",2),p("minecraft:sand:0")],[p("x:ti:0"),p("x:salt:0",2)],eu=100),gt("back","electrolyzer",[p("x:salt:0")],[p("x:mg:0")])],
           "names":{"x:raw:9":{"name":"r","ore":["rawOreRuby"]}}}
        one=plan(d,{"x:ti:0":100}); self.assertEqual(one.shopping,{"minecraft:sand:0":100}); self.assertEqual(by(one,"x:mg:0")["recipe"],"back"); self.assertLess(one.first[one.book.index["x:salt:0"]],200); self.assertEqual(one.missing["unknown"],{}); replay(self,one)
        d["recipes"][1]["out"][1]["count"]=1  # Half gets lost. Then the loop does not close, and the ore is needed.
        self.assertIn("x:raw:9",plan(d,{"x:ti:0":100}).shopping)

    def test_net_amounts(self):
        d={"recipes":[gt("grow","greenhouse",[p("x:sapling:0")],[p("x:sapling:0"),p("x:log:0",8)]),gt("half","mixer",[p("fluid:acid",1000),p("minecraft:sand:0")],[p("fluid:acid",900),p("x:goo:0")])],"names":{}}
        tree=plan(d,{"x:log:0":80}); self.assertEqual(tree.missing["unknown"],{"x:sapling:0":1}); self.assertEqual(plan(d,{"x:goo:0":10}).missing["unknown"],{"fluid:acid":1000})

    def test_average_chances(self):
        d={"recipes":[gt("a","mixer",[p("minecraft:sand:0",4,chance=2500,maxChance=10000),p("minecraft:dirt:0")],[p("x:a:0",1,chance=5000,maxChance=10000)])],"names":{}}
        one=plan(d,{"x:a:0":10}); self.assertEqual(one.shopping,{"minecraft:sand:0":20,"minecraft:dirt:0":20}); self.assertTrue(one.jobs[0]["average"]); replay(self,one)

    def test_shopping_list_for_ores(self):
        found,rest=plan(toy(),{"x:machine:0":4}).ores(); self.assertEqual(set(found),{"tin"}); self.assertEqual(set(rest),{"x:log:5"}); self.assertGreater(found["tin"],20)
        self.assertTrue(ORES.sources("tin","lv")); self.assertEqual(ORES.trips(found,ORES.Book(),{"a":(0,0)})["jobs"]["a"]["do"],"prospect")


class HandMadeBook(unittest.TestCase):
    def test_titanium_agrees_with_lines(self):
        """lines.py solves the loops as equations. Both ways have to end at the same amounts."""
        book=LINES.load(); left=LINES.balance(book,"titanium"); one=R.Planner(R.from_lines(),"hv",allow=["cleanroom"]).plan({"titanium_ingot":1000})
        self.assertAlmostEqual(by(one,"rutile")["amount"]/1000,-left["rutile"],delta=.02); self.assertAlmostEqual(one.shopping["carbon_dust"]/1000,-left["carbon_dust"],delta=.02)
        self.assertNotIn("crushed_ruby",one.shopping); replay(self,one)

    def test_ages(self):
        found=R.ages(); self.assertEqual(list(found),["stone","steam","lv","mv","hv","ev","iv"])
        for age,one in found.items():
            if one["plan"]: replay(self,one["plan"])
            self.assertTrue(one["open"],age)
        self.assertEqual(found["mv"]["failed"],{}); self.assertNotIn("aluminium_ingot",found["lv"]["failed"]); self.assertNotIn("diode",found["lv"]["failed"])
        goods=set(LINES.load()["goods"]); names=R.settings()["ages"]["goods"]; steps=json.loads((ROOT/"progression.json").read_text(encoding="utf8"))["ages"]
        self.assertLessEqual({g[0] if isinstance(g,list) else g for g in names.values()},goods); self.assertLessEqual(set(names),{i["name"] for s in steps.values() for m in s for i in m["items"]})


@unittest.skipUnless(REAL.exists(),"no export of the current pack here")
class RealCatalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.book=R.Book.load(REAL); cls.planners={}; gc.collect(); gc.freeze()  # Or Python walks through the whole pack again and again.
    def at(self,tier,**k):
        key=tier,str(k)
        if key not in self.planners: self.planners[key]=R.Planner(self.book,tier,allow=["cleanroom"],**k)
        return self.planners[key]

    def test_known_products(self):
        for tier,name,n in (("hv","good_integrated_circuit",16),("hv","advanced_integrated_circuit",16),("hv","stainless_steel_ingot",64),("hv","hv_machine_hull",4),("hv","lv_machine_hull",8),("iv","iv_machine_hull",16)):
            planner=self.at(tier); start=time.time(); one=planner.plan({"gtceu:"+name:n}); self.assertLess(time.time()-start,3)
            with self.subTest(name):
                replay(self,one); self.assertEqual(one.missing["unknown"],{}); self.assertEqual(one.missing["needs"],[]); self.assertFalse([t for j in one.jobs for t in j["tools"] if "diamond" in t]); found,rest=one.ores()
                for ore in found:
                    if ore in ORES.load()["ores"]: ORES.yields(ore)

    def test_blast_furnace_by_the_book(self):
        one=self.at("lv",without=("electric_blast_furnace","alloy_blast_smelter")).plan({"gtceu:electric_blast_furnace":1}); job=by(one,"gtceu:electric_blast_furnace")
        self.assertEqual({k:v for k,v in job["uses"].items() if "circuit" not in k and "processor" not in k},{"minecraft:blast_furnace":3,"gtceu:heatproof_machine_casing":1,"gtceu:tin_single_cable":2})
        self.assertEqual(sum(v for k,v in job["uses"].items()),9); self.assertNotIn("gtceu:electric_blast_furnace",{j["machine"] for j in one.jobs}); self.assertEqual(one.missing["needs"],[]); replay(self,one)
        self.assertIn("which is what gets built",str(self.at("lv").plan({"gtceu:electric_blast_furnace":1}).missing["needs"]))

    def test_circuit_of_mv_needs_mv(self):
        with self.assertRaisesRegex(R.NoWay,"ilc_chip: needs mv power"): self.at("lv").plan({"gtceu:good_integrated_circuit":1})
        job=by(self.at("hv").plan({"gtceu:good_integrated_circuit":16}),"gtceu:good_integrated_circuit"); self.assertEqual((job["runs"],job["uses"]["gtceu:phenolic_printed_circuit_board"],job["uses"]["gtceu:basic_integrated_circuit"]),(8,8,16))

    def test_iv_mainframe(self):
        planner=self.at("iv"); start=time.time(); one=planner.plan({"gtceu:quantum_processor_mainframe":1,"gtceu:iv_assembler":1}); self.assertLess(time.time()-start,5); self.assertGreater(len(one.jobs),200); replay(self,one)


if __name__=="__main__": unittest.main()
