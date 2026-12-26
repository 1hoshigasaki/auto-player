"""Where ore veins are, what they hold, and who digs which one. All facts come from ores.json, so another pack only needs another file.

    python packs/gtnh/ores.py centres X Z [COUNT] | vein NAME | metal NAME [DIMENSION] | odds [DIMENSION]

Counts are averages for the vein type, never a promise for one vein. Nothing here reads the world, so what was really dug has to be reported with Book.dug.
"""
from collections import Counter
from functools import lru_cache
from itertools import islice
from pathlib import Path
import json
import math
import os
import sys

HERE=Path(__file__).parent
KINDS=("primary","secondary","between","sporadic")
AGES=("stone","steam","lv","mv","hv","ev","iv","luv")


def reached(age,needed): return AGES.index(age)>=AGES.index(needed)


@lru_cache(maxsize=4)
def load(path=HERE/"ores.json"): return json.loads(Path(path).read_text(encoding="utf8"))


def vein(name,data=None):
    if isinstance(name,dict): return name
    for one in (data or load())["veins"]:
        if name in (one["id"],one["name"]): return one
    raise KeyError(f"no vein called {name}")


def ores_of(name,data=None): return {vein(name,data)[kind] for kind in KINDS}


def heights(name,dimension=None):
    one=vein(name)
    return one.get("y_in",{}).get(dimension,one["y"])


# The grid

def seed(index,pattern="equal"):
    """Chunk number of the vein with this running number on one axis."""
    return 3*index+1 if pattern=="equal" or index>=0 else 3*index+2


def is_vein_chunk(chunk_x,chunk_z,pattern="equal"):
    rule=(lambda chunk:chunk%3==1) if pattern=="equal" else (lambda chunk:abs(chunk)%3==1)
    return rule(chunk_x) and rule(chunk_z)


def centre(chunk): return chunk[0]*16+8,chunk[1]*16+8


def spiral(x,z,pattern="equal"):
    """All vein chunks, ring by ring around the nearest one, in walking order."""
    def nearest(block):
        guess=math.floor(block/48)
        return min(range(guess-2,guess+3),key=lambda index:abs(seed(index,pattern)*16+8-block))
    a,b=nearest(x),nearest(z)
    yield seed(a,pattern),seed(b,pattern)
    ring=0
    while True:
        ring+=1
        side=range(-ring,ring)
        for da,db in [(i,-ring) for i in side]+[(ring,i) for i in side]+[(-i,ring) for i in side]+[(-ring,-i) for i in side]:
            yield seed(a+da,pattern),seed(b+db,pattern)


def next_centres(x,z,count=8,known=(),pattern="equal"):
    """The next vein chunks that nobody has looked at."""
    known={tuple(chunk) for chunk in known}
    return list(islice((chunk for chunk in spiral(x,z,pattern) if chunk not in known),count))


# What a vein holds

def _lines(size,density,low,high):
    """Columns of blocks along one axis, averaged over three widths to each side: (chunk distance, dice for each local density) -> how many."""
    offsets=[round((size-1)*part) for part in (1/6,1/2,5/6)]
    lines=Counter()
    for before in offsets:
        for after in offsets:
            west,east=-before,16+after
            for block in range(max(west,low),min(east,high)):
                chunk=(block-2)//16
                if -2<=chunk<=2: lines[abs(chunk),max(abs(west-block),abs(east-block))]+=1/9
    return lines


@lru_cache(maxsize=512)
def _count(size,density,low,high):
    """Expected blocks of each kind inside a square from low to high around the vein chunk (its own blocks are 0 to 15), as if all were stone."""
    lines=_lines(size,density,low,high)
    layers=load()["generation"]["layers"]
    result=dict.fromkeys(KINDS,0.0)
    for (ax,x),nx in lines.items():
        for (az,z),nz in lines.items():
            local=max(1,density//int(math.sqrt(2+ax*ax+az*az)))
            hit=1-(1-1/max(1,x//local))*(1-1/max(1,z//local))
            for layer in layers:
                free=nx*nz
                for kind in ("primary","between","secondary"):
                    if kind in layer:
                        result[kind]+=free*hit
                        free*=1-hit
                result["sporadic"]+=free*hit/7
    return result


def expected(name,radius=None,share=1.0,data=None):
    """{ore: blocks} in a vein, or only in the square of that radius around its centre."""
    one=vein(name,data)
    low,high=(-48,64) if radius is None else (8-radius,8+radius+1)
    solid=(data or load())["generation"]["solid"]["value"]
    found=Counter()
    for kind,count in _count(one["size"],one["density"],low,high).items(): found[one[kind]]+=count*solid*share
    return dict(found)


def indicator_smalls(name,dug_from,dug_to,seen=8):
    """How many small ores of the vein a shaft inside the vein's chunk shows. seen: blocks that are visible in one layer of a 1x2 shaft."""
    rules=load()["generation"]
    low,high=rules["small_y"]
    tries=256*vein(name)["density"]//10*rules["small_factor"]*len(KINDS)
    depth=max(0,min(dug_from,high)-max(dug_to,low))
    return tries/(256*(high-low))*depth*seen*rules["solid"]["value"]


def odds(dimension="overworld",surface=None,data=None):
    """{vein id: chance that a grid point holds it}. High veins often fall into the air, and then the game rolls again."""
    data=data or load()
    place=data["dimensions"][dimension]
    surface=place["surface"] if surface is None else surface
    fits={}
    for one in data["veins"]:
        if dimension not in one["dimensions"]: continue
        low,high=heights(one,dimension)
        starts=max(high,low+9)-low-5
        # The lowest layer sits one block under the start and has to find stone.
        fits[one["id"]]=one["weight"],1.0 if place.get("free_height") else max(0,min(starts,surface+2-low))/starts
    total=sum(weight for weight,_ in fits.values())
    ground=sum(weight*fit for weight,fit in fits.values())/total
    if not ground: return {}
    filled=1-(1-ground)**data["generation"]["attempts"]
    return {name:weight*fit/total/ground*filled for name,(weight,fit) in fits.items() if fit}


# From ore to metal

def _add(result,ore,amount,data,age):
    """A dust of something becomes the metal it smelts to, if a plain furnace can do it."""
    facts=data["ores"].get(ore,{})
    into=facts.get("smelts_to",ore)
    result[into if not facts.get("needs_ebf") or reached(age,"lv") else ore]+=amount


def yields(ore,age="lv",route=None,data=None):
    """{thing: amount} from ONE raw ore with what the age has. route: a name from processing.routes, or None for main metal only.

    Without a route the best way for the main product counts. Byproducts of macerators only count from the age the pack file names."""
    data=data or load()
    facts=data["ores"].get(ore)
    if facts is None: raise KeyError(f"no ore called {ore}")
    crushed=facts["crushed"]*(2 if reached(age,"steam") else 1)
    result=Counter()
    smelts=facts.get("smelts_to")
    hot=facts.get("needs_ebf") and not reached(age,"lv")
    if route is None:
        if smelts and not hot:
            ways=[crushed,facts.get("smelt_count",1)]
            if reached(age,"steam") and facts.get("bricked_furnace"): ways.append(crushed*1.5)
            if reached(age,"mv") and facts.get("ebf_calcite"): ways.append(facts["ebf_calcite"]*facts.get("smelt_count",1))
            result[smelts]+=max(ways)
        elif ore=="oilsands":
            if reached(age,"lv"): result["heavy_oil"]+=2000
        else: result[ore]+=facts["crushed"] if facts.get("gem") else crushed  # Gems come whole from the hammer, a macerator makes dust.
        return dict(result)
    if route not in data["processing"]["routes"]: raise KeyError(f"no route called {route}")
    if not reached(age,"steam"): raise ValueError("ore processing starts in the steam age")
    steps,chance,extra=data["processing"]["routes"][route],data["processing"]["chances"],facts["byproducts"]
    fine=reached(age,data["processing"]["macerator_byproducts_from"]["age"])
    side=lambda index:extra[min(index,len(extra)-1)] if extra else ore
    if fine and extra: _add(result,side(0),chance["raw"]*facts.get("byproduct_factor",1),data,age)
    if "wash" in steps: _add(result,side(0),crushed*chance["wash"],data,age)
    if "bath" in steps:
        fluid={"mercury":"mercury","persulfate":"sodium_persulfate"}[route]
        for bath in facts.get("bath",()):
            if bath["fluid"]==fluid: _add(result,bath["gives"],crushed*bath["chance"],data,age); break
        else: raise ValueError(f"{ore} has no {fluid} bath")
    if "thermal" in steps:
        _add(result,side(1),crushed*chance["thermal"],data,age)
        if fine: _add(result,side(2),crushed*chance["last"],data,age)
    if "macerate_purified" in steps and fine: _add(result,side(1),crushed*chance["last"],data,age)
    if "centrifuge" in steps and extra: _add(result,side(1),crushed/18,data,age)  # One tiny dust from two pure dusts.
    if "sift" in steps:
        if not facts.get("gem"): raise ValueError(f"{ore} has no gems to sift")
        table=data["processing"]["steps"]["sift"]["good" if facts.get("sifts_well") else "other"]
        result[ore]+=crushed*(table["exquisite"]*4+table["flawless"]*2+table["gem"]+table["flawed"]/2+table["chipped"]/4+table["dust"])
    else: _add(result,ore,crushed,data,age)
    return dict(result)


def split(ore,data=None):
    """{element: amount} from one dust by its formula, and whether the source file names a machine for it."""
    facts=(data or load())["ores"][ore]
    parts=facts.get("made_of",{})
    return {name:count/sum(parts.values()) for name,count in parts.items()},facts.get("split_by")


def fortune(level): return load()["drops"]["fortune_average"][max(0,min(3,level))]


def raw_per_block(dimension,level=0): return load()["dimensions"][dimension].get("rich",1)*fortune(level)


def output(found,age="lv",dimension="overworld",level=0,routes=None):
    """{thing: amount} from {ore: blocks} after processing. routes: {ore: route} for the ones with byproducts."""
    result=Counter()
    for ore,count in found.items():
        for what,amount in yields(ore,age,(routes or {}).get(ore)).items(): result[what]+=amount*count*raw_per_block(dimension,level)
    return dict(result)


def gives(ore,want,age):
    """How much of the wanted thing one raw ore is good for. The ore itself counts when it is asked for by name.

    From MV on, what does not smelt counts by its formula (titanium from ilmenite). That is the most a chemical line can give."""
    main=yields(ore,age)
    if ore==want: return max(1,main.get(want,0))
    if main.get(want) or not reached(age,"mv") or load()["ores"][ore].get("smelts_to"): return main.get(want,0)
    return main.get(ore,0)*split(ore)[0].get(want,0)


def sources(want,age="lv",dimensions=None,surface=None):
    """Veins that hold it: most for each grid point first. each: amount in one vein, points: grid points to look at for one such vein."""
    data=load(); result=[]
    for place in dimensions or [name for name,facts in data["dimensions"].items() if isinstance(facts,dict) and "age" in facts and reached(age,facts["age"])]:
        for name,chance in odds(place,surface).items():
            each=sum(count*gives(ore,want,age)*raw_per_block(place) for ore,count in expected(name).items())
            if each: result.append({"vein":name,"name":vein(name)["name"],"dimension":place,"each":round(each),"chance":round(chance,4),"points":round(1/chance,1),"level":max(data["ores"][ore]["level"] for ore in ores_of(name) if gives(ore,want,age))})
    return sorted(result,key=lambda one:-one["each"]*one["chance"])


# Worker or miner

def tool(name):
    for one in load()["tools"]["speeds"]:
        if one["id"]==name: return one
    raise KeyError(f"no tool called {name}")


def best_tool(age,owned=None):
    """The fastest tool of the age, or of the ones that are owned."""
    return max((one for one in load()["tools"]["speeds"] if (one["id"] in owned if owned is not None else reached(age,one["age"]))),key=lambda one:one["side"]**2/swing(one["id"]))["id"]


def swing(name,dimension="overworld"):
    """Seconds for one break with the moving in between."""
    one,timing=tool(name),load()["timing"]
    speed=one["speed"]*3*2/15 if one["side"]==3 else one["speed"]  # Head and both plates of the same metal.
    rock={"nether":"netherrack","end":"end_stone"}.get(dimension,"stone")
    return max(1,math.ceil(timing["hardness"][rock]*30/speed))/20+timing["step"]*one["side"]


def blocks_before_repair(name,rod=1.3):
    one=tool(name)
    return int(one["durability"]*rod*(9 if one["side"]==3 else 1))


def can_mine(name,ore,small=False,fresh=False): return tool(name)["level"]-fresh>=max(0,load()["ores"][ore]["level"]-small)


def dig(name,with_tool="steel_hammer",dimension="overworld"):
    """What one worker clears around the centre: all nine layers, as far out as a ring is still worth its swings.

    Digging blind costs the same everywhere, so the thin edge is left. share says what part of the vein that is."""
    side=tool(with_tool)["side"]; cost=swing(with_tool,dimension); whole=sum(expected(name).values())
    before=(0,0); kept=None; middle=None
    for radius in (4,7,10,13,16,19,22,25,28,31):
        found=expected(name,radius); blocks=(2*radius+1)**2*9
        gain=(sum(found.values())-before[0])/(blocks-before[1])
        middle=middle or gain
        if gain<middle*load()["timing"]["worth"]: break
        before=(sum(found.values()),blocks); kept=(radius,found,blocks)
    radius,found,blocks=kept
    seconds=blocks/side**2*cost
    return {"radius":radius,"ores":found,"total":sum(found.values()),"share":sum(found.values())/whole,"blocks":blocks,"seconds":seconds,"per_hour":sum(found.values())*3600/seconds,"repairs":blocks/blocks_before_repair(with_tool)}


def miner(kind,name,top=64,dimension="overworld",clock=0):
    """What a miner over the centre of a vein gets. clock: overclocks of the drilling plant."""
    data=load(); one=next((m for m in data["miners"] if m["id"]==kind),None)
    if one is None: raise KeyError(f"no miner called {kind}")
    radius=one.get("radius",one.get("chunks",0)*8)
    found=expected(name,min(radius,56)); total=sum(found.values()); low,high=heights(name,dimension)
    bottom=max(1,(low+max(high,low+9)-6)//2-1); pipes=max(0,top-bottom)
    rich=data["dimensions"][dimension].get("rich",1)
    seconds=one["seconds"]/2**clock
    if one.get("block"): items,unit=total*one["yield"]*2*rich,"crushed"  # Crushed ore of materials that give one.
    else: items,unit=total*one["yield"]*rich,"raw"
    if one.get("block"): items=sum(count*one["yield"]*2*rich*data["ores"][ore]["crushed"] for ore,count in found.items())
    time=(total+pipes)*seconds
    chunks=one["chunks"]**2 if one.get("chunks") else (math.floor((8+radius)/16)-math.floor((8-radius)/16)+1)**2
    return {"radius":radius,"share":total/sum(expected(name).values()),"ores":found,"total":total,"items":items,"unit":unit,"seconds":time,"blocks_per_hour":3600/seconds,"pipes":pipes,"chunks":chunks,
        "centres":max(1,one.get("chunks",0)//3)**2,"keep_loaded":not one.get("block"),"eut":one["eut"]*4**clock,"fluid":one.get("fluid",0)*total,"too_low":top<=low}


def plant_spot(chunk):
    """Block for a first drilling plant so that its six by six chunks hold this vein centre and the three next to it (east, south, both)."""
    return (chunk[0]+2)*16+4,(chunk[1]+2)*16+4


def worker_or_miner(name,kind,with_tool="steel_hammer",top=64,dimension="overworld",loaded=True,urgent=False):
    """Who should take the vein, with the reason. A miner is slower, but it only costs the time to set it up."""
    machine,hand=miner(kind,name,top,dimension),dig(name,with_tool,dimension)
    setup=load()["timing"]["setup_miner"]+machine["pipes"]*0.2
    raw=machine["items"]/(2 if machine["unit"]=="crushed" else 1)
    saved=raw/raw_per_block(dimension)/hand["per_hour"]*3600
    by_hand="worker"
    if machine["too_low"]: who,why=by_hand,"the miner would stand below the top of the vein"
    elif machine["keep_loaded"] and not loaded: who,why=by_hand,"nobody keeps the chunks loaded, so the miner stands still"
    elif urgent: who,why=by_hand,"the ore is needed now and a worker is faster"
    elif saved<=setup: who,why=by_hand,"setting up takes longer than digging it"
    else: who,why="miner","it digs alone, and setting up takes less time than digging"
    return {"who":who,"why":why,"worker_hours":saved/3600,"setup_hours":setup/3600,"miner_hours":machine["seconds"]/3600,"worker_per_hour":hand["per_hour"],"miner_per_hour":machine["blocks_per_hour"]}


# What the team knows

class Book:
    """Veins that were looked at, how much was dug, and who is there. One JSON file, given by the caller."""
    def __init__(self,path=None,pattern=None):
        self.path=Path(path) if path else None
        kept=json.loads(self.path.read_text(encoding="utf8")) if self.path and self.path.exists() else {}
        self.pattern=pattern or kept.get("pattern") or load()["grid"]["default"]
        self.veins={(one["dimension"],*one["chunk"]):one for one in kept.get("veins",[])}

    def save(self):
        if not self.path: return
        spare=self.path.with_suffix(".tmp")
        spare.write_text(json.dumps({"pattern":self.pattern,"veins":list(self.veins.values())},indent=1),encoding="utf8")
        os.replace(spare,self.path)

    def _at(self,dimension,chunk):
        if not is_vein_chunk(*chunk,self.pattern): raise ValueError(f"chunk {tuple(chunk)} is not on the vein grid")
        return self.veins.setdefault((dimension,*chunk),{"dimension":dimension,"chunk":list(chunk),"vein":None,"dug":{},"state":"new","by":None})

    def found(self,chunk,name,dimension="overworld",y=None):
        """name None means looked and empty."""
        one=self._at(dimension,chunk)
        if name is None: one.update(vein=None,state="empty",by=None)
        else:
            kept=vein(name)["id"]
            if dimension not in vein(kept)["dimensions"]: raise ValueError(f"{name} does not grow in {dimension}")
            if one["vein"]!=kept: one.update(vein=kept,dug={},state="open")
        if y is not None: one["y"]=y
        self.save(); return one

    def dug(self,chunk,counts,dimension="overworld"):
        one=self._at(dimension,chunk)
        for ore,count in counts.items(): one["dug"][ore]=one["dug"].get(ore,0)+count
        self.save()

    def exhausted(self,chunk,dimension="overworld"): self._at(dimension,chunk).update(state="exhausted",by=None); self.save()

    def claim(self,chunk,worker,dimension="overworld"):
        one=self._at(dimension,chunk)
        if one["by"] not in (None,worker): return False
        one["by"]=worker; self.save(); return True

    def release(self,worker):
        for one in self.veins.values():
            if one["by"]==worker: one["by"]=None
        self.save()

    def known(self,dimension="overworld"): return [tuple(one["chunk"]) for one in self.veins.values() if one["dimension"]==dimension and (one["state"]!="new" or one["by"])]

    def left(self,one,with_tool="steel_hammer"):
        """{ore: blocks} a worker can still expect there. Kinds that need a better tool do not count."""
        if one["state"]!="open": return {}
        found=dig(one["vein"],with_tool,one["dimension"])["ores"]
        return {ore:max(0,count-one["dug"].get(ore,0)) for ore,count in found.items() if can_mine(with_tool,ore)}


def _plan(one,need,book,position,with_tool,age,bag,level):
    """One trip to one vein: what it brings of the list and how long it takes."""
    left=book.left(one,with_tool); total=sum(left.values())
    if total<1: return None
    timing=load()["timing"]; x,z=centre(one["chunk"]); far=math.dist(position,(x,z))
    each=raw_per_block(one["dimension"],level)
    part=min(1,bag/(total*each))
    brings=Counter()
    for ore,count in left.items():
        for want in need: brings[want]+=count*part*each*gives(ore,want,age)
    useful=sum(min(1,brings[want]/amount) for want,amount in need.items() if amount>0)
    if not useful: return None
    whole=dig(one["vein"],with_tool,one["dimension"])
    # No longer than the list needs. A vein that covers all of it early lets the worker go home.
    enough=min(1,max((need[want]/brings[want] for want in need if brings[want]),default=1))
    seconds=2*far*timing["detour"]/timing["walk"]+whole["seconds"]*min(1,total/whole["total"])*part*enough
    return {"vein":one["vein"],"name":vein(one["vein"])["name"],"chunk":tuple(one["chunk"]),"dimension":one["dimension"],"at":(x,z),"distance":round(far),"ores":{ore:round(count*part*enough) for ore,count in left.items()},"brings":{want:round(count*enough) for want,count in brings.items() if count},"seconds":round(seconds),"score":useful/seconds}


def best(need,book,position,with_tool="steel_hammer",age="lv",dimension="overworld",bag=None,level=0,skip=()):
    """The known vein that covers most of {metal: amount} for each second. It goes by ores that are left, never by how often a vein was seen."""
    bag=bag or load()["timing"]["bag"]
    plans=[_plan(one,need,book,position,with_tool,age,bag,level) for one in book.veins.values() if one["dimension"]==dimension and one["state"]=="open" and tuple(one["chunk"]) not in skip]
    return max((one for one in plans if one),key=lambda one:one["score"],default=None)


def trips(need,book,workers,with_tool="steel_hammer",age="lv",dimension="overworld",bag=None,level=0,pattern=None):
    """{worker: job}. workers: {name: (x, z)}. Never two at one vein. Who is not needed looks at new grid points, and no two at the same.

    What a job brings comes off the list before the next worker is sent."""
    left={want:amount for want,amount in need.items() if amount>0}
    held={tuple(one["chunk"]):one["by"] for one in book.veins.values() if one["dimension"]==dimension and one["by"]}
    free,used,jobs=dict(workers),set(),{}
    while free and left:
        options=[(name,best(left,book,place,with_tool,age,dimension,bag,level,used|{chunk for chunk,by in held.items() if by!=name})) for name,place in free.items()]
        options=[(name,job) for name,job in options if job]
        if not options: break
        name,job=max(options,key=lambda one:one[1]["score"])
        jobs[name]={"do":"dig",**job}; used.add(job["chunk"]); del free[name]
        left={want:amount-job["brings"].get(want,0) for want,amount in left.items() if amount-job["brings"].get(want,0)>0}
    looked=set(book.known(dimension))|used|set(held)
    for name,place in free.items():
        chunk=next_centres(*place,1,looked,book.pattern)[0]; looked.add(chunk)
        jobs[name]={"do":"prospect","chunk":chunk,"at":centre(chunk),"dimension":dimension,"seconds":round(math.dist(place,centre(chunk))*load()["timing"]["detour"]/load()["timing"]["walk"]),"look_for":[one["vein"] for want in left for one in sources(want,age,[dimension])[:2]]}
    return {"jobs":jobs,"missing":{want:round(amount) for want,amount in left.items()}}


# Looking without digging

def identify(seen,dimension="overworld",surface=None,top=5):
    """[(vein id, chance)] from the names of ores seen near a centre. Ores that are small ores everywhere in the dimension say little."""
    data=load(); common={one["ore"] for one in data["small_ores"] if dimension in one["dimensions"]}
    scores={}
    for name,chance in odds(dimension,surface).items():
        inside=ores_of(name)
        for ore in set(seen): chance*=.6 if ore in inside else .3 if ore in common else .01
        scores[name]=chance
    whole=sum(scores.values())
    return sorted(((name,chance/whole) for name,chance in scores.items()),key=lambda one:-one[1])[:top] if whole else []


def prospect(chunk,age="stone",owned=(),want=(),dimension="overworld",surface=None):
    """Steps for one grid point, cheapest first. Stop as soon as one names the vein. want: ore names, they set the depth of the shaft."""
    data=load(); place=data["dimensions"][dimension]; surface=place["surface"] if surface is None else surface
    grown=odds(dimension,surface); wanted=[name for name in grown if not want or ores_of(name)&set(want)]
    steps=[{"id":one["id"],"what":one["what"]} for one in data["prospecting"] if reached(age,one["age"]) and (one["id"] in ("seen","shaft") or one["id"] in owned)]
    order=sorted(wanted,key=lambda name:-grown[name])
    for step in steps:
        if step["id"]=="finder": step["test"]=list(dict.fromkeys(vein(name)["primary"] for name in order))
        if step["id"]=="shaft":
            step["down_to"]=max(1,min((heights(name,dimension)[0] for name in wanted),default=5)+3)  # Three layers above the lowest bottom still hit a vein of nine.
            step["ladders"]=math.ceil(max(0,surface-step["down_to"])/2)
            if dimension=="nether": step["what"]="Tunnel in from the side at y 12 or at the height of the vein. Never dig down here"
    return {"chunk":tuple(chunk),"at":centre(chunk),"steps":steps}


def descend(start,end,dimension="overworld"):
    """What to carry and how to go down."""
    depth=max(0,start-end)
    if dimension=="nether": return {"way":"side tunnel","ladders":0,"torches":0,"rules":[rule for rule in load()["safety"] if "Nether" in rule]}
    return {"way":"1x2 shaft with ladder","blocks":2*depth,"ladders":math.ceil(depth/2),"torches":math.ceil(depth/8),"rules":load()["safety"][:5]}


def field(chunk_x,chunk_z):
    """The underground fluid field of a chunk and its corner, where four fields meet."""
    return (chunk_x>>3,chunk_z>>3),((chunk_x>>3)*128,(chunk_z>>3)*128)


def main(words):
    if len(words)>2 and words[0]=="centres":
        for chunk in next_centres(int(words[1]),int(words[2]),int(words[3]) if len(words)>3 else 8): print("chunk",*chunk,"dig at",*centre(chunk))
    elif len(words)>1 and words[0]=="vein":
        name=" ".join(words[1:]); one=vein(name); hand=dig(name)
        print(json.dumps({**one,"expected":{ore:round(count) for ore,count in expected(name).items()},"worker":{key:round(value,2) if isinstance(value,float) else value for key,value in hand.items() if key!="ores"},"miners":{kind:round(miner(kind,name)["share"],2) for kind in ("lv","mv","hv")}},indent=1))
    elif len(words)>1 and words[0]=="metal":
        for one in sources(words[1],"lv" if len(words)<3 else load()["dimensions"][words[2]]["age"],words[2:3] or None): print(json.dumps(one))
    elif words and words[0]=="odds":
        for name,chance in sorted(odds(*words[1:2]).items(),key=lambda one:-one[1]): print(f"{chance:6.1%} {vein(name)['name']}")
    else: print(__doc__)


if __name__=="__main__": main(sys.argv[1:])
