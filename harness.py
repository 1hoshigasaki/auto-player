"""Query a modpack, plan an item, execute a bounded production run, or operate a line."""
import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError

from advisor import Advisor, PROVIDERS
from client import Bridge
from planner import Factory, Graph, MILESTONES, requirements
from quests import Book, DEFAULT
from runner import Driver, Blocked, Halt, bag


def dump(data):
    print(json.dumps(data,indent=2))


def operate(factory, spec,cycles):
    """Ordered steps. A refusal stops the entire line before any dependent step."""
    driver=factory.driver
    for cycle in range(cycles):
        for step in spec["steps"]:
            print("Cycle",cycle+1,step)
            op=step["op"]
            if op=="make":
                factory.ensure(step["item"],step.get("count",1))
                continue
            station=spec["stations"][step["station"]]
            if "stand" in station:
                driver.walk(station["stand"])
            pos=station["pos"]
            face=step.get("side",station.get("input","up"))
            if driver.port("inspect",pos,face)["block"]!=station["block"]:
                raise Halt("Configured block missing")
            if op=="batch":
                recipe=factory.graph.by_id[step["recipe"]]
                if recipe["type"]!=step["station"]:
                    raise Blocked("Wrong recipe type for station")
                inputs=requirements(recipe,factory.stock())
                if inputs-factory.stock():
                    raise Blocked("Supply "+str(inputs-factory.stock()))
                target=recipe["out"][0]["items"][0]
                driver.process(recipe,station,inputs,target,step.get("fuel"))
            elif op in ("insert","extract"):
                driver.transfer(op,pos,face,step["item"],step["count"])
            elif op in ("fill","drain","ae_info","ae_store","ae_request","ae_take"):
                args=dict(item=step["item"])
                if op in ("ae_store","ae_take","ae_request"):
                    args["count"]=step["count"]
                result=driver.port(op,pos,face,**args)
                dump(result)
                if result.get("submitted") is False:
                    raise Blocked("AE2 reported missing inputs")
                if op in ("ae_store","ae_take") and result["moved"]!=step["count"]:
                    raise Blocked("Partial AE transfer")
            elif op=="ae_wait":
                deadline=time.monotonic()+min(180,step.get("seconds",60))
                while driver.port("ae_info",pos,face,item=step["item"])["stored"]<step["count"]:
                    if time.monotonic()>deadline:
                        raise Blocked("Waiting for ME stock timed out")
                    time.sleep(1)
            else:
                raise ValueError("Unknown line operation "+op)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=8787)
    p.add_argument("--game",type=Path,default=DEFAULT)
    p.add_argument("--no-quests",action="store_true")
    p.add_argument("--catalog",type=Path,help="Local JSON or JSON.GZ for read-only analysis")
    p.add_argument("--layout",type=Path,help="Station locations and optional line steps")
    p.add_argument("--home",nargs=3,type=int,metavar=("X","Y","Z"),help="Standing position beside existing bench")
    p.add_argument("--limit",type=int,default=100,help="Maximum world-changing bridge commands")
    p.add_argument("--provider",choices=["local",*PROVIDERS],default="local")
    p.add_argument("--model",default=os.getenv("AUTO_PLAYER_MODEL"))
    p.add_argument("--calls",type=int,default=4)
    modes=p.add_subparsers(dest="action",required=True)
    modes.add_parser("quest").add_argument("query")
    modes.add_parser("recipes").add_argument("item")
    for action in ("plan","make"):
        sub=modes.add_parser(action)
        sub.add_argument("item")
        sub.add_argument("count",type=int,nargs="?",default=1)
    modes.add_parser("campaign").add_argument("through",choices=MILESTONES)
    modes.add_parser("line").add_argument("--cycles",type=int,default=1)
    args=p.parse_args()
    if not 1<=getattr(args,"count",1)<=64 or not 1<=getattr(args,"cycles",1)<=100:
        p.error("Use a count of 1–64 and 1–100 line cycles")
    book=Book(None if args.no_quests else args.game)
    if args.action=="quest":
        dump(dict(indexed=len(book.quests),errors=book.errors,hints=book.search(args.query)))
        return
    spec=json.loads(args.layout.read_text(encoding="utf-8-sig")) if args.layout else {}
    stations=spec.get("stations",{})
    bridge=Bridge(args.port)
    if args.catalog:
        if args.action not in ("plan","recipes"):
            p.error("Execution requires a fresh live catalog")
        opener=gzip.open if args.catalog.suffix==".gz" else open
        with opener(args.catalog,"rt",encoding="utf8") as f:
            graph=Graph(json.load(f))
        stocks=Counter()
    else:
        state=bridge.state()
        if not state.get("catalog",{}).get("ready"):
            raise Blocked("Join a private world and wait for the catalog to finish indexing")
        graph=Graph(bridge.catalog())
        stocks=bag(state)
        if bridge.state().get("session")!=state.get("session"):
            raise Halt("World changed during scan")
    if args.action in ("plan","recipes"):
        hints=book.search(args.item,3)
        for hint in hints:
            hint["indexed_outputs"]=[i for i in hint["items"] if i in graph.by_item]
        result=(graph.expand(args.item,args.count,stocks,stations) if args.action=="plan"
                else graph.by_item.get(args.item,[])+graph.by_fluid.get(args.item,[]))
        dump(dict(quest_hints=hints,result=result))
        return
    advisor=None
    if args.provider!="local":
        if not args.model or not os.getenv(PROVIDERS[args.provider][0]):
            p.error("Set the selected provider's API key and --model")
        advisor=Advisor(args.provider,args.model,args.calls)
    driver=Driver(bridge,args.limit)
    if driver.session!=state["session"]:
        raise Halt("Session changed before execution")
    factory=Factory(graph,driver,stations,book,advisor)
    factory.home=args.home or spec.get("home")
    if args.action=="line" and not spec.get("steps"):
        p.error("Line requires --layout with steps")
    try:
        if args.action=="make":
            factory.ensure(args.item,args.count)
        elif args.action=="campaign":
            if args.through in ("steam","lv","mv","hv","ae2"):
                from progress import Progress
                Progress(factory,through=args.through).run()
            else:
                factory.campaign(args.through)
        elif args.action=="line":
            operate(factory,spec,args.cycles)
    except (Exception,KeyboardInterrupt):
        if factory.home:
            print("Resume with --home",*factory.home,file=sys.stderr)
        raise
    dump(dict(inventory=factory.stock(),stations=factory.placed,home=factory.home))


if __name__=="__main__":
    try:
        main()
    except (Blocked,ValueError,KeyError,OSError,HTTPError) as e:
        sys.exit(f"Stopped. {e}")
    except KeyboardInterrupt:
        sys.exit("Interrupted")
