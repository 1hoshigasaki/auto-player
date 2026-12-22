"""Prepare a copied single-player world for the private server. Called by server.ps1, never on the original.

A single-player world keeps its owner inside level.dat. A server looks for playerdata/<uuid>.dat instead.
"""
import argparse
from datetime import datetime
import gzip
import hashlib
import io
from pathlib import Path
import struct
import uuid

NUMBERS={1:">b",2:">h",3:">i",4:">q",5:">f",6:">d"}
ARRAYS={7:"b",11:"i",12:"q"}


def offline_uuid(name):
    """The ID an offline server gives a name. Same as Java's UUID.nameUUIDFromBytes."""
    raw=bytearray(hashlib.md5(("OfflinePlayer:"+name).encode()).digest())
    raw[6]=raw[6]&0x0f|0x30
    raw[8]=raw[8]&0x3f|0x80
    return uuid.UUID(bytes=bytes(raw))


def read(data):
    """NBT as (type, value). Compounds are dicts, lists are (item type, items). Text stays in bytes."""
    f=io.BytesIO(data)
    def number(fmt): return struct.unpack(fmt,f.read(struct.calcsize(fmt)))[0]
    def text(): return f.read(number(">H"))
    def body(kind):
        if kind in NUMBERS: return number(NUMBERS[kind])
        if kind in ARRAYS:
            n=number(">i")
            return struct.unpack(f">{n}{ARRAYS[kind]}",f.read(n*struct.calcsize(ARRAYS[kind])))
        if kind==8: return text()
        if kind==9:
            inner,n=number(">b"),number(">i")
            return inner,[body(inner) for _ in range(n)]
        if kind!=10: raise ValueError(f"Unknown NBT type {kind}")
        result={}
        while child:=number(">b"):
            key=text()
            result[key]=(child,body(child))
        return result
    kind=number(">b")
    if kind!=10: raise ValueError("Expected a compound")
    return text(),body(10)


def write(name,value):
    out=bytearray()
    def number(fmt,n): out.extend(struct.pack(fmt,n))
    def text(b):
        number(">H",len(b))
        out.extend(b)
    def body(kind,v):
        if kind in NUMBERS: number(NUMBERS[kind],v)
        elif kind in ARRAYS:
            number(">i",len(v))
            out.extend(struct.pack(f">{len(v)}{ARRAYS[kind]}",*v))
        elif kind==8: text(v)
        elif kind==9:
            number(">b",v[0])
            number(">i",len(v[1]))
            for item in v[1]: body(v[0],item)
        else:
            for key,(child,item) in v.items():
                number(">b",child)
                text(key)
                body(child,item)
            number(">b",0)
    number(">b",10)
    text(name)
    body(10,value)
    return bytes(out)


def migrate(world,name):
    """Give the owner's inventory, position, team and quest progress to the bot. Returns the world difficulty."""
    level=world/"level.dat"
    root,tree=read(gzip.decompress(level.read_bytes()))
    data=tree[b"Data"][1]
    if b"Player" not in data: raise SystemExit("This world has no single-player owner")
    player=dict(data.pop(b"Player")[1])
    old=uuid.UUID(bytes=struct.pack(">4i",*player[b"UUID"][1]))
    new=offline_uuid(name)
    player[b"UUID"]=(11,struct.unpack(">4i",new.bytes))
    (world/"playerdata").mkdir(exist_ok=True)
    (world/"playerdata"/f"{new}.dat").write_bytes(gzip.compress(write(b"",player)))
    level.write_bytes(gzip.compress(write(root,tree)))
    for folder in ("ftbquests","ftbteams","ftbchunks"):
        files=[p for p in (world/folder).rglob("*") if p.is_file() and p.suffix in (".snbt",".json")] if (world/folder).is_dir() else []
        for path in files:
            before=path.read_text(encoding="utf-8")
            after=before.replace(str(old),str(new)).replace(old.hex,new.hex)
            target=path.with_name(path.name.replace(str(old),str(new)).replace(old.hex,new.hex))
            if after!=before: path.write_text(after,encoding="utf-8")
            if target!=path: path.replace(target)
    return ("peaceful","easy","normal","hard")[data.get(b"Difficulty",(1,2))[1]]


def properties(world,port,difficulty):
    rows={"server-ip":"127.0.0.1","server-port":port,"online-mode":"false","level-name":world,"difficulty":difficulty,
          "gamemode":"survival","force-gamemode":"false","max-players":3,"spawn-protection":0,"allow-flight":"true",
          "view-distance":12,"simulation-distance":12,"enable-command-block":"false","enable-rcon":"false",
          "enable-query":"false","enforce-secure-profile":"false","motd":"Auto Player private server"}
    return f"# Written by server_world.py {datetime.now():%Y-%m-%d}. server-ip keeps this server on this PC only.\n"+"".join(
        f"{k}={v}\n" for k,v in rows.items())


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("server",type=Path,help="Server folder that already holds the copied world")
    p.add_argument("--world",default="Auto Player Test")
    p.add_argument("--bot",default="AutoPlayer")
    p.add_argument("--port",type=int,default=25566)
    args=p.parse_args()
    difficulty=migrate(args.server/args.world,args.bot)
    (args.server/"server.properties").write_text(properties(args.world,args.port,difficulty),encoding="utf-8")
    print(f"World ready for {args.bot} ({offline_uuid(args.bot)})")


if __name__=="__main__": main()
