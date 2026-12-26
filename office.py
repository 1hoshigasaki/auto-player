"""The shared memory of all Auto Players: who works here, what they said to each other, who does what, and the map of the base.

    python office.py agents | rooms | read general | tasks | rigs | find distillery
    python office.py as Lead say general "Morning" | dm Worker-1 "Bring tin" | answer 12 "Done" | thread general "Who has steel?" | close 12
    python office.py as Lead assign Worker-1 mine "Mine 64 coal" '{"item":"coal","count":64}'
    python office.py as Worker-1 inbox | mine | show 12 | take 3 | finish 3 "64 coal" | fail 3 "No coal left"
    python office.py as Worker-1 back 3 "No iron left" '{"made":20,"lacks":{"Iron Ingot":300}}'    somebody else goes on with it, and what is missing gets ordered
    python office.py as Lead age gtnh lv              a model that leads must then read all articles about LV before it can assign
    python office.py join Digger Lead mine,craft      a new agent, its boss and what it can do

The inbox gives each new message once, and questions to you until you answer them. Mine lists your open tasks. Show gives a whole thread, and answer writes into it: 12 is the
number of its first message. A task has a thread of its own, which closes when the task ends.

A model uses these commands and the bots call the same functions. Another database can be named in AUTO_PLAYER_OFFICE.

This is the part the agents use. The website (hub.py) only shows the same rows to a person and lets them join in.
Nothing in here knows Minecraft versions, mods or tiers. Blocks and items are plain names, so another pack needs no change.

Every message is kept. The database itself refuses to change or delete one, and there is no hidden kind of message:
a direct message is a room with two members that the website shows like any other.
"""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import sqlite3
import sys
import time

def home(pack=""):
    """Every pack that is played has an office of its own, so a new world starts with empty rooms and the old ones stay as they were."""
    return Path(os.getenv("AUTO_PLAYER_OFFICE") or Path(__file__).parent/"runtime"/(f"office-{pack}.db" if pack else "office.db"))

FILE=home()
PERSON="You"  # Whoever sits at the website. Above every agent.
GENERAL="general"
STATES=("open","taken","done","failed","dropped")
LONGEST=4000  # Letters in one message.
RIGS=("miner","fluid rig","pump")
SCHEMA="""
CREATE TABLE IF NOT EXISTS agent(name TEXT PRIMARY KEY,kind TEXT NOT NULL,boss TEXT REFERENCES agent(name),role TEXT NOT NULL DEFAULT '',
  can TEXT NOT NULL DEFAULT '[]',doing TEXT NOT NULL DEFAULT '',world TEXT NOT NULL DEFAULT '',dim TEXT NOT NULL DEFAULT '',x INT,y INT,z INT,health REAL,seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS room(name TEXT PRIMARY KEY,kind TEXT NOT NULL CHECK(kind IN('channel','dm')),topic TEXT NOT NULL DEFAULT '',a TEXT,b TEXT,t REAL NOT NULL);
CREATE TABLE IF NOT EXISTS message(id INTEGER PRIMARY KEY AUTOINCREMENT,room TEXT NOT NULL REFERENCES room(name),root INT REFERENCES message(id),
  author TEXT NOT NULL REFERENCES agent(name),text TEXT NOT NULL,task INT,t REAL NOT NULL);
CREATE INDEX IF NOT EXISTS by_room ON message(room,id);
CREATE INDEX IF NOT EXISTS by_root ON message(root,id);
CREATE TABLE IF NOT EXISTS thread(root INTEGER PRIMARY KEY REFERENCES message(id),title TEXT NOT NULL,open INT NOT NULL DEFAULT 1,by TEXT,t REAL NOT NULL);
CREATE TABLE IF NOT EXISTS task(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,kind TEXT NOT NULL,args TEXT NOT NULL DEFAULT '{}',boss TEXT NOT NULL,
  agent TEXT,state TEXT NOT NULL DEFAULT 'open',result TEXT NOT NULL DEFAULT '',thread INT,priority INT NOT NULL DEFAULT 0,born REAL NOT NULL,t REAL NOT NULL);
CREATE TABLE IF NOT EXISTS age(id INTEGER PRIMARY KEY AUTOINCREMENT,pack TEXT NOT NULL,age TEXT NOT NULL,by TEXT NOT NULL,t REAL NOT NULL);
CREATE TABLE IF NOT EXISTS read_up_to(agent TEXT PRIMARY KEY,id INT NOT NULL);
CREATE TABLE IF NOT EXISTS chunk(world TEXT,dim TEXT,cx INT,cz INT,by TEXT,note TEXT NOT NULL DEFAULT '',t REAL,PRIMARY KEY(world,dim,cx,cz));
CREATE TABLE IF NOT EXISTS label(id INTEGER PRIMARY KEY AUTOINCREMENT,world TEXT,dim TEXT,text TEXT,kind TEXT,x INT,y INT,z INT,x2 INT,y2 INT,z2 INT,
  note TEXT NOT NULL DEFAULT '',by TEXT,t REAL,gone REAL,gone_by TEXT);
CREATE TABLE IF NOT EXISTS rig(world TEXT,dim TEXT,x INT,y INT,z INT,kind TEXT,block TEXT,target TEXT NOT NULL DEFAULT '',state TEXT NOT NULL DEFAULT '',
  rate TEXT NOT NULL DEFAULT '',remaining TEXT NOT NULL DEFAULT '',note TEXT NOT NULL DEFAULT '',by TEXT,t REAL,gone REAL,PRIMARY KEY(world,dim,x,y,z));
CREATE TRIGGER IF NOT EXISTS message_is_final BEFORE UPDATE ON message BEGIN SELECT RAISE(ABORT,'Messages cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS message_stays BEFORE DELETE ON message BEGIN SELECT RAISE(ABORT,'Messages cannot be deleted'); END;
"""


class Refused(ValueError): pass


def to_read(pack,age,name):
    """What this agent still has to read about an age. Every pack says in its profile what that is."""
    from library import Library
    lib=Library(pack,by=name)
    # With a map of the wiki the reading is shared: a card of any reader counts for all.
    return [d["title"] for d in lib.due(age,True)] if lib.map else lib.unread(age)


def check(ok,why):
    if not ok: raise Refused(why)


class Office:
    def __init__(self,path=FILE,clock=time.time):
        self.path,self.clock=path,clock
        self.unread=to_read
        if path!=":memory:": Path(path).parent.mkdir(exist_ok=True)
        self.kept=self.connect() if path==":memory:" else None
        with self.db() as db:
            if path!=":memory:": db.execute("PRAGMA journal_mode=WAL")  # Several programs write here and the website reads all the time.
            db.executescript(SCHEMA)
            now=self.clock()
            db.execute("INSERT OR IGNORE INTO agent(name,kind,role,seen) VALUES(?,'person','owner',?)",(PERSON,now))
            db.execute("INSERT OR IGNORE INTO room(name,kind,topic,t) VALUES(?,'channel','Everyone',?)",(GENERAL,now))

    def connect(self):
        db=sqlite3.connect(self.path,timeout=5,check_same_thread=False)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def db(self):
        db=self.kept or self.connect()
        try:
            with db: yield db
        finally:
            if not self.kept: db.close()

    def rows(self,sql,*values):
        with self.db() as db: return [dict(r) for r in db.execute(sql,values)]
    def one(self,sql,*values): return next(iter(self.rows(sql,*values)),None)

    # Who works here

    def join(self,name,boss=PERSON,role="worker",can=(),kind="bot"):
        """Can is what kinds of tasks this agent is able to do. Any number of levels works, because each one only names its boss."""
        check(name and len(name)<=40 and name==name.strip() and not set(name)&set("@,\n"),"Give the agent a short plain name")
        check(name!=PERSON,"That name belongs to the person at the website")
        above,seen=boss,{name}
        while above is not None:
            check(above not in seen,"An agent cannot be its own boss")
            seen.add(above)
            row=self.one("SELECT boss FROM agent WHERE name=?",above)
            check(row,f"Nobody here is called {above}")
            above=row["boss"]
        with self.db() as db:
            db.execute("INSERT INTO agent(name,kind,boss,role,can,seen) VALUES(?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET kind=excluded.kind,boss=excluded.boss,role=excluded.role,can=excluded.can,seen=excluded.seen",
                       (name,kind,boss,role,json.dumps(sorted(can)),self.clock()))

    def beat(self,name,**now):
        """A sign of life. Takes doing, world, dim, x, y, z and health."""
        check(set(now)<={"doing","world","dim","x","y","z","health"},"Unknown detail")
        with self.db() as db:
            db.execute(f"UPDATE agent SET seen=?{''.join(f',{k}=?' for k in now)} WHERE name=?",(self.clock(),*now.values(),name))

    def agents(self):
        rows=self.rows("SELECT * FROM agent ORDER BY name")
        boss={r["name"]:r["boss"] for r in rows}
        for r in rows:
            r["can"],r["level"],at=json.loads(r["can"]),0,r["boss"]
            while at: r["level"],at=r["level"]+1,boss.get(at)
        return sorted(rows,key=lambda r: (r["level"],r["name"]))

    def over(self,boss,agent):
        """Whether this one is anywhere above the other."""
        up={r["name"]:r["boss"] for r in self.rows("SELECT name,boss FROM agent")}
        at=up.get(agent)
        while at and at!=boss: at=up.get(at)
        return at==boss

    # Talking

    def channel(self,name,topic=""):
        check(name.replace("-","").replace("_","").isalnum() and name==name.lower() and len(name)<=30,"A channel name is short, in lower case and without spaces")
        with self.db() as db: db.execute("INSERT INTO room(name,kind,topic,t) VALUES(?,'channel',?,?) ON CONFLICT(name) DO UPDATE SET topic=excluded.topic",(name,topic,self.clock()))
        return name

    def dm(self,a,b):
        """The room of two agents. The person at the website sees it as well."""
        check(a!=b,"Nobody writes to themselves")
        for name in (a,b): check(self.one("SELECT 1 FROM agent WHERE name=?",name),f"Nobody here is called {name}")
        a,b=sorted((a,b))
        name=f"@{a},{b}"
        with self.db() as db: db.execute("INSERT OR IGNORE INTO room(name,kind,a,b,t) VALUES(?,'dm',?,?,?)",(name,a,b,self.clock()))
        return name

    def rooms(self):
        return self.rows("""SELECT r.*,(SELECT max(id) FROM message m WHERE m.room=r.name) AS last,(SELECT max(t) FROM message m WHERE m.room=r.name) AS last_t,
            (SELECT count(*) FROM thread h JOIN message m ON m.id=h.root WHERE m.room=r.name AND h.open) AS open_threads
            FROM room r ORDER BY r.kind,r.name<>? ,r.name""",GENERAL)

    def say(self,author,room,text,root=None,task=None):
        """Returns the number of the message. With a root it goes into the thread under that message."""
        text=str(text).strip()
        check(text and len(text)<=LONGEST,f"A message has 1 to {LONGEST} letters")
        with self.db() as db:
            place=db.execute("SELECT * FROM room WHERE name=?",(room,)).fetchone()
            check(place,f"There is no room {room}")
            who=db.execute("SELECT kind FROM agent WHERE name=?",(author,)).fetchone()
            check(who,f"Nobody here is called {author}")
            check(place["kind"]!="dm" or author in (place["a"],place["b"]) or who["kind"]=="person","This room belongs to two others")
            if root is not None:
                top=db.execute("SELECT room,root,text FROM message WHERE id=?",(root,)).fetchone()
                check(top and top["room"]==room and top["root"] is None,"There is no such message to answer")
                line=db.execute("SELECT open FROM thread WHERE root=?",(root,)).fetchone()
                check(not line or line["open"],"This thread is closed")
                if not line: db.execute("INSERT INTO thread(root,title,t) VALUES(?,?,?)",(root,top["text"].splitlines()[0][:80],self.clock()))
            return db.execute("INSERT INTO message(room,root,author,text,task,t) VALUES(?,?,?,?,?,?)",(room,root,author,text,task,self.clock())).lastrowid

    def open_thread(self,author,room,title,task=None):
        root=self.say(author,room,title,task=task)
        with self.db() as db: db.execute("INSERT INTO thread(root,title,t) VALUES(?,?,?)",(root,title.splitlines()[0][:80],self.clock()))
        return root

    def set_thread(self,root,by,open):
        with self.db() as db:
            done=db.execute("UPDATE thread SET open=?,by=?,t=? WHERE root=?",(int(open),by,self.clock(),root)).rowcount
        check(done,"There is no such thread")

    def threads(self,room=None,open=None):
        return self.rows("""SELECT h.*,m.room,m.author,(SELECT count(*) FROM message a WHERE a.root=h.root) AS answers,(SELECT max(t) FROM message a WHERE a.root=h.root OR a.id=h.root) AS last_t
            FROM thread h JOIN message m ON m.id=h.root WHERE (?1 IS NULL OR m.room=?1) AND (?2 IS NULL OR h.open=?2) ORDER BY h.open DESC,last_t DESC""",room,None if open is None else int(open))

    def messages(self,room=None,root=None,after=0,before=None,limit=100):
        """Oldest first. Without a root, only what stands in the room itself, with the state of the thread under each."""
        rows=self.rows("""SELECT m.*,h.title,h.open,(SELECT count(*) FROM message a WHERE a.root=m.id) AS answers FROM message m LEFT JOIN thread h ON h.root=m.id
            WHERE (?1 IS NULL OR m.room=?1) AND ((?2 IS NULL AND m.root IS NULL) OR m.root=?2 OR m.id=?2) AND m.id>?3 AND (?4 IS NULL OR m.id<?4) ORDER BY m.id DESC LIMIT ?5""",
            room,root,after,before,max(1,min(500,limit)))
        return rows[::-1]

    def newest(self): return self.one("SELECT coalesce(max(id),0) AS id FROM message")["id"]
    def look_up(self,words,limit=50): return self.rows("SELECT * FROM message WHERE text LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT ?",like(words),limit)

    def inbox(self,name):
        """What is new for this agent since it last asked: its direct messages, what names it with an @, and answers in
        threads it wrote in or whose task it has. Each message comes once."""
        now=self.newest()
        row=self.one("SELECT id FROM read_up_to WHERE agent=?",name)
        with self.db() as db: db.execute("INSERT OR REPLACE INTO read_up_to VALUES(?,?)",(name,now))
        return self.rows("""SELECT m.*,r.kind AS room_kind FROM message m JOIN room r ON r.name=m.room WHERE m.id>? AND m.id<=? AND m.author<>?
            AND (? IN (r.a,r.b) OR m.text LIKE ? ESCAPE '\\' OR EXISTS(SELECT 1 FROM message o WHERE (o.root=m.root OR o.id=m.root) AND o.author=? AND o.id<m.id)
            OR EXISTS(SELECT 1 FROM task k WHERE k.thread=m.root AND k.agent=?)) ORDER BY m.id""",row["id"] if row else 0,now,name,name,like("@"+name),name,name)

    def owed(self,name):
        """Questions in direct messages that this agent has not answered with anything yet. In a test a leader read one, forgot it, and the work was done without."""
        return self.rows("""SELECT m.* FROM message m JOIN room r ON r.name=m.room WHERE r.kind='dm' AND ? IN (r.a,r.b) AND m.author<>? AND m.text LIKE '%?%'
            AND NOT EXISTS(SELECT 1 FROM message a WHERE a.room=m.room AND a.author=? AND a.id>m.id) ORDER BY m.id""",name,name,name)

    # Tasks

    def assign(self,boss,title,kind,args=None,agent=None,priority=0,room=GENERAL):
        """Hand out a task. It gets a thread of its own, which closes together with it."""
        check(title.strip() and len(title)<=200,"Give the task a short title")
        check(self.one("SELECT 1 FROM agent WHERE name=?",boss),f"Nobody here is called {boss}")
        self.prepared(boss)
        if agent: self.may(boss,agent,kind)
        else: check(any(kind in a["can"] for a in self.agents()),f"Nobody here can do {kind} tasks yet")
        with self.db() as db:
            number=db.execute("INSERT INTO task(title,kind,args,boss,agent,priority,born,t) VALUES(?,?,?,?,?,?,?,?)",
                              (title.strip(),kind,json.dumps(args or {}),boss,agent,priority,self.clock(),self.clock())).lastrowid
        root=self.open_thread(boss,room,f"{'@'+agent+' ' if agent else ''}{title.strip()}",number)
        with self.db() as db: db.execute("UPDATE task SET thread=? WHERE id=?",(root,number))
        return number

    def begin_age(self,by,pack,age):
        """The team goes on to another age. Everybody can see who said so."""
        from library import profile
        ages=profile(pack).get("reading",{})
        check(age in ages,"This pack has something to read for "+", ".join(ages))
        with self.db() as db: db.execute("INSERT INTO age(pack,age,by,t) VALUES(?,?,?,?)",(pack,age,by,self.clock()))
        self.say(by,GENERAL,f"We are in the {age} age of {pack} now. First I read about it.")
    def age(self): return self.one("SELECT pack,age,by,t FROM age ORDER BY id DESC LIMIT 1")

    def prepared(self,boss):
        """All articles about the age are read before a model that leads hands out work. A person need not, and the
        bots of today cannot read. Theirs is the checklist of the age."""
        if self.one("SELECT kind FROM agent WHERE name=?",boss)["kind"]!="model": return
        now=self.age()
        check(now,"First say where we are, for example: python office.py as NAME age gtnh lv")
        left=self.unread(now["pack"],now["age"],boss)
        from library import shelf
        write=f"card TITLE FACT FACT FACT --by {boss}, or for a page that is no must: " if shelf(now["pack"],"wiki") else ""
        check(not left,f"These have to be read first, and somebody writes down what they mean for us ({len(left)} left): {', '.join(left[:6])}. "
              f"python library.py --pack {now['pack']} read TITLE, then {write}learned {now['age']} TITLE NOTE --by {boss}")
        from deaths import Deaths
        cases=Deaths(self).open()
        check(not cases,f"First say how we prevent these deaths ({len(cases)} case{'s' if len(cases)!=1 else ''} open). Look with python deaths.py open, then "
              f"python deaths.py learn NUMBER {boss} LESSON")
        from rollback import Rollback
        loads=Rollback(self).open()
        check(not loads,f"Too many backups were loaded. First find out why. Look with python rollback.py cases, then python rollback.py learn {loads[0]['id'] if loads else 0} {boss} LESSON")

    def may(self,boss,agent,kind):
        check(self.over(boss,agent),f"{agent} does not work for {boss}")
        check(kind in json.loads(self.one("SELECT can FROM agent WHERE name=?",agent)["can"]),f"{agent} cannot do {kind} tasks yet")

    def take(self,agent,number):
        """False when someone else was quicker."""
        task=self.task(number)
        check(task["agent"] in (None,agent),"This task is meant for someone else")
        self.may(task["boss"],agent,task["kind"])
        with self.db() as db: return bool(db.execute("UPDATE task SET agent=?,state='taken',t=? WHERE id=? AND state='open'",(agent,self.clock(),number)).rowcount)

    def finish(self,agent,number,result="",state="done"):
        """The end of a task, also when it failed or was called off."""
        check(state in STATES[2:],"A task ends as "+", ".join(STATES[2:]))
        task=self.task(number)
        check(agent==task["agent"] or agent==task["boss"] or self.over(agent,task["boss"]),"This is not your task")
        with self.db() as db: done=db.execute("UPDATE task SET state=?,result=?,t=? WHERE id=? AND state IN('open','taken')",(state,result,self.clock(),number)).rowcount
        if done and task["thread"]:
            if self.one("SELECT open FROM thread WHERE root=?",task["thread"])["open"]:
                room=self.one("SELECT room FROM message WHERE id=?",task["thread"])["room"]
                self.say(agent,room,f"{state.capitalize()}. {result}".strip(),task["thread"],number)
                self.set_thread(task["thread"],agent,False)
        return bool(done)

    def hand_back(self,agent,number,why,made=0,lacks=None):
        """The task goes on without this agent: somebody else may take it. Made is what was done already, lacks is {good: count} that has to be there first.
        Whoever stands above may take a task away in the same way, for example from an agent that went silent. The thread stays open."""
        check(str(why).strip(),"Say why, the next one wants to know")
        check(type(made) in (int,float) and 0<=made<=10**9,"Made is a number")
        lacks={} if lacks is None else lacks
        check(isinstance(lacks,dict) and len(lacks)<=20 and all(isinstance(k,str) and 0<len(k)<=80 and type(n) is int and 0<n<=10**6 for k,n in lacks.items()),"Lacks is up to 20 names with whole numbers")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")  # Reading and writing in one go, or two at once would lose a note.
            row=db.execute("SELECT * FROM task WHERE id=?",(number,)).fetchone()
            check(row,f"There is no task {number}")
            check(row["agent"] and (agent==row["agent"] or agent==row["boss"] or self.over(agent,row["agent"])),"This is not your task")
            if row["state"] not in STATES[:2]: return False
            args=json.loads(row["args"])
            args["handed"]=[*args.get("handed",[]),dict(by=row["agent"],taken_by=agent,why=str(why).strip()[:500],made=made,lacks=lacks,t=self.clock())][-10:]
            db.execute("UPDATE task SET state='open',agent=NULL,args=?,t=? WHERE id=?",(json.dumps(args),self.clock(),number))
        self.note(agent,row,f"Handed back{'' if agent==row['agent'] else ' from '+row['agent']}. {why}"+(f" Done so far: {made}." if made else "")+(" Missing: "+", ".join(f"{n} {k}" for k,n in lacks.items())+"." if lacks else ""))
        return True

    def give(self,boss,number,agent):
        """Name the one who goes on with an open task."""
        task=self.task(number)
        check(boss==task["boss"] or self.over(boss,task["boss"]) or self.over(task["boss"],boss),"This is not your task")
        self.may(boss,agent,task["kind"])
        with self.db() as db: done=db.execute("UPDATE task SET agent=?,t=? WHERE id=? AND state='open' AND agent IS NULL",(agent,self.clock(),number)).rowcount
        if done: self.note(boss,task,f"@{agent} goes on with this.")
        return bool(done)

    def note(self,agent,task,text):
        """A line in the thread of a task, if that is still open."""
        if not task["thread"] or not self.one("SELECT open FROM thread WHERE root=?",task["thread"])["open"]: return
        self.say(agent,self.one("SELECT room FROM message WHERE id=?",task["thread"])["room"],text[:LONGEST],task["thread"],task["id"])

    def task(self,number):
        row=self.one("SELECT * FROM task WHERE id=?",number)
        check(row,f"There is no task {number}")
        return {**row,"args":json.loads(row["args"])}

    def tasks(self,state=None,agent=None,limit=200):
        rows=self.rows("SELECT * FROM task WHERE (?1 IS NULL OR state=?1) AND (?2 IS NULL OR agent=?2) ORDER BY state IN('open','taken') DESC,priority DESC,id DESC LIMIT ?3",state,agent,limit)
        return [{**r,"args":json.loads(r["args"])} for r in rows]

    # The map. Only chunks that somebody made part of the base are on it.

    def add_chunk(self,world,dim,cx,cz,by,note=""):
        with self.db() as db: db.execute("INSERT INTO chunk VALUES(?,?,?,?,?,?,?) ON CONFLICT(world,dim,cx,cz) DO UPDATE SET note=CASE excluded.note WHEN '' THEN note ELSE excluded.note END",(world,dim,cx,cz,by,note,self.clock()))
    def drop_chunk(self,world,dim,cx,cz):
        with self.db() as db: db.execute("DELETE FROM chunk WHERE world=? AND dim=? AND cx=? AND cz=?",(world,dim,cx,cz))
    def chunks(self,world=None): return self.rows("SELECT * FROM chunk WHERE ?1 IS NULL OR world=?1 ORDER BY world,dim,cx,cz",world)

    def label(self,world,dim,text,kind,at,to=None,note="",by=PERSON):
        """A name for a machine, a line or a whole area. The same text and kind at the same place only gets the new note."""
        check(text.strip() and len(text)<=80,"A label has 1 to 80 letters")
        lo,hi=[min(p) for p in zip(at,to or at)],[max(p) for p in zip(at,to or at)]
        old=self.one("SELECT id FROM label WHERE world=? AND dim=? AND text=? AND kind=? AND x=? AND y=? AND z=? AND gone IS NULL",world,dim,text.strip(),kind,*lo)
        with self.db() as db:
            if old:
                db.execute("UPDATE label SET x2=?,y2=?,z2=?,note=?,by=?,t=? WHERE id=?",(*hi,note,by,self.clock(),old["id"]))
                return old["id"]
            return db.execute("INSERT INTO label(world,dim,text,kind,x,y,z,x2,y2,z2,note,by,t) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(world,dim,text.strip(),kind,*lo,*hi,note,by,self.clock())).lastrowid
    def unlabel(self,number,by=PERSON):
        with self.db() as db: check(db.execute("UPDATE label SET gone=?,gone_by=? WHERE id=? AND gone IS NULL",(self.clock(),by,number)).rowcount,"There is no such label")
    def labels(self,world=None): return self.rows("SELECT * FROM label WHERE gone IS NULL AND (?1 IS NULL OR world=?1) ORDER BY kind,text",world)

    def rig(self,world,dim,at,kind,block,by,**now):
        """A miner, a fluid drilling rig or a pump, with what it brings and how it does. They may stand far from the base."""
        check(kind in RIGS,"A rig is one of "+", ".join(RIGS))
        check(set(now)<={"target","state","rate","remaining","note"},"Unknown detail")
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO rig(world,dim,x,y,z) VALUES(?,?,?,?,?)",(world,dim,*at))
            db.execute(f"UPDATE rig SET kind=?,block=?,by=?,t=?,gone=NULL{''.join(f',{k}=?' for k in now)} WHERE world=? AND dim=? AND x=? AND y=? AND z=?",(kind,block,by,self.clock(),*map(str,now.values()),world,dim,*at))
    def drop_rig(self,world,dim,at):
        with self.db() as db: db.execute("UPDATE rig SET gone=? WHERE world=? AND dim=? AND x=? AND y=? AND z=?",(self.clock(),world,dim,*at))
    def rigs(self,world=None): return self.rows("SELECT * FROM rig WHERE gone IS NULL AND (?1 IS NULL OR world=?1) ORDER BY kind,target",world)

    def find(self,words,limit=50):
        """Labels and rigs by any word in them."""
        w=like(words)
        return dict(labels=self.rows("SELECT * FROM label WHERE gone IS NULL AND (text LIKE ?1 ESCAPE '\\' OR kind LIKE ?1 ESCAPE '\\' OR note LIKE ?1 ESCAPE '\\') ORDER BY text LIMIT ?2",w,limit),
                    rigs=self.rows("SELECT * FROM rig WHERE gone IS NULL AND (kind LIKE ?1 ESCAPE '\\' OR block LIKE ?1 ESCAPE '\\' OR target LIKE ?1 ESCAPE '\\' OR note LIKE ?1 ESCAPE '\\') LIMIT ?2",w,limit))


def like(words): return "%"+words.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"


def act(office,name,args):
    """What one agent does from the command line. Nobody can speak as the person at the website this way."""
    check(name!=PERSON and office.one("SELECT 1 FROM agent WHERE name=?",name),"Join first, under a name of your own")
    office.beat(name)
    do,*a=args or [""]
    def room(root): return (office.one("SELECT room FROM message WHERE id=?",int(root)) or {}).get("room","")
    acts=dict(say=lambda r,text: office.say(name,r,text),dm=lambda other,text: office.say(name,office.dm(name,other),text),
        answer=lambda root,text: office.say(name,room(root),text,int(root)),thread=lambda r,title: office.open_thread(name,r,title),
        close=lambda root: office.set_thread(int(root),name,False),inbox=lambda: office.inbox(name),show=lambda root: office.messages(root=int(root)),
        mine=lambda: [t for s in STATES[:2] for t in office.tasks(s) if t["agent"] in (None,name) and office.over(t["boss"],name)],doing=lambda text: office.beat(name,doing=text),
        assign=lambda agent,kind,title,more="{}": office.assign(name,title,kind,json.loads(more),agent),
        age=lambda pack,age: office.begin_age(name,pack,age),
        take=lambda n: office.take(name,int(n)),finish=lambda n,text="": office.finish(name,int(n),text),fail=lambda n,text="": office.finish(name,int(n),text,"failed"),
        back=lambda n,why,more="{}": office.hand_back(name,int(n),why,**{k:v for k,v in json.loads(more).items() if k in ("made","lacks")}))
    check(do in acts,"Use one of "+", ".join(acts))
    try: got=acts[do](*a)
    except TypeError: raise Refused(f"Wrong number of words for {do}") from None
    if do=="inbox": return dict(new=[readable(r) for r in got],still_waiting_for_your_answer=[readable(r) for r in office.owed(name)])
    if do in ("mine","show"): return [readable(r) for r in got]
    if do in ("say","dm","answer","thread"): return f"Sent as message {got}"
    if do=="assign": return f"Task {got} is out, its thread is {office.task(got)['thread']}"
    if do in ("take","finish","fail","back"): return f"Task {a[0]} is now {office.task(int(a[0]))['state']}" if got else f"Nothing changed. Task {a[0]} was already {office.task(int(a[0]))['state']}"
    return "Done"


def readable(row):
    """Without empty fields and with a time that says something."""
    return {k:time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(v)) if k in ("t","born","seen") else v for k,v in row.items() if v not in (None,"",[],{})}


def main(args):
    office=Office()
    if args[:1]==["as"] and len(args)>1: return print(json.dumps(act(office,args[1],args[2:]),indent=1))
    if args[:1]==["join"] and len(args) in (3,4): return office.join(args[1],args[2],can=args[3].split(",") if len(args)==4 else (),kind="model")
    ask,rest=(args or ["agents"])[0],args[1:]
    if ask=="read" and rest:
        for m in office.messages(rest[0]): print(time.strftime("%H:%M",time.localtime(m["t"])),f"{m['author']}:",m["text"],f"({m['answers']} answers)" if m["answers"] else "")
        return
    if ask in ("help","-h","--help"): return print(__doc__)
    result=dict(agents=office.agents,rooms=office.rooms,tasks=office.tasks,rigs=office.rigs,find=lambda: office.find(" ".join(rest))).get(ask)
    if not result: sys.exit(__doc__)
    found=result()
    print(json.dumps([readable(r) for r in found] if isinstance(found,list) else {k:[readable(r) for r in v] for k,v in found.items()},indent=1))


if __name__=="__main__":
    try: main(sys.argv[1:])
    except ValueError as e: sys.exit(str(e))
