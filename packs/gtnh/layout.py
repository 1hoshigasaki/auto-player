"""Plans the inside of a hall: puts the machines of a production line on the places of the base plan, joins them and checks the result.

    python packs/gtnh/layout.py show LINE | steps LINE | check LINE ... | json LINE | survey [LINE ...]
    Options: --rate N  --tier hv  --until iv

Several lines after check are laid into the same base, one after the other, and must not touch.
Coordinates are those of base.py. Sizes, faces and rules are data in layout.json. Nothing here talks to the game."""
import heapq,json,math,sys
from collections import Counter,defaultdict,deque
from pathlib import Path

HERE=Path(__file__).parent
sys.path.insert(0,str(HERE))
import base,lines,power

SIDE={"north":(0,0,-1),"south":(0,0,1),"west":(-1,0,0),"east":(1,0,0),"up":(0,1,0),"down":(0,-1,0)}
BACK={"north":"south","south":"north","west":"east","east":"west","up":"down","down":"up"}
LANE={l["id"]:l["kind"] for l in base.facts()["lanes"]}


DEBUG=False

class LayoutError(ValueError):
    where=()


def facts(path=HERE/"layout.json"): return json.loads(Path(path).read_text(encoding="utf-8"))
def go(c,side,n=1): d=SIDE[side]; return c[0]+d[0]*n,c[1]+d[1]*n,c[2]+d[2]*n
def fluid(book,g): return book["goods"][g]["kind"]=="fluid"
def up_tier(t): return power.DATA["tiers"]["names"][power.index(t)+1]
def lane_of(f,g,ports):
    """The lane that brings a good into a hall. A good may have two lanes, then each hall has one of them."""
    x=f["lanes"].get(g,()); return next((l for l in ([x] if isinstance(x,str) else x) if l in ports),None)
def good_of(f,lane): return next((g for g,x in f["lanes"].items() if lane==x or lane in x and not isinstance(x,str)),lane)
def may_void(f,g): return g in f["void"]["goods"] and g not in f["void"]["never"]
def named(f,kind,tier,**more):
    b=f["blocks"].get(kind,{}); name=b.get("name",kind.replace("_"," ").title() if "{T}" in kind else "{T} "+kind.replace("_"," ").title()); i=b.get("id")
    return dict(block=name.replace("{T}",tier.upper()).replace("{U}",up_tier(tier.upper())),id=i.get(tier) if isinstance(i,dict) else i,**more)


# What a line asks for

def units(book,plan,f):
    """One entry for each machine. Machines are not shared between steps here: a few more are cheaper than a mixed-up tank."""
    out=[]
    for s in plan["steps"]:
        n=math.ceil(s["load"]-1e-6); r=book["recipes"][s["recipe"]]; t=f["templates"].get(s["machine"],{}); cell=f["cells"]["recipes"].get(s["recipe"]); lost=cell.get("lost",()) if cell else ()
        for i in range(n):
            out.append(dict(id=f"{s['recipe']}#{i+1}",step=s["recipe"],machine=s["machine"],tier=s["tier"],eu=s["eu"],ticks=s["ticks"],runs=s["runs"]/n,coil=s["coil"],heat=s["heat"],cleanroom=s["cleanroom"],
                multi=bool(book["machines"][s["machine"]].get("multiblock")),hatches=book["machines"][s["machine"]].get("energy_hatches",0),circuit=(cell or {}).get("circuit",r.get("circuit")),
                takes=dict(r["in"]),makes={g:x for g,x in r["out"].items() if g not in lost},cell=cell and {k:tuple(cell[k]) for k in ("in","out") if k in cell},hand=bool(t.get("by_hand"))))
            u=out[-1]; u["ring"]=bool(cell) and (len(u["cell"])>1 or any(not fluid(book,g) for g in u["makes"]) or faces(book,u)>3); u["high"]=u["ring"] or not u["multi"] and not cell and faces(book,u)>3
    return out

def cell(u,side,g=None):
    """The good that this machine gets (in) or gives (out) in cells and how many for each run, or None."""
    c=(u["cell"] or {}).get(side); return c if c and g in (None,c[0]) else None
def faces(book,u):
    """Faces a small machine needs beside the screen and the output face: power, solids, and each fluid that is not in cells."""
    wet_in,wet_out=[[g for g in u[k] if fluid(book,g) and not cell(u,side,g)] for k,side in (("takes","in"),("makes","out"))]
    return 1+any(not fluid(book,g) for g in u["takes"])+len(wet_in)+(len(wet_out) if u["cell"] or any(not fluid(book,g) for g in u["makes"]) else 0)

def form(u,book,f):
    """The plan of a multiblock for this recipe: block(a,b,y) names what belongs there, None is air, and may(a,b,y) names the hatches the game allows there."""
    t=dict(f["templates"][u["machine"]]); w,d,tall=t["size"]; first=lambda k:[g for g in u[k] if fluid(book,g)]; t["wet_in"],t["wet_out"]=first("takes"),first("makes"); coil=book["coils"][u["coil"] or 0][0]+" Heating Coil"
    if "by_layer" in t:
        order=f["layers"].get(u["step"],[]); n=max(2,len(order)); tall=n+1; t["wet_out"]=order; ring=t["by_layer"]
        t.update(size=[w,d,tall],hollow=[[1,1,y] for y in range(2,tall)],output_hatch=[[*ring[i%4][:2],i+2,ring[i%4][2]] for i in range(n)],least=t["least_layer"][0]*tall+t["least_layer"][1])
    if "middle" in t: t["wet_in"].sort(key=lambda g:g in t["middle"])
    if "shape" in t:
        letter=lambda a,b,y:t["shape"][y-1][b][a]
        def block(a,b,y): x=letter(a,b,y); part=t["parts"].get(x,t["casing"]); return None if x in " -" else coil if part=="coil" else part
        may=lambda a,b,y:t["may"].get(letter(a,b,y),())
    else:
        def block(a,b,y): return None if [a,b,y] in t["hollow"] else coil if y in t.get("coil_layers",()) or [a,b,y]==t.get("coil") else t["core_name"] if [a,b,y]==t.get("core") else t["casing"]
        may=lambda a,b,y:t["allowed"].get(str(y),t["allowed"].get("+",()) if y>1 else ())
    return dict(t,block=block,may=may)


def gaps(book,plan,f):
    """Why the line cannot be laid out yet, as sentences. Empty when the router may try."""
    bad=[]; steps={u["step"]:u for u in units(book,plan,f)}
    for w in plan["steps"]:
        if w["too_high"]: bad.append(f"{w['recipe']} needs a higher tier")
    for name,u in steps.items():
        title=book["machines"][u["machine"]]["name"]
        if u["cleanroom"]: bad.append(f"{name} needs a clean room, and the inside of that is not planned")
        if u["multi"]:
            if u["machine"] not in f["templates"]: bad.append(f"{name}: no plan for the hatches of the {title}"); continue
            t=form(u,book,f)
            if "by_layer" in t and set(t["wet_out"])!={g for g in u["makes"] if fluid(book,g)}: bad.append(f"{name}: we do not know which layer of the {title} gives which fluid"); continue
            for side,kind in (("wet_in","input_hatch"),("wet_out","output_hatch")):
                n=len(t[side])
                if n>len(t.get(kind,())) and not u["hand"]: bad.append(f"{name}: {n} fluids, but only {len(t.get(kind,()))} places for a hatch in our plan of the {title}")
            continue
        wet_in,wet_out=[[g for g in u[k] if fluid(book,g)] for k in ("takes","makes")]; dry_out=[g for g in u["makes"] if not fluid(book,g)]
        if (len(wet_in)>1 or len(wet_out)>1) and not u["cell"]: bad.append(f"{name}: a {title} has one tank in and one out, and the cells of this recipe are not planned"); continue
        if len(wet_in)-bool(cell(u,"in"))>1 or len(wet_out)-bool(cell(u,"out"))>1: bad.append(f"{name}: needs more than one kind of cell on a side"); continue
        if u["ring"] and len(dry_out)>1: bad.append(f"{name}: more than one solid beside the cells is not planned"); continue
        if any(n*f["cells"]["ticks"]*u["runs"]>72000*f["cells"]["share"] for _,n in (u["cell"] or {}).values()): bad.append(f"{name}: one canning machine is too slow for its cells"); continue
        need=faces(book,u)
        if need>4: bad.append(f"{name}: needs {need} free faces beside the output, a machine in a row has 4")
    use=defaultdict(set)
    for n,u in steps.items():
        for g in u["takes"]: use[g].add(n)
    made={g for u in steps.values() for g in u["makes"]}
    for g,n in use.items():
        if g in made and not fluid(book,g) and len(n)>1: bad.append(f"{g} goes to {' and '.join(sorted(n))}, sharing one solid between steps is not planned")
    return bad


# Choosing the places

def hall_of(p,us,f):
    big={f["slots"][u["machine"]] for u in us if u["multi"]}; homes=[f["halls"][u["machine"]] for u in us if u["multi"]]
    if homes: return next((q["id"] for q in sorted(p["plots"],key=lambda q:q["id"]!=homes[0]) if not q["reserve"] and big<={s["key"] for s in q["slots"]}),homes[0])  # One hall with a place for each kind.
    return next((f["halls"][u["machine"]] for u in us if u["machine"] in f["halls"]),f["halls"][""])

def wide(u): return 4 if u["cell"] or u.get("high") else 2  # With its canning machine it has five networks around it, and one free block beside it is not enough for them.
def seat(slots,small,key=lambda s:s):
    """Small machines along the places, in the order of the line. A row for generators only takes those, and they fill what is left elsewhere. Gives (place, offset) for each, or None when they do not fit."""
    out={}; todo=[i for i,u in enumerate(small) if not u.get("fuel")]; burn=[i for i,u in enumerate(small) if u.get("fuel")]
    for s in slots:
        a=0; b=key(s)["box"]; lists=[burn] if key(s)["key"]=="generator_row" else [todo,burn]
        while a<=b[5]-b[2]:
            q=next((l for l in lists if l),None)
            if not q: break
            out[q[0]]=(s,a); a+=wide(small[q.pop(0)])
    return None if todo or burn else [out[i] for i in range(len(small))]
def far(plot,z): return -1-z if plot["side"]=="north" else z-base.CHUNK
def reach(plot,s): return min(far(plot,s["box"][2]),far(plot,s["box"][5]))

def window(plot,need,small,age,ages,taken,f,skip=()):
    """The shortest run of places in one bay that holds the line. need is place key to number."""
    bays=defaultdict(list); best=None; rows=f["slots"]["small"]; good={*rows,*(v for k,v in f["slots"].items() if k!="small")}
    for i,s in enumerate(plot["slots"]): bays[s["front"],s["box"][3] if s["front"]=="west" else s["box"][0]].append(i)
    for bay in bays.values():
        bay.sort(key=lambda i:reach(plot,plot["slots"][i])); fits=lambda i:i not in taken and ages.index(plot["slots"][i]["age"])<=ages.index(age) and plot["slots"][i]["key"] in good
        for a in range(len(bay)):
            left=Counter(need); got=[]; spare=[]
            for b in range(a,len(bay)):
                i=bay[b]
                if not fits(i):
                    if b==a: break
                    continue
                s=plot["slots"][i]
                if left[s["key"]]>0: left[s["key"]]-=1; got.append(i)
                else: spare.append(i)
                full=seat(spare,small,lambda j:plot["slots"][j]) if small else []
                if not +left and full is not None:
                    used=list(dict.fromkeys(j for j,_ in full))
                    pick=sorted(got+used,key=bay.index); ends=[plot["slots"][j] for j in (pick[0],pick[-1])]
                    score=(reach(plot,ends[1])-reach(plot,ends[0])+f["rules"]["dear"]*sum(plot["slots"][j]["key"] not in rows for j in used)+f["rules"]["crowded"]*sum(i in taken for i in bay),reach(plot,ends[0]))
                    if tuple(pick) not in skip and (best is None or score<best[0]): best=(score,pick)
                    break
    return best and best[1]


# Building the pieces

def gate(plot,x): return max((g for g in plot["gates"] if g<=x),default=plot["gates"][0])

class Hall:
    """The blocks of one line while they are being placed."""
    def __init__(self,p,plot,slots,before,f):
        self.p,self.plot,self.f=p,plot,f; self.slots=[plot["slots"][i] for i in slots]; s=self.slots[0]; b=s["box"]; self.west=s["front"]=="west"
        self.back,self.front=("east","west") if self.west else ("west","east"); self.sign=1 if self.west else -1; self.edge=b[3] if self.west else b[0]
        self.strip=[self.edge+self.sign*(n+1) for n in range(s["service"])]; self.top=min(r[1] for r in plot["roofs"] if base.meets(b[:1]+[r[1]]+b[2:4]+[r[4]]+b[5:],r))-1
        self.blocks={}; self.shut=set(); self.static={}; self.old={}; self.ports={}
        for lane in p["lanes"]:
            mine=[br for br in lane["branches"]+lane["gates"] if br["plot"]==plot["id"]]
            if mine: self.ports[lane["id"]]=tuple(min(mine,key=lambda br:abs(gate(plot,br["port"][0])-gate(plot,self.edge)))["port"])
            at=gate(plot,self.edge); self.gate="" if at==plot["gates"][0] else f"@{at}"
            for br in lane["branches"]+lane["gates"]:
                for c in br["cells"]: self.static[tuple(c)]=(LANE[lane["id"]],lane["id"],None)
        for l in before:
            for x in l["blocks"]: self.shut.add(tuple(x["at"]))
            self.shut|=set(map(tuple,l["air"]))
            for n in l["nets"]:
                for c in n["cells"]: self.static[tuple(c)]=(n["cls"],n["medium"],n["key"])
        self.lo=min(s["box"][2] for s in self.slots); self.hi=max(s["box"][5] for s in self.slots)
        mine={id(s) for s in self.slots}
        self.others=[s["box"] for s in plot["slots"] if id(s) not in mine]
    def side(self,word): return dict(front=self.front,back=self.back,left="north",right="south",up="up",down="down")[word]
    def at(self,slot,along,deep,y): b=slot["box"]; return (b[0]+deep if self.west else b[3]-deep),y,b[2]+along
    def put(self,c,kind,**k):
        if c in self.blocks or c in self.shut: raise LayoutError(f"no room for {k.get('block',kind)} at {c}")
        self.blocks[c]=dict(at=list(c),kind=kind,**k); return c
    def free(self,c):
        x,y,z=c; t=far(self.plot,z); head=self.f["rules"]["head"]
        if c in self.blocks or c in self.shut or c in self.static or not 1<=y<=self.top or t<0 or not self.plot["box"][2]<=z<=self.plot["box"][5]: return False
        near=self.lo-4<=z<=self.hi+4
        if t<self.p["rules"]["front_edge"] and (y>head or t<self.p["rules"]["front_edge"]-1 or not near or not (x in self.strip or min(s["box"][0] for s in self.slots)<=x<=max(s["box"][3] for s in self.slots))): return self.plot["box"][0]<=x<=self.plot["box"][3] and y>head
        if t>max(far(self.plot,self.lo),far(self.plot,self.hi))+4: return False
        if x in self.strip: return y>head or near
        if any(o[0]<=x<=o[3] and o[2]<=z<=o[5] for o in self.others): return False
        own=next((s["box"] for s in self.slots if s["box"][2]-2<=z<=s["box"][5]+2 and s["box"][0]<=x<=s["box"][3]),None)
        return bool(own)


def multiblock(h,u,slot,book):
    f=h.f; t=form(u,book,f); w,d,tall=t["size"]; T=u["tier"]; spots={}; tag=dict(unit=u["id"])
    def hatch(kind,spot,**k): a,b,y,face=spot; c=h.at(slot,a,b,y); spots.setdefault(kind,[]).append(h.put(c,kind,front=h.side(face),**(dict(named(f,t["hatch"],T),setting=kind) if "hatch" in t else named(f,kind,T)),**tag,**k)); return c  # One kind of hatch for everything, set with a tool.
    a,b,y=t["controller"]; u["at"]=h.put(h.at(slot,a,b,y),"controller",front=h.front,recipe=u["step"],**named(f,u["machine"],T),**tag)
    if not u["hand"]:
        if "maintenance" in t: hatch("maintenance",t["maintenance"])
        if "muffler" in t: h.shut.add(go(hatch("muffler",t["muffler"]),"up"))
        for s in t["energy"][:max(1,u["hatches"])]: hatch("energy",s)
        if any(not fluid(book,g) for g in u["takes"]) or u["circuit"] is not None: hatch("input_bus",t["input_bus"][0],circuit=u["circuit"],one_stack=True)
        for g,s in zip(t["wet_in"],t.get("input_hatch",())): hatch("input_hatch",s,good=g,covers={h.side(s[3]):dict(cover="fluid_filter",good=g,**{"mode":"filter input, deny output"})})
        if any(not fluid(book,g) for g in u["makes"]): hatch("output_bus",t["output_bus"][0])
        for g,s in zip(t["wet_out"],t.get("output_hatch",())): hatch("output_hatch",s,good=g)
        if "by_layer" in t:
            for s in t["output_hatch"][len(t["wet_out"]):]: hatch("output_hatch",s,good=None)  # The smallest tower has two upper layers, and each wants a hatch.
    for y in range(1,tall+1):
        for a in range(w):
            for b in range(d):
                c=h.at(slot,a,b,y); what=t["block"](a,b,y)
                if what is None: h.shut.add(c); continue
                if c not in h.blocks: h.put(c,"casing",block=what,id=None,**tag)
    u["spots"]=spots; u["z"]=slot["box"][2]+w/2


def single(h,u,c,book):
    """A small machine with its screen to the aisle, and behind it a canning machine when a second fluid comes or goes in cells."""
    f=h.f; dry=any(not fluid(book,g) for g in u["makes"]); cans=u["cell"]; wet=any(fluid(book,g) for g in u["makes"]); u["canners"]={}
    sieve=lambda item:dict(cover="filter_conveyor",mode="import",item=item,name=f["covers"]["filter_conveyor"]["name"]); full=lambda g:g+" cell"
    many=max(8,4*max(n for _,n in cans.values())) if cans else 0; T=u["tier"]; tag=dict(unit=u["id"])
    u["at"]=h.put(c,"machine",recipe=u["step"],main=h.front,front=h.back,items_out=bool(dry or cans),fluids_out=bool(wet and not dry and not cans),input_from_output=bool(cans),circuit=u["circuit"],**({"covers":{h.back:sieve(full(cans["in"][0]) if "in" in cans else "empty cell")}} if u["ring"] else {}),**named(f,u["machine"],T),**tag)
    h.shut|={go(c,h.front,n)[:1]+(y,c[2]) for n in (1,2) for y in (1,2)}
    def canner(at,side,front,main,**k): u["canners"][side]=h.put(at,"canner",mode="fill" if side=="in" else "empty",good=cans[side][0],main=main,front=front,items_out=True,fluids_out=False,input_from_output=True,**k,**named(f,"canner",T),**tag)
    if u["ring"]:
        box=u["buffer"]=h.put(go(c,h.back),"buffer",front=h.back,cells=many,**named(f,"buffer",T),**tag)
        if "in" in cans: canner(go(box,"down"),"in","up","south",covers={"up":sieve("empty cell")})
        if "out" in cans: canner(go(box,"up"),"out","down","south",covers={"down":sieve(full(cans["out"][0]))})
        for g in u["makes"]:
            if not fluid(book,g): u["drain"]=h.put(go(box,h.back),"drain",front=h.back,good=g,auto=True,input_from_output=False,covers={h.front:sieve(g)},**named(f,"drain",T),**tag)
    elif cans: side=next(iter(cans)); canner(go(c,h.back),side,h.front,"south",cells=many)
    u["z"]=c[2]


def end(at,faces,role,cover=None,on=None,**k): return dict(at=tuple(at),faces=faces,role=role,cover=cover,on=on,**k)


def flows(h,us,book,plan,f,notes,supply):
    """Tanks, chests and transformers with the networks between them. The extras are placed later, so an end may name one by its key."""
    extra={}; nets={}; P=plan["product"]; tier=plan["tier"]; T=tier.upper(); lane=f["lanes"]; fluidnet=lambda key,g:nets.setdefault(key,dict(key=key,cls="fluid",medium=g,ends=[],flow=plan["fluids"].get(g,0)))
    itemnet=lambda key:nets.setdefault(key,dict(key=key,cls="item",medium=key,ends=[],flow=0)); low=lambda u:["up","north","south"]+["down"]*bool(u.get("high")); sides=low({}); out=[h.front]; steps=list(dict.fromkeys(u["step"] for u in us)); by={s:[u for u in us if u["step"]==s] for s in steps}
    def add(key,kind,zs,**k): extra[key]=dict(key=key,kind=kind,z=sum(zs)/len(zs),front=h.front,**k); return key
    pump=dict(cover="pump",mode="export",name=f["covers"]["pump"]["name"].replace("{T}",T)); sieve=lambda g:dict(cover="fluid_filter",good=g,mode="filter input, deny output",name=f["covers"]["fluid_filter"]["name"])
    ports_of=lambda u,side:["north",h.back]+["up"]*(not u["ring"] or side=="out")
    def drinks(u,g,lane_fed):
        c=sieve(g) if lane_fed else None
        if cell(u,"in",g): return end(u["canners"]["in"],ports_of(u,"in"),"in",c,"block")
        if u["multi"]: s=next(x for x in u["spots"]["input_hatch"] if h.blocks[x]["good"]==g); return end(s,[h.blocks[s]["front"]],"in")
        return end(u["at"],low(u),"in",c,"block")
    def gives(u,g):
        if cell(u,"out",g): return end(u["canners"]["out"],ports_of(u,"out"),"out",pump,"block")
        if u["multi"]: s=next(x for x in u["spots"]["output_hatch"] if h.blocks[x]["good"]==g); return end(s,[h.blocks[s]["front"]],"out")
        if h.blocks[u["at"]]["fluids_out"]: return end(u["at"],[h.back],"out")
        return end(u["at"],low(u),"out",pump,"block")
    # Fluids
    gens=[u for u in us if u.get("fuel")]; real=[u for u in us if not u.get("fuel") and not u.get("hand")]; hand=sorted({u["step"] for u in us if u.get("hand")}); steps=[s for s in steps if s not in hand]; us=gens+real
    for x in hand: notes.append(f"{x}: by hand. The game lets no pipe, hopper or bus fill or empty this machine")
    for g in sorted({g for u in real for g in (*u["takes"],*u["makes"]) if fluid(book,g)}):
        mk=[u for u in real if g in u["makes"]]; us_=[u for u in real if g in u["takes"]]; port=lane_of(f,g,h.ports); burn=[u for u in gens if u["fuel"]==g]; surplus=g==P or g in plan["byproducts"]; short=g in plan["needs"]
        zs=[u["z"] for u in mk or us_]
        if mk:
            t=add("tank:"+g,"tank",zs,good=g); n=fluidnet(g+">tank",g); n["ends"]+=[gives(u,g) for u in mk]+[end((0,0,0),sides,"in",extra=t)]
            if us_ or burn or (port and (surplus or short)):
                n=fluidnet("lane:"+g+h.gate if port else "tank>"+g,g); n["ends"]+=([end(h.ports[port],list(SIDE),"lane")] if port else [])+[end((0,0,0),out,"out",extra=t)]+[drinks(u,g,bool(port)) for u in us_]+[end(u["at"],sides,"in") for u in burn]
            rate=(plan["byproducts"].get(g,{}).get("per_hour",0) if g!=P else plan["per_hour"])/3600
            if surplus and rate and not port: notes.append(f"{g}: no lane for it. "+(f"{len(burn)} generators burn it, " if burn else "")+f"the tank alone lasts {f['blocks']['tank']['litres']/rate/3600:.0f} hours"+("" if burn else ", then the line stops. The line that uses it has to be joined here"))
            elif surplus and g!=P and may_void(f,g):
                extra[t]["overflow"]=True; notes.append(f"{g}: when the lane and the tank are full, the tank throws the rest away"+("" if f["void"]["goods"][g]["confirmed"] else ". This is an assumption, a person still has to confirm it"))
            elif surplus and g!=P and book["goods"][g].get("ask_void"): notes.append(f"{g}: when the lane is full the tank fills in {f['blocks']['tank']['litres']/rate/3600:.0f} hours and stops the line. Find out whether it may be thrown away")
        else:
            hold=min(f["machine_tank"][u["tier"]] if not u["multi"] else f["blocks"]["input_hatch"]["litres"].get(u["tier"],8000) for u in us_); each=max(u["takes"][g]*u["runs"]/3600 for u in us_); big=hold<each*f["rules"]["buffer_s"]
            if port: supply[g]=port; n=fluidnet("lane:"+g+h.gate,g); n["ends"].append(end(h.ports[port],list(SIDE),"lane"))
            if big or not port:
                t=add("tank:"+g,"tank",zs,good=g)
                if port: n["ends"].append(end((0,0,0),sides,"in",sieve(g),"block",extra=t))
                else: notes.append(f"{g}: no lane brings it. Its pipe has to come to the tank {t}")
                n=fluidnet("tank>"+g,g); n["ends"].append(end((0,0,0),out,"out",extra=t)); port=None
            n["ends"]+=[drinks(u,g,bool(port)) for u in us_]
    hot=[u for u in gens if u["fuel"]=="steam"]
    if hot:
        n=fluidnet("lane:steam"+h.gate,"steam"); n.update(flow=len(hot)*power.generator("steam",T,"steam")["litres"]/f["rules"]["station_reserve"],spare=1); n["ends"]+=[end(h.ports[lane_of(f,"steam",h.ports)],list(SIDE),"lane")]+[end(u["at"],sides,"in") for u in hot]
    # Solids
    solid=lambda u,k:[g for g in u[k] if not fluid(book,g)]; made={g for u in real for g in solid(u,"makes")}; items=[]
    for s in steps:
        if by[s][0].get("fuel"): continue
        z=[u["z"] for u in by[s]]; u0=by[s][0]; need=solid(u0,"takes")
        if need:
            n=itemnet(s+":in"); n["flow"]=sum(u["runs"]*sum(u["takes"][g] for g in need) for u in by[s])/3600
            for g in need:
                key=f"store:{g}:{s}"; add(key,"store",z,good=g); n["ends"].append(end((0,0,0),out,"out",extra=key))
                if g not in made: items.append(end((0,0,0),sides,"in",extra=key))
            n["ends"]+=[end(u["spots"]["input_bus"][0],[h.blocks[u["spots"]["input_bus"][0]]["front"]],"in") if u["multi"] else end(u["at"],low(u),"in") for u in by[s]]
    for s in steps:
        if by[s][0].get("fuel"): continue
        got=solid(by[s][0],"makes")
        if not got: continue
        n=itemnet(s+":out"); n["flow"]=sum(u["runs"]*sum(u["makes"][g] for g in got) for u in by[s])/3600
        n["ends"]+=[end(u["spots"]["output_bus"][0],[h.blocks[u["spots"]["output_bus"][0]]["front"]],"out") if u["multi"] else end(u.get("drain") or u["at"],[h.back],"out") for u in by[s]]
        leave=False
        for g in got:
            homes=[k for k,e in extra.items() if e["kind"]=="store" and e["good"]==g]
            n["ends"]+=[end((0,0,0),sides,"in",extra=k) for k in homes]; leave|=not homes or g==P or g in plan["byproducts"]
        if leave:
            key="chest:"+s; add(key,"chest",[u["z"] for u in by[s]]); n["ends"].append(end((0,0,0),[h.front,"north","south"],"rest",extra=key))
            conv=f["covers"]["conveyor"]; items.append(end((0,0,0),[h.front,"north","south"],"out",dict(cover="conveyor",mode="import",name=conv["name"].replace("{T}",T)),"pipe",extra=key))
    if items: itemnet("lane:items"+h.gate).update(medium="items",ends=[end(h.ports["items"],list(SIDE),"lane"),*items],flow=0)
    # Power. Each transformer feeds its own few machines: with two on one cable the far one could fill a machine with weak amps.
    spine=f["rules"]["spine"][tier]; ins=f["blocks"]["transformer"]["amps_in"]; own=bool(hot); feed=dict(key=("grid:"+plan["line"] if own else "feed:"+spine+h.gate),cls="cable",medium=spine,ends=[] if own else [end(h.ports["power"],list(SIDE),"lane")],flow=0); groups=[]; full=f["blocks"]["transformer"]["amps_out"]*0.9; burn=[]
    amps=lambda u:power.accepts(max(1,u["eu"]),T,u["hatches"] if u["multi"] else 0); cable=lambda key,ends:nets.setdefault(key,dict(key=key,cls="cable",medium=T,ends=ends,flow=0))
    for u in sorted(us,key=lambda u:u["z"]):
        if u.get("fuel"): burn.append(u); continue
        if u["multi"] and not u["spots"].get("energy"): continue  # Runs without power.
        if u["multi"]:
            spots=u["spots"].get("energy",()); mine=[end(s,[h.blocks[s]["front"]],"in",amps=amps(u)/len(spots)) for s in spots]
            if spine!=T and power.reach(max(1,u["eu"]),T,f["cables"][tier][0],u["hatches"])<f["rules"]["short"]:  # A few blocks of cable would already starve it, so the transformer touches the first hatch.
                key="transformer:"+u["id"]; at=go(spots[0],h.back); extra[key]=dict(key=key,kind="transformer",z=at[2],front="up",fixed=at,mode="down")
                feed["ends"].append(end((0,0,0),["up"],"in",extra=key,amps=ins))
                if len(spots)>1: cable("power:"+u["id"],[end((0,0,0),["north","south",h.back],"source",extra=key),*mine[1:]])
                continue
        else: mine=[end(u["at"],low(u),"in",amps=amps(u))]
        need=u["eu"]/(power.volts(T)*0.85)
        for side,c in (u.get("canners") or {}).items(): mine.append(end(c,ports_of(u,side),"in",amps=1)); need+=1/power.volts(T)
        if not groups or spine!=T and (groups[-1][0]+need>full or power.volts(T)<=32 and u["z"]-groups[-1][2][0]>f["rules"]["span"]): groups.append([0,[],[]])
        g=groups[-1]; g[0]+=need; g[1]+=mine; g[2].append(u["z"])
    if spine==T: feed["ends"]+=[e for g in groups for e in g[1]]+[end(u["at"],[h.back],"gen",amps=0) for u in burn]
    else:
        for i,(_,mine,zs) in enumerate(groups):
            key=f"transformer:{i+1}"; add(key,"transformer",zs,mode="down"); extra[key]["front"]="up"
            feed["ends"].append(end((0,0,0),["up"],"in",extra=key,amps=ins)); cable(f"power:{plan['line']}:{i+1}",[end((0,0,0),[h.front,"north","south"],"source",extra=key),*mine])
        for i in range(0,len(burn),4):  # What the generators make goes up one tier and into the feed.
            some=burn[i:i+4]; key=f"transformer:up{i//4+1}"; add(key,"transformer",[u["z"] for u in some],mode="up"); extra[key]["front"]="up"
            cable(f"power:{plan['line']}:up{i//4+1}",[end(u["at"],[h.back],"gen",amps=0) for u in some]+[end((0,0,0),[h.front,"north","south"],"in",extra=key,amps=len(some))]); feed["ends"].insert(0,end((0,0,0),["up"],"gen",extra=key,amps=0))
    if len(feed["ends"])>1: nets["feed"]=feed
    return extra,[n for n in nets.values() if len(n["ends"])>1]


def park(h,extra,tier,shake=0,crowd=()):
    """Tanks, chests and transformers stand in one row of the service strip, or in a second one behind it, one block apart, close to what they serve."""
    f=h.f; rows=[h.strip[min(n,len(h.strip))-1] for n in f["rules"]["park"]]; used=set(); spots={}
    room=[(x,y,z) for x in dict.fromkeys(rows) for y in (1,3) for z in range(h.lo-4,h.hi+5) if far(h.plot,z)>=h.p["rules"]["front_edge"]+1 and h.free((x,y,z))]
    todo=sorted(extra.values(),key=lambda e:(e["z"],e["key"]))
    if shake: todo=todo[shake%len(todo):]+todo[:shake%len(todo)]; todo=todo[::-1] if shake%2 else todo
    for e in todo:
        at=e.get("fixed")
        if not at:
            ok=[c for c in room if not {c,*base.near(c)}&used and c not in h.blocks]
            if not ok: raise LayoutError("the service strip is too short for the tanks and chests")
            at=min(ok,key=lambda c:(abs(c[2]-e["z"])+1.5*(c[1]>1)+4*(c[0]!=rows[0])+sum(n*max(0,3-abs(q[2]-c[2])-abs(q[1]-c[1])) for q,n in crowd.items()),c)); used.add(at)
        spots[e["key"]]=h.put(at,e["kind"],front=e["front"],**{k:e[k] for k in ("good","mode","overflow") if k in e},**({"auto":True,"input_from_output":False} if e["kind"] in ("tank","store") else {}),key=e["key"],**named(f,e["kind"],tier))
    return spots


# Joining them

def route(h,nets,limit=24):
    """Lays all networks at once and lets them fight for the blocks: a block two of them want gets dearer until one goes around."""
    occ=defaultdict(set); hist=Counter(); trees=[None]*len(nets); near=base.near; doors=[]; ways=[{} for _ in nets]  # ways: from each block the ones a network may go on to.
    fixed={}
    def usable(c,n):
        k=(c,n["cls"],n["medium"])
        if k not in fixed: fixed[k]=h.free(c) and all(s[0]!=n["cls"] or s[1]==n["medium"] or (s[1] in LANE and s[1]==n.get("lane")) for s in (h.static[q] for q in near(c) if q in h.static))
        return fixed[k]
    for n in nets:
        n["lane"]=next((h.static[e["at"]][1] for e in n["ends"] if e["role"]=="lane"),None)
        doors.append([[(go(e["at"],s),s) for s in e["faces"] if usable(go(e["at"],s),n)] for e in n["ends"]])
        n["old"]=[c for c,s in h.static.items() if s[2]==n["key"]]
        for e,d in zip(n["ends"],doors[-1]):
            if not d and not (e["role"]=="lane" and n["old"]): raise LayoutError(f"{n['key']} has no free block beside {e['at']}")
    clash=lambda i,j: nets[i]["cls"]==nets[j]["cls"] and nets[i]["medium"]!=nets[j]["medium"]
    def one(i,press):
        n=nets[i]; seen={}; way=ways[i]
        def price(c):
            if c not in seen:
                cost=(2.5 if n["key"].startswith("power") else 1)+(0.5 if c[1]<=2 else 0)+hist[c]+press*len(occ[c]-{i})
                for q in near(c):
                    for j in occ.get(q,()):
                        if j!=i: cost+=press if clash(i,j) else 0.1
                seen[c]=cost
            return seen[c]
        left=dict(enumerate(doors[i])); links=set(); ends={}; tree=set(n["old"])
        if tree: left={k:d for k,d in left.items() if n["ends"][k]["role"]!="lane"}
        start={c:0 for c in tree} if tree else {c:price(c) for c,_ in left[0]}
        while left:
            want=defaultdict(list)
            for k,d in left.items():
                for c,s in d: want[c].append((k,s))
            lo=[min(c[k] for c in want) for k in range(3)]; hi=[max(c[k] for c in want) for k in range(3)]
            away=lambda c:sum(lo[k]-c[k] if c[k]<lo[k] else c[k]-hi[k] if c[k]>hi[k] else 0 for k in range(3))  # Blocks still to go at least, so the search runs towards the goals.
            dist=dict(start); prev={}; done=set(); heap=[(v+away(c),c) for c,v in start.items()]; heapq.heapify(heap); hit=None
            while heap:
                v,c=heapq.heappop(heap)
                if c in done: continue
                done.add(c); v=dist[c]
                if c in want and (tree or any(k!=0 for k,_ in want[c])) and c not in n["old"]: hit=c; break
                if c not in way: way[c]=[q for q in near(c) if usable(q,n)]
                for q in way[c]:
                    if q in tree or q in done: continue
                    w=v+price(q)
                    if w<dist.get(q,1e18): dist[q]=w; prev[q]=c; heapq.heappush(heap,(w+away(q),q))
            if hit is None: e=LayoutError(f"{n['key']} finds no way to {[n['ends'][k]['at'] for k in left]}"); e.where=[n['ends'][k]['at'] for k in left]*4; raise e
            if not tree:  # The first way starts at a door of end 0.
                root=hit
                while root in prev: root=prev[root]
                ends[0]=(root,next(s for c,s in left.pop(0) if c==root))
            c=hit
            while c is not None and c not in tree:
                tree.add(c); p=prev.get(c)
                if p is not None: links.add((p,c))
                c=p
            for k,s in want[hit]:
                if k in left: ends[k]=(hit,s); left.pop(k)
            start={c:0 for c in tree}
        trees[i]=(tree-set(n["old"]),links,ends)
        for c in trees[i][0]: occ[c].add(i)
    def fights():
        bad=defaultdict(set)
        for c,o in list(occ.items()):
            if len(o)>1: bad[c]|=o
            for i in o:
                for q in near(c):
                    for j in occ.get(q,()):
                        if j!=i and clash(i,j): bad[c]|={i,j}
        return bad
    press=0.5; again=set(range(len(nets)))
    for turn in range(limit):
        for i in sorted(again,key=lambda i:(-len(nets[i]["ends"]) if turn%2 else len(nets[i]["ends"]),i)):
            if trees[i]:
                for c in trees[i][0]: occ[c].discard(i)
            one(i,press)
        bad=fights()
        if not bad: return trees
        if DEBUG: print(turn,round(press,1),{nets[i]["key"] for o in bad.values() for i in o},list(bad)[:6])
        for c in bad: hist[c]+=press
        press=min(press*1.25,12); again=set().union(*bad.values())
    e=LayoutError("the pipes still cross after "+str(limit)+" tries: "+", ".join(sorted(nets[i]["key"] for i in again))); e.where=list(bad); raise e


def tree_amps(net):
    """Amps that each block of a cable has to carry at worst. With several sources every block may have to carry everything."""
    ends=net["ends"]; total=sum(e.get("amps",0) for e in ends); feeds=[e for e in ends if e["role"] in ("lane","source","gen")]; cells={tuple(c) for c in net["cells"]}
    if len(feeds)!=1: return dict.fromkeys(cells,total)
    side=defaultdict(set)
    for a,b in net["links"]: side[tuple(a)].add(tuple(b)); side[tuple(b)].add(tuple(a))
    load=Counter()
    for e in ends: load[tuple(e["cell"])]+=e.get("amps",0)
    root=tuple(feeds[0]["cell"]); line=[root]; up={root:None}
    for c in line:
        for q in side[c]:
            if q not in up: up[q]=c; line.append(q)
    for c in reversed(line):
        if up[c]: load[up[c]]+=load[c]
    return {c:load[c] for c in cells}

def wire(tier,amps,f):
    """Thinnest cable that holds the amps, in the best material we know for the tier."""
    for m in f["cables"][tier.lower()]:
        size=next((t for t in power.DATA["rules"]["cable"]["thickness"] if t*power.DATA["cables"][m]["amps"]>=amps),None)
        if size: return m,size
    raise LayoutError(f"no {tier} cable holds {amps} amps")

def step_side(a,b): return next(s for s,d in SIDE.items() if (a[0]+d[0],a[1]+d[1],a[2]+d[2])==tuple(b))


def lay(h,nets,trees,tier,before,f):
    """Turns the ways into pipes and cables with open sides, covers and sizes. Gives the networks and what changes on older ones."""
    records=[]; change={}; older={n["key"]:n for l in before for n in l["nets"]}
    for n,(cells,links,ends) in zip(nets,trees):
        opened=defaultdict(set); covers=defaultdict(dict); done=[]
        for a,b in links: opened[a].add(step_side(a,b)); opened[b].add(step_side(b,a))
        for k,e in enumerate(n["ends"]):
            if k not in ends: continue
            c,s=ends[k]; opened[c].add(BACK[s])
            if e["cover"]:
                if e["on"]=="block": h.blocks[e["at"]].setdefault("covers",{})[s]=dict(e["cover"])
                else: covers[c][BACK[s]]=dict(e["cover"])
            done.append(dict(at=list(e["at"]),side=s,cell=list(c),role=e["role"],**({"amps":e["amps"]} if "amps" in e else {})))
        old=older.get(n["key"]); whole=dict(key=n["key"],cls=n["cls"],medium=n["medium"],flow=round(n["flow"],3),cells=[list(c) for c in sorted(cells)],links=[[list(a),list(b)] for a,b in sorted(links)],ends=done)
        if old: whole=dict(whole,cells=old["cells"]+whole["cells"],links=old["links"]+whole["links"],ends=old["ends"]+whole["ends"],flow=old["flow"]+whole["flow"])
        amps=tree_amps(whole) if n["cls"]=="cable" else {}
        kind=next((p for p in f["pipes"]["fluid"] if p["litres_s"]>=n.get("spare",2)*whole["flow"]),None) if n["cls"]=="fluid" else None
        if n["cls"]=="fluid" and not kind: raise LayoutError(f"no pipe is wide enough for {n['key']}")
        rest={tuple(ends[k][0]) for k,e in enumerate(n["ends"]) if e["role"]=="rest"} if any(e.get("extra","").startswith("store") for e in n["ends"]) else set()
        for c in sorted(cells|{tuple(c) for c in (old or {}).get("cells",())}):
            if n["cls"]=="cable": m,size=wire(n["medium"],amps[c],f); what=dict(block=f"{size}x {m} Cable",id=None,size=size,material=m,amps=amps[c])
            elif n["cls"]=="fluid": what=dict(block=kind["name"],id=kind["id"])
            else: p=f["pipes"]["restrictive" if c in rest else "item"]; what=dict(block=p["name"],id=p["id"])
            if c in cells: h.put(c,"pipe",cls=n["cls"],net=n["key"],open=sorted(opened[c]),**what,**({"covers":covers[c]} if c in covers else {}))
            elif opened.get(c) or n["cls"]!="item": change[c]=dict(at=list(c),net=n["key"],open=sorted(opened.get(c,())),**what)
        if len(rest)>0 and any(sum(tuple(e["cell"])==c for e in done)>1 or len(opened[c])>2 for c in rest): raise LayoutError(f"the chest of {n['key']} does not stand at the end of its pipe")
        records.append(whole)
    was={tuple(b["at"]):b for l in before for b in l["blocks"]}; was.update({tuple(c["at"]):{**was[tuple(c["at"])],**c,"open":sorted({*was[tuple(c["at"])]["open"],*c["open"]})} for l in before for c in l["changes"]})
    change={c:x for c,x in change.items() if x["open"] or x["block"]!=was[c]["block"]}
    return records,list(change.values())


# The whole line

def plan(name,per_hour=None,tier=None,until="iv",p=None,before=(),book=None,f=None,large=False):
    """Everything to build for one line. before holds layouts that already stand in the same base plan."""
    book=book or lines.load(); f=f or facts(); numbers=lines.plan(book,name,per_hour,tier,large); tier=numbers["tier"]; p=p or base.plan(until); ages=base.facts()["ages"]
    if bad:=gaps(book,numbers,f): raise LayoutError("; ".join(bad))
    us=units(book,numbers,f)
    spine=f["rules"]["spine"][tier]; T=tier.upper(); eu=sum(u["eu"]+len(u["cell"] or ()) for u in us); station=tier in f["rules"]["station"]; made=0
    def burners(g,n,kind): return [dict(id=f"burn_{g}#{i+1}",step="burn_"+g,machine=kind,fuel=g,tier=tier,eu=0,multi=False,hatches=0,cell=None,ring=False,circuit=None,takes={},makes={},runs=0) for i in range(n)]
    for g,b in numbers["byproducts"].items():
        fuel=book["goods"][g].get("fuel")
        if fluid(book,g) and fuel and (station or g not in f["lanes"]) and tier in f["generator"]["efficiency"]:
            out=b["per_hour"]/3600/20*fuel*f["generator"]["efficiency"][tier]; made+=out; us+=burners(g,math.ceil(out/power.volts(T)),"generator")
    if station:  # The cable from the power house would eat too much, so the line has its own turbines on the steam lane.
        us+=burners("steam",math.ceil(max(eu*f["rules"]["station_reserve"]-f["rules"]["fuel_share"]*made,eu/4)/power.volts(T)),"steam_turbine")
    hall=hall_of(p,us,f); plot=next((q for q in p["plots"] if q["id"]==hall),None)
    if not plot: raise LayoutError(f"the base plan has no hall {hall}")
    need=Counter(f["slots"][u["machine"]] for u in us if u["multi"]); small=[u for u in us if not u["multi"]]; before=[l for l in before if l["hall"]==hall]; taken={i for l in before for i in l["slots"]}
    fault=None; skip=set(); done=None
    while not done and len(skip)<f["rules"]["windows"]:
        pick=window(plot,need,small,tier,ages,taken,f,skip)
        if not pick:
            if fault: break
            raise LayoutError(f"no {len(us)} free places beside each other in the hall {hall} in {tier}")
        skip.add(tuple(pick))
        always=[]
        blocks=base.way(p,Hall(p,plot,pick,before,f).ports["power"]); loss=min(1,blocks/power.volts(spine)); hot=sum(u.get("fuel")=="steam" for u in us)
        if station: always.append(f"power: {hot} {T} steam turbines of its own, {hot*power.generator('steam',T,'steam')['litres']:.0f} litres of steam a second at full load")
        elif loss>f["rules"]["loss_note"]: always.append(f"power: {spine} loses {loss:.0%} on the way from the power house to this hall")
        more=window(plot,need,small,tier,ages,taken|set(pick),f)
        if not more: always.append(f"no room in this hall to double the line in {tier}")
        for u in us:  # On a long cable a third energy hatch lets enough amps in.
            if u["multi"] and not u["hand"] and spine==T:
                while u["hatches"]<len(f["templates"][u["machine"]]["energy"]) and power.reach(max(1,u["eu"]),T,f["cables"][tier][0],u["hatches"])<blocks+f["rules"]["way_inside"]: u["hatches"]+=1
        crowd=Counter()
        for shake in range(f["rules"]["tries"]):
            try:
                us=[{k:v for k,v in u.items() if k not in ("at","canners","buffer","drain","spots","z")} for u in us]; h=Hall(p,plot,pick,before,f); left=list(h.slots); notes=[]; supply={}
                for u in us:
                    if u["multi"]: s=next(s for s in left if s["key"]==f["slots"][u["machine"]]); left.remove(s); multiblock(h,u,s,book)
                tiny=[u for u in us if not u["multi"]]
                for u,(s,a) in zip(tiny,seat(left,tiny)):
                    deep=s["box"][3]-s["box"][0]+1; c=h.at(s,a,deep-2 if u["cell"] else deep-1,2 if u.get("high") else 1)
                    if u.get("fuel"): h.put(c,"generator",front=h.back,fuel=u["fuel"],unit=u["id"],**named(f,u["machine"],tier)); h.shut|={go(c,h.front,n)[:1]+(y,c[2]) for n in (1,2) for y in (1,2)}; u.update(at=c,z=c[2])
                    else: single(h,u,c,book)
                extra,nets=flows(h,us,book,numbers,f,notes,supply); spots=park(h,extra,tier,shake,crowd); older={n["key"] for l in before for n in l["nets"]}
                for n in nets:
                    if n["key"] in older and not n["key"].startswith(("lane:","feed:")):  # A second line of the same kind keeps its own pipes.
                        k=n["key"]; n["key"]=next(f"{k}~{i}" for i in range(2,99) if f"{k}~{i}" not in older); n["medium"]=n["key"] if n["cls"]=="item" else n["medium"]
                    for e in n["ends"]:
                        if e.get("extra"): e["at"]=spots[e["extra"]]
                trees=route(h,nets,24+10*shake); records,changes=lay(h,nets,trees,tier,before,f)
                out=dict(line=name,version=f["version"],per_hour=numbers["per_hour"],tier=tier,until=p["until"],hall=hall,front=h.slots[0]["front"],slots=pick,reserve=more or [],
                    units=[dict(id=u["id"],step=u["step"],machine=u["machine"],at=list(u["at"]),runs=u["runs"],**({"fuel":u["fuel"]} if u.get("fuel") else {})) for u in us],
                    blocks=sorted(h.blocks.values(),key=lambda b:(b["at"][1],b["at"][2],b["at"][0])),air=[list(c) for c in sorted(h.shut-{tuple(b["at"]) for l in before for b in l["blocks"]}-{tuple(c) for l in before for c in l["air"]})],nets=records,changes=changes,notes=notes+always)
                if wrong:=check(out,p,before,book,f): raise LayoutError(wrong[0])
                done=out; break
            except LayoutError as e: fault=e; crowd.update(e.where)
    if not done: raise LayoutError(f"{name}: {fault}")
    out=done
    out["steps"]=order(out,f); out["craft"]=craft(out)
    return out


def order(l,f):
    """Building steps. Each one ends with something to look at before the next begins, and power comes last."""
    out=[]; blocks=l["blocks"]; spot=lambda b:b["at"]
    def step(do,what,look,**k):
        if any(k.values()): out.append(dict(n=len(out)+1,do=do,what=what,check=look,**k))
    step("place","Machines of many blocks, from the floor up, the controllers last","The controller says that the structure is complete. The hollow middle is empty and the muffler has air",blocks=[spot(b) for b in blocks if b["kind"] in ("casing","energy","input_bus","input_hatch","output_bus","output_hatch","maintenance","muffler")]+[spot(b) for b in blocks if b["kind"]=="controller"])
    step("place","Small machines, screen to the aisle","Main face and output face are as planned",blocks=[spot(b) for b in blocks if b["kind"] in ("machine","canner","generator","buffer","drain")])
    step("place","Tanks, chests and transformers in the service strip","Fronts are as planned, transformers step down",blocks=[spot(b) for b in blocks if b["kind"] in ("tank","store","chest","transformer")])
    for cls,word in (("fluid","pipe"),("item","item pipe"),("cable","cable")):
        for n in l["nets"]:
            mine=[spot(b) for b in blocks if b["kind"]=="pipe" and b["net"]==n["key"]]
            if n["cls"]==cls and mine and not n["key"].startswith(("feed","grid")): step("pipe",f"{n['key']}: {len(mine)} blocks of {word}, in its own colour","Only the listed sides are open, nothing else is joined",net=n["key"],blocks=mine)
    step("cover","Covers: pumps, conveyors and filters","Each cover has the mode and the filter of the plan",covers=[dict(at=b["at"],side=s,**c) for b in blocks for s,c in b.get("covers",{}).items()])
    sets=[]
    for b in blocks:
        todo={}
        if b.get("circuit") is not None: todo["circuit"]=b["circuit"]
        if b["kind"] in ("tank","store","drain"): todo["lock"]=b["good"]; todo["auto_output"]=True
        if b.get("overflow"): todo["void_overflow"]=True
        if b.get("cells"): todo["empty_cells"]=b["cells"]
        if "items_out" in b: todo.update(items_out=b["items_out"],fluids_out=b["fluids_out"],input_from_output=b["input_from_output"])
        if b.get("one_stack"): todo["one_stack_of_each"]=True
        if todo: sets.append(dict(at=b["at"],**todo))
    step("set","Circuits, locks, output buttons and empty cells","Read back every setting",settings=sets)
    old=[dict(c) for c in l["changes"]]
    step("change","Open sides on older pipes and lay thicker cable where this line joins them, with the power off","The older line still runs",changes=old)
    step("start","Water, gas and chests first. One run of every machine by hand","Each good arrives where it should and nothing else is in the pipe",nets=[n["key"] for n in l["nets"] if n["cls"]!="cable"])
    feed=[spot(b) for b in blocks if b["kind"]=="pipe" and b["net"].startswith(("feed","grid"))]
    step("pipe",f"Cable to the power port, {len(feed)} blocks, the block at the port last","Every machine shows a full store of energy, no cable is hot",blocks=feed)
    return out


def craft(l):
    """What to make before the first block is placed, biggest batches first."""
    need=Counter(b["block"] for b in l["blocks"])
    for b in l["blocks"]:
        for c in b.get("covers",{}).values(): need[c.get("name") or c["cover"].replace("_"," ").title()]+=1
        if b.get("cells"): need["Empty Cell"]+=b["cells"]
    for c in l["changes"]:
        if c.get("size"): need[c["block"]]+=1
    return dict(sorted(need.items(),key=lambda x:(-x[1],x[0])))


# Looking for mistakes. This part reads only the blocks and what the line needs, not how the router came to them.

def check(l,p=None,before=(),book=None,f=None):
    """Everything that is wrong with a layout, as sentences. An empty list means it holds."""
    book=book or lines.load(); f=f or facts(); p=p or base.plan(l["until"]); bad=[]; tier=l["tier"]; T=tier.upper(); numbers=lines.plan(book,l["line"],l["per_hour"],tier)
    plot=next(q for q in p["plots"] if q["id"]==l["hall"]); mine=[plot["slots"][i] for i in l["slots"]]; spine=f["rules"]["spine"][tier]
    before=[o for o in before if o["hall"]==l["hall"]]  # Nothing crosses from one hall to the next.
    # What stands where
    B={}; own=set()
    for old in before:
        for b in old["blocks"]: B[tuple(b["at"])]=b
        for c in old["changes"]:
            c_=tuple(c["at"])
            if c_ in B: B[c_]={**B[c_],**c,"open":sorted({*B[c_]["open"],*c["open"]})}
    for b in l["blocks"]:
        c=tuple(b["at"])
        if c in B: bad.append(f"{b['block']} and {B[c]['block']} overlap at {c}")
        B[c]=b; own.add(c)
    for c in l["changes"]:
        c_=tuple(c["at"])
        if c_ not in B or B[c_]["kind"]!="pipe": bad.append(f"there is no older pipe at {c_} to change"); continue
        B[c_]={**B[c_],**c,"open":sorted({*B[c_].get("open",()),*c["open"]})}
    lane={tuple(c):k["id"] for k in p["lanes"] for br in k["branches"]+k["gates"] for c in br["cells"]}; ports={tuple(br["port"]):k["id"] for k in p["lanes"] for br in k["branches"]+k["gates"] if br["plot"]==l["hall"]}
    others=[(i,s) for i,s in enumerate(plot["slots"]) if i not in l["slots"]]; roof=[r for r in plot["roofs"]]; head=f["rules"]["head"]; inside=plot["box"]; edge=p["rules"]["front_edge"]
    for c in own:
        x,y,z=c; b=B[c]; name=f"{b['block']} at {c}"
        if c in lane: bad.append(f"{name} stands in the lane {lane[c]}")
        if not (inside[0]<=x<=inside[3] and 1<=y and inside[2]<=z<=inside[5]): bad.append(f"{name} is outside of the hall")
        for i,s in others:
            o=s["box"]
            if o[0]<=x<=o[3] and o[2]<=z<=o[5]: bad.append(f"{name} stands on the place of {s['name']}"+(" that is kept free to double the line" if i in l["reserve"] else ""))
        if y<=head and far(plot,z)<edge-1: bad.append(f"{name} blocks the way at the front of the hall")
        if y<=head and any((s["front"]=="west" and s["box"][0]-p["rules"]["aisle"]<=x<s["box"][0] or s["front"]=="east" and s["box"][3]<x<=s["box"][3]+p["rules"]["aisle"]) and s["box"][2]<=z<=s["box"][5] for s in mine): bad.append(f"{name} blocks the aisle")
        over=[r for r in roof if r[0]<=x<=r[3] and r[2]<=z<=r[5]]
        if b["kind"]!="pipe" and not over: bad.append(f"rain reaches {name}")
        if any(y>=r[1] for r in over): bad.append(f"{name} is in the roof")
    kind=lambda c:B[c]["kind"] if c in B else None; U=defaultdict(list)
    for c in own:
        if "unit" in B[c]: U[B[c]["unit"]].append(c)
    mode=lambda b,s:b.get("covers",{}).get(s,{})
    want=units(book,numbers,f)
    for u in want: u["hatches"]=max(u["hatches"],sum(B[c]["kind"]=="energy" for c in U.get(u["id"],())))  # More of them than the least is fine.
    # Pipes and cables: which blocks are one network, and what do they touch
    net={}; ends=defaultdict(list); members=defaultdict(list)
    def same(a,b): return kind(b)=="pipe" and B[a]["cls"]==B[b]["cls"]
    for c0 in sorted(c for c in B if kind(c)=="pipe"):
        if c0 in net: continue
        k=len(members); line=[c0]; net[c0]=k
        for c in line:
            members[k].append(c)
            for s in B[c]["open"]:
                q=go(c,s)
                if same(c,q):
                    if BACK[s] not in B[q]["open"]: bad.append(f"the pipes at {c} and {q} are open on one side only")
                    if q not in net: net[q]=k; line.append(q)
                elif q in ports and LANE[ports[q]]==B[c]["cls"]: ends[k].append((q,BACK[s],c))
                elif q in B and kind(q) not in ("casing","pipe"): ends[k].append((q,BACK[s],c))
                else: bad.append(f"the pipe at {c} is open to nothing at {q}")
    port_good=lambda q:good_of(f,ports[q])
    # Fluids and items: let everything run until nothing new arrives
    recipe={u["id"]:u for u in want}; raw=set(g for g in numbers["needs"] if not fluid(book,g)); carry=defaultdict(set); holds=defaultdict(set); got=defaultdict(set); gone=defaultdict(set); lost=set(); wrong=set()
    for old in before: raw|={b["good"] for b in old["blocks"] if b["kind"]=="store"}
    def gives(c,face,cls):
        """What this block pushes out through the face on its own or by a cover."""
        b=B.get(c)
        if b is None: return {port_good(c)} if cls=="fluid" else set(raw)
        k=b["kind"]; u=recipe.get(b.get("unit")); cov=mode(b,face); wet=cls=="fluid"
        if k in ("machine","canner"):
            if face==b["main"]: return set()
            if k=="canner": out={b["good"]} if b["mode"]=="empty" and wet else set()
            else: out={g for g in (u["makes"] if u else ()) if fluid(book,g)==wet and not cell(u,"out",g)}
            pushed=face==b["front"] and b["fluids_out" if wet else "items_out"]
            return out if pushed or cov.get("cover")==("pump" if wet else "conveyor") and cov.get("mode")=="export" else set()
        if k=="output_hatch": return {b["good"]} if wet and face==b["front"] else set()
        if k=="output_bus": return {g for g in (u["makes"] if u else ()) if not fluid(book,g)} if not wet and face==b["front"] else set()
        if k in (("tank",) if wet else ("store","drain")): return holds[c] if face==b["front"] and b["auto"] else set()
        return set()
    def takes(c,face,cls,g,pipe):
        """Whether the block lets the good in. A small machine takes every solid that comes, also a wrong one."""
        b=B.get(c); wet=cls=="fluid"
        if mode(B[pipe],BACK[face]).get("mode")=="import": return False
        if b is None: return ports[c]=="items" if not wet else port_good(c)==g
        k=b["kind"]; cov=mode(b,face)
        if cov.get("mode")=="export" or cov.get("cover")=="fluid_filter" and wet and cov["good"]!=g: return False
        if k in ("machine","canner"): return face!=b["main"] and (face!=b["front"] or b["input_from_output"]) and not (k=="canner" and (not wet or b["mode"]=="empty"))
        if k==("input_hatch" if wet else "input_bus"): return face==b["front"]
        if k==("tank" if wet else "store"): return (face!=b["front"] or b["input_from_output"]) and b["good"]==g
        return k=="chest" and not wet or k=="generator" and wet and face!=b["front"] and b["fuel"]==g
    for c in own:  # Another line brings these, and the plan says so.
        if kind(c)=="tank" and any(n.startswith(B[c]["good"]+": no lane brings it") for n in l["notes"]): holds[c].add(B[c]["good"])
    for c in own:  # A drain pulls its solid out of the chest between the canning machines.
        if kind(c)=="drain":
            b=B[c]; u=recipe.get(b["unit"]); s=next((s for s,x in b.get("covers",{}).items() if x.get("cover")=="filter_conveyor" and x["mode"]=="import" and x["item"]==b["good"]),None)
            if s and kind(go(c,s))=="buffer" and u and b["good"] in u["makes"]: holds[c].add(b["good"])
    moving=True
    while moving:
        moving=False
        for k,cells in members.items():
            cls=B[cells[0]]["cls"]
            if cls=="cable": continue
            new=set()
            for c,face,pipe in ends[k]:
                new|=gives(c,face,cls)
                if mode(B[pipe],BACK[face]).get("mode")=="import" and kind(c) in ("chest","store"): new|=holds[c]
            if not new<=carry[k]: carry[k]|=new; moving=True
            for c,face,pipe in ends[k]:
                for g in carry[k]:
                    if takes(c,face,cls,g,pipe):
                        if g not in holds[c] and c in B: holds[c].add(g); moving=True
    where=lambda k:", ".join(sorted({B[c]["net"] for c in members[k]}))
    for k,cells in members.items():
        cls=B[cells[0]]["cls"]
        if cls=="fluid" and len(carry[k])>1: bad.append(f"{' and '.join(sorted(carry[k]))} run into the same pipe: {where(k)}")
        if cls!="cable" and not carry[k] and own&set(cells): bad.append(f"nothing flows in {where(k)}")
        for c in cells:
            if c not in own: continue
            for q in base.near(c):
                if same(c,q) and net[q]!=k:
                    a,b=(carry[k],carry[net[q]]) if cls=="fluid" else (k,net[q])
                    if cls!="cable" and a!=b and (cls=="item" or a|b!=a&b): bad.append(f"no block between {B[c]['net']} and {B[q]['net']} at {c}")
                elif q in lane and LANE[lane[q]]==cls and not (q in ports and any(e[0]==q for e in ends[k])):
                    g=good_of(f,lane[q])
                    if cls=="fluid" and carry[k]!={g} or cls=="cable" and lane[q]!="power": bad.append(f"no block between {B[c]['net']} and the lane {lane[q]} at {c}")
        for c,face,pipe in ends[k]:
            b=B.get(c)
            if b is None or c not in own: continue
            if face==b.get("main"): bad.append(f"{B[pipe]['net']} ends at the main face of {b['block']} at {c}, nothing goes through there")
            if cls=="item" and b["kind"]=="chest" and any(e[0] in ports for e in ends[k]) and mode(B[pipe],BACK[face]).get("mode")!="import": bad.append(f"the lane fills the chest at {c} with everything")
    for c in own:
        b=B[c]
        if b.get("overflow") and (not may_void(f,b["good"]) or b["good"]==numbers["product"]): bad.append(f"the tank at {c} throws {b['good']} away, and that is not allowed")
        if b["kind"] in ("machine","input_bus","input_hatch"):
            u=recipe.get(b["unit"])
            for g in sorted(holds[c]):
                if u and g not in u["takes"]: bad.append(f"{g} gets into {b['block']} at {c}, which does not use it")
            if b["kind"]=="input_bus" and u and sum(not fluid(book,g) for g in u["takes"])>f["blocks"]["input_bus"]["slots"].get(tier,25): bad.append(f"too few slots in {b['block']} at {c}")
            if b["kind"]=="input_bus" and len(holds[c])>1 and not b.get("one_stack"): bad.append(f"one good can fill the whole {b['block']} at {c}")
    # The chest for the rest must be farther away than the store of the good
    for k,cells in members.items():
        if B[cells[0]]["cls"]!="item" or not own&set(cells): continue
        homes={B[c]["good"]:(c,pipe) for c,_,pipe in ends[k] if kind(c)=="store" and c in own}; rest=[(c,pipe) for c,face,pipe in ends[k] if kind(c)=="chest" and mode(B[pipe],BACK[face]).get("mode")!="import"]
        weight=lambda c:f["pipes"]["restrictive"]["weight"] if B[c]["block"]==f["pipes"]["restrictive"]["name"] else 1
        for c,face,pipe in ends[k]:
            if kind(c) in ("output_bus","machine") and gives(c,face,"item"):
                dist={pipe:weight(pipe)}; heap=[(dist[pipe],pipe)]
                while heap:
                    v,q=heapq.heappop(heap)
                    for s in B[q]["open"]:
                        n=go(q,s)
                        if net.get(n)==k and v+weight(n)<dist.get(n,1e9): dist[n]=v+weight(n); heapq.heappush(heap,(dist[n],n))
                for g in gives(c,face,"item")&set(homes):
                    if any(dist.get(r,1e9)<=dist.get(homes[g][1],1e9) for _,r in rest): bad.append(f"{g} would go into the chest before its own store in {where(k)}")
    # Every machine is fed and emptied
    out_of=defaultdict(set)  # unit to goods that found a taker
    for k,cells in members.items():
        cls=B[cells[0]]["cls"]
        if cls=="cable": continue
        for c,face,pipe in ends[k]:
            if c not in own or "unit" not in B[c]: continue
            for g in gives(c,face,cls):
                if any(takes(d,fd,cls,g,pp) for d,fd,pp in ends[k] if (d,fd)!=(c,face)): out_of[B[c]["unit"]].add(g)
    if Counter(u["step"] for u in want)-Counter(u["step"] for u in l["units"]): bad.append("machines are missing for the rate")
    for u in want:
        cs=U.get(u["id"],[]); title=u["id"]
        if not cs: bad.append(f"{title} is not there"); continue
        fed=set().union(*(holds[c] for c in cs)) if cs else set(); exits=out_of[u["id"]]; body=next((c for c in cs if kind(c) in ("machine","controller")),None)
        for g in u["takes"] if not u["hand"] else ():
            if g not in fed: bad.append(f"{title} gets no {g}")
        for g in u["makes"] if not u["hand"] else ():
            if g not in exits: bad.append(f"nothing takes the {g} of {title}")
        if body is None: bad.append(f"{title} has no machine"); continue
        b=B[body]
        if not u["multi"] and (b["main"] in ("up","down") or b["main"]==b["front"]): bad.append(f"{title} cannot face that way")
        holder=[b] if not u["multi"] else [B[c] for c in cs if kind(c)=="input_bus"]
        if u["circuit"] is not None and not u["hand"] and not any(x.get("circuit")==u["circuit"] for x in holder): bad.append(f"{title} needs circuit {u['circuit']}")
        if u["ring"]: bad+=ring(u,body,B)
        elif u["cell"]:
            (side,(good,n)),=u["cell"].items(); q=go(body,b["front"]); can=B.get(q); need="fill" if side=="in" else "empty"
            if not can or can["kind"]!="canner" or can["mode"]!=need or can["good"]!=good: bad.append(f"{title} has no canning machine for its cells of {good}")
            elif go(q,can["front"])!=body or can["main"]==BACK[b["front"]] or not (b["items_out"] and can["items_out"] and b["input_from_output"] and can["input_from_output"]) or can.get("cells",0)<2*n: bad.append(f"the cells of {title} do not go round")
        elif not u["multi"] and b["input_from_output"] and b["items_out"]: bad.append(f"{title} takes its own products back in")
        if u["multi"]: bad+=structure(u,cs,B,book,f,mine,tier)
        for c in cs:  # Pumps are strong enough
            for s,cov in B[c].get("covers",{}).items():
                if cov["cover"]=="pump" and max(u["makes"].get(g,0) for g in u["makes"])*u["runs"]/3600>f["covers"]["pump"]["litres_s"].get(tier,1e9): bad.append(f"the pump of {title} is too slow")
    # Nothing stalls: every tank and chest has a way out, or the plan says that it does not
    product=numbers["product"]; leaving={c for k in members for c,face,pipe in ends[k] if gives(c,face,B[pipe]["cls"]) or mode(B[pipe],BACK[face]).get("mode")=="import"}
    for c in own:
        if kind(c) in ("tank","store","chest") and c not in leaving and not any(n.startswith(B[c].get("good","?")+":") for n in l["notes"]): bad.append(f"{B[c]['block']} at {c} fills up and has no way out")
        if kind(c) in ("tank","store") and not holds[c] and not any("no lane brings it" in n and n.startswith(B[c]["good"]+":") for n in l["notes"]): bad.append(f"nothing fills the {B[c]['block']} for {B[c]['good']} at {c}")
    for k,cells in members.items():
        for g in carry[k]:
            if B[cells[0]]["cls"]=="fluid" and own&set(cells):
                pipe=next(x for x in f["pipes"]["fluid"] if x["name"]==B[cells[0]]["block"])
                need=numbers["fluids"].get(g,0) if g!="steam" else numbers["fluids"].get(g,0)+sum(power.generator("steam",B[c]["block"].split()[0],"steam")["litres"] for c,_,_ in ends[k] if kind(c)=="generator")/f["rules"]["station_reserve"]
                if pipe["litres_s"]<need-1e-6: bad.append(f"the pipe for {g} is too thin")
    bad+=current(l,B,own,members,ends,net,ports,recipe,p,f,spine,T)
    bad+=access(l,B,own,plot,mine,p,f)
    return list(dict.fromkeys(bad))


def ring(u,body,B):
    """Machine and canning machines around one chest: each pulls only its own item out of it and pushes the rest back in."""
    b=B[body]; box=go(body,b["front"]); chest=B.get(box); title=u["id"]; bad=[]
    if not chest or chest["kind"]!="buffer": return [f"{title} has no chest for its cells"]
    if chest["cells"]<2*max(n for _,n in u["cell"].values()): bad.append(f"the cells of {title} do not go round: too few")
    def pulls(x,what,item):
        cov=x.get("covers",{}).get(x["front"],{})
        if cov.get("cover")!="filter_conveyor" or cov["mode"]!="import" or cov["item"]!=item or not (x["items_out"] and x["input_from_output"]): bad.append(f"the cells of {title} do not go round: {what} has to pull the {item} and push the rest back")
    pulls(b,"the machine",u["cell"]["in"][0]+" cell" if "in" in u["cell"] else "empty cell")
    for side,(good,_) in u["cell"].items():
        can=next((B[q] for q in map(lambda s:go(box,s),SIDE) if q in B and B[q]["kind"]=="canner" and B[q]["good"]==good and B[q]["mode"]==("fill" if side=="in" else "empty") and go(q,B[q]["front"])==box),None)
        if not can: bad.append(f"{title} has no canning machine for its cells of {good}")
        elif can["main"] in ("up","down",can["front"]): bad.append(f"the canning machine for the {good} of {title} cannot face that way")
        else: pulls(can,"the canning machine","empty cell" if side=="in" else good+" cell")
    return bad


def structure(u,cs,B,book,f,slots,tier):
    """The multiblock is whole, with its hatches where the game allows them."""
    t=form(u,book,f); w,d,tall=t["size"]; bad=[]; at=set(cs); title=u["id"]; have=Counter(B[c]["kind"] for c in cs)
    slot=next((s for s in slots if all(s["box"][0]<=c[0]<=s["box"][3] and s["box"][2]<=c[2]<=s["box"][5] for c in cs)),None)
    if not slot: return [f"{title} does not stand on its place"]
    b=slot["box"]; west=slot["front"]=="west"; spot=lambda a,e,y:((b[0]+e if west else b[3]-e),y,b[2]+a)
    for a in range(w):
        for e in range(d):
            for y in range(1,tall+1):
                c=spot(a,e,y); what=t["block"](a,e,y); hollow=what is None
                if hollow and c in B: bad.append(f"the middle of {title} must stay empty at {c}")
                if not hollow and c not in at: bad.append(f"{title} has a hole at {c}")
                if c not in at: continue
                k=B[c]["kind"]
                if k=="controller" and [a,e,y]!=t["controller"]: bad.append(f"the controller of {title} is in the wrong place")
                elif k=="muffler" and [a,e,y]!=t["muffler"][:3]: bad.append(f"the muffler of {title} is in the wrong place")
                elif k not in ("controller","casing","muffler") and k not in t["may"](a,e,y): bad.append(f"{title}: no {k} is allowed at {c}")
                if not hollow and what!=t["casing"] and B[c]["block"]!=what: bad.append(f"{title} needs a coil at {c}" if "Coil" in what else f"{title} needs {what} at {c}")
                if "by_layer" in t and k=="output_hatch" and (y<2 or (t["wet_out"][y-2:y-1] or [None])!=[B[c]["good"]]): bad.append(f"{title} does not give {B[c]['good']} on layer {y}")
                if "middle" in t and k=="input_hatch" and (B[c]["good"] in t["middle"])!=(a==w//2): bad.append(f"{title} takes {B[c]['good']} on another side than at {c}")
                if k not in ("casing","controller") and go(c,B[c]["front"]) in at: bad.append(f"{B[c]['block']} at {c} looks into the machine")
    plain=sum(B[c]["block"]==t["casing"] for c in cs)
    if plain<t.get("least",0): bad.append(f"{title} has {plain} of at least {t['least']} {t['casing']}")
    if "by_layer" in t and {B[c]["at"][1] for c in cs if B[c]["kind"]=="output_hatch"}!=set(range(2,tall+1)): bad.append(f"{title} has a layer without its hatch")
    for k,n in dict(controller=1,**({} if u["hand"] else dict(maintenance=int("maintenance" in t),energy=max(1,u["hatches"]) if t.get("energy") else 0)),**({"muffler":1} if "muffler" in t else {})).items():
        if have[k]<n: bad.append(f"{title} has {have[k]} of {n} {k}")
    for c in cs:
        if B[c]["kind"]=="muffler" and go(c,B[c]["front"]) in B: bad.append(f"the muffler of {title} has no air")
    return bad


def current(l,B,own,members,ends,net,ports,recipe,p,f,spine,T):
    """Voltage, loss and thickness of the cables, by power.cable."""
    bad=[]; tier=l["tier"]; reached=defaultdict(list); supply=Counter(); wants=Counter(); V=power.volts
    hall=lambda k:max((base.way(p,e[0]) for e in ends[k] if e[0] in ports),default=0)
    def source(c,face):
        if c in ports: return spine
        b=B[c]
        if b["kind"]=="transformer" and (face==b["front"])==(b["mode"]=="up"): return b["block"].rstrip(")").split()[-1 if b["mode"]=="up" else 0]
        if b["kind"]=="generator" and face==b["front"]: return b["block"].split()[0]
    amps_of=lambda u,c:power.accepts(max(1,u["eu"]),T,u["hatches"] if u["multi"] else 0)/(max(1,u["hatches"]) if u["multi"] else 1)
    for k,cells in members.items():
        if B[cells[0]]["cls"]!="cable": continue
        name=B[cells[0]]["net"]; src=[(source(c,face),c,pipe) for c,face,pipe in ends[k] if source(c,face)]; volts={s for s,_,_ in src}; load=Counter()
        if not own&set(cells): continue
        if len(volts)>1: bad.append(f"{' and '.join(sorted(volts))} meet in {name}")
        if not src: bad.append(f"{name} has no source"); continue
        v=max(volts,key=V)
        for c in cells:
            if power.index(power.DATA["cables"][B[c]["material"]]["tier"])<power.index(v): bad.append(f"the cable at {c} burns: {B[c]['material']} gets {v}")
            for q in base.near(c):
                if q in net and net[q]!=k and B[q]["cls"]=="cable":
                    other={source(e,s) for e,s,_ in ends[net[q]]}-{None}
                    if other and other!=volts: bad.append(f"no block between {name} and {B[q]['net']} at {c}")
        steps={}
        for _,c0,pipe in src:
            far_={pipe:1}; line=[pipe]
            for c in line:
                for s in B[c]["open"]:
                    q=go(c,s)
                    if net.get(q)==k and q not in far_: far_[q]=far_[c]+1; line.append(q)
            for c,n in far_.items(): steps[c]=max(steps.get(c,0),n)
        worst=0
        for c,face,pipe in ends[k]:
            if c in ports or source(c,face): continue
            b=B[c]; lossy=power.DATA["cables"][B[pipe]["material"]]["loss"]; extra=hall(k)
            if b["kind"]=="transformer":
                got=V(v)-lossy*(steps[pipe]+extra); load[pipe]+=2 if b["mode"]=="down" else len(src); reached[c].append(k)
                if b["mode"]=="up":
                    if v!=b["block"].split()[0]: bad.append(f"the transformer at {c} gets {v}")
                    continue
                if v!=b["block"].rstrip(")").split()[-1]: bad.append(f"the transformer at {c} gets {v}")
                if got*2<4*V(b["block"].split()[0]): bad.append(f"the transformer at {c} gets only {got} of {V(v)} volts")
            elif b["kind"] in ("machine","canner","energy"):
                if b["kind"]=="energy" and face!=b["front"] or face==b.get("main"): bad.append(f"power does not go into {b['block']} at {c} from there"); continue
                mine=b["block"].split()[0]; u=recipe.get(b["unit"])
                if V(v)>V(mine): bad.append(f"{b['block']} at {c} explodes: it gets {v}")
                eu=1 if b["kind"]=="canner" or not u else max(1,u["eu"]); r=power.cable(eu,mine,B[pipe]["material"],steps[pipe]+extra,u["hatches"] if u and u["multi"] else 0)
                if not r["ok"]: bad.append(f"{b['block']} at {c}: {', '.join(r['why'])}, {steps[pipe]+extra} blocks of cable")
                load[pipe]+=1 if b["kind"]=="canner" or not u else amps_of(u,c); wants[k]+=(r["amps"] or 0)/(max(1,u["hatches"]) if u and u["multi"] else 1); reached[c].append(k)
            else: bad.append(f"{name} ends at {b['block']} at {c}")
        supply[k]=0 if any(x[1] in ports for x in src) else sum(4 if B[x[1]].get("mode")=="down" else 1 for x in src)
        if supply[k] and wants[k]>supply[k]+1e-6: bad.append(f"the transformers of {name} give {supply[k]} amps, the machines take {wants[k]:.1f}")
        # The amps behind each block, seen from the source. A ring or several sources can put all of them anywhere.
        total=sum(load.values()); feeds=len(src); root=src[0][2]; up={root:None}; line=[root]
        for c in line:
            for s in B[c]["open"]:
                q=go(c,s)
                if net.get(q)==k and q not in up: up[q]=c; line.append(q)
        behind=Counter(load)
        for c in reversed(line):
            if up[c]: behind[up[c]]+=behind[c]
        for c in cells:
            need=total if feeds>1 else behind[c]
            if B[c]["size"]*power.DATA["cables"][B[c]["material"]]["amps"]<need-1e-6: bad.append(f"the cable at {c} is too thin for {need:g} amps")
    gens=[c for c in own if B[c]["kind"]=="generator"]
    if gens and not any(e[0] in ports for k in members if B[members[k][0]]["cls"]=="cable" and own&set(members[k]) for e in ends[k]):
        eu=sum(u["eu"]+len(u["cell"] or ()) for u in recipe.values()); gives=len(gens)*V(T)
        if gives<eu*f["rules"]["station_min"]: bad.append(f"the turbines give {gives} EU/t, the machines and the cables take {eu*f['rules']['station_min']:.0f}")
        if not any(B[c]["fuel"]=="steam" for c in gens): bad.append("without steam turbines the line cannot start")
    for c in own:
        b=B[c]
        if b["kind"] in ("machine","canner","energy") and not reached[c]:
            q=go(c,b["front"]); t=B.get(q)
            if b["kind"]=="energy" and t and t["kind"]=="transformer" and t["mode"]=="down" and BACK[b["front"]]!=t["front"]:
                if t["block"].split()[0]!=b["block"].split()[0]: bad.append(f"{b['block']} at {c} touches a transformer of another voltage")
                continue
            bad.append(f"no power for {b['block']} at {c}")
        if b["kind"]=="transformer" and not reached[c]: bad.append(f"no power for {b['block']} at {c}")
        if b["kind"]=="generator" and not any(c==e[0] and e[1]==b["front"] for k in members for e in ends[k]): bad.append(f"the power of {b['block']} at {c} goes nowhere")
    return bad


def access(l,B,own,plot,mine,p,f):
    """A person walks in from the corridor and gets to every screen, hatch, tank and chest."""
    bad=[]; box=plot["box"]; walls={(x,z) for s in plot["slots"] for x,z in base.cells(s["box"])}|{(c[0],c[2]) for c in B if c[1]<=f["rules"]["head"]}
    ground=set(base.cells(box)); hollow={(x,z) for s in mine for x,z in base.cells(s["box"]) if (x,z) not in {(c[0],c[2]) for c in B if c[1]<=2}}
    free=(ground-walls)|hollow; z0=max(z for _,z in ground) if plot["side"]=="north" else min(z for _,z in ground); line=[c for c in free if c[1]==z0]; seen=set(line)
    for x,z in line:
        for q in ((x+1,z),(x-1,z),(x,z+1),(x,z-1)):
            if q in free and q not in seen: seen.add(q); line.append(q)
    reach=f["rules"]["reach"]; near=lambda c:any((x,z) in seen and math.dist((x,1.6,z),c)<=reach+0.5 for x in range(c[0]-reach,c[0]+reach+1) for z in range(c[2]-reach,c[2]+reach+1))
    for c in own:
        b=B[c]
        if b["kind"] in ("controller","maintenance") or b["kind"]=="machine":
            q=go(c,b.get("main",b["front"]))
            if q in B or (q[0],q[2]) not in seen: bad.append(f"nobody can stand in front of {b['block']} at {c}")
        elif b["kind"] in ("tank","store","chest","transformer","canner","generator","buffer","drain") and not near(c): bad.append(f"nobody can reach {b['block']} at {c}")
    return bad


# Showing it

SIGN=dict(casing="#",controller="C",machine="M",canner="c",generator="G",energy="E",input_bus="I",output_bus="O",input_hatch="i",output_hatch="o",maintenance="w",muffler="m",tank="T",store="S",chest="X",transformer="t",buffer="B",drain="D")
def show(l):
    nets=[n["key"] for n in l["nets"]]; letters={k:"abdefghjklnpqrsuvxyz"[i%20] for i,k in enumerate(nets)}; own={tuple(b["at"]):b for b in l["blocks"]}
    small=[c for c in own if own[c]["kind"]!="pipe"]; zs=[c[2] for c in own]; xs=[c[0] for c in small]; x1,x2=min(xs)-2,max(xs)+2; z1,z2=min(zs),max(zs); rows=[f"{l['line']}: {l['per_hour']:g} an hour in {l['tier']}, hall {l['hall']}, x {x1} to {x2}, z {z1} to {z2}, north is up, screens look {l['front']}"]
    levels=range(1,max(c[1] for c in own)+1); rows.append("   ".join([""]+[f"y={y}".ljust(x2-x1+1) for y in levels]))
    for z in range(z1,z2+1): rows.append(f"{z:4} "+"   ".join("".join((letters[own[x,y,z]["net"]] if own[x,y,z]["kind"]=="pipe" else SIGN[own[x,y,z]["kind"]]) if (x,y,z) in own else "." for x in range(x1,x2+1)) for y in levels))
    rows.append("Blocks: "+", ".join(f"{s} {k.replace('_',' ')}" for k,s in SIGN.items() if any(b["kind"]==k for b in own.values()))); rows.append("Networks: "+", ".join(f"{letters[k]} {k}" for k in nets))
    rows+=["Note: "+n for n in l["notes"]]+["Free places to double it: "+(", ".join(map(str,l["reserve"])) or "none")]
    return "\n".join(rows)

def survey(until="iv",names=None):
    """Every line of the book: laid out, tried without success, or not possible yet, with the reason."""
    book=lines.load(); f=dict(facts()); f["rules"]=dict(f["rules"],tries=4,windows=4); p=base.plan(until)
    for n in names or book["lines"]:
        try: l=plan(n,p=p,book=book,f=f); yield n,"ok","; ".join(l["notes"])
        except (LayoutError,lines.LineError,ValueError) as e: yield n,"no",str(e)


def main(args):
    opts={}; words=[]; args=list(args)
    while args:
        a=args.pop(0)
        if a=="--rate": opts["per_hour"]=float(args.pop(0))
        elif a=="--tier": opts["tier"]=args.pop(0)
        elif a=="--until": opts["until"]=args.pop(0)
        else: words.append(a)
    if not words or words[0]=="help": print(__doc__); return 0
    do,names=words[0],words[1:]
    if do=="survey":
        for n,how,why in survey(opts.get("until","iv"),names): print(f"{how:<4}{n:<26}{why[:200]}",flush=True)
        return 0
    if not names: raise LayoutError("Name a line")
    p=base.plan(opts.get("until","iv")); done=[]; wrong=0
    for n in names:
        l=plan(n,p=p,before=done,**opts)
        if do=="check": bad=check(l,p,done); wrong+=len(bad); print(f"{n}: "+("; ".join(bad) or f"sound, {len(l['blocks'])} blocks in the hall {l['hall']}"))
        elif do=="show": print(show(l))
        elif do=="json": print(json.dumps(l))
        elif do=="steps":
            print("Craft first: "+", ".join(f"{c} {b}" for b,c in l["craft"].items()))
            for s in l["steps"]: print(f"{s['n']:3} {s['what']} | then: {s['check']}")
        else: raise LayoutError("Unknown word, try help")
        done.append(l)
    return 1 if wrong else 0

if __name__=="__main__":
    try: sys.exit(main(sys.argv[1:]))
    except (LayoutError,lines.LineError,ValueError) as e: sys.exit(str(e))
