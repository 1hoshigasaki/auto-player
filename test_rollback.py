import os,tempfile,unittest,zipfile
from pathlib import Path
from office import Office,Refused
import rollback as R

H=3600
class RollbackTest(unittest.TestCase):
    def setUp(self):
        self.now=100*H; self.o=Office(":memory:",clock=lambda: self.now); self.r=R.Rollback(self.o); self.o.join("Lead"); self.o.join("Hand","Lead",can=["mine"])
    def work(self,title,at): self.now=at; n=self.o.assign("Lead",title,"mine",{"count":64},"Hand"); self.o.take("Hand",n); self.o.finish("Hand",n,"64"); return n
    def test_lost_work_comes_back(self):
        self.work("Before",10*H); a=self.work("Mine tin",13*H); b=self.work("Mine coal",14*H); busy=self.o.assign("Lead","Mine iron","mine",{},"Hand"); self.o.take("Hand",busy)
        self.now=15*H; n,again=self.r.loaded("Lead",12*H,"a.zip","explosion","The power house blew up")
        new=[self.o.task(t) for t in again]; self.assertEqual([t["title"] for t in new],["Again: Mine tin","Again: Mine coal"]); self.assertEqual((new[0]["args"],new[0]["agent"],new[0]["state"]),({"count":64},"Hand","open"))
        self.assertEqual(self.o.task(busy)["state"],"open"); self.assertEqual(self.o.task(a)["state"],"done"); self.assertIn("180 minutes",self.o.messages("general")[-1]["text"])
        with self.assertRaises(Refused): self.r.loaded("Lead",12*H,"a.zip","explosion","The power house blew up")
    def test_when_it_is_worth_it(self):
        kept=[(20*H,"new"),(18*H,"old")]; self.now=21*H; ask=lambda repair,damage=20.5*H,**k: self.r.advise(kept,repair,damage,**k)["load"]
        self.assertIsNone(ask(20)); self.assertIsNone(ask(80)); self.assertEqual(ask(100),"new"); self.assertEqual(ask(0,broken=True),"new")
        self.assertIsNone(ask(200,19*H)); self.assertEqual(ask(300,19*H),"old"); self.assertIsNone(ask(9999,17*H))  # The damage is in the newer backup too.
    def test_too_many_loads_are_looked_into(self):
        self.now=50*H; self.r.loaded("Lead",49*H,"a","fire","Rain burnt the hall"); self.assertEqual(self.r.open(),[])
        self.now=60*H; n,_=self.r.loaded("Lead",59*H,"b","deleted","A bot dug the floor away"); self.assertEqual([c["id"] for c in self.r.open()],[n])
        self.assertIsNone(self.r.advise([(59*H,"b")],9999,59.5*H)["load"]); self.r.learn(n,"Lead","Bots may not dig inside the base area"); self.assertEqual(self.r.open(),[])
        self.now=900*H; self.r.loaded("Lead",899*H,"c","fire","Rain again in another hall"); self.assertEqual(len(self.r.open()),1)
    def test_a_model_that_leads_finds_the_reason_first(self):
        self.o.join("Boss",kind="model",role="lead"); self.o.join("Arm","Boss",can=["mine"]); self.o.begin_age("Boss","gtnh","lv"); self.o.unread=lambda *a: []
        for t in (50,51): self.now=t*H; n,_=self.r.loaded("Boss",(t-1)*H,str(t),"fire","Rain burnt the hall")
        with self.assertRaisesRegex(Refused,"rollback"): self.o.assign("Boss","Mine","mine",{},"Arm")
        self.r.learn(n,"Boss","Close the roof before a machine is set"); self.o.assign("Boss","Mine","mine",{},"Arm")
    def test_only_whole_files_count(self):
        with tempfile.TemporaryDirectory() as d:
            for i,name in enumerate(("a.zip","b.zip")):
                with zipfile.ZipFile(Path(d)/name,"w") as z: z.writestr("world/level.dat","x")
                os.utime(Path(d)/name,(1000+i,1000+i))
            (Path(d)/"half.zip").write_bytes(b"PK"); self.assertEqual([n for _,n in R.backups(d)],["b.zip","a.zip"])
        self.now=1001+2*H; self.assertFalse(self.r.stale([(1001,"b")])); self.now+=H; self.assertTrue(self.r.stale([(1001,"b")])); self.assertTrue(self.r.stale([]))

if __name__=="__main__": unittest.main()
