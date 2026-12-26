"""Plans a whole GTNH base in advance: plots on the chunk grid, lanes in the main corridor, roofs, lamps and a build order.

    python packs/gtnh/base.py map | svg FILE | hall power | order | check | power iv | smog iv | load mv | labels | json
    Options: --until iv  --factor 2  --at X Y Z  --count ebf=8 ...  --players 6

Coordinates are relative to the corner: x east, z south, y=0 is the floor. The corridor is the chunk row z 0 to 15, halls lie north and south of it.
Sizes, needs and rules are data in base.json. Nothing here talks to the game."""
import copy,json,math,sys
from collections import deque
from html import escape
from pathlib import Path

HERE=Path(__file__).parent
CHUNK=16


def facts(path=HERE/"base.json"): return json.loads(Path(path).read_text(encoding="utf-8"))
def near(c):
    x,y,z=c
    return (x+1,y,z),(x-1,y,z),(x,y+1,z),(x,y-1,z),(x,y,z+1),(x,y,z-1)
def meets(a,b): return all(a[i]<=b[i+3] and b[i]<=a[i+3] for i in range(3))
def cells(box): return ((x,z) for x in range(box[0],box[3]+1) for z in range(box[2],box[5]+1))
def chunks_of(box): return [(cx,cz) for cx in range(box[0]//CHUNK,box[3]//CHUNK+1) for cz in range(box[2]//CHUNK,box[5]//CHUNK+1)]


def ahead(m,size,strip,rules):
    """Blocks between the front of the bay and the machine, or nothing when it does not fit. With one_chunk it moves to where it crosses no chunk border."""
    want=size*CHUNK-strip-m["deep"]; last=size*CHUNK-m.get("service",rules["service"])-m["deep"]
    fits=[n for n in range(rules["aisle"],last+1) if not m.get("one_chunk") or n//CHUNK==(n+m["deep"]-1)//CHUNK]
    return min(fits,key=lambda n:abs(n-want),default=None)

def pack(todo,machines,rules):
    """Bays run away from the corridor: aisle, machines, service strip, and the next bay mirrored, so two service strips lie back to back.
    A machine stays inside one chunk along the bay where it can. Gives (bays,places,chunks of depth); a place is key, bay, first block."""
    bays,places=[],[]
    for key in todo:
        m=machines[key]; size=math.ceil((m["deep"]+rules["aisle"]+rules["service"])/CHUNK); spot=None
        if m.get("one_chunk") and m["deep"]>CHUNK: raise ValueError(f"{key} is longer than a chunk and may not cross its border")
        while ahead(m,size,rules["service"],rules) is None: size+=1
        for b in sorted((b for b in range(len(bays)) if bays[b]["size"]>=size),key=lambda b:bays[b]["size"]):  # In a deeper bay it only gets a wider aisle.
            spot=fit(bays[b]["used"],m["wide"],rules)
            if spot is not None: break
        if spot is None:
            b=len(bays); bays.append(dict(size=size,used=[])); spot=fit(bays[b]["used"],m["wide"],rules)
            if spot is None: raise ValueError(f"{key} is too wide for a hall of {rules['depth']} chunks")
        places.append((key,b,spot))
    return bays,places,max((len(b["used"]) for b in bays),default=1)

def fit(used,wide,rules):
    for k in range(rules["depth"]):
        if k==len(used): used.append(rules["front_edge"] if k==0 else 1)
        if used[k]+wide<=CHUNK:
            at=k*CHUNK+used[k]; used[k]+=wide+rules["gap"]
            return at
        if wide>=CHUNK and used[k]==(rules["front_edge"] if k==0 else 1):
            end=k*CHUNK+used[k]+wide; last=(end-1)//CHUNK
            if last<rules["depth"] and all(u==1 for u in used[k+1:last+1]):
                at=k*CHUNK+used[k]; used+=[1]*(last+1-len(used))
                for n in range(k,last): used[n]=CHUNK+1
                used[last]=end-last*CHUNK+rules["gap"]
                return at


def plan(until="iv",factor=None,counts=None,data=None):
    """The whole base. counts replaces the needed number of a machine over all halls that have it, before doubling."""
    data=data or facts(); rules=dict(data["rules"],**({"factor":factor} if factor else {})); ages=data["ages"]; machines=data["machines"]; counts=dict(counts or {})
    if until not in ages: raise ValueError("Ages are "+", ".join(ages))
    known={k for h in data["halls"] for k in h["need"]}
    if set(counts)-known: raise ValueError("No hall has "+", ".join(sorted(set(counts)-known)))
    late=lambda key: ages.index(machines[key]["age"])>ages.index(until)
    need={h["id"]:dict(h["need"]) for h in data["halls"]}
    for key,n in counts.items():
        homes=[h for h in need if key in need[h]]; total=sum(need[h][key] for h in homes)
        for h in homes: need[h][key]=n*need[h][key]/total
    def when(age,i,n,early):
        """Half of the need comes with the age, the rest one age later and the doubled part after that. In the first two ages the whole need comes at once. early names how many come in which age in any case."""
        at=ages.index(age)
        for a in ages[:ages.index(until)+1]:
            if i<early.get(a,0): return a
            i,n=(i-early.get(a,0),n-early.get(a,0))
        i,n=i+sum(early.values()),n+sum(early.values()); wait=(0 if i<n else 1) if at<2 else 0 if i<n/2 else 1 if i<n else 2
        return ages[max(at,min(at+wait,ages.index(until)))]
    plots=[]; reach=[0,0]
    for hall in sorted(data["halls"],key=lambda h:h["rank"]):
        spare_hall=hall.get("reserve",False); todo=[]
        for key,n in need[hall["id"]].items():
            if late(key) and not spare_hall: continue
            total=math.ceil(n*rules["factor"]); part=[(key,i<n,when(machines[key]["age"],i,n,hall.get("early",{}).get(key,{}))) for i in range(total)]
            same=[[t for t in part if t[1:]==w] for w in dict.fromkeys(t[1:] for t in part)]; todo+=[(*t,(k+.5)/len(g)) for g in same for k,t in enumerate(g)]
        if not todo: continue
        # The first ones to be built first, so they stand near the corridor, and those we need before the doubled ones.
        todo.sort(key=lambda t:(ages.index(t[2]),not t[1],t[3] if hall.get("mix") else 0,-machines[t[0]]["wide"],t[3]))  # Kinds take turns with mix, so that generators stand between the machines they feed.
        # A hall is at least as wide as its ports.
        bays,places,depth=pack([t[0] for t in todo],machines,rules)
        width=max(sum(b["size"] for b in bays),math.ceil((2*len(hall["services"])+1)/CHUNK)); side=0 if reach[0]<=reach[1] else 1; x0=reach[side]*CHUNK; reach[side]+=width
        def box(x1,x2,y1,y2,t1,t2): return [x1,y1,-1-t2,x2,y2,-1-t1] if side==0 else [x1,y1,CHUNK+t1,x2,y2,CHUNK+t2]
        starts=[x0+CHUNK*sum(b["size"] for b in bays[:i]) for i in range(len(bays))]; slots=[]
        strip=[b["size"]*CHUNK-rules["aisle"]-max(machines[k]["deep"] for k,at_bay,_ in places if at_bay==i) for i,b in enumerate(bays)]  # What the machines leave free goes to the pipes behind them.
        for (key,b,at),(_,first,age,_) in zip(places,todo):
            m=machines[key]; size=bays[b]["size"]*CHUNK
            front=ahead(m,bays[b]["size"],strip[b],rules); behind=size-front-m["deep"]; low=starts[b]+(behind if b%2 else front)
            deep=range(starts[b]//CHUNK,starts[b]//CHUNK+bays[b]["size"]); rows=range((at+m["wide"]-1)//CHUNK+1)
            slots.append(dict(key=key,name=m["name"],age=age,since=m["age"],need=first,way=[(cx,-1-k if side==0 else 1+k) for cx in deep for k in rows],front="east" if b%2 else "west",service=behind,box=box(low,low+m["deep"]-1,1,m["tall"],at,at+m["wide"]-1)))
        tall=max(s["box"][4] for s in slots); top=max(tall+rules["roof_over"],6); far=depth*CHUNK-1
        plot=dict(id=hall["id"],label=hall["label"],side="north" if side==0 else "south",reserve=spare_hall,build=hall["build"],services=hall["services"],gates=[x0]+[a for a,b in zip(starts[2::2],[*starts[4::2],x0+width*CHUNK]) if b-a>2*len(hall["services"])],farm=hall.get("farm",False),
            age=hall.get("age") or min((s["age"] for s in slots),key=ages.index),box=box(x0,x0+width*CHUNK-1,0,top,0,far),slots=slots,roofs=[])
        if hall["roof"]:
            r=box(x0,x0+width*CHUNK-1,top,top,1,far+1); plot["roofs"]=[r]
        else:
            for s in slots:
                m=machines[s["key"]]
                if m.get("electric",True) and not m.get("sky"):
                    x1,_,z1,x2,y2,z2=s["box"]; plot["roofs"].append([x1-1,y2+rules["roof_over"],z1-1,x2+1,y2+rules["roof_over"],z2+1])
        plot["chunks"]=chunks_of(plot["box"])
        if not spare_hall:
            more=max(1,math.ceil(depth/2)); plot["spare"]=box(x0,x0+width*CHUNK-1,0,top,far+1,far+more*CHUNK); plot["spare_chunks"]=chunks_of(plot["spare"])
        plots.append(plot)
    out=dict(version=data["version"],until=until,factor=rules["factor"],length=max(reach)*CHUNK,rules=rules,plots=plots)
    out["corridor"]=[0,0,0,out["length"]-1,rules["first_lane"]+rules["lane_step"]*len(data["lanes"])+1,CHUNK-1]
    out["lanes"]=lanes(out,data)
    return out


def lanes(p,data):
    """Every medium has its own height, so a branch passes over and under the others with a block of air between. Rows are used again higher up.
    A wide hall gets one more set of ports, its gates, for each pair of bays, so that no pipe has to run along the front of the hall.
    The last row next to the southern halls stays free, because branches of higher lanes come down there."""
    rules=p["rules"]; out=[]
    for i,lane in enumerate(data["lanes"]):
        y,z=rules["first_lane"]+rules["lane_step"]*i,1+2*(i%rules["rows"]); branches=[]; gates=[]
        for plot in p["plots"]:
            if lane["id"] not in plot["services"]: continue
            north=plot["side"]=="north"; edge=-1 if north else CHUNK
            for first in plot["gates"][:1] if lane["kind"]=="me" else plot["gates"]:
                x=first+1+2*[l["id"] for l in data["lanes"] if l["id"] in plot["services"]].index(lane["id"])
                run=[(x,y,k) for k in (range(z-1,edge-1,-1) if north else range(z+1,edge+1))]+[(x,h,edge) for h in range(y-1,rules["port_height"]-1,-1)]
                (branches if first==plot["gates"][0] else gates).append(dict(plot=plot["id"],port=run[-1],cells=run))
        out.append(dict(id=lane["id"],kind=lane["kind"],label=lane["label"],age=lane["age"],y=y,z=z,main=[(x,y,z) for x in range(p["length"])],branches=branches,gates=gates))
    return out


def loose(p):
    """What is wrong with the lanes: pieces that hang in the air, ports without a lane, and two media side by side."""
    bad=[]; owner={}
    for lane in p["lanes"]:
        for c in lane["main"]+[c for b in lane["branches"]+lane["gates"] for c in b["cells"]]:
            if owner.setdefault(c,lane["id"])!=lane["id"]: bad.append(f"{lane['id']} and {owner[c]} share the block {c}")
    for lane in p["lanes"]:
        mine={c for c,o in owner.items() if o==lane["id"]}
        if not mine: bad.append(f"{lane['id']} has no blocks"); continue
        start=lane["main"][0]; seen={start}; line=deque([start])
        while line:
            for n in near(line.popleft()):
                if n in mine and n not in seen: seen.add(n); line.append(n)
                elif n in owner and owner[n]!=lane["id"]: bad.append(f"{lane['id']} touches {owner[n]} at {n}")
        ports={b["plot"]:tuple(b["port"]) for b in lane["branches"]}
        for b in lane["gates"]:
            if tuple(b["port"]) not in seen: bad.append(f"{lane['id']} does not reach a gate of {b['plot']}")
        for plot in p["plots"]:
            if lane["id"] in plot["services"] and ports.get(plot["id"]) not in seen: bad.append(f"{lane['id']} does not reach {plot['label']}")
    return bad


def check(p,data=None,smog=True):
    """Everything that is wrong with a plan, as sentences. An empty list means it holds."""
    data=data or facts(); rules=p["rules"]; bad=[]; taken={(x,0):"the corridor" for x in range(p["length"]//CHUNK)}
    for plot in p["plots"]:
        for c in plot["chunks"]+plot.get("spare_chunks",[]):
            if c in taken: bad.append(f"{plot['label']} and {taken[c]} overlap in chunk {c}")
            taken[c]=plot["label"]
        if any(plot["box"][i]%CHUNK for i in (0,2)) or any((plot["box"][i]+1)%CHUNK for i in (3,5)): bad.append(f"{plot['label']} is not on the chunk grid")
        inside=plot["box"]; full={}
        for i,s in enumerate(plot["slots"]):
            b=s["box"]
            if data["machines"][s["key"]].get("one_chunk") and len(chunks_of(b))>1: bad.append(f"{s['name']} at {b} crosses a chunk border")
            if not all(inside[k]<=b[k] and b[k+3]<=inside[k+3] for k in range(3)): bad.append(f"{s['name']} at {b} sticks out of {plot['label']}")
            for c in cells(b):
                if c in full: bad.append(f"{s['name']} and {plot['slots'][full[c]]['name']} overlap at {c}")
                full[c]=i
        for i,s in enumerate(plot["slots"]):
            m=data["machines"][s["key"]]; b=s["box"]; east=s["front"]=="east"
            front=[b[3]+1,1,b[2],b[3]+rules["aisle"],1,b[5]] if east else [b[0]-rules["aisle"],1,b[2],b[0]-1,1,b[5]]
            back=[b[0]-rules["service"],1,b[2],b[0]-1,1,b[5]] if east else [b[3]+1,1,b[2],b[3]+rules["service"],1,b[5]]
            sides=[b[0],1,b[2]-1,b[3],1,b[5]+1]
            for word,face in (("front",front),("back",back),("side",sides)):
                if any(full.get(c,i)!=i for c in cells(face)): bad.append(f"The {word} of {s['name']} at {b} is blocked")
                if word!="side" and not (inside[0]<=face[0] and face[3]<=inside[3]): bad.append(f"The {word} of {s['name']} at {b} leaves the plot")
            over=[r for r in plot["roofs"] if r[0]<=b[3] and b[0]<=r[3] and r[2]<=b[5] and b[2]<=r[5]]
            if any(r[1]<b[4]+2 for r in over): bad.append(f"No air over {s['name']} at {b}")
            if m.get("sky") and over: bad.append(f"{s['name']} at {b} needs open sky")
            if m.get("electric",True) and not m.get("sky") and not p.get("site"):
                around=[(x,z) for x,z in cells([b[0]-1,1,b[2]-1,b[3]+1,1,b[5]+1]) if b[0]<=x<=b[3] or b[2]<=z<=b[5]]
                if not all(any(r[0]<=x<=r[3] and r[2]<=z<=r[5] for r in over) for x,z in around): bad.append(f"Rain reaches {s['name']} at {b}")
    bad+=loose(p)
    if smog:
        dirt=pollution(p,p["until"],data=data)
        for plot in p["plots"]:
            if plot["farm"] and max(dirt.get(c,0) for c in plot["chunks"])>=data["pollution"]["plants"]: bad.append(f"Pollution kills the plants of {plot['label']}")
    return bad


def up_to(age,data): return set(data["ages"][:data["ages"].index(age)+1])
def live(p,ages): return [q for q in p["plots"] if q["age"] in ages]

def pollution(p,age="iv",hours=25,duty=0.5,data=None):
    """Gibbl in each chunk after so many hours, by the rule in Pollution.java. The doubled machines at half duty are the needed ones at full duty."""
    data=data or facts(); f=data["pollution"]
    if not f["on"]: return {}
    ages=up_to(age,data); tier=max(1,data["ages"].index(age)-1); less=1-data["muffler"]["percent_per_tier"]/100*(tier-1); source={}
    for plot in live(p,ages):
        for s in plot["slots"]:
            m=data["machines"][s["key"]]
            if s["age"] not in ages or not m["pollution"]: continue
            b=s["box"]; c=(b[0]+b[3])//2//CHUNK,(b[2]+b[5])//2//CHUNK
            source[c]=source.get(c,0)+m["pollution"]*m.get("duty",duty)*f["cycle_seconds"]*(less if m.get("muffler") else 1)
    dirt=dict.fromkeys(source,0); (up,down),share=f["neighbour_below"],f["share"]
    for _ in range(int(hours*3600/f["cycle_seconds"])):
        for c,n in source.items(): dirt[c]+=n
        for c in list(dirt):
            here=int(dirt[c]*f["keep"])
            if here>f["spread_from"]:
                for n in ((c[0]+1,c[1]),(c[0]-1,c[1]),(c[0],c[1]+1),(c[0],c[1]-1)):
                    there=dirt.get(n,0)
                    if there*down<here*up: move=int((here-there)/share); dirt[n]=there+move; here-=move
            dirt[c]=here
    return dirt


def lamps(p,data=None,ages=None):
    """Lamp places (x,z) on the floor of the corridor and the plots, so that no free block is dark enough for mobs. Machines count as solid."""
    data=data or facts(); ages=ages or up_to(p["until"],data); torch,safe=data["light"]["torch"],data["light"]["safe"]; free=set(cells(p["corridor"])); keep=set()
    for plot in p["plots"]:
        if plot["age"] not in ages: continue
        free|=set(cells(plot["box"]))
        for s in plot["slots"]:
            m=data["machines"][s["key"]]; b=s["box"]
            if not m.get("open"): free-=set(cells(b))
            n=m.get("front_air",0)
            if n: keep|=set(cells([b[3]+1,1,b[2],b[3]+n,1,b[5]] if s["front"]=="east" else [b[0]-n,1,b[2],b[0]-1,1,b[5]]))
    light={}
    def put(spot):
        light[spot]=torch; line=deque([spot])
        while line:
            x,z=line.popleft(); v=light[x,z]-1
            for n in ((x+1,z),(x-1,z),(x,z+1),(x,z-1)):
                if n in free and light.get(n,0)<v: light[n]=v; line.append(n)
    out=[]; step=torch-safe
    grid=sorted(c for c in free-keep if c[0]%step==3 and c[1]%step==3)
    for spot in grid: out.append(spot); put(spot)
    for spot in sorted(free):
        if light.get(spot,0)>=safe: continue
        if spot in keep: spot=next((c for d in range(1,step+1) for c in sorted(free-keep) if abs(c[0]-spot[0])+abs(c[1]-spot[1])==d),None)
        if spot: out.append(spot); put(spot)
    return out,{c:light.get(c,0) for c in free}


def cable(volts,blocks,amps=1,data=None):
    """The cables that carry volts over this way, the least loss first. arrives is the share of the energy that comes out."""
    data=data or facts(); tiers=data["tiers"]; out=[]
    for c in data["cables"]["list"]:
        size=next((s for s in data["cables"]["sizes"] if s*c["amps"]>=amps),None)
        if tiers[c["tier"]]<volts or size is None: continue
        out.append(dict(cable=c["name"],tier=c["tier"],size=size,arrives=max(0,volts-c["loss"]*blocks)/volts))
    return sorted(out,key=lambda c:(-c["arrives"],tiers[c["tier"]],c["size"]))

def far(volts,loss,share): return int(volts*share/loss+1e-9) if loss else math.inf

def way(p,port):
    """Blocks of cable from the power house to a port of the power lane."""
    lane=next(l for l in p["lanes"] if l["id"]=="power"); home=next(b for b in lane["branches"] if b["plot"]=="power"); b=next(b for b in lane["branches"]+lane["gates"] if tuple(b["port"])==tuple(port))
    return abs(b["port"][0]-home["port"][0])+1+len(b["cells"])+len(home["cells"])

def power(p,age,data=None):
    """For each hall with electric machines: blocks of cable from the power house, and the lowest voltage whose loss is small enough. More than the tier of the age means a transformer at both ends."""
    data=data or facts(); tiers=data["tiers"]; names=list(tiers); ages=up_to(age,data); lane=next(l for l in p["lanes"] if l["id"]=="power"); ends={b["plot"]:b for b in lane["branches"]}; out=[]
    want=next((i for i,n in enumerate(names) if n.lower()==age),0)
    for plot in live(p,ages):
        if plot["id"]=="power" or plot["id"] not in ends or not any(s["age"] in ages and data["machines"][s["key"]].get("electric",True) for s in plot["slots"]): continue
        blocks=way(p,ends[plot["id"]]["port"])
        loss={n:blocks/tiers[n] for n in names[want:]}; fine=next((n for n in names[want:] if loss[n]<=p["rules"]["max_loss"]),None)
        out.append(dict(plot=plot["id"],label=plot["label"],blocks=blocks,own=names[want],own_loss=min(1,loss[names[want]]),run=fine,run_loss=loss.get(fine)))
    return sorted(out,key=lambda r:r["blocks"])


def channels(p,age="iv",data=None):
    """AE2 channels for each hall on the ME lane, by our estimate for each machine, and how many controller blocks in one straight line would carry them all."""
    data=data or facts(); f=data["ae2"]; ages=up_to(age,data); out={}
    for plot in live(p,ages):
        if "me" not in plot["services"]: continue
        n=sum((data["machines"][s["key"]].get("singles",0)*f["per_single"] or f["per_multiblock"]) for s in plot["slots"] if s["age"] in ages and data["machines"][s["key"]].get("electric",True))
        if n: out[plot["id"]]=n
    faces=sum(math.ceil(n/f["face"]) for n in out.values()); line=max(1,math.ceil((faces-2)/4))
    return dict(halls=out,total=sum(out.values()),cables=faces,controller=line,fits=line<=f["controller"],over={h:n for h,n in out.items() if n>f["dense"]})


def loads(p,age,players=1,data=None):
    """The chunks that have to stay loaded in an age, with the corridor between them, and whether the server lets that many."""
    data=data or facts(); ages=up_to(age,data); f=data["chunks"]; used=set(); xs=[]
    for plot in live(p,ages):
        for s in plot["slots"]:
            if s["age"] in ages: used|=set(map(tuple,s["way"]))
        xs+=[plot["box"][0]//CHUNK]
    used|={(x,0) for x in range(min(xs),max(xs)+1)}
    border=sorted(c for c in used if any(n not in used for n in ((c[0]+1,c[1]),(c[0]-1,c[1]),(c[0],c[1]+1),(c[0],c[1]-1))))
    return dict(chunks=sorted(used),border=border,count=len(used),allowed=f["loaded"]*players,fits=len(used)<=f["loaded"]*players)


def garden(p,data=None):
    """The same base in the personal dimension: on a platform high over flat ground, with the weather off and so without roofs. Blocks keep their
    places, 0 is the floor of the platform. A rail runs along every edge, and it moves out when the platform grows."""
    data=data or facts(); p=copy.deepcopy(p); p["site"]=dict(data["garden"])
    for q in p["plots"]: q["roofs"]=[]
    return p

def rail(chunks):
    """A ledge one block wide around a platform of whole chunks, with the rail on it. Outside, because some machines stand at the very edge."""
    floor=set(chunks); return {(x*CHUNK+i,z*CHUNK+k) for x,z in floor for i in range(-1,CHUNK+1) for k in range(-1,CHUNK+1) if (x+i//CHUNK,z+k//CHUNK) not in floor}


def order(p,data=None):
    """What to build, one step after the other: age by age, the ground and lanes first, then the machines we need, then the doubled ones."""
    data=data or facts(); ages=data["ages"]; out=[]; done=set(); lane_end={}; reach=None; floor=set(); covered=set(); fence=set()
    def step(age,do,plot,what,**k): out.append(dict(n=len(out)+1,age=age,do=do,plot=plot,what=what,**k))
    for age in ages[:ages.index(p["until"])+1]:
        now=sorted((q for q in p["plots"] if q["age"]==age or q["id"] in done),key=lambda q:q["build"]); new=[q for q in now if q["id"] not in done]
        if p.get("site") and not out: step(age,"site",None,f"In the menu of the portal: weather off, always day. A column of ladders from the ground at y {p['site']['ground']} to the floor at y {p['site']['floor']}, then the first chunk of the platform",floor=p["site"]["floor"],ground=p["site"]["ground"])
        if new: step(age,"claim",None,"Claim the chunks of "+", ".join(q["label"] for q in new)+", load the ones in use",chunks=sum(len(q["chunks"]) for q in new))
        xs=[x for q in now for x in (q["box"][0],q["box"][0]+CHUNK-1)]; span=[min(xs),max(xs)] if xs else None
        if span and (span!=reach or age==data["lanes"][0]["age"]):  # The corridor gets its roof together with the power spine.
            step(age,"corridor",None,f"Path and lamps of the corridor from x {span[0]} to {span[1]}"+(", with the roof" if data["lanes"][0]["age"] in up_to(age,data) and not p.get("site") else ""),span=span); reach=span
        for q in now:
            # Only the part of the hall that this age uses, from the corridor outward. The roof comes with the first electric machine below it.
            stand=[s for s in q["slots"] if s["age"]==age]; ground={tuple(c) for s in stand for c in s["way"]}-floor
            if ground: step(age,"ground",q["id"],f"{'Platform' if p.get('site') else 'Level the ground, floor'} and lamps, {len(ground)} chunks",chunks=sorted(ground)); floor|=ground
            sparks=[s for s in stand if data["machines"][s["key"]].get("electric",True) and not data["machines"][s["key"]].get("sky")]; under={tuple(c) for s in sparks for c in s["way"]}-covered
            if under and len(q["roofs"])==1: step(age,"roof",q["id"],f"Roof before any electric machine, {len(under)} chunks and one block further on the three sides away from the corridor, at height {q['roofs'][0][1]}",chunks=sorted(under)); covered|=under
            elif sparks and len(q["roofs"])>1:
                step(age,"roof",q["id"],"Roof over each machine",boxes=[r for s in sparks for r in q["roofs"] if meets(s["box"][:1]+[r[1]]+s["box"][2:4]+[r[4]]+s["box"][5:],r)])
        if p.get("site") and span:
            edge=rail(floor|{(x,0) for x in range(span[0]//CHUNK,span[1]//CHUNK+1)})
            if edge!=fence: step(age,"rail",None,f"Rail along the new edges, {len(edge-fence)} blocks, and take {len(fence-edge)} old ones away",put=sorted(edge-fence),take=sorted(fence-edge)); fence=edge
        for lane in p["lanes"]:
            if ages.index(lane["age"])>ages.index(age): continue
            ends=[(b["port"][0],b["plot"]) for b in lane["branches"] if any(q["id"]==b["plot"] for q in now)]; fresh=[n for _,n in ends if (lane["id"],n) not in lane_end]
            if len(ends)<2 or not fresh: continue
            for n in fresh: lane_end[lane["id"],n]=True
            step(age,"lane",None,f"{lane['label']}: main from x {min(ends)[0]} to {max(ends)[0]}, {sum(b['plot'] in fresh for b in lane['gates'])} more gates, branches to {', '.join(fresh)}",lane=lane["id"])
        for first in (True,False):
            for q in now:
                these=[s for s in q["slots"] if s["age"]==age and s["need"]==first]
                for key in dict.fromkeys(s["key"] for s in these):
                    boxes=[s["box"] for s in these if s["key"]==key]; step(age,"machine",q["id"],f"{len(boxes)} x {data['machines'][key]['name']}"+("" if first else ", more than we need"),key=key,boxes=boxes)
        done|={q["id"] for q in new}
    return out


def corner(at): return at[0]//CHUNK*CHUNK,at[1],at[2]//CHUNK*CHUNK
def labels(p,world,at,dim="overworld",machines=False):
    """Labels in the form that office.label and the base map take, and the chunks for the map. at is any block of the first corridor chunk, its y is the floor."""
    ox,oy,oz=corner(at); out=[]; put=lambda text,kind,b,note="": out.append(dict(world=world,dim=dim,text=text[:80],kind=kind,at=[b[0]+ox,b[1]+oy,b[2]+oz],to=[b[3]+ox,b[4]+oy,b[5]+oz],note=note))
    put("Main corridor","area",p["corridor"])
    for q in p["plots"]:
        put(q["label"],"area",q["box"],f"Needed in {q['age']}")
        if q.get("spare"): put("Spare: "+q["label"],"area",q["spare"],"Keep free")
        if machines:
            for s in q["slots"]: put(s["name"],"machine",s["box"],f"{s['age']}, front {s['front']}")
    for l in p["lanes"]: put(l["label"],"line",[0,l["y"],l["z"],p["length"]-1,l["y"],l["z"]])
    chunk=sorted({(x+ox//CHUNK,z+oz//CHUNK) for q in p["plots"] for x,z in q["chunks"]+q.get("spare_chunks",[])}|{(x+ox//CHUNK,oz//CHUNK) for x in range(p["length"]//CHUNK)})
    return dict(labels=out,chunks=chunk)


SIGNS="ABCDEFGHIJKLMNOPQRSTUVWXYZ"; LANES="123456789abcdefghijklmnopqrstuvwxyz"
def chart(p):
    """One sign for each chunk. Small letters are the spare plots."""
    sign={}
    for q,s in zip(p["plots"],SIGNS):
        for c in q["chunks"]: sign[c]=s
        for c in q.get("spare_chunks",[]): sign[c]=s.lower()
    zs=[c[1] for c in sign]; rows=["north, one sign is a chunk of 16 blocks"]
    for z in range(min(zs+[0]),max(zs+[0])+1): rows.append(f"{z:4} "+" ".join("=" if z==0 else sign.get((x,z),".") for x in range(p["length"]//CHUNK)))
    for q,s in zip(p["plots"],SIGNS): rows.append(f"{s} {q['label']:<42} {q['age']:<6} {q['box'][3]-q['box'][0]+1}x{q['box'][5]-q['box'][2]+1} blocks, {len(q['slots'])} places, {', '.join(q['services'])}")
    return "\n".join(rows)

def closeup(p,name):
    q=next((q for q in p["plots"] if q["id"]==name),None)
    if not q: raise ValueError("Halls are "+", ".join(q["id"] for q in p["plots"]))
    x1,_,z1,x2,_,z2=q["box"]; sign={}; legend=[]; keys=list(dict.fromkeys(s["key"] for s in q["slots"]))
    for s in q["slots"]:
        for c in cells(s["box"]): sign[c]=SIGNS[keys.index(s["key"])]
        b=s["box"]; sign[(b[3] if s["front"]=="east" else b[0],(b[2]+b[5])//2)]=">" if s["front"]=="east" else "<"
    for l in p["lanes"]:
        for b in l["branches"]+l["gates"]:
            if b["plot"]==name: sign[b["port"][0],b["port"][2]]=LANES[[k["id"] for k in p["lanes"]].index(l["id"])]
    rows=["".join(sign.get((x,z),".") for x in range(x1,x2+1)) for z in range(z1,z2+1)]
    legend=[f"{SIGNS[i]} {next(s['name'] for s in q['slots'] if s['key']==k)}" for i,k in enumerate(keys)]+["< > the front, digits and small letters are ports: "+", ".join(f"{LANES[i]} {l['id']}" for i,l in enumerate(p["lanes"]))]
    return "\n".join([f"{q['label']}, x {x1} to {x2}, z {z1} to {z2}, corridor in the {'south' if q['side']=='north' else 'north'}"]+rows+legend)

def svg(p,scale=2):
    boxes=[q["box"] for q in p["plots"]]+[q["spare"] for q in p["plots"] if q.get("spare")]; z1=min(b[2] for b in boxes); z2=max(b[5] for b in boxes); w,h=p["length"]*scale,(z2-z1+1)*scale; out=[]
    def rect(b,style,title): out.append(f'<rect x="{b[0]*scale}" y="{(b[2]-z1)*scale}" width="{(b[3]-b[0]+1)*scale}" height="{(b[5]-b[2]+1)*scale}" {style}><title>{escape(title)}</title></rect>')
    for q in p["plots"]:
        if q.get("spare"): rect(q["spare"],'fill="none" stroke="#4a5560" stroke-dasharray="4 3"',"Spare: "+q["label"])
        rect(q["box"],f'fill="{"#26303a" if q["reserve"] else "#24402c" if q["farm"] else "#1f2d3a"}" stroke="#8aa0b0"',f"{q['label']}, {q['age']}")
        for s in q["slots"]: rect(s["box"],f'fill="{"#7ec38a" if s["need"] else "#4d7a58"}"',f"{s['name']}, {s['age']}, front {s['front']}")
    rect(p["corridor"],'fill="#3a3324" stroke="#c9a86a"',"Main corridor")
    colors="#e0b040 #a07a20 #d0d0d0 #4aa0e0 #c06030 #c0c060 #a060d0 #60c0b0 #e0e0ff #70d070 #a0e040 #7080ff #ffff60 #909090 #e080c0 #f0c0a0".split()
    for l,c in zip(p["lanes"],colors): rect([0,0,l["z"],p["length"]-1,0,l["z"]],f'fill="{c}"',l["label"])
    for q in p["plots"]: out.append(f'<text x="{(q["box"][0]+2)*scale}" y="{(q["box"][2]-z1+7)*scale}" fill="#e8f0f4" font-family="sans-serif" font-size="{min(5,(q["box"][3]-q["box"][0]-3)/len(q["label"])*1.8)*scale:.1f}">{escape(q["label"])}</text>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}"><rect width="{w}" height="{h}" fill="#10181e"/>'+"".join(out)+"</svg>"


def main(args):
    opts=dict(until="iv",factor=None,players=1,garden=False); at=(0,64,0); counts={}; words=[]; args=list(args)
    while args:
        a=args.pop(0)
        if a=="--until": opts["until"]=args.pop(0)
        elif a=="--factor": opts["factor"]=float(args.pop(0))
        elif a=="--players": opts["players"]=int(args.pop(0))
        elif a=="--garden": opts["garden"]=True
        elif a=="--at": at=tuple(int(args.pop(0)) for _ in range(3))
        elif a=="--count":
            while args and "=" in args[0]: k,v=args.pop(0).split("="); counts[k]=float(v)
        else: words.append(a)
    do,rest=(words or ["help"])[0],words[1:]
    if do=="help": print(__doc__); return 0
    data=facts(); p=plan(opts["until"],opts["factor"],counts,data); p=garden(p,data) if opts["garden"] else p; age=rest[0] if rest else p["until"]
    if do in ("power","smog","load") and age not in data["ages"]: raise ValueError("Ages are "+", ".join(data["ages"]))
    if do=="map": print(chart(p))
    elif do=="hall": print(closeup(p,rest[0] if rest else "power"))
    elif do=="svg":
        if not rest: raise ValueError("Say which file to write")
        Path(rest[0]).write_text(svg(p),encoding="utf-8"); print("Wrote",rest[0])
    elif do=="order":
        for s in order(p,data): print(f"{s['n']:3} {s['age']:<5} {s['do']:<8} {s['plot'] or '':<10} {s['what']}")
    elif do=="check":
        bad=check(p,data); print("\n".join(bad) or "Nothing wrong: no overlaps, all lanes joined and apart, all faces free, roofs whole, plants safe"); return 1 if bad else 0
    elif do=="power":
        for r in power(p,age,data): print(f"{r['label']:<42} {r['blocks']:4} blocks, {r['own']} loses {r['own_loss']:.0%}, run at {r['run']} and lose {r['run_loss']:.1%}")
        c=channels(p,age,data); print(f"ME: {c['total']} channels, {c['cables']} dense cables, controller of {c['controller']} in a line, too many for one dense cable: {c['over'] or 'none'}")
    elif do=="smog":
        dirt=pollution(p,age,data=data); f=data["pollution"]
        for q in p["plots"]: n=max(dirt.get(c,0) for c in q["chunks"]); print(f"{q['label']:<42} {n:>10,} {'sour rain' if n>f['sour_rain'] else 'kills plants' if n>f['plants'] else 'poison' if n>f['poison'] else 'smog' if n>f['smog'] else 'fine'}")
    elif do=="load": l=loads(p,age,opts["players"],data); print(f"{l['count']} chunks, {l['allowed']} allowed for {opts['players']} players\n{l['chunks']}\nborder {l['border']}")
    elif do=="labels": print(json.dumps(labels(p,"World",at)))
    elif do=="json": print(json.dumps(p))
    else: raise ValueError("Unknown word, try help")
    return 0

if __name__=="__main__":
    try: sys.exit(main(sys.argv[1:]))
    except ValueError as e: sys.exit(str(e))
