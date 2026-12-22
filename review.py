"""Read-only run review and backwards planning. Never sends a game command."""
import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import sys

from advisor import Advisor, PROVIDERS
from client import Bridge
from planner import BENCH, FURNACE, Graph
from progress import BOILER, BRICKS, COMPRESSOR, CIRCUIT, PBF, SAVE, STEAM, STEEL
from runner import TEST_WORLD, bag
from runlog import RUNS, load, summarize

DEFAULT_CATALOG=Path(__file__).resolve().parents[1]/".cache/auto-player/catalog.json.gz"


def order(graph,goal,count,stock,stations):
    """Add the prerequisites for missing workstations, including the actual PBF shell."""
    machines={"gtceu:compressor":COMPRESSOR,PBF:PBF,**STEAM}
    planned=set()
    for _ in range(len(machines)+4):
        goals=Counter()
        for station in (BENCH,FURNACE,"gtceu:compressor",PBF,*STEAM):
            if station not in planned: continue
            if station==PBF: goals[BRICKS]+=32
            if station in STEAM or station=="gtceu:compressor": goals[BOILER]+=1
            goals[machines.get(station,station)]+=1
        goals[goal]+=count
        plan=graph.expand(goals,1,stock,dict.fromkeys([*stations,*machines]),limit=2400)
        missing=set(plan["stations"])-set(stations)-planned
        extra=missing & {BENCH,FURNACE,*machines}
        if not extra: break
        planned.update(extra)
    return dict(goal=goal,count=count,build_stations=sorted(planned),other_stations=sorted(missing),
                raw=plan["raw"],unresolved=plan["unresolved"],fluids_mb=plan["fluid_demand_mb"],
                steel_ingots=sum(j["made"] for j in plan["jobs"] if j["item"]==STEEL),
                jobs=[{k:j[k] for k in ("item","recipe","batches","made","station")} for j in plan["jobs"]])


def decision(rows,plan=None,advisor=None):
    """Send only aggregate counts and fixed labels. No chat, error strings, positions or session IDs."""
    s=summarize(rows)
    last=next((r for r in reversed(rows) if r.get("kind")=="do"),{})
    open_stages=[k for k,v in s["stages"].items() if not v["finished"] and k!="before the first stage"]
    context=dict(target=s["target"],stage=open_stages[-1] if open_stages else None,
                 seconds=s["seconds"],time_by_activity=s["spent"],failed_action=None,
                 trips=sum(v["trips"] for v in s["mining"].values()))
    if plan:
        context.update(goal=plan["goal"],quantity=plan["count"],steel_needed=plan["steel_ingots"],
                       materials=dict(Counter(plan["raw"]).most_common(12)),
                       unavailable=list(plan["unresolved"])[:8],stations=plan["other_stations"][:8])
    if rows[-1]["kind"]!="end":
        choices=["check_if_runner_is_active"]
    elif last.get("halt"):
        choices=["check_stop_or_pause"]
    elif "error" in last:
        action=context["failed_action"]=last["action"]
        if action=="return":
            context["last_travel_seconds"]=round(last.get("s",0))
            choices=["return_home_in_bounded_legs","inspect_escape_route","review_shaft_locations"]
        elif action in ("inspect","fill","insert","extract","place"):
            choices=["inspect_station_from_working_position","check_inputs_and_inventory"]
        elif action=="mine":
            choices=["check_tool_and_bag","review_alternate_sources"]
        else: choices=["inspect_failed_action","check_inputs_and_inventory"]
    elif not s["result"].startswith("Completed"):
        choices=["inspect_unfinished_stage","check_inputs_and_inventory"]
    elif plan and (plan["unresolved"] or plan["other_stations"]):
        choices=["plan_missing_stations","review_alternate_sources"]
    else:
        choices=["plan_next_milestone","check_inputs_and_inventory"]
    idx=advisor.choose("Recommend a next step after the recorded game run",choices,context) if advisor else 0
    return dict(observations=context,options=choices,recommendation=choices[idx],
                source=advisor.last_source if advisor else "local")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--log",type=Path)
    p.add_argument("--goal",default=CIRCUIT)
    p.add_argument("--count",type=int,default=1)
    source=p.add_mutually_exclusive_group()
    source.add_argument("--catalog",type=Path)
    source.add_argument("--port",type=int,help="Read the live inventory, checkpoint and catalog")
    p.add_argument("--full",action="store_true",help="Include the ordered recipe list")
    p.add_argument("--provider",choices=["local",*PROVIDERS],default="local")
    p.add_argument("--model",default=os.getenv("AUTO_PLAYER_MODEL"))
    args=p.parse_args()
    if not 1<=args.count<=4096: p.error("Choose a quantity between 1 and 4096")
    log=args.log or max(RUNS.glob("*.jsonl"),key=lambda f:(f.stat().st_mtime,f.name),default=None)
    if log is None: p.error("No recorded run to review")
    rows=load(log)
    if not rows: p.error("Empty run log")
    stock,stations=Counter(),{}
    if args.port:
        b=Bridge(args.port)
        state=b.state()
        if state.get("world")!=TEST_WORLD or state.get("mode")!="survival" or not state.get("session"):
            p.error("Expected the test bot in Survival")
        if rows[0].get("port",args.port)!=args.port: p.error("The recorded run used a different bridge")
        graph=Graph(b.catalog())
        state2=b.state()
        if state2.get("session")!=state["session"]: p.error("World changed during review")
        stock=bag(state2)
        path=SAVE.with_name("server-progress.json") if state.get("remote") else SAVE
        if path.exists():
            data=json.loads(path.read_text())
            if data.get("world")!=state["world"]: p.error("Checkpoint world differs")
            stock.update(data.get("stored",{}))
            stations.update(data.get("stations",{}))
            if "base" in data.get("done",[]): stations.update({BENCH:{},FURNACE:{}})
        basis="live inventory and saved storage estimate"
    else:
        path=args.catalog or DEFAULT_CATALOG
        if not path.is_file(): p.error("Pass --catalog PATH or --port PORT")
        with (gzip.open if path.suffix==".gz" else open)(path,"rt",encoding="utf8") as src:
            graph=Graph(json.load(src))
        basis="empty inventory"
    plan=order(graph,args.goal,args.count,stock,stations)
    advisor=None
    if args.provider!="local":
        if not args.model or not os.getenv(PROVIDERS[args.provider][0]): p.error("Set an API key and model")
        advisor=Advisor(args.provider,args.model,limit=1)
    report=decision(rows,plan,advisor)
    if not args.full: plan["jobs"]=len(plan["jobs"])
    print(json.dumps(dict(log=log.name,basis=basis,review=report,plan=plan),indent=2))


if __name__=="__main__":
    try: main()
    except (KeyError,ValueError,OSError) as error: sys.exit(f"Review stopped. {error}")
