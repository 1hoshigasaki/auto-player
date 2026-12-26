"""Facts that must agree between the parts. The text of a test names the correction it guards."""
import json, re, unittest
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]
ORDER=["stone","steam","lv","mv","hv","ev","iv","luv","zpm","uv"]
AT={a:n for n,a in enumerate(ORDER)}
MULTIS={"vacuum_freezer":"vacuum_freezer","distillation_tower":"distillation_tower","large_chemical_reactor":"chemical_reactor","oil_cracker":"oil_cracker","electric_blast_furnace":"ebf","bricked_blast_furnace":"bbf","pyrolyse_oven":"pyrolyse_oven"}
def read(path): return json.loads(path.read_text(encoding="utf8"))


class Facts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines,cls.ores,cls.base,cls.power,cls.tasks,cls.prog=(read(HERE/f"{n}.json") for n in ("lines","ores","base","power","tasks","progression"))
        cls.pack=read(HERE.parent/"gtnh.json")
        cls.steps={m["id"]:dict(m,age=a) for a,ms in cls.prog["ages"].items() for m in ms}
        cls.veins={v["id"]:v for v in cls.ores["veins"]}
        cls.miners={m["id"]:m for m in cls.ores["miners"]}

    def before(self,name):
        seen,todo=set(),list(self.steps[name]["needs"])
        while todo:
            n=todo.pop()
            if n not in seen: seen.add(n); todo+=self.steps[n]["needs"]
        return seen

    def amount(self,step,word):
        return next((i.get("amount") for i in self.steps[step]["items"] if i["name"]==word),None)

    def recipes(self,line):
        names=[re.split("[<>]",s)[0] for s in self.lines["lines"][line]["steps"]]
        return {n:self.lines["recipes"][n] for n in names}

    # ---- right today

    def test_no_step_needs_a_later_age_or_itself(self):
        for name,s in self.steps.items():
            self.assertNotIn(name,self.before(name))
            for n in s["needs"]: self.assertLessEqual(AT[self.steps[n]["age"]],AT[s["age"]],f"{name} needs {n}")

    def test_nickel_comes_from_the_twilight_forest_before_the_first_blast_furnace(self):
        dims=self.veins["nickel"]["dimensions"]
        self.assertEqual([d for d in dims if AT.get(self.ores["dimensions"][d]["age"],99)<=AT["lv"]],["twilight"])
        self.assertLessEqual({"lv_twilight","lv_ores","lv_power"},self.before("lv_ebf"))

    def test_vein_grid(self):
        g=self.ores["grid"]; self.assertEqual((g["spacing"],g["remainder"],g["default"]),(3,1,"equal"))

    def test_order_of_the_hatches_and_coils(self):
        self.assertLessEqual({"mv_silicon","lv_lubricant"},self.before("mv_hatches"))
        for later in ("mv_kanthal","mv_stainless"): self.assertIn("mv_hatches",self.before(later))
        self.assertIn("mv_kanthal",self.before("mv_hv_circuit"))

    def test_ev_circuits_open_the_freezer_and_the_tower(self):
        for m in ("hv_freezer","hv_tower","hv_iv_circuit"): self.assertLessEqual({"hv_ev_circuit","hv_cleanroom"},self.before(m),m)

    def test_first_iv_circuit_is_made_in_hv_and_opens_the_rocket(self):
        self.assertEqual(self.steps["hv_iv_circuit"]["age"],"hv")
        for m in ("hv_nasa","hv_rocket","hv_moon","hv_titanium"): self.assertIn("hv_iv_circuit",self.before(m),m)

    def test_hatch_amps(self):
        h=self.power["rules"]["hatch"]; self.assertEqual((h["amps_single"],h["amps_each"]),(1,2))
        self.assertEqual(self.amount("lv_ebf","LV energy hatch"),2)

    def test_steel_from_cast_iron_dust(self):
        r=self.lines["recipes"]["steel_from_cast_iron"]
        self.assertEqual((r["ticks"],r["eu"],r["heat"],r["in"]),(100,120,1000,{"cast_iron_dust":1,"oxygen":1000}))

    def test_coils_of_the_age_melt_what_its_lines_melt(self):
        heat={age:k for _,k,age in self.lines["coils"]}
        for name,line in self.lines["lines"].items():
            for step,r in self.recipes(name).items():
                if r.get("heat"): self.assertLessEqual(r["heat"],heat[line["age"]],f"{name}: {step}")

    def test_miners(self):
        got={k:(self.miners[k]["radius"],self.miners[k]["seconds"],self.miners[k]["eut"]) for k in ("lv","mv","hv")}
        self.assertEqual(got,{"lv":(8,8,8),"mv":(16,4,32),"hv":(24,2,128)})

    def test_pollution_is_the_same_in_base_and_power(self):
        b,p=self.base["pollution"],self.power["pollution"]
        self.assertFalse(b["on"] or p["on"],"It is off in this run")
        self.assertEqual([b[k] for k in ("smog","poison","plants","sour_rain")],[e["from"] for e in p["effects"]])
        self.assertEqual([b["smog"],b["poison"],b["plants"],b["sour_rain"]],[550000,750000,1000000,2000000])
        self.assertEqual(self.base["machines"]["ebf"]["pollution"],p["per_second"]["EBF"])

    def test_railcraft_boiler(self):
        r=self.power["railcraft"]; full=max(r["sizes"])
        per_second=lambda kind: full*r[kind]["max_heat"]/r["reference_heat"]*r["steam_per_litre"]*20/r[kind]["cycle"]
        self.assertEqual((per_second("low"),per_second("high")),(7200,28800))
        self.assertEqual(self.amount("lv_boiler","steam"),7200)
        heat,ticks,top=r["cold"],0,r["low"]["max_heat"]
        while heat<top-0.5: heat+=(r["step"]+3*r["step"]*(top-heat)/top)/full; ticks+=1
        self.assertAlmostEqual(ticks/72000,2.25,delta=0.1)

    def test_water(self):
        w=self.power["water"]; self.assertEqual((w["steam_per_litre"],w["railcraft_water_tank"],w["pump_t1"],w["pump_steam"]),(160,25,1500,1500))

    def test_crop_breeding(self):
        o=self.tasks["kinds"]["crop_breeding"]["breeding"]["offsets"]
        self.assertEqual((o["manager"],o["medium_two_parents"],o["low_one_parent"]),([0,0,0,1,2,3,4],[-2,-1,0,1,2],[-1,0,0]))

    def test_chunk_claiming_is_off(self):
        c=self.base["chunks"]; self.assertEqual((c["claims"],c["loaded"]),(100,50)); self.assertIn("off",c["what"])

    def test_big_boilers_are_the_same_in_power_and_code(self):
        self.assertEqual([self.power["boilers"][b]["steam"] for b in ("large_bronze","large_steel")],[19200,48000])

    # ---- found by the review and corrected since

    def test_no_line_uses_a_multiblock_of_a_later_age(self):
        """lines.json recipes.kanthal_cool: vacuum_freezer, 135 ticks -> chemical_bath, 800 ticks, 120 EU/t, plus 250 L of coolant. The freezer needs EV circuits."""
        for name,line in self.lines["lines"].items():
            for r in self.recipes(name).values():
                if r["machine"] in MULTIS and r["machine"]!="large_chemical_reactor":
                    self.assertLessEqual(AT[self.base["machines"][MULTIS[r["machine"]]]["age"]],AT[line["age"]],f"{name}: {r['machine']}")

    def test_kanthal_has_coolant(self):
        """progression.json mv_kanthal: add 250 L of coolant for each ingot (quests Coolant and Cooling Kanthal)."""
        self.assertIn("coolant",json.dumps(self.steps["mv_kanthal"]["items"]).lower())

    def test_coolant_needs_lapis(self):
        """ores.json ages.mv.needs: add lapis for coolant."""
        self.assertIn("lapis",self.ores["ages"]["mv"]["needs"])

    def test_line_tier_fits_its_age(self):
        """lines.json lines: nitric_acid_early age mv -> hv (ammonia takes 384 EU/t), circuit_lv_early lv -> mv, nano_cpu_chips and circuit_hv hv -> ev."""
        late=[n for n,x in self.lines["lines"].items() if x["age"]!="steam" and AT[x["tier"]]>AT[x["age"]]]
        self.assertEqual(late,[])

    def test_stainless_steel_line_opens_with_its_milestone(self):
        """lines.json lines.stainless_steel: age and tier hv -> mv, as for kanthal. 480 EU/t runs on two MV hatches, and the hull of HV needs the steel."""
        self.assertEqual(self.lines["lines"]["stainless_steel"]["age"],self.steps["mv_stainless"]["age"])

    def test_first_boards_do_not_need_plastic(self):
        """lines.json lines.coated_boards, age lv: molten polyethylene is a good of MV. LV uses 576 L of glue for 8 boards."""
        self.assertNotIn("molten_polyethylene",[g for r in self.recipes("coated_boards").values() for g in r["in"]])

    def test_fuels_of_the_power_plan_have_a_line(self):
        """lines.json lines: add diesel, tetranitromethane and cetane_boosted_diesel. hv_fuel and the rocket stand on them."""
        self.assertLessEqual({"diesel","tetranitromethane","cetane_boosted_diesel"},{x["product"] for x in self.lines["lines"].values()})

    def test_large_bronze_boiler_steam(self):
        """progression.json mv_bronze_boiler: steam 800 -> 960 L/t, turbines 10 -> 12."""
        self.assertEqual(self.amount("mv_bronze_boiler","steam"),self.power["boilers"]["large_bronze"]["steam"]/20)

    def test_large_bronze_boiler_power(self):
        """gtnh.json infrastructure.mv, power: 480 EU/t -> about 385. LV turbines take 1552 L/s for 32 EU/t."""
        self.assertNotIn("480 EU/t",next(x["how"] for x in self.pack["infrastructure"]["mv"] if x["id"]=="power"))

    def test_eight_nano_mainframes(self):
        """progression.json ev_nano: nano mainframe 1 -> 8, supercomputers 2 -> 16. Two field generators take 4 each."""
        self.assertEqual((self.amount("ev_nano","nano mainframe"),self.amount("ev_nano","nano supercomputer")),(8,16))

    def test_quantum_eye_before_the_ev_circuit_assembler(self):
        """progression.json ev_nano.needs: add ev_radon, and ev_radon.gate false -> true. The assembler takes an EV emitter, and that takes a quantum eye."""
        self.assertIn("ev_radon",self.before("ev_nano")); self.assertTrue(self.steps["ev_radon"]["gate"])

    def test_quantum_star_before_the_iv_circuit_assembler(self):
        """progression.json iv_circuit_assembler.needs: ["iv_parts"] -> add "iv_star". It takes an IV emitter."""
        self.assertIn("iv_star",self.before("iv_circuit_assembler"))

    def test_nether_stars_for_the_field_generators(self):
        """progression.json ev_field.items: add 2 nether stars, one for each generator."""
        self.assertIn("nether star",json.dumps(self.steps["ev_field"]["items"]).lower())

    def test_titanium_does_not_wait_for_nichrome(self):
        """progression.json hv_titanium.needs: remove hv_nichrome. 2140 K at 480 EU/t, kanthal has 2701 K."""
        self.assertNotIn("hv_nichrome",self.before("hv_titanium"))

    def test_multi_smelter_does_not_wait_for_ev_circuits(self):
        """progression.json hv_smelter.needs: ["hv_ev_circuit"] -> ["hv_hull"]. The controller takes HV circuits."""
        self.assertNotIn("hv_ev_circuit",self.before("hv_smelter"))

    def test_first_drilling_plant_is_ev(self):
        """ores.json miners.plant1.age: hv -> ev, as in progression and base. It takes an EV hull and EV circuits."""
        self.assertEqual(self.miners["plant1"]["age"],self.steps["ev_drill"]["age"])

    def test_second_drilling_plant_is_iv(self):
        """ores.json miners.plant2.age: ev -> iv, as in progression and on the wiki page of IV."""
        self.assertEqual(self.miners["plant2"]["age"],self.steps["iv_drill"]["age"])

    def test_tungsten_before_the_drilling_plant(self):
        """progression.json ev_drill.needs: ["ev_hull"] -> add ev_tungsten, which brings the EV assembler of ev_mixer. The controller takes four tungsten gears and 1920 EU/t."""
        self.assertLessEqual({"ev_tungsten","ev_mixer"},self.before("ev_drill"))

    def test_large_gas_turbine_has_one_age(self):
        """base.json machines.large_gas_turbine.age: hv -> ev."""
        self.assertEqual(self.base["machines"]["large_gas_turbine"]["age"],self.power["turbines"]["gas"]["age"].lower())

    def test_mica_is_on_the_lv_list(self):
        """ores.json ages.lv.needs: add mica, or alumino silicate wool. The first coils need it, the vein lies in the Overworld at y 20 to 40."""
        self.assertIn("mica",self.ores["ages"]["lv"]["needs"])

    def test_checklist_names_nickel_before_the_furnace(self):
        """gtnh.json infrastructure.lv: entry lead goes before ebf and must name nickel. tasks.json explore.notes leaves nickel out too."""
        lv=self.pack["infrastructure"]["lv"]; ids=[x["id"] for x in lv]
        self.assertIn("nickel",(lv[ids.index("lead")]["what"]+lv[ids.index("lead")]["how"]).lower())
        self.assertLess(ids.index("lead"),ids.index("ebf"))
        self.assertIn("nickel",self.tasks["kinds"]["explore"]["notes"].lower())

    def test_chunk_loading_works_with_claiming_off(self):
        """progression.json lv_chunks: add the Railcraft personal anchor (LV) and passive anchor (MV), 3x3 chunks. Claims do nothing on default settings."""
        self.assertIn("anchor",json.dumps(self.steps["lv_chunks"]).lower())


if __name__=="__main__": unittest.main()
