"""Tests for the shared memory of the agents."""
import sqlite3
import tempfile
import threading
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from office import GENERAL, Office, PERSON, Refused, act, to_read


class TestOffice(TestCase):
    def setUp(self):
        self.o=Office(":memory:")
        self.o.join("Lead",role="lead",can=["plan"])
        self.o.join("Foreman",boss="Lead",can=["mine"])
        self.o.join("Digger",boss="Foreman",can=["mine"])

    def test_any_number_of_levels(self):
        self.assertEqual({a["name"]:a["level"] for a in self.o.agents()},{PERSON:0,"Lead":1,"Foreman":2,"Digger":3})
        with self.assertRaisesRegex(Refused,"own boss"): self.o.join("Lead",boss="Digger")

    def test_nothing_said_can_be_changed_or_removed(self):
        self.o.say("Lead",self.o.dm("Lead","Digger"),"Go mine")
        for sql in ("UPDATE message SET text='x'","DELETE FROM message"):
            with self.assertRaisesRegex(sqlite3.IntegrityError,"cannot be"), self.o.db() as db: db.execute(sql)
        self.assertEqual([m["text"] for m in self.o.messages()],["Go mine"])

    def test_the_person_sees_and_joins_any_direct_room(self):
        room=self.o.dm("Lead","Digger")
        self.assertEqual(room,self.o.dm("Digger","Lead"))
        self.o.say(PERSON,room,"I am here too")
        with self.assertRaisesRegex(Refused,"two others"): self.o.say("Foreman",room,"Hello")
        self.assertIn(room,[r["name"] for r in self.o.rooms()])

    def test_closed_threads_take_no_answers_until_opened(self):
        root=self.o.say("Lead",GENERAL,"Who has steel?")
        self.o.say("Digger",GENERAL,"I do",root)
        self.o.set_thread(root,"Lead",False)
        with self.assertRaisesRegex(Refused,"closed"): self.o.say("Digger",GENERAL,"More",root)
        self.o.set_thread(root,PERSON,True)
        self.o.say("Digger",GENERAL,"More",root)
        self.assertEqual([m["text"] for m in self.o.messages(GENERAL)],["Who has steel?"])
        self.assertEqual(len(self.o.messages(GENERAL,root)),3)

    def test_tasks_go_down_the_line_and_close_their_thread(self):
        n=self.o.assign("Lead","Mine 64 coal","mine",dict(item="coal",count=64),"Digger")
        with self.assertRaisesRegex(Refused,"does not work for"): self.o.assign("Digger","You mine","mine",agent="Foreman")
        with self.assertRaisesRegex(Refused,"cannot do breed"): self.o.assign("Lead","Breed 31/31/31 crops","breed",agent="Digger")
        with self.assertRaisesRegex(Refused,"someone else"): self.o.take("Foreman",n)
        self.assertTrue(self.o.take("Digger",n))
        self.assertFalse(self.o.take("Digger",n))
        self.assertTrue(self.o.finish("Digger",n,"64 coal"))
        self.assertFalse(self.o.finish("Digger",n,"again"))
        self.assertEqual((self.o.task(n)["state"],self.o.threads()[0]["open"]),("done",0))

    def test_a_task_is_handed_back_and_somebody_else_goes_on(self):
        self.o.join("Second",boss="Foreman",can=["mine"])
        n=self.o.assign("Lead","Mine 64 coal","mine",dict(item="coal"),"Digger")
        self.o.take("Digger",n)
        with self.assertRaisesRegex(Refused,"not your task"): self.o.hand_back("Second",n,"mine now")
        for bad in (dict(why=""),dict(why="x",made="7"),dict(why="x",lacks={"iron":"many"}),dict(why="x",lacks={"iron":-1}),dict(why="x",lacks=["iron"])):
            with self.assertRaises(Refused): self.o.hand_back("Digger",n,**bad)
        self.assertIn("now open",act(self.o,"Digger",["back",str(n),"No pickaxe",'{"made":20,"lacks":{"Iron Ingot":3},"state":"done"}']))
        t=self.o.task(n)
        self.assertEqual((t["state"],t["agent"],t["args"]["handed"][0]["made"],t["args"]["handed"][0]["lacks"]),("open",None,20,{"Iron Ingot":3}))
        with self.assertRaisesRegex(Refused,"not your task"): self.o.finish("Digger",n)
        self.assertTrue(self.o.give("Lead",n,"Second"))
        self.assertFalse(self.o.give("Lead",n,"Digger"))
        self.o.take("Second",n)
        self.assertTrue(self.o.hand_back("Lead",n,"Silent for 5 minutes"))
        self.assertEqual([h["by"] for h in self.o.task(n)["args"]["handed"]],["Digger","Second"])
        self.o.finish("Lead",n,state="dropped")
        self.assertFalse(self.o.hand_back("Lead",n,"again") if self.o.task(n)["agent"] else False)
        self.assertIn("goes on with this",str(self.o.messages(root=t["thread"])))

    def test_the_inbox_gives_each_message_once(self):
        self.o.say("Lead",self.o.dm("Lead","Digger"),"Go mine")
        self.o.say("Lead",GENERAL,"@Digger hurry")
        self.o.say("Lead",GENERAL,"Nothing for anyone")
        self.assertEqual([m["text"] for m in self.o.inbox("Digger")],["Go mine","@Digger hurry"])
        self.assertEqual(self.o.inbox("Digger"),[])

    def test_a_model_uses_plain_commands(self):
        self.assertIn("thread is 1",act(self.o,"Lead",["assign","Digger","mine","Mine 8 tin",'{"item":"tin"}']))
        n=act(self.o,"Digger",["mine"])[0]["id"]
        act(self.o,"Digger",["take",str(n)])
        act(self.o,"Digger",["finish",str(n),"8 tin"])
        act(self.o,"Digger",["dm","Lead","Done"])
        self.assertEqual([m["text"] for m in act(self.o,"Lead",["inbox"])["new"]],["Done. 8 tin","Done"])
        act(self.o,"Digger",["dm","Lead","Which ore next?"])
        for _ in range(2): self.assertEqual(len(act(self.o,"Lead",["inbox"])["still_waiting_for_your_answer"]),1)
        act(self.o,"Lead",["dm","Digger","Iron"])
        self.assertEqual(act(self.o,"Lead",["inbox"]),dict(new=[],still_waiting_for_your_answer=[]))
        self.assertEqual(len(act(self.o,"Lead",["show","1"])),2)
        for name,words in ((PERSON,["say",GENERAL,"x"]),("Nobody",["inbox"]),("Lead",["shout"]),("Lead",["say","x"])):
            with self.assertRaises(Refused): act(self.o,name,words)

    def test_map(self):
        n=self.o.label("w","overworld","Steel line","line",(5,64,9),(1,64,2),by="Lead")
        self.assertEqual(n,self.o.label("w","overworld","Steel line","line",(1,64,2),(5,64,9),"four furnaces"))
        self.o.rig("w","overworld",(9,40,9),"fluid rig","mod:rig","Lead",target="oil",state="running")
        self.o.rig("w","overworld",(9,40,9),"fluid rig","mod:rig","Lead",state="empty")
        self.assertEqual([(r["target"],r["state"]) for r in self.o.rigs("w")],[("oil","empty")])
        self.assertEqual((len(self.o.find("furnaces")["labels"]),len(self.o.find("oil")["rigs"]),len(self.o.find("100%")["labels"])),(1,1,0))
        self.o.unlabel(n)
        self.assertEqual(self.o.labels(),[])

    def test_many_programs_write_at_once(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"o.db"
            Office(path).join("A")
            def talk():
                o=Office(path)
                for i in range(20): o.say("A",GENERAL,str(i))
            threads=[threading.Thread(target=talk) for _ in range(4)]
            for t in threads: t.start()
            for t in threads: t.join()
            self.assertEqual(Office(path).newest(),80)


class TestReading(TestCase):
    def test_with_a_map_a_card_of_anybody_counts(self):
        class Shelf:
            map={"must":{}}
            def __init__(self,pack,by): self.by=by
            def due(self,age,every): return [dict(title="Miner",state="missing",must=True)] if every else []
            def unread(self,age): return ["Everything"]
        class Plain(Shelf): map={}
        with patch("library.Library",Shelf): self.assertEqual(to_read("gtnh","lv","Chief"),["Miner"])
        with patch("library.Library",Plain): self.assertEqual(to_read("community-modern","lv","Chief"),["Everything"])
    def test_the_refusal_says_how_to_write_it_down(self):
        for pack,age,card in (("gtnh","lv",True),("community-modern","lv",False)):
            o=Office(":memory:"); o.join("Chief",kind="model",role="lead"); o.join("Digger","Chief",can=["mine"]); o.unread=lambda *a: ["Miner"]; o.begin_age("Chief",pack,age)
            with self.assertRaises(Refused) as e: o.assign("Chief","Mine","mine",{},"Digger")
            self.assertEqual("card TITLE FACT" in str(e.exception),card); self.assertIn(f"learned {age} TITLE NOTE --by Chief",str(e.exception))

    def test_a_model_reads_about_the_age_before_it_leads(self):
        o=Office(":memory:")
        o.join("Chief",kind="model",role="lead")
        o.join("Digger","Chief",can=["mine"])
        left=["Miner"]
        o.unread=lambda pack,age,name: left if (pack,age,name)==("gtnh","lv","Chief") else self.fail()
        go=lambda: o.assign("Chief","Mine","mine",{},"Digger")
        with self.assertRaisesRegex(Refused,"where we are"): go()
        o.begin_age("Chief","gtnh","lv")
        with self.assertRaisesRegex(Refused,"Miner"): go()
        left.clear()
        self.assertTrue(go())
        self.assertTrue(o.assign(PERSON,"Mine","mine",{},"Digger"))  # A person need not.
