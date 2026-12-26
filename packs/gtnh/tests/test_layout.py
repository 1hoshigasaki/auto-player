import copy,sys,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(HERE))
import base,layout,lines

BOOK=lines.load(); PLAN=base.plan("iv"); SIX=("oxygen","steel_fast","aluminium","polyethylene_early","stainless_steel","sulfuric_acid"); MADE={}

def made(name):
    if name not in MADE: MADE[name]=layout.plan(name,p=PLAN,book=BOOK)
    return copy.deepcopy(MADE[name])
def check(l,before=()): return layout.check(l,PLAN,before,BOOK)
def one(l,kind,**k): return next(b for b in l["blocks"] if b["kind"]==kind and all(b.get(x)==y for x,y in k.items()))
def drop(l,b): l["blocks"].remove(b)
def pipe(at,cls,net,**k): return dict(at=list(at),kind="pipe",cls=cls,net=net,open=[],block="Medium Bronze Fluid Pipe" if cls=="fluid" else "Large Brass Item Pipe",id=0,**k)


class Sound(unittest.TestCase):
    def test_six_lines_hold(self):
        for n in SIX:
            with self.subTest(n): self.assertEqual(check(made(n)),[])

    def test_two_lines_in_one_hall_hold_together(self):
        a=made("steel_fast"); b=layout.plan("steel_fast",p=PLAN,before=[a],book=BOOK)
        self.assertEqual(a["hall"],b["hall"]); self.assertFalse(set(a["slots"])&set(b["slots"])); self.assertEqual(layout.check(b,PLAN,[a],BOOK),[])
        self.assertFalse({tuple(x["at"]) for x in a["blocks"]}&{tuple(x["at"]) for x in b["blocks"]})
        self.assertTrue(b["changes"])  # It joins the pipes of the first line instead of laying a second way to the port.

        own=lambda l:{n["key"] for n in l["nets"] if not n["key"].startswith(("lane:","feed:"))}; self.assertFalse(own(a)&own(b))

    def test_every_line_has_room_for_a_second_one(self):
        for n in SIX: self.assertTrue(made(n)["reserve"],n)

    def test_an_early_line_has_its_own_turbines(self):
        l=made("oxygen"); burn=[u["fuel"] for u in l["units"] if u.get("fuel")]; self.assertEqual((burn.count("steam"),burn.count("hydrogen")),(3,3))
        self.assertFalse(any(n["key"].startswith("feed") for n in l["nets"])); self.assertTrue(any(n["key"]=="lane:steam" for n in l["nets"]))
        self.assertTrue(any(n["key"].startswith("feed") for n in made("aluminium")["nets"]))

    def test_the_same_input_gives_the_same_plan(self):
        self.assertEqual(layout.plan("steel_fast",p=PLAN,book=BOOK),made("steel_fast"))

    def test_every_block_is_built_once_and_power_comes_last(self):
        for n in SIX:
            l=made(n); laid=[tuple(c) for s in l["steps"] for c in s.get("blocks",())]
            with self.subTest(n):
                self.assertEqual(sorted(laid),sorted(tuple(b["at"]) for b in l["blocks"])); last=l["steps"][-1]["blocks"]
                self.assertTrue(all(b["net"].startswith(("feed","grid")) for b in l["blocks"] if b["at"] in last)); self.assertTrue(all(s["check"] for s in l["steps"]))

    def test_the_craft_list_counts_covers_and_cells(self):
        l=made("oxygen"); self.assertEqual(l["craft"]["LV Electrolyzer"],4); self.assertEqual(l["craft"]["LV Canning Machine"],4); self.assertEqual(l["craft"]["LV Electric Pump"],8); self.assertEqual(l["craft"]["Empty Cell"],32)

    def test_the_picture_shows_the_machines(self):
        text=layout.show(made("oxygen")); self.assertEqual(sum(r.count("Mc") for r in text.splitlines()),4)

    def test_what_cannot_be_planned_is_refused_with_a_reason(self):
        f=layout.facts(); every={n:layout.gaps(BOOK,lines.plan(BOOK,n),f) for n in BOOK["lines"]}; seen=sum(every.values(),[])
        for why in ("clean room","cells of this recipe are not planned","sharing one solid","higher tier"): self.assertTrue(any(why in g for g in seen),why)
        bad=next(n for n in every if every[n])
        with self.assertRaises(layout.LayoutError): layout.plan(bad,p=PLAN,book=BOOK)
        self.assertEqual([every[n] for n in SIX],[[]]*6)


class Broken(unittest.TestCase):
    """Each test spoils a sound layout in one way, and the checker has to say so."""
    def found(self,l,word,before=()):
        bad=check(l,before); self.assertTrue(any(word in b for b in bad),f"{word!r} not in {bad}")

    def test_two_blocks_in_one_place(self):
        l=made("steel_fast"); l["blocks"].append(copy.deepcopy(l["blocks"][0])); self.found(l,"overlap")
    def test_overlap_with_an_older_line(self):
        a=made("steel_fast"); self.found(copy.deepcopy(a),"overlap",[a])
    def test_a_block_in_the_aisle(self):
        l=made("steel_fast"); c=one(l,"controller")["at"]; l["blocks"].append(dict(at=list(layout.go(c,l["front"])),kind="chest",block="Chest",front="up")); self.found(l,"blocks the aisle"); self.found(l,"nobody can stand in front")
    def test_a_block_on_the_place_kept_for_doubling(self):
        l=made("steel_fast"); b=PLAN["plots"][[q["id"] for q in PLAN["plots"]].index(l["hall"])]["slots"][l["reserve"][0]]["box"]; l["blocks"].append(pipe((b[0],1,b[2]),"item","x")); self.found(l,"kept free to double")
    def test_a_block_in_the_roof(self):
        l=made("steel_fast"); one(l,"chest")["at"][1]=next(q for q in PLAN["plots"] if q["id"]==l["hall"])["box"][4]; self.found(l,"in the roof")

    def test_a_missing_pipe(self):
        l=made("steel_fast"); drop(l,next(b for b in l["blocks"] if b.get("net")=="tank>oxygen" and len(b["open"])==2)); self.found(l,"gets no oxygen")
    def test_a_side_that_was_not_opened(self):
        l=made("steel_fast"); b=next(b for b in l["blocks"] if b.get("net")=="steel_from_cast_iron:in" and "pipe"==b["kind"]); b=next(x for x in l["blocks"] if x.get("net")==b["net"] and sum(layout.go(x["at"],s) in {tuple(y["at"]) for y in l["blocks"] if y.get("net")==b["net"]} for s in x["open"])); b["open"]=[s for s in b["open"] if layout.go(b["at"],s) not in {tuple(y["at"]) for y in l["blocks"] if y.get("net")==b["net"]}]; self.found(l,"open on one side only")
    def test_a_pump_is_missing(self):
        l=made("oxygen"); u=one(l,"machine"); u["covers"]={s:c for s,c in u["covers"].items() if c["cover"]!="pump"}; self.found(l,"nothing takes the hydrogen")
    def test_a_pump_the_wrong_way_round(self):
        l=made("oxygen"); u=one(l,"machine"); next(c for c in u["covers"].values() if c["cover"]=="pump")["mode"]="import"; self.found(l,"nothing takes the hydrogen")
    def test_the_wrong_circuit(self):
        l=made("oxygen"); one(l,"machine")["circuit"]=9; self.found(l,"needs circuit 1")
    def test_the_cells_do_not_go_round(self):
        l=made("oxygen"); one(l,"canner")["front"]="up"; self.found(l,"do not go round")
        l=made("oxygen"); one(l,"machine")["input_from_output"]=False; self.found(l,"do not go round")
        l=made("oxygen"); one(l,"canner")["cells"]=1; self.found(l,"do not go round")
    def test_the_canner_is_missing(self):
        l=made("oxygen"); drop(l,one(l,"canner")); self.found(l,"no canning machine")
        l=made("oxygen"); one(l,"canner")["mode"]="fill"; self.found(l,"no canning machine"); self.found(l,"nothing takes the oxygen")

    def test_two_fluids_in_one_pipe(self):
        l=made("oxygen"); names={"hydrogen>tank","oxygen>tank"}; at={tuple(b["at"]):b for b in l["blocks"]}
        for c,b in at.items():  # Look for a free block that touches both and join them there.
            for s in layout.SIDE:
                q=layout.go(c,s); near={at[layout.go(q,t)]["net"]:t for t in layout.SIDE if at.get(layout.go(q,t),{}).get("kind")=="pipe"}
                if q not in at and names<=set(near):
                    new=pipe(q,"fluid","oxygen>tank"); new["open"]=[near[n] for n in names]
                    for n in names: at[layout.go(q,near[n])]["open"].append(layout.BACK[near[n]])
                    l["blocks"].append(new); return self.found(l,"run into the same pipe")
        self.fail("no spot to join them")
    def test_two_fluids_side_by_side(self):
        l=made("oxygen"); at={tuple(b["at"]):b for b in l["blocks"]}; b=next(b for b in l["blocks"] if b.get("net")=="hydrogen>tank")
        for s in layout.SIDE:
            q=layout.go(b["at"],s)
            if q not in at: break
        new=pipe(q,"fluid","lane:oxygen"); l["blocks"].append(new); start=next(x for x in l["blocks"] if x.get("net")=="lane:oxygen")
        other=layout.go(q,s); l["blocks"].append(dict(at=list(other),kind="tank",block="Super Tank I",front=layout.BACK[s],good="oxygen",auto=True,input_from_output=False)); new["open"]=[s]
        l["notes"].append("oxygen: no lane brings it"); self.found(l,"no block between")
    def test_the_filter_of_a_tank_is_for_another_fluid(self):
        l=made("steel_fast"); next(iter(one(l,"tank")["covers"].values()))["good"]="water"; self.found(l,"gets no oxygen")
    def test_a_product_without_a_way_out(self):
        l=made("oxygen"); l["notes"]=[]; l["blocks"]=[b for b in l["blocks"] if b.get("net")!="lane:hydrogen"]; self.found(l,"fills up and has no way out")
    def test_the_lane_would_fill_the_chest(self):
        l=made("steel_fast"); b=next(b for b in l["blocks"] if any(c["cover"]=="conveyor" for c in b.get("covers",{}).values())); b["covers"]={}; self.found(l,"the lane fills the chest")
    def test_the_rest_chest_is_nearer_than_the_store(self):
        l=made("aluminium"); f=layout.facts()["pipes"]; self.assertTrue(any("Restrictive" in b["block"] for b in l["blocks"]))
        hits=0
        for b in l["blocks"]:
            if b.get("net")=="clay_electrolysis:out": b["block"]=f["item"]["name"] if "Restrictive" in b["block"] else f["restrictive"]["name"]; hits+=1
        self.assertTrue(hits); self.found(l,"before its own store")

    def test_a_hole_in_the_furnace(self):
        l=made("steel_fast"); drop(l,one(l,"casing")); self.found(l,"has a hole")
    def test_a_blocked_muffler(self):
        l=made("steel_fast"); m=one(l,"muffler")["at"]; l["blocks"].append(pipe((m[0],m[1]+1,m[2]),"item","x")); self.found(l,"no air")
    def test_the_wrong_coil(self):
        l=made("stainless_steel"); one(l,"casing",block="Cupronickel Heating Coil")["block"]="Kanthal Heating Coil"; self.found(l,"needs a coil")
    def test_only_one_energy_hatch(self):
        l=made("steel_fast"); one(l,"energy")["kind"]="casing"; self.found(l,"1 of 2 energy")
    def test_a_hatch_in_a_coil_layer(self):
        l=made("steel_fast"); c=next(b for b in l["blocks"] if b["kind"]=="casing" and b["at"][1]==2); c.update(kind="output_hatch",front="up",good="oxygen"); self.found(l,"no output_hatch is allowed")

    def test_too_much_voltage(self):
        l=made("oxygen"); one(l,"transformer",mode="down")["block"]="MV Transformer (from HV)"; self.found(l,"explodes")
    def test_a_thin_cable(self):
        l=made("oxygen")
        for b in l["blocks"]:
            if b.get("cls")=="cable": b["size"]=1
        self.found(l,"too thin")
    def test_a_cable_of_the_wrong_metal(self):
        l=made("aluminium"); next(b for b in l["blocks"] if b.get("net","").startswith("feed"))["material"]="Tin"; self.found(l,"burns")
    def test_no_power(self):
        l=made("oxygen"); l["blocks"]=[b for b in l["blocks"] if b.get("net")!="power:oxygen:1"]; self.found(l,"no power for")
    def test_too_few_turbines(self):
        l=made("steel_fast"); drop(l,one(l,"generator")); self.found(l,"the turbines give")
    def test_no_steam_to_start_with(self):
        l=made("oxygen")
        for b in l["blocks"]:
            if b["kind"]=="generator": b["fuel"]="hydrogen"
        self.found(l,"cannot start")
    def test_a_cable_that_loses_too_much(self):
        l=made("steel_fast"); f=[b for b in l["blocks"] if b.get("net","")=="power:steel_from_cast_iron#1"]; self.assertTrue(0<len(f)<=2)
        metal=layout.power.DATA["cables"][f[0]["material"]]; loss=metal["loss"]; self.addCleanup(metal.update,loss=loss); metal["loss"]=8*loss; self.found(l,"starves")
    def test_screen_against_a_pipe(self):
        l=made("oxygen"); u=one(l,"machine"); u["main"]=next(iter(u["covers"])); self.found(l,"main face")


if __name__=="__main__": unittest.main()
