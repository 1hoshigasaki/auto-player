"""What killed the bots, or would have. Every death teaches something once.

    python deaths.py read PATH/deaths.jsonl          take in what the game wrote (safe to repeat)
    python deaths.py cases | open | lessons          all cases, those without a lesson, what we learned
    python deaths.py learn 3 "Lead" "Wall in before dusk, the zombies came at night"

In a pack where the bots cannot die (packs/<id>.json, "undying") the game still writes down each last blow, so careless play shows up like a real death.
Deaths of one bot that follow each other within ten minutes are ONE case, since they nearly always have one reason, such as walking back into the same lava.
A case that looks like an older one with a lesson counts as a repeat: the lesson was not good enough.

The rows sit in the database of the office, so the website and all agents see the same."""
from pathlib import Path
import json,sys,time
import office as office_

GAP=600   # Seconds between two deaths of one case.
NEAR=48   # Blocks. A new case so close to an old one with the same cause is the same trap.
SCHEMA="""
CREATE TABLE IF NOT EXISTS death_case(id INTEGER PRIMARY KEY AUTOINCREMENT,world TEXT NOT NULL,who TEXT NOT NULL,dim TEXT NOT NULL,cause TEXT NOT NULL,by_what TEXT NOT NULL DEFAULT '',
  x INT,y INT,z INT,deaths INT NOT NULL,first REAL NOT NULL,last REAL NOT NULL,lesson TEXT,by TEXT,t REAL,again_of INT);
CREATE TABLE IF NOT EXISTS death(world TEXT,who TEXT,t REAL,cause TEXT,x INT,y INT,z INT,facts TEXT NOT NULL,case_id INT NOT NULL,PRIMARY KEY(world,who,t));
"""
GROUPS=dict(heat=("lava","inFire","onFire","hotFloor"),mobs=("mob","player","arrow","thrown","explosion","explosion.player","indirectMagic"),
    fall=("fall","fallingBlock","anvil","inWall","outOfWorld"),hunger=("starve",),water=("drown",),chemistry=("poison","magic","wither","heat","frost","radiation","pollution","generic"))

def group(cause): return next((g for g,names in GROUPS.items() if cause in names),cause or "unknown")

class Deaths:
    def __init__(self,office):
        self.office=office
        with office.db() as db: db.executescript(SCHEMA)

    def add(self,row):
        """One death as the game wrote it. Gives the number of its case, or None when it was here already."""
        world,who,t,cause=str(row.get("world","")),str(row["who"]),float(row["t"]),str(row.get("cause","")); x,y,z=row["pos"]; dim=str(row.get("dim",0)); kind=group(cause); o=self.office
        if o.one("SELECT 1 AS x FROM death WHERE world=? AND who=? AND t=?",world,who,t): return None
        case=o.one("SELECT * FROM death_case WHERE world=? AND who=? AND first-?<=? AND ?-last<=? ORDER BY last DESC",world,who,GAP,t,t,GAP)
        with o.db() as db:
            if case:
                n=case["id"]; db.execute("UPDATE death_case SET deaths=deaths+1,first=min(first,?),last=max(last,?) WHERE id=?",(t,t,n))
            else:
                old=[c for c in self.cases(world) if c["lesson"] and c["cause"]==kind and c["dim"]==dim and (abs(c["x"]-x)<=NEAR and abs(c["z"]-z)<=NEAR or c["by_what"] and c["by_what"]==row.get("by"))]
                n=db.execute("INSERT INTO death_case(world,who,dim,cause,by_what,x,y,z,deaths,first,last,again_of) VALUES(?,?,?,?,?,?,?,?,1,?,?,?)",(world,who,dim,kind,str(row.get("by") or ""),x,y,z,t,t,old[-1]["id"] if old else None)).lastrowid
            db.execute("INSERT INTO death VALUES(?,?,?,?,?,?,?,?,?)",(world,who,t,cause,x,y,z,json.dumps(row,ensure_ascii=False),n))
        return n

    def read(self,path,tell=None):
        """Take in the file of the game. A half written last line waits for the next time. tell is an agent that says new cases in the general chat."""
        new=[]
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try: row=json.loads(line)
            except ValueError: continue
            n=self.add(row)
            if n and n not in new: new.append(n)
        if tell:
            for n in new: self.office.say(tell,office_.GENERAL,self.sentence(self.case(n)))
        return new

    def case(self,n):
        c=self.office.one("SELECT * FROM death_case WHERE id=?",n); office_.check(c,f"There is no case {n}"); return c
    def cases(self,world=None): return self.office.rows("SELECT * FROM death_case WHERE ?1 IS NULL OR world=?1 ORDER BY id",world)
    def open(self,world=None): return [c for c in self.cases(world) if not c["lesson"]]
    def deaths(self,n): return [json.loads(r["facts"]) for r in self.office.rows("SELECT facts FROM death WHERE case_id=? ORDER BY t",n)]

    def learn(self,n,by,lesson):
        """How it will not happen again. A sentence somebody can act on."""
        self.case(n); office_.check(15<=len(lesson.strip())<=500,"Write in 15 to 500 letters what we do differently from now on")
        with self.office.db() as db: db.execute("UPDATE death_case SET lesson=?,by=?,t=? WHERE id=?",(lesson.strip(),by,self.office.clock(),n))

    def lessons(self,world=None,at=None,limit=12):
        """What to keep in mind, for a brief to a worker. With a place (dim, x, z) the lessons from nearby come first, then the ones that cost most."""
        rows=[c for c in self.cases(world) if c["lesson"]]
        def rank(c): return (not (at and c["dim"]==str(at[0]) and abs(c["x"]-at[1])<=2*NEAR and abs(c["z"]-at[2])<=2*NEAR),-c["deaths"],-c["last"])
        out=[]
        for c in sorted(rows,key=rank):
            if c["lesson"] not in out: out.append(c["lesson"])
        return out[:limit]

    def sentence(self,c):
        times="once" if c["deaths"]==1 else f"{c['deaths']} times in a row"; what=f" by {c['by_what']}" if c["by_what"] else ""
        again=f" Case {c['again_of']} had the same trouble, so its lesson did not help." if c["again_of"] else ""
        return f"Case {c['id']}: {c['who']} would have died {times} ({c['cause']}{what}) at {c['x']} {c['y']} {c['z']} in dimension {c['dim']}.{again}"+(f" Lesson: {c['lesson']}" if c["lesson"] else " No lesson yet.")

def main(args):
    sys.stdout.reconfigure(encoding="utf-8",errors="replace"); d=Deaths(office_.Office())
    if args[:1]==["read"] and len(args)==2: print(f"{len(d.read(args[1]))} cases are new or grew")
    elif args==["cases"]: print("\n".join(map(d.sentence,d.cases())) or "Nobody died")
    elif args==["open"]: print("\n".join(map(d.sentence,d.open())) or "Every case has a lesson")
    elif args==["lessons"]: print("\n".join(d.lessons()) or "No lessons yet")
    elif args[:1]==["learn"] and len(args)==4: d.learn(int(args[1]),args[2],args[3]); print("Noted")
    else: sys.exit(__doc__)

if __name__=="__main__": main(sys.argv[1:])
