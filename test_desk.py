"""A bot reports to the office, takes tasks from people there and draws the map."""
from types import SimpleNamespace
from unittest import TestCase

from crew import ore_named
from desk import Desk, LEAD, PROGRESS, areas, groups
from office import GENERAL, Office, PERSON


class TestDesk(TestCase):
    def setUp(self):
        self.o=Office(":memory:")
        self.lead=Desk(LEAD,role="lead",office=self.o)
        self.worker=Desk("Worker-1",LEAD,can=["mine"],office=self.o)
        for d in (self.lead,self.worker): d.world="w"

    def test_a_stage_is_a_thread_that_closes(self):
        self.lead.event("done",dict(name="steel"))  # Done long ago.
        self.lead.event("stage",dict(name="gtceu:lv_bender"))
        self.lead.event("note",dict(text="Meanwhile making glass"))
        self.lead.event("note",dict(text="Stopped while making play:1637 > run:1092"))
        self.lead.event("done",dict(name="gtceu:lv_bender"))
        root,=self.o.threads(PROGRESS)
        self.assertEqual((root["title"],root["open"]),("Working on lv bender",0))
        self.assertEqual([m["text"] for m in self.o.messages(PROGRESS,root["root"])],["Working on lv bender","Meanwhile making glass","Finished"])

    def test_the_board_of_the_lead_shows_as_a_task(self):
        self.worker.begin(dict(kind="mine",item="minecraft:gold_ingot",count=192))
        self.worker.event("note",dict(text="Dug a way through"))
        self.worker.end(dict(kind="mine",item="minecraft:gold_ingot",count=192),101,{"minecraft:raw_gold":101})
        t,=self.o.tasks()
        self.assertEqual((t["boss"],t["agent"],t["state"],t["result"]),(LEAD,"Worker-1","done","Brought 101 raw gold."))
        self.assertEqual(len(self.o.messages(GENERAL,t["thread"])),3)

    def test_a_person_asks_in_words_and_gets_the_whole_amount(self):
        room=self.o.dm(PERSON,"Worker-1")
        self.o.say(PERSON,room,"mine 100 unobtainium")
        self.worker.answer(ore_named)
        self.assertIn("no ore called",self.o.messages(room)[-1]["text"])
        self.o.say(PERSON,room,"mine 100 coal please")
        self.worker.answer(ore_named)
        task,=self.worker.asked(ore_named)
        self.assertEqual((task["item"],task["count"]),("minecraft:coal",100))
        for useful,done,state in ((60,0,"taken"),(50,60,"done")):
            self.worker.begin(task)
            self.worker.end(task,useful,{"minecraft:coal":useful},done)
            self.assertEqual(self.o.task(task["office"])["state"],state)

    def test_it_answers_in_the_middle_of_a_trip_and_closes_what_a_stop_left_open(self):
        self.lead.event("stage",dict(name="steel"))
        lead=Desk(LEAD,role="lead",office=self.o)
        self.assertEqual(self.o.threads(PROGRESS,True),[])
        driver=SimpleNamespace(state=lambda: dict(pos=[1,64,2],health=20.0))
        lead.attach(driver,"w",SimpleNamespace(),ore_named)
        lead.event("stage",dict(name="steel"))
        room=self.o.dm(PERSON,LEAD)
        self.o.say(PERSON,room,"status?")
        self.assertEqual(driver.state()["pos"],[1,64,2])
        self.assertEqual(self.o.messages(room)[-1]["text"],"Working on steel")
        self.assertEqual(self.o.agents()[1]["x"],1)

    def test_no_bot_answers_a_bot(self):
        self.lead.tell("Worker-1","status")
        self.worker.answer(ore_named)
        self.assertEqual(self.o.newest(),1)

    def test_a_broken_office_stops_nobody(self):
        self.worker.office.say=None
        self.worker.event("retry",dict(reason="x",attempt=1))
        self.worker.tell(LEAD,"x")

    def test_map_keeps_what_people_did(self):
        rows=[((x,64,1),"gtceu:hp_boiler","power house","") for x in range(3)]+[((1,64,9),"gtceu:lv_bender","machine row","runs bender recipes"),((99,64,99),"minecraft:torch","path","")]
        self.assertEqual([g[0] for g in groups(rows)],["hp boiler (3)","lv bender"])
        self.assertEqual(areas(rows)[2][2:4],([0,64,1],[2,64,1]))
        own=self.o.label("w","minecraft:overworld","My spot","area",(5,64,5))
        self.lead.survey(rows)
        self.assertEqual([(c["cx"],c["cz"]) for c in self.o.chunks("w")],[(0,0)])
        bender=next(r for r in self.o.labels("w") if r["text"]=="lv bender")
        self.o.unlabel(bender["id"])
        self.lead.survey(rows[1:])
        self.assertEqual(sorted(r["text"] for r in self.o.labels("w") if r["kind"]=="machine"),["hp boiler (2)"])
        self.assertIn(own,[r["id"] for r in self.o.labels("w")])
