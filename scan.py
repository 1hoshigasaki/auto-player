"""Reads the chunks of the base from the save files and turns them into something the map page can draw.

    python scan.py "Auto Player Test" minecraft:overworld -7 0        what a chunk contains and which blocks have no real texture

Only the chunks that the office lists as base are ever read. What a block looks like comes from the models and textures inside the game's own jars,
so a new mod needs no change here. Optional settings are in runtime/map.json: {"worlds":{name:folder},"assets":[jar, folder of jars or resource folder]}.

Two save formats, told apart by looking at the chunk:
  modern   Minecraft 1.18 and later (sections with block_states).
  legacy   1.7.10 to 1.12 (Level.Sections with number ids, names from the FML table in level.dat), for GregTech New Horizons.
NEVER TRIED on a real GTNH world, only on made-up chunks: the whole legacy reader, the Blocks16/Data16 arrays of NotEnoughIds and EndlessIDs (both byte
orders are accepted, the one whose ids are in the table wins), mID/mFacing/mConnections of GregTech tile entities, the 1.7.10 texture folders
(textures/blocks) and the DIM<n> folders. Blocks have no model files there, so machines will be plain coloured cubes, one colour per mID, until
somebody adds a table from mID to name and texture. JustEnoughIDs (some 1.12 packs) stores blocks in yet another way and is not read.
"""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import colorsys
import gzip
import hashlib
import json
import math
import os
import re
import struct
import sys
import threading
import time
import zipfile
import zlib

HERE=Path(__file__).parent
DOWN,UP,NORTH,SOUTH,WEST,EAST=range(6)
SIDES=("down","up","north","south","west","east")
STEP=((0,-1,0),(0,1,0),(0,0,-1),(0,0,1),(-1,0,0),(1,0,0))
BELOW=4     # Layers shown under the floor.
TALL=96     # Layers shown above it at most.
ROOF=6      # Layers above the highest machine when the base lies under ground or under a nether roof.
AIR={"minecraft:air","minecraft:cave_air","minecraft:void_air","minecraft:structure_void","minecraft:light","minecraft:barrier","air"}


class Busy(ValueError): """The chunk is being written right now."""


# Save files

def nbt(b):
    """The nameless root compound of a tag file."""
    p=0
    def number(f,size):
        nonlocal p
        v=struct.unpack_from(">"+f,b,p)[0]; p+=size; return v
    def text():
        nonlocal p
        n=number("H",2); v=b[p:p+n].decode("utf8","replace"); p+=n; return v
    def value(kind):
        nonlocal p
        if kind==1: return number("b",1)
        if kind==2: return number("h",2)
        if kind==3: return number("i",4)
        if kind==4: return number("q",8)
        if kind==5: return number("f",4)
        if kind==6: return number("d",8)
        if kind==7: n=number("i",4); v=b[p:p+n]; p+=n; return v
        if kind==8: return text()
        if kind==9: k=number("b",1); return [value(k) for _ in range(number("i",4))]
        if kind==10:
            d={}
            while k:=number("b",1): name=text(); d[name]=value(k)
            return d
        if kind in(11,12):
            n=number("i",4); size=4 if kind==11 else 8
            v=struct.unpack_from(f">{n}{'i' if kind==11 else 'q'}",b,p); p+=n*size; return v
        raise ValueError("Not a tag file")
    if number("b",1)!=10: raise ValueError("Not a tag file")
    text()
    return value(10)


def stamp(folder,cx,cz):
    """When the game last saved the chunk, 0 if never. Costs four bytes of reading."""
    try:
        with open(folder/f"r.{cx>>5}.{cz>>5}.mca","rb") as f:
            f.seek(4096+4*((cx&31)+32*(cz&31)))
            return int.from_bytes(f.read(4),"big")
    except FileNotFoundError: return 0


def raw_chunk(folder,cx,cz):
    """The tags of a chunk or None. The server may be writing: whatever does not add up is Busy, and the caller tries again."""
    try: f=open(folder/f"r.{cx>>5}.{cz>>5}.mca","rb")
    except FileNotFoundError: return None
    with f:
        at=4*((cx&31)+32*(cz&31))
        f.seek(at); where=f.read(4)
        if len(where)<4 or not any(where[:3]): return None
        f.seek(int.from_bytes(where[:3],"big")*4096)
        head=f.read(5); size=int.from_bytes(head[:4],"big") if len(head)==5 else 0
        if not 1<size<=where[3]*4096 and not (size>=1 and head[4]&128): raise Busy("Bad length")
        body=f.read(size-1)
    try:
        if head[4]&128: body=(folder/f"c.{cx}.{cz}.mcc").read_bytes()
        way=head[4]&127
        if way not in(1,2,3): raise Busy("Unknown compression")
        return nbt(gzip.decompress(body) if way==1 else zlib.decompress(body) if way==2 else body)
    except (OSError,EOFError,ValueError,zlib.error,struct.error,RecursionError,MemoryError) as e: raise Busy(str(e))


class Chunk:
    """One shape for both formats: section(y) gives a list of (name, properties) and 4096 indexes into it, entities are tag compounds by place."""
    def __init__(self,sections,entities,surface): self.sections,self.entities,self.surface,self.done=sections,entities,surface,{}
    def section(self,y):
        if y not in self.done:
            read=self.sections.get(y)
            self.done[y]=read() if read else None
        return self.done[y]


def modern(tag,names=None):
    def unpack(states):
        def read():
            palette=[(p["Name"],p.get("Properties") or {}) for p in states["palette"]]
            data=states.get("data")
            if not data or len(palette)==1: return palette,bytes(4096)
            bits=max(4,(len(palette)-1).bit_length()); per=64//bits; mask=(1<<bits)-1; shifts=range(0,per*bits,bits)
            return palette,[n>>s&mask for n in data for s in shifts][:4096]
        return read
    sections={s["Y"]:unpack(s["block_states"]) for s in tag["sections"] if s.get("block_states")}
    heights=tag.get("Heightmaps") or {}
    packed=heights.get("MOTION_BLOCKING_NO_LEAVES") or heights.get("WORLD_SURFACE") or ()
    surface=[]
    if packed:
        per=math.ceil(256/len(packed)); bits=64//per; low=tag.get("yPos",min(sections,default=0))*16
        surface=[(n>>bits*i&(1<<bits)-1)+low-1 for n in packed for i in range(per)][:256]
    return Chunk(sections,{(e["x"],e["y"],e["z"]):e for e in tag.get("block_entities") or () if "x" in e},surface)


def legacy(tag,names):
    level=tag["Level"]
    def nibbles(b): return [n for v in b for n in(v&15,v>>4)]
    def shorts(b):
        """Sixteen bits per block. Which byte comes first depends on the mod, so take the order that gives known ids."""
        both=[struct.unpack(f"{o}{len(b)//2}H",b) for o in "><"]
        return max(both,key=lambda ids: sum(i in names for i in ids))
    def unpack(s):
        def read():
            if len(s.get("Blocks16") or b"")==8192: ids=shorts(s["Blocks16"])
            else:
                ids=s.get("Blocks") or bytes(4096)
                if s.get("Add"): ids=[i|a<<8 for i,a in zip(ids,nibbles(s["Add"]))]
            if len(s.get("Data16") or b"")==8192:
                both=[struct.unpack(f"{o}4096H",s["Data16"]) for o in "><"]
                meta=min(both,key=max)  # Most values are small, the wrong order makes them huge.
            else: meta=nibbles(s["Data"]) if s.get("Data") else bytes(4096)
            seen={}
            cells=[seen.setdefault(k,len(seen)) for k in zip(ids,meta)]
            return [(names.get(i,"minecraft:air" if not i else f"unknown:{i}"),{"meta":str(m)} if m else {}) for i,m in seen],cells
        return read
    return Chunk({s["Y"]:unpack(s) for s in level.get("Sections") or ()},{(e["x"],e["y"],e["z"]):e for e in level.get("TileEntities") or () if "x" in e},
        [h-1 for h in level.get("HeightMap") or ()])


def read_format(tag):
    """The reader for this chunk, or None for a format nobody taught us."""
    if "sections" in tag: return modern
    if any("Blocks" in s or "Blocks16" in s for s in (tag.get("Level") or {}).get("Sections") or ()): return legacy


def block_names(level):
    """Number to name, as Forge wrote it for this world. 1.7.10 marks blocks with a first letter 1 and items with 2."""
    fml=level.get("FML") or {}
    names={e["V"]:e["K"][1:] for e in fml.get("ItemData") or () if e["K"][:1]=="\x01"}
    ids=((fml.get("Registries") or {}).get("minecraft:blocks") or {}).get("ids") or ()
    names.update((e["V"],e["K"]) for e in ids)
    return names


# What blocks look like

# Pack facts: colours that the mod keeps in its code instead of its textures (GregTech CEu 7.5). An unknown material gets a steady made-up colour.
MATERIALS=dict(zip(*[iter("""
aluminium 7db9d8 almandine a21717 amethyst cfa0f3 andradite ffce26 annealed_copper f2c079 antimony eaeaff apatite 06cdf1 asbestos e6e6e6 barite e8e2d1 basaltic_mineral_sand 5c5c5c bastnasite caab60
battery_alloy cac0ff bauxite cfb853 bentonite ede8a3 beryllium 73d73d bismuth_bronze ffd26f black_bronze 8b7c70 black_steel 666666 blue_alloy 64b4ff blue_steel 779ac6 blue_topaz dbfeff bornite ffe05a
brass ffe36e bronze ffc370 calcite fffef8 cassiterite 89847e cassiterite_sand 89847e certus_quartz c2d6ff chalcocite 657882 chalcopyrite 96c185 chromite c5c1a8 chromium f3e0ea cinnabar ff335f coal
393e41 cobalt 5050fa cobaltite 1975ff cobalt_brass baa365 copper e77c56 cupronickel ffda8a damascus_steel 6e6e6e diamond c8ffff diatomite fffafa duranium f3e7a9 electrotine 83cbf5 electrum ffff8b
emerald 17ff6c enriched_naquadah 000000 enriched_naquadah_trinium_europium_duranide c6b083 europium 20ffff fullers_earth f3efbb galena f3e8fa garnet_sand cc4c25 garnierite 32c880 glauconite_sand
1da351 goethite 97873a gold fdf55f granitic_mineral_sand d69077 graphene 808080 graphite a8a89e green_sapphire 9ae6b0 grossular ffb777 gypsum fffaec hafnium 99999a hematite ff7161 hssg 9cbabe indium
5c3588 indium_tin_barium_titanium_cuprate 686760 invar e2e8e1 iridium 99fede iron eeeeee ilmenite 2b2a24 kanthal c2d2df kyanite d5ffff lapis 85a9ff lazurite 2836f1 lead 7e6f82 lepidolite ffdae4
magnalium 98b9e9 magnesite fbfbf6 magnetite 9d9d9d malachite 00f1b0 manganese_phosphide e1b454 magnesium_diboride 603c1a mercury_barium_calcium_cuprate 928547 mica ecfeff molybdenite e3ddc3 molybdenum
c1c1ce monazite d0ee98 naquadah 000000 naquadah_alloy 323232 naquadria 000000 neodymium 6c5863 neutronium ffffff nether_quartz f8efe3 nichrome af94b2 nickel ccdff5 niobium_nitride 574457
niobium_titanium d2d9f9 oilsands e3c78a olivine a7e404 opal f9e3ea osmiridium 47adb6 osmium 54afff palladium bd92b5 pentlandite e3cf13 pitchblende ffd647 platinum fff4ba plutonium ba2727 pollucite
eed9e1 polyethylene c8c8c8 polybenzimidazole 464441 polytetrafluoroethylene 6e6e6e potin aaada3 powellite d8cfac pyrite fffee6 pyrochlore 5b4838 pyrolusite c7b5ab pyrope e81958 quartzite f2f5ed
realgar ff3d33 red_alloy c55252 red_steel a09191 redstone ff0000 rhodium_plated_palladium d1d1d1 rock_salt ffeae1 rose_gold ecd5b8 rtm_alloy 30306b ruby d72310 ruridit 88b5b9
ruthenium_trinium_americium_neutronate 897b76 salt fafafa saltpeter e6e6e6 samarium c2c289 samarium_iron_arsenic_oxide 850e85 sapphire 3235e3 scheelite d7e8b3 silicon 707078 silver dcdcff soapstone
5a7261 sodalite 3d54ff soldering_alloy 8c8ca7 spessartine ffa81e sphalerite ffdc88 stainless_steel ededfd steel a7a7a7 sterling_silver faf4dc stibnite 656565 sulfur fdff31 talc ebffe9 tantalite 4e6b94
tetrahedrite a3a09b thorium 25411b tin fafeff tin_alloy c8c8c8 titanium ed8eea topaz e8d73a treated_wood 644218 trinium 81808a tritanium c35769 trona e6e6a5 tungstate e0ffc4 tungsten 3b3a32
tungsten_carbide 635480 tungsten_steel 687ece ultimet 9f9fb1 uraninite ffd52e uranium 1d891d uranium_rhodium_dinaquadide 232020 uranium_triplatinum 457045 uranium_235 46fa46 uvarovite 2ded4c vanadium
696d76 vanadium_gallium 89aeec vanadium_magnetite 505d70 vanadium_steel b59fcc wood c29f6d wrought_iron bcbcbc wulfenite ff9000 yellow_limonite f5e315 yttrium_barium_cuprate 796d72 zeolite f2e3e0 zinc
ebebfa
""".split())]*2))
TIERS=dict(ulv="c80000",lv="dcdcdc",mv="ff6400",hv="ffff1e",ev="808080",iv="f0f0f5",luv="e99797",zpm="7ec3c4",uv="7eb07e",uhv="bf74c0")
PAINT=0xd2dcff  # An unpainted GregTech machine.
GRASS,FOLIAGE,WATER=0x91bd59,0x77ab2f,0x3f76e4
LEAVES=dict(birch=0x80a755,spruce=0x619961,mangrove=0x92c648)
STONES="deepslate tuff granite diorite andesite red_sand sand gravel basalt netherrack endstone marble blackstone red_granite stone".split()
WIDTH=dict(single=2,double=4,quadruple=6,octal=8,hex=12)
PIPE=dict(tiny=4,small=6,normal=8,large=12,huge=14,quadruple=15,nonuple=15)
CABLE=re.compile(r"(.+)_(single|double|quadruple|octal|hex)_(cable|wire)")
PIPES=re.compile(r"(.+?)_(tiny|small|normal|large|huge|quadruple|nonuple)(?:_restrictive)?_(fluid|item)_pipe")
SEE_THROUGH=re.compile(r"glass|leaves|(?<!packed_)(?<!blue_)\bice|slime_block|honey_block|spawner|grate|_frame$|scaffold|lamp_borderless")
WET={"seagrass","tall_seagrass","kelp","kelp_plant","bubble_column"}
OLD=dict(grass=("grass_top","grass_side"),planks=("planks_oak",)*2,log=("log_oak_top","log_oak"),leaves=("leaves_oak",)*2,water=("water_still",)*2,flowing_water=("water_still",)*2,
    lava=("lava_still",)*2,flowing_lava=("lava_still",)*2,furnace=("furnace_top","furnace_side"),crafting_table=("crafting_table_top","crafting_table_side"),stonebrick=("stonebrick",)*2)


def hashed(text):
    """The same soft colour for the same name every time."""
    n=int.from_bytes(hashlib.md5(text.encode()).digest()[:4],"big")
    return int("".join(f"{round(c*255):02x}" for c in colorsys.hls_to_rgb(n%360/360,.5+n//360%5*.04,.38)),16)
def material(name): return int(MATERIALS[name],16) if name in MATERIALS else hashed(name)
def mix(a,b,part): return sum(round((a>>s&255)*(1-part)+(b>>s&255)*part)<<s for s in(16,8,0))


class Assets:
    """Every model and texture of the given jars and folders. Later ones win, as in the game."""
    def __init__(self,sources,cache=None):
        self.sources=[Path(s) for s in sources]; self.lock=threading.RLock(); self.index=None
        self.cache=Path(cache)/hashlib.md5("|".join(f"{s}{s.stat().st_mtime if s.exists() else 0}" for s in self.sources).encode()).hexdigest()[:10] if cache else None

    def find(self):
        with self.lock:
            if self.index is None:
                index={}
                for n,s in enumerate(self.sources):
                    try:
                        if s.is_dir(): names={p.relative_to(s).as_posix():None for p in s.glob("assets/*/*/**/*.*")}
                        else:
                            with zipfile.ZipFile(s) as z: names={i.filename:(i.header_offset,i.compress_size,i.compress_type,i.CRC) for i in z.infolist()}
                    except (OSError,zipfile.BadZipFile): continue
                    for name,spot in names.items():
                        part=name.split("/",3)
                        if len(part)==4 and part[0]=="assets" and part[2] in("textures","models","blockstates") and name.endswith((".png",".json")): index[part[1],f"{part[2]}/{part[3]}"]=n,name,spot
                self.leaves={}
                for (ns,path),_ in index.items():
                    if path.startswith(("textures/block/","textures/blocks/")): self.leaves.setdefault(ns,{}).setdefault(path.rsplit("/",1)[1][:-4],path[9:-4])
                self.index=index
            return self.index

    def read(self,ns,path):
        """Jars are never kept open: Windows would then refuse to replace a mod while the website runs."""
        for _ in range(2):
            at=self.find().get((ns,path))
            if not at: return None
            n,name,spot=at
            try:
                if not spot: return (self.sources[n]/name).read_bytes()
                offset,size,packed,crc=spot
                with open(self.sources[n],"rb") as f:
                    f.seek(offset); head=f.read(30); f.seek(offset+30+sum(struct.unpack("<HH",head[26:30]))); data=f.read(size)
                data=zlib.decompress(data,-15) if packed==8 else data
                if zlib.crc32(data)==crc: return data
            except (OSError,struct.error,zlib.error): pass
            self.index=None  # The jar was replaced. Look again where things are.
        return None
    def json(self,ns,path):
        try: return json.loads(self.read(ns,path) or b"null")
        except ValueError: return None
    def has(self,texture): ns,_,path=texture.rpartition(":"); return (ns or "minecraft",f"textures/{path}.png") in self.find()

    def texture(self,ns,path):
        """The bytes of a block texture or None. Names come from a web address, so only plain folders and letters pass."""
        path=path[:-4] if path.endswith(".png") else path
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}",ns) or len(path)>200 or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*",path) or ".." in ns+path: return None
        kept=self.cache/ns/f"{path}.png" if self.cache else None
        if kept:
            try: return kept.read_bytes()
            except OSError: pass
        data=self.read(ns,f"textures/{path}.png")
        if not data or data[:8]!=b"\x89PNG\r\n\x1a\n": return None
        if kept:
            try:
                kept.parent.mkdir(parents=True,exist_ok=True)
                part=kept.with_name(f"{kept.name}.{threading.get_ident()}"); part.write_bytes(data); part.replace(kept)
            except OSError: pass
        return data

    # Models

    def model(self,ref,state,textures=None,depth=0):
        """Textures and boxes of a model with everything it inherits. State chooses between the looks of a machine (idle, working, formed)."""
        textures=dict(textures or {}); boxes=None
        while ref and depth<20:
            depth+=1
            m=ref
            if isinstance(ref,str): ns,_,path=ref.rpartition(":"); m=self.json(ns or "minecraft",f"models/{path}.json")
            if not isinstance(m,dict): break
            for k,v in (m.get("textures") or {}).items(): textures.setdefault(k,v)
            if m.get("elements") and boxes is None: boxes=m["elements"]
            if m.get("children"):
                parts=[self.model(c,state,textures,depth) for c in m["children"].values()]
                return textures,(boxes or [])+[dict(b,_tex=t) for t,bs in parts for b in bs]
            if isinstance(m.get("multipart"),list) and boxes is None:  # A machine in layers, such as the ones run by steam.
                parts=[p["apply"] for p in m["multipart"] if holds(p.get("when"),state)] or [p["apply"] for p in m["multipart"][:1]]
                parts=[self.model(p["model"],state,textures,depth) for p in (p[0] if isinstance(p,list) else p for p in parts) if p.get("model")]
                return textures,[dict(b,_tex=t) for t,bs in parts for b in bs]
            if isinstance(m.get("variants"),dict) and boxes is None:
                look=next((v for k,v in m["variants"].items() if fits(k,state)),None) or next(iter(m["variants"].values()),None)
                if isinstance(look,list): look=look[0]
                if look and look.get("model"): ref=look["model"]; continue
            ref=m.get("parent")
        return textures,boxes or []

    def looks(self,name,state):
        """The models of a block with their turns, as its blockstate file says."""
        ns,_,block=name.rpartition(":"); file=self.json(ns,f"blockstates/{block}.json")
        if not file: return []
        if file.get("variants"): found=[next((v for k,v in file["variants"].items() if fits(k,state)),None)]
        else: found=[p["apply"] for p in file.get("multipart") or () if holds(p.get("when"),state)]
        return [v[0] if isinstance(v,list) else v for v in found if v]


def fits(key,state): return all(state.get(k,v)==v for k,_,v in (p.partition("=") for p in key.split(",") if p))
def holds(when,state):
    if not when: return True
    if "OR" in when: return any(holds(w,state) for w in when["OR"])
    if "AND" in when: return all(holds(w,state) for w in when["AND"])
    return all(state.get(k) in str(v).lower().split("|") for k,v in when.items())


def faces(a,b):
    """For each side of a box: the corner where the texture starts, the way right, the way down, and the usual part of the texture."""
    (x,y,z),(X,Y,Z)=a,b; w,h,d=X-x,Y-y,Z-z
    return {DOWN:((x,y,Z),(w,0,0),(0,0,-d),(x,16-Z,X,16-z)),UP:((x,Y,z),(w,0,0),(0,0,d),(x,z,X,Z)),
        NORTH:((X,Y,z),(-w,0,0),(0,-h,0),(16-X,16-Y,16-x,16-y)),SOUTH:((x,Y,Z),(w,0,0),(0,-h,0),(x,16-Y,X,16-y)),
        WEST:((x,Y,z),(0,0,d),(0,-h,0),(z,16-Y,Z,16-y)),EAST:((X,Y,Z),(0,0,-d),(0,-h,0),(16-Z,16-Y,16-z,16-y))}


def spun(v,axis,degrees):
    if not degrees: return v
    c,s=math.cos(math.radians(degrees)),math.sin(math.radians(degrees)); x,y,z=v
    return (x,y*c-z*s,y*s+z*c) if axis=="x" else (x*c+z*s,y,-x*s+z*c) if axis=="y" else (x*c-y*s,x*s+y*c,z)


def quads(textures,boxes,turn_x=0,turn_y=0):
    """Flat pieces of texture in space: [texture, tint, corner 3, right 3, down 3, texture part 4, side that hides it or -1]. Sixteen to a block."""
    out=[]
    def moved(p,box,point):
        """Turns inside the model first, then the whole block."""
        r=box.get("rotation")
        if r:
            o=r["origin"] if point else (0,0,0)
            p=[q+c for q,c in zip(spun([a-c for a,c in zip(p,o)],r["axis"],r["angle"]),o)]
        c=8 if point else 0
        return [q+c for q in spun(spun([a-c for a in p],"x",-turn_x),"y",-turn_y)]
    for box in boxes:
        names=box.get("_tex") or textures
        for side,face in (box.get("faces") or {}).items():
            texture=face.get("texture","")
            for _ in range(12):
                if not isinstance(texture,str) or not texture.startswith("#"): break
                texture=names.get(texture[1:]) or textures.get(texture[1:])
            if not isinstance(texture,str) or texture.startswith("#") or texture.endswith(("/void","missingno")): continue
            corner,right,down,uv=faces(box["from"],box["to"])[SIDES.index(side)]
            for _ in range(face.get("rotation",0)//90): corner,right,down=[a+b for a,b in zip(corner,right)],down,[-a for a in right]
            corner,right,down=moved(corner,box,True),moved(right,box,False),moved(down,box,False)
            out.append([texture if ":" in texture else "minecraft:"+texture,face.get("tintindex",-1),*(round(v,2)+0 for v in (*corner,*right,*down)),*(round(v,2) for v in face.get("uv") or uv),
                hidden_by(corner,right,down)])
    return out


def hidden_by(corner,right,down):
    """The side whose neighbour covers this piece, if it lies on the surface of the block."""
    middle=[c+(r+d)/2 for c,r,d in zip(corner,right,down)]
    normal=[down[1]*right[2]-down[2]*right[1],down[2]*right[0]-down[0]*right[2],down[0]*right[1]-down[1]*right[0]]
    for n,(axis,edge,sign) in enumerate(((1,0,-1),(1,16,1),(2,0,-1),(2,16,1),(0,0,-1),(0,16,1))):
        if abs(middle[axis]-edge)<.1 and normal[axis]*sign>0 and abs(normal[axis])>=.99*math.hypot(*normal): return n
    return -1


def cube(texture,a=(0,0,0),b=(16,16,16),sides=SIDES,tint=0,uv=None):
    return {"from":a,"to":b,"faces":{s:dict(texture=texture[s] if isinstance(texture,dict) else texture,tintindex=tint,**({"uv":uv} if uv else {})) for s in sides}}


class Looks:
    """From a block name with its state to an entry of the payload. Everything that knows a mod's habits is in here."""
    def __init__(self,assets):
        self.assets=assets; self.guessed=set()
        self.entry=lru_cache(20000)(self.make)

    def make(self,name,state,joined=None,paint=-1,kind=None):
        """State is a sorted tuple of pairs. Joined are the connected sides of a pipe as bits. Kind is GregTech's mID."""
        ns,_,block=name.rpartition(":"); state=dict(state); wet=block in WET or state.get("waterlogged")=="true"
        tints={}; shape=None; pieces=[]; guess=False
        if block in("water","flowing_water","bubble_column","lava","flowing_lava") or "level" in state and not self.assets.looks(name,{}): pieces,tints=self.fluid(name,state); shape="cube"
        elif m:=CABLE.fullmatch(block): shape="cable"; pieces,tints=self.cable(m,joined or 0)
        elif m:=PIPES.fullmatch(block): shape="pipe"; pieces,tints=self.pipe(m,joined or 0)
        elif joined is not None: shape="pipe"; tints={0:hashed(f"{name}#{kind}")}; pieces=quads({},arms(8,joined,"flat:side","flat:end")); guess=True
        else: pieces,tints=self.special(name,state) or (self.plain(name,state),{})
        if not pieces: pieces,tints,guess=self.guess(name,state,kind)
        if wet and shape!="cube":  # A plant in water, or its place would be a hole in the lake.
            around,_=self.fluid("minecraft:water",dict(under=state.get("under"))); pieces,tints=pieces+[[q[0],99,*q[2:]] for q in around],{**tints,99:WATER}
        def coloured(q):
            index=q[1]
            if index<0: return -1
            if index in tints: return tints[index]
            if any(w in block for w in("grass","fern")) or block in("sugar_cane",): return GRASS
            if "leaves" in block or "vine" in block: return next((c for w,c in LEAVES.items() if block.startswith(w)),FOLIAGE)
            if "water" in block: return WATER
            if block=="redstone_wire": return 0xc00000
            if block in("lily_pad","waterlily"): return 0x208030
            if ns=="gtceu" or paint!=-1:
                if index==1: return paint if paint!=-1 else PAINT
                if index==2: return int(TIERS.get(block.split("_")[0],"ffffff"),16)
            return -1
        pieces=[[q[0],coloured(q),*q[2:]] for q in pieces if q[0].startswith("flat:") or self.assets.has(q[0])]
        cover=Counter(); sides={}
        for q in pieces:
            if q[-1]>=0:
                sides.setdefault(SIDES[q[-1]],q[0])
                if abs(sum(q[5:8]))*abs(sum(q[8:11]))>=255: cover[q[-1]]+=1
        whole=len(cover)==6
        clear=bool(SEE_THROUGH.search(block)) or shape=="cube" and "lava" not in block and not guess and "level" in state or "water" in block or block=="bubble_column"
        if not shape:
            high=max((q[3] for q in pieces),default=16)
            shape="cube" if whole else "cross" if pieces and all(q[-1]<0 for q in pieces) and any(abs(q[5])>1 and abs(q[7])>1 for q in pieces) else "flat" if high<=3 else "partial"
        top=sides.get("up"); side={s:sides[s] for s in("north","south","west","east") if s in sides}
        looks=dict(top=top,side=next(iter(side.values()))) if len(set(side.values()))==1 else dict(top=top,**side)
        entry=dict(name=name,shape=shape,textures={k:v for k,v in looks.items() if v and not v.startswith("flat:")},
            quads=[[t if not t.startswith("flat:") else None,*rest] for t,*rest in pieces if rest[-1]!=DOWN])  # Nobody ever looks from below.
        facing=state.get("facing") or state.get("axis")
        if facing: entry["facing"]=facing
        if joined is not None: entry["connections"]=[s for n,s in enumerate(SIDES) if joined>>n&1]
        if kind is not None: entry["mID"]=kind
        if whole and not clear or "leaves" in block: entry["full"]=1  # The page fills the gaps between leaves. A hollow crown would look odd.
        family="water" if wet or "water" in block or block=="bubble_column" else "" if "leaves" in block else block if clear or shape=="cube" and "level" in state else ""
        if family: entry["family"]=family
        if guess: entry["guess"]=1; self.guessed.add(name)
        return entry

    def plain(self,name,state):
        out=[]
        for look in self.assets.looks(name,state):
            if look.get("model"): out+=quads(*self.assets.model(look["model"],state),look.get("x",0),look.get("y",0))
        return out

    def fluid(self,name,state):
        ns,_,block=name.rpartition(":"); level=int(state.get("level",0)) if state.get("level","0").isdigit() else 0
        high=16 if state.get("under") else 14.2 if not level or level>7 else max(2,14.2*(8-level)/8)
        known=next((t for t in(f"{ns}:block/{block}_still",f"{ns}:blocks/{block}_still",f"{ns}:block/fluids/fluid.{block}",f"minecraft:{'block' if ns!='legacy' else 'blocks'}/{block.replace('flowing_','')}_still") if self.assets.has(t)),None)
        if "water" in block or block=="bubble_column": known,tint=next((t for t in("minecraft:block/water_still","minecraft:blocks/water_still") if self.assets.has(t)),"flat:water"),WATER
        else: tint=-1 if known else material(block)
        return quads({},[cube(known or "flat:fluid",b=(16,high,16),uv=(0,0,16,16))]),{0:tint}

    def cable(self,m,joined):
        """Insulation is black in the game. Here it carries some of the colour of the metal, or a person could not tell the lines apart."""
        colour=material(m[1]); wire=m[3]=="wire"; tag="gtceu:block/"
        level=list(WIDTH).index(m[2]); wide=WIDTH[m[2]]+(0 if wire else 2)
        metal=tag+"material_sets/dull/wire_side"
        return quads({},arms(wide,joined,metal if wire else tag+"cable/insulation_5",metal if wire else tag+f"cable/insulation_{level}")),{0:colour if wire else mix(0x505058,colour,.35)}

    def pipe(self,m,joined):
        wood="_wood" if "wood" in m[1] else ""; size=m[2] if self.assets.has(f"gtceu:block/pipe/pipe_{m[2]}_in{wood}") else "normal"
        return quads({},arms(PIPE[m[2]],joined,f"gtceu:block/pipe/pipe_side{wood}",f"gtceu:block/pipe/pipe_{size}_in{wood}")),{0:-1 if wood else material(m[1])}

    def special(self,name,state):
        """Blocks whose look is made by code: ores, metal blocks, frames, surface rocks and chests."""
        ns,_,block=name.rpartition(":"); sets=f"{ns}:block/material_sets/"
        if self.assets.has(sets+"dull/ore"):
            if block.endswith("_ore"):
                stone=next((s for s in STONES if block.startswith(s+"_")),None); what=block[len(stone)+1 if stone else 0:-4]
                base=dict(endstone="minecraft:end_stone",marble=f"{ns}:marble",red_granite=f"{ns}:red_granite").get(stone,f"minecraft:{stone or 'stone'}")
                under=[[q[0],-1,*q[2:]] for q in self.plain(base,{})]
                return under+[[q[0],0,*q[2:]] for q in quads({},[cube(sets+"dull/ore")])],{0:material(what)}
            if block.endswith("_indicator"):
                t,b=self.assets.model(f"{ns}:block/surface_rock",{}); return quads(t,b),{1:material(block[:-10])}
            for end,texture in(("_frame","metallic/frame_gt"),("_block","metallic/raw_ore_block" if block.startswith("raw_") else "metallic/block")):
                what=block[:-len(end)].replace("raw_","",1)
                if block.endswith(end) and what in MATERIALS and not self.assets.looks(name,state): return quads({},[cube(sets+(texture if self.assets.has(sets+texture) else texture.replace("metallic","dull")))]),{0:material(what)}
        if block=="cable_bus": return quads({},arms(5,63,"flat:cable","flat:cable")),{0:0x8f7fb8}  # Applied Energistics keeps the real shape in code. Every side gets an arm.
        if block.endswith("_bed"): return quads({},[cube(f"minecraft:block/{block[:-4]}_wool",b=(16,9,16),tint=-1)]),{}
        if re.search(r"(sign|banner|head|skull)$",block): return quads({},[cube("flat:small",(4,0,4),(12,8,12))]),{0:hashed(name)}
        if block in("chest","trapped_chest","ender_chest") and self.assets.has("minecraft:entity/chest/normal"):
            t="minecraft:entity/chest/"+dict(chest="normal",trapped_chest="trapped",ender_chest="ender")[block]
            part=lambda x,y,w,h: [v/4 for v in(x,y,x+w,y+h)]  # The picture is 64 wide and drawn upside down.
            def box(a,b,front,side,top): return {"from":a,"to":b,"faces":{"south":dict(texture=t,uv=front),**{s:dict(texture=t,uv=side) for s in("north","west","east")},"up":dict(texture=t,uv=top)}}
            turn=dict(south=0,west=90,north=180,east=270).get(state.get("facing"),0)
            return quads({},[box((1,0,1),(15,10,15),part(42,43,14,-10),part(0,43,14,-10),part(14,19,14,14)),box((1,10,1),(15,14,15),part(42,18,14,-4),part(0,18,14,-4),part(28,0,14,14)),
                box((7,7,15),(9,11,16),part(1,1,2,4),part(0,1,1,4),part(1,0,2,1))],0,turn),{}

    def guess(self,name,state,kind=None):
        """No model: a texture with the same or a similar name, or else a steady colour."""
        ns,_,block=name.rpartition(":"); self.assets.find(); block=block.lower()
        flat=lambda: (quads({},[cube("flat:cube")]),{0:hashed(name if kind is None else f"{name}#{kind}")},True)
        if kind is not None: return flat()
        if ns=="minecraft" and block in OLD and self.assets.has("minecraft:blocks/"+OLD[block][0]): top,side=("minecraft:blocks/"+t for t in OLD[block]); return self.sided(top,side)
        leaves=self.assets.leaves.get(ns) or {}
        short=re.sub(r"_(stairs|slab|wall|fence|fence_gate|button|pressure_plate|block|double)$","",block.split(".")[-1])
        for b in dict.fromkeys((block,short,short+"s",short+"_planks",short+"_block")):
            side=next((leaves[b+e] for e in("_side","","_front","_all","_0") if b+e in leaves),None)
            if side: return self.sided(f"{ns}:{leaves.get(b+'_top',side)}",f"{ns}:{side}")
        words=set(re.split(r"[_.]+",block)); best=max(leaves,key=lambda l: (len(words&set(l.split("_")))/len(words|set(l.split("_"))),l),default=None)
        if best and len(words&set(best.split("_")))/len(words|set(best.split("_")))>=.6: return self.sided(f"{ns}:{leaves[best]}",f"{ns}:{leaves[best]}")
        return flat()
    def sided(self,top,side): return quads({},[cube({s:top if s in("up","down") else side for s in SIDES})]),{},False


def arms(wide,joined,side,end):
    """A pipe: a middle piece and an arm to every connected side."""
    a,b=8-wide/2,8+wide/2; out=[cube(side,(a,a,a),(b,b,b),[s for n,s in enumerate(SIDES) if not joined>>n&1])]
    if bin(joined).count("1")==1:  # The far end of a line shows its cross-section.
        n=joined.bit_length()-1^1; out[0]["faces"][SIDES[n]]["texture"]=end
    for n,s in enumerate(SIDES):
        if not joined>>n&1 or a<=0: continue
        lo,hi=[a]*3,[b]*3; axis=1 if n<2 else 2 if n<4 else 0
        if n&1: lo[axis],hi[axis]=b,16
        else: lo[axis],hi[axis]=0,a
        arm=cube(side,lo,hi,[t for m,t in enumerate(SIDES) if m>>1!=n>>1]); arm["faces"][s]=dict(texture=end,tintindex=0); out.append(arm)
    return out


# The base

class Scanner:
    def __init__(self,runtime=HERE/"runtime",assets=None):
        self.runtime=Path(runtime); self.lock=threading.RLock(); self.chunks={}; self.payloads={}; self.names={}; self.folders={}; self.bands={}; self._looks=Looks(assets) if assets else None

    def settings(self):
        try: found=json.loads((self.runtime/"map.json").read_text("utf8"))
        except (OSError,ValueError): return {}
        return found if isinstance(found,dict) else {}

    def world_folder(self,world):
        """Where a world is saved, or None. Without an entry in map.json: the server's folder, else the launcher's single player worlds."""
        listed=(self.settings().get("worlds") or {}).get(world)
        if listed: return Path(listed) if Path(listed).is_absolute() else self.runtime.parent/listed
        if not world or world!=world.strip(" .") or re.search(r'[\\/:*?"<>|\x00-\x1f]',world): return None
        saves=Path(os.environ.get("APPDATA","")).glob("PrismLauncher/instances/*/*minecraft/saves/") if os.environ.get("APPDATA") else ()
        return next((p for p in(self.runtime/"server"/world,*(s/world for s in saves)) if (p/"level.dat").exists()),None)

    def regions(self,world,dim):
        """The folder with region files of a dimension: names since 1.16, numbers before."""
        kept=self.folders.get(world)
        if not kept or time.monotonic()-kept[0]>30: kept=self.folders[world]=time.monotonic(),self.world_folder(world)  # Asked several times for every chunk.
        root=kept[1]
        if not root: return None
        dim=str(dim); known={"minecraft:overworld":"","0":"","minecraft:the_nether":"DIM-1","minecraft:the_end":"DIM1"}
        if dim in known: return root/known[dim]/"region"
        if re.fullmatch(r"-?\d{1,6}",dim): return root/f"DIM{dim}"/"region"
        if re.fullmatch(r"[a-z0-9_.-]+:[a-z0-9_.-]+(/[a-z0-9_.-]+)*",dim) and ".." not in dim: return root.joinpath("dimensions",*dim.replace(":","/").split("/"))/"region"

    def looks(self):
        with self.lock:
            if not self._looks:
                listed=self.settings().get("assets"); home=Path(os.environ.get("APPDATA",""))/"PrismLauncher"
                paths=[Path(p) for p in listed] if listed else [home/"libraries/com/mojang/minecraft/1.20.1/minecraft-1.20.1-client.jar",
                    home/"instances/GregTech Community Pack Modern Bot/minecraft/mods",self.runtime/"server"/"kubejs"]
                self._looks=Looks(Assets([j for p in paths for j in(sorted(p.glob("*.jar")) if p.is_dir() and not (p/"assets").is_dir() else [p])],self.runtime/"textures"))
            return self._looks

    def chunk(self,world,dim,cx,cz):
        """The chunk as last saved, with its time. While the game writes it: a few tries, then the last good one."""
        folder=self.regions(world,dim); key=world,dim,cx,cz; old=self.chunks.get(key)
        if not folder: return 0,None
        for pause in(.03,.1,.3,None):
            when=stamp(folder,cx,cz)
            if old and old[0]==when: return old
            try:
                tag=raw_chunk(folder,cx,cz); how=read_format(tag) if tag else None
                if how is legacy and world not in self.names: self.names[world]=block_names(self.level(world))
                self.chunks[key]=when,how(tag,self.names.get(world)) if how else None
                return self.chunks[key]
            except (OSError,ValueError,KeyError,TypeError,IndexError,struct.error):
                if pause: time.sleep(pause)
        return old or (0,None)

    def level(self,world):
        tag=nbt(gzip.decompress((self.world_folder(world)/"level.dat").read_bytes()))
        return tag if "FML" in tag else tag.get("Data") or tag

    def band(self,world,dim,base):
        """Lowest and highest layer to show, the same for the whole base so that it stands on one flat slab."""
        chunks=[self.chunk(world,dim,*c) for c in sorted(base)]; now=[c[0] for c in chunks],sorted(base); old=self.bands.get((world,dim))
        if not old or old[0]!=now: old=self.bands[world,dim]=now,self.measure([c[1] for c in chunks])
        return old[1]
    def measure(self,chunks):
        surface=[]; built=[]
        for c in chunks:
            if not c: continue
            surface+=c.surface; built+=[y for (_,y,_),e in c.entities.items() if not re.search(r"ore|spawner|brushable",str(e.get("id","")).lower())]
        surface.sort(); built.sort()
        ground=surface[len(surface)//2] if surface else None
        if not built: return (ground or 64)-BELOW,(ground or 64)+TALL
        floor=built[len(built)//10]-1; middle=built[len(built)//2]
        if ground is None or ground-middle>12: return floor-BELOW,built[-1]+ROOF
        return min(floor,ground)-BELOW,max(floor,ground)+TALL

    def chunk_payload(self,office,world,dim,cx,cz):
        base={(c["cx"],c["cz"]) for c in office.chunks(world) if c["dim"]==dim}
        if (cx,cz) not in base: return None
        with self.lock:
            near=[(cx+dx,cz+dz) for dx,dz in((0,0),(0,-1),(0,1),(-1,0),(1,0)) if (cx+dx,cz+dz) in base]
            when=[self.chunk(world,dim,*n)[0] for n in near]; key=world,dim,cx,cz
            low,high=self.band(world,dim,base); now=(tuple(near),tuple(when),low,high); old=self.payloads.get(key)
            if old and old[0]==now: return old[1]
            made=self.build(world,dim,cx,cz,base,low,high)
            self.payloads[key]=now,made
            return made

    def build(self,world,dim,cx,cz,base,low,high):
        when,chunk=self.chunk(world,dim,cx,cz); looks=self.looks()
        out=dict(world=world,dim=dim,cx=cx,cz=cz,y=low,version="0",saved=when,textures=[],palette=[],blocks=[],buried=[],info={})
        if not chunk: return out
        ids={}; entries=[]; origin=[]
        def number(name,state,extra=()):
            entry=looks.entry(name,tuple(sorted(state.items())),*extra)
            if id(entry) not in ids: ids[id(entry)]=len(entries); entries.append(entry); origin.append((name,state))
            return ids[id(entry)]
        def layers(c,first,last):
            """Palette numbers by place, -1 for air."""
            cells=[]
            for y in range(first,last+1):
                part=c.section(y>>4) if c else None
                if not part: cells+=[-1]*256; continue
                palette,data=part; at=(y&15)*256
                known=translate.get(id(part))
                if known is None: known=translate[id(part)]=[-1 if n in AIR else number(n,s) for n,s in palette]
                cells+=[known[i] for i in data[at:at+256]]
            return cells
        translate={}
        top=low-1
        for y in range(high,low-1,-1):
            part=chunk.section(y>>4)
            if part and any(part[0][i][0] not in AIR for i in set(part[1][(y&15)*256:(y&15)*256+256])): top=y; break
        cells=layers(chunk,low,top); tall=top-low+1
        for (x,y,z),e in chunk.entities.items():
            i=(x&15)+(z&15)*16+(y-low)*256
            if not low<=y<=top or cells[i]<0: continue
            part=chunk.section(y>>4); name,state=part[0][part[1][(x&15)+(z&15)*16+(y&15)*256]]
            state={**state,**{k:str(v) for k,v in ((e.get("renderState") or {}).get("Properties") or {}).items()}}
            joined=e.get("connections",e.get("mConnections")); kind=e.get("mID"); paint=e.get("paintingColor",-1)
            if "mFacing" in e and 0<=e["mFacing"]<6: state["facing"]=SIDES[e["mFacing"]]
            if not re.search("ore",str(e.get("id","")).lower()):
                cells[i]=number(name,state,(joined if isinstance(joined,int) else None,paint if isinstance(paint,int) else -1,kind))
                out["info"][str(i)]=told(e,state)
        family=[e.get("family","") for e in entries]; deep={}
        for i,p in enumerate(cells[:-256]):  # Fluid under fluid reaches the top of its block.
            if p>=0 and family[p] and ("level" in origin[p][1] or family[p]=="water") and cells[i+256]>=0 and family[cells[i+256]]==family[p]:
                if p not in deep: deep[p]=number(origin[p][0],{**origin[p][1],"under":"1"})
                cells[i]=deep[p]; family+=[e.get("family","") for e in entries[len(family):]]
        full=[bool(e.get("full")) for e in entries]; family=[e.get("family","") for e in entries]
        edges={}
        for side,(dx,dz) in((NORTH,(0,-1)),(SOUTH,(0,1)),(WEST,(-1,0)),(EAST,(1,0))):
            if (cx+dx,cz+dz) in base and tall>0:
                other=self.chunk(world,dim,cx+dx,cz+dz)[1]; seen={}
                if other: edges[side]=[self.covers(other,x,y,z,looks,seen) for y in range(low,top+1) for x,z in([(k,15 if side==NORTH else 0) for k in range(16)] if dz else [(15 if side==WEST else 0,k) for k in range(16)])]
        def hides(p,q): return q>=0 and (full[q] or family[p] and family[p]==family[q])
        run=None
        for i,p in enumerate(cells):
            if p<0: run=None; continue
            x,z,y=i&15,i>>4&15,i>>8; mask=0
            if y and not hides(p,cells[i-256]): mask|=1
            if y+1>=tall or not hides(p,cells[i+256]): mask|=2
            for side,edge,near,along in((NORTH,z==0,i-16,x),(SOUTH,z==15,i+16,x),(WEST,x==0,i-1,z),(EAST,x==15,i+1,z)):
                if edge:
                    other=edges.get(side); other=other[y*16+along] if other else (False,"")
                    if not (other[0] or family[p] and other[1]==family[p]): mask|=1<<side
                elif not hides(p,cells[near]): mask|=1<<side
            if mask&~1: out["blocks"]+=[i,p,mask]; run=None
            elif run and run[2]==p and run[0]+run[1]==i: run[1]+=1; out["buried"][-2]=run[1]
            else: run=[i,1,p]; out["buried"]+=run
        textures={}
        for e in entries:
            out["palette"].append({**{k:v for k,v in e.items() if k!="quads"},"quads":[[-1 if q[0] is None else textures.setdefault(q[0],len(textures)),*q[1:]] for q in e["quads"]]})
        out["textures"]=list(textures)
        out["version"]=f"{zlib.crc32(json.dumps([low,out['textures'],out['palette'],out['blocks'],out['buried']]).encode()):08x}"  # Only what is drawn: energy levels change all the time.
        return out

    def covers(self,chunk,x,y,z,looks,seen):
        part=chunk.section(y>>4)
        if not part: return False,""
        name,state=part[0][part[1][x+z*16+(y&15)*256]]
        if name in AIR: return False,""
        key=id(part),part[1][x+z*16+(y&15)*256]
        if key not in seen: e=looks.entry(name,tuple(sorted(state.items()))); seen[key]=bool(e.get("full")),e.get("family","")
        return seen[key]

    def versions(self,office,world=None):
        """{world|dim|cx|cz: time of the last save} without reading any chunk, to ask only for what changed."""
        out={}
        for c in office.chunks(world):
            folder=self.regions(c["world"],c["dim"])
            out[f"{c['world']}|{c['dim']}|{c['cx']}|{c['cz']}"]=stamp(folder,c["cx"],c["cz"]) if folder else 0
        return out


def told(e,state):
    """The few things about a machine that a person wants to read when clicking it."""
    out=dict(id=str(e.get("id","")))
    if "mID" in e: out["mID"]=e["mID"]
    if "recipe_logic_status" in state: out["status"]=state["recipe_logic_status"]
    if "is_formed" in state: out["formed"]=state["is_formed"]=="true"
    holds=Counter()
    def look(v,depth):
        if depth>6 or len(holds)>=12: return
        if isinstance(v,dict):
            if v.get("FluidName") and v.get("Amount",0)>0: holds[str(v["FluidName"])+" mB"]+=v["Amount"]
            elif isinstance(v.get("id"),str) and depth and isinstance(v.get("Count"),int): holds[v["id"]]+=v["Count"]
            else:
                if isinstance(v.get("Item"),dict) and isinstance(v.get("Count"),int) and isinstance(v["Item"].get("id"),str): holds[v["Item"]["id"]]+=v["Count"]; return
                for k,w in v.items():
                    if k not in("circuitInventory","recipeLogic","cover","ForgeCaps","Upgrades"): look(w,depth+1)
        elif isinstance(v,list):
            for w in v[:60]: look(w,depth+1)
    look(e,0)
    if holds: out["holds"]=[[k,n] for k,n in holds.most_common(8)]
    return out


HOME=Scanner()
def world_folder(world): return HOME.world_folder(world)
def chunk_payload(office,world,dim,cx,cz): return HOME.chunk_payload(office,world,dim,cx,cz)
def versions(office,world=None): return HOME.versions(office,world)
def texture(namespace,path): return HOME.looks().assets.texture(namespace,path)


def main(args):
    if len(args)!=4: sys.exit(__doc__)
    from office import Office
    made=chunk_payload(Office(),args[0],args[1],int(args[2]),int(args[3]))
    if not made: sys.exit("That chunk is not part of the base")
    count=Counter()
    for i in range(1,len(made["blocks"]),3): count[made["blocks"][i]]+=1
    for p,n in count.most_common(): print(n,made["palette"][p]["name"],made["palette"][p]["shape"],"(no real texture)" if made["palette"][p].get("guess") else "")


if __name__=="__main__": main(sys.argv[1:])
