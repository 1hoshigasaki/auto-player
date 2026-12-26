"""When a backup of the world is worth loading, and what has to be done again after it.

    python rollback.py list FOLDER                          the backups, newest first, and whether the newest is too old
    python rollback.py advise FOLDER REPAIR AGO             REPAIR: minutes to mend the damage by hand. AGO: minutes since it happened
    python rollback.py loaded AS FOLDER/NAME.zip KIND WHY   write down that this backup was loaded, and put the lost work back on the board
    python rollback.py cases | learn NUMBER AS LESSON       all loads, and what we do differently

The office is not part of the world. So after a load it still says "done" for work that is gone, and loaded() is what sets that right.
Loading costs all the work of everybody since the backup. A lone machine or a death is never worth it.
Two loads in a day, or a second one of the same kind, have to be looked into before a model that leads may hand out more work."""
from pathlib import Path
import sys,time,zipfile
import office as office_

EVERY=2*3600     # Seconds between backups, and how many are kept (our setting). The server makes them.
KEEP=5
WORTH=1.5        # The repair has to take this many times longer than doing the lost work again: a load brings risks of its own.
LEAST=60         # Minutes. Smaller damage is always mended by hand.
KINDS=("explosion","fire","deleted","corrupt","stuck","other")
SCHEMA="""CREATE TABLE IF NOT EXISTS rollback(id INTEGER PRIMARY KEY AUTOINCREMENT,backup REAL NOT NULL,name TEXT NOT NULL,kind TEXT NOT NULL,why TEXT NOT NULL,
  by TEXT NOT NULL,lost REAL NOT NULL,t REAL NOT NULL,lesson TEXT);"""


def backups(folder):
    """Readable backups, newest first: (time, name). A broken file is no backup."""
    out=[]
    for f in Path(folder).rglob("*.zip"):
        try:
            with zipfile.ZipFile(f) as z: whole=any(n.endswith("level.dat") for n in z.namelist())
        except (OSError,zipfile.BadZipFile): whole=False
        if whole: out.append((f.stat().st_mtime,f.name))
    return sorted(out,reverse=True)


class Rollback:
    def __init__(self,office):
        self.office=office
        with office.db() as db: db.executescript(SCHEMA)

    def stale(self,kept): return not kept or self.office.clock()-kept[0][0]>EVERY*1.25

    def lost(self,since):
        """Finished tasks whose work is not in the backup, oldest first."""
        return sorted((t for t in self.office.tasks("done",limit=100000) if t["t"]>since),key=lambda t: t["t"])

    def advise(self,kept,repair,damage,broken=False):
        """kept: from backups(). repair: minutes to mend it. damage: when it happened. broken: the world does not load or run any more."""
        good=next((b for b in kept if b[0]<damage),None)
        if not good: return dict(load=None,why="No backup is older than the damage. Mend it by hand")
        redo=(self.office.clock()-good[0])/60; tasks=[t["id"] for t in self.lost(good[0])]; out=dict(backup=good[1],redo=round(redo),repair=repair,tasks=tasks)
        if broken: return dict(out,load=good[1],why="The world does not run any more")
        if self.open(): return dict(out,load=None,why="First find out why the last loads were needed")
        if repair<LEAST: return dict(out,load=None,why="The damage is small")
        if repair<redo*WORTH: return dict(out,load=None,why=f"Mending takes {repair:.0f} minutes, and the load would cost {redo:.0f} minutes of work of everybody")
        return dict(out,load=good[1],why=f"Mending takes {repair:.0f} minutes, doing the lost work again about {redo:.0f}")

    def loaded(self,by,backup,name,kind,why):
        """Call it once, after the world is up again. Gives (number of the load, new tasks). The old tasks keep their history."""
        o=self.office; office_.check(kind in KINDS,"The kind is one of "+", ".join(KINDS)); office_.check(len(why.strip())>=10,"Say what happened")
        office_.check(not o.one("SELECT 1 FROM rollback WHERE name=? AND t>?",name,o.clock()-600),"This load is written down already")
        gone,again=self.lost(backup),[]
        # Whoever is at work stands somewhere else now, with another bag. The task starts over with the same worker.
        with o.db() as db: db.execute("UPDATE task SET state='open',t=? WHERE state='taken'",(o.clock(),))
        for t in gone:
            again.append(o.assign(t["boss"],("Again: "+t["title"].removeprefix("Again: "))[:200],t["kind"],t["args"],t["agent"],t["priority"]))
        with o.db() as db: n=db.execute("INSERT INTO rollback(backup,name,kind,why,by,lost,t) VALUES(?,?,?,?,?,?,?)",(backup,name,kind,why.strip(),by,o.clock()-backup,o.clock())).lastrowid
        o.say(by,office_.GENERAL,f"I loaded the backup {name}, because: {why.strip()} We lost {(o.clock()-backup)/60:.0f} minutes. {len(again)} finished tasks are on the board again. "
              "Look what is really there before you do one: bags, chests and places are as they were at the backup."+(" This has to be looked into first." if self.open() else ""))
        return n,again

    def cases(self): return self.office.rows("SELECT * FROM rollback ORDER BY id")
    def open(self):
        """Loads that need an explanation: the later ones of two within a day, or of the same kind. One lesson counts for its own load."""
        all_=self.cases()
        return [c for i,c in enumerate(all_) if not c["lesson"] and any(c["t"]-o["t"]<86400 or c["kind"]==o["kind"] for o in all_[:i])]
    def learn(self,n,by,lesson):
        office_.check(any(c["id"]==n for c in self.cases()),f"There is no load {n}"); office_.check(15<=len(lesson.strip())<=500,"Write in 15 to 500 letters what we do differently from now on")
        with self.office.db() as db: db.execute("UPDATE rollback SET lesson=? WHERE id=?",(lesson.strip(),n))
        self.office.say(by,office_.GENERAL,f"About load {n}: {lesson.strip()}")


def main(args):
    sys.stdout.reconfigure(encoding="utf-8",errors="replace"); r=Rollback(office_.Office()); stamp=lambda t: time.strftime("%d %b %H:%M",time.localtime(t))
    if args[:1]==["list"] and len(args)==2:
        kept=backups(args[1]); print("\n".join(f"{stamp(t)}  {n}" for t,n in kept) or "No backups"); print("TOO OLD: check that the server makes them" if r.stale(kept) else "Fresh enough")
    elif args[:1]==["advise"] and len(args)==4: print(r.advise(backups(args[1]),float(args[2]),time.time()-60*float(args[3])))
    elif args[:1]==["loaded"] and len(args)==5: print(*r.loaded(args[1],Path(args[2]).stat().st_mtime,Path(args[2]).name,args[3],args[4]))
    elif args==["cases"]: print("\n".join(f"{c['id']}: {stamp(c['t'])} {c['kind']}, lost {c['lost']/60:.0f} minutes. {c['why']} Lesson: {c['lesson'] or '-'}" for c in r.cases()) or "No backup was ever loaded")
    elif args[:1]==["learn"] and len(args)==4: r.learn(int(args[1]),args[2],args[3]); print("Noted")
    else: sys.exit(__doc__)

if __name__=="__main__":
    try: main(sys.argv[1:])
    except ValueError as e: sys.exit(str(e))
