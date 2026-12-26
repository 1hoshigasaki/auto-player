"""Production lines as data: check them, scale them to an amount per hour, count machines and blocks.

Nothing here knows a pack. The names, recipes and rules are in the JSON file next to this one.
  python packs/gtnh/lines.py check | list | plan LINE [--rate N] [--tier hv] | network LINE [--rate N] [--tier hv]
  python packs/gtnh/lines.py hands [LINE] | scale [LINE]   What still needs hands, and how many machines a line needs so that nobody waits for it
  python packs/gtnh/lines.py forecast TIER|LINE [--hours 24]   Raw ore, digging hours and stock levels for the jobs of a tier or for one line
  python packs/gtnh/lines.py chores [LINE]   What a bot has to do at each line and how often, the longest gap first
"""
from collections import Counter,defaultdict
from math import ceil,floor
from pathlib import Path
import argparse,json,math,re,sys

HOUR=72000  # Ticks.
EPS=1e-7
BOOK=Path(__file__).with_name("lines.json")


class LineError(ValueError): pass


def load(path=BOOK):
    return json.loads(Path(path).read_text(encoding="utf8"))


def whole(book):
    """The book with its `later` part joined in: goods of ages that the plan does not reach yet, with tiers of their own."""
    more=book.get("later")
    if not more: return book
    return {**{k:v for k,v in book.items() if k!="later"},**{k:{**book[k],**more.get(k,{})} for k in ("tiers","machines","goods","recipes","lines")},"ages":[*book["ages"],*more.get("ages",[])]}


def net(recipe):
    """What one run adds and takes, chances as averages."""
    total=Counter()
    for g,n in recipe["out"].items(): total[g]+=n*recipe.get("chance",{}).get(g,1)
    for g,n in recipe["in"].items(): total[g]-=n
    return total


def steps(book,name):
    """[(recipe name, good that sets its speed, True when it makes that good)]"""
    if name not in book["lines"]: raise LineError(f"no line called {name}")
    found=[]
    for text in book["lines"][name]["steps"]:
        recipe,sign,good=re.fullmatch(r"(\w+)(?:([<>])(\w+))?",text).groups()
        if recipe not in book["recipes"]: raise LineError(f"{name}: no recipe {recipe}")
        r=book["recipes"][recipe]
        good=good or next(iter(r["out"]))
        if good not in r["in" if sign=="<" else "out"]: raise LineError(f"{name}: {recipe} does not {'use' if sign=='<' else 'make'} {good}")
        found.append((recipe,good,sign!="<"))
    return found


def gauss(a,b):
    n=len(b); m=[row[:]+[b[i]] for i,row in enumerate(a)]
    for c in range(n):
        p=max(range(c,n),key=lambda i:abs(m[i][c]))
        if abs(m[p][c])<1e-9: raise LineError("the steps do not settle: two of them do the same job, or a loop feeds only itself")
        m[c],m[p]=m[p],m[c]
        for i in range(n):
            if i!=c and m[i][c]:
                f=m[i][c]/m[c][c]
                for j in range(c,n+1): m[i][j]-=f*m[c][j]
    return [m[i][n]/m[i][i] for i in range(n)]


def solve(book,name):
    """Runs of each step for one unit of the product. Loops are solved as a whole, not step by step."""
    line,work=book["lines"][name],steps(book,name)
    flow=[net(book["recipes"][r]) for r,_,_ in work]
    want=[1.0 if g==line["product"] and makes else 0.0 for _,g,makes in work]
    if 1.0 not in want: raise LineError(f"{name}: no step is there to make {line['product']}")
    on,seen=set(range(len(work))),set()
    while True:
        if frozenset(on) in seen: raise LineError(f"{name}: the steps do not settle")
        seen.add(frozenset(on)); ids=sorted(on)
        # Bigger goods are litres, smaller ones are items. Scaled rows keep the sums exact enough.
        size=[max(abs(flow[j][work[i][1]]) for j in ids) or 1 for i in ids]
        try: part=gauss([[flow[j][work[i][1]]/s for j in ids] for i,s in zip(ids,size)],[want[i]/s for i,s in zip(ids,size)])
        except LineError as e: raise LineError(f"{name}: {e}") from None
        x=[0.0]*len(work)
        for i,v in zip(ids,part): x[i]=v
        low=min(ids,key=lambda i:x[i])
        if x[low]<-1e-12: on.discard(low); continue  # A byproduct already covers this step.
        x=[max(0.0,v) for v in x]
        idle=[i for i in range(len(work)) if i not in on and abs(gap:=sum(flow[j][work[i][1]]*x[j] for j in on)-want[i])>EPS and (gap<0)==work[i][2]]
        if not idle: return x
        on.add(idle[0])


def balance(book,name,runs=None):
    total=Counter()
    for (r,_,_),x in zip(steps(book,name),runs or solve(book,name)):
        for g,n in net(book["recipes"][r]).items(): total[g]+=n*x
    return {g:n for g,n in total.items() if abs(n)>EPS}


def users(book,good):
    """Lines that need this good from outside."""
    found=[]
    for name in book["lines"]:
        made=set(g for r,_,_ in steps(book,name) for g in book["recipes"][r]["out"])
        if good not in made and any(good in book["recipes"][r]["in"] for r,_,_ in steps(book,name)): found.append(name)
    return found


def fate(book,name,good):
    """(reuse | burn | store | void, reason). What burns is never thrown away, whatever the data says."""
    g=book["goods"][good]; asked=book["lines"][name].get("fate",{}).get(good)
    if asked=="void" and (g.get("burnable") or g.get("fuel") or not g.get("void")): raise LineError(f"{name}: {good} may not be thrown away")
    if asked: return asked,"set for this line"
    if use:=[n for n in users(book,good) if n!=name]: return "reuse","needed by "+", ".join(use[:4])+(f" and {len(use)-4} more" if len(use)>4 else "")
    if g.get("fuel"): return "burn",f"{g['fuel']} EU a litre"
    if g.get("void"): return "void","allowed"
    if g.get("burnable"): return "store","burns, never throw it away"
    return "store","find out whether it may be thrown away" if g.get("ask_void") else "no use known in these lines"


def check(book):
    """Every mistake in the data, as text. Empty when the book is sound."""
    bad=[]; goods,recipes=book["goods"],book["recipes"]
    for g,v in goods.items():
        if v.get("void") and (v.get("burnable") or v.get("fuel")): bad.append(f"good {g}: burns, so it may not be thrown away")
        src=v.get("from",{})
        if src.get("line") and src["line"] not in book["lines"]: bad.append(f"good {g}: comes from unknown line {src['line']}")
    for n,r in recipes.items():
        if r["machine"] not in book["machines"]: bad.append(f"recipe {n}: unknown machine {r['machine']}")
        for m in r.get("also",[]):
            if m not in book["machines"]: bad.append(f"recipe {n}: unknown machine {m}")
        if r["ticks"]<=0 or r["eu"]<0 or not r["in"] or not r["out"]: bad.append(f"recipe {n}: empty side or no time")
        for g,a in [*r["in"].items(),*r["out"].items()]:
            if g not in goods: bad.append(f"recipe {n}: unknown good {g}")
            if a<=0: bad.append(f"recipe {n}: {g} is not above zero")
        for g,c in r.get("chance",{}).items():
            if g not in r["out"] or not 0<c<=1: bad.append(f"recipe {n}: bad chance for {g}")
        if r["source"][0] not in book["sources"]: bad.append(f"recipe {n}: unknown source {r['source'][0]}")
        if "verified" not in r: bad.append(f"recipe {n}: does not say whether it was checked")
    if bad: return bad
    for name in book["lines"]:
        try:
            runs=solve(book,name); left=balance(book,name,runs); product=book["lines"][name]["product"]
            if abs(left.get(product,0)-1)>1e-6 and not left.get(product,0)>1: bad.append(f"{name}: makes {left.get(product,0):.3g} {product} instead of 1")
            for g,n in left.items():
                if n<0 and not goods[g].get("from"): bad.append(f"{name}: nothing makes {g}, and it is neither raw nor bought")
                if n<0 and goods[g].get("from",{}).get("line")==name: bad.append(f"{name}: needs its own product {g} from outside")
                if n>0 and g!=product: fate(book,name,g)
            if not any(n<0 for n in left.values()): bad.append(f"{name}: makes something from nothing")
            for (r,_,_),x in zip(steps(book,name),runs):
                if x<=0: bad.append(f"{name}: step {r} never runs")
        except LineError as e: bad.append(str(e))
    for g,v in goods.items():
        src=v.get("from",{})
        if src.get("line") and not src.get("part"):
            try:
                if balance(book,src["line"]).get(g,0)<=0: bad.append(f"good {g}: line {src['line']} leaves none of it")
            except LineError: pass
    try: order(book,list(book["lines"]))
    except LineError as e: bad.append(str(e))
    for n,s in book.get("scale",{}).items():
        if n not in book["lines"]: bad.append(f"scale: no line called {n}")
        elif s["amount"]<=0 or s["hours"]<=0 or s["tier"] not in book["tiers"]: bad.append(f"scale {n}: needs an amount, hours and a known tier")
    return bad or (check(whole(book)) if book.get("later") else [])


# Scaling

def rank(book,eu):
    """Lowest tier that runs a recipe of this many EU per tick."""
    for i,volts in enumerate(book["tiers"].values()):
        if eu<=volts: return i
    raise LineError(f"no tier in the book runs {eu} EU/t")


def overclock(book,machine,recipe,tier,coil=0):
    """(EU per tick, ticks, tier used). Four times the power for each tier above the recipe, and twice the speed.
    Machines may say more than twice. Two energy hatches let a machine run a recipe one tier up."""
    m=book["machines"][machine]; ticks=recipe["ticks"]
    if m.get("coil_speed"): ticks/=m["coil_speed"][0]+m["coil_speed"][1]*coil
    if m.get("no_power") or not recipe["eu"]: return 0,max(1,ticks),tier
    need=rank(book,recipe["eu"]); names=list(book["tiers"]); have=names.index(tier)
    if have<need: return recipe["eu"],max(1,ticks),tier if need-have==1 and m.get("energy_hatches",1)>1 else names[need]
    up=have-need; ticks=floor(ticks/m.get("overclock",2)**up)
    return recipe["eu"]*4**up,max(1,ticks),tier


def may_share(book,a,b):
    """Whether two steps can take turns in one machine without mixing up."""
    how=book["machines"][a["machine"]]["share"]
    if a["machine"]!=b["machine"] or a["tier"]!=b["tier"] or a["cleanroom"]!=b["cleanroom"] or how=="never": return False
    if how=="coloured_hatches": return True
    ra,rb=(book["recipes"][s["recipe"]] for s in (a,b))
    if how=="same_fluids":  # A small machine has one tank on each side. What is left in it blocks the next recipe.
        wet=lambda r:tuple({g for g in r[s] if book["goods"][g]["kind"]=="fluid"} for s in ("in","out"))
        if wet(ra)!=wet(rb): return False
    apart=ra.get("circuit") is not None and rb.get("circuit") is not None and ra["circuit"]!=rb["circuit"]
    return apart or not (set(ra["in"])<=set(rb["in"]) or set(rb["in"])<=set(ra["in"]))


def pack(book,rows):
    """Fewest machines. Whole ones first, then the rest of each step shares where it can."""
    limit=book["rules"]["share_limit"]; machines=[]
    for s in rows:
        full=floor(s["load"]+EPS); rest=s["load"]-full
        machines+=[dict(steps=[s],load=1.0) for _ in range(full)]
        if rest>EPS: machines.append(dict(steps=[s],load=rest))
    groups=[m for m in machines if m["load"]>=1-EPS]
    for m in sorted((m for m in machines if m["load"]<1-EPS),key=lambda m:-m["load"]):
        home=next((g for g in groups if g["load"]+m["load"]<=limit and all(may_share(book,m["steps"][0],s) for s in g["steps"])),None)
        if home: home["steps"]+=m["steps"]; home["load"]+=m["load"]
        else: groups.append(m)
    return groups


def loops(book,name):
    """Goods that go round, with the amount to fill in once before the first start."""
    work=[book["recipes"][r] for r,_,_ in steps(book,name)]
    reach={i:{j for j,b in enumerate(work) if set(a["out"])&set(b["in"])} for i,a in enumerate(work)}
    for k in reach:
        for i in reach:
            if k in reach[i]: reach[i]|=reach[k]
    fill={}
    for i,a in enumerate(work):
        for j,b in enumerate(work):
            if j in reach[i] and i in reach[j]:
                for g in set(a["out"])&set(b["in"]): fill[g]=max(fill.get(g,0),b["in"][g])
    return dict(sorted(fill.items()))


def blocks(book,groups,fluids,kept):
    """Everything to craft for the machines, tanks and chests. Shared walls are not taken off: too much is better."""
    need=Counter()
    for g in groups:
        s=g["steps"][0]; m=book["machines"][s["machine"]]; tier=s["tier"].upper()
        if not m.get("multiblock"): need[f"{tier} {m['name']}"]+=1; continue
        need[m["name"]+" controller"]+=1
        coil=book["coils"][max(x["coil"] for x in g["steps"])][0]
        for b,n in m["blocks"].items(): need[coil+" "+b if b=="Heating Coil" else b]+=n
        if m.get("no_power"): continue
        count={(side,kind):len({x for s in g["steps"] for x in book["recipes"][s["recipe"]][side] if book["goods"][x]["kind"]==kind})
               for side in ("in","out") for kind in ("item","fluid")}
        if m.get("layers"):
            lay=m["layers"]; high=min(lay["max"],max(lay["base"],count["out","fluid"]+1)); need[lay["block"]]+=lay["per_layer"]*(high-lay["base"])
        need[f"{tier} Energy Hatch"]+=m.get("energy_hatches",1)
        for (side,kind),n in count.items():
            word="Input" if side=="in" else "Output"
            if kind=="fluid" and n: need[f"{tier} {word} Hatch"]+=n
            if kind=="item" and n: need[f"{tier} {word} Bus"]+=len(g["steps"]) if side=="in" else 1
        circuits=sum(book["recipes"][s["recipe"]].get("circuit") is not None for s in g["steps"])
        if circuits and not count["in","item"]: need[f"{tier} Input Bus"]+=circuits
    need["fluid tank"]+=len(fluids); need["chest or drawer"]+=len(kept)
    return {k:v for k,v in sorted(need.items()) if v}


def plan(book,name,per_hour=None,tier=None,large=False):
    """The line at a size. `large` moves steps into the bigger machine where the recipe allows it."""
    line=book["lines"][name]; rate=per_hour or line["per_hour"]; tier=tier or line["tier"]
    if rate<=0 or tier not in book["tiers"]: raise LineError("needs a rate above zero and a known tier")
    names=list(book["tiers"]); unit=solve(book,name); rows=[]
    for (r,good,makes),x in zip(steps(book,name),unit):
        recipe=book["recipes"][r]; machine=recipe["also"][0] if large and recipe.get("also") else recipe["machine"]
        m=book["machines"][machine]; heat=recipe.get("heat",0)
        coil=next((i for i,c in enumerate(book["coils"]) if c[1]>=heat),None)
        if coil is None: raise LineError(f"no coil in the book is hot enough for {r}")
        eu,ticks,used=overclock(book,machine,recipe,tier,coil)
        rows.append(dict(recipe=r,machine=machine,tier=used,eu=eu,ticks=ticks,runs=x*rate,load=x*rate*ticks/HOUR,heat=heat,coil=coil,
            cleanroom=bool(recipe.get("cleanroom")) and not m.get("no_cleanroom"),makes=good if makes else None,uses_up=None if makes else good,
            too_high=names.index(used)>names.index(tier),verified=recipe["verified"]))
    rows.reverse()  # The way the material moves.
    groups=pack(book,[s for s in rows if s["runs"]>0])
    total={g:n*rate for g,n in balance(book,name,unit).items()}
    flow=defaultdict(lambda:[0.0,0.0])
    for s in rows:
        for i,side in enumerate(("out","in")):
            for g,n in book["recipes"][s["recipe"]][side].items():
                if book["goods"][g]["kind"]=="fluid": flow[g][i]+=n*s["runs"]*(book["recipes"][s["recipe"]].get("chance",{}).get(g,1) if side=="out" else 1)
    spare={g:n for g,n in total.items() if n>0 and g!=line["product"]}
    if total.get(line["product"],0)>rate*(1+1e-6): spare[line["product"]]=total[line["product"]]-rate
    load=Counter(); share=Counter(); where=defaultdict(list)
    for i,g in enumerate(groups):
        for s in g["steps"]: where[s["recipe"]].append(i)
    for s in rows:
        mine=where[s["recipe"]]; s["machines"]=len(mine); s["shares"]=sorted({t["recipe"] for i in mine for t in groups[i]["steps"]}-{s["recipe"]})
        # The step slows the line once its machines, with everybody else in them, are full.
        load[s["recipe"]]=sum(groups[i]["load"] for i in mine)/max(1,len(mine))
    worst=max(rows,key=lambda s:load[s["recipe"]])
    byproducts={g:dict(per_hour=n,**dict(zip(("do","why"),fate(book,name,g)))) for g,n in sorted(spare.items())}
    kept=[g for g in (*spare,line["product"]) if book["goods"][g]["kind"]=="item"]
    count=Counter((g["steps"][0]["machine"],g["steps"][0]["tier"]) for g in groups)
    return dict(line=name,product=line["product"],per_hour=rate,tier=tier,steps=rows,
        machines=[dict(machine=m,tier=t,count=n) for (m,t),n in count.items()],machine_count=len(groups),
        groups=[dict(machine=g["steps"][0]["machine"],tier=g["steps"][0]["tier"],load=round(g["load"],4),steps=[s["recipe"] for s in g["steps"]]) for g in groups],
        average_eu=sum(s["eu"]*s["load"] for s in rows),peak_eu=sum(max(s["eu"] for s in g["steps"]) for g in groups),
        needs={g:-n for g,n in sorted(total.items()) if n<0},byproducts=byproducts,
        fluids={g:max(a,b)/3600 for g,(a,b) in sorted(flow.items())},loops=loops(book,name),
        bottleneck=dict(step=worst["recipe"],load=round(load[worst["recipe"]],4),line_could_make=rate/load[worst["recipe"]]),
        coil=book["coils"][max(s["coil"] for s in rows)][0] if any(s["heat"] for s in rows) else None,
        cleanroom=any(s["cleanroom"] for s in rows),blocks=blocks(book,groups,flow,kept),
        warnings=[f"{s['recipe']} needs {s['tier'].upper()}" for s in rows if s["too_high"]]+[f"{s['recipe']} was not read as a written recipe" for s in rows if not s["verified"]])


def sources(book,name):
    """{supplier line: [good, ...]} for what a line buys."""
    found=defaultdict(list)
    for g,n in balance(book,name).items():
        src=book["goods"][g].get("from",{})
        if n<0 and src.get("line"): found[src["line"]].append(g)
    return found


def order(book,names):
    """Lines in building order: suppliers first. A ring between lines is a mistake in the data."""
    done,path=[],[]
    def visit(n):
        if n in done: return
        if n in path: raise LineError("lines wait for each other: "+" > ".join([*path[path.index(n):],n]))
        path.append(n)
        for s in sources(book,n): visit(s)
        path.pop(); done.append(n)
    for n in names: visit(n)
    return done


def network(book,wanted,tier=None,large=False):
    """Plans for the wanted lines {name: per hour} and for every line that feeds them, each big enough for all of them."""
    names=order(book,list(wanted)); asked=defaultdict(Counter); plans={}; raw=Counter(); spare=Counter()
    for n,r in wanted.items(): asked[n][book["lines"][n]["product"]]+=r
    for n in reversed(names):
        unit=balance(book,n)
        plans[n]=p=plan(book,n,max(a/unit[g] for g,a in asked[n].items()),tier or book["lines"][n]["tier"],large)
        for g,a in p["needs"].items():
            src=book["goods"][g].get("from",{})
            if src.get("part") and src.get("line"): asked[src["line"]][book["lines"][src["line"]]["product"]]+=a*src["per"]
            elif src.get("line"): asked[src["line"]][g]+=a
            else: raw[g]+=a
        for g,b in p["byproducts"].items(): spare[g]+=b["per_hour"]
    for n in names:  # A line that runs for its byproduct leaves the main product over.
        extra=plans[n]["per_hour"]-asked[n][book["lines"][n]["product"]]
        if extra>EPS*plans[n]["per_hour"]: spare[book["lines"][n]["product"]]+=extra
        for g,a in asked[n].items():
            if g!=book["lines"][n]["product"]: spare[g]-=a
    total=Counter()
    for p in plans.values(): total.update(p["blocks"])
    return dict(order=names,plans={n:plans[n] for n in names},raw=dict(raw),spare={g:n for g,n in spare.items() if n>1e-6},
        average_eu=sum(p["average_eu"] for p in plans.values()),peak_eu=sum(p["peak_eu"] for p in plans.values()),blocks=dict(total))


def hands(book,name):
    """Goods a line needs that are neither raw nor made by another line, with the machine that has to feed them. {} when only raw goods are brought."""
    fed={g:book["goods"][g].get("feeder") for g in balance(book,name)}
    return {g:f for g,f in fed.items() if f and balance(book,name)[g]<0}


def scale(book,name,amount=None,hours=None):
    """Machines for a job that has to be done in some hours, and how long one machine of each kind would take. Waiting is the worse choice where the two are far apart."""
    if name not in book.get("scale",{}): raise LineError(f"no size is given for {name}")
    s=book["scale"][name]; amount,hours=amount or s["amount"],hours or s["hours"]; p=plan(book,name,amount/hours,s["tier"])
    # With one machine for each step the slowest step sets the time.
    slow=max(p["steps"],key=lambda x:x["load"])
    return dict(line=name,product=p["product"],amount=amount,hours=hours,tier=s["tier"],why=s["for"],machines=p["machines"],slow=slow["recipe"],slow_machine=slow["machine"],slow_count=slow["machines"],
        alone=hours*slow["load"],average_eu=p["average_eu"],peak_eu=p["peak_eu"],coil=p["coil"],needs={g:n*hours for g,n in p["needs"].items()})


def forecast(book,wanted,hours,age,tool=None):
    """Raw goods for {line: amount} made in some hours: how many raw ore, from which vein, how long one worker or one miner digs, and what the store should hold.

    A vein that is dug for one good gives its other ores too, and those are taken off the later goods. So the longest dig comes first."""
    if str(BOOK.parent) not in sys.path: sys.path.insert(0,str(BOOK.parent))
    import ores
    f=book["forecast"]; tool=tool or f["tool"]; best=ores.best_tool(age); data=ores.load(); raw={g:n*hours for g,n in network(book,{n:a/hours for n,a in wanted.items()})["raw"].items()}
    machines=[m for m in data["miners"] if m.get("radius") and ores.reached(age,m["age"])]; left={}; rows=[]; rest={}; none={}
    for g,n in raw.items():
        src=book["goods"][g]["from"]
        if "ore" not in src: rest[g]=dict(amount=n,how=src.get("raw") or f"part: {src.get('part')}"); continue
        ok=[s for s in ores.sources(src["ore"],age) if s["level"]<=max(ores.tool(tool)["level"],ores.tool(best)["level"])]
        if ok: left[g]=(n,ok)
        else: none[g]=dict(amount=n,how=f"no vein with {src['ore']} can be dug in this age")
    worth=lambda g,ore:book["goods"][g]["from"]["crushed"]*data["ores"][ore]["crushed"]*(ore==book["goods"][g]["from"]["ore"]) if "crushed" in book["goods"][g]["from"] else ores.gives(ore,book["goods"][g]["from"]["ore"],age)
    def way(g,n,s):
        rich=ores.raw_per_block(s["dimension"]); use=tool if s["level"]<=ores.tool(tool)["level"] else best; d=ores.dig(s["vein"],use,s["dimension"]); each=sum(c*worth(g,o) for o,c in d["ores"].items())*rich
        if not each: return None
        share=n/each; veins=math.ceil(share-EPS); search=s["points"]*f["grid"]*data["timing"]["detour"]/data["timing"]["walk"]/3600
        return dict(good=g,amount=n,tool=use,vein=s["name"],dimension=s["dimension"],veins=veins,raw_ore=sum(c for o,c in d["ores"].items() if worth(g,o))*rich*share,dug=d["total"]*rich*share,dig_hours=d["seconds"]*share/3600,search_hours=search*veins,away_hours=f["away"].get(s["dimension"],f["away"][""]),
            id=s["vein"],found={o:c*rich*share for o,c in d["ores"].items()})
    total=lambda w:w["dig_hours"]+w["search_hours"]+w["away_hours"]; spare=Counter()
    while left:
        ways={}
        for g,(n,ok) in left.items():
            took={o:c for o,c in spare.items() if c>0 and worth(g,o)}; have=sum(c*worth(g,o) for o,c in took.items())
            ways[g]=min((w for s in ok if (w:=way(g,max(0,n-have),s))),key=total,default=None),took,min(n,have)
        for g in [g for g,w in ways.items() if not w[0]]: none[g]=dict(amount=left.pop(g)[0],how="only the thin edge of a vein holds it"); ways.pop(g)
        if not ways: break
        g=max(ways,key=lambda g:total(ways[g][0])); w,took,have=ways[g]; n=left.pop(g)[0]; use=min(1,n/x) if (x:=sum(c*worth(g,o) for o,c in took.items())) else 0
        for o,c in took.items(): spare[o]-=c*use
        for o,c in w.pop("found").items(): spare[o]+=0 if worth(g,o) else c
        vein=w.pop("id"); w.update(amount=n,on_the_side=have,per_hour=n/hours)
        if w["veins"] and machines:
            m=machines[-1]; k=ores.miner(m["id"],vein,dimension=w["dimension"]); got=sum(c*worth(g,o) for o,c in k["ores"].items())*k["items"]/k["total"]
            if got: w["miner"]=m["id"]; w["miner_hours"]=(n-have)/got*k["seconds"]/3600
        round_=w["search_hours"]/max(1,w["veins"])+w["away_hours"]+min(book["chores"]["bag"],w["dug"])*w["dig_hours"]/max(1,w["dug"]); s=book["chores"]["stack"]; up=lambda x:max(f["least"],math.ceil(x/s)*s)
        w["low"]=up(w["per_hour"]*round_*f["reserve"]); w["full"]=up(w["low"]+w["per_hour"]*f["fill"]); rows.append(w)
    return dict(age=age,hours=hours,tool=tool,wanted=dict(wanted),ores=rows,rest=rest,none=none,dig_hours=sum(w["dig_hours"] for w in rows),worker_hours=sum(total(w) for w in rows if w["veins"]))


def goal(book,name):
    """{line: amount} for an age, which is everything of the job list for that age, or for one line at its usual amount."""
    if name in book["tiers"]: return {n:s["amount"] for n,s in book["scale"].items() if s["tier"]==name}
    if name in book["scale"]: return {name:book["scale"][name]["amount"]}
    if name in book["lines"]: return {name:book["lines"][name]["per_hour"]}
    raise LineError(f"no line and no tier is called {name}")


def chores(book,name):
    """What a bot has to do at a line that runs all the time at its usual rate, the longest time between two visits first. every is in hours, None is once before the first start."""
    c=book["chores"]; p=plan(book,name); out=[]; add=lambda what,every,why,kind:out.append(dict(line=name,what=what,every=every,why=why,kind=kind))
    for g,n in p["needs"].items():
        good=book["goods"][g]; src=good.get("from",{})
        if good.get("feeder"): add(g,c["bag"]/n,good["feeder"],"feed")
        elif "raw" in src and not src.get("alone") and good.get("kind")!="fluid": add(g,c["bag"]/n,"bring a full bag: "+src["raw"],"bring")
        elif src.get("part") and not src.get("line"): add(g,c["bag"]/n,"shaped in the workshop: a bag each time until the ME network crafts it","part")
    for s in p["steps"]:
        m=book["machines"][s["machine"]]
        if m.get("by_hand"): add(s["recipe"],c["stack"]*s["ticks"]/72000/max(s["load"]/s["machines"],EPS),f"{m['name']} takes no pipe: fill and empty all {s['machines']} by hand","hand")
        if m.get("blocks",{}).get("Maintenance Hatch") and s["load"]>EPS: add(s["recipe"],c["problem_ticks"]/72000/s["load"],f"repair one of {s['machines']} {m['name']}, until each has an Auto Maintenance Hatch","repair")
    for g,b in p["byproducts"].items():
        if b["do"]=="store" and b["per_hour"]>EPS: add(g,c["store"]/b["per_hour"],f"the store is full: {b['why']}","store")
    for g,n in p["loops"].items(): add(g,None,f"fill once with {n:g}, it goes round","once")
    return sorted((x for x in out if x["every"] is None or x["every"]<c["forget"]),key=lambda x:-(math.inf if x["every"] is None else x["every"]))


def show(p):
    print(f"{p['line']}: {p['per_hour']:g} {p['product']} an hour, {p['machine_count']} machines, {p['average_eu']:.0f} EU/t average, {p['peak_eu']:.0f} when all run")
    for s in p["steps"]:
        print(f"  {s['machines']} x {s['tier'].upper():3} {s['machine']:24} {s['recipe']:28} {s['eu']:6} EU/t {s['ticks']:6g} t  load {s['load']:.2f}"
              +(f"  shares with {', '.join(s['shares'])}" if s["shares"] else "")+("  clean room" if s["cleanroom"] else ""))
    amounts=lambda d:", ".join(f"{g} {n:.4g}" for g,n in d.items()) or "nothing"
    print("  Needs an hour:",amounts(p["needs"])); print("  Litres a second:",amounts(p["fluids"]))
    for g,b in p["byproducts"].items(): print(f"  Left over: {g} {b['per_hour']:.4g} -> {b['do']} ({b['why']})")
    if p["loops"]: print("  Goes round, fill once:",amounts(p["loops"]))
    print(f"  Bottleneck: {p['bottleneck']['step']} at {p['bottleneck']['load']:.0%}, the line could make {p['bottleneck']['line_could_make']:.4g} an hour"+(f". Coils: {p['coil']}" if p["coil"] else ""))
    print("  Blocks:",amounts(p["blocks"]))
    for w in p["warnings"]: print("  Note:",w)


def main(argv=None):
    a=argparse.ArgumentParser(description="Production lines"); a.add_argument("what",choices=("check","list","plan","network","hands","scale","chores","forecast")); a.add_argument("line",nargs="?")
    a.add_argument("--rate",type=float); a.add_argument("--tier"); a.add_argument("--hours",type=float,default=24); a.add_argument("--large",action="store_true"); a.add_argument("--book",default=BOOK); a.add_argument("--json",action="store_true")
    o=a.parse_args(argv); book=load(o.book)
    if o.line in book.get("later",{}).get("lines",{}): book=whole(book)
    if o.what=="check":
        bad=check(book); print("\n".join(bad) or f"{len(book['lines'])} lines and {len(book['recipes'])} recipes are sound"); return 1 if bad else 0
    if o.what=="list":
        for age in book["ages"]: print(f"{age}: "+", ".join(n for n,l in book["lines"].items() if l["age"]==age))
        return 0
    if o.what=="hands":
        todo=defaultdict(list)
        for n in ([o.line] if o.line else book["lines"]):
            for g in hands(book,n): todo[g].append(n)
        for g,by in sorted(todo.items(),key=lambda x: -len(x[1])): print(f"{g}: {book['goods'][g]['feeder']}. For {', '.join(by)}")
        print(f"{len({n for by in todo.values() for n in by})} lines still need a machine in front" if todo else "Only raw goods are brought"); return 0
    if o.what=="chores":
        rows=sorted((c for n in ([o.line] if o.line else book["lines"]) for c in chores(book,n)),key=lambda x:-(math.inf if x["every"] is None else x["every"]))
        if o.json: print(json.dumps(rows,indent=1)); return 0
        for c in rows: print(f"{'once' if c['every'] is None else format(c['every'],'.1f')+' h':>12}  {c['line']}: {c['what']}, {c['why']}")
        print(f"{len(book['lines'] if not o.line else [o.line])-len({c['line'] for c in rows if c['every'] is not None})} lines never need a bot"); return 0
    if o.what=="forecast":
        if not o.line: a.error("name a line or a tier")
        try: name=o.line; got=forecast(book,goal(book,name),o.hours,o.tier or (name if name in book["tiers"] else book["lines"][name]["tier"]))
        except LineError as e: print(e); return 1
        if o.json: print(json.dumps(got,indent=1)); return 0
        print(f"{name} in {o.hours:g} h: {got['worker_hours']:.1f} worker hours, {got['dig_hours']:.1f} of them digging")
        for w in got["ores"]:
            if not w["veins"]: print(f"  {w['good']} {w['amount']:.0f}: comes along with the others. Hold {w['low']} to {w['full']}"); continue
            print(f"  {w['good']} {w['amount']:.0f}: {w['raw_ore']:.0f} raw ore from {w['veins']} x {w['vein']} ({w['dimension']}), {w['dig_hours']:.1f} h dig ({w['tool']}), {w['search_hours']+w['away_hours']:.1f} h way"+(f", or {w['miner_hours']:.1f} h of one {w['miner'].upper()} miner" if "miner" in w else "")+f". Hold {w['low']} to {w['full']}")
        for g,x in {**got["rest"],**got["none"]}.items(): print(f"  {g} {x['amount']:.0f}: {x['how']}")
        return 0
    if o.what=="scale":
        try: found=[scale(book,n) for n in ([o.line] if o.line else book.get("scale",{}))]
        except LineError as e: print(e); return 1
        if o.json: print(json.dumps(found,indent=1)); return 0
        for s in found:
            print(f"{s['line']}: {s['amount']:g} {s['product']} in {s['hours']:g} h at {s['tier'].upper()} for {s['why']}. "+", ".join(f"{m['count']} x {m['tier'].upper()} {m['machine']}" for m in s["machines"])
                  +f". {s['average_eu']:.0f} EU/t average, {s['peak_eu']:.0f} when all run. With one machine for {s['slow']}: {s['alone']:.1f} h")
        return 0
    if not o.line: a.error("name a line")
    try: result=plan(book,o.line,o.rate,o.tier,o.large) if o.what=="plan" else network(book,{o.line:o.rate or book["lines"][o.line]["per_hour"]} if o.line in book["lines"] else {o.line:1},o.tier,o.large)
    except LineError as e: print(e); return 1
    if o.json: print(json.dumps(result,indent=1)); return 0
    if o.what=="plan": show(result); return 0
    for p in result["plans"].values(): show(p)
    print(f"Together {result['average_eu']:.0f} EU/t average. Bring in an hour: "+", ".join(f"{g} {n:.4g}" for g,n in result["raw"].items()))
    return 0


if __name__=="__main__": raise SystemExit(main())
