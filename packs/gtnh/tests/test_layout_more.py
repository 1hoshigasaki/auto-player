"""Cells on both sides of a machine, the other multiblocks, and what a full tank may throw away."""
import copy,re,sys,unittest
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(HERE))
import base,layout,lines

BOOK=lines.load(); PLAN=base.plan("iv"); FACTS=layout.facts(); MADE={}
def made(name):
    if name not in MADE: MADE[name]=layout.plan(name,p=PLAN,book=BOOK)
    return copy.deepcopy(MADE[name])
def all_of(l,kind,**k): return [b for b in l["blocks"] if b["kind"]==kind and all(b.get(x)==y for x,y in k.items())]
def one(l,kind,**k): return all_of(l,kind,**k)[0]
def spot(l,at): return next(b for b in l["blocks"] if b["at"]==list(at))


class Case(unittest.TestCase):
    def found(self,l,word,f=None):
        bad=layout.check(l,PLAN,(),BOOK,f); self.assertTrue(any(word in b for b in bad),f"{word!r} not in {bad}")
    def sound(self,*names):
        for n in names:
            with self.subTest(n): self.assertEqual(layout.check(made(n),PLAN,(),BOOK),[])


class Cells(Case):
    def test_the_lines_hold(self): self.sound("ethylene_early","glycerol","chlorine","iron_chloride","hydrochloric_acid")

    def test_the_book_and_the_cells_agree(self):
        for step,c in FACTS["cells"]["recipes"].items():
            r=BOOK["recipes"][step]; self.assertTrue({"in","out"}&set(c),step); self.assertIn(c["link"],FACTS["links"],step)
            for side in ("in","out"):
                if side in c: good,n=c[side]; self.assertEqual(r[side].get(good),n*FACTS["cells"]["litres"],(step,side))
            for g in c.get("lost",()): self.assertIn(g,r["out"],step)

    def test_a_filling_and_an_emptying_canner_share_one_chest(self):
        l=made("glycerol"); m=one(l,"machine",recipe="glycerol"); box=layout.go(m["at"],m["front"]); self.assertEqual(spot(l,box)["kind"],"buffer")
        low,high=spot(l,layout.go(box,"down")),spot(l,layout.go(box,"up")); self.assertEqual((low["mode"],low["good"],high["mode"],high["good"]),("fill","methanol","empty","glycerol"))
        self.assertEqual([b["covers"][b["front"]]["item"] for b in (m,low,high)],["methanol cell","empty cell","glycerol cell"]); self.assertEqual(spot(l,box)["cells"],36)

    def test_a_solid_beside_the_cells_leaves_the_chest(self):
        l=made("chlorine"); self.assertEqual({b["good"] for b in all_of(l,"drain")},{"sodium_hydroxide"}); self.assertEqual({b["mode"] for b in all_of(l,"canner")},{"empty"})
        l["blocks"]=[b for b in l["blocks"] if b["kind"]!="drain"]; self.found(l,"nothing takes the sodium_hydroxide")

    def test_broken_rings(self):
        l=made("glycerol"); m=one(l,"machine",recipe="glycerol"); m["covers"][m["front"]]["item"]="empty cell"; self.found(l,"do not go round")
        l=made("glycerol"); del one(l,"canner",mode="empty")["covers"]["down"]; self.found(l,"do not go round")
        l=made("glycerol"); one(l,"canner",mode="empty")["mode"]="fill"; self.found(l,"no canning machine")
        l=made("glycerol"); one(l,"canner",mode="fill")["input_from_output"]=False; self.found(l,"do not go round")
        l=made("glycerol"); one(l,"buffer")["cells"]=3; self.found(l,"too few")
        l=made("glycerol"); l["blocks"].remove(one(l,"buffer")); self.found(l,"no chest")
        l=made("chlorine"); d=one(l,"drain"); next(iter(d["covers"].values()))["item"]="empty cell"; self.found(l,"nothing takes the sodium_hydroxide")


class Multiblocks(Case):
    def test_the_lines_hold(self): self.sound("steel_primitive","methane","benzene","titanium","nichrome")
    def test_new_plans_hold(self): self.sound("coke_ovens","heavy_plates","indalloy","distilled_water_fast","hydrocracking_heavy")
    def test_a_coke_oven_has_no_power_and_one_kind_of_hatch(self):
        l=made("coke_ovens"); have=Counter(b["kind"] for b in l["blocks"]); self.assertFalse(have["energy"]+have["maintenance"]+have["transformer"]); hatches=[b for b in l["blocks"] if b.get("setting")]
        self.assertEqual({b["setting"] for b in hatches},{"input_bus","output_hatch"}|({"output_bus"} if have["output_bus"] else set())); self.assertEqual({b["id"] for b in hatches},{237})

    def test_a_tower_has_one_hatch_on_each_layer_in_the_order_of_the_source(self):
        l=made("methane"); got=sorted((b["at"][1],b["good"]) for b in all_of(l,"output_hatch")); self.assertEqual(got,[(2,"butane"),(3,"propane"),(4,"ethane"),(5,"methane"),(6,"helium")])
        a,b=all_of(l,"output_hatch")[:2]; a["good"],b["good"]=b["good"],a["good"]; self.found(l,"does not give")
        l=made("methane"); one(l,"output_hatch").update(kind="casing",block="Clean Stainless Steel Machine Casing"); self.found(l,"layer without its hatch")

    def test_every_tower_recipe_knows_its_layers(self):
        for k,r in BOOK["recipes"].items():
            if r["machine"]=="distillation_tower": self.assertEqual(set(FACTS["layers"][k]),{g for g in r["out"] if layout.fluid(BOOK,g)},k)

    def test_the_cracker_takes_steam_in_the_middle(self):
        u=next(u for u in layout.units(BOOK,lines.plan(BOOK,"cracking"),FACTS) if u["machine"]=="oil_cracker"); plot=next(q for q in PLAN["plots"] if q["id"]=="chemistry"); i=next(i for i,s in enumerate(plot["slots"]) if s["key"]=="oil_cracker")
        h=layout.Hall(PLAN,plot,[i],[],FACTS); layout.multiblock(h,u,plot["slots"][i],BOOK); look=lambda:layout.structure(u,list(h.blocks),h.blocks,BOOK,FACTS,[plot["slots"][i]],"hv"); self.assertEqual(look(),[])
        a,b=[b for b in h.blocks.values() if b["kind"]=="input_hatch"]; a["good"],b["good"]=b["good"],a["good"]; self.assertTrue(any("on another side" in x for x in look()))

    def test_the_pyrolyse_oven_has_the_blocks_of_the_source(self):
        l=made("benzene"); own=[b for b in l["blocks"] if b.get("unit")=="pyrolyse_tar_nitrogen#1"]; count=lambda w:sum(w in b["block"] for b in own)
        self.assertEqual((count("Heating Coil"),count("Steel Pipe"),count("Steel Firebox"),count("Steel Frame")),(12,8,4,2)); self.assertGreaterEqual(count("Pyrolyse Oven Casing"),60)
        next(b for b in l["blocks"] if b["block"]=="Steel Firebox Casing")["block"]="Steel Pipe Casing"; self.found(l,"needs Steel Firebox Casing")
        l=made("benzene"); h=next(b for b in l["blocks"] if b["kind"]=="energy" and b["unit"].startswith("pyro")); h["kind"]="input_hatch"; h["good"]="nitrogen"; self.found(l,"is allowed")

    def test_the_bricked_furnace_is_worked_by_hand(self):
        l=made("steel_primitive"); self.assertEqual(l["nets"],[]); self.assertTrue(any("by hand" in n for n in l["notes"])); self.assertEqual(sum(b["block"]=="Firebricks" for b in l["blocks"]),4*32)
        l["blocks"].remove(one(l,"casing")); self.found(l,"at least 32")

    def test_a_long_cable_gets_a_third_energy_hatch(self):
        l=made("nichrome"); self.assertEqual(sum(b["unit"]=="nichrome_ebf#1" for b in all_of(l,"energy")),3)


class Void(Case):
    def test_spare_water_may_go_since_the_user_allowed_it(self):
        l=made("aluminium"); self.assertTrue(one(l,"tank",good="water")["overflow"]); self.assertTrue(any(n.startswith("water:") for n in l["notes"])); self.assertFalse(any("still has to confirm" in n for n in l["notes"]))
        self.assertTrue(any(x.get("void_overflow") for s in l["steps"] for x in s.get("settings",()))); self.assertTrue(FACTS["void"]["goods"]["water"]["confirmed"])
    def test_nothing_else_is_thrown_away(self):
        for n in ("aluminium","methane","chlorine"): self.assertLessEqual({b["good"] for b in all_of(made(n),"tank",overflow=True)},{"water"})
        l=made("chlorine"); one(l,"tank")["overflow"]=True; self.found(l,"not allowed")
    def test_naphtha_is_never_thrown_away_even_when_listed(self):
        f=copy.deepcopy(FACTS); f["void"]["goods"]["naphtha"]=dict(confirmed=True); self.assertFalse(layout.may_void(f,"naphtha")); self.assertTrue(layout.may_void(f,"water"))
        l=made("chlorine"); one(l,"tank").update(good="naphtha",overflow=True); self.found(l,"throws naphtha away",f)


if __name__=="__main__": unittest.main()
