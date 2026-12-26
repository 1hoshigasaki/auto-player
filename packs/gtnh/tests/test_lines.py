import math,copy,importlib.util,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("gtnh_lines",ROOT/"lines.py"); L=importlib.util.module_from_spec(spec); spec.loader.exec_module(L)


def toy():
    """A made-up pack, so the logic cannot lean on real names."""
    r=lambda m,i,o,eu=30,t=100,**k:{"machine":m,"in":i,"out":o,"eu":eu,"ticks":t,"source":["s",1],"verified":True,**k}
    g=lambda kind="item",**k:{"kind":kind,**k}
    return dict(tiers={"a":32,"b":128,"c":512},ages=["one"],coils=[["cold",1000,"a"],["hot",2000,"b"]],rules={"share_limit":.8},sources={"s":"x"},
        machines={"box":{"name":"Box","share":"same_fluids","overclock":2},"vat":{"name":"Vat","multiblock":True,"share":"coloured_hatches","overclock":4,"no_cleanroom":True,"blocks":{"Wall":10}},
                  "oven":{"name":"Oven","multiblock":True,"share":"separate_buses","overclock":2,"energy_hatches":2,"blocks":{"Heating Coil":16}},
                  "tower":{"name":"Tower","multiblock":True,"share":"never","overclock":2,"blocks":{"Ring":14},"layers":{"block":"Ring","per_layer":7,"base":3,"max":12}}},
        goods={"ore":g(**{"from":{"raw":"mine"}}),"dust":g(),"slag":g(),"bar":g(),"acid":g("fluid"),"spent":g("fluid"),"soot":g("fluid",fuel=5,burnable=True),"stink":g("fluid",void=True),"tool":g()},
        recipes={"grind":r("box",{"ore":1},{"dust":2,"slag":1},chance={"slag":.5}),"cook":r("oven",{"dust":4,"acid":1000},{"bar":1,"spent":1000},eu=100,t=400,heat=1500,circuit=1),
                 "renew":r("vat",{"spent":1000},{"acid":1000},t=200)},
        lines={"bars":{"product":"bar","age":"one","tier":"b","per_hour":90,"steps":["cook","grind","renew>acid"]}})


class Flow(unittest.TestCase):
    def test_loop_and_chance(self):
        b=toy(); self.assertEqual(L.check(b),[])
        for a,c in zip(L.solve(b,"bars"),(1,2,1)): self.assertAlmostEqual(a,c)
        self.assertEqual({g:round(n,6) for g,n in L.balance(b,"bars").items()},{"bar":1,"ore":-2,"slag":1})
        self.assertEqual(L.loops(b,"bars"),{"acid":1000,"spent":1000})

    def test_byproduct_covers_a_step(self):
        b=toy(); b["recipes"]["renew"]["out"]["dust"]=8  # The loop now brings more dust than the oven eats.
        self.assertEqual(L.solve(b,"bars")[1],0); self.assertIn("bars: step grind never runs",L.check(b))

    def test_dropped_step_leaves_no_trace(self):
        b=toy(); b["recipes"]["renew"]["out"]["dust"]=8; b["recipes"]["cook"]["in"]["slag"]=1  # Grinding backwards would eat slag.
        b["recipes"]["dig"]=dict(b["recipes"]["grind"],out={"slag":1},chance={}); b["lines"]["bars"]["steps"].append("dig>slag")
        self.assertAlmostEqual(L.solve(b,"bars")[3],1)

    def test_use_up_step(self):
        b=toy(); b["recipes"]["melt"]=dict(b["recipes"]["grind"],**{"in":{"slag":2},"out":{"tool":1}},chance={}); b["lines"]["bars"]["steps"].append("melt<slag")
        self.assertAlmostEqual(L.balance(b,"bars")["tool"],.5); self.assertNotIn("slag",L.balance(b,"bars"))

    def test_missing_input_is_found(self):
        b=toy(); b["lines"]["bars"]["steps"].remove("grind"); self.assertEqual(L.check(b),["bars: nothing makes dust, and it is neither raw nor bought"])

    def test_bad_data_is_found(self):
        for change,word in ((lambda b:b["recipes"]["cook"].update(machine="none"),"unknown machine"),(lambda b:b["recipes"]["cook"]["in"].update(gold=1),"unknown good"),
                            (lambda b:b["recipes"]["grind"]["chance"].update(slag=2),"bad chance"),(lambda b:b["lines"]["bars"]["steps"].append("fly"),"no recipe fly"),
                            (lambda b:b["lines"]["bars"]["steps"].append("grind"),"same job"),(lambda b:b["goods"]["soot"].update(void=True),"may not be thrown away"),
                            (lambda b:b["recipes"]["cook"].pop("verified"),"checked")):
            b=toy(); change(b); self.assertTrue(any(word in x for x in L.check(b)),(word,L.check(b)))

    def test_ring_between_lines(self):
        b=toy(); b["lines"]["more"]={"product":"dust","age":"one","tier":"b","per_hour":1,"steps":["grind"]}
        b["goods"]["ore"]["from"]={"line":"bars"}; b["recipes"]["cook"]["out"]["ore"]=9; b["lines"]["bars"]["steps"].remove("grind"); b["goods"]["dust"]["from"]={"line":"more"}
        self.assertTrue(any("wait for each other" in x for x in L.check(b)))


class Fate(unittest.TestCase):
    def test_burnable_is_never_thrown_away(self):
        b=toy(); self.assertEqual(L.fate(b,"bars","soot")[0],"burn"); self.assertEqual(L.fate(b,"bars","stink")[0],"void"); self.assertEqual(L.fate(b,"bars","slag")[0],"store")
        for g in ("soot","slag"):
            b["lines"]["bars"]["fate"]={g:"void"}
            with self.assertRaises(L.LineError): L.fate(b,"bars",g)
        b["lines"]["bars"].pop("fate"); b["goods"]["soot"]["void"]=True; self.assertNotEqual(L.fate(b,"bars","soot")[0],"void")


class Size(unittest.TestCase):
    def test_overclock(self):
        b=toy(); r={"eu":30,"ticks":100}
        self.assertEqual(L.overclock(b,"box",r,"a"),(30,100,"a")); self.assertEqual(L.overclock(b,"box",r,"c"),(480,25,"c")); self.assertEqual(L.overclock(b,"vat",r,"c"),(480,6,"c"))
        self.assertEqual(L.overclock(b,"box",{"eu":7,"ticks":1},"c")[1],1)
        self.assertEqual(L.overclock(b,"box",{"eu":120,"ticks":10},"a"),(120,10,"b")); self.assertEqual(L.overclock(b,"oven",{"eu":120,"ticks":10},"a"),(120,10,"a"))

    def test_plan(self):
        p=L.plan(toy(),"bars"); s={x["recipe"]:x for x in p["steps"]}
        self.assertAlmostEqual(s["cook"]["load"],.5); self.assertEqual(s["cook"]["coil"],1); self.assertEqual((s["grind"]["eu"],s["grind"]["ticks"]),(120,50))
        self.assertEqual(p["machine_count"],3); self.assertEqual(p["bottleneck"]["step"],"cook"); self.assertAlmostEqual(p["bottleneck"]["line_could_make"],180)
        self.assertAlmostEqual(p["average_eu"],100*.5+120*.125+120*90*50/72000); self.assertAlmostEqual(p["fluids"]["acid"],25); self.assertEqual(p["blocks"]["hot Heating Coil"],16)
        self.assertEqual({m["machine"]:m["count"] for m in L.plan(toy(),"bars",900)["machines"]}["oven"],5)

    def test_sharing(self):
        b=toy(); s=lambda r,m,**k:dict(recipe=r,machine=m,tier="b",cleanroom=False,load=.3,**k)
        b["recipes"].update(x=dict(b["recipes"]["cook"],circuit=2),y=dict(b["recipes"]["cook"],**{"in":{"ore":1,"spent":5}}))
        self.assertTrue(L.may_share(b,s("cook","oven"),s("x","oven"))); self.assertFalse(L.may_share(b,s("cook","oven"),s("cook","oven")))
        self.assertFalse(L.may_share(b,s("cook","box"),s("y","box"))); self.assertFalse(L.may_share(b,s("cook","tower"),s("x","tower"))); self.assertTrue(L.may_share(b,s("cook","vat"),s("y","vat")))
        self.assertEqual(len(L.pack(b,[s("cook","vat"),s("x","vat"),s("y","vat")])),2)  # 0.9 is over the limit.

    def test_cleanroom_and_tower(self):
        b=toy(); b["recipes"]["grind"].update(cleanroom=True,also=["vat"]); self.assertTrue(L.plan(b,"bars")["cleanroom"]); self.assertFalse(L.plan(b,"bars",large=True)["cleanroom"])
        b["recipes"]["renew"].update(machine="tower",out={"acid":1000,"soot":1,"stink":1}); self.assertEqual(L.plan(b,"bars")["blocks"]["Ring"],21)

    def test_network(self):
        b=toy(); b["lines"]["dusts"]={"product":"dust","age":"one","tier":"b","per_hour":1,"steps":["grind"]}; b["lines"]["bars"]["steps"].remove("grind"); b["goods"]["dust"]["from"]={"line":"dusts"}
        n=L.network(b,{"bars":10,"dusts":7}); self.assertEqual(n["order"],["dusts","bars"]); self.assertAlmostEqual(n["plans"]["dusts"]["per_hour"],47); self.assertAlmostEqual(n["raw"]["ore"],23.5)
        b["goods"]["dust"]["from"]={"line":"dusts","part":"workshop","per":.5}; self.assertAlmostEqual(L.network(b,{"bars":10})["plans"]["dusts"]["per_hour"],20)


class Pack(unittest.TestCase):
    book=L.load()
    def test_sound(self): self.assertEqual(L.check(self.book),[])

    def test_every_line_can_be_planned(self):
        for n in self.book["lines"]:
            p=L.plan(self.book,n); self.assertTrue(p["blocks"],n)
            for g in p["byproducts"]:
                if p["byproducts"][g]["do"]=="void": self.assertIn(g,("hydric_sulfide","water","carbon_dioxide"))

    def test_known_numbers(self):
        # Each worked out by hand from the recipes.
        need=lambda n:{g:round(-a,3) for g,a in L.balance(self.book,n).items() if a<0}
        self.assertEqual(need("titanium"),{"rutile":3,"carbon_dust":2}); self.assertEqual(need("solar_silicon"),{"silicon_dust":1})
        self.assertEqual(need("chrome"),{"crushed_ruby":2,"sodium_hydroxide":.222}); self.assertEqual(need("sulfuric_acid"),{"sulfur":.001,"oxygen":3,"water":1})
        self.assertNotIn("phenol",need("polybenzimidazole"))
        self.assertAlmostEqual(L.balance(self.book,"benzene")["creosote"],250/400)
        self.assertEqual(L.plan(self.book,"steel_primitive",40)["machine_count"],4)  # 360 seconds an ingot.

    def test_goods_that_somebody_has_to_make_count_as_handwork(self):
        self.assertEqual(L.hands(self.book,"titanium"),{})  # Carbon has a line of its own.
        self.assertEqual({g for n in self.book["lines"] for g in L.hands(self.book,n)},set())  # Nothing is without a line any more. Keep it so.
        toy_book=toy(); toy_book["goods"]["ore"]["feeder"]="somebody"; self.assertEqual(L.hands(toy_book,"bars"),{"ore":"somebody"})
        self.assertEqual(L.hands(self.book,"solar_silicon"),{})
        self.assertNotIn("creosote",L.hands(self.book,"benzene"))  # It makes that itself.
        for n in self.book["lines"]: self.assertTrue(all(L.hands(self.book,n).values()),n)

    def test_guesses_say_so(self):
        for n,r in self.book["recipes"].items():
            if not r["verified"]: self.assertTrue(r.get("note") or r["source"][0] in ("dust","ingot","maps","crack","elec","cent"),n)

    def test_new_lines_by_hand(self):
        need=lambda n:{g:round(-a,3) for g,a in L.balance(self.book,n).items() if a<0}
        self.assertEqual(need("coolant"),{"lapis_dust":.001,"distilled_water":1})
        self.assertEqual(need("ruridit"),{"ruthenium_dust":.667,"iridium_dust":.333})
        self.assertNotIn("plutonium_ingot",need("radon")); self.assertNotIn("plutonium_dust",need("radon"))
        self.assertNotIn("sulfuric_acid",need("platinum_powder")); self.assertNotIn("calcium_dust",need("iridium"))
        self.assertEqual(L.loops(self.book,"radon"),{"plutonium_dust":1,"plutonium_ingot":64})
        for n in ("pvc","argon","hssg","hsss","graphene","industrial_tnt","palladium","rhodium","ruthenium","osmium","iridium","circuit_ev_workstation","circuit_iv_mainframe","drilling_fluid"): self.assertIn(n,self.book["lines"])

    def test_nobody_waits_for_a_blast_furnace(self):
        """Rule scale: every line that melts at 1500 K or more has a size, except those that a bigger form of it replaces."""
        hot={n for n in self.book["lines"] if any(self.book["recipes"][r].get("heat",0)>=1500 for r,_,_ in L.steps(self.book,n))}
        self.assertEqual(hot-set(self.book["scale"]),{"gaas_crystals","rutile_early"})
        for n,s in self.book["scale"].items():
            got=L.scale(self.book,n); self.assertTrue(got["machines"],n); self.assertLessEqual(got["alone"],got["hours"]*got["slow_count"]+1e-6,n); self.assertTrue(s["for"],n)
        tpv=L.scale(self.book,"tpv"); self.assertEqual(tpv["slow_count"],5)  # 125 s an ingot, 128 an hour.
        self.assertAlmostEqual(tpv["alone"],1024*125/3600,places=3); self.assertGreater(L.scale(self.book,"tpv",hours=2)["slow_count"],15)
        b=copy.deepcopy(self.book); b["scale"]["none"]=dict(b["scale"]["tpv"]); self.assertIn("scale: no line called none",L.check(b))

    def test_pollution_is_off_in_this_run(self):
        self.assertIn("switched off",self.book["rules"]["pollution"])

    def test_the_later_part(self):
        whole=L.whole(self.book); self.assertEqual(set(self.book["later"]["lines"])&set(self.book["lines"]),set()); self.assertEqual(whole["lines"]["kevlar"]["age"],"uv")
        self.assertNotIn("uv",self.book["ages"]); self.assertGreater(L.network(whole,{"kevlar":1})["average_eu"],0)

    def test_forecast(self):
        f=L.forecast(self.book,{"steel_fast":2000},24,"lv"); rows={w["good"]:w for w in f["ores"]}
        self.assertEqual({w["tool"] for w in f["ores"]},{"steel_hammer"}); iron=rows["iron_dust"]; self.assertAlmostEqual(iron["amount"],2000,places=3)
        self.assertGreater(iron["raw_ore"]*3.0001,2000-1); self.assertEqual(iron["low"]%64,0); self.assertGreaterEqual(iron["full"],iron["low"]+2000)
        self.assertGreater(iron["dig_hours"],iron["raw_ore"]/6000); self.assertLess(iron["dig_hours"],iron["raw_ore"]/2000)  # Near the measured 4400 an hour.
        twice=L.forecast(self.book,{"steel_fast":4000},24,"lv"); self.assertAlmostEqual(next(w for w in twice["ores"] if w["good"]=="iron_dust")["amount"],2*iron["amount"],places=3)

    def test_forecast_of_every_tier(self):
        for age in ("lv","mv","hv","ev","iv"):
            f=L.forecast(self.book,L.goal(self.book,age),24,age); need=L.network(self.book,{n:a/24 for n,a in L.goal(self.book,age).items()})["raw"]
            self.assertEqual({w["good"] for w in f["ores"]}|set(f["rest"])|set(f["none"]),set(need))
            for w in f["ores"]: self.assertGreaterEqual(w["on_the_side"],0); self.assertLess(w["low"],w["full"]); self.assertGreater(w["veins"] or w["on_the_side"],0)
        early=L.forecast(self.book,{"titanium":100},24,"mv"); self.assertFalse(any(w["dimension"] in ("moon","mars","end") for w in early["ores"]))
        with self.assertRaises(L.LineError): L.goal(self.book,"cheese")

    def test_chores(self):
        for n in self.book["lines"]:
            every=[math.inf if c["every"] is None else c["every"] for c in L.chores(self.book,n)]; self.assertEqual(every,sorted(every,reverse=True)); self.assertTrue(all(x>0 for x in every))
        kinds=lambda n:{(c["kind"],c["what"]) for c in L.chores(self.book,n)}
        self.assertIn(("hand","steel_bbf"),kinds("steel_primitive")); self.assertIn(("repair","steel_ebf_oxygen"),kinds("steel_fast")) if "steel_ebf_oxygen" in self.book["recipes"] else None
        self.assertIn("once",{k for k,_ in kinds("titanium")}); self.assertNotIn("water",{g for n in self.book["lines"] for k,g in kinds(n) if k=="bring"})
        self.assertAlmostEqual(next(c["every"] for c in L.chores(self.book,"rutile") if c["kind"]=="bring"),1728/120,places=3)

    def test_logic_names_no_goods(self):
        text=(ROOT/"lines.py").read_text(encoding="utf8").lower()
        names=[n for k in ("goods","recipes","machines") for n in self.book[k] if "_" in n]+["gregtech","gtnh","titanium","sulf"]
        self.assertEqual([n for n in names if n in text.replace("packs/gtnh/lines.py","")],[])


if __name__=="__main__": unittest.main()
