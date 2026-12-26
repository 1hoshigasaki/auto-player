"""How to make N of a thing: which recipes, in which order, from which raw material, and why. No pack is known here, all names and choices are in recipes.json.

    python packs/gtnh/recipes.py EXPORT plan ITEM[=N] ... [--tier hv] [--have ITEM=N ...] [--machine KIND=TIER ...] [--allow cleanroom ...] [--without KIND ...] [--hands N] [--lot N]
    python packs/gtnh/recipes.py EXPORT ways ITEM [--tier hv]
    python packs/gtnh/recipes.py ages

EXPORT is what /api/recipes gives (1.7.10 or the current pack), plain or gzip. A cost is in seconds of a worker, see "price" in recipes.json.
"""
from collections import Counter,defaultdict
from heapq import heappop,heappush
from math import ceil,floor,inf
from pathlib import Path
import argparse,gzip,json,re

HERE=Path(__file__).parent
USED,KEPT,TOOL=0,1,2  # An ingredient is eaten, only has to be there, or wears out.
FINE,ABSENT,NEVER=0,1,9  # A recipe works now, waits for a machine or a condition, or is out of the question.
SURE=1e-6
PART=("raw material","machine time","power","hand work")


class NoWay(ValueError): pass


def settings(path=HERE/"recipes.json"): return json.loads(Path(path).read_text(encoding="utf8"))


# Reading

def stream(path,size=1<<20):
    """("recipes", dict) and ("names", key, dict), one at a time, so a big export never lies in memory as a whole."""
    with open(path,"rb") as f: packed=f.read(2)==b"\x1f\x8b"
    decode=json.JSONDecoder().raw_decode
    with (gzip.open if packed else open)(path,"rt",encoding="utf-8-sig") as f:
        text,at,end="",0,False
        def more():
            nonlocal text,at,end
            new=f.read(size); end=not new; text,at=text[at:]+new,0
        def peek():
            nonlocal at
            while True:
                while at<len(text) and text[at] in " \t\r\n,:": at+=1
                if at<len(text): return text[at]
                if end: raise ValueError(f"{path} ends too early")
                more()
        def value():
            nonlocal at
            peek()
            while True:
                try: found,stop=decode(text,at)
                except ValueError:
                    if end: raise
                else:
                    if stop<len(text) or end: at=stop; return found  # A number at the edge may go on.
                more()
        if peek()!="{": raise ValueError("an export starts with {")
        at+=1
        while peek()!="}":
            key=value(); opened=peek()
            if key=="recipes" and opened=="[":
                at+=1
                while peek()!="]": yield key,value()
                at+=1
            elif key=="names" and opened=="{":
                at+=1
                while peek()!="}":
                    name=value(); yield key,name,value()
                at+=1
            else: yield key,value()


class Labels:
    """Does one of the patterns fit the name of a thing, or one of its ore dictionary names (written ore:NAME)?"""
    def __init__(self,patterns=()):
        self.fit=re.compile("|".join(f"(?:{p})" for p in patterns)).fullmatch if patterns else lambda label:None
    def __call__(self,labels): return any(self.fit(label) for label in labels)


class Recipe:
    __slots__=("id","type","ins","outs","eu","volts","ticks","heat","circuit","needs","chance","load","bad","hand")


class Book:
    """The recipes of one export. Things and lists of alternatives are numbers here, which saves most of the memory."""
    def __init__(self,data=None,profile=None):
        self.data=data or settings(); self.profile=profile
        self.names,self.index,self.ore,self.shown,self.about=[],{},defaultdict(list),{},{}
        self.groups,self.lookup,self.recipes=[],{},[]
        self.raws,self.skipped={},0

    def thing(self,name):
        if name not in self.index: self.index[name]=len(self.names); self.names.append(name)
        return self.index[name]

    def group(self,names,machine=False):
        key=(tuple(names),machine)
        if key not in self.lookup: self.lookup[key]=len(self.groups); self.groups.append([self.thing(n.lstrip("?")) for n in names])
        return self.lookup[key]

    @classmethod
    def load(cls,path,data=None,profile=None):
        book=cls(data,profile); rows=stream(path)
        if not profile:  # A few thousand types are enough to tell the pack. The loader needs it for the names.
            head=[]
            for row in rows:
                head.append(row)
                if row[0]=="recipes" and book.guess(row[1]["type"]) or len(head)>200000: break
            rows=(r for part in (head,rows) for r in part)
        for row in rows:
            if row[0]=="recipes": book.add(row[1])
            elif row[0]=="names":
                book.describe(row[1],row[2])
            elif row[0]=="skipped": book.skipped+=row[1] if isinstance(row[1],int) else 0
        return book.close()

    @classmethod
    def of(cls,export,data=None,profile=None):
        """The same from a dict in memory, for small exports."""
        book=cls(data,profile)
        for row in export["recipes"]:
            if book.profile or book.guess(row["type"]): break
        for row in export["recipes"]: book.add(row)
        for name,about in export.get("names",{}).items(): book.describe(name,about)
        return book.close()

    def guess(self,kind):
        self.profile=next((n for n,p in self.data["profiles"].items() if re.match(p["detect"],kind)),None)
        return self.profile

    def describe(self,name,about):
        i=self.thing(name); self.shown[i]=about.get("name","")
        for o in about.get("ore",()): self.ore[o].append(i)
        if facts:={k:about[k] for k in ("material","max","keeps","uses") if about.get(k)}: self.about[i]=facts

    @property
    def facts(self):
        if not self.profile: self.profile=self.data["default"]
        if not hasattr(self,"_facts"):
            p=self._facts=self.data["profiles"][self.profile]
            self._circuit=re.compile(p["circuit"]).fullmatch; self._plain=re.compile(p["plain_nbt"]).fullmatch if p.get("plain_nbt") else lambda t:None
        return self._facts

    def names_of(self,part):
        """All names an ingredient stands for. Fluids get fluid: in front, an ore dictionary name or tag #, other content its NBT text or mark.
        ? stands for any mark, where the pack says that an ingredient without a mark takes all of them."""
        if "ore" in part or "tag" in part: return ["#"+(part.get("ore") or part["tag"])]
        if "fluids" in part: return [f if f.startswith("fluid:") else "fluid:"+f for f in part["fluids"]]
        nbt=part.get("nbt","")
        if nbt and self._plain(nbt): nbt=""
        items=part.get("items",[]); marks=part.get("nbts") or [nbt]*len(items); any_="?" if self._facts.get("any_mark") and not nbt and not part.get("nbts") else ""
        return [any_+(i+":0" if self._facts.get("damage") and i.count(":")==1 else i)+mark for i,mark in zip(items,marks)]

    def add(self,row):
        facts=self.facts; r=Recipe(); r.id,r.type,r.circuit,r.bad=row["id"],row["type"],None,None
        crafting=r.hand=bool(re.fullmatch(self.data["hand"],r.type)); takes,gives=defaultdict(float),defaultdict(float)
        r.chance=False
        for part in row["in"]:
            if part.get("empty"): continue
            names=self.names_of(part)
            if not names: self.skipped+=1; return  # Nothing fits, so nobody can make it.
            part_of=1 if part.get("chance") is None else part["chance"]/(part.get("maxChance") or 10000)
            if len(names)==1 and not part_of and (number:=self._circuit(names[0].lstrip("?"))): r.circuit=int(number[1]); continue
            takes[self.group(names,not crafting),KEPT if not part_of else USED]+=part.get("count",1)*(part_of or 1)
        for part in row["out"]:
            names=self.names_of(part)
            if not names or not part.get("count",1): continue
            part_of=1 if part.get("chance") is None else part["chance"]/(part.get("maxChance") or 10000)
            if part_of<1: r.chance=True
            if part_of: gives[self.thing(names[0].lstrip("?"))]+=part.get("count",1)*part_of
        for g,kind in list(takes):  # What goes in and comes out again is no product. A plant that is grown, an acid that is partly left.
            only=self.groups[g][0] if len(self.groups[g])==1 else None
            if kind!=USED or only not in gives: continue
            n=takes.pop((g,USED)); net=gives[only]-n
            if net<-SURE: takes[g,USED]=-net; del gives[only]
            else:
                takes[g,KEPT]=max(n,takes.get((g,KEPT),0))
                if net<SURE: del gives[only]
                else: gives[only]=net
        r.ins,r.outs=tuple((g,n,k) for (g,k),n in takes.items()),tuple(gives.items())
        if not r.outs or row.get("tickOut"): return  # Generators burn things, that is no way to make them.
        power=row.get("tickIn") or []
        r.eu=max((p.get("eu") or 0 for p in power),default=0); r.volts=max((p.get("voltage") or p.get("eu") or 0 for p in power),default=0)
        r.ticks=row.get("ticks") or 0; hot=re.search(facts["hot"],r.type) if facts.get("hot") else None
        r.heat=row.get("heat") or (row.get("special") if hot else None) or (-1 if hot else None)  # -1: needs heat, the export does not say how much.
        r.needs=tuple(sorted({next((n for n,p in self.data["conditions"].items() if re.search(p,str(c))),"other") for c in row.get("conditions",[])}))
        self.recipes.append(r)

    def close(self):
        """After the last row: any damage, any mark, ore names, tools, prices, and what may not be done."""
        facts=self.facts
        for i,about in list(self.about.items()):
            if "keeps" in about: about["keeps"]=self.thing(about["keeps"])
        for name in list(self.names):  # What stays after a craft, for packs whose export does not say it.
            for used,back in facts.get("returns",{}).items():
                if re.fullmatch(used,name): self.about.setdefault(self.index[name],{}).setdefault("keeps",self.thing(back))
        known=len(self.names); ores=defaultdict(list); base,marked=defaultdict(list),defaultdict(list); loose=facts.get("any_mark")
        self.labels=lambda i:(self.names[i],*((self.names[i].split("{")[0],) if loose and "{" in self.names[i] else ()),*("ore:"+o for o in ores[i]))
        for o,things in self.ore.items():
            for i in things: ores[i].append(o)
        for i,name in enumerate(self.names[:known]):
            if facts.get("damage") and name.count(":")==2 and not name.endswith(":32767"): base[name.rsplit(":",1)[0]].append(i)
            if loose and "{" in name: marked[name.split("{")[0]].append(i)
        self.marked=marked; ban=[{k:re.compile(v).fullmatch for k,v in rule.items() if k!="why"} for rule in facts.get("ban",[])]
        shunned=self.shunned={i for i,about in self.about.items() if "material" in about and any(set(rule)=={"material"} and rule["material"](about["material"]) for rule in ban)}
        same=re.compile(facts["same"]).fullmatch if facts.get("same") else None
        for (names,machine),g in self.lookup.items():
            full=[]
            for name,i in zip(names,self.groups[g]):
                any_,name=name[0]=="?",name.lstrip("?")
                if name[0]=="#": full+=self.ore.get(name[1:],[])
                elif facts.get("damage") and name.endswith(":32767"): full+=base[name.rsplit(":",1)[0]] or [i]
                else: full+=[i,*(marked[name] if any_ else ())]
                if machine and same: full+=[j for o in ores[i] if same(o) for j in self.ore[o]]  # Machines take every item of one ore name.
            self.groups[g]=tuple(i for i in dict.fromkeys(full) if i not in shunned)
        n=len(self.names); pick=lambda key:[Labels(facts.get(key,()))(self.labels(i)) for i in range(n)]
        tool=pick("tools"); price=[(Labels([p]),c) for p,c in facts["raw"]]
        for i in range(n):
            if (found:=next((c for fit,c in price if fit(self.labels(i))),None)) is not None: self.raws.setdefault(i,found)
        stacks=[(Labels([p]),c) for p,c in facts.get("stack",[])]
        about=lambda i:self.about.get(i,{})
        self.stack=[about(i).get("max") or next((c for fit,c in stacks if fit(self.labels(i))),self.data["stack"]) for i in range(n)]
        self.uses=[about(i).get("uses") or self.data["tool_uses"] for i in range(n)]
        lasts=[about(i).get("keeps")==i or loose and "keeps" in about(i) and self.names[about(i)["keeps"]]==self.names[i].split("{")[0] for i in range(n)]
        self.share=[1/self.uses[i] if tool[i] or lasts[i] else 1 for i in range(n)]  # A tool that lasts longer may cost more.
        self.keeps={i:a["keeps"] for i,a in self.about.items() if "keeps" in a and not lasts[i]}
        self.fluid=[name.startswith("fluid:") for name in self.names]
        breaks=re.compile(facts["breakers"]).fullmatch if facts.get("breakers") else lambda t:None
        may=pick("may_break")
        self.makers,self.users=defaultdict(list),defaultdict(list)
        for k,r in enumerate(self.recipes):
            if r.hand: r.ins=tuple((g,c,TOOL if kind==USED and any(tool[i] or lasts[i] for i in self.groups[g]) else kind) for g,c,kind in r.ins)
            if not all(self.groups[g] for g,_,_ in r.ins): r.bad="nothing fits an ingredient"
            elif breaks(r.type) and any(kind!=KEPT and not self.fluid[self.groups[g][0]] and not any(may[i] for i in self.groups[g]) for g,_,kind in r.ins): r.bad="recycling"
            elif any(all(self.rule(r,key,fit) for key,fit in rule.items()) for rule in ban): r.bad="not wanted"
            sizes=[(self.data["tank"] if self.fluid[self.groups[g][0]] else self.stack[self.groups[g][0]])/c for g,c,kind in r.ins if kind==USED and self.groups[g]]
            r.load=max(1,floor(min(sizes+[(self.data["tank"] if self.fluid[i] else self.stack[i])/c for i,c in r.outs]+[self.data["most"]])+SURE))
            for i,_ in r.outs: self.makers[i].append(k)
        self.lookup.clear()
        self.within=defaultdict(list)
        for g,things in enumerate(self.groups):
            for i in things: self.within[i].append(g)
        for k,r in enumerate(self.recipes):
            for g in {g for g,_,_ in r.ins}: self.users[g].append(k)
        return self

    def rule(self,r,key,fit):
        if key in ("id","type"): return fit(getattr(r,key))
        if key=="material": return any(fit(self.about.get(i,{}).get("material","")) for i,_ in r.outs)
        if key=="in": return any(fit(l) for g,_,_ in r.ins for i in self.groups[g] for l in self.labels(i))
        if key=="out": return any(fit(l) for i,_ in r.outs for l in self.labels(i))
        raise ValueError(f"unknown rule {key}")

    def find(self,name):
        """The number of a thing from its name, also without damage, or from its display name if only one thing has it."""
        for key in (name,name+":0","fluid:"+name):
            if key in self.index: return self.index[key]
        hits=[i for i,shown in self.shown.items() if shown.lower()==name.lower()]
        if len(hits)==1: return hits[0]
        raise NoWay(f"{name}: "+(f"{len(hits)} things have this name: "+", ".join(self.names[i] for i in hits[:5]) if hits else "not in the export"))

    def called(self,i): return self.names[i]+(f" ({self.shown[i]})" if self.shown.get(i) else "")


def from_lines(path=HERE/"lines.json",data=None):
    """The hand-made book of lines.py as an export. Parts that a workshop shapes stay open where it does not say what they take."""
    lines=json.loads(Path(path).read_text(encoding="utf8")); goods=lines["goods"]; rows=[]; prices={}
    def part(g,n,**k): return {("fluids" if goods.get(g,{}).get("kind")=="fluid" else "items"):[g],"count":n,**k}
    for name,r in lines["recipes"].items():
        lasting=[part(t,1,chance=0) for t in r.get("tools",[])] if isinstance(r.get("tools"),list) else []
        for machine in (r["machine"],*r.get("also",[])):
            clean=r.get("cleanroom") and not lines["machines"][machine].get("no_cleanroom")
            rows.append(dict(id=f"{machine}/{name}",type=machine,ticks=r["ticks"],tickIn=[dict(eu=r["eu"],voltage=r["eu"])] if r["eu"] else [],heat=r.get("heat"),conditions=["cleanroom"] if clean else [],
                **{"in":[part(g,n) for g,n in r["in"].items()]+lasting,"out":[part(g,n,chance=r.get("chance",{}).get(g,1),maxChance=1) for g,n in r["out"].items()]}))
    for g,v in goods.items():
        source=v.get("from",{})
        if "raw" in source: prices["fluid:"+g if v["kind"]=="fluid" else g]=.002 if v["kind"]=="fluid" else 1.5
        elif "per" in source: rows.append(dict(id=f"workshop/{g}",type="workshop",ticks=0,**{"in":[part(lines["lines"][source["line"]]["product"],source["per"])],"out":[part(g,1)]}))
    book=Book(data,"lines")
    for row in rows: book.add(row)
    for name in prices: book.thing(name)
    book.close()
    for name,price in prices.items(): book.raws.setdefault(book.index[name],price)
    return book


# Costs

class State:
    """For each thing: level, cost, recipe and the ingredients it was worked out with. Following the ingredients never runs in a circle."""
    def __init__(self,size=0,groups=0):
        self.level,self.cost,self.best,self.picks,self.top=[NEVER]*size,[inf]*size,[-1]*size,[()]*size,[-1]*groups
    def copy(self):
        new=State()
        for key,value in vars(self).items(): setattr(new,key,value[:])
        return new


class Planner:
    """machines: None for all kinds at the tier, or {kind: tier | {"tier","count","heat"}}. without: kinds that are not there yet, when machines is None.
    allow: conditions that are there, like cleanroom. lot: how many runs a load has on average. Small lots favour short chains."""
    def __init__(self,book,tier=None,machines=None,allow=(),hands=1,without=(),lot=None):
        self.book,data=book,book.data; self.data,self.hands,self.without,self.lot=data,hands,tuple(without),lot or data["lot"]
        self.tiers=list(data["tiers"]); self.volts=list(data["tiers"].values()); self.tier=tier or self.tiers[-1]; self.cap=self.tiers.index(self.tier)
        self.allow=set(allow); self.machines=None if machines is None else {k:(dict(m) if isinstance(m,dict) else {"tier":m}) for k,m in machines.items()}
        self.own=[self.judge(r) for r in book.recipes]; self.stations={}
        self.fixed=[self.process(r) for r in book.recipes]
        self.state=self.solve()

    def station(self,kind):
        """The machine of this kind, or None. Kinds may be named by their last word."""
        if any(kind==k or kind.endswith((":"+k,"."+k)) for k in self.without): return None
        if self.machines is None: return {"tier":self.tier}
        return self.machines.get(kind) or next((m for k,m in self.machines.items() if kind.endswith((":"+k,"."+k))),None)

    def reach(self,r,station):
        """Index of the highest tier it runs. Two energy hatches carry a blast furnace one tier up."""
        return self.tiers.index(station.get("tier") or self.tiers[0])+(1 if re.search(self.data["two_hatches"],r.type) else 0)

    def needed(self,r): return next((n for n,v in enumerate(self.volts) if r.volts<=v),len(self.volts))

    def judge(self,r):
        if r.bad or self.needed(r)-(1 if re.search(self.data["two_hatches"],r.type) else 0)>self.cap: return NEVER
        return ABSENT if self.lacks(r) else FINE

    def lacks(self,r):
        """What stands in the way of this recipe today."""
        found=[c for c in r.needs if c not in self.allow]
        if re.fullmatch(self.data["always"],r.type): return found
        station=self.station(r.type); tier=self.tiers[max(0,self.needed(r)-(1 if re.search(self.data["two_hatches"],r.type) else 0))] if self.needed(r)<len(self.tiers)+1 else "?"
        if station is None: return found+[f"{r.type} ({tier})"]
        if self.needed(r)>self.reach(r,station): found.append(f"{r.type} ({tier}, there is {station['tier']})")
        if r.heat and r.heat>0 and station.get("heat") and station["heat"]<r.heat: found.append(f"{r.type} with {r.heat} K, there is {station['heat']}")
        return found

    def speed(self,r):
        """(EU per tick, ticks for one run) in the machine that is there. Each tier more halves the time for four times the power."""
        station=self.station(r.type) or {"tier":self.tiers[min(self.needed(r),len(self.tiers)-1)]}
        up=max(0,self.tiers.index(station.get("tier") or self.tiers[0])-self.needed(r)) if r.eu else 0; rule=self.data["overclock"]
        return r.eu*rule["power"]**up,max(1,r.ticks/rule["speed"]**up) if r.ticks else 0

    def process(self,r):
        """Cost of one run without its ingredients: machine time, power, hands."""
        price=self.data["price"]
        if r.hand: return 0,0,price["craft"]
        eu,ticks=self.speed(r); return ticks/20*price["machine_second"],eu*ticks*price["eu"],price["load"]/min(r.load,self.lot)

    def weigh(self,state,k):
        """(level, cost of one run, ingredients) with what is known by now. None when something has no way yet."""
        r=self.book.recipes[k]; level=self.own[k]; total=sum(self.fixed[k]); picks=[]
        for g,n,kind in r.ins:
            i=state.top[g]
            if i<0: return None
            if state.level[i]>level: level=state.level[i]
            picks.append(i); total+=state.cost[i]*(n if kind==USED else self.data["price"]["kept"] if kind==KEPT else 1/self.book.uses[i])
        return level,total,tuple(picks)

    def loops(self,state,picks,item):
        if item in picks: return True
        if not self.book.within[item]: return False  # Nothing takes it.
        seen,now,made=set(),set(picks),state.picks
        while now:
            seen|=now; now={p for i in now for p in made[i]}-seen
            if item in now: return True
        return False

    def settle(self,state,item,level,cost,best,picks):
        """Write it down. Gives the lists of alternatives in which it is now the best, or became cheaper."""
        state.level[item],state.cost[item],state.best[item],state.picks[item]=level,cost,best,picks; changed,share=[],self.book.share
        for g in self.book.within[item]:
            top=state.top[g]
            if top<0 or top==item or (level,cost*share[item])<(state.level[top],state.cost[top]*share[top]): state.top[g]=item; changed.append(g)
        return changed

    def solve(self):
        """Cheapest things first. A recipe counts once all ingredients are settled, so nothing can lead back to itself.
        First with the machines that are there, then with missing ones, at last with things that nobody knows a source for."""
        book=self.book; state=State(len(book.names),len(book.groups)); waits=[len({g for g,_,_ in r.ins}) for r in book.recipes]
        later,queue=[],[]
        def offer(k):
            if self.own[k]==NEVER: return
            if self.own[k]>phase: later.append(k); return
            level,total,picks=self.weigh(state,k)
            for i,n in book.recipes[k].outs:
                if state.cost[i]==inf: heappush(queue,(total/n,i,k,max(level,phase),picks))
        def run():
            while queue:
                cost,item,k,level,picks=heappop(queue)
                if state.cost[item]<inf: continue
                new=[g for g in book.within[item] if state.top[g]<0]
                self.settle(state,item,level,cost,k,picks)
                for g in new:
                    for user in book.users[g]:
                        waits[user]-=1
                        if not waits[user]: offer(user)
        for phase in (0,1,2):
            if phase==0:
                for i,price in book.raws.items(): heappush(queue,(price,i,-1,0,()))
                for k,n in enumerate(waits):
                    if not n: offer(k)
            elif phase==1:
                now,later=later,[]
                for k in now: offer(k)
            else:
                for i in range(len(book.names)):
                    if state.cost[i]==inf and i not in book.shunned and all(book.recipes[k].bad for k in book.makers[i]): heappush(queue,(self.data["price"]["unknown_fluid" if book.fluid[i] else "unknown"],i,-1,2,()))
            run(); self.improve(state,range(len(book.recipes)))
        return state

    def improve(self,state,todo,only=None):
        """Take cheaper recipes as long as there are any, but never one that would need its own product."""
        book=self.book; todo=[k for k in todo if self.own[k]!=NEVER]
        for _ in range(self.data["rounds"]):
            again=set()
            for k in todo:
                if not (found:=self.weigh(state,k)): continue
                level,total,picks=found
                for i,n in book.recipes[k].outs:
                    if only is not None and i not in only: continue
                    if state.best[i]<0 and state.cost[i]<inf and state.level[i]<=level: continue  # Raw, in stock, or without a source.
                    if (level,total/n)>=(state.level[i],state.cost[i]*.999) or self.loops(state,picks,i): continue
                    for g in self.settle(state,i,level,total/n,k,picks): again.update(book.users[g])
            if not again: break
            todo=[k for k in sorted(again) if self.own[k]!=NEVER]

    # Plans

    def like(self,i):
        """The same thing with a mark, when only that can be made. A wrench has no recipe, a wrench of iron has."""
        state=self.state; able=[j for j in self.book.marked.get(self.book.names[i],()) if state.level[j]<2] if state.level[i]>1 else ()
        return min(able,key=lambda j:(state.level[j],state.cost[j])) if able else i

    def goals(self,wanted):
        found=Counter()
        for name,n in wanted.items():
            found[self.like(self.book.find(name))]+=n
        return found

    def plan(self,wanted,have=None):
        """wanted and have: {name: amount}. What is there gets used first, and recipes that use it look cheaper as long as it lasts."""
        want=self.goals(wanted); stock=Counter()
        for name,n in (have or {}).items():
            if n>0:
                try: stock[self.book.find(name)]+=n
                except NoWay: continue  # A bag holds many things that no recipe names.
        cheap={i for i in stock if i not in want}; plan=None
        for _ in range(4):
            state=self.state
            if cheap:
                state=state.copy(); todo=set()
                for i in cheap:
                    j=self.like(i); old=self.state.cost[j] if self.state.cost[j]<inf else self.data["price"]["unknown_fluid" if self.book.fluid[i] else "unknown"]
                    for g in self.settle(state,i,0,old*self.data["price"]["owned"],state.best[i],state.picks[i]): todo.update(self.book.users[g])
                self.improve(state,sorted(todo))
            plan=Plan(self,state,want,stock); short=cheap&plan.short
            if not short: break
            cheap-=short
        return self.renew(plan,state,want,stock)

    def renew(self,plan,state,want,stock):
        """Second try with what the first plan leaves over. A metal that comes back as a salt can be won back instead of dug again.
        The steps of such a loop feed each other, so no search from raw material can find them. Counts only if the loop really closes."""
        price=lambda n:n[1]*state.cost[n[0]]
        value=sorted(((i,n) for i,n in plan.left.items() if i in plan.byproduct and i not in self.book.raws and state.cost[i]<inf),key=price,reverse=True)
        back={i for i,_ in value[:self.data["renew"]]}
        near=set(plan.order); near|={state.top[g] for i in plan.order for k in self.book.makers[i] if self.own[k]!=NEVER for g,_,_ in self.book.recipes[k].ins}  # Looking at the whole pack again would take seconds.
        for _ in range(8):
            if not back: break
            new=state.copy(); todo=set()
            for i in back:
                for g in self.settle(new,i,0,new.cost[i]*self.data["price"]["owned"]/10,-1,()): todo.update(self.book.users[g])
            self.improve(new,sorted(todo),near); other=Plan(self,new,want,stock,back); open_=back&other.open
            if not open_: return other if other.cost<plan.cost else plan
            back-=open_
        return plan

    def missing(self,item,limit=12):
        """Why there is no way to it: from the goal down to the ends of the chain."""
        book,state=self.book,self.state; gaps,seen,queue=[],set(),[item]
        while queue and len(gaps)<limit:
            i=queue.pop(0)
            if i in seen or state.cost[i]<inf: continue
            seen.add(i); makers=[book.recipes[k] for k in book.makers[i]]; open_=[r for r in makers if not r.bad and self.judge(r)!=NEVER]
            if not makers: gaps.append(f"{book.called(i)}: no recipe")
            elif not open_:
                over=[r for r in makers if not r.bad]
                gaps.append(f"{book.called(i)}: "+(f"needs {self.tiers[min(min(map(self.needed,over)),len(self.tiers)-1)]} power" if over else "only by "+"/".join(sorted({r.bad for r in makers}))))
            for r in open_: queue.extend(book.groups[g][0] for g,_,_ in r.ins if state.top[g]<0)
        return gaps or ["it can only be made from itself"]

    # Reasons

    def split(self,state,i,memo):
        """Cost of a thing in raw material, machine time, power and hand work."""
        stack=[i]
        while stack:
            j=stack[-1]
            if j in memo: stack.pop(); continue
            k=state.best[j]
            if k<0: memo[j]=(state.cost[j],0,0,0); continue
            open_=[p for p in state.picks[j] if p not in memo]
            if open_: stack.extend(open_); continue
            memo[j]=self.parts(state,k,state.picks[j],dict(self.book.recipes[k].outs)[j],memo)
        return memo[i]

    def parts(self,state,k,picks,gives,memo):
        r=self.book.recipes[k]; total=[0,*self.fixed[k]]
        for (_,n,kind),i in zip(r.ins,picks):
            n=n if kind==USED else self.data["price"]["kept"] if kind==KEPT else 1/self.book.uses[i]
            for x,c in enumerate(self.split(state,i,memo)): total[x]+=n*c
        return tuple(c/gives for c in total)

    def ways(self,item,state=None,memo=None):
        """Every other way that could be used, cheapest first: (level, cost, parts, recipe number, ingredients, whether it goes in a circle)."""
        state=state or self.state; memo={} if memo is None else memo; found=[]
        for k in self.book.makers[item]:
            if self.own[k]==NEVER or not (seen:=self.weigh(state,k)): continue
            level,_,picks=seen; round_=self.loops(state,picks,item)
            if k==state.best[item]: level,picks,round_=state.level[item],state.picks[item],False
            split=self.parts(state,k,picks,dict(self.book.recipes[k].outs)[item],memo)
            found.append((level,sum(split),split,k,picks,round_))
        return sorted(found,key=lambda w:(w[5],w[0],w[1],w[3]))

    def short(self,kind): return re.split(r"[:.]",kind)[-1]

    def main(self,k,picks):
        used=[(n*self.state.cost[i] if self.state.cost[i]<inf else 0,i) for (_,n,kind),i in zip(self.book.recipes[k].ins,picks) if kind==USED]
        return self.book.shown.get(max(used)[1]) or self.book.names[max(used)[1]] if used else "nothing"

    def why(self,item,state=None,memo=None):
        """One line."""
        state=state or self.state; memo={} if memo is None else memo; k=state.best[item]
        if k<0 and item in self.book.raws: return "raw material"
        if k<0: return "comes back from another job" if self.state.best[item]>=0 else "raw material" if item in self.book.raws else "no recipe known, has to be found"
        mine=self.parts(state,k,state.picks[item],dict(self.book.recipes[k].outs)[item],memo); others=[w for w in self.ways(item,state,memo) if w[3]!=k and not w[5]]
        left_out=Counter(self.book.recipes[o].bad for o in self.book.makers[item] if self.book.recipes[o].bad); note=f", {left_out['recycling']} recycling ways left out" if left_out["recycling"] else ""
        if not others: return "the only way"+note
        rival=min(others,key=lambda w:(w[0],w[1])); r=self.book.recipes[rival[3]]; name=f"{self.short(r.type)} from {self.main(rival[3],rival[4])}"
        if rival[0]>state.level[item]: return f"the only way with what is there, {name} would need {', '.join(self.lacks(r)) or 'something that is missing'}"+note
        gain=max(range(4),key=lambda x:rival[2][x]-mine[x])
        return f"best of {len(others)+1} ways: {sum(mine):.3g} s against {sum(rival[2]):.3g} s for {name}, mostly less {PART[gain]}"+note


class Plan:
    """The work for some goals. jobs is a list in working order; jobs of one group do not wait for each other."""
    def __init__(self,planner,state,want,stock,back=()):
        self.planner,self.state,self.book,self.want,self.back=planner,state,planner.book,want,set(back)
        for i in want:
            if state.cost[i]==inf and stock[i]<want[i]: raise NoWay(f"No way to {self.book.called(i)}. "+"; ".join(planner.missing(i)))
        self.links(); self.count(Counter(stock))
        price,own=planner.data["price"],planner.state.cost; self.cost=sum(n*(own[i] if own[i]<inf else price["unknown"]) for part in (self.raw,self.unknown,self.first) for i,n in part.items())+sum(n*sum(planner.fixed[state.best[i]]) for i,n in self.runs.items())
        if not self.open: self.build()

    def gives(self,i):
        """All that the recipe of this thing makes in one run. A bucket that stays after a craft depends on what was picked."""
        r=self.book.recipes[self.state.best[i]]; found=Counter(dict(r.outs))
        if r.hand:
            for (_,n,kind),p in zip(r.ins,self.state.picks[i]):
                if kind==USED and p in self.book.keeps: found[self.book.keeps[p]]+=n
        return found

    # Which by-product can stand in for which work

    def links(self):
        """Edges between the things of the plan. before: whose amount has to be known first. waits: what has to be done first."""
        state,book=self.state,self.book; nodes,stack=set(),list(self.want)
        while stack:
            i=stack.pop()
            if i in nodes: continue
            nodes.add(i); stack.extend(state.picks[i])
        self.before={i:set(state.picks[i]) for i in nodes}; self.waits={i:set(state.picks[i]) for i in nodes}; self.credit,self.round=set(),set(); users=defaultdict(set)
        for i in nodes:
            for p in state.picks[i]: users[p].add(i)
        def reaches(graph,start,ends):
            stack,seen=[start],set()
            while stack:
                i=stack.pop()
                if i in ends: return True
                if i not in seen: seen.add(i); stack.extend(graph[i])
            return False
        extra=[(a,o) for a in sorted(nodes) if state.best[a]>=0 for o in self.gives(a) if o!=a and o in nodes]
        for a,o in extra:
            if reaches(self.before,o,{a}): continue
            self.before[a].add(o); self.credit.add((a,o))
            if reaches(self.waits,a,users[o]): self.round.add(o); continue  # It comes back after its use, like an empty cell or the chlorine of a titanium line. So it goes round.
            for u in users[o]: self.waits[u].add(a)
        self.order,seen=[],set()
        for goal in self.want:
            stack=[(goal,iter(sorted(self.before[goal])))] if goal not in seen else []; seen.add(goal)
            while stack:
                i,left=stack[-1]
                nxt=next((p for p in left if p not in seen),None)
                if nxt is None: self.order.append(i); stack.pop()
                else: seen.add(nxt); stack.append((nxt,iter(sorted(self.before[nxt]))))
        self.order.reverse()

    def count(self,stock):
        """How often each recipe runs. Users come before what they use, so every amount is complete when it is needed."""
        state,book,data=self.state,self.book,self.planner.data; need=Counter(self.want); keep,wear,made,loop=Counter(),Counter(),defaultdict(list),Counter()
        self.runs,self.raw,self.unknown,self.used,self.left,self.keep,self.tools,self.short,self.circulate,self.open,self.first={},Counter(),Counter(),Counter(),Counter(),Counter(),Counter(),set(),Counter(),set(),Counter()
        for i in self.order:
            if keep[i]: need[i]+=keep[i]; self.keep[i]=keep[i]
            if wear[i]: n=ceil(wear[i]/book.uses[i]-SURE); need[i]+=n; self.tools[i]=n
            total=need[i]; back=sum(n for a,n in made[i] if (a,i) in self.credit); extra=sum(n for _,n in made[i])-back
            if i in self.round and back:  # The first load has to be there before anything comes back.
                start=max([loop[i]]+[total*min(1,book.recipes[state.best[a]].load/self.runs[a]) for a,_ in made[i] if (a,i) in self.credit and a in self.runs])
                buy=max(total-back,min(total,start)); self.circulate[i]=ceil(buy-SURE); self.left[i]+=back-(total-buy); left=buy
            else: left=max(0,total-back); self.left[i]+=max(0,back-total)
            if i in self.back and left>SURE:
                if back>=total-SURE and left<=total/2: self.first[i]=left; left=0  # Only the first load comes from outside. When that is most of it, a loop is not worth it.
                else: self.open.add(i)
            self.left[i]+=extra
            if stock[i] and left>SURE:
                take=min(left,stock[i]); self.used[i]=take; left-=take
                if left>SURE: self.short.add(i)
            if left<=SURE: continue
            k=state.best[i]
            if k<0: (self.raw if i in book.raws else self.unknown)[i]+=left if book.fluid[i] else ceil(left-SURE); continue
            r=book.recipes[k]; gives=dict(r.outs)[i]; runs=ceil(left/gives-SURE)
            full=ceil(runs/r.load)*r.load
            if i not in self.want and not r.hand and full-runs<=r.load*(1-data["fill_up"]["from"]) and (full-runs)*gives*state.cost[i]<=data["fill_up"]["spare"]: runs=full
            self.runs[i]=runs; self.left[i]+=runs*gives-left
            for (g,n,kind),p in zip(r.ins,state.picks[i]):
                if kind==USED:
                    need[p]+=runs*n
                    loop[p]=max(loop[p],n*min(runs,r.load))
                elif kind==KEPT: keep[p]=max(keep[p],n)
                else: wear[p]+=runs*n
            for o,n in self.gives(i).items():
                if o!=i:
                    if o in need or o in self.before: made[o].append((i,runs*n))
                    else: self.left[o]+=runs*n
        self.byproduct={o for i in self.runs for o in self.gives(i) if o!=i}
        self.left=Counter({i:n for i,n in self.left.items() if n>SURE})

    def build(self):
        planner,state,book=self.planner,self.state,self.book; rank={i:n for n,i in enumerate(reversed(self.order))}; depth,deps,memo={},{},{}
        def after(i):
            """Jobs this one waits for. What is in stock or raw waits for nothing."""
            return {p for p in self.waits[i] if p in self.runs}
        for start in self.runs:
            stack=[start]
            while stack:
                i=stack[-1]
                if i in depth: stack.pop(); continue
                deps[i]=after(i); open_=[p for p in deps[i] if p not in depth]
                if open_: stack.extend(open_); continue
                depth[i]=1+max((depth[p] for p in deps[i]),default=0)
        jobs={}
        for i in sorted(self.runs,key=lambda i:(depth[i],rank[i])):
            k,runs=state.best[i],self.runs[i]; r=book.recipes[k]; eu,ticks=planner.speed(r); hand=r.hand; loads=ceil(runs/r.load)
            many=1 if hand else (planner.station(r.type) or {}).get("count",1)
            seconds=runs*planner.data["price"]["craft"] if hand else ceil(loads/many)*min(runs,r.load)*ticks/20 if loads>=many else ceil(runs/many)*ticks/20
            part=lambda kinds:{book.names[p]:round(n*runs if kind==USED else n,3) for (_,n,kind),p in zip(r.ins,state.picks[i]) if kind in kinds}
            jobs[i]=dict(makes=book.names[i],amount=round(runs*dict(r.outs)[i],3),recipe=r.id,machine=r.type,runs=runs,loads=loads,per_load=r.load,uses=part((USED,)),keeps=[*part((KEPT,))],tools=[*part((TOOL,))],
                also={book.names[o]:round(n*runs,3) for o,n in self.gives(i).items() if o!=i},average=r.chance,tier=None if hand or not r.eu else planner.tiers[min(planner.needed(r),len(planner.tiers)-1)],eu=round(eu),heat=r.heat,circuit=r.circuit,
                conditions=list(r.needs),missing=planner.lacks(r),seconds=round(seconds,1),group=depth[i],hand=hand,why=planner.why(i,state,memo),item=i)
        self.time(jobs,deps)
        number={i:n for n,i in enumerate(jobs)}; self.jobs=list(jobs.values())
        for i,job in jobs.items(): job["after"]=sorted(number[p] for p in deps[i])

    def time(self,jobs,deps):
        """When each job starts if every machine of a kind works on one job at a time. Long chains go first."""
        tail,users=dict.fromkeys(jobs,0),defaultdict(set)
        for i in jobs:
            for p in deps[i]: users[p].add(i)
        for i in reversed(jobs): tail[i]=jobs[i]["seconds"]+max((tail[u] for u in users[i]),default=0)
        free,hands,left,ready=defaultdict(float),[0.0]*self.planner.hands,{i:len(deps[i]) for i in jobs},{i:0.0 for i in jobs if not deps[i]}
        while ready:
            begin=lambda i:max(ready[i],min(hands) if jobs[i]["hand"] else free[jobs[i]["machine"]])
            i=min(ready,key=lambda i:(begin(i),-tail[i],i)); start=begin(i); end=start+jobs[i]["seconds"]; del ready[i]
            if jobs[i]["hand"]: hands[hands.index(min(hands))]=end
            else: free[jobs[i]["machine"]]=end
            jobs[i]["start"],jobs[i]["end"]=round(start,1),round(end,1)
            for u in users[i]:
                left[u]-=1
                if not left[u]: ready[u]=max(jobs[p]["end"] for p in deps[u])
        self.seconds=max((j["end"] for j in jobs.values()),default=0)

    # Results

    def named(self,counter): return {self.book.names[i]:round(n,3) for i,n in sorted(counter.items(),key=lambda c:-c[1])}

    @property
    def groups(self):
        found=defaultdict(list)
        for n,j in enumerate(self.jobs): found[j["group"]].append(n)
        return [found[g] for g in sorted(found)]

    @property
    def shopping(self): return self.named(self.raw)

    @property
    def missing(self):
        """Machines and conditions that are not there yet, and things nobody knows a source for."""
        own={j["machine"] for j in self.jobs}&{self.book.names[i] for i in self.want}
        return {"needs":sorted({m for j in self.jobs for m in j["missing"]}|{f"{m}, which is what gets built. Plan again without it" for m in own}),"unknown":self.named(self.unknown),"heat_unknown":sorted({j["machine"] for j in self.jobs if j["heat"]==-1})}

    def ores(self,path=HERE/"ores.json"):
        """({name in ores.json: amount}, the rest). As metal where a raw ore only gets smelted, because any ore of the metal will do. Feed the first one to ores.trips."""
        data=json.loads(Path(path).read_text(encoding="utf8")); facts=self.book.facts; plain=lambda n:re.sub(r"[^a-z0-9]","",n.lower())
        known={plain(o):o for o in data["ores"]}|{plain(m):m for v in data["ores"].values() for m in [v.get("smelts_to")] if m}
        def look(i,patterns):
            for p in patterns:
                for label in self.book.labels(i):
                    if (hit:=re.fullmatch(p,label)) and (name:=known.get(plain(self.planner.data["ore_alias"].get(hit[1].lower(),hit[1])))): return name
        found,rest,done=Counter(),Counter(),Counter()
        for i,runs in self.runs.items():
            r=self.book.recipes[self.state.best[i]]; used=[(p,n) for (_,n,kind),p in zip(r.ins,self.state.picks[i]) if kind==USED]
            if len(used)==1 and used[0][0] in self.raw and look(used[0][0],facts.get("ore_name",())) and (metal:=look(i,facts.get("metal_name",()))):
                part=min(1,self.raw[used[0][0]]/(runs*used[0][1])); found[metal]+=ceil(runs*dict(r.outs)[i]*part-SURE); done[used[0][0]]+=runs*used[0][1]*part
        for i,n in self.raw.items():
            if n-done[i]<.5: continue
            name=look(i,facts.get("ore_name",())); (found if name else rest)[name or self.book.names[i]]+=ceil(n-done[i])
        return dict(found),dict(rest)

    def totals(self):
        return dict(jobs=len(self.jobs),groups=len(self.groups),crafts=sum(j["runs"] for j in self.jobs if j["hand"]),loads=sum(j["loads"] for j in self.jobs if not j["hand"]),
            energy=round(sum(j["eu"]*self.planner.speed(self.book.recipes[self.state.best[j["item"]]])[1]*j["runs"] for j in self.jobs)),seconds=self.seconds)

    def show(self,full=True):
        lines=[f"{', '.join(f'{n:g} {self.book.called(i)}' for i,n in self.want.items())}: {self.totals()}"]
        if full:
            for n,j in enumerate(self.jobs):
                lines.append(f"[{j['group']}] {n}: {j['amount']:g} {j['makes']} by {self.planner.short(j['machine'])}{' '+j['tier'] if j['tier'] else ''}{' circuit '+str(j['circuit']) if j['circuit'] is not None else ''}{' '+str(j['heat'])+' K' if (j['heat'] or 0)>0 else ''}, {j['runs']} runs in {j['loads']} loads, {j['start']:.0f} to {j['end']:.0f} s: "
                    +" + ".join(f"{c:g} {p}" for p,c in j["uses"].items())+(f", keeps {', '.join(j['keeps'])}" if j["keeps"] else "")+(f", tools {', '.join(j['tools'])}" if j["tools"] else "")+f" | {j['why']}")
        lines.append("raw: "+(", ".join(f"{n:g} {p}" for p,n in self.shopping.items()) or "nothing"))
        for name,value in (("from stock",self.named(self.used)),("left over",self.named(self.left)),("goes round, fill once",self.named(self.circulate)),("of that from outside",self.named(self.first)),*self.missing.items()):
            if value: lines.append(f"{name}: "+(", ".join(f"{n:g} {p}" for p,n in value.items()) if isinstance(value,dict) else ", ".join(value)))
        return "\n".join(lines)


# Ages

def ages(book=None,data=None,progression=HERE/"progression.json"):
    """{age: plan and what it does not cover}. Only the goods of the hand-made book count, until there is a real export."""
    data=data or settings(); book=book or from_lines(data=data); names=data["ages"]["goods"]; steps=json.loads(Path(progression).read_text(encoding="utf8"))["ages"]; result={}
    for age,tier in data["ages"]["tier"].items():
        want,open_,facts=Counter(),[],set(data["ages"]["facts"])
        for step in steps.get(age,[]):
            for item in step["items"]:
                good,unit=names.get(item["name"]),data["ages"]["units"].get(item.get("unit") or "")
                if good and unit and item.get("amount"): good,size=good if isinstance(good,list) else (good,1); want[good]+=item["amount"]*unit*size
                elif item.get("amount") and item["name"] not in facts and not item.get("unit"): open_.append((item["name"],item["amount"]))
        planner=Planner(book,tier,allow=data["ages"]["allow"].get(age,())); plans,failed,total={},{},Counter()
        for name,n in want.items():
            try: planner.plan({name:n}); total[name]=n
            except NoWay as e: failed[name]=str(e)
        result[age]=dict(want=dict(want),plan=planner.plan(total) if total else None,failed=failed,open=open_)
    return result


def show_ages(found):
    lines=[]
    for age,one in found.items():
        lines.append(f"== {age}: {', '.join(f'{n:g} {g}' for g,n in one['want'].items()) or 'nothing that the book knows'}")
        if one["plan"]:
            lines.append("raw: "+", ".join(f"{n:g} {g}" for g,n in one["plan"].shopping.items()))
            for key,text in (("unknown","parts without a recipe in the book"),("needs","needs")):
                if value:=one["plan"].missing[key]: lines.append(f"{text}: "+", ".join(f"{value[v]:g} {v}" if isinstance(value,dict) else v for v in value))
        lines+=[f"no way: {e}" for e in one["failed"].values()]
        lines.append(f"not covered, {len(one['open'])} entries: "+", ".join(f"{n:g} {g}" for g,n in one["open"][:12])+(" ..." if len(one["open"])>12 else ""))
    return "\n".join(lines)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("export"); p.add_argument("do",nargs="?",choices=("plan","ways")); p.add_argument("items",nargs="*")
    p.add_argument("--tier"); p.add_argument("--have",nargs="*",default=[]); p.add_argument("--machine",nargs="*"); p.add_argument("--allow",nargs="*",default=[]); p.add_argument("--hands",type=int,default=1); p.add_argument("--without",nargs="*",default=[]); p.add_argument("--lot",type=int); p.add_argument("--short",action="store_true")
    a=p.parse_args(argv)
    if a.export=="ages": print(show_ages(ages())); return
    if not a.do or not a.items: p.error("say plan or ways, and a thing")
    pair=lambda text,one=1:(text.rsplit("=",1)[0],float(text.rsplit("=",1)[1])) if "=" in text else (text,one)
    machines=None if a.machine is None else dict(m.split("=",1) for m in a.machine)
    planner=Planner(Book.load(a.export),a.tier,machines,a.allow,a.hands,a.without,a.lot)
    if a.do=="plan":
        made=planner.plan(dict(map(pair,a.items)),dict(map(pair,a.have))); print(made.show(not a.short)); found,rest=made.ores(); print("for ores.py:",found); return
    for name in a.items:
        i=planner.book.find(name); print(planner.book.called(i),"|",planner.why(i))
        for level,cost,split,k,picks,circle in planner.ways(i)[:15]:
            r=planner.book.recipes[k]; print(f"  {cost:8.3g} s  {r.id}  from {planner.main(k,picks)}  "+", ".join(f"{t} {c:.3g}" for t,c in zip(PART,split) if c>1e-4)+("  in a circle" if circle else "")+(f"  missing: {', '.join(planner.lacks(r))}" if level and planner.lacks(r) else ""))


if __name__=="__main__":
    try: main()
    except NoWay as e: raise SystemExit(str(e))
