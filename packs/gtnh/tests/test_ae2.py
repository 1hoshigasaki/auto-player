import json,random,sys,unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import ae2,base

WHOLE={}
def built(version="gtnh",all_main=False):
    key=version,all_main
    if key not in WHOLE: WHOLE[key]=ae2.whole("iv",version,all_main)
    return WHOLE[key]
def codes(w): return Counter(c for c,_ in ae2.check(w))

def run(n,version="modern",kind="glass",hearts=((0,0,0),),device="provider",mode="default"):
    """Controller, a straight cable along x, and n parts: on normal cable up to two for each cell, and an acceptor with power."""
    w=ae2.World(version,mode); hearts=[tuple(c) for c in hearts]
    for c in hearts: w.put(c,"controller","main")
    last=hearts[-1]; first=last[0]
    w.put((first,-1,0),"acceptor","main",eu=5000); w.link(last,(first,-1,0))
    for i in range((n+1)//2):
        c=(first+1+i,0,0); w.put(c,kind,"main"); w.link(last,c); last=c
        for s in ("north","south")[:min(2,n-2*i)]: w.part(c,s,device)
    return w


class Shapes(unittest.TestCase):
    def test_line_and_cross(self):
        self.assertEqual(ae2.shape_errors([(i,0,0) for i in range(7)]),[])
        self.assertEqual([c for c,_ in ae2.shape_errors([(i,0,0) for i in range(8)])],["controller_size"])
        plus=[(0,0,0),(1,0,0),(-1,0,0),(0,1,0),(0,-1,0)]
        self.assertEqual([c for c,_ in ae2.shape_errors(plus)],["controller_cross"])
        self.assertEqual(ae2.shape_errors(plus[:4]),[],"A T is allowed")
        self.assertEqual([c for c,_ in ae2.shape_errors([(0,0,0),(2,0,0)])],["controller_split"])
        self.assertEqual(ae2.shape_errors([(x,y,z) for x in (0,1) for y in (0,1) for z in (0,1)]),[])
        self.assertIn("controller_cross",[c for c,_ in ae2.shape_errors([(x,y,0) for x in range(3) for y in range(3)])])
    def test_planned_shapes(self):
        for n in (1,6,7,30,31,64,150,300):
            s=ae2.controller(n); self.assertGreaterEqual(len(ae2.outlets(s)),n); self.assertEqual(ae2.shape_errors(s),[]); self.assertEqual(len(set(s)),len(s))
        self.assertEqual(len(ae2.controller(6)),1); self.assertEqual(len(ae2.controller(30)),7)
        with self.assertRaises(ValueError): ae2.controller(5000)
    def test_cross_in_the_world(self):
        plus=[(0,0,1),(0,0,-1),(-1,0,0),(1,0,0),(0,0,0)]
        for version in ("modern","gtnh"):
            w=ae2.World(version)
            for c in plus: w.put(c,"controller","main")
            w.put((0,1,0),"acceptor","main",eu=5000); found=codes(w); self.assertTrue(found["controller_cross"] if version=="modern" else found["split"],found)
        w=ae2.World("modern")
        for c in plus: w.put(c,"controller","main")
        w.put((2,0,0),"glass","main"); w.part((2,0,0),"north","terminal"); self.assertEqual(codes(w)["no_channel"],1)


class Channels(unittest.TestCase):
    def test_normal_cable(self):
        self.assertEqual(ae2.check(run(8)),[]); found=codes(run(9)); self.assertEqual((found["no_channel"],found["full_cable"]),(1,1)); self.assertEqual(codes(run(20))["no_channel"],12)
        self.assertEqual(codes(run(16,mode="x2")),{}); self.assertEqual(codes(run(17,mode="x2"))["no_channel"],1); self.assertEqual(codes(run(40,mode="infinite")),{})
    def test_without_controller(self):
        for n,lost in ((8,0),(9,9)):
            w=ae2.World("modern"); w.put((0,0,0),"acceptor","main",eu=100)
            for i in range(n): w.put((i+1,0,0),"glass","main"); w.part((i+1,0,0),"up","import_bus")
            self.assertEqual(codes(w)["no_channel"],lost); self.assertEqual(codes(w)["adhoc_full"],lost>0)
    def test_dense_counts_32(self):
        def comb(branches):
            w=ae2.World("modern"); w.put((0,0,0),"controller","main"); w.put((-1,0,0),"acceptor","main",eu=5000)
            for b in range(branches):
                x=1+2*b
                for i in (x,x+1): w.put((i,0,0),"dense","main")
                for z in range(1,5):
                    w.put((x,0,z),"glass","main",ae2.MIX)
                    for s in ("up","down"): w.part((x,0,z),s,"provider")
            return w
        self.assertEqual(codes(comb(4)),{}); self.assertEqual(codes(comb(5))["no_channel"],8)
        self.assertEqual(ae2.cables(comb(4))[0][:2],(32,32)) ; self.assertIn(((1,0,0)),[c[2] for c in ae2.cables(comb(4)) if c[0]==32])
    def test_whole_block_is_a_thin_way(self):
        """A drive between controller and dense cable lets 8 through, and takes one of them."""
        w=ae2.World("modern"); w.put((0,0,0),"controller","main"); w.put((0,-1,0),"acceptor","main",eu=5000); w.put((1,0,0),"drive","main")
        for i in range(2,8): w.put((i,0,0),"glass","main"); w.part((i,0,0),"up","provider"); w.part((i,0,0),"down","provider")
        self.assertEqual(codes(w)["no_channel"],12-7)
    def test_no_second_way(self):
        """The short cable fills up and the long one with room is not used. This is why a ring is an error."""
        w=run(8); w.put((5,0,0),"glass","main"); w.part((5,0,0),"up","provider"); ring=[(5,0,1),(5,0,2),(4,0,2),(3,0,2),(2,0,2),(1,0,2),(0,0,2),(0,0,1)]
        for c in ring: w.put(c,"glass","main")
        found=codes(w); self.assertGreaterEqual(found["loop"],1)
    def test_emitter_differs(self):
        self.assertEqual(codes(run(20,device="level_emitter"))["no_channel"],0); self.assertEqual(codes(run(20,"gtnh",device="level_emitter"))["no_channel"],12)
    def test_cpu_takes_one(self):
        w=run(7); units=ae2.cpu(w.f,60000,3)
        for c,u in units.items(): w.put((6+c[0],c[1],c[2]),"cpu","main",unit=u)
        w.put((5,0,0),"glass","main"); self.assertEqual(ae2.check(w),[]); self.assertEqual(sum(n["count"] for n in ae2.route(w)["nets"]),8)
        gone=max(units); del w.blocks[6+gone[0],gone[1],gone[2]]; self.assertEqual(codes(w)["cpu_shape"],1)


class Broken(unittest.TestCase):
    """Networks with one mistake each. The checker has to name it."""
    def test_power(self):
        w=run(4); w.blocks[0,-1,0]["eu"]=0; self.assertEqual(codes(w),{"no_power":1}); w.blocks[0,-1,0]["eu"]=1; self.assertEqual(codes(w),{"weak_power":1})
    def test_ten_times_the_power(self):
        need=[ae2.power(run(4,v))[0]["need"] for v in ("modern","gtnh")]; self.assertAlmostEqual(need[1],10*need[0])
        # 3 for the controller and 4 devices, plus 4+2 channels in cables and 4 in the parts, each 1/128, at 2 AE for 1 EU.
        self.assertAlmostEqual(need[0],(3+4+10/128)/2)
    def test_part_on_dense(self): self.assertEqual(codes(run(2,kind="dense"))["part_place"],2)
    def test_drive(self):
        w=run(2); w.put((2,0,0),"drive","main",cells=[dict(type="item",size="1k")]*11); self.assertEqual(codes(w),{"drive_full":1})
    def two(self):
        w=run(2); w.put((10,0,0),"controller","sub"); w.put((9,0,0),"glass","sub"); w.put((10,-1,0),"acceptor","sub",eu=100); return w
    def test_joined_and_split(self):
        w=self.two(); self.assertEqual(codes(w),{})
        for x in range(2,9): w.put((x,0,0),"glass","main")
        found=codes(w); self.assertEqual(found["joined"],1); self.assertTrue(found["controller_split"])
        w.blocks[8,0,0]["color"]="red"; w.blocks[9,0,0]["color"]="blue"; self.assertEqual(codes(w),{})
        del w.blocks[5,0,0]; self.assertEqual(codes(w)["split"],1)
    def test_anchor(self):
        w=self.two()
        for x in range(2,9): w.put((x,0,0),"glass","main"); w.link((x-1,0,0),(x,0,0))
        w.link((9,0,0),(10,0,0)); w.link((10,0,0),(10,-1,0)); self.assertEqual(ae2.separate(w),1); self.assertEqual(codes(w),{})
    def test_storage_ring(self):
        """The main network below, the small one a block above it. Each has a bus that looks into an interface of the other."""
        w=self.two()
        for x in range(2,9): w.put((x,0,0),"glass","main","red")
        w.blocks[9,0,0]["color"]="blue"
        for x in (9,8,7): w.put((x,1,0),"glass","sub","blue")
        for x,a,b in ((8,"storage_bus","interface"),(7,"interface","storage_bus")): w.part((x,0,0),"up",a); w.part((x,1,0),"down",b)
        self.assertEqual(codes(w),{"subnet_loop":1})
        w.blocks[7,0,0]["parts"]["up"]["stock"]=True; self.assertEqual(codes(w),{},"An interface with set slots shows only those")
    def test_fibre(self):
        w=run(2); w.put((0,0,-2),"controller","sub"); w.put((0,0,-1),"glass","main"); self.assertTrue(codes(w)["joined"])
        w.part((0,0,-1),"north","fiber"); self.assertEqual(codes(w),{}); del w.blocks[0,0,-1]["parts"]["north"]; w.part((0,0,-1),"north","anchor"); self.assertEqual(codes(w),{"no_power":1})


class Tunnels(unittest.TestCase):
    def pair(self,devices,**change):
        """Main controller, tunnel in, carrier cable, tunnel out, dense cable, devices."""
        w=ae2.World("modern"); w.put((0,0,0),"controller","main"); w.put((-1,0,0),"acceptor","main",eu=5000)
        for x in range(1,5): w.put((x,0,0),"glass","carrier","white")
        w.part((1,0,0),"west","p2p",freq="a"); w.part((4,0,0),"east","p2p",freq=change.get("freq","a"),out=True)
        w.put((0,0,1),"glass","main","red"); w.part((0,0,1),"east","fiber"); w.put((1,0,1),"glass","carrier","white")
        for i in range(devices//8): 
            w.put((5+2*i,0,0),"dense","main","red"); w.put((6+2*i,0,0),"dense","main","red")
            for z in range(1,5): w.put((5+2*i,0,z),"glass","main","red"); w.part((5+2*i,0,z),"up","provider"); w.part((5+2*i,0,z),"down","provider")
        return w
    def test_carries_32(self):
        self.assertEqual(ae2.check(self.pair(32)),[]); self.assertEqual(codes(self.pair(40))["no_channel"],8)
        r=ae2.route(self.pair(32)); self.assertEqual({tuple(x["nets"]):x["count"] for x in r["nets"]},{("main",):32,("carrier",):2})
    def test_wrong_name(self): found=codes(self.pair(8,freq="b")); self.assertEqual(found["p2p"],2); self.assertEqual(found["split"],1)
    def test_no_nesting(self):
        """An ME tunnel behind another ME tunnel gets no channel."""
        w=self.pair(8); w.put((7,0,0),"glass","main","red"); w.part((7,0,0),"down","p2p",freq="c"); w.put((7,-1,0),"dense","x"); found=codes(w); self.assertEqual(found["no_channel"],1)


class Planned(unittest.TestCase):
    def everything(self,p):
        """The checker, and next to it a plain count of the devices behind each cable, which does not use the routing."""
        w=p["world"]; r=ae2.route(w); self.assertEqual(ae2.check(w,r),[]); most=0
        for x in r["nets"]:
            kids={}
            for n,q in x["parent"].items(): kids.setdefault(q,[]).append(n)
            total={}; line=[n for n in kids.get(None,[])]; walk=[]
            while line: n=line.pop(); walk.append(n); line+=kids.get(n,[])
            for n in reversed(walk):
                kind=ae2.kind_of(w,n); mine=kind not in ("cpu",) and ae2.wants(w,n); total[n]=mine+sum(total[k] for k in kids.get(n,[]))
                if n[0]=="b" and w.cable(n[1]): self.assertLessEqual(total[n],32 if kind=="dense" else 8,n); most=max(most,total[n])
        self.assertGreater(most,0); return r
    def test_base_with_subnets(self):
        p=built(); r=self.everything(p); names={tuple(x["nets"]) for x in r["nets"]}; self.assertEqual(names,{("main",),("carrier",),("sub ore",),("sub tanks",),("sub power",),("sub crops",)})
        self.assertEqual({x["count"] for x in r["nets"] if x["nets"]==["carrier"]},{2*len(p["trunks"])})
    def test_all_in_one_like_base_counts(self):
        with self.assertRaisesRegex(ValueError,"trunks"): ae2.whole(all_main=True)  # The furnaces of the whole base are too many for one controller without subnets.
        p=ae2.whole(all_main=True,base_plan=base.plan("iv",counts={"large_gas_turbine":4,"generator_row":2,"ebf":15,"chemical_reactor":4.5,"distillation_tower":2.5,"vacuum_freezer":5})); self.everything(p); there=base.channels(p["base"])["halls"]; got=Counter(i["group"] for g in p["trunks"] for c in g["trunk"] for i in c["items"])
        self.assertEqual({h:n for h,n in there.items() if h!="storage"},dict(got))
    def test_nothing_in_a_machine_or_lane(self):
        p=built(); w=p["world"]; solid=set().union(*(ae2.box_cells(s["box"]) for q in p["base"]["plots"] for s in q["slots"] if s["key"] not in ("me_core","crafting_cpu"))); self.assertFalse(solid&set(w.blocks))
        for l in p["base"]["lanes"]:
            if l["id"]!="me": self.assertFalse(set(l["main"]+[c for b in l["branches"] for c in b["cells"]])&set(w.blocks))
        cross=[c for c in w.blocks if 0<=c[2]<16]; lane=next(l for l in p["base"]["lanes"] if l["id"]=="me"); self.assertTrue(set(cross)<=set(lane["main"]+[c for b in lane["branches"] for c in b["cells"]]))
    def test_checker_sees_damage(self):
        """Break the big plan at random places. Every cut that takes a device off has to be found."""
        p=ae2.demo(); w=p["world"]; rnd=random.Random(4); wires=sorted(c for c in w.blocks if w.cable(c)); ends={c for c in wires if sum(c in l for l in w.links)<2 and not any(q["kind"]!="anchor" for q in w.blocks[c]["parts"].values())}
        for c in rnd.sample(sorted(set(wires)-ends),25): b=w.blocks.pop(c); self.assertTrue(ae2.check(w),c); w.blocks[c]=b
        self.assertEqual(ae2.check(w),[])
        n=0
        for c in wires:
            for s,q in list(w.blocks[c]["parts"].items()):
                if q["kind"]=="anchor" and ae2.step(c,s) in w.blocks: del w.blocks[c]["parts"][s]; self.assertTrue({"loop","joined"}&set(codes(w)),(c,s)); w.blocks[c]["parts"][s]=q; n+=1
        self.assertGreater(n,0)
    def test_flat_lists(self):
        for version in ("modern","gtnh"):
            for style in ("direct","p2p"):
                with self.subTest(version=version,style=style): self.everything(ae2.demo(version,style))
        items=[dict(id=str(i),at=(25+i%5*5,1,i//5*2),face="east",kind="provider") for i in range(200)]; p=ae2.small(items,"gtnh",hold=["a"]*1+["b","c","d","e","f"]); self.assertEqual(p["style"],"p2p"); r=self.everything(p)
        self.assertEqual(sum(b["kind"]=="level_maintainer" for b in p["world"].blocks.values()),2); self.assertEqual(sum(ae2.kind_of(p["world"],n)=="provider" for x in r["nets"] for n in x["got"]),200)
        with self.assertRaises(ValueError): ae2.small([items[0],items[0]])
    def test_order(self):
        p=built(); w=p["world"]; steps=ae2.order(p); placed=set()
        for s in steps:
            if s["do"]=="place":
                self.assertTrue("on" not in s or s["on"] in placed); placed.add(s["at"])
            elif s["do"]=="part": self.assertIn(s["at"],placed)
        self.assertEqual(placed,set(w.blocks)); self.assertEqual(sum(s["do"]=="part" for s in steps),sum(len(b["parts"]) for b in w.blocks.values())); self.assertEqual(sum(s["do"]=="pair" for s in steps),len(p["trunks"]))
        s=ae2.support(ae2.demo()); self.assertEqual(set(s["missing"]),{"partition"}); self.assertGreater(s["ready"],500)

    def test_every_block_has_a_command_that_clicks_something(self):
        p=ae2.demo(); done=set(); laid=0
        for s in ae2.order(p):
            c=ae2.command(s)
            if not c: continue
            laid+=1; at=(c["x"],c["y"],c["z"]); self.assertIn(c["side"],ae2.SIDES)
            if s["do"]=="part": self.assertIn(at,done)
            else:
                self.assertTrue(ae2.step(at,ae2.BACK[c["side"]]) in done or at[1]==1 or not done,(at,c)); done.add(at)
        self.assertEqual(done,set(p["world"].blocks)); self.assertGreater(laid,450)
        self.assertIn("C",ae2.chart(ae2.demo()["world"]))


class Stores(unittest.TestCase):
    def test_cells(self):
        f=ae2.facts("modern"); self.assertEqual([ae2.cell_room(f,"item","1k",n) for n in (1,63)],[8128,4160]); self.assertEqual(ae2.cell_room(f,"item","64k",63),266240)
        self.assertEqual(ae2.cell_room(ae2.facts("gtnh"),"fluid","1k",1),(1024-8)*2048)
        with self.assertRaises(ValueError): ae2.cell_room(ae2.facts("gtnh"),"fluid","1k",6)
    def test_drives(self):
        f=ae2.facts("modern"); goods=[dict(item="iron",amount=1000000)]+[dict(item=f"x{i}",amount=100) for i in range(700)]+[dict(item="water",amount=10**7,fluid=True)]; drives=ae2.storage(f,goods); by={}
        for d in drives:
            self.assertLessEqual(len(d["cells"]),10); self.assertEqual({c["priority"] for c in d["cells"]},{d["priority"]}); by.setdefault(d["group"],[]).extend(d["cells"])
        self.assertGreaterEqual(len(by["bulk"])*ae2.cell_room(f,"item","64k",1),1000000); self.assertTrue(all(c["filter"]==["iron"] for c in by["bulk"])); self.assertGreaterEqual(63*len(by["general"]),700); self.assertEqual({c["type"] for c in by["fluid"]},{"fluid"})
        self.assertGreater(f["plan"]["priority"]["bulk"],f["plan"]["priority"]["general"])
    def test_job(self):
        f=ae2.facts("modern"); r={"motor":{"out":1,"in":{"rod":2,"wire":4}},"rod":{"out":2,"in":{"ingot":1}}}; j=ae2.job(f,r,"motor",10)
        # 10 motors, 20 rods, 40 wires, 10 ingots, 10 + 10 runs, 4 nodes of 8.
        self.assertEqual(j["bytes"],80+20+32); self.assertEqual(j["runs"],{"motor":10,"rod":10})
        with self.assertRaises(ValueError): ae2.job(f,{"a":{"out":1,"in":{"b":1}},"b":{"out":1,"in":{"a":1}}},"a",1)
    def test_cpu(self):
        for v in ("modern","gtnh"):
            f=ae2.facts(v)
            for size,co in ((1000,0),(70000,5),(3000000,17)):
                box=ae2.cpu(f,size,co); n=[max(c[i] for c in box)+1 for i in range(3)]; self.assertEqual(n[0]*n[1]*n[2],len(box)); got=Counter(box.values())
                self.assertGreaterEqual(sum(f["cpu"]["storage"].get(u,0)*k for u,k in got.items()),size); self.assertEqual(sum(f["cpu"]["threads"].get(u,0)*k for u,k in got.items()),co)
        self.assertEqual(ae2.helpers(f,16,8),7); self.assertEqual(ae2.helpers(f,16,200),0)
    def test_patterns(self):
        f=ae2.facts("modern"); plate=dict(name="plate",out={"plate":1},ticks=50,circuit=1); plate["in"]={"ingot":1}; foil=dict(name="foil",out={"foil":4},ticks=50,circuit=10); foil["in"]={"ingot":1}
        wash=dict(name="wash",out={"clean":1},chance={"dust":0.3},fluids={"water":1000},ticks=20,keep=["mold"]); wash["in"]={"crushed":1}
        hosts=ae2.patterns(f,[dict(machine="bender",count=6,recipes=[plate,foil]),dict(machine="washer",count=1,tank=16000,recipes=[wash])]); self.assertEqual(len(hosts),3); self.assertEqual(sum(h["count"] for h in hosts),7)
        self.assertEqual({h["circuit"] for h in hosts},{1,10,None}); one=hosts[0]["patterns"][0]; self.assertEqual((one["inputs"],one["outputs"],hosts[0]["blocking"]),({"ingot":64},{"plate":64},False))
        w=hosts[2]["patterns"][0]; self.assertEqual((w["times"],w["fluids"],w["outputs"],w["goes_back"],hosts[2]["keep"]),(16,{"water":16000},{"clean":16},["dust"],["mold"])); self.assertNotIn("circuit",json.dumps(w))
        with self.assertRaises(ValueError): ae2.patterns(f,[dict(machine="bender",count=1,recipes=[plate,foil])])
        luck=dict(name="luck",chance={"gem":0.1}); luck["in"]={"a":1}
        with self.assertRaises(ValueError): ae2.patterns(f,[dict(machine="sifter",count=1,recipes=[luck])])
        many=[dict(plate,name=f"p{i}",circuit=None) for i in range(10)]; h=ae2.patterns(f,[dict(machine="bender",count=2,recipes=many)]); self.assertEqual([len(q["patterns"]) for q in h],[9,1]); self.assertTrue(all(q["blocking"] for q in h))
    def test_stock(self):
        s=ae2.stock(ae2.facts("gtnh"),[f"plate {i}" for i in range(11)]); self.assertEqual((s["devices"],s["rows"][0]["keep"]),(3,1000)); s=ae2.stock(ae2.facts("modern"),{"foil":1001},{"foil":{"out":4}}); self.assertEqual((s["devices"],s["rows"][0]["order"]),(0,1004))


class Facts(unittest.TestCase):
    def test_links(self):
        for v in ("modern","gtnh"):
            f=ae2.facts(v)
            for part in ("channels","controller","power","cells","cpu","patterns"): self.assertTrue(f[part]["link"].startswith("https://"),(v,part))
            self.assertEqual({"controller","glass","dense","drive","provider","p2p","fiber","anchor","cpu"}-set(f["kinds"]),set())
        self.assertEqual((f["channels"]["face"],f["channels"]["normal"]),(base.facts()["ae2"]["face"],base.facts()["ae2"]["cable"]))
        with self.assertRaises(ValueError): ae2.facts("1.12")

if __name__=="__main__": unittest.main()
