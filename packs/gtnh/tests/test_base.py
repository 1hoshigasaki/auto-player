import contextlib,copy,io,json,sys,unittest
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import base

DATA=base.facts()
IV=base.plan("iv",data=DATA)
UV=base.plan("uv",data=DATA)
def hall(p,name): return next(q for q in p["plots"] if q["id"]==name)
def wrong(p): return " | ".join(base.check(p,DATA,smog=False))


class Facts(unittest.TestCase):
    def test_every_machine_has_a_size_and_a_source(self):
        for key,m in DATA["machines"].items():
            self.assertTrue(all(isinstance(m[k],int) and m[k]>0 for k in("wide","tall","deep")),key)
            self.assertTrue(m.get("ours") or m["link"].startswith("https://"),key)
            self.assertIn(m["age"],DATA["ages"],key)
    def test_halls_only_name_known_things(self):
        lanes={l["id"] for l in DATA["lanes"]}
        for h in DATA["halls"]:
            self.assertLessEqual(set(h["need"]),set(DATA["machines"]),h["id"]); self.assertLessEqual(set(h["services"]),lanes,h["id"])
        for key in("rank","build"): self.assertEqual(len({h[key] for h in DATA["halls"]}),len(DATA["halls"]))
    def test_rigs_stay_out_of_the_base(self):
        self.assertFalse({k for h in DATA["halls"] for k in h["need"] if DATA["machines"][k].get("remote")})


class Layout(unittest.TestCase):
    def test_the_standard_plans_hold(self):
        for age in DATA["ages"]: self.assertEqual(base.check(base.plan(age,data=DATA),DATA),[],age)
    def test_an_industrial_farm_stays_in_one_chunk(self):
        for age in("mv","iv","uv"):
            p=base.plan(age,data=DATA); farms=[s for q in p["plots"] for s in q["slots"] if s["key"]=="industrial_farm"]
            self.assertGreaterEqual(len(farms),4); self.assertEqual({len(base.chunks_of(s["box"])) for s in farms},{1})
        p=copy.deepcopy(IV); s=next(s for s in hall(p,"crops")["slots"] if s["key"]=="industrial_farm"); s["box"][0]+=5; s["box"][3]+=5
        self.assertIn("crosses a chunk border",wrong(p))
        long=copy.deepcopy(DATA); long["machines"]["industrial_farm"]["deep"]=17
        with self.assertRaisesRegex(ValueError,"longer than a chunk"): base.plan("mv",data=long)
    def test_other_counts_and_factors_hold(self):
        for factor in(1,3): self.assertEqual(base.check(base.plan("iv",factor,data=DATA),DATA,smog=False),[],factor)
        self.assertEqual(wrong(base.plan("iv",counts=dict(ebf=20,distillation_tower=9,assembling_line=5),data=DATA)),"")
    def test_twice_the_need_is_planned(self):
        for h in DATA["halls"]:
            placed=[s["key"] for s in hall(IV,h["id"])["slots"]]
            for key,n in h["need"].items():
                if DATA["machines"][key]["age"] in DATA["ages"][:7]: self.assertGreaterEqual(placed.count(key),2*n,(h["id"],key))
    def test_counts_replace_the_need(self):
        p=base.plan("iv",counts=dict(bbf=10),data=DATA); self.assertEqual(sum(s["key"]=="bbf" for q in p["plots"] for s in q["slots"]),20)
        with self.assertRaises(ValueError): base.plan("iv",counts=dict(nonsense=1),data=DATA)
    def test_room_is_kept(self):
        for q in IV["plots"]:
            if q["reserve"]: continue
            self.assertGreaterEqual(len(q["spare_chunks"])*2,len(q["chunks"]),q["id"])
        self.assertIn("fusion_computer",{s["key"] for s in hall(IV,"reserve_fusion")["slots"]})
    def test_the_lines_have_the_places_and_lanes_they_need(self):
        """Five oxygen lines, each with a row for machines with canning machines and a row for turbines, and more rows beside them."""
        rows=[s for s in hall(IV,"lines")["slots"] if s["age"]=="lv"]; keys=[s["key"] for s in rows]
        self.assertGreaterEqual(keys.count("cell_row"),10); self.assertGreaterEqual(keys.count("generator_row"),5); self.assertTrue(all(s["box"][5]-s["box"][2]+1>=13 for s in rows))
        for name in("lines","smelting","chemistry"): self.assertIn("generator_row",{s["key"] for s in hall(IV,name)["slots"] if s["age"]=="lv"},name); self.assertTrue({"steam","steam2"}&set(hall(IV,name)["services"]))
        self.assertLessEqual({"gas","hydrogen","ethylene","chlorine","nitrogen","sulfuric_acid","spare_gas","molten"},{l["id"] for l in IV["lanes"]}&set(hall(IV,"lines")["services"]))
    def test_a_wide_hall_has_gates(self):
        q=hall(IV,"lines"); self.assertGreater(len(q["gates"]),3)
        for l in IV["lanes"]:
            if l["id"] in q["services"] and l["kind"]!="me": self.assertEqual(sum(b["plot"]=="lines" for b in l["branches"]+l["gates"]),len(q["gates"]),l["id"])
        self.assertEqual([base.way(IV,b["port"]) for b in IV["lanes"][0]["branches"] if b["plot"]=="lines"],[r["blocks"] for r in base.power(IV,"iv",DATA) if r["plot"]=="lines"])
    def test_the_strip_takes_what_the_machines_leave(self):
        for q in IV["plots"]:
            for s in q["slots"]: self.assertGreaterEqual(s["service"],DATA["machines"][s["key"]].get("service",DATA["rules"]["service"]))
        self.assertTrue(all(s["service"]==9 for s in hall(IV,"lines")["slots"] if s["age"]=="lv"))
    def test_later_machines_wait_for_their_age(self):
        lv=base.plan("lv",data=DATA); self.assertEqual({s["age"] for q in lv["plots"] if not q["reserve"] for s in q["slots"]},{"stone","steam","lv"})

    def test_the_power_plan_has_its_places(self):
        """Counts of docs/gtnh-power.md: solar boilers, ovens, generators, turbines and fields."""
        have=lambda name,key,age: sum(s["key"]==key and s["age"] in base.up_to(age,DATA) for s in hall(IV,name)["slots"])
        self.assertGreaterEqual(26*have("solar_field","solar_block","lv"),97); self.assertGreaterEqual(have("solar_field","water_tank","lv"),9); self.assertGreaterEqual(7*have("power","generator_row","lv"),44)
        self.assertGreaterEqual(have("coke","industrial_coke_oven","ev"),4); self.assertGreaterEqual(7*have("coke","machine_row","ev"),60)
        self.assertGreaterEqual(have("coke","pyrolyse_oven","mv"),12); self.assertGreaterEqual(have("coke","pyrolyse_oven","hv"),20); self.assertGreaterEqual(7*have("power","generator_row","hv"),74)
        self.assertGreaterEqual(have("power","large_gas_turbine","ev"),32); self.assertGreaterEqual(have("crops","crop_field","mv"),8); self.assertGreaterEqual(6*have("coke","coke_bank","lv"),52)
        for q in IV["plots"]: self.assertNotIn("greenhouse",{s["key"] for s in q["slots"]})
    def test_solar_boilers_have_no_roof(self):
        q=hall(IV,"solar_field"); self.assertEqual(q["roofs"],[]); self.assertTrue(all(DATA["machines"][s["key"]].get("sky") for s in q["slots"]))
        q=copy.deepcopy(IV); w=hall(q,"solar_field"); b=w["box"]; w["roofs"].append([b[0],20,b[2],b[3],20,b[5]]); self.assertIn("needs open sky",wrong(q))
    def test_chemistry_oil_and_fuel_do_not_share_a_hall(self):
        for q in IV["plots"]: self.assertLess(len({"chem_tank_row","fuel_tank_row"}&{s["key"] for s in q["slots"]}),2)


class Mistakes(unittest.TestCase):
    """check has to find each kind of mistake."""
    def setUp(self): self.p=copy.deepcopy(IV); self.q=hall(self.p,"smelting")
    def test_two_machines_in_one_place(self): self.q["slots"][1]["box"]=list(self.q["slots"][0]["box"]); self.assertIn("overlap at",wrong(self.p))
    def test_two_plots_in_one_place(self): self.q["chunks"]=hall(self.p,"ore")["chunks"]; self.assertIn("overlap in chunk",wrong(self.p))
    def test_a_machine_outside(self): self.q["slots"][0]["box"][3]+=300; self.assertIn("sticks out",wrong(self.p))
    def test_a_blocked_front(self):
        s=self.q["slots"][0]; b=s["box"]; x=b[3]+1 if s["front"]=="east" else b[0]-1
        self.q["slots"].append(dict(s,name="Chest",key="chest_wall",box=[x,1,b[2]+1,x,1,b[2]+1])); self.assertIn("The front of "+s["name"],wrong(self.p))
    def test_a_low_roof_blocks_the_muffler(self):
        r=self.q["roofs"][0]; r[1]=r[4]=max(s["box"][4] for s in self.q["slots"])+1; self.assertIn("No air over",wrong(self.p))
    def test_a_short_roof_lets_rain_in(self):
        ebf=next(s for s in self.q["slots"] if s["key"]=="ebf"); r=self.q["roofs"][0]; r[0],r[3]=ebf["box"][0],ebf["box"][3]
        self.assertIn("Rain reaches Electric blast furnace",wrong(self.p))
    def test_no_roof_over_the_water_tank(self): w=hall(self.p,"water"); w["roofs"].append([w["box"][0],20,w["box"][2],w["box"][3],20,w["box"][5]]); self.assertIn("needs open sky",wrong(self.p))
    def test_a_gap_in_a_branch(self): b=next(b for b in self.p["lanes"][0]["branches"] if b["plot"]=="ore"); del b["cells"][2]; self.assertIn("power does not reach Ore",wrong(self.p))
    def test_a_missing_branch(self): self.p["lanes"][3]["branches"].pop(0); self.assertIn("water does not reach",wrong(self.p))
    def test_a_gap_in_a_gate(self): b=next(b for b in self.p["lanes"][0]["gates"] if b["plot"]=="lines"); del b["cells"][2]; self.assertIn("does not reach a gate of lines",wrong(self.p))
    def test_two_media_side_by_side(self):
        x,y,z=self.p["lanes"][2]["main"][5]; self.p["lanes"][3]["main"].append((x,y+1,z)); self.assertIn("touches",wrong(self.p))
    def test_plants_beside_the_smoke(self):
        data=copy.deepcopy(DATA); next(h for h in data["halls"] if h["id"]=="crops")["rank"]=101; data["pollution"]["on"]=True; data["machines"]["ebf"]["pollution"]=40000
        self.assertIn("kills the plants",wrong_smog(base.plan("iv",data=data),data))
def wrong_smog(p,data): return " | ".join(base.check(p,data))


class Numbers(unittest.TestCase):
    def test_cable_loss(self):
        first=lambda *a: base.cable(*a,data=DATA)[0]
        tin=next(c for c in base.cable(32,10,data=DATA) if c["cable"]=="Tin"); self.assertAlmostEqual(tin["arrives"],22/32)
        self.assertEqual(next(c for c in base.cable(32,40,data=DATA) if c["cable"]=="Tin")["arrives"],0)
        self.assertEqual(next(c for c in base.cable(128,1,6,data=DATA) if c["cable"]=="Annealed copper")["size"],8)
        self.assertFalse([c for c in base.cable(512,1,data=DATA) if c["tier"] in("LV","MV")]); self.assertEqual(first(512,300)["arrives"],1)
        self.assertEqual(base.far(2048,1,.05),102)
    def test_the_way_of_the_power(self):
        rows={r["plot"]:r for r in base.power(IV,"iv",DATA)}; lane=IV["lanes"][0]; ports={b["plot"]:b["port"] for b in lane["branches"]}
        # Walk the cable itself and compare with the sum.
        own={c for c in lane["main"]}|{c for b in lane["branches"] for c in b["cells"]}; step={tuple(ports["power"]):1}; line=[tuple(ports["power"])]
        for c in line:
            for n in base.near(c):
                if n in own and n not in step: step[n]=step[c]+1; line.append(n)
        for name,r in rows.items(): self.assertEqual(r["blocks"],step[tuple(ports[name])],name); self.assertLessEqual(r["run_loss"],.05)
        self.assertEqual(next(r for r in base.power(IV,"lv",DATA) if r["plot"]=="ore")["own_loss"],1)
    def test_a_lonely_chimney(self):
        data=copy.deepcopy(DATA); p=dict(plots=[dict(age="lv",slots=[dict(key="x",age="lv",box=[0,1,0,2,3,2])])])
        data["machines"]["x"]=dict(pollution=20); self.assertEqual(base.pollution(p,"lv",200,1,data),{}); data["pollution"]["on"]=True; dirt=base.pollution(p,"lv",200,1,data); self.assertEqual(set(dirt),{(0,0)}); self.assertAlmostEqual(dirt[0,0],1200*.9945/.0055,delta=200)
        data["machines"]["x"]=dict(pollution=2000); dirt=base.pollution(p,"lv",20,1,data)
        self.assertGreater(dirt[1,0],0); self.assertGreater(dirt[0,0],dirt[1,0]); self.assertGreater(dirt[0,0],400000)
    def test_better_mufflers_help(self):
        data=copy.deepcopy(DATA); p=dict(plots=[dict(age="lv",slots=[dict(key="ebf",age="lv",box=[0,1,0,2,4,2])])]); data["pollution"]["on"]=True
        a,b=(base.pollution(p,age,.1,1,data)[0,0] for age in("lv","hv")); self.assertAlmostEqual(b/a,.75,places=2)
    def test_light_everywhere(self):
        spots,light=base.lamps(IV,DATA); self.assertGreaterEqual(min(light.values()),8); self.assertEqual(len(spots),len(set(spots)))
        solid={c for q in IV["plots"] for s in q["slots"] if not DATA["machines"][s["key"]].get("open") for c in base.cells(s["box"])}; self.assertFalse(solid&set(spots))
        for s in hall(IV,"power")["slots"]:
            if s["key"]!="large_turbine": continue
            b=s["box"]; x=b[3]+1 if s["front"]=="east" else b[0]-1; self.assertFalse({(x,z) for z in range(b[2],b[5]+1)}&set(spots))
    def test_channels(self):
        c=base.channels(IV,"iv",DATA); self.assertEqual(c["total"],sum(c["halls"].values())); self.assertGreaterEqual((4*c["controller"]+2)*32,c["total"]); self.assertGreater(c["over"]["ore"],32); self.assertNotIn("reserve_mega",c["halls"])
    def test_loaded_chunks(self):
        lv,iv=(base.loads(IV,a,data=DATA) for a in("lv","iv")); self.assertLess(set(lv["chunks"]),set(iv["chunks"])); self.assertFalse(lv["fits"]); self.assertTrue(base.loads(IV,"iv",8,DATA)["fits"])
        for q in IV["plots"]:
            for s in q["slots"]:
                if not q["reserve"]: self.assertLessEqual(set(base.chunks_of(s["box"])),set(iv["chunks"]))


class Out(unittest.TestCase):
    def test_order(self):
        steps=base.order(IV,DATA); ages=[DATA["ages"].index(s["age"]) for s in steps]; self.assertEqual(ages,sorted(ages))
        built=[b for s in steps if s["do"]=="machine" for b in s["boxes"]]; self.assertEqual(len(built),sum(len(q["slots"]) for q in IV["plots"] if not q["reserve"]))
        at=lambda do,plot: next(s["n"] for s in steps if s["do"]==do and s["plot"]==plot)
        for q in IV["plots"]:
            if q["reserve"]: self.assertFalse([s for s in steps if s["plot"]==q["id"]]); continue
            self.assertLess(at("ground",q["id"]),at("machine",q["id"]))
        # Play the list: every machine finds its floor, and an electric one its roof on all sides.
        floor,roof=set(),[]
        for s in steps:
            if s["do"]=="ground": floor|=set(s["chunks"])
            if s["do"]=="roof": roof+=s.get("boxes",[])+[[c[0]*16-1,0,c[1]*16-1,c[0]*16+16,0,c[1]*16+16] for c in s.get("chunks",[])]
            for b in s.get("boxes",[]) if s["do"]=="machine" else []:
                self.assertLessEqual(set(base.chunks_of(b)),floor); m=DATA["machines"][s["key"]]
                if m.get("electric",True): self.assertTrue(all(any(r[0]<=x<=r[3] and r[2]<=z<=r[5] for r in roof) for x in (b[0]-1,b[3]+1) for z in (b[2],b[5])) and all(any(r[0]<=x<=r[3] and r[2]<=z<=r[5] for r in roof) for x in (b[0],b[3]) for z in (b[2]-1,b[5]+1)),s)
    def test_the_need_comes_before_the_rest(self):
        ebf=[s for s in hall(IV,"smelting")["slots"] if s["key"]=="ebf"]; self.assertEqual(sorted(s["age"] for s in ebf),["ev"]*16+["hv"]*14+["iv"]*12+["lv"]*6+["mv"]*8)
        self.assertEqual({s["age"] for s in hall(IV,"smelting")["slots"] if s["key"]=="bbf" and s["need"]},{"steam"})
    def test_a_place_for_every_large_machine(self):
        """Every line at its normal size, all at once. The lines come from lines.json, so a new line that needs more shows up here."""
        import lines; book=lines.load(); ages=DATA["ages"]; keys={"Electric Blast Furnace":"ebf","Vacuum Freezer":"vacuum_freezer","Large Chemical Reactor":"chemical_reactor","Distillation Tower":"distillation_tower","Implosion Compressor":"implosion_compressor","Bricked Blast Furnace":"bbf"}
        blocks={k:(l["age"],lines.plan(book,k)["blocks"]) for k,l in book["lines"].items()}
        for age in ("lv","mv","hv","ev","iv"):
            now=base.up_to(age,DATA)
            for name,key in keys.items():
                have=sum(s["key"]==key and s["age"] in now for q in IV["plots"] for s in q["slots"]); self.assertGreaterEqual(have,sum(b.get(name+" controller",0) for a,b in blocks.values() if a in now),(age,key))
    def test_garden_has_a_platform_and_no_roof(self):
        g=base.garden(IV,DATA); self.assertEqual(base.check(g,DATA,smog=False),[]); steps=base.order(g,DATA); kinds={s["do"] for s in steps}
        self.assertNotIn("roof",kinds); self.assertEqual(steps[0]["do"],"site"); self.assertTrue(IV["plots"][-1]["roofs"] or IV["plots"][0]["roofs"])
        rail,floor=set(),set()
        for s in steps:
            if s["do"]=="corridor": floor|={(x,0) for x in range(s["span"][0]//16,s["span"][1]//16+1)}
            if s["do"]=="ground": floor|=set(s["chunks"])
            if s["do"]=="rail": self.assertTrue(set(s["take"])<=rail); rail=rail-set(s["take"])|set(s["put"]); self.assertEqual(rail,base.rail(floor))
            if s["do"]=="machine":  # Every machine stands on the platform, and never on the rail.
                for b in s["boxes"]: self.assertTrue(all((x//16,z//16) in floor for x,z in base.cells(b))); self.assertFalse(set(base.cells(b))&rail,s["what"])
    def test_a_rail_closes_the_inner_corner(self):
        r=base.rail({(0,0),(1,0),(0,1)}); self.assertIn((16,16),r); self.assertNotIn((15,15),r); self.assertEqual(len(base.rail({(0,0)})),68)
    def test_lanes_come_once(self):
        steps=base.order(IV,DATA)
        lanes=[s for s in steps if s["do"]=="lane"]
        for q in IV["plots"]:
            for l in q["services"]:
                if not q["reserve"]: self.assertEqual(sum(s["lane"]==l and q["id"] in [b["plot"] for b in next(x for x in IV["lanes"] if x["id"]==l)["branches"]] and q["id"] in s["what"].split("branches to ")[1].split(", ") for s in lanes),1,(q["id"],l))
    def test_labels_for_the_map(self):
        out=base.labels(IV,"World",(100,70,-5),machines=True); self.assertEqual(base.corner((100,70,-5)),(96,70,-16))
        for l in out["labels"]: self.assertTrue(0<len(l["text"])<=80); self.assertTrue(all(isinstance(v,int) for v in l["at"]+l["to"])); self.assertTrue(all(a<=b for a,b in zip(l["at"],l["to"])))
        self.assertIn((6,-1),out["chunks"]); self.assertEqual(len(out["chunks"]),len(set(out["chunks"])))
    def test_pictures(self):
        self.assertEqual(sum(1 for _ in ET.fromstring(base.svg(UV)).iter("{http://www.w3.org/2000/svg}rect")),1+1+len(DATA["lanes"])+sum(1+bool(q.get("spare"))+len(q["slots"]) for q in UV["plots"]))
        self.assertIn("Power house",base.chart(IV)); self.assertIn("Vacuum freezer",base.closeup(IV,"smelting"))
    def test_words(self):
        for line in(["map"],["check"],["power","lv"],["smog","mv"],["load","lv","--players","6"],["order","--until","mv"],["json"],["labels","--at","5","64","5"]):
            with contextlib.redirect_stdout(io.StringIO()) as out: self.assertEqual(base.main(line),0,line)
            self.assertTrue(out.getvalue())
            if line[0] in("json","labels"): json.loads(out.getvalue())
        with self.assertRaises(ValueError): base.main(["power","nowhere"])


if __name__=="__main__": unittest.main()
