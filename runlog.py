"""Record what a run did and summarize where the time went.

    python runlog.py                  summary of the newest run
    python runlog.py list             all recorded runs
    python runlog.py timeline         every trip, craft, failure and long wait in order
    python runlog.py summary --json   the same summary as data, for a script or a model
    python runlog.py summary FILE     a chosen run

A log is one JSON object per line in runtime/runs. It holds game actions and items only, no keys or chat.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import time

RUNS=Path(__file__).with_name("runtime")/"runs"
READS={"inspect","ae_info","survey","probe","gate"}
KINDS={"mine":"mining","scoop":"mining","shaft":"shafts","walk":"travel","return":"travel","scout":"travel","tunnel":"mining",
       **dict.fromkeys(("craft","build","place","equip","loadout","discard","cast","ignite"),"crafting and building"),
       **dict.fromkeys(("insert","extract","fill","drain","bucket","lava"),"loading machines"),"claim":"quests"}
LONG=20  # Seconds without a command that count as a wait worth naming.


class Quiet:
    """Used when nothing is recorded, for example in tests."""
    desk=None
    def event(self,kind,**data): pass
    def action(self,name,args,seconds,**data): pass


class RunLog(Quiet):
    def __init__(self,folder=RUNS,clock=time,**about):
        self.clock,self.reads,self.read_seconds=clock,0,0.0
        self.desk=None  # Tells the other agents and the website, see desk.py.
        folder=Path(folder)
        folder.mkdir(parents=True,exist_ok=True)
        stem=time.strftime("%Y%m%d-%H%M%S",time.localtime(clock.time()))
        self.path=next(p for i in range(1000) if not (p:=folder/f"{stem}{f'-{i}' if i else ''}.jsonl").exists())
        self.event("start",**about)

    def event(self,kind,**data):
        row=dict(t=round(self.clock.time(),1),kind=kind,**data)
        if self.reads:  # Looking at machines happens hundreds of times, so only totals are kept.
            row["reads"]=[self.reads,round(self.read_seconds,1)]
            self.reads,self.read_seconds=0,0.0
        try:
            with self.path.open("a",encoding="utf-8") as f: f.write(json.dumps(row,separators=(",",":"))+"\n")
        except OSError as e: print("Could not write the run log.",e,flush=True)  # Never stop a run for this.
        if self.desk: self.desk.event(kind,data)

    def action(self,name,args,seconds,**data):
        if name in READS and "error" not in data:
            self.reads+=1
            self.read_seconds+=seconds
        else: self.event("do",action=name,args=args,s=round(seconds,1),**data)


def load(path):
    rows=[]
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try: rows.append(json.loads(line))
        except ValueError: pass  # The last line of a killed run can be cut off.
    return rows


def summarize(rows):
    """Totals in seconds. Waiting is all time in which no command was running."""
    if not rows: raise ValueError("Empty run log")
    spent,stages=Counter(),{}
    trips=defaultdict(lambda: dict(trips=0,asked=0,seconds=0.0,gained=Counter()))
    failures,waits,notes=Counter(),[],Counter()
    advice=Counter()
    stage,last="before the first stage",rows[0]["t"]
    def enter(name): stages.setdefault(name,dict(seconds=0.0,waiting=0.0,finished=False))
    enter(stage)
    paused=False
    for row in rows:
        busy=row.get("s",0) if row["kind"]=="do" else 0
        looked=row.get("reads",[0,0])[1]
        whole=max(0,row["t"]-last)
        idle=max(0,whole-busy-looked)
        bucket="paused" if paused else "waiting"
        spent[bucket]+=idle
        spent["checking machines"]+=looked
        stages[stage]["seconds"]+=whole
        if not paused: stages[stage]["waiting"]+=idle
        if idle>=LONG and not paused: waits.append(dict(stage=stage,seconds=round(idle),before=row.get("action",row["kind"])))
        last,paused=max(last,row["t"]),row["kind"]=="pause"
        if row["kind"]=="do":
            spent[KINDS.get(row["action"],"other")]+=busy
            if row["action"] in ("mine","scoop"):
                trip=trips[row["args"].get("block","?")]
                trip["trips"]+=1
                trip["asked"]+=row["args"].get("count",0)
                trip["seconds"]+=busy
                trip["gained"].update(row.get("gained",{}))
            if "error" in row: failures[f"{row['action']}: {row['error']}"]+=1
        elif row["kind"]=="advice":
            if row["source"] in ("fallback","local"):
                advice[row["source"]]+=1
            else:
                advice["recommendations"]+=1
                advice["disagreements"]+=int(row["recommended"]!=row["local"])
                advice["changed_job"]+=int(row["selected"]!=row["local"])
        elif row["kind"]=="stage":
            stage=row["name"]
            enter(stage)
        elif row["kind"]=="done" and row["name"] in stages: stages[row["name"]]["finished"]=True
        elif row["kind"]=="retry": notes["Retried. "+row["reason"]]+=1
        elif row["kind"]=="note": notes[row["text"]]+=1
    end=next((r for r in reversed(rows) if r["kind"]=="end"),None)
    return dict(started=rows[0]["t"],seconds=round(last-rows[0]["t"]),target=rows[0].get("through"),
        result=end["result"] if end else "still running, or closed without finishing",
        spent={k:round(v) for k,v in spent.most_common() if v>=.5},
        stages={k:dict(seconds=round(v["seconds"]),waiting=round(v["waiting"]),finished=v["finished"])
                for k,v in stages.items() if v["seconds"]>=.5 or v["finished"]},
        mining={k:dict(trips=v["trips"],asked=v["asked"],seconds=round(v["seconds"]),gained=dict(v["gained"].most_common()))
                for k,v in sorted(trips.items(),key=lambda kv: -kv[1]["seconds"])},
        failures=dict(failures.most_common(12)),notes=dict(notes.most_common(12)),advice=dict(advice),
        longest_waits=sorted(waits,key=lambda w: -w["seconds"])[:6])


def lasting(seconds):
    seconds=round(seconds)
    return f"{seconds//3600}h {seconds%3600//60:02}m" if seconds>=3600 else f"{seconds//60}m {seconds%60:02}s"


def show(s):
    total=max(1,s["seconds"])
    print(time.strftime("%Y-%m-%d %H:%M",time.localtime(s["started"])),"· target",s["target"],"·",lasting(s["seconds"]))
    print("Result:",s["result"])
    if s.get("advice"): print("Advisor",s["advice"])
    print("\nTime")
    for k,v in s["spent"].items(): print(f"  {v/total:4.0%}  {lasting(v):>8}  {k}")
    print("\nStages")
    for k,v in s["stages"].items():
        print(f"  {'done' if v['finished'] else 'open'}  {lasting(v['seconds']):>8}  {k}"+
              (f" ({lasting(v['waiting'])} waiting)" if v["waiting"]>=LONG else ""))
    if s["mining"]: print("\nMining")
    for block,v in s["mining"].items():
        got=", ".join(f"{n} {i.split(':')[-1]}" for i,n in v["gained"].items()) or "nothing"
        print(f"  {lasting(v['seconds']):>8}  {v['trips']} trips for {v['asked']} {block.split(':')[-1]}, got {got}")
    for title,rows in (("Failures",s["failures"]),("Notes",s["notes"])):
        if rows: print("\n"+title)
        for k,n in rows.items(): print(f"  {n}x {k}")
    if s["longest_waits"]: print("\nLongest waits")
    for w in s["longest_waits"]: print(f"  {lasting(w['seconds']):>8}  {w['stage']}, before {w['before']}")


def timeline(rows):
    last=rows[0]["t"]
    for row in rows:
        idle=row["t"]-last-row.get("s",0)-row.get("reads",[0,0])[1]
        last=row["t"]
        if idle>=LONG: print(f"           waited {lasting(idle)}")
        detail={k:v for k,v in row.items() if k not in ("t","kind","s","reads","action","args")}
        name=row["action"]+" "+" ".join(str(v) for v in row["args"].values()) if row["kind"]=="do" else row["kind"]
        print(time.strftime("%H:%M:%S",time.localtime(row["t"])),f"{row.get('s',''):>6}",name,
              " ".join(f"{k}={v}" for k,v in detail.items()))


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action",nargs="?",choices=("summary","timeline","list"),default="summary")
    p.add_argument("file",nargs="?",type=Path)
    p.add_argument("--json",action="store_true")
    args=p.parse_args()
    files=sorted(RUNS.glob("*.jsonl"),key=lambda f: (f.stat().st_mtime,f.name)) if RUNS.is_dir() else []
    if not args.file and not files: raise SystemExit("No runs recorded yet. The next progress.py run makes one.")
    if args.action=="list":
        for f in files:
            if rows:=load(f):
                s=summarize(rows)
                print(f.name,lasting(s["seconds"]),"·",s["target"],"·",s["result"])
        return
    rows=load(args.file or files[-1])
    if not rows: raise SystemExit("That log is empty")
    if args.action=="timeline": timeline(rows)
    elif args.json: print(json.dumps(summarize(rows),indent=2))
    else: show(summarize(rows))


if __name__=="__main__": main()
