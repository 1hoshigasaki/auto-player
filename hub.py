"""The website of the office: a person reads everything the agents say to each other, joins in, hands out tasks and sees the base.

    python hub.py [--port 8790] [--db PATH]

It only answers this computer. A browser also runs pages of strangers, so every request must name this address as its host,
and everything that writes must come from this page. Whoever posts here is the person, whatever the request claims.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
import argparse
import hashlib
import json
import os
import re
import socket
import sqlite3
import sys
import threading
import traceback
import zlib

from office import FILE, GENERAL, Office, PERSON, Refused, check, home

WEB=Path(__file__).parent/"hubweb"
PLACES={"":"Community Pack","gtnh":"GT New Horizons"}  # One tab for each run. The first one is what an address without a name shows.
BODY=64*1024
TYPES={".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".js":"text/javascript; charset=utf-8",".svg":"image/svg+xml",".png":"image/png"}
POLICY="default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
CLOSED=300  # How many closed threads the page gets. Each task leaves one behind, so the list never stops growing.


class Missing(Exception): pass
class Unready(Exception): pass


def whole(value,name,least=-2**31,most=2**53):
    """Numbers come from a query or from JSON, where true, 1.5 and "7" are possible as well."""
    try: number=int(value) if isinstance(value,str) else value
    except ValueError: number=None
    check(type(number) is int and least<=number<=most,f"{name} must be a whole number")
    return number

def words(value,name,empty=False):
    check(isinstance(value,str) and (empty or value.strip()),f"{name} must be text")
    return value

def place(value,name):
    check(isinstance(value,list) and len(value)==3,f"{name} must be x, y and z")
    return tuple(whole(v,name) for v in value)

def scanner():
    """The part that reads the world files. The rest of the site works without it."""
    try: import scan
    except ImportError: raise Unready("The world scanner is not installed yet")
    return scan


class Pulse:
    """What changed since the last look, without reading the tables again when nobody wrote anything."""
    def __init__(self,office): self.db,self.version,self.last=office.connect(),None,None
    def look(self):
        version=self.db.execute("PRAGMA data_version").fetchone()[0]
        if version!=self.version: self.version,self.last=version,self.read()
        return self.last
    def read(self):
        get=lambda sql: [tuple(r) for r in self.db.execute(sql)]
        mark=lambda *parts: format(zlib.crc32(repr(parts).encode()),"08x")
        return dict(newest=get("SELECT coalesce(max(id),0) FROM message")[0][0],
            state=mark(get("SELECT name,kind,boss,role,can,doing,world,dim FROM agent ORDER BY name"),get("SELECT name,topic FROM room ORDER BY name"),
                get("SELECT count(*),max(t),sum(open) FROM thread"),get("SELECT count(*),max(t),sum(thread) FROM task"),get("SELECT state,count(*) FROM task GROUP BY state")),
            map=mark(get("SELECT count(*),max(t),sum(cx*31+cz) FROM chunk"),get("SELECT count(*),max(t),max(gone),count(gone) FROM label"),get("SELECT count(*),max(t),max(gone),count(gone) FROM rig")),
            seen=dict(get("SELECT name,seen FROM agent")))
    def close(self): self.db.close()


# What the page may ask. Each takes the office and the query.

def state(office,q):
    pulse=Pulse(office)
    try: now=pulse.look()  # Before the rows: a change in between then shows up as one more change, not as none.
    finally: pulse.close()
    threads=office.threads()
    opened=[h for h in threads if h["open"]]
    return dict(agents=office.agents(),rooms=office.rooms(),threads=opened+[h for h in threads if not h["open"]][:CLOSED],tasks=office.tasks(),
                newest=now["newest"],version=now["state"],map=now["map"],now=office.clock(),person=PERSON)

def messages(office,q):
    number=lambda name,other: whole(q[name],name,0) if q.get(name) else other
    return office.messages(q.get("room") or None,number("root",None),number("after",0),number("before",None),number("limit",100))

def base(office,q):
    world=q.get("world") or None
    worlds=office.rows("SELECT DISTINCT world FROM (SELECT world FROM chunk UNION SELECT world FROM label WHERE gone IS NULL UNION SELECT world FROM rig WHERE gone IS NULL UNION SELECT world FROM agent) WHERE world<>'' ORDER BY world")
    agents=[a for a in office.agents() if a["x"] is not None and a["z"] is not None and (not world or a["world"]==world)]
    return dict(worlds=[w["world"] for w in worlds],chunks=office.chunks(world),labels=office.labels(world),rigs=office.rigs(world),agents=agents)

def chunk(office,q):
    payload=scanner().chunk_payload(office,words(q.get("world"),"world"),words(q.get("dim"),"dim"),whole(q.get("cx"),"cx"),whole(q.get("cz"),"cz"))
    if payload is None: raise Missing("This chunk is not there")
    return payload

GETS={"/api/state":state,"/api/messages":messages,"/api/messages/search":lambda office,q: office.look_up(q["q"].strip()) if q.get("q","").strip() else [],
      "/api/map/base":base,"/api/map/find":lambda office,q: office.find(q["q"].strip()) if q.get("q","").strip() else dict(labels=[],rigs=[]),"/api/map/chunk":chunk}


# What the page may do. Each takes the office and the JSON body.

def say(office,b):
    root=None if b.get("root") is None else whole(b["root"],"root",1)
    return dict(id=office.say(PERSON,words(b.get("room"),"room"),words(b.get("text"),"text",True),root))

def thread(office,b):
    check(isinstance(b.get("open"),bool),"open must be true or false")
    office.set_thread(whole(b.get("root"),"root",1),PERSON,b["open"])

def task(office,b):
    kind,args,agent=words(b.get("kind"),"kind").strip(),b.get("args") or {},b.get("agent") or None
    check(isinstance(args,dict),"args must be an object")
    if agent is not None:
        words(agent,"agent")
        check(any(a["name"]==agent for a in office.agents()),f"Nobody here is called {agent}")
    # The office lets such a task wait for somebody new. A person at a form would only wonder why nothing happens.
    else: check(any(kind in a["can"] for a in office.agents()),f"Nobody here can do {kind} tasks yet")
    return dict(id=office.assign(PERSON,words(b.get("title"),"title",True),kind,args,agent,whole(b.get("priority",0),"priority")))

def drop(office,b):
    check(office.finish(PERSON,whole(b.get("id"),"id",1),f"Called off by {PERSON}",state="dropped"),"This task is already over")

def label(office,b):
    return dict(id=office.label(words(b.get("world"),"world"),words(b.get("dim"),"dim"),words(b.get("text"),"text"),words(b.get("kind","area"),"kind"),
        place(b.get("at"),"at"),place(b["to"],"to") if b.get("to") else None,words(b.get("note",""),"note",True),PERSON))

def part(office,b):
    check(isinstance(b.get("add"),bool),"add must be true or false")
    where=words(b.get("world"),"world"),words(b.get("dim"),"dim"),whole(b.get("cx"),"cx"),whole(b.get("cz"),"cz")
    if b["add"]: office.add_chunk(*where,PERSON,words(b.get("note",""),"note",True))
    else: office.drop_chunk(*where)

def unread(office,b):
    """How much is new after the marks that the browser keeps. Answers count for their thread, so that a busy task does not light up the whole channel."""
    floor,rooms,threads=whole(b.get("base",0),"base",0),b.get("rooms",{}),b.get("threads",{})
    check(all(isinstance(m,dict) and all(type(v) is int for v in m.values()) for m in (rooms,threads)),"Marks must be numbers")
    out=dict(rooms={},threads={})
    for m in office.rows("SELECT id,room,root,instr(text,?) AS ping FROM message WHERE id>? AND author<>?","@"+PERSON,floor,PERSON):
        answer=m["root"] is not None
        if m["id"]<=(threads.get(str(m["root"]),0) if answer else rooms.get(m["room"],0)): continue
        if answer: out["threads"][m["root"]]=out["threads"].get(m["root"],0)+1
        count=out["rooms"].setdefault(m["room"],dict(new=0,pings=0))
        count["new"]+=not answer
        count["pings"]+=bool(m["ping"])
    return out

POSTS={"/api/say":say,"/api/dm":lambda office,b: dict(room=office.dm(PERSON,words(b.get("with"),"with"))),"/api/thread":thread,"/api/task":task,"/api/task/drop":drop,
       "/api/channel":lambda office,b: dict(room=office.channel(words(b.get("name"),"name"),words(b.get("topic",""),"topic",True))),"/api/unread":unread,
       "/api/map/label":label,"/api/map/unlabel":lambda office,b: office.unlabel(whole(b.get("id"),"id",1)),"/api/map/chunk":part}


class Page(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    timeout=60  # A browser that went away must not keep its thread.
    wbufsize=-1  # Head and body in one packet. Otherwise Windows waits 40 ms between them.

    def log_message(self,*args): pass
    def version_string(self): return "hub"

    def send(self,code,body,kind="application/json",cache="no-store",**more):
        if not isinstance(body,bytes): body=json.dumps(body).encode()
        self.send_response(code)
        self.guard()
        for key,value in {"Content-Type":kind,"Content-Length":len(body),"Cache-Control":cache,**{k.replace("_","-"):v for k,v in more.items()}}.items(): self.send_header(key,str(value))
        if self.close_connection: self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(body)

    def guard(self):
        for key,value in (("Content-Security-Policy",POLICY),("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),("Cross-Origin-Resource-Policy","same-origin")): self.send_header(key,value)

    def known_host(self): return self.headers.get("Host","").lower() in self.server.hosts

    def answer(self,work):
        """Runs the work and turns what can go wrong into words for the page."""
        try: return work()
        except (ConnectionError,TimeoutError): self.close_connection=True
        except (Refused,OverflowError) as e: self.send(400,dict(error=str(e)))
        except Missing as e: self.send(404,dict(error=str(e)))
        except Unready as e: self.send(503,dict(error=str(e)))
        except sqlite3.OperationalError as e: self.send(503,dict(error=f"The database is busy: {e}"))
        except Exception:
            traceback.print_exc()
            self.send(500,dict(error="Something went wrong. The window of hub.py says what."))

    def do_GET(self):
        self.close_connection|=not self.known_host()
        if not self.known_host(): return self.send(403,dict(error="This site only answers at its own address"))
        self.answer(self.get)

    def office(self,q):
        """Which run the page shows. A name that is unknown must never end up in another run."""
        if q.get("office","") not in self.server.offices: raise Missing("There is no such office")
        return self.server.offices[q.get("office","")]

    def get(self):
        url=urlsplit(self.path)
        path,q=unquote(url.path),{k:v[0] for k,v in parse_qs(url.query).items()}
        if path=="/api/events": return self.events(self.office(q))
        if path=="/api/offices": return self.send(200,[dict(id=k,name=PLACES.get(k,k)) for k in self.server.offices])
        if path in GETS:
            body=json.dumps(GETS[path](self.office(q),q)).encode()
            if path!="/api/map/chunk": return self.send(200,body)
            tag=f'"{hashlib.sha1(body).hexdigest()}"'
            if self.headers.get("If-None-Match")==tag: return self.send(304,b"",cache="no-cache",ETag=tag)
            return self.send(200,body,cache="no-cache",ETag=tag)
        if path.startswith("/texture/"): return self.texture(path)
        # One flat folder, and a name that cannot leave it.
        name="index.html" if path=="/" else path[1:]
        file=WEB/name
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.[a-z]+",name) or file.suffix not in TYPES or not file.is_file(): raise Missing("There is no such page")
        self.send(200,file.read_bytes(),TYPES[file.suffix],"no-cache")

    def texture(self,path):
        parts=re.fullmatch(r"/texture/([a-z0-9_.-]+)/([a-z0-9_./-]+)\.png",path)
        if not parts or ".." in path: raise Missing("There is no such picture")
        picture=scanner().texture(*parts.groups())
        if picture is None: raise Missing("There is no such picture")
        self.send(200,bytes(picture),"image/png","private, max-age=86400")

    def events(self,office):
        """One line for each change. The page then asks for what it shows."""
        self.close_connection=True
        self.send_response(200)
        self.guard()
        for key,value in (("Content-Type","text/event-stream"),("Cache-Control","no-store"),("Connection","close")): self.send_header(key,value)
        self.end_headers()
        pulse,last,quiet=Pulse(office),None,0
        try:
            while not self.server.over.is_set():
                try: now=pulse.look()
                except sqlite3.OperationalError: now=last  # Somebody is writing. The next second will do.
                if now!=last: self.wfile.write(f"data: {json.dumps(now)}\n\n".encode())
                elif quiet>=15: self.wfile.write(b": still here\n\n")
                quiet=quiet+1 if now==last and quiet<15 else 0
                last=now
                self.wfile.flush()
                self.server.over.wait(self.server.pause)
        except OSError: pass  # The page was closed.
        finally: pulse.close()

    def refuse(self,code,why):
        """Turns a request away before its body was read. This connection cannot be used again."""
        self.close_connection=True
        self.send(code,dict(error=why))
        self.wfile.flush()
        # Closing with a body still on its way would cut the answer off as well, so a little of it is read and forgotten.
        try:
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(.5)
            for _ in range(32):
                if not self.connection.recv(BODY): break
        except OSError: pass

    def do_POST(self):
        if not self.known_host(): return self.refuse(403,"This site only answers at its own address")
        origin=self.headers.get("Origin")
        if origin is not None and origin.lower() not in {f"http://{h}" for h in self.server.hosts}: return self.refuse(403,"Another website may not write here")
        if self.headers.get_content_type()!="application/json": return self.refuse(415,"Send JSON")
        length=self.headers.get("Content-Length","")
        if not re.fullmatch("[0-9]{1,9}",length): return self.refuse(411,"Say how long the body is")
        if int(length)>BODY: return self.refuse(413,"That is too long")
        self.answer(lambda: self.post(self.rfile.read(int(length))))

    def post(self,raw):
        try: body=json.loads(raw)
        except (ValueError,RecursionError): raise Refused("That is not JSON")
        check(isinstance(body,dict),"Send a JSON object")
        url=urlsplit(self.path); work=POSTS.get(url.path)
        if not work: raise Missing("There is nothing to do at this address")
        self.send(200,work(self.office({k:v[0] for k,v in parse_qs(url.query).items()}),body) or dict(ok=True))


class Hub(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=os.name!="nt"  # On Windows this would let two programs share the port.
    def __init__(self,office,port=8790,pause=1,more=None):
        self.offices={"":office,**(more or {})}
        self.office,self.pause,self.over=office,pause,threading.Event()
        super().__init__(("127.0.0.1",port),Page)
        self.port=self.server_address[1]
        self.hosts={f"127.0.0.1:{self.port}",f"localhost:{self.port}"}
    def handle_error(self,request,address):
        if not isinstance(sys.exc_info()[1],OSError): super().handle_error(request,address)
    def shutdown(self):
        self.over.set()
        super().shutdown()


def main():
    ask=argparse.ArgumentParser(description="The website of the office")
    ask.add_argument("--port",type=int,default=8790)
    ask.add_argument("--db",default=FILE)
    given=ask.parse_args()
    alone=os.getenv("AUTO_PLAYER_OFFICE") or Path(given.db)!=FILE  # Somebody asked for one file, so only that one is shown.
    hub=Hub(Office(given.db),given.port,more={} if alone else {k: Office(home(k)) for k in PLACES if k})
    print(f"The office is open at http://127.0.0.1:{hub.port}/#chat/{GENERAL}",flush=True)
    try: hub.serve_forever()
    except KeyboardInterrupt: hub.over.set()
    finally: hub.server_close()


if __name__=="__main__": main()
