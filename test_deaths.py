import json,tempfile,unittest
from pathlib import Path
from deaths import Deaths,group
from office import Office,Refused

def death(t,cause="lava",at=(5,10,5),who="Bot",**more): return dict(t=t,who=who,world="W",cause=cause,pos=list(at),dim=0,by="",**more)

class DeathsTest(unittest.TestCase):
    def setUp(self): self.o=Office(":memory:",clock=lambda: 1000); self.d=Deaths(self.o)
    def test_a_row_of_deaths_is_one_case(self):
        a=[self.d.add(death(t,c)) for t,c in ((100,"lava"),(160,"onFire"),(700,"mob"))]
        self.assertEqual(len(set(a)),1); self.assertEqual(self.d.case(a[0])["deaths"],3); self.assertEqual(len(self.d.deaths(a[0])),3)
        self.assertNotEqual(self.d.add(death(2000)),a[0]); self.assertNotEqual(self.d.add(death(700,who="Other")),a[0])
    def test_reading_twice_counts_once(self):
        with tempfile.TemporaryDirectory() as f:
            p=Path(f)/"d.jsonl"; p.write_text(json.dumps(death(1))+"\n"+json.dumps(death(2))+'\n{"t":3',encoding="utf-8")
            self.assertEqual(len(self.d.read(p)),1); self.assertEqual(self.d.read(p),[]); self.assertEqual(self.d.cases()[0]["deaths"],2)
    def test_a_lesson_that_failed_is_told(self):
        n=self.d.add(death(100)); self.assertEqual(len(self.d.open()),1)
        with self.assertRaises(Refused): self.d.learn(n,"Lead","careful")
        self.d.learn(n,"Lead","Close lava with cobblestone before going on"); self.assertEqual(self.d.open(),[])
        again=self.d.case(self.d.add(death(9000,"inFire",(20,10,5)))); self.assertEqual(again["again_of"],n); self.assertIn("did not help",self.d.sentence(again))
        self.assertIsNone(self.d.case(self.d.add(death(20000,at=(900,10,5))))["again_of"])
    def test_lessons_from_nearby_come_first(self):
        for t,at,s in ((1,(0,0,0),"Stay away from the lava lake"),(5000,(500,0,500),"Wall in before the night starts")): self.d.learn(self.d.add(death(t,at=at)),"Lead",s)
        self.assertEqual(self.d.lessons(at=(0,500,500))[0],"Wall in before the night starts")
    def test_causes(self): self.assertEqual((group("onFire"),group("arrow"),group("somethingNew")),("heat","mobs","somethingNew"))
    def test_a_model_that_leads_learns_first(self):
        self.o.join("Boss",kind="model",role="lead"); self.o.join("Hand","Boss",can=["mine"]); self.o.begin_age("Boss","gtnh","lv"); self.o.unread=lambda *a: []
        n=self.d.add(death(100))
        with self.assertRaisesRegex(Refused,"case"): self.o.assign("Boss","Mine","mine",{},"Hand")
        self.d.learn(n,"Boss","Close lava with cobblestone before going on"); self.o.assign("Boss","Mine","mine",{},"Hand")

if __name__=="__main__": unittest.main()
