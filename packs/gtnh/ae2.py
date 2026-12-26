"""Plans and checks AE2 networks with channels on. Facts of each version are data in ae2.json, the logic is the same for both.

    python packs/gtnh/ae2.py rules | base | check | order | power | hall smelting | core | demo | support
    Options: --version modern|gtnh  --until iv  --all-main  (no subnets, everything in one network)

The plan is a set of blocks and parts. route() counts channels on it with the rule of the mod, so a plan is proven on the built thing and not on the idea of it.
Coordinates are those of base.py: x east, z south, y=0 the floor. Nothing here talks to the game."""
import heapq,json,math,sys
from collections import Counter,deque
from itertools import count
from pathlib import Path

HERE=Path(__file__).parent
SIDES={"east":(1,0,0),"west":(-1,0,0),"up":(0,1,0),"down":(0,-1,0),"south":(0,0,1),"north":(0,0,-1)}
BACK={"east":"west","west":"east","up":"down","down":"up","south":"north","north":"south"}
MIX="fluix"

def facts(version="modern",path=HERE/"ae2.json"):
    data=json.loads(Path(path).read_text(encoding="utf-8"))
    if version not in data["versions"]: raise ValueError("Versions are "+", ".join(data["versions"]))
    return dict(data["versions"][version],version=version,colors=data["colors"],rules=data["rules"],plan=data["plan"],commands=data["commands"])
def step(c,side): d=SIDES[side]; return c[0]+d[0],c[1]+d[1],c[2]+d[2]
def around(c): return [(s,step(c,s)) for s in SIDES]
def far(a,b): return abs(a[0]-b[0])+abs(a[1]-b[1])+abs(a[2]-b[2])
def side_of(a,b): return next(s for s,n in around(a) if n==b)
def box_cells(b): return {(x,y,z) for x in range(b[0],b[3]+1) for y in range(b[1],b[4]+1) for z in range(b[2],b[5]+1)}


# The controller

def crosses(shape):
    """Blocks with controller blocks on both sides in two or three directions."""
    shape=set(shape); return sorted(c for c in shape if sum(step(c,a) in shape and step(c,b) in shape for a,b in (("east","west"),("up","down"),("south","north")))>1)

def bodies(cells):
    left,out=set(cells),[]
    while left:
        line=[left.pop()]; body=set(line)
        while line:
            for _,n in around(line.pop()):
                if n in left: left.remove(n); body.add(n); line.append(n)
        out.append(body)
    return out

def shape_errors(shape,size=7):
    shape=set(shape); bad=[]
    if not shape: return bad
    if len(bodies(shape))>1: bad.append(("controller_split",f"The controller is in {len(bodies(shape))} pieces"))
    long=[max(c[i] for c in shape)-min(c[i] for c in shape)+1 for i in range(3)]
    if max(long)>size: bad.append(("controller_size",f"The controller is {'x'.join(map(str,long))}, more than {size} is not allowed"))
    if crosses(shape): bad.append(("controller_cross",f"The controller has a cross at {crosses(shape)[0]}"))
    return bad

def outlets(shape):
    """Cells beside the controller that touch exactly one block of it. A cable there uses one face and no second one by accident."""
    shape=set(shape); near=Counter(n for c in shape for _,n in around(c) if n not in shape)
    return sorted(c for c,n in near.items() if n==1)

def controller(faces,size=7,spare=0):
    """The smallest shape we find with that many usable faces, from (0,0,0). First a line, then arms, always by the rules."""
    want=faces+spare; shape=[(0,0,0)]
    while len(outlets(shape))<want and len(shape)<size: shape.append((len(shape),0,0))
    body=set(shape); near=Counter(n for c in body for _,n in around(c) if n not in body); free=sum(k==1 for k in near.values())
    low,high=[[pick(c[i] for c in body) for i in range(3)] for pick in (min,max)]
    while free<want:
        best=None
        for c,k in near.items():
            if any(max(high[i],c[i])-min(low[i],c[i])>=size for i in range(3)): continue
            gain=(-1 if k==1 else 0)+sum(1 if not near.get(n) else -1 if near[n]==1 else 0 for _,n in around(c) if n not in body)
            rank=gain,-far(c,(3,0,0)),c
            if gain<0 or best and rank<=best: continue
            part={n for _,n in around(c) if n in body}|{c}; new=body|{c}   # Only the new block and its neighbours can become a cross.
            if any(sum(step(p,s) in new and step(p,BACK[s]) in new for s in ("east","up","south"))>1 for p in part): continue
            best=rank
        if best is None: raise ValueError(f"No controller of {size} blocks has {want} free faces. Use a second network")
        c=best[2]; shape.append(c); body.add(c); del near[c]; free+=best[0]; low=[min(low[i],c[i]) for i in range(3)]; high=[max(high[i],c[i]) for i in range(3)]
        for _,n in around(c):
            if n not in body: near[n]+=1
    return shape


# What stands in the world

class World:
    """blocks: place -> kind, color, net, parts {side: part}. links are the joints that the plan wants."""
    def __init__(self,version="modern",mode="default",data=None):
        self.f=data or facts(version); self.k=self.f["kinds"]; self.factor=self.f["channels"]["modes"][mode]; self.blocks={}; self.links=set()
    def put(self,at,kind,net,color=MIX,**more):
        at=tuple(at)
        if at in self.blocks: raise ValueError(f"{at} is taken by {self.blocks[at]['kind']} of {self.blocks[at]['net']}")
        if kind not in self.k: raise ValueError(f"Unknown kind {kind}")
        if color not in self.f["colors"]: raise ValueError(f"Unknown colour {color}")
        self.blocks[at]=dict(kind=kind,net=net,color=color,parts={},**more); return at
    def part(self,at,side,kind,**more):
        b=self.blocks[tuple(at)]
        if side in b["parts"]: raise ValueError(f"The {side} side of {at} is taken")
        b["parts"][side]=dict(kind=kind,**more)
    def link(self,a,b): self.links.add(frozenset((a,b)))
    def cable(self,at): return self.k[self.blocks[at]["kind"]].get("cable",False)
    def limit(self,kind): return math.inf if not self.factor else self.f["channels"]["dense" if self.k[kind].get("dense") else "normal"]*self.factor
    def open(self,at,side):
        b=self.blocks[at]
        if side in b["parts"] or b["kind"]=="controller" and self.f["version"]=="gtnh" and at in self.dead(): return False
        return b.get("front") in (None,side)
    def dead(self): return set(crosses(c for c,b in self.blocks.items() if b["kind"]=="controller"))
    def joined(self,a,side):
        """The block that a joins on this side, by itself, whether the plan wants it or not."""
        b=step(a,side)
        if b not in self.blocks or not self.open(a,side) or not self.open(b,BACK[side]): return None
        one,two=(self.blocks[c]["color"] if self.cable(c) else MIX for c in (a,b))
        return b if one==two or MIX in (one,two) else None

def separate(w):
    """Anchors on every joint that the plan does not want. Two whole blocks cannot be kept apart like that, check() finds them."""
    n=0
    for a in list(w.blocks):
        for s in SIDES:
            b=w.joined(a,s)
            if not b or frozenset((a,b)) in w.links: continue
            kinds={w.blocks[a]["kind"],w.blocks[b]["kind"]}
            if len(kinds)==1 and kinds&{"controller","cpu"}: continue
            if w.cable(a): w.part(a,s,"anchor"); n+=1
            elif w.cable(b): w.part(b,BACK[s],"anchor"); n+=1
    return n


# Channels, the way the mod counts them

def graph(w,tunnels=()):
    """Nodes: ('b',place) a block, ('p',place,side) a part, ('o',place,side) the outer end of a tunnel."""
    g={("b",c):[] for c in w.blocks}
    def tie(a,b): g[a].append(b); g[b].append(a)
    dead=w.dead() if w.f["version"]=="gtnh" else ()
    for c,b in w.blocks.items():
        for s in ("east","up","south"):
            if c in dead: break
            n=w.joined(c,s)
            if n: tie(("b",c),("b",n))
        for s,p in b["parts"].items():
            if p["kind"] in ("anchor","fiber"): continue
            g[("p",c,s)]=[]; tie(("b",c),("p",c,s))
            if p["kind"]=="p2p": g[("o",c,s)]=[]
    for n in list(g):
        if n[0]!="o": continue
        t=step(n[1],n[2])
        if t in w.blocks and w.open(t,BACK[n[2]]): tie(n,("b",t))
    for a,b in tunnels: tie(a,b)
    return g

def grids(g):
    out=[]; seen=set()
    for n in g:
        if n in seen: continue
        seen.add(n); line=[n]; grid={n}
        while line:
            for m in g[line.pop()]:
                if m not in seen: seen.add(m); grid.add(m); line.append(m)
        out.append(grid)
    return out

def kind_of(w,n): return w.blocks[n[1]]["kind"] if n[0]=="b" else "p2p" if n[0]=="o" else w.blocks[n[1]]["parts"][n[2]]["kind"]
def wants(w,n): return n[0]!="o" and w.k[kind_of(w,n)].get("channel",False)

def channels(w,g,grid):
    """One network: which devices get a channel and how many run through each node. Shortest way over devices, then normal, then dense cable, and no second way when it is full."""
    roots=[n for n in grid if kind_of(w,n)=="controller"]; need=[n for n in grid if wants(w,n)]; body={}
    for i,b in enumerate(bodies({n[1] for n in grid if n[0]=="b" and kind_of(w,n)=="cpu"})):
        for c in b: body["b",c]=i
    bad=[]
    if not roots:
        n=len([m for m in need if m not in body])+len(set(body.values())); ok=n<=(w.f["channels"]["adhoc"]*w.factor or math.inf)
        return dict(got=set(need) if ok else set(),use={},parent={},state="adhoc" if ok else "adhoc_full",need=need,count=n)
    if shape_errors([n[1] for n in roots],w.f["controller"]["size"]): return dict(got=set(),use={},parent={},state="conflict",need=need,count=0)
    dense=lambda n: n[0]=="o" or w.k[kind_of(w,n)].get("dense",False)
    limit=lambda n: w.limit("dense") if n[0]=="o" else w.limit(kind_of(w,n))
    lines=[deque(),deque(),deque()]; parent={}; seen=set(roots); use=Counter(); got=set(); served=set()
    def ways(n):
        while n is not None: yield n; n=parent[n]
    def visit(n,frm,q):
        seen.add(n); parent[n]=frm
        if wants(w,n) and body.get(n) not in served:
            way=list(ways(n)); nest=kind_of(w,n)=="p2p" and any(m[0]=="o" for m in way)
            if not nest and all(use[m]<limit(m) for m in way):
                for m in way: use[m]+=1
                got.add(n)
                if n in body: served.add(body[n])
        lines[max(q,0 if dense(n) else 1 if w.k[kind_of(w,n)].get("cable") else 2)].append(n)
    for r in roots:
        for n in g[r]:
            if n not in seen: visit(n,None,0)
    for q in range(3):
        while lines[q]:
            n=lines[q].popleft()
            for m in g[n]:
                if m not in seen: visit(m,n,q)
    got|={n for n in need if body.get(n) in served}
    return dict(got=got,use=dict(use),parent=parent,state="online",need=need,count=sum(1 for n in got if n not in body)+len(served))

def route(w):
    """All networks of the world. ME tunnels only pass channels when both ends are up in their own network, so there are two rounds."""
    first=graph(w); up={}; ends={}
    for i,grid in enumerate(grids(first)):
        r=channels(w,first,grid)
        for n in r["got"]:
            if n[0]=="p" and kind_of(w,n)=="p2p": up[n]=i
    for n,where in up.items():
        p=w.blocks[n[1]]["parts"][n[2]]; ends.setdefault((where,p["freq"]),([],[]))[bool(p.get("out"))].append(("o",*n[1:]))
    pairs=[(i,o) for ins,outs in ends.values() for i in ins for o in outs]; g=graph(w,pairs); out=[]
    for grid in grids(g): out.append(dict(channels(w,g,grid),grid=grid,nets=sorted({w.blocks[n[1]]["net"] for n in grid if n[0]!="o"})))
    return dict(graph=g,nets=out,pairs=pairs)

def cables(w,r=None):
    """Every cable with the channels in it and its limit, the fullest first."""
    r=r or route(w); return sorted(((x["use"].get(n,0),w.limit(kind_of(w,n)),n[1],w.blocks[n[1]]["net"]) for x in r["nets"] for n in x["grid"] if n[0]=="b" and w.cable(n[1])),key=lambda t:(-t[0]/t[1],-t[0],t[2]))


# Power

def idle(w,grid,r):
    """AE each tick of one network at rest, with the channels that run through its nodes."""
    ae=0
    for n in grid:
        if n[0]=="o": continue
        ae+=w.k[kind_of(w,n)].get("ae",0)
        if n[0]=="b" and kind_of(w,n)=="drive": ae+=sum(w.f["cells"][c["type"]]["sizes"][c["size"]][2] for c in w.blocks[n[1]].get("cells",[]))
    return (ae+sum(r["use"].values())*w.f["channels"]["power_per_channel"])*w.f["power"]["usage"]

def store(w,grid):
    p=w.f["power"]; kinds=Counter(kind_of(w,n) for n in grid if n[0]=="b")
    return kinds["controller"]*w.f["controller"]["stores"]+kinds["energy_cell"]*p["energy_cell"]+len(grid)*p["node_buffer"]

def power(w,r=None):
    """Groups of networks that share power through quartz fibre: need and feed in EU/t, and the store in AE."""
    r=r or route(w); home={n:i for i,x in enumerate(r["nets"]) for n in x["grid"]}; root=list(range(len(r["nets"])))
    def top(i):
        while root[i]!=i: i=root[i]
        return i
    for c,b in w.blocks.items():
        for s,p in b["parts"].items():
            t=step(c,s)
            if p["kind"]=="fiber" and t in w.blocks and w.open(t,BACK[s]): root[top(home["b",c])]=top(home["b",t])
    out={}
    for i,x in enumerate(r["nets"]):
        o=out.setdefault(top(i),dict(nets=[],grids=[],need=0,feed=0,store=0)); o["nets"]+=x["nets"]; o["grids"].append(i)
        o["need"]+=idle(w,x["grid"],x)/w.f["power"]["ae_per_eu"]; o["store"]+=store(w,x["grid"])
        o["feed"]+=sum(w.blocks[n[1]].get("eu",0) for n in x["grid"] if n[0]=="b")
    return list(out.values())


# The checker

def check(w,r=None):
    """Everything that is wrong, as (code, sentence). An empty list means that all devices have power and a channel."""
    r=r or route(w); bad=[]; home={n:i for i,x in enumerate(r["nets"]) for n in x["grid"]}; pieces=Counter()
    say=lambda n: f"{kind_of(w,n)} at {n[1]}"+(f" {n[2]}" if len(n)>2 else "")
    for x in r["nets"]:
        name=" and ".join(x["nets"]); heart=[n[1] for n in x["grid"] if kind_of(w,n)=="controller"]
        for net in x["nets"]: pieces[net]+=1
        if len(x["nets"])>1: bad.append(("joined",f"{name} are one network. A cable or a whole block joins them"))
        bad+=shape_errors(heart,w.f["controller"]["size"])
        lost=[n for n in x["need"] if n not in x["got"]]
        if x["state"]=="adhoc_full": bad.append(("adhoc_full",f"{name} has no controller and {x['count']} devices, so all of them are off"))
        elif x["state"]=="online" and lost:
            full=sorted({n for m in lost for n in line_up(x["parent"],m) if x["use"].get(n,0)>=(w.limit("dense") if n[0]=="o" else w.limit(kind_of(w,n)))},key=lambda n:len(list(line_up(x["parent"],n))))
            if full: bad.append(("full_cable",f"{say(full[0])} in {name} is full with {x['use'][full[0]]} channels, {len(lost)} devices stay without"))
        for n in lost: bad.append(("no_channel",f"{say(n)} in {name} has no channel"))
        # Controller blocks and CPU blocks count as one body, every other ring makes the way of the channels a matter of luck.
        tie={}
        for kind in ("controller","cpu"):
            for b in bodies({n[1] for n in x["grid"] if n[0]=="b" and kind_of(w,n)==kind}):
                first=min(b); tie.update({("b",c):("b",first) for c in b})
        root={}
        def top(n):
            while root.setdefault(n,n)!=n: n=root[n]
            return n
        for n in sorted(x["grid"]):
            for m in r["graph"][n]:
                if m<n: continue
                a,b=tie.get(n,n),tie.get(m,m)
                if a==b: continue
                if top(a)==top(b): bad.append(("loop",f"{name} has a ring at {say(n)} and {say(m)}"))
                else: root[top(a)]=top(b)
    for net,n in pieces.items():
        if n>1: bad.append(("split",f"{net} is in {n} pieces that do not meet"))
    for p in power(w,r):
        name=" and ".join(sorted(set(p["nets"])))
        if p["feed"]<=0: bad.append(("no_power",f"{name} has no power, neither an acceptor with a line nor a fibre"))
        elif p["feed"]<p["need"]: bad.append(("weak_power",f"{name} needs {p['need']:.0f} EU/t and gets {p['feed']:.0f}"))
    sees={}; ends={}
    for c,b in w.blocks.items():
        if b["parts"] and not w.cable(c): bad.append(("part_place",f"A part at {c} has no cable"))
        if len(b.get("cells",[]))>w.f["cells"]["slots"]: bad.append(("drive_full",f"The drive at {c} has {len(b['cells'])} cells, it holds {w.f['cells']['slots']}"))
        for s,p in b["parts"].items():
            if w.k[b["kind"]].get("dense") and p["kind"]!="anchor": bad.append(("part_place",f"{p['kind']} at {c} sits on dense cable, it needs a normal one"))
            t=step(c,s); other=w.blocks.get(t,{}).get("parts",{}).get(BACK[s])
            if p["kind"]=="storage_bus" and other and other["kind"]=="interface" and not other.get("stock"): sees.setdefault(home["b",c],set()).add(home["b",t])
            if p["kind"]=="p2p": ends.setdefault(p["freq"],[[],[]])[bool(p.get("out"))].append(c)
            if p["kind"]=="p2p" and not (t in w.blocks and w.open(t,BACK[s])): bad.append(("p2p",f"The tunnel {p['freq']} at {c} faces no cable or controller"))
            if p["kind"]=="fiber" and not (t in w.blocks and w.open(t,BACK[s])): bad.append(("fiber",f"The fibre at {c} faces nothing"))
    for f,(ins,outs) in ends.items():
        if len(ins)!=1 or not outs: bad.append(("p2p",f"Tunnel {f} has {len(ins)} inputs and {len(outs)} outputs"))
    done=set()
    def walk(i,way):
        if i in way:
            ring=way[way.index(i):]
            if frozenset(ring) not in done: done.add(frozenset(ring)); bad.append(("subnet_loop","Networks that see each other in a ring count items twice: "+" sees ".join("+".join(r["nets"][j]["nets"]) for j in ring+[i])))
            return
        for j in sees.get(i,()): walk(j,way+[i])
    for i in sees: walk(i,[])
    for b in bodies({c for c,v in w.blocks.items() if v["kind"]=="cpu"}):
        size=[max(c[i] for c in b)-min(c[i] for c in b)+1 for i in range(3)]
        if math.prod(size)!=len(b) or max(size)>w.f["cpu"]["max_side"]: bad.append(("cpu_shape",f"The CPU at {min(b)} is no solid box"))
        elif not any(w.blocks[c].get("unit") in w.f["cpu"]["storage"] for c in b): bad.append(("cpu_shape",f"The CPU at {min(b)} has no storage block"))
    return bad

def line_up(parent,n):
    while n is not None: yield n; n=parent.get(n)


# Laying cable

class Layer:
    """Finds ways for cables around machines. cost makes the plane under the roof the cheap one, so the floor stays free."""
    def __init__(self,world,bounds,solid=(),high=None):
        self.w=world; self.bounds=bounds; self.solid=set(solid); self.kept={}; self.high=high
    def free(self,c,own=None):
        b=self.bounds; return b[0]<=c[0]<=b[3] and b[1]<=c[1]<=b[4] and b[2]<=c[2]<=b[5] and c not in self.solid and c not in self.w.blocks and self.kept.get(c,own)==own
    def way(self,sources,goal,own=None,first=None):
        """New cells from beside a source to goal, and the source it leaves. Sources keep the sides that hold a part."""
        line=[]; came={}; cost={}; tick=count()
        def push(c,frm,so_far,level):
            price=so_far+(1 if self.high is None or level or c[1]==self.high else 2)
            if price<cost.get(c,1e9): cost[c]=price; came[c]=frm; heapq.heappush(line,(price+far(c,goal),next(tick),c))
        if goal in sources: return [],goal
        for s in sources:
            for side,n in around(s):
                if self.w.open(s,side) and self.free(n,own) and (first is None or n in first): push(n,s,0,side in ("up","down"))
        done=set()
        while line:
            _,_,c=heapq.heappop(line)
            if c in done: continue
            done.add(c)
            if c==goal:
                out=[c]
                while came[out[-1]] not in sources: out.append(came[out[-1]])
                return out[::-1],came[out[-1]]
            if len(done)>80000: break
            for side,n in around(c):
                if n not in sources and self.free(n,own): push(n,c,cost[c],side in ("up","down"))
        raise ValueError(f"No way for a cable to {goal}")
    def lay(self,sources,goal,kind,net,color,own=None,first=None):
        cells,start=self.way(sources,goal,own,first); last=start
        for c in cells: self.w.put(c,kind,net,color); self.w.link(last,c); last=c
        return cells
    def beside(self,goal,own=None):
        """The free cell nearest above a place, for the dense cable to end at."""
        x,y,z=goal; y=y if self.high is None else self.high; todo=sorted(((dx,dy,dz) for dx in range(-3,4) for dy in range(-3,4) for dz in range(-3,4) if (dx,dy,dz)!=(0,0,0) or self.high is not None),key=lambda d:(abs(d[0])+abs(d[1])+abs(d[2]),d))
        for d in todo:
            c=x+d[0],y+d[1],z+d[2]
            if self.free(c,own): return c
        raise ValueError(f"No room near {goal}")


def need(f,item): return 1 if f["kinds"][item["kind"]].get("channel") else 0

def bundle(items,start,limit,weight):
    """Groups of neighbours, each within the limit. The one nearest to the start begins a group."""
    left=list(items); out=[]
    while left:
        a=min(left,key=lambda i:(far(i["at"],start),i["at"])); left.remove(a); group=[a]; load=weight(a)
        while True:
            fits=[i for i in left if load+weight(i)<=limit]
            if not fits: break
            b=min(fits,key=lambda i:(min(far(i["at"],g["at"]) for g in group),i["at"])); left.remove(b); group.append(b); load+=weight(b)
        out.append(group)
    return out

def trunks(f,items,start,factor=1):
    """[[cluster of 8, ...] up to 32, ...]: one dense cable each, and one normal cable for each cluster."""
    ch=f["channels"]; small=[dict(at=g[0]["at"],items=g,n=sum(need(f,i) for i in g)) for g in bundle(items,start,ch["normal"]*factor,lambda i:need(f,i))]
    return bundle(small,start,ch["dense"]*factor,lambda s:s["n"])

def fit_out(lay,item,net,color):
    """Puts the device of a consumer on its cable cell."""
    w=lay.w; at,side=item["at"],item["face"]; k=w.k[item["kind"]]; more={n:item[n] for n in ("stock","cells","eu","freq","id","priority","filter") if n in item}
    if k.get("part"): w.part(at,side,item["kind"],**more); return
    spot=step(at,side)
    if item["kind"]=="cpu":
        for c,unit in item["units"].items(): w.put(c,"cpu",net,unit=unit,id=item["id"])
    else: w.put(spot,item["kind"],net,front=BACK[side] if k.get("block") else None,**more)
    w.link(at,spot)

def keep(lay,items):
    for i in items:
        lay.kept[i["at"]]=i["own"]
        if i["kind"]=="cpu":
            for c in i["units"]: lay.kept[c]="device"
        elif not lay.w.k[i["kind"]].get("part"): lay.kept[step(i["at"],i["face"])]="device"

def wire(lay,trunk,tree,net,color,exit=None):
    """One dense tree and its clusters. tree holds the dense cells that are there."""
    tree=set(tree)
    for cl in sorted(trunk,key=lambda c:min(far(c["at"],t) for t in tree)):
        own=cl["items"][0]["own"]; hub=lay.beside(cl["at"]); tree|=set(lay.lay(tree,hub,"dense",net,color,exit)); small=set()
        for i in sorted(cl["items"],key=lambda i:far(i["at"],hub)):
            small|=set(lay.lay(small or tree,i["at"],"glass",net,color,own))
            fit_out(lay,i,net,color)
    return tree

def tag(f,groups,net,serial):
    for t in groups:
        for cl in t:
            own=(net,next(serial))
            for i in cl["items"]: i["own"]=own


# Storage, crafting and patterns

def cell_room(f,sort,size,types):
    """How much one cell holds with so many types in it."""
    c=f["cells"][sort]; total,per,_=c["sizes"][size]
    if types>c["types"]: raise ValueError(f"A {sort} cell holds {c['types']} types")
    return max(0,(total-types*per)*c["per_byte"])

def storage(f,goods,size="64k",bulk=None,spare=1.5):
    """Cells and drives. goods: [{item, amount, fluid?}]. Bulk goes to filtered cells of its own, many types share the rest, fluids get fluid cells.
    A drive has one priority, so each class gets its own drives."""
    p=f["plan"]["priority"]; one=cell_room(f,"item",size,1); bulk=bulk or one/8; out=[]
    def add(kind,sort,n,types=None,names=(),filt=False):
        for _ in range(n): out.append(dict(group=kind,type=sort,size=size,priority=p[kind],filter=list(names) if filt else []))
    big=[g for g in goods if not g.get("fluid") and g["amount"]>=bulk]; small=[g for g in goods if not g.get("fluid") and g["amount"]<bulk]; wet=[g for g in goods if g.get("fluid")]
    for g in big: add("bulk","item",math.ceil(g["amount"]*spare/one),1,[g["item"]],True)
    def shared(sort,these):
        """Cells for many types: enough places for types and enough bytes, with every type present in one cell."""
        if not these: return 0
        c=f["cells"][sort]; n=math.ceil(len(these)*spare/c["types"])
        while n*c["sizes"][size][0]*c["per_byte"]<sum(g["amount"] for g in these)*spare+math.ceil(len(these)*spare)*c["sizes"][size][1]*c["per_byte"]: n+=1
        return n
    add("general","item",max(1,shared("item",small))); add("fluid","fluid",shared("fluid",wet)); add("overflow","item",1)
    drives=[]
    for kind in dict.fromkeys(c["group"] for c in out):
        these=[c for c in out if c["group"]==kind]; s=f["cells"]["slots"]
        drives+=[dict(group=kind,priority=p[kind],cells=these[i:i+s]) for i in range(0,len(these),s)]
    return drives

def job(f,recipes,item,amount):
    """Bytes and pushes of one craft with nothing in stock. recipes: item -> {out, in: {item: count}, fluids: {fluid: mB}}. A ring of recipes is an error."""
    c=f["cpu"]; steps=Counter(); total=[0,0]
    def ask(name,n,way):
        if name in way: raise ValueError("Recipes run in a ring: "+" > ".join(way+(name,)))
        total[0]+=n*c["bytes_per_item"]; total[1]+=1; r=recipes.get(name)
        if not r: return
        runs=math.ceil(n/r["out"]); steps[name]+=runs; total[0]+=runs
        for i,k in r.get("in",{}).items(): ask(i,k*runs,way+(name,))
        for i,k in r.get("fluids",{}).items(): total[0]+=k*runs/c["mb_per_byte"]; total[1]+=1
    ask(item,amount,()); return dict(bytes=math.ceil(total[0]+total[1]*c["node_bytes"]),runs=dict(steps),nodes=total[1])

def helpers(f,machines,ticks):
    """Co-processors that keep so many machines busy when one batch lasts so long. A CPU may push co + 1 batches in 4 ticks."""
    return max(0,math.ceil(f["cpu"]["ticks"]*machines/max(1,ticks))-1)

def cpu(f,bytes_needed,co=0,side=5,biggest=None):
    """The blocks of a crafting CPU as a solid box: {(x,y,z): unit}. Unused places are filled with plain units."""
    sizes=sorted(((n,b) for n,b in f["cpu"]["storage"].items() if biggest is None or b<=f["cpu"]["storage"][biggest]),key=lambda t:t[1])
    pick=next((n for n,b in sizes if b>=bytes_needed),None)
    units=[pick] if pick else [sizes[-1][0]]*math.ceil(bytes_needed/sizes[-1][1])
    for name,n in sorted(f["cpu"]["threads"].items(),key=lambda t:-t[1]):
        while co>=n: units.append(name); co-=n
    side=min(side,f["cpu"]["max_side"]); best=min(((x*y*z,max(x,y,z),(x,y,z)) for x in range(1,side+1) for y in range(1,min(3,side)+1) for z in range(1,side+1) if x*y*z>=len(units)),default=None)
    if not best: raise ValueError("That CPU is too large, split the job")
    x,y,z=best[2]; spots=[(a,b,c) for b in range(y) for a in range(x) for c in range(z)]
    return dict(zip(spots,units+["unit"]*(len(spots)-len(units))))

def alone(recipes,endless=(),dear=None):
    """Side products that a pattern must not promise. AE2 plans with them before they exist: water out of nitric acid went into the hydrogen for that very acid,
    and the job stood still for ever. A side product stays promised when nothing on the way to it needs it. recipes as in patterns. Gives {name of the recipe: [goods]}."""
    dear=dear or {}; takes={}; sides=[]; made=set()
    goes=[set(r.get("in",{}))|set(r.get("fluids",{})) for r in recipes]; main=[]
    for r,into in zip(recipes,goes):
        outs=[*r.get("out",{}),*r.get("fluid_out",{})]; own=r.get("product") or next(iter(outs),None); main.append(own); made.add(own)
        takes.setdefault(own,set()).update(into); sides+=[(len(main)-1,n) for n in outs if n!=own]
    def leads(start,goal):
        todo,seen=list(start),set(start)
        while todo:
            n=todo.pop()
            if n==goal: return True
            new=takes.get(n,set())-seen; seen|=new; todo+=new
        return False
    out={}
    for i,n in sorted(sides,key=lambda t:(t[1] in made,-dear.get(t[1],0),recipes[t[0]]["name"],t[1])):  # What comes in no other way first, then what is dear.
        if n in endless or leads(goes[i],n): out.setdefault(recipes[i]["name"],[]).append(n)
        else: takes.setdefault(n,set()).update(goes[i])
    return {k:sorted(v) for k,v in out.items()}

def patterns(f,groups,others=()):
    """Processing patterns. groups: [{machine, count, slots, tank, recipes: [{name, in, fluids, out, fluid_out, chance, keep, circuit, ticks}]}].
    One host for each group of equal machines with the same circuit. The circuit and all that is not used up stay in the machine. A result by chance is never promised, or the job would wait for ever.
    Neither is a side product that the same chain needs first, see alone. others: recipes that already stand in the network. drop holds the wishes for the command ae_pattern."""
    p=f["patterns"]; out=[]; drop=alone([r for g in groups for r in g["recipes"]]+list(others),p.get("endless",()))
    for g in groups:
        by={}
        for r in g["recipes"]: by.setdefault((r.get("circuit"),tuple(sorted(r.get("keep",())))),[]).append(r)
        if len(by)>g["count"]: raise ValueError(f"{g['machine']} needs {len(by)} machines, one for each circuit, and has {g['count']}")
        share=dict.fromkeys(by,1)
        for _ in range(g["count"]-len(by)): share[max(by,key=lambda k:sum(r.get("ticks",1) for r in by[k])/share[k])]+=1
        for (circuit,kept),rs in by.items():
            made=[]
            for r in rs:
                if not r.get("out") and not r.get("fluid_out"): raise ValueError(f"{r['name']} has no sure result, no pattern can wait for it")
                if len(r.get("in",{}))>g.get("slots",9): raise ValueError(f"{r['name']} has more inputs than {g['machine']} has slots")
                most=[64//n for n in r.get("in",{}).values()]+[g.get("tank",16000)//n for n in r.get("fluids",{}).values()]
                if not most or min(most)<1: raise ValueError(f"{r['name']} does not fit into {g['machine']}")
                times=min(most); no=drop.get(r["name"],[]); up=lambda d,no=(): {k:n*times for k,n in d.items() if k not in no}
                made.append(dict(name=r["name"],times=times,inputs=up(r.get("in",{})),fluids=up(r.get("fluids",{})),outputs=up(r.get("out",{}),no),fluid_outputs=up(r.get("fluid_out",{}),no),drop=["-"+n for n in no],ticks=times*r.get("ticks",0),goes_back=sorted({*r.get("chance",{}),*no})))
            for i in range(0,len(made),p["per_host"]):
                these=made[i:i+p["per_host"]]
                out.append(dict(machine=g["machine"],count=share[circuit,kept],circuit=circuit,keep=list(kept),patterns=these,blocking=len(rs)>1,fluids=any(t["fluids"] for t in these),
                    why="Several recipes share the machine, blocking keeps them apart" if len(rs)>1 else "One recipe, so batches may queue up"))
    return out

def stock(f,items,recipes=None,keep=None):
    """What to hold ready: order when below keep, in batches of whole runs up to twice that. items: names or {name: keep}."""
    keep=keep or f["plan"]["keep"]; items=items if isinstance(items,dict) else dict.fromkeys(items,keep); rows=[]
    for name,low in items.items():
        out=(recipes or {}).get(name,{}).get("out",1); rows.append(dict(item=name,keep=low,order=math.ceil(low/out)*out))
    per=f["stock"]["per_device"]
    return dict(rows=rows,how=f["stock"]["how"],devices=math.ceil(len(rows)/per) if per else 0)


# The whole network

class Spot:
    """A place in the hall: u along the front, v away from the aisle, y up from the floor."""
    def __init__(self,at,face="west"): self.at=at; self.face=face
    def __call__(self,u,v,y): x,h,z=self.at; return (x+v if self.face=="west" else x-v),h+y,z+u
    def side(self,name):
        if name in ("up","down"): return name
        if name in ("u+","u-"): return "south" if name=="u+" else "north"
        return "east" if (name=="v+")==(self.face=="west") else "west"

ROWS=[(2,4,"v+"),(4,4,"v-"),(3,5,"down"),(3,3,"up")]
GOODS=[dict(item=f"bulk {i}",amount=200000) for i in range(6)]+[dict(item=f"part {i}",amount=2000) for i in range(300)]+[dict(item=f"fluid {i}",amount=500000,fluid=True) for i in range(20)]

def core(lay,spot,cpus_at,f,groups,serial,drives,cpus,eu,direct=(),maintainers=0):
    """The heart: controller, drives, terminals, CPUs, power. groups (net main) that go through tunnels get an input each at a controller face.
    direct trunks leave the controller as dense cable. Gives the carrier controller."""
    w=lay.w; heart=[spot(u,3,4) for u in range(3,10)]; n=len(groups)
    if n>28: raise ValueError(f"{n} trunks need more than the 28 tunnel places. Give some halls their own network, or build a second controller")
    for a,b in zip(heart,heart[1:]): w.link(a,b)
    for c in heart: w.put(c,"controller","main")
    items=[]; add=lambda at,face,kind,**k: items.append(dict(at=spot(*at),face=spot.side(face),kind=kind,**k))
    for i,d in enumerate(drives):
        if i>=28: raise ValueError("More than 28 drives, use larger cells")
        add((i%7*2,6,i//7*2),"v+","drive",cells=d["cells"],priority=d["priority"],id=f"drive {i+1} {d['group']}")
    add((1,4,0),"u-","acceptor",eu=eu,id="acceptor"); add((1,2,0),"u-","energy_cell",id="energy cell")
    for u,kind in ((4,"terminal"),(6,"pattern_terminal"),(8,"access_terminal")): add((u,1,1),"v-",kind,id=kind)
    if maintainers>4: raise ValueError("The core has room for 4 level maintainers, that is 20 items. Put more of them on the list of consumers")
    for i in range(maintainers): add((3+i%4*2,2,0),"v+","level_maintainer",id=f"maintainer {i+1}")
    for i,units in enumerate(cpus):
        size=[max(c[k] for c in units)+1 for k in range(3)]; u=sum(max(c[2] for c in q)+2 for q in cpus[:i])
        items.append(dict(at=cpus_at(u,1,size[1]),face="down",kind="cpu",units={cpus_at(u+c[2],1+c[0],c[1]):n for c,n in units.items()},id=f"cpu {i+1}"))
    home=trunks(f,items,spot(0,3,4)); tag(f,home,"core",serial); keep(lay,items)
    rows=[]; start=[]
    if n:
        for r in range(math.ceil(n/7)):
            v,y,side=ROWS[r]; cells=[spot(u,v,y) for u in range(9,2,-1)]; rows.append((cells,side))
            for c in cells: lay.kept[c]="row"
        lay.kept[spot(10,3,4)]="row"; lay.kept[spot(2,3,4)]="tap"
        hub=spot(12,3,4); w.put(hub,"controller","carrier"); start=[hub]
        run=lay.lay([hub],spot(10,3,4),"glass","carrier","white","row"); w.part(run[-1],spot.side("u-"),"fiber")
        for i,(cells,side) in enumerate(rows):
            lay.lay([hub],cells[0],"glass","carrier","white","row"); here=min(7,n-7*i)
            for a,b in zip(cells,cells[1:here]): w.put(b,"glass","carrier","white"); w.link(a,b)
            for c,g in zip(cells,groups[7*i:]): w.part(c,spot.side(side) if side not in ("up","down") else side,"p2p",freq=g["freq"])
    for i,t in enumerate(list(home)+[g["trunk"] for g in direct]):
        color=("light_gray","gray","brown")[i%3] if i<len(home) else direct[i-len(home)]["color"]
        first=lay.beside(t[0]["at"]) if i>=len(home) else None
        own="tap" if n and i==0 else None
        goal=spot(2,3,4) if own else first or lay.beside(t[0]["at"])
        cells=lay.lay(heart,goal,"dense","main",color,own)
        wire(lay,t,cells,"main",color)
    return start

COLORS="orange magenta light_blue yellow lime pink cyan purple blue green red black".split()

def default_core(f,data_goods=None,eu=None,jobs=((60000,3),(16000,1))):
    drives=storage(f,data_goods or GOODS); return drives,[cpu(f,b,co) for b,co in jobs]

def small(consumers,version="modern",at=(0,0,0),drives=None,cpus=None,eu=2048,style="auto",hold=(),f=None,solid=(),margin=12):
    """A network for a flat list of consumers: {id, at, face, kind, group?}. at is the cell of the cable, face the side of the machine.
    The core stands at the place at, 14 blocks along z and 9 along x, the CPUs behind it. style: direct, p2p, auto. hold: items to keep in stock."""
    f=f or facts(version); w=World(data=f); a,b=default_core(f); drives=a if drives is None else drives; cpus=b if cpus is None else cpus; serial=count(); items=[dict(i) for i in consumers]
    if len({(i["at"],i["face"]) for i in items})<len(items): raise ValueError("Two consumers share a side of the same cable")
    every=[i["at"] for i in items]+[at,(at[0]+18,at[1]+8,at[2]+13)]
    bounds=[min(c[k] for c in every)-(margin if k!=1 else 0) for k in range(3)]+[max(c[k] for c in every)+margin for k in range(3)]
    lay=Layer(w,bounds,{step(i["at"],i["face"]) for i in items if f["kinds"][i["kind"]].get("part")}|set(solid)); by={}
    for i in items: by.setdefault(i.get("group","all"),[]).append(i)
    groups=[]
    for name,these in by.items():
        for t in trunks(f,these,at): groups.append(dict(group=name,trunk=t,color=COLORS[len(groups)%len(COLORS)],freq=f"{name} {len(groups)+1}",net="main",n=sum(c["n"] for c in t)))
    if style=="auto": style="p2p" if len(groups)>6 else "direct"
    tag(f,[g["trunk"] for g in groups],"main",serial); keep(lay,items)
    start=core(lay,Spot(at),Spot((at[0]+11,at[1],at[2])),f,groups if style=="p2p" else [],serial,drives,cpus,eu,direct=groups if style=="direct" else [],maintainers=stock(f,hold)["devices"])
    if style=="p2p":
        # One dense carrier cable to all of them. Each end of a tunnel hangs on a short normal cable, 8 on each.
        tree=set(start)
        for g in groups:
            hub=lay.beside(g["trunk"][0]["at"]); tree|=set(lay.lay(tree,hub,"dense","carrier","white"))
            tail,side=next(((c,s) for d,c in around(hub) if lay.free(c) for s in SIDES if step(c,s)!=hub and lay.free(step(c,s))),(None,None))
            if not tail: raise ValueError(f"No room for the tunnel of {g['freq']}")
            w.put(tail,"glass","carrier","white"); w.link(hub,tail); w.part(tail,side,"p2p",freq=g["freq"],out=True)
            first=step(tail,side); w.put(first,"dense","main",g["color"]); wire(lay,g["trunk"],{first},"main",g["color"])
    anchors=separate(w)
    return dict(world=w,facts=f,trunks=groups,style=style,anchors=anchors,consumers=items)


def raise_heart(w,heart,solid=()):
    """A tower on one end of a controller that has no free face left. The cable that leaves there upwards goes on from the side of the tower. False if there is no room."""
    for c in sorted(heart,key=lambda c: (sum(n in heart for _,n in around(c)),[-v for v in c])):
        new=[(c[0],c[1]+i,c[2]) for i in range(1,w.f["controller"]["size"]-max(h[1] for h in heart)+min(h[1] for h in heart))]; old=w.blocks.get(new[0]) if new else None
        if not new or any(n in w.blocks or n in solid for n in new[1:]) or new[0] in solid: continue
        if old and (old["kind"]!="dense" or any(q["kind"]!="anchor" for q in old["parts"].values())): continue
        if shape_errors([*heart,*new],w.f["controller"]["size"]): continue
        w.blocks.pop(new[0],None)
        for n in new: w.put(n,"controller","main")
        for a,b in zip([c,*new],new): w.link(a,b)
        return True
    return False


def grow(p,name,at,style="open",solid=()):
    """One more hall on a network that stands: 32 devices on 4 normal cables, all on one dense cable from a free face of the controller.
    open: 31 providers and a drive for fluids. clean: 32 providers, the cables come through machine hulls in the wall. multi: 8 places with a provider and two ways back. line: 4 long places for assembly lines. big: 6 places for bodies 5 wide. ring: one fusion reactor."""
    w=p["world"]; f=p["facts"]; color=COLORS[len(p["trunks"])%len(COLORS)]; x,y,z=at[0],at[1]+1,at[2]; rows,wide,deep=dict(multi=(4,7,12),line=(4,7,15),big=(3,9,14),ring=(1,17,16)).get(style,(4,3,8))
    hearts=lambda: [c for c,b in w.blocks.items() if b["kind"]=="controller" and b["net"]=="main"]; spine=[(x+i,y,z-2) for i in range((rows-1)*wide+1)]
    def begin():
        every=[*w.blocks,spine[0],spine[-1]]; bounds=[min(c[k] for c in every)-(6 if k!=1 else 0) for k in range(3)]+[max(c[k] for c in every)+6 for k in range(3)]
        lay=Layer(w,bounds,set(solid)|set(spine[1:])); lay.lay(hearts(),spine[0],"dense","main",color); return lay
    try: lay=begin()
    except ValueError:  # Every face has its cable. A longer line is not allowed, but a tower on one end is.
        if not raise_heart(w,hearts(),set(solid)): raise
        lay=begin()
    for a,b in zip(spine,spine[1:]): w.put(b,"dense","main",color); w.link(a,b)
    for r in range(rows):
        u=x+r*wide; last=(u,y,z-2); first=(u,y,z-1); w.put(first,"hull" if style=="clean" else "glass","main",MIX if style=="clean" else color); w.link(last,first); last=first
        for d in range(deep):
            c=(u,y,z+d); w.put(c,"glass","main",color); w.link(last,c); last=c
            kind={"multi":{0:"provider",3:"interface",4:"interface"}.get(d%6),"line":None if d else "provider","ring":None if d else "provider","big":{0:"provider",3:"interface",4:"interface"}.get(d%7)}.get(style,"provider")
            if style=="open" and (r,d)==(3,7): kind="drive"
            if not kind: continue
            item=dict(id=f"{name}.{r*deep+d}",at=c,face="east",kind=kind,group=name,**(dict(cells=[dict(size="64k",type="fluid",priority=f["plan"]["priority"]["fluid"],filter=[])]*f["cells"]["slots"],priority=f["plan"]["priority"]["fluid"]) if kind=="drive" else {}))
            fit_out(lay,item,"main",color); p["consumers"].append(item)
    p["trunks"].append(dict(group=name,trunk=[],color=color,freq=name,net="main",n={"multi":24,"line":8,"big":18,"ring":8}.get(style,32))); p["anchors"]+=separate(w)
    return p


def hall_devices(plot,data,ages,passive,f):
    """One provider and two ways back for a multiblock, one device for each single machine, as many as base.channels counts. They hang behind the machine at y 2, more at y 1 and 3."""
    e=data["ae2"]; out=[]
    for n,s in enumerate(plot["slots"]):
        m=data["machines"][s["key"]]
        if s["age"] not in ages or not m.get("electric",True): continue
        b=s["box"]; back=(b[3]+1,"west") if s["front"]=="west" else (b[0]-1,"east"); singles=m.get("singles",0)*e["per_single"]; want=singles or e["per_multiblock"]; wide=b[5]-b[2]+1
        gap=2 if singles and wide>=2*singles-1 else 1; row=math.ceil(wide/gap)
        for i in range(want):
            y=(2,1,3)[i//row] if b[4]>1 else 1
            kind=("export_bus" if passive else "provider") if singles and not passive or not singles and i==0 else "import_bus"
            out.append(dict(id=f"{s['key']} {n+1}.{i+1}",at=(back[0],min(y,b[4]),b[2]+i%row*gap),face=back[1],kind=kind,group=plot["id"]))
    return out

def whole(until="iv",version="gtnh",all_main=False,base_plan=None,base_data=None,eu=16384,goods=None,cpus=None,hold=()):
    """The network of a base of base.py: the main controller in the storage hall, one carrier cable in the ME lane with a tunnel for each 32 channels,
    and an own network for the halls that run without orders."""
    import base
    data=base_data or base.facts(); p=base_plan or base.plan(until,data=data); f=facts(version); w=World(data=f); ages=base.up_to(until,data); serial=count(); lane=next(l for l in p["lanes"] if l["id"]=="me"); ends={b["plot"]:b for b in lane["branches"]}
    plots={q["id"]:q for q in p["plots"]}; home=plots["storage"]; heart=[s for s in home["slots"] if s["key"]=="me_core"]; if_cpu=[s for s in home["slots"] if s["key"]=="crafting_cpu"]
    if not heart or not if_cpu: raise ValueError("The base has no place for the ME core before EV")
    foreign={c for l in p["lanes"] if l["id"]!="me" for c in l["main"]+[c for b in l["branches"] for c in b["cells"]]}
    passive=set() if all_main else set(f["plan"]["passive_halls"]); groups=[]; halls={}
    def layer(q,skip=()):
        b=q["box"]; high=min(b[4]-1,lane["y"]-1); solid=set(foreign)
        for s in q["slots"]:
            if s["key"] not in skip: solid|=box_cells(s["box"][:4]+[s["box"][4]+1]+s["box"][5:])
        if len(q["roofs"])>1:
            for r in q["roofs"]: solid|=box_cells(r)
        return Layer(w,[b[0],1,b[2],b[3],high,b[5]],solid,high)
    for q in p["plots"]:
        if q["id"]=="storage" or q["id"] not in ends or q["age"] not in ages: continue
        items=hall_devices(q,data,ages,q["id"] in passive,f)
        if not items: continue
        lay=layer(q); x,_,z=ends[q["id"]]["port"]; inn="north" if q["side"]=="north" else "south"; d=SIDES[inn][2]; x0=q["box"][0]; hall=dict(plot=q,lay=lay,port=(x,lay.high,z),inn=inn,sub=None); halls[q["id"]]=hall
        if q["id"] in passive:
            net="sub "+q["id"]; pairs=[]; M=lambda i:(x0+2+2*i,4,z+d); N=lambda i:(x0+2+2*i,4,z+2*d); out=BACK[inn]
            main=[dict(id="look into "+net,at=M(0),face=inn,kind="storage_bus",priority=-20),dict(id="goods for "+net,at=M(1),face=inn,kind="interface",stock=True),dict(id="power for "+net,at=M(2),face=inn,kind="fiber")]
            inner=[dict(id="window",at=N(0),face=out,kind="interface"),dict(id="goods from main",at=N(1),face=out,kind="storage_bus")]
            some=storage(f,goods or GOODS[:4]+GOODS[6:106]+GOODS[-8:]); inner+=[dict(id=f"drive {i+1} {v['group']}",at=(x0+17+2*i,4,z+d),face=inn,kind="drive",cells=v["cells"],priority=v["priority"]) for i,v in enumerate(some)]
            # The fibre feeds the first cell of the small network, so that cell exists without a device.
            inner.append(dict(id="fibre end",at=N(2),face=None,kind="fibre end")); hall["sub"]=dict(net=net,items=items+inner); items=main
        these=trunks(f,items,hall["port"]); hall["groups"]=[dict(group=q["id"],trunk=t,color=COLORS[i%len(COLORS)],net="main",n=sum(c["n"] for c in t),freq=f"{q['id']} {i+1}") for i,t in enumerate(these)]
        tag(f,these,"main "+q["id"],serial); keep(lay,items); groups+=hall["groups"]
    s=heart[0]; b=s["box"]; spot=Spot((b[0] if s["front"]=="west" else b[3],1,b[2]),s["front"]); c=if_cpu[0]; cb=c["box"]
    lay=layer(home,("me_core","crafting_cpu")); drives,own=default_core(f,goods); at_home=core(lay,spot,Spot((cb[0] if c["front"]=="west" else cb[3],1,cb[2]),c["front"]),f,groups,serial,drives,cpus or own,eu,maintainers=stock(f,hold)["devices"])
    # The carrier: up from the core, along the lane, down at each hall.
    def branch(plot,high): return [k for k in reversed(ends[plot]["cells"]) if k[1]>=high or k[2]!=ends[plot]["port"][2]]
    x,_,z=ends["storage"]["port"]; lay.lay(at_home,(x,lay.high,z),"dense","carrier","white"); last=(x,lay.high,z)
    def chain(cells,frm):
        for k in cells:
            if k not in w.blocks: w.put(k,"dense","carrier","white"); w.link(frm,k)
            frm=k
        return frm
    top=chain([k for k in branch("storage",lay.high+1)]+[(x,lane["y"],lane["z"])],last)
    for way in (1,-1):
        xs=[h["port"][0] for h in halls.values() if (h["port"][0]-x)*way>0]
        if xs: chain([(i,lane["y"],lane["z"]) for i in range(x+way,(max(xs) if way>0 else min(xs))+way,way)],top)
    for name,h in halls.items():
        lay=h["lay"]; px,high,pz=h["port"]; d=SIDES[h["inn"]][2]; low=chain(list(reversed(branch(name,high))),(px,lane["y"],lane["z"]))
        if low!=h["port"]: low=chain([h["port"]],low)
        n=len(h["groups"]); room=h["plot"]["box"][3]-px; way=1 if room>=min(n,8) else -1; row=(px,high,pz+d); w.put(row,"glass","carrier","white"); w.link(low,row); tails=[]
        if n>16: raise ValueError(f"{name} needs {n} tunnels, more than one port carries")
        for i,g in enumerate(h["groups"]):
            if i==8: way=-way
            j=i%8+1; cell=(px+way*j,high,pz+d) if i<8 else (px+way*j,high,pz); w.put(cell,"glass","carrier","white"); w.link(row if j==1 and i<8 else low if j==1 else tails[-1],cell); tails.append(cell); w.part(cell,h["inn"],"p2p",freq=g["freq"],out=True)
            first=step(cell,h["inn"]); w.put(first,"dense","main",g["color"]); g["first"]=first
            for y in (1,2,3): lay.kept.setdefault((first[0],first[1]-y,first[2]),g["freq"])  # A way out that no other cable can close.
        if h["sub"]:
            sub=h["sub"]; inner=trunks(f,[i for i in sub["items"] if i["kind"]!="fibre end"],(h["plot"]["box"][0]+9,4,pz+d)); tag(f,inner,sub["net"],serial); keep(lay,[i for i in sub["items"] if i["kind"]!="fibre end"]); tip=next(i["at"] for i in sub["items"] if i["kind"]=="fibre end"); lay.kept[tip]="fibre"
            blocks=max(1,math.ceil((2*len(inner)+2-2)/4)); hearts=[(h["plot"]["box"][0]+9+i,4,pz+d) for i in range(blocks)]
            if blocks>4: raise ValueError(f"{sub['net']} is too large for its place")
            for a in hearts: w.put(a,"controller",sub["net"])
            for a,b2 in zip(hearts,hearts[1:]): w.link(a,b2)
            sub["trunks"]=inner; sub["controller"]=hearts
        for g in h["groups"]: wire(lay,g["trunk"],{g["first"]},"main",g["color"],g["freq"])
        if h["sub"]:
            for i,t in enumerate(inner):
                color=COLORS[(i+6)%len(COLORS)]; cells=lay.lay(hearts,lay.beside(t[0]["at"]),"dense",sub["net"],color); wire(lay,t,cells,sub["net"],color)
            lay.lay(hearts,tip,"glass",sub["net"],COLORS[5],"fibre")
    anchors=separate(w)
    return dict(world=w,facts=f,trunks=groups,style="p2p",anchors=anchors,halls=halls,base=p)


# What to build, and what the mod can do of it

def name_of(f,kind,color=MIX,unit=None):
    k=f["kinds"][kind]; meta=k.get("meta")
    if unit and kind=="cpu":
        if unit=="unit": return k["id"]
        return f"ae2:{unit}_crafting_storage" if f["version"]=="modern" and unit in f["cpu"]["storage"] else f"ae2:{unit}" if f["version"]=="modern" else f"{k['id']} ({unit})"
    if meta is not None: return f"{k['id']}:{meta+(f['colors'].index(color) if k.get('cable') else 0)}"
    return k["id"].format(color=color)

def order(p,floor=0):
    """Every block and part, so that each one has something to click on. The core goes first, then the carrier, then hall by hall. Last come cells, tunnels, filters and patterns.
    can says whether today's commands do it: ready, or the missing command."""
    w,f=p["world"],p["facts"]; out=[]; done=set(); near={}
    for l in w.links: a,b=tuple(l); near.setdefault(a,[]).append(b); near.setdefault(b,[]).append(a)
    def add(do,kind,at,can,**k): out.append(dict(n=len(out)+1,do=do,kind=kind,at=at,can=can,**k))
    def firm(c): return c[1]-1==floor or (c[0],c[1]-1,c[2]) in done
    def grow(start):
        line=deque([(start,None)]); seen={start}
        while line:
            c,on=line.popleft(); b=w.blocks[c]; whole_block=not w.cable(c); more={"on":on} if on else {}
            add("place",b["kind"],c,"cable" if not whole_block else "ready" if firm(c) else "block_in_air",item=name_of(f,b["kind"],b["color"],b.get("unit")),net=b["net"],**more); done.add(c)
            for s,q in sorted(b["parts"].items(),key=lambda t:t[1]["kind"]!="anchor"): add("part",q["kind"],c,"part",side=s,item=name_of(f,q["kind"]),net=b["net"])
            for n in sorted(near.get(c,()),key=lambda n:(w.cable(n),n)):
                if n not in seen: seen.add(n); line.append((n,c))
            if b["kind"]=="cpu":
                for _,n in around(c):
                    if n in w.blocks and w.blocks[n]["kind"]=="cpu" and n not in seen: seen.add(n); line.append((n,c))
    first={"main":0,"carrier":1}; hearts=sorted((c for c,b in w.blocks.items() if b["kind"]=="controller"),key=lambda c:(first.get(w.blocks[c]["net"],2),w.blocks[c]["net"],c))
    def footing(c):
        """The first block of a network needs ground. A controller that hangs in the air starts from the nearest block of its own network that stands on some."""
        line=deque([c]); seen={c}
        while line:
            b=line.popleft()
            if firm(b) and not w.cable(b): return b
            for n in near.get(b,()):
                if n not in seen: seen.add(n); line.append(n)
        return c
    for c in hearts:
        if c not in done: grow(footing(c))
    for g in p["trunks"]:   # The far end of a tunnel starts a tree of its own.
        for c in ([g["first"]] if "first" in g else [c for c,b in w.blocks.items() if b["net"]=="main" and b["kind"]=="dense" and c not in done]):
            if c not in done and any(step(c,s) in w.blocks and w.blocks[step(c,s)]["parts"].get(BACK[s],{}).get("freq")==g["freq"] for s in SIDES): grow(c)
    left=set(w.blocks)-done
    if left: raise ValueError(f"{len(left)} blocks hang on nothing, for example {min(left)}")
    for c in sorted(w.blocks):
        b=w.blocks[c]
        for i in b.get("cells",()):
            add("cell","drive",c,"cells",item=f"{i['size']} {i['type']} cell",priority=i["priority"])
            if i["filter"]: add("filter","cell",c,"partition",item=", ".join(i["filter"]))
        if b.get("cells"): add("setting","drive",c,"configure",what=f"priority {b.get('priority',0)}")
        for s,q in b["parts"].items():
            if q["kind"]=="p2p" and not q.get("out"): add("pair","p2p",c,"link_p2p",side=s,what=q["freq"])
            if q["kind"]=="provider": add("pattern","provider",c,"encode",side=s,what="patterns and blocking of the machine behind it")
            if q["kind"]=="storage_bus": add("setting","storage_bus",c,"configure",side=s,what=f"only take out, priority {q.get('priority',0)}")
            if q["kind"]=="interface" and q.get("stock"): add("setting","interface",c,"configure",side=s,what="the goods to hold")
            if q["kind"]=="export_bus": add("setting","export_bus",c,"configure",side=s,what="what to push")
    return out

def support(p):
    """Steps the bot can do today, and those that wait for a command."""
    f=p["facts"]; n=Counter(s["can"] for s in order(p)); ready={"ready",*f["commands"]["ready"]}
    return dict(ready=sum(n[k] for k in ready),missing={k:v for k,v in n.most_common() if k not in ready},why={k:f["commands"]["missing"][k] for k in n if k not in ready})

def command(todo):
    """The bridge command for one block or part of order(), or None when it needs more than one."""
    if todo["do"] not in ("place","part"): return None
    side=todo.get("side") or next((s for s in SIDES if "on" in todo and step(todo["on"],s)==tuple(todo["at"])),"up"); x,y,z=todo["at"]
    return dict(action="ae_place",x=x,y=y,z=z,side=side,item=todo["item"])

def materials(p): return Counter(s["item"] for s in order(p) if s["do"] in ("place","part","cell"))


# Maps

SIGN=dict(controller="C",dense="=",glass="-",smart="-",drive="D",acceptor="A",energy_cell="E",cpu="#",hatch="H",level_maintainer="L",
    provider="P",interface="I",storage_bus="S",import_bus="i",export_bus="e",terminal="T",pattern_terminal="T",access_terminal="T",p2p="o",fiber="f",level_emitter="l")
RANK="C o P I S i e T f l D A E # H L = -".split()

def chart(w,area=None,solid=()):
    """Seen from above, the most telling thing of each column. area: [x1,y1,z1,x2,y2,z2]."""
    keep=lambda c: area is None or all(area[i]<=c[i]<=area[i+3] for i in range(3)); sign={}
    def put(c,s):
        k=c[0],c[2]
        if k not in sign or RANK.index(s)<RANK.index(sign[k]): sign[k]=s
    for c,b in w.blocks.items():
        if not keep(c): continue
        put(c,SIGN[b["kind"]])
        for q in b["parts"].values():
            if q["kind"] in SIGN: put(c,SIGN[q["kind"]])
    if not sign: return "Nothing here"
    x1,x2,z1,z2=(area[0],area[3],area[2],area[5]) if area else (min(c[0] for c in sign),max(c[0] for c in sign),min(c[1] for c in sign),max(c[1] for c in sign)); ground={(c[0],c[2]) for c in solid}
    rows=[f"x {x1} to {x2}, z {z1} to {z2}, north on top"]+[f"{z:4} "+"".join(sign.get((x,z),"," if (x,z) in ground else ".") for x in range(x1,x2+1)) for z in range(z1,z2+1)]
    return "\n".join(rows+["C controller  = dense  - cable  o tunnel  P provider  i import  e export  S storage bus  I interface  f fibre","D drive  # crafting CPU  T terminal  A acceptor  E energy cell  L maintainer  , machine"])

def table(p,r=None):
    """One line for each dense trunk and each network, with what is left."""
    w=p["world"]; r=r or route(w); rows=[]
    for x in r["nets"]: rows.append(f"{' and '.join(x['nets']):<16} {x['count']:4} channels, {x['state']}, {len(x['need'])-len([n for n in x['need'] if n in x['got']])} devices without")
    for g in p["trunks"]: rows.append(f"  {g['freq']:<16} {g['n']:2} of 32, {len(g['trunk'])} normal cables, {g['color']}")
    top=cables(w,r); rows.append(f"Fullest dense {max((t[0] for t in top if t[1]==w.limit('dense')),default=0)} of {w.limit('dense')}, fullest normal {max((t[0] for t in top if t[1]==w.limit('glass')),default=0)} of {w.limit('glass')}, {len(top)} cables counted, {p['anchors']} anchors")
    for q in power(w,r): rows.append(f"Power {q['need']:.0f} EU/t at rest, line {q['feed']} EU/t, store {q['store']:,.0f} AE")
    return "\n".join(rows)

def demo(version="modern",style="auto"):
    """The test hall: 6 groups of 8 machines in two rows, the core beside it."""
    items=[dict(id=f"{g}.{i}",at=(26+g%3*6,1,g//3*20+2*i),face="east",kind="provider",group=f"line {g+1}") for g in range(6) for i in range(8)]
    return small(items,version,style=style)


def main(args):
    opt=dict(version=None,until="iv",main=False); words=[]; args=list(args)
    while args:
        a=args.pop(0)
        if a=="--version": opt["version"]=args.pop(0)
        elif a=="--until": opt["until"]=args.pop(0)
        elif a=="--all-main": opt["main"]=True
        else: words.append(a)
    do,rest=(words or ["help"])[0],words[1:]
    if do=="help": print(__doc__); return 0
    if do=="rules":
        for v in ([opt["version"]] if opt["version"] else ["modern","gtnh"]):
            f=facts(v); c=f["channels"]; print(f"{f['name']}: cable {c['normal']}, dense {c['dense']}, face {c['face']}, without controller {c['adhoc']}. {c['setting']}\n  no channel: "+", ".join(k for k,q in f["kinds"].items() if not q.get("channel")))
        print("\n".join("- "+r for r in f["rules"]["list"])); return 0
    if do in ("demo","support"):
        p=demo(opt["version"] or "modern",rest[0] if rest else "auto"); r=route(p["world"]); bad=check(p["world"],r)
        if do=="demo": print(chart(p["world"])+"\n"+table(p,r)+"\n"+("\n".join(t for _,t in bad) or "Nothing wrong"))
        else:
            s=support(p); print(f"{s['ready']} steps are possible today"); print("\n".join(f"{n:4} wait for {k}: {s['why'][k]}" for k,n in s["missing"].items()))
        return 1 if bad else 0
    if do not in ("base","check","order","power","hall","core"): raise ValueError("Unknown word, try help")
    p=whole(opt["until"],opt["version"] or "gtnh",opt["main"]); w=p["world"]; r=route(w)
    if do=="base": print(table(p,r))
    elif do=="check":
        bad=check(w,r); print("\n".join(t for _,t in bad) or "Nothing wrong: every device has power and a channel, no cable over its limit, no rings, networks apart"); return 1 if bad else 0
    elif do=="power": print("\n".join(f"{q['need']:.0f} EU/t for {', '.join(sorted(set(q['nets'])))}" for q in power(w,r)))
    elif do=="order":
        for s in order(p): print(f"{s['n']:5} {s['do']:<8} {s['kind']:<14} {str(s['at']):<16} {s.get('side',''):<6} {s.get('item') or s.get('what','')} [{s['can']}]")
    else:
        q=next((q for q in p["base"]["plots"] if q["id"]==("storage" if do=="core" else (rest or ["smelting"])[0])),None)
        if not q: raise ValueError("Halls are "+", ".join(q["id"] for q in p["base"]["plots"]))
        solid=set().union(*(box_cells(s["box"]) for s in q["slots"])) if q["slots"] else (); print(chart(w,q["box"][:4]+[20]+q["box"][5:],solid))
    return 0

if __name__=="__main__":
    try: sys.exit(main(sys.argv[1:]))
    except ValueError as e: sys.exit(str(e))
