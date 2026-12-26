"""Tests for the website of the office."""
from http.client import HTTPConnection
from pathlib import Path
from unittest import TestCase, mock
import json
import sys
import tempfile
import threading
import types

from hub import BODY, Hub
from office import GENERAL, Office, PERSON


class TestPlaces(TestCase):
    """Two runs on one site."""
    def test_runs_stay_apart(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            old,new=Office(Path(d)/"a.db"),Office(Path(d)/"b.db"); old.say(PERSON,"general","old world")
            hub=Hub(old,0,pause=.05,more=dict(gtnh=new)); run=threading.Thread(target=hub.serve_forever,kwargs=dict(poll_interval=.02)); run.start()
            def ask(method,path,body=None):
                line=HTTPConnection("127.0.0.1",hub.port,timeout=5)
                try: line.request(method,path,body and json.dumps(body),{"Content-Type":"application/json"}); r=line.getresponse(); return r.status,json.loads(r.read())
                finally: line.close()
            try:
                self.assertEqual(ask("POST","/api/say?office=gtnh",dict(room="general",text="new world"))[0],200)
                words=lambda path: [m["text"] for m in ask("GET",path)[1]]
                self.assertEqual(words("/api/messages?room=general"),["old world"]); self.assertEqual(words("/api/messages?room=general&office=gtnh"),["new world"])
                self.assertEqual([o["id"] for o in ask("GET","/api/offices")[1]],["","gtnh"]); self.assertEqual(ask("GET","/api/state?office=mars")[0],404); self.assertEqual(ask("POST","/api/say?office=mars",dict(room="general",text="x"))[0],404)
            finally: hub.shutdown(); run.join(); hub.server_close()


class TestHub(TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.o=Office(Path(self.folder.name)/"o.db")
        self.o.join("Lead",role="lead",can=["plan"])
        self.o.join("Digger",boss="Lead",can=["mine"])
        self.hub=Hub(self.o,0,pause=.05)
        run=threading.Thread(target=self.hub.serve_forever,kwargs=dict(poll_interval=.02))
        run.start()
        self.addCleanup(lambda: (self.hub.shutdown(),run.join(),self.hub.server_close()))

    def ask(self,method,path,body=None,**head):
        line=HTTPConnection("127.0.0.1",self.hub.port,timeout=5)
        try:
            line.request(method,path,body,{k.replace("_","-"):v for k,v in head.items()})
            r=line.getresponse()
            return r.status,r.read(),r.headers
        finally: line.close()
    def get(self,path,code=200,**head):
        status,body,_=self.ask("GET",path,**head)
        self.assertEqual(status,code,body)
        return json.loads(body)
    def post(self,path,code=200,**body):
        status,answer,_=self.ask("POST",path,json.dumps(body),Content_Type="application/json")
        self.assertEqual(status,code,answer)
        return json.loads(answer)

    def test_only_its_own_address(self):
        for host in ("evil.example",f"evil.example:{self.hub.port}","127.0.0.1",f"127.0.0.1:{self.hub.port+1}",""):
            self.get("/api/state",403,Host=host)
            self.assertEqual(self.ask("POST","/api/say","{}",Host=host,Content_Type="application/json")[0],403)
        self.get("/api/state",Host=f"localhost:{self.hub.port}")
        self.assertEqual(self.hub.server_address[0],"127.0.0.1")

    def test_other_websites_cannot_write(self):
        body=json.dumps(dict(room=GENERAL,text="Hi"))
        for origin in ("http://evil.example","null","http://127.0.0.1:1",f"https://127.0.0.1:{self.hub.port}"):
            self.assertEqual(self.ask("POST","/api/say",body,Origin=origin,Content_Type="application/json")[0],403)
        for kind in ("text/plain","application/x-www-form-urlencoded",""): self.assertEqual(self.ask("POST","/api/say",body,Content_Type=kind)[0],415)
        self.assertEqual(self.ask("POST","/api/say"," "*(BODY+1),Content_Type="application/json")[0],413)
        self.assertEqual(self.o.newest(),0)
        self.assertEqual(self.ask("POST","/api/say",body,Origin=f"http://localhost:{self.hub.port}",Content_Type="application/json; charset=utf-8")[0],200)

    def test_files_stay_in_their_folder(self):
        for path in ("/../hub.py","/..%2fhub.py","/%2e%2e/office.py","/..%5chub.py","/hub.py","/a/hub.css","/C:%5cWindows%5cwin.ini","/hub.css%00.html","/nothing.js"): self.get(path,404)
        status,body,head=self.ask("GET","/")
        self.assertEqual((status,head["Content-Type"],head["X-Content-Type-Options"]),(200,"text/html; charset=utf-8","nosniff"))
        self.assertIn("default-src 'self'",head["Content-Security-Policy"])
        self.assertNotIn(b"http",body)

    def test_the_page_never_puts_data_into_html(self):
        code=(Path(__file__).parent/"hubweb"/"hub.js").read_text("utf-8")
        for word in ("innerHTML","outerHTML","insertAdjacentHTML","document.write","eval("): self.assertNotIn(word,code)

    def test_posts_are_always_by_the_person(self):
        self.post("/api/say",room=GENERAL,text="Hello",author="Lead",by="Lead")
        self.assertEqual([(m["author"],m["text"]) for m in self.get("/api/messages?room=general")],[(PERSON,"Hello")])
        self.post("/api/map/label",world="w",dim="d",text="Steel",kind="line",at=[1,2,3],by="Lead")
        self.assertEqual(self.o.labels()[0]["by"],PERSON)

    def test_bad_input_is_explained(self):
        self.assertIn("no room",self.post("/api/say",400,room="nowhere",text="Hi")["error"])
        self.assertIn("1 to 4000",self.post("/api/say",400,room=GENERAL,text=" ")["error"])
        for body in ("nonsense","[1]","["*50000): self.assertEqual(self.ask("POST","/api/say",body,Content_Type="application/json")[0],400)
        for query in ("root=x","limit=-1","after=1.5"): self.get("/api/messages?"+query,400)
        self.post("/api/map/label",400,world="w",dim="d",text="A",kind="b",at=[1,True,2])
        self.post("/api/nothing",404)

    def test_messages_and_threads(self):
        room=self.post("/api/dm",**{"with":"Digger"})["room"]
        self.post("/api/channel",name="oil",topic="Pumps")
        self.post("/api/channel",400,name="Not Good")
        self.o.say("Digger",room,"I found oil")
        root=self.o.say("Lead",self.o.dm("Lead","Digger"),"Between us")
        self.assertEqual([m["text"] for m in self.get("/api/messages/search?q=between")],["Between us"])
        self.post("/api/say",room="@Digger,Lead",text="I can see this",root=root)
        state=self.get("/api/state")
        self.assertEqual({r["name"] for r in state["rooms"]},{GENERAL,"oil",room,"@Digger,Lead"})
        self.assertEqual([(h["root"],h["answers"],h["open"]) for h in state["threads"]],[(root,1,1)])
        self.post("/api/thread",root=root,open=False)
        self.assertIn("closed",self.post("/api/say",400,room="@Digger,Lead",text="More",root=root)["error"])
        self.post("/api/thread",root=root,open=True)
        self.post("/api/say",room="@Digger,Lead",text="More",root=root)
        self.assertEqual(len(self.get(f"/api/messages?root={root}")),3)
        self.post("/api/thread",400,root=9999,open=True)

    def test_older_messages(self):
        for i in range(5): self.o.say("Lead",GENERAL,str(i))
        page=self.get("/api/messages?room=general&limit=2")
        self.assertEqual([m["text"] for m in page],["3","4"])
        self.assertEqual([m["text"] for m in self.get(f"/api/messages?room=general&limit=2&before={page[0]['id']}")],["1","2"])
        self.assertEqual([m["text"] for m in self.get(f"/api/messages?room=general&after={page[0]['id']}")],["4"])

    def test_tasks(self):
        n=self.post("/api/task",title="Mine coal",kind="mine",args=dict(item="coal",count=64),agent="Digger")["id"]
        self.assertEqual([(t["boss"],t["agent"],t["args"]["count"]) for t in self.get("/api/state")["tasks"]],[(PERSON,"Digger",64)])
        self.assertIn("Nobody here can do breed",self.post("/api/task",400,title="Breed",kind="breed")["error"])
        self.assertIn("Lead cannot do mine",self.post("/api/task",400,title="Mine",kind="mine",agent="Lead")["error"])
        self.assertIn("Nobody here is called",self.post("/api/task",400,title="Mine",kind="mine",agent="Ghost")["error"])
        self.post("/api/task/drop",id=n)
        self.assertIn("already over",self.post("/api/task/drop",400,id=n)["error"])
        self.assertEqual(self.o.task(n)["state"],"dropped")
        self.post("/api/task/drop",400,id=99)

    def test_unread(self):
        first=self.o.say("Lead",GENERAL,"One")
        last=self.o.say("Lead",GENERAL,f"Two @{PERSON}")
        self.o.say(PERSON,GENERAL,"Mine does not count")
        answer=self.o.say("Digger",GENERAL,"An answer",first)
        self.assertEqual(self.post("/api/unread",base=0),dict(rooms=dict(general=dict(new=2,pings=1)),threads={str(first):1}))
        self.assertEqual(self.post("/api/unread",base=0,rooms=dict(general=last)),dict(rooms=dict(general=dict(new=0,pings=0)),threads={str(first):1}))
        self.assertEqual(self.post("/api/unread",base=0,rooms=dict(general=last),threads={str(first):answer}),dict(rooms={},threads={}))
        self.assertEqual(self.post("/api/unread",base=answer),dict(rooms={},threads={}))
        self.post("/api/unread",400,base=0,rooms=dict(general="x"))

    def test_events_tell_of_changes(self):
        line=HTTPConnection("127.0.0.1",self.hub.port,timeout=5)
        self.addCleanup(line.close)
        line.request("GET","/api/events")
        r=line.getresponse()
        self.addCleanup(r.close)
        def event():
            while True:
                text=r.fp.readline()
                if text.startswith(b"data: "): return json.loads(text[6:])
        a=event()
        self.assertEqual(a["state"],self.get("/api/state")["version"])
        self.o.say("Lead",GENERAL,"News")
        b=event()
        self.assertEqual((b["newest"],b["state"]),(a["newest"]+1,a["state"]))
        self.o.beat("Digger",doing="Digging")
        c=event()
        self.assertNotEqual(c["state"],b["state"])
        self.o.add_chunk("w","d",1,2,"Lead")
        self.assertNotEqual(event()["map"],c["map"])

    def test_map(self):
        self.post("/api/map/chunk",world="w",dim="d",cx=-3,cz=4,add=True)
        n=self.post("/api/map/label",world="w",dim="d",text="Steel",kind="line",at=[1,2,3],to=[4,5,6],note="Four furnaces")["id"]
        self.o.beat("Digger",world="w",dim="d",x=1,y=2,z=3)
        self.o.rig("v","d",(1,2,3),"pump","mod:pump","Lead",target="oil")
        got=self.get("/api/map/base?world=w")
        self.assertEqual((got["worlds"],len(got["chunks"]),len(got["labels"]),got["rigs"],[a["name"] for a in got["agents"]]),(["v","w"],1,1,[],["Digger"]))
        self.assertEqual(len(self.get("/api/map/base")["rigs"]),1)
        self.assertEqual(len(self.get("/api/map/find?q=furnaces")["labels"]),1)
        self.post("/api/map/unlabel",id=n)
        self.post("/api/map/unlabel",400,id=n)
        self.post("/api/map/chunk",world="w",dim="d",cx=-3,cz=4,add=False)
        self.assertEqual(self.o.chunks(),[])

    def test_the_scanner_is_optional(self):
        chunk="/api/map/chunk?world=w&dim=d&cx=1&cz=-2"
        with mock.patch.dict(sys.modules,scan=None):
            self.get(chunk,503)
            self.get("/texture/mod/block/a.png",503)
        fake=types.SimpleNamespace(chunk_payload=lambda office,world,dim,cx,cz: dict(cx=cx,cz=cz) if cx==1 else None,texture=lambda namespace,path: b"PNG" if path=="block/a" else None)
        with mock.patch.dict(sys.modules,scan=fake):
            status,body,head=self.ask("GET",chunk)
            self.assertEqual((status,json.loads(body)),(200,dict(cx=1,cz=-2)))
            self.assertEqual(self.ask("GET",chunk,If_None_Match=head["ETag"])[0],304)
            self.get("/api/map/chunk?world=w&dim=d&cx=2&cz=0",404)
            status,body,head=self.ask("GET","/texture/mod/block/a.png")
            self.assertEqual((status,body,head["Content-Type"]),(200,b"PNG","image/png"))
            self.assertIn("max-age",head["Cache-Control"])
            for path in ("/texture/mod/block/b.png","/texture/mod/../../secret.png","/texture/mod/..%2fa.png"): self.get(path,404)
