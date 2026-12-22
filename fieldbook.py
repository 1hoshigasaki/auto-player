"""Bounded observations for a single checkpoint. A sighting is a scouting hint, never inventory."""
from collections import Counter
from math import dist
from pathlib import Path
import re
import time

OILS={"gtceu:oil","gtceu:oil_medium","gtceu:oil_light","gtceu:oil_heavy"}


def swap(tmp,path):
    """Windows refuses this for a moment while another program reads the file."""
    for attempt in range(40):
        try: return tmp.replace(path)
        except PermissionError:
            if attempt==39: raise
            time.sleep(.25)


def record(data,action,result,state):
    seen=list(data.get("sites",[]))
    tick=state.get("gameTime",0)
    def note(block,pos,kind,**values):
        if not pos: return
        seen[:]=[s for s in seen if (s["block"],s["pos"],s["kind"])!=(block,pos,kind)]
        seen.append(dict(block=block,pos=list(pos),kind=kind,tick=tick,**values))
    if action=="survey":
        # A place that is loaded now but no longer lists the block has been mined out.
        if state.get("pos"):
            seen=[s for s in seen if s["kind"]!="section" or s["block"] in result.get("ores",{})
                  or dist(s["pos"][::2],state["pos"][::2])>72]
        for block,pos in result.get("spots",{}).items():
            note(block,pos,"section",tier=result.get("tiers",{}).get(block,5))
        note("minecraft:water",result.get("water"),"shore")
    elif action=="prospect":
        pos=result["pos"]
        # Same chunk rescanned at a different standing spot supersedes an earlier reading.
        seen=[s for s in seen if s["kind"]!="bedrock" or
              [v//16 for v in s["pos"][::2]]!=[v//16 for v in pos[::2]]]
        note(result.get("fluid","empty"),pos,"bedrock",yield_mb=result.get("yield",0),left=result.get("left",0))
    else: return
    # Preserve uncommon finds even when common ores are seen in hundreds of sections.
    counts=Counter()
    keep=[]
    for s in reversed(seen):
        key=s["kind"],s["block"]
        counts[key]+=1
        if counts[key]<=6: keep.append(s)
    data["sites"]=keep[:512][::-1]


def destinations(sites,match,origin):
    """Reuse a section only if it matches today's tools and recipe. Always resurvey after travelling."""
    candidates=[]
    for s in reversed(sites):
        if s["kind"]!="section": continue
        k=s["block"]
        x,_,z=s["pos"]
        if match(dict(ores={k:0},tiers={k:s["tier"]},spots={k:s["pos"]})):
            if (x,z) not in candidates: candidates.append((x,z))
    return sorted(candidates,key=lambda p:dist(origin[::2],p))[:4]


def context(data,tick=None):
    """Allowlisted facts for remote advice. No coordinates, custom names, notes or server identifiers."""
    counts=Counter(s["block"] for s in data.get("sites",[]) if s["block"]!="empty"
                   and re.fullmatch(r"[a-z0-9_.-]+:[a-z0-9_/.-]+",s["block"]))
    assets=list(data.get("assets",{}).values())
    return dict(known_sources=dict(counts.most_common(32)),
                bedrock_oil_readings=sum(s["kind"]=="bedrock" and s["block"] in OILS for s in data.get("sites",[])),
                facilities=dict(Counter(a["kind"] for a in assets)),
                service_due=sum(a.get("due") is not None and a["due"]<=tick for a in assets) if tick is not None else None,
                previous_failures=dict(Counter(x["action"] for x in data.get("stops",[]))))


def document(data,rows=(),plan=None):
    lines=["# Factory notebook","",f"World — {data['world']} / {data.get('dimension','unknown')}",
           f"Home — {data.get('home','unset')}",
           f"Goal — {data.get('goal','unset')}",f"Completed — {', '.join(data.get('done',[])) or 'none'}"]
    if rows:
        lines+=["","## Latest run","",rows[-1].get("result","Run has no recorded end.")]
        for r in rows:
            if r.get("action")=="mine" and r.get("pos"):
                lines.append(f"- {r['args']['block']} trip ended at {r['pos']}. Recheck before mining again.")
    if plan:
        lines+=["","## Next work","",f"Goal — {plan['count']} × {plan['goal']}",
                f"Stations to build — {', '.join(plan['build_stations']) or 'none'}"]
        for k,n in Counter(plan["raw"]).most_common(12): lines.append(f"- {n} × {k}")
        for k,n in plan["unresolved"].items(): lines.append(f"- Unresolved — {n} × {k}")
    lines+=["","## Facilities",""]
    for k,v in data.get("stations",{}).items(): lines.append(f"- {k} at {v.get('pos')}")
    if data.get("smeltery"): lines.append(f"- Furnace bank at {data['smeltery'].get('stand')}")
    for key,a in data.get("assets",{}).items():
        lines.append(f"- {key} ({a['kind']}) at {a['site']['stand']} — {a['state']}, next check at game tick {a.get('due')}. Collected {a.get('collected',{})}")
    lines+=["","## Resource sightings","","Section centers are approximate. Recheck in the world before using a site."]
    for r in reversed(data.get("sites",[])):
        detail=f", yield {r['yield_mb']} mB, remaining reading {r['left']}" if r["kind"]=="bedrock" else ""
        lines.append(f"- {r['block']} / {r['kind']} at {r['pos']}{detail}, tick {r['tick']}")
    lines+=["","## Recent stops",""]
    for r in data.get("stops",[]): lines.append(f"- {r['action']} at {r['pos']} during {r['stage']}. {r.get('why','')}")
    return "\n".join(lines)+"\n"


def write(path,data,rows=(),plan=None):
    path=Path(path)
    tmp=path.with_suffix(".md.tmp")
    tmp.write_text(document(data,rows,plan),encoding="utf8")
    swap(tmp,path)
