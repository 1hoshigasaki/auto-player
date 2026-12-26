import importlib.util,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location("gtnh_backbone",HERE/"backbone.py"); B=importlib.util.module_from_spec(spec); spec.loader.exec_module(B)

class Shape(unittest.TestCase):
    def test_controllers_follow_the_rules(self):
        for n in (1,2):
            self.assertEqual(B.ae.shape_errors(B.comb(n)),[])
            for l in range(n): self.assertEqual(B.ae.shape_errors(B.carrier(l)),[])
    def test_networks_do_not_overlap(self):
        cells=B.comb(2)+B.carrier(0)+B.carrier(1)+[c for _,row,_ in B.faces(2) for c in row]
        self.assertEqual(len(cells),len(set(cells)))
    def test_a_row_fits_a_normal_cable(self):
        for n in (1,2):
            for _,_,sides in B.faces(n): self.assertLessEqual(sum(map(len,sides.values())),8)
    def test_every_tunnel_faces_the_controller(self):
        body=set(B.comb(2))
        for _,_,sides in B.faces(2):
            for c,ss in sides.items():
                for s in ss: self.assertIn(B.ae.step(c,s),body)
    def test_three_layers_are_too_high(self):
        with self.assertRaises(ValueError): B.comb(3)

class Proof(unittest.TestCase):
    def full(self,layers):
        n=B.size(layers)["tunnels"]; halls={f"h{i}":min(32,n-32*i)*32 for i in range(-(-n//32))}
        return B.prove(B.share(halls,1,layers))
    def test_one_layer_full(self):
        out=self.full(1); self.assertEqual((out["faults"],out["without"],out["channels"]),([],0,2560+224))
    def test_two_layers_full(self):
        out=self.full(2); self.assertEqual((out["faults"],out["without"],out["channels"]),([],0,5056+448))
    def test_real_halls(self):
        halls=dict(ores=300,smelting=200,circuits=500,chemistry=400,crops=20); out=B.prove(B.share(halls),halls)
        self.assertEqual(out["faults"],[]); self.assertEqual(out["channels"],sum(halls.values())+224)
    def test_a_fault_is_found(self):   # A tunnel that lost its other end has to show up
        plan=B.share({"a":64},1); w=B.core(plan); B.field(w,plan); c,s=next((c,s) for c,b in w.blocks.items() for s,p in b["parts"].items() if p["kind"]=="p2p" and p.get("out"))
        del w.blocks[c]["parts"][s]; B.ae.separate(w); self.assertTrue(B.ae.check(w))

class Share(unittest.TestCase):
    def test_everything_gets_its_tunnels(self):
        plan=B.share(dict(a=1200,b=40,c=5,d=900)); got={}
        for t in plan["lines"]:
            self.assertLessEqual(sum(t["halls"].values()),32)
            for h,n in t["halls"].items(): got[h]=got.get(h,0)+n
        self.assertEqual(got,plan["halls"])
    def test_second_layer_when_needed(self):
        self.assertEqual(B.share({"a":2000})["layers"],1); self.assertEqual(B.share({"a":3000})["layers"],2)
        with self.assertRaises(ValueError): B.share({"a":9000})
    def test_stages(self):
        self.assertEqual(B.stage(100,"ev")["age"],"ev"); self.assertEqual(B.stage(500,"iv")["age"],"iv"); self.assertEqual(B.stage(4000,"luv")["age"],"luv")
        self.assertFalse(B.stage(4000,"iv")["enough"])
        with self.assertRaises(ValueError): B.stage(10,"hv")

if __name__=="__main__": unittest.main()
