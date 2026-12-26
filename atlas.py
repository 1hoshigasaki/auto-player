"""What the bot knows about its base, as a small database. A model reads a short brief, never the whole base.

Everything has a position, an area and a purpose. The brief lists the areas in one line each and only opens those that
the job at hand touches, so its length does not depend on how large the base is. Look things up by hand with
  python atlas.py brief | find gtceu:lv_bender | near -100 15 | area "machine row" | log | gauges
"""
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
import sys
import time

FILE=Path(__file__).parent/"runtime"/"atlas.db"
SCHEMA="""
CREATE TABLE IF NOT EXISTS place(world TEXT,x INT,y INT,z INT,block TEXT,area TEXT,purpose TEXT,seen REAL,PRIMARY KEY(world,x,y,z));
CREATE INDEX IF NOT EXISTS by_spot ON place(world,x,z);
CREATE INDEX IF NOT EXISTS by_block ON place(world,block);
CREATE INDEX IF NOT EXISTS by_area ON place(world,area);
CREATE TABLE IF NOT EXISTS stock(world TEXT,item TEXT,count INT,place TEXT,PRIMARY KEY(world,item,place));
CREATE TABLE IF NOT EXISTS lasting(world TEXT,item TEXT,count INT,kind TEXT,used_by TEXT,PRIMARY KEY(world,item));
CREATE TABLE IF NOT EXISTS gauge(world TEXT,name TEXT,value REAL,unit TEXT,source TEXT,t REAL,PRIMARY KEY(world,name));
CREATE TABLE IF NOT EXISTS story(world TEXT,t REAL,area TEXT,text TEXT);
"""
LINES=8  # Most areas, parts and events in one brief.


class Atlas:
    def __init__(self,world,path=FILE):
        self.world=world
        if path!=":memory:": Path(path).parent.mkdir(exist_ok=True)
        self.path=path
        self.kept=sqlite3.connect(path) if path==":memory:" else None
        with self.open() as db: db.executescript(SCHEMA)

    @contextmanager
    def open(self):
        """The file is only open while it is used, so other programs can read or copy it."""
        db=self.kept or sqlite3.connect(self.path,timeout=5)
        try:
            with db: yield db
        finally:
            if not self.kept: db.close()

    def rows(self,sql,*values):
        with self.open() as db: return db.execute(sql,(self.world,*values)).fetchall()

    def gauge(self,name,value,unit="",source="measured"):
        """A reading such as power or free storage. An estimate says so, because it should count for less."""
        with self.open() as db: db.execute("INSERT OR REPLACE INTO gauge VALUES(?,?,?,?,?,?)",(self.world,name,value,unit,source,time.time()))

    def gauges(self):
        return {n:dict(value=v,unit=u,source=s,age_min=round((time.time()-t)/60)) for n,v,u,s,t in
                self.rows("SELECT name,value,unit,source,t FROM gauge WHERE world=? ORDER BY name")}

    def tell(self,area,text):
        with self.open() as db: db.execute("INSERT INTO story VALUES(?,?,?,?)",(self.world,time.time(),area,text))

    def update(self,places,stock,lasting):
        """Replace the picture. Places are (position, block, area, purpose), stock is {place: {item: count}}."""
        now=time.time()
        seen={(x,y,z):t for x,y,z,t in self.rows("SELECT x,y,z,seen FROM place WHERE world=?")}
        with self.open() as db:
            for table in ("place","stock","lasting"): db.execute(f"DELETE FROM {table} WHERE world=?",(self.world,))
            db.executemany("INSERT OR REPLACE INTO place VALUES(?,?,?,?,?,?,?,?)",
                [(self.world,*map(int,pos),block,area,purpose,seen.get(tuple(pos),now)) for pos,block,area,purpose in places])
            db.executemany("INSERT INTO stock VALUES(?,?,?,?)",[(self.world,i,n,where) for where,items in stock.items() for i,n in items.items() if n>0])
            db.executemany("INSERT INTO lasting VALUES(?,?,?,?,?)",[(self.world,i,n,kind,used) for i,(n,kind,used) in lasting.items()])

    def verify(self,nearby,here,reach=4):
        """Compare with the blocks around the player. Returns what is gone or different."""
        around={tuple(r["pos"]):r["block"] for r in nearby}
        x,y,z=here
        wrong=[]
        for px,py,pz,block in self.rows("SELECT x,y,z,block FROM place WHERE world=? AND x BETWEEN ? AND ? AND z BETWEEN ? AND ?",x-reach,x+reach,z-reach,z+reach):
            if abs(px-x)+abs(py-y-1)+abs(pz-z)>reach: continue
            if around.get((px,py,pz))==block:
                with self.open() as db: db.execute("UPDATE place SET seen=? WHERE world=? AND x=? AND y=? AND z=?",(time.time(),self.world,px,py,pz))
            elif (px,py,pz) in around: wrong.append(((px,py,pz),block,around[px,py,pz]))
        return wrong

    # Questions

    def find(self,block): return self.rows("SELECT x,y,z,area,purpose FROM place WHERE world=? AND block=? ORDER BY area",block)
    def near(self,x,z,reach=24):
        return self.rows("SELECT x,y,z,block,area FROM place WHERE world=? AND x BETWEEN ? AND ? AND z BETWEEN ? AND ? ORDER BY abs(x-?)+abs(z-?) LIMIT 40",
                         x-reach,x+reach,z-reach,z+reach,x,z)
    def inside(self,area): return self.rows("SELECT x,y,z,block,purpose FROM place WHERE world=? AND area=? ORDER BY block",area)
    def story(self,area=None,count=LINES):
        rows=self.rows("SELECT t,area,text FROM story WHERE world=? AND (? IS NULL OR area=?) ORDER BY t DESC LIMIT ?",area,area,count)
        return [dict(ago_h=round((time.time()-t)/3600,1),area=a,text=s) for t,a,s in rows]

    def brief(self,topic=""):
        """Overview for a decision. Areas that share a word with the topic, or hold something it names, are opened."""
        words={w for w in topic.lower().replace(":"," ").replace("_"," ").split() if len(w)>3}
        areas={}
        for area,n,x0,x1,z0,z1 in self.rows("SELECT area,count(*),min(x),max(x),min(z),max(z) FROM place WHERE world=? GROUP BY area ORDER BY count(*) DESC"):
            areas[area]=dict(blocks=n,x=[x0,x1],z=[z0,z1])
        blocks=defaultdict(Counter)
        for area,block,n in self.rows("SELECT area,block,count(*) FROM place WHERE world=? GROUP BY area,block"): blocks[area][block]=n
        opened={a:dict(blocks[a].most_common(LINES)) for a in areas
                if words&set(a.lower().split()) or any(w in b for w in words for b in blocks[a])}
        return dict(areas=dict(list(areas.items())[:LINES]),more_areas=max(0,len(areas)-LINES),opened=dict(list(opened.items())[:3]),
            stock=dict(self.rows("SELECT item,sum(count) c FROM stock WHERE world=? GROUP BY item ORDER BY c DESC LIMIT 16")),
            already_owned_molds_and_catalysts={i:n for i,n in self.rows("SELECT item,count FROM lasting WHERE world=? LIMIT 40")},
            readings=self.gauges(),lately=self.story(count=4))


def kind(item):
    return next((k for k in ("mold","lens","press") if item.endswith("_"+k)),"catalyst")


def picture(route):
    """Places, stock and lasting parts from the saved progress of a run."""
    d,places=route.data,[]
    add=lambda pos,block,area,why="": pos and places.append((pos,block,area,why))
    for k,s in d.get("stations",{}).items(): add(s.get("pos"),s["block"],"steam base",f"runs {k} recipes")
    for i,s in enumerate(d.get("extra_furnaces",[])): add(s["pos"],s["block"],"steam base","makes steel")
    for name in ("smeltery","smeltery2"):
        for pos in (d.get(name) or {}).get("positions",[])[:(d.get(name) or {}).get("built",0)]: add(pos,"minecraft:furnace","workshop" if route.depot.settled() else "steam base","smelts")
    for pos in route.depot.boxes(): add(pos,d["depot"]["drawer"],"storage","holds "+", ".join(i.split(":")[1] for i in d["depot"].get("holds",{}).get(route.depot.name(pos),[])))
    for pos in route.chests(): add(pos,"gtceu:bronze_crate" if route.depot.done() else "minecraft:chest","storage","holds spare material")
    plant=d.get("plant",{})
    machines={r["block"]:k for k,r in plant.get("machines",{}).items()}
    for full,pos in plant.get("placed",{}).items():
        name=full.removeprefix("upper ")  # The second turbine and its boilers have the names of the first.
        cable="gtceu:tin_double_cable" if full in plant.get("wide",[]) or full=="upper cable" else "gtceu:tin_single_cable"
        block=machines.get(name) and name or {"turbine":"gtceu:lv_steam_turbine","acceptor":"ae2:energy_acceptor","controller":"ae2:controller","drive":"ae2:drive"}.get(name)
        block=block or ("gtceu:hp_steam_solid_boiler" if name.startswith("boiler") else cable if name.startswith(("cable","riser")) else "gtceu:bronze_crate" if " crate " in name else
                        "minecraft:torch" if name.startswith("torch") else name)
        area="ME network" if block.startswith("ae2:") else "power house" if "boiler" in name or name=="turbine" else "machine row"
        add(pos,block,area,f"runs {machines[name]} recipes" if name in machines else "")
    if route.oven.ready(): add(route.oven.data["pos"],"gtceu:coke_oven","coke oven","makes coke and creosote")
    for block,pos,area in route.works.blocks(): add(pos,block,area)
    if d.get("grove"): add(d["grove"],"gtceu:rubber_sapling","rubber tree farm","gives resin and logs")
    stock={"chests":d.get("stored",{}),"bag":dict(route.factory.stock())}
    owned,graph=route.owned(),route.factory.graph
    lasting={i:(owned[i],kind(i),", ".join(sorted(graph.reusable[i]))) for i in graph.reusable
             if owned[i] and (kind(i)!="catalyst" or "minecraft:" not in i and len(graph.by_item.get(i,()))<400 and i in route.wanted)}
    for row in route.liquids.held():
        if row["fluid"] in graph.catalysts: lasting[row["fluid"]]=(row["amount"],"liquid catalyst in a cell","")
    return places,stock,lasting


def readings(route):
    """Power is worked out by hand until a power substation can be read. AE2 always tells its own numbers."""
    plant,atlas=route.plant,route.atlas
    station=route.data.get("substation")
    if station and route.driver.port:
        view=route.driver.port("inspect",station["pos"],"up")
        for name,key in (("power stored","getStored"),("power capacity","getCapacity"),("power in","getInputPerSec"),("power out","getOutputPerSec")):
            if key in view: atlas.gauge(name,float("".join(c for c in str(view[key]) if c.isdigit()) or 0),"EU" if "Per" not in key else "EU/s")
    elif plant.powered():
        import lines, works
        atlas.gauge("machine row power",lines.SUPPLY*(2 if plant.data.get("second") else 1),"EU/t","estimate")
        if route.works.done("turbines"): atlas.gauge("blast furnace line power",works.POWER,"EU/t","estimate")
        atlas.gauge("machine row work ahead",round(route.electric/2),"EU","estimate")
        atlas.gauge("waited for steam",round(plant.waited/60),"min this run")
        for i,(steam,fuel,water) in enumerate(plant.readings.values(),1):
            atlas.gauge(f"boiler {i} steam",steam,"mB")
            atlas.gauge(f"boiler {i} coal",fuel,"pieces")
            atlas.gauge(f"boiler {i} water",water,"mB")
    for key,(value,unit) in (route.data.get("me") or {}).items(): atlas.gauge("ME "+key,value,unit)


def main(args):
    db=sqlite3.connect(FILE)
    db.executescript(SCHEMA)
    found=db.execute("SELECT world FROM place ORDER BY seen DESC LIMIT 1").fetchone()
    db.close()
    if not found: sys.exit("The database is still empty")
    atlas=Atlas(found[0])
    ask,rest=(args or ["brief"])[0],args[1:]
    result=dict(brief=lambda: atlas.brief(" ".join(rest)),find=lambda: atlas.find(*rest),near=lambda: atlas.near(*map(int,rest)),
                area=lambda: atlas.inside(*rest),log=lambda: atlas.story(count=40),gauges=atlas.gauges).get(ask)
    if not result: sys.exit(__doc__)
    print(json.dumps(result(),indent=1))


if __name__=="__main__": main(sys.argv[1:])
