"""The main ME controller for LuV and later: one network with thousands of channels, sent out through P2P tunnels.

    python packs/gtnh/backbone.py ores=300 smelting=200 circuits=500 chemistry=400     what to build for these halls
    python packs/gtnh/backbone.py --full --layers 2                                    prove the full size with a device on every channel

A controller face gives 32 channels, and one dense cable can carry no more. A tunnel puts the 32 channels of a face into ONE channel of a second network, the carrier.
So the main controller is a comb with a tunnel on almost every face, and the carrier has its own controller beside it. Each dense carrier cable then takes 32 tunnels, which is 1024 channels.
route() of ae2.py counts it all on the built thing, so the numbers are proven by the rule of the mod. Nothing of this was built in a game yet."""
import argparse,importlib.util,json,math,sys
from pathlib import Path

HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location("gtnh_ae2_core",HERE/"ae2.py"); ae=importlib.util.module_from_spec(spec); spec.loader.exec_module(ae)
PITCH=4; TRUNK=32; TAIL=8; COLORS="orange magenta light_blue yellow lime pink cyan purple blue green red black".split()

def comb(layers=1):
    """Main controller: a spine with four rods in each layer, and a column between the layers."""
    if not 1<=layers<=2: raise ValueError("One or two layers. A third is higher than the 7 blocks a controller may have")
    out=[(x,PITCH*l,z) for l in range(layers) for z in range(7) for x in range(7) if x==0 or z%2==0]
    return out+[(0,y,0) for y in range(1,PITCH) if layers>1]

def carrier(layer=0):
    """Carrier controller of a layer: two rods with three rungs."""
    y=PITCH*layer; return [(8,y+d,z) for d in (1,-1) for z in range(7)]+[(8,y,z) for z in (1,3,5)]

def faces(layers=1):
    """Every place for a tunnel at the main controller, row by row: (carrier number, cells of the row from the carrier on, {cell: sides})."""
    taken=set(comb(layers)); rows=[]
    for l in range(layers):
        y=PITCH*l
        for d,side in ((1,"down"),(-1,"up")):
            for z in (0,2,4,6):
                cells=[(x,y+d,z) for x in range(7,-1,-1) if (x,y+d,z) not in taken]
                rows.append((l,cells,{c:[side] for c in cells if c[0]<7}))
        for z in (1,3,5):
            cells=[(x,y,z) for x in range(7,2,-1)]; rows.append((l,cells,{c:["north","south"] for c in cells if c[0]<7}))
    return rows

def exits(layer):
    """Faces of the carrier controller where dense cables leave, in the order in which they can be laid."""
    y=PITCH*layer; return [(9,y+1,z) for z in range(7)]+[(9,y,z) for z in (1,3,5)]+[(9,y-1,z) for z in range(7)]

def size(layers=1):
    n=sum(len(s) for _,_,sides in faces(layers) for s in sides.values()); return dict(tunnels=n,channels=n*32,home=7*layers*32)

def share(halls,spare=1.25,layers=None):
    """Tunnels for each hall and the dense cables they travel on. halls: name -> devices. A hall keeps to one carrier cable where it fits."""
    want={h:max(1,math.ceil(round(n*spare/32,6))) for h,n in halls.items()}; total=sum(want.values())
    if layers is None: layers=next((l for l in (1,2) if size(l)["tunnels"]>=total),None)
    if not layers or size(layers)["tunnels"]<total: raise ValueError(f"{total} tunnels, but one network has {size(2)['tunnels']} at most. Give the biggest halls a network of their own")
    room=[sum(len(s) for l2,_,sides in faces(layers) if l2==l for s in sides.values()) for l in range(layers)]; lines=[]
    for h,n in sorted(want.items(),key=lambda t:(-t[1],t[0])):
        while n:
            part=min(n,TRUNK); l=max(range(layers),key=lambda i:(min(room[i],part),-i)); part=min(part,room[l])
            line=next((t for t in lines if t["layer"]==l and sum(t["halls"].values())+part<=TRUNK and part<TRUNK/4),None)   # small halls share a cable, big ones get their own
            if not line: line=dict(layer=l,halls={}); lines.append(line)
            line["halls"][h]=line["halls"].get(h,0)+part; room[l]-=part; n-=part
    for l in range(layers):
        if sum(t["layer"]==l for t in lines)>len(exits(l)): raise ValueError("More dense cables than faces at the carrier. Put small halls on one cable")
    return dict(layers=layers,tunnels=total,halls=want,lines=lines)

def core(plan,version="gtnh",eu=65536):
    """The controllers and all input tunnels. Gives the world and each tunnel's frequency by cable."""
    w=ae.World(version); L=plan["layers"]; main=comb(L)
    for c in main: w.put(c,"controller","main")
    for l in range(L):
        for c in carrier(l): w.put(c,"controller",f"carrier {l+1}")
    slots={l:[] for l in range(L)}
    for l,cells,sides in faces(L):
        last=(8,)+cells[0][1:]
        for c in cells: w.put(c,"glass",f"carrier {l+1}","white"); w.link(last,c); last=c
        slots[l]+=[(c,s) for c in cells for s in sides.get(c,())]
    freq=0
    for line in plan["lines"]:
        line["freqs"]=[]
        for h,n in line["halls"].items():
            for _ in range(n):
                c,s=slots[line["layer"]].pop(0); freq+=1; w.part(c,s,"p2p",freq=freq); line["freqs"].append((freq,h))
    joint=lambda a,kind,net,at,**k: (w.put(at,kind,net,**k),w.link(a,at))
    joint((0,0,1),"acceptor","main",(0,-1,1),eu=eu); joint((0,0,3),"energy_cell","main",(0,-1,3)); joint((0,0,5),"energy_cell","main",(0,-1,5))
    for l in range(L): joint((8,PITCH*l+(1 if l else -1),3),"acceptor",f"carrier {l+1}",(8,PITCH*l+(2 if l else -2),3),eu=eu)
    return w

def run(w,start,cells,kind,net,color):
    last=start
    for c in cells:
        w.put(c,kind,net,color)
        if last: w.link(last,c)
        last=c
    return last

def line(a,b):
    """Straight cells after a up to b."""
    i=next((k for k in range(3) if a[k]!=b[k]),0); d=1 if b[i]>a[i] else -1
    return [tuple(v if k==i else a[k] for k in range(3)) for v in range(a[i]+d,b[i]+d,d)] if a!=b else []

def load(w,start,first,up,color,n=32):
    """A test load of n devices on one dense cable that goes up or down from first."""
    column=[(first[0],first[1]+up*i,first[2]) for i in range(8)]; run(w,start,column,"dense","main",color)
    for r in range(4):
        x,y,z=column[2*r+1]; a,b=(x,y,z+1),(x,y,z+2); run(w,(x,y,z),[a,b],"glass","main",color)
        for c,s in [(c,s) for c in (a,b) for s in ("up","down","east","west")]:
            if n<=0: break
            w.part(c,s,"interface"); n-=1
        if n<=0: break

def field(w,plan,devices=None):
    """Lay every carrier cable to a field of its own and hang the devices of the halls on it. This is a test rig, no base: real halls lie where the base plan puts them."""
    left=dict(devices or {}); used={}
    for i,t in enumerate(plan["lines"]):
        l=t["layer"]; k=used[l]=used.get(l,-1)+1; e=exits(l)[k]; net=f"carrier {l+1}"; color=COLORS[i%len(COLORS)]
        up=1 if l==plan["layers"]-1 and (l or k<10) else -1   # Two layers fan out to both sides, one layer uses both.
        if plan["layers"]>1 and k>=10: raise ValueError("The test rig has room for 10 cables on each layer")
        y=(20+12*i)*up
        if plan["layers"]>1 and up<0: e=exits(l)[k+10 if k<7 else k]
        x=12+2*k; start=(8,)+e[1:]
        last=run(w,start,[e]+line(e,(x,)+e[1:]),"dense",net,color); last=run(w,last,line(last,(x,y,e[2])),"dense",net,color)
        last=run(w,last,line(last,(60,y,e[2])),"dense",net,color)
        for j in range(0,len(t["freqs"]),TAIL):
            here=(60+3*(j//TAIL),y,e[2]); last=run(w,last,line(last,here),"dense",net,color); part=t["freqs"][j:j+TAIL]
            run(w,last,[(here[0],y,e[2]+1+q) for q in range(4*(len(part)-1)+1)],"glass",net,color)
            for q,(f,h) in enumerate(part):
                c=(here[0],y,e[2]+1+4*q); w.part(c,"up","p2p",freq=f,out=True); n=32 if devices is None else min(32,left[h])
                if devices is not None: left[h]-=n
                load(w,None,(c[0],y+1,c[2]),1,color,n)
    return w

def home(w,layers):
    """The free faces of the spine for drives, CPUs and terminals, here with a full test load."""
    for l in range(layers):
        y=PITCH*l; up=1 if l else -1
        for z in range(7):
            color=COLORS[z]; end=(-3-2*z,y,z); last=run(w,(0,y,z),[(-1,y,z)]+line((-1,y,z),end),"dense","main",color); load(w,last,(end[0],y+up,z),up,color)
    return w

def prove(plan,devices=None,with_home=True,version="gtnh"):
    """Build it all in the calculator, count the channels and list every fault."""
    w=core(plan,version); field(w,plan,devices)
    if with_home: home(w,plan["layers"])
    ae.separate(w); r=ae.route(w); bad=ae.check(w,r); main=next(x for x in r["nets"] if "main" in x["nets"]); full=ae.cables(w,r)[0]
    need={" and ".join(sorted(set(p["nets"]))):round(p["need"]) for p in ae.power(w,r)}
    return dict(world=w,route=r,faults=bad,channels=main["count"],without=len(main["need"])-len(main["got"]),eu=need,fullest=full[:2])

def stage(channels,age=None):
    """Which network to build: the first stage that has the channels, but none that the age cannot make yet."""
    rows=json.loads((HERE/"ae2.json").read_text(encoding="utf-8"))["stages"]["list"]; ages=[r["age"] for r in rows]
    if age and age not in ages: rows=rows if age in ("zpm","uv","uhv","uev","uiv","umv","uxv") else []
    elif age: rows=rows[:ages.index(age)+1]
    if not rows: raise ValueError("AE2 needs titanium, so there is no network before EV")
    top=dict(rows[-1],channels=size(2)["channels"]) if rows[-1]["age"]=="luv" else rows[-1]
    found=next((r for r in rows[:-1]+[top] if r["channels"]>=channels),None)
    return dict(found or top,enough=bool(found),advice=None if found else "Too many channels for this age. Give the biggest halls a network of their own and look into it with one storage bus")

def shopping(plan):
    L,n=plan["layers"],plan["tunnels"]
    return dict(controller=len(comb(L))+L*len(carrier()),p2p=2*n,white_glass=sum(len(c) for _,c,_ in faces(L)),acceptor=1+L,energy_cell=2)

def main(args):
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("halls",nargs="*",help="name=devices"); p.add_argument("--layers",type=int); p.add_argument("--spare",type=float,default=1.25); p.add_argument("--full",action="store_true")
    a=p.parse_args(args); devices=None
    if a.full: n=size(a.layers or 1)["tunnels"]; plan=share({f"hall {i+1}":min(32,n-32*i)*32 for i in range(math.ceil(n/32))},1,a.layers or 1)
    elif a.halls: devices={h:int(n) for h,n in (x.split("=") for x in a.halls)}; plan=share(devices,a.spare,a.layers)
    else: p.error("Name halls, or say --full")
    out=prove(plan,devices)
    print(f"{plan['layers']} layer(s), {plan['tunnels']} of {size(plan['layers'])['tunnels']} tunnels = {plan['tunnels']*32} channels, and {size(plan['layers'])['home']} at the controller for drives, CPUs and terminals")
    for i,t in enumerate(plan["lines"]): print(f"  dense cable {i+1} from carrier {t['layer']+1}: "+", ".join(f"{h} {n} tunnels" for h,n in t["halls"].items()))
    print("Parts at the controller: "+", ".join(f"{n} {k}" for k,n in shopping(plan).items()))
    print(f"Counted: {out['channels']} devices online, {out['without']} without a channel. At rest: "+", ".join(f"{k} {n} EU/t" for k,n in out["eu"].items()))
    for code,text in out["faults"][:10]: print(f"  {code}: {text}")
    return 1 if out["faults"] else 0

if __name__=="__main__": sys.exit(main(sys.argv[1:]))
