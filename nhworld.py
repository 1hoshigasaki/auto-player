"""Our own GTNH 2.9.3 test setup: a server only this PC can reach, and two Prism copies for the bots.

  python nhworld.py prepare [server|bot|worker]   make our copies, all three without a name. Safe to repeat, it goes on where it stopped
  python nhworld.py server                        run the server in this window until stop, and watch it
  python nhworld.py client bot|worker             open the game of a bot and join. The server has to be up
  python nhworld.py watch server|bot|worker       wait until it is ready, or tell why it is not
  python nhworld.py state                         what runs, what is missing, crash reports
  python nhworld.py backup NAME                   named backup before a risky step, kept until somebody removes it
  python nhworld.py stop                          the games first, then the server. Saves and quits, never forced

--dry-run with prepare, server, client, backup or stop only tells what would happen. The installed game is read and never written.
Nobody but the user accepts the EULA: this script never writes eula.txt."""
import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from fnmatch import fnmatch
from pathlib import Path

from server_world import offline_uuid

HERE=Path(__file__).resolve().parent
PRISM=Path(os.environ.get("APPDATA",Path.home()))/"PrismLauncher"
PACK="GT_New_Horizons_2.9.3_Java_17-26"
SOURCE=PRISM/"instances"/PACK
LAUNCHER=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"Programs"/"PrismLauncher"/"prismlauncher.exe"
JAVA=Path("C:/Program Files/Java/jdk-25.0.4/bin/java.exe")  # The Java of the installed instance.
SERVER,STORE=HERE/"runtime"/"nh-server",HERE/"runtime"/"nh-store"
JAR=HERE/"mods"/"forge-1.7.10"/"build"/"libs"/"autoplayer-0.1.0.jar"
LIGHT=HERE/"packs"/"gtnh"/"light.json"
CACHES=(HERE.parent/".cache"/"auto-player"/"gradle",HERE.parent/".cache"/"auto-player"/"gradle9",Path.home()/".gradle")
MARK=".nhworld.json"  # In every folder we made. Written first, so nothing without it is ever changed.

PORT,WORLD="25568","GTNH Test"
SEED,TYPE="-645315928233852309","RWG2_CONTINENTS"  # docs/gtnh.md. Without the determinism mod the veins need not match its map.
FORGE="forge-1.7.10-10.13.4.1614-1.7.10-universal.jar"
PATCHES="lwjgl3ify-3.1.0-forgePatches.jar"
VANILLA=("minecraft_server.1.7.10.jar","952438ac4e01b4d115c5fc38f891710c4941df29",9605030)
CLIENTS={"bot":dict(folder="GTNH Bot",player="AutoPlayer",port=8791,memory=3072),
         "worker":dict(folder="GTNH Worker",player="AutoWorker1",port=8792,memory=3072)}
HEAP=4096  # MB for the server.
ROOM=3072  # MB that must stay free on top of a heap.

# Side CLIENT in the official list, releases/manifests/2.9.3.json of DreamAssemblerXXL. Starts of the jar names.
CLIENT_ONLY=("angelica-","beebetteratbees-","betterachievements-","bettercrashes-","betterloadingscreen-","chromatictooltips-","chromatictooltipscompat-",
    "controlling-","craftpresence-","custommainmenu-","defaultkeys-","defaultserverlist-","defaultworldgenerator-","duradisplay-","gtnhcredits-","journeymap-",
    "mousetweaks-","oauth-","overloadedarmorbar-","schematica-","simpleskinbackport-","tcnodetracker-","tictooltips-","torohealth-","txloader-","unilib-")
# Would show the bots on Discord.
NOT_FOR_BOTS=("craftpresence-","unilib-")
PRIVATE=("saves","screenshots","logs","crash-reports","backups","journeymap","servers.dat*","TCNodeTracker","visualprospecting","localdata","schematics",
    "usernamecache.json","usercache.json",".healer.log","coretweaks","spark","serverutilities/server","serverutilities/temp","stop.request","hs_err_pid*","*.heapdump")
FOR_SERVER=("config","mods","falsepattern","nestedmods","serverutilities","scripts")
NOT_ON_SERVER=("config/txloader","config/craftpresence.json","mods/OpenSecurity","serverutilities/client","scripts/ZZ-Client-Only.zs")
SHARED=("mods/","falsepattern/","resourcepacks/")  # Jars and zips in here never change. Our copies share them.

SETTINGS=[("config/GregTech/Pollution.cfg","Activate Pollution","false"),
    ("serverutilities/serverutilities.cfg","backup_timer","2h"),("serverutilities/serverutilities.cfg","backups_to_keep","5"),
    ("serverutilities/serverutilities.cfg","delete_custom_name_backups","false"),("serverutilities/serverutilities.cfg","need_online_players","true")]
FOR_CLIENTS=[("config/defaultserverlist.cfg","enabled","false")]  # Else it fills the list with public servers.
OPTIONS=dict(pauseOnLostFocus="false",snooperEnabled="false",soundCategory_master="0.0",renderDistance="6",maxFps="30",enableVsync="false",
    fancyGraphics="false",ao="0",particles="2",clouds="false",lastServer="")


class Refused(ValueError): pass


# Files

def ours(path):
    """Every write goes through here, so a wrong path can never reach the installed game."""
    p=Path(os.path.abspath(path))
    roots=[SERVER,STORE]+[PRISM/"instances"/c["folder"] for c in CLIENTS.values()]
    if not any(p==r or r in p.parents for r in (Path(os.path.abspath(r)) for r in roots)): raise Refused(f"{p} is not ours. Nothing was written")
    return p

def write(path,text):
    p=ours(path)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(text,encoding="utf-8",newline="\n")

def hit(rel,patterns):
    """Does a path, or a folder above it, match?"""
    parts=rel.split("/")
    heads=["/".join(parts[:i+1]) for i in range(len(parts))]
    return any(fnmatch(h.lower(),p.lower()) for h in heads for p in patterns)

def files(source,skip,only=None):
    out=[]
    for folder,dirs,names in os.walk(source):
        base=Path(folder).relative_to(source).as_posix()
        full=lambda n: n if base=="." else f"{base}/{n}"
        dirs[:]=[d for d in dirs if not hit(full(d),skip)]
        out+=[full(n) for n in names if not hit(full(n),skip) and (not only or full(n).split("/")[0] in only)]
    return sorted(out)

def jar_named(rel,starts): return rel.lower().startswith("mods/") and rel.split("/")[-1].lower().startswith(starts)

def shared(rel): return rel.startswith(SHARED) and rel.lower().endswith((".jar",".zip"))

def put(source,target,link):
    """Copy, or link to our store. Never a link to the installed game: a write through it would change that game."""
    target=ours(target)
    if target.exists(): return False
    target.parent.mkdir(parents=True,exist_ok=True)
    if link is None: whole(source,target); return True
    kept=ours(STORE/link)
    if not kept.exists() or kept.stat().st_size!=Path(source).stat().st_size:
        kept.parent.mkdir(parents=True,exist_ok=True)
        whole(source,kept)
    try: os.link(kept,target)
    except OSError: whole(kept,target)
    return True

def whole(source,target):
    """Under its real name only when complete, so a stopped copy is done again."""
    part=target.with_name(target.name+".part")
    shutil.copy2(source,part)
    os.replace(part,target)

def bridge(mods):
    """Our mod changes with every build, so it is always a copy of its own."""
    if not JAR.exists(): raise Refused(f"{JAR} is missing. Build the 1.7.10 mod first")
    target=ours(Path(mods)/"autoplayer-0.1.0.jar")
    target.unlink(missing_ok=True)
    whole(JAR,target)

def set_cfg(text,key,value):
    """One key of a Forge config. A key that is missing or stands there twice is an error, not a guess."""
    new,n=re.subn(rf'(?m)^(\s*[BISD]:"?{re.escape(key)}"?=).*$',lambda m: m[1]+value,text)
    if n!=1: raise Refused(f"Setting {key} stands {n} times in the file, not once")
    return new

def set_json(text,key,value):
    """One value that is already there, by its way through the file: reducer.enabled."""
    data=json.loads(text); at=data; *way,last=key.split(".")
    for part in way: at=at.get(part) if isinstance(at,dict) else None
    if not isinstance(at,dict) or last not in at: raise Refused(f"Setting {key} is not in the file")
    at[last]=json.loads(value)
    return json.dumps(data,indent=2)

def set_options(text,values):
    rows=dict(l.split(":",1) for l in text.splitlines() if ":" in l)
    rows.update(values)
    return "".join(f"{k}:{v}\n" for k,v in rows.items())

def set_instance(text,values):
    """instance.cfg of Prism. New keys go under [General], the first part."""
    lines,left=text.splitlines(),dict(values)
    end=next((i for i,l in enumerate(lines) if i and l.startswith("[")),len(lines))
    for i in range(end):
        key=lines[i].split("=",1)[0]
        if key in left: lines[i]=f"{key}={left.pop(key)}"
    at=1 if lines and lines[0].startswith("[") else 0
    return "\n".join(lines[:at]+[f"{k}={v}" for k,v in left.items()]+lines[at:])+"\n"

def light(path=None):
    """Options for bots from packs/gtnh/light.json: {"options":{key:value},"configs":[{"file","key","value"}],"leave_out":["start of a jar name"],"jvm":["-Dx=y"]}.
    All parts may be missing. The key in a .json file is its way, like a.b."""
    path=path or LIGHT
    if not path.exists(): return {}
    data=json.loads(path.read_text(encoding="utf-8"))
    out={}
    if isinstance(data.get("options"),dict): out["options"]={k:str(v).lower() if isinstance(v,bool) else str(v) for k,v in data["options"].items()}
    if isinstance(data.get("configs"),list) and all(isinstance(r,dict) and {"file","key","value"}<=set(r) for r in data["configs"]):
        out["configs"]=[(r["file"],r["key"],str(r["value"]).lower() if isinstance(r["value"],bool) else str(r["value"])) for r in data["configs"]]
    if isinstance(data.get("leave_out"),list) and all(isinstance(n,str) and n for n in data["leave_out"]): out["leave_out"]=tuple(n.lower() for n in data["leave_out"])
    if isinstance(data.get("jvm"),list) and all(isinstance(a,str) and a.startswith("-") and " " not in a for a in data["jvm"]): out["jvm"]=" ".join(data["jvm"])
    return out


def light_mark(): return hashlib.sha1(LIGHT.read_bytes()).hexdigest() if LIGHT.exists() else None


# What the server is made of

def vanilla():
    for cache in CACHES:
        p=cache/"caches"/"retro_futura_gradle"/"mc-vanilla"/"1.7.10"/"server.jar"
        if p.exists() and p.stat().st_size==VANILLA[2] and hashlib.sha1(p.read_bytes()).hexdigest()==VANILLA[1]: return p

def libraries(patches):
    """The jars that the start file names in its own manifest."""
    with zipfile.ZipFile(patches) as z: text=z.read("META-INF/MANIFEST.MF").decode()
    line=next(l for l in re.sub(r"\r?\n ","",text).splitlines() if l.startswith("Class-Path:"))
    return [p for p in line.split()[1:] if p.startswith("libraries/")]

def pieces():
    """(from, name in the server folder, official address) of everything but mods. The first is None when it is not on this PC."""
    there=lambda p: p if p.exists() else None
    patches=there(SOURCE/"libraries"/PATCHES)
    rows=[(patches,PATCHES,"https://github.com/GTNewHorizons/lwjgl3ify/releases/tag/3.1.0"),
        (there(PRISM/"libraries"/"net"/"minecraftforge"/"forge"/"1.7.10-10.13.4.1614-1.7.10"/FORGE),FORGE,
            f"https://maven.minecraftforge.net/net/minecraftforge/forge/1.7.10-10.13.4.1614-1.7.10/{FORGE} (3018833 bytes)"),
        (vanilla(),VANILLA[0],f"https://launcher.mojang.com/v1/objects/{VANILLA[1]}/server.jar ({VANILLA[2]} bytes)")]
    if patches: rows+=[(there(PRISM/p),p,"https://maven.minecraftforge.net/"+p.split("/",1)[1]) for p in libraries(patches)]
    return rows

def missing(): return [f"{name} from {url}" for source,name,url in pieces() if source is None]

def launch_args():
    """The Java 17+ arguments of the installed instance, the same for a server."""
    return json.loads((SOURCE/"patches"/"me.eigenraven.lwjgl3ify.forgepatches.json").read_text(encoding="utf-8"))["+jvmArgs"]

def properties():
    rows={"server-ip":"127.0.0.1","server-port":PORT,"online-mode":"false","white-list":"true","level-name":WORLD,"level-seed":SEED,"level-type":TYPE,
        "generate-structures":"true","gamemode":0,"force-gamemode":"false","difficulty":2,"max-players":6,"spawn-protection":0,"allow-flight":"true","view-distance":8,
        "enable-command-block":"false","enable-rcon":"false","enable-query":"false","snooper-enabled":"false","max-tick-time":-1,"motd":"Auto Player GTNH test"}
    return "# Written by nhworld.py. server-ip keeps this server on this PC only.\n"+"".join(f"{k}={v}\n" for k,v in rows.items())

def whitelist(): return json.dumps([dict(uuid=str(offline_uuid(c["player"])),name=c["player"]) for c in CLIENTS.values()],indent=2)

def setting(name):
    try: lines=(SERVER/"server.properties").read_text(encoding="utf-8").splitlines()
    except OSError: return None
    return next((l.split("=",1)[1].strip() for l in lines if l.startswith(name+"=")),None)

def eula():
    try: return bool(re.search(r"(?m)^\s*eula\s*=\s*true\s*$",(SERVER/"eula.txt").read_text(encoding="utf-8",errors="replace")))
    except OSError: return False


# Prepare

def folder(who): return SERVER if who=="server" else PRISM/"instances"/CLIENTS[who]["folder"]

def game(who): return SERVER if who=="server" else folder(who)/".minecraft"

def mark(who):
    try: return json.loads((folder(who)/MARK).read_text(encoding="utf-8"))
    except (OSError,ValueError): return None

def plan(who):
    """Every file as (from, to, name in the store or None)."""
    source,target=SOURCE/".minecraft",game(who)
    if who=="server":
        rows=[(source/r,target/r,r if shared(r) else None) for r in files(source,PRIVATE+NOT_ON_SERVER,FOR_SERVER) if not jar_named(r,CLIENT_ONLY)]
        return rows+[(p,target/name,name) for p,name,_ in pieces()]
    out=NOT_FOR_BOTS+light().get("leave_out",())
    rows=[(source/r,target/r,r if shared(r) else None) for r in files(source,PRIVATE) if not jar_named(r,out)]
    rows+=[(p,folder(who)/p.relative_to(SOURCE),None) for d in ("patches","libraries") for p in sorted((SOURCE/d).rglob("*")) if p.is_file()]
    return rows+[(p,folder(who)/p.name,None) for p in (SOURCE/"gtnh_icon.png",SOURCE/"mmc-pack.json") if p.exists()]

def apply(root,rows):
    done={}
    for name,key,value in rows:
        path=root/name
        if not path.is_file(): raise Refused(f"{path} is missing, so {key} was not set")
        done[path]=(set_json if path.suffix==".json" else set_cfg)(done.get(path) or path.read_text(encoding="utf-8"),key,value)
    for path,text in done.items(): write(path,text)

def adapt(who):
    """Our settings. Runs after the last file is there, and for a bot again when light.json has changed."""
    root=game(who)
    apply(root,SETTINGS)
    if who=="server":
        for name,text in (("server.properties",properties()),("whitelist.json",whitelist()),("ops.json","[]")):
            if not (root/name).exists(): write(root/name,text)
        return
    c,extra=CLIENTS[who],light()
    for jar in (root/"mods").iterdir():
        if jar_named("mods/"+jar.name,extra.get("leave_out") or ("\0",)): ours(jar).unlink()
    apply(root,FOR_CLIENTS)
    for row in extra.get("configs",()):
        try: apply(root,[row])
        except Refused as e: print(f"  light.json: {e}")
    options=root/"options.txt"
    write(options,set_options(options.read_text(encoding="utf-8") if options.exists() else "",OPTIONS|extra.get("options",{})))
    # Last, because Prism lists a folder only once it holds this file.
    write(folder(who)/"instance.cfg",set_instance((SOURCE/"instance.cfg").read_text(encoding="utf-8"),dict(name=c["folder"],uuid=uuid.uuid4().hex,OverrideJavaArgs="true",
        JvmArgs=f"-Dautoplayer.port={c['port']} -Dautoplayer.server={PORT} {extra.get('jvm','')}".strip(),OverrideMemory="true",MinMemAlloc="1024",MaxMemAlloc=c["memory"],
        lastLaunchTime=0,lastTimePlayed=0,totalTimePlayed=0,JoinServerOnLaunch="false",shortcuts="",linkedInstances="[]")))

def prepare(who,dry=False,say=print):
    if not (SOURCE/".minecraft"/"mods").is_dir(): raise Refused(f"No installed GTNH at {SOURCE}")
    if who=="server" and (gone:=missing()): raise Refused("Not on this PC, and nothing is downloaded:\n  "+"\n  ".join(gone))
    if folder(who).exists() and not mark(who): raise Refused(f"{folder(who)} was not made by this script. Nothing was changed")
    ready=(mark(who) or {}).get("ready")
    fresh=ready and (who=="server" or mark(who).get("light")==light_mark())
    rows=[] if ready else [r for r in plan(who) if not r[1].exists()]
    size=lambda rs: sum(r[0].stat().st_size for r in rs)
    copied=[r for r in rows if r[2] is None or not (STORE/r[2]).exists()]
    say(f"{who}: {len(rows)} files to make, {size(rows)/2**20:.0f} MB, of which {size(copied)/2**20:.0f} MB need new space, in {folder(who)}")
    if dry:
        if ready and not fresh: say("  light.json has changed, its settings would be written again")
        if who!="server" and not LIGHT.exists(): say(f"  {LIGHT.name} is not there, so only the built in options are used")
        return rows
    free=shutil.disk_usage(HERE).free
    if free<size(copied)+20*2**30: raise Refused(f"Only {free/2**30:.0f} GB free on the disk, 20 GB have to stay")
    if any(f"/instances/{PACK}/" in line for _,line in javas()): raise Refused("The installed GTNH is running. Copy it when it is closed")
    if port_open(int(PORT) if who=="server" else CLIENTS[who]["port"]): raise Refused(f"The {who} is running")
    if not ready: write(folder(who)/MARK,json.dumps(dict(pack=PACK,ready=False)))
    for source,target,link in rows: put(source,target,link)
    bridge(game(who)/"mods")
    if not fresh:
        adapt(who)
        write(folder(who)/MARK,json.dumps(dict(pack=PACK,ready=True,made=time.strftime("%Y-%m-%d %H:%M"),seed=SEED if who=="server" else None,light=None if who=="server" else light_mark())))
    say(f"{who}: ready")
    return rows


# What runs

def port_open(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1",port))==0

def free_memory():
    """MB of free memory."""
    class Status(ctypes.Structure):
        _fields_=[("length",ctypes.c_uint32),("load",ctypes.c_uint32)]+[(n,ctypes.c_uint64) for n in ("total","free","page","page_free","virtual","virtual_free","extended")]
    s=Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.free>>20

def javas():
    """(process, command line with forward slashes) of all Java programs."""
    text=subprocess.run(["powershell","-NoProfile","-Command","Get-CimInstance Win32_Process -Filter \"name like 'java%'\" | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"],
        capture_output=True,text=True,errors="replace",timeout=60).stdout
    return [(int(a),b.replace("\\","/")) for a,_,b in (l.partition("\t") for l in text.splitlines()) if a.strip().isdigit()]

def own_game(who,rows=None):
    """The process of this bot. Its folder and its port both have to be in the command line, so no other game is ever meant."""
    c=CLIENTS[who]
    return next((pid for pid,line in (javas() if rows is None else rows) if f"/instances/{c['folder']}/" in line and f"-Dautoplayer.port={c['port']}" in line),None)

def own_server(rows=None): return next((pid for pid,line in (javas() if rows is None else rows) if "-Dautoplayer.setup=nh-server" in line),None)

def alive(pid):
    handle=ctypes.windll.kernel32.OpenProcess(0x1000,False,pid)
    if not handle: return False
    code=ctypes.c_uint32()
    ctypes.windll.kernel32.GetExitCodeProcess(handle,ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(handle)
    return code.value==259

def used_memory(pid):
    text=subprocess.run(["tasklist","/fi",f"PID eq {pid}","/fo","csv","/nh"],capture_output=True,text=True,errors="replace").stdout
    row=re.findall(r'"([^"]*)"',text)
    digits=re.sub(r"\D","",row[4]) if len(row)>4 else ""
    return int(digits)//1024 if digits else 0


# Logs

SIGNS=[("done",re.compile(r"Done \(([\d.,]+)s\)! For help")),
    ("eula",re.compile(r"You need to agree to the EULA")),
    ("port",re.compile(r"FAILED TO BIND TO PORT")),
    ("memory",re.compile(r"OutOfMemoryError|There is insufficient memory for the Java Runtime|Could not reserve enough space")),
    ("crash",re.compile(r"---- Minecraft Crash Report ----|This crash report has been saved to: *(.*)|Encountered an unexpected exception|#@!@# Game crashed!|The game crashed whilst|"
        r"A problem occurred running the Server launcher|A fatal error has been detected by the Java Runtime|missing one or more essential library files")),
    ("mods",re.compile(r"Missing Mods|MissingModsException|The following mods? (?:is|are) missing|Mod rejections? \[|LoaderExceptionModCrash|DuplicateModsFoundException",re.I)),
    ("ids",re.compile(r"fml\.queryResult|Fatally missing blocks and items")),
    ("bridge",re.compile(r"Auto Player bridge ready at (\S+)")),
    ("ours",re.compile(r"/ERROR\] \[Auto Player/?\]: *(.*)|NoSuch(?:Method|Field)Error.*dev[./]autoplayer|at dev\.autoplayer\.")),
    ("joined",re.compile(r"\]: (\w{3,16}) joined the game|\]: (\w{3,16})\[/127\.0\.0\.1:\d+\] logged in")),
    ("refused",re.compile(r"You are not white-?listed|Disconnecting .*: (.*)")),
    ("stopping",re.compile(r"\]: Stopping (?:the )?server\b|\]: Stopping!"))]
BAD=("eula","port","memory","crash","mods","ids")

def sign(line):
    """(kind, detail) of a line that matters, else None."""
    if re.search(r"\]: <\w+> ",line): return None  # Chat can say anything.
    for kind,pattern in SIGNS:
        if m:=pattern.search(line): return kind,next((g.strip() for g in m.groups() if g),line.strip()[-200:])

class Tail:
    """New lines of a log that may not be there yet, or starts again."""
    def __init__(self,path,start=0): self.path,self.at,self.rest=Path(path),start,b""
    def lines(self):
        try: size=self.path.stat().st_size
        except OSError: return []
        if size<self.at: self.at,self.rest=0,b""
        with self.path.open("rb") as f:
            f.seek(self.at)
            data=f.read()
        self.at+=len(data)
        *whole,self.rest=(self.rest+data).split(b"\n")
        return [l.decode("utf-8","replace").rstrip("\r") for l in whole]

def crash(path):
    """What a crash report says in short."""
    text=Path(path).read_text(encoding="utf-8",errors="replace")
    if Path(path).name.startswith("hs_err"):
        return dict(file=str(path),what="Java itself crashed",error=next((l.strip("# ") for l in text.splitlines() if "EXCEPTION" in l or "Out of Memory" in l or "insufficient" in l),"unknown"),ours=False)
    what=re.search(r"^Description: (.*)$",text,re.M)
    body=text[what.end():] if what else text
    lines=[l.strip() for l in body.splitlines() if l.strip()]
    stack=body.split("A detailed walkthrough")[0]
    causes=re.findall(r"^Caused by: (.*)$",stack,re.M)
    return dict(file=str(path),what=what[1].strip() if what else "unknown",error=(causes[-1] if causes else lines[0] if lines else "unknown").strip()[:300],
        at=next((l for l in lines if l.startswith("at ")),""),ours="dev.autoplayer" in stack)

def crashes(who,since=0):
    root=game(who)
    found=[p for p in [*(root/"crash-reports").glob("crash-*.txt"),*root.glob("hs_err_pid*.log")] if p.stat().st_mtime>=since]
    return [crash(p) for p in sorted(found,key=lambda p: p.stat().st_mtime)]


# Server

def server_command(memory):
    names=",".join(c["player"] for c in CLIENTS.values())
    return [str(JAVA),"-Xms1G",f"-Xmx{memory}M","-Dautoplayer.setup=nh-server",f"-Dautoplayer.bot={names}","-Dautoplayer.undying=true","-Dfml.readTimeout=180",
        *launch_args(),"-jar",PATCHES,"nogui"]

def server_ready(memory):
    """Everything that speaks against a start."""
    why=[]
    if not (mark("server") or {}).get("ready"): return ["Run python nhworld.py prepare server first"]
    if not JAVA.exists(): why.append(f"Java is not at {JAVA}")
    if setting("server-ip")!="127.0.0.1": why.append("server-ip must be 127.0.0.1")
    if setting("server-port")!=PORT: why.append(f"server-port must be {PORT}")
    if setting("white-list")!="true": why.append("white-list must be true")
    if not re.search(r'(?m)^\s*B:"Activate Pollution"=false',(SERVER/SETTINGS[0][0]).read_text(encoding="utf-8")): why.append("Pollution is on")
    if not eula(): why.append(f"The EULA is not accepted for this folder. Read https://aka.ms/MinecraftEULA. If you agree, write eula=true in {SERVER/'eula.txt'} yourself")
    if port_open(int(PORT)): why.append(f"Something listens on port {PORT} already")
    if (free:=free_memory())<memory+ROOM: why.append(f"{free} MB of memory are free, {memory+ROOM} are needed")
    return why

def note(**what): write(SERVER/"nhworld-state.json",json.dumps(dict(t=round(time.time()),**what)))

def run_server(memory=HEAP,dry=False,say=print):
    why,command=server_ready(memory),server_command(memory)
    if dry:
        say("In "+str(SERVER)+":\n"+subprocess.list2cmdline(command))
        for w in why: say("Not yet: "+w)
        return 0
    if why: raise Refused("Nothing was started.\n  "+"\n  ".join(why))
    bridge(SERVER/"mods")
    for name in ("stop.request","backup.request"): ours(SERVER/name).unlink(missing_ok=True)
    began,seen,most=time.time(),{},0
    # An own process group, so Ctrl+C reaches only this script, which then asks the server to save.
    process=subprocess.Popen(command,cwd=SERVER,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
    def order(text):
        try: process.stdin.write(text.encode()+b"\n"); process.stdin.flush()
        except OSError: pass
    def read():
        with ours(SERVER/"nhworld-console.log").open("wb") as log:
            for raw in process.stdout:
                log.write(raw); log.flush()
                found=sign(raw.decode("utf-8","replace").rstrip())
                if found and (found[0] not in seen or found[0] in ("joined","refused")):
                    seen[found[0]]=found[1]
                    say(f"{time.time()-began:5.0f} s  {found[0]}: {found[1]}")
    reader=threading.Thread(target=read,daemon=True)
    reader.start()
    asked,looked=False,0
    while process.poll() is None:
        try:
            if time.time()-looked>=10:
                looked=time.time()
                most=max(most,used_memory(process.pid))
                note(pid=process.pid,phase="up" if "done" in seen else "loading",seconds=round(time.time()-began),memory=most,seen=seen.copy())
            request=SERVER/"backup.request"
            if request.exists() and "done" in seen:
                name=request.read_text(encoding="utf-8").strip()
                ours(request).unlink()
                if named(name): order(f"backup start {name}")
            if not asked and (SERVER/"stop.request").exists():
                ours(SERVER/"stop.request").unlink(missing_ok=True)
                asked=True
                say("Saving and stopping")
                order("stop")
            time.sleep(.5)
        except KeyboardInterrupt:
            if not asked: say("Saving and stopping"); order("stop")
            asked=True
    reader.join(10)
    for pipe in (process.stdin,process.stdout):
        try: pipe.close()
        except OSError: pass
    bad=crashes("server",began)
    note(phase="stopped",code=process.returncode,seconds=round(time.time()-began),memory=most,seen=seen.copy(),crashes=bad)
    for c in bad: say(f"Crash: {c['what']}. {c['error']} ({c['file']})")
    say(f"The server closed with code {process.returncode} after {time.time()-began:.0f} s, at most {most} MB")
    return 1 if bad or process.returncode or any(k in seen for k in BAD) else 0

def named(name): return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,40}",name))

def backup(name,dry=False,say=print):
    if not named(name): raise Refused("Letters, digits, - and _ only, at most 40")
    if not port_open(int(PORT)): raise Refused("The server is not running")
    if dry: return say(f"Would ask the server for: backup start {name}")
    write(SERVER/"backup.request",name)
    say(f"Asked for backup {name}. Look for the zip in {SERVER/'backups'}")


# Clients

def client_command(who):
    c=CLIENTS[who]
    return [str(LAUNCHER),"--launch",c["folder"],"--offline",c["player"],"--server",f"127.0.0.1:{PORT}"]

def client_ready(who):
    c,why=CLIENTS[who],[]
    if not (mark(who) or {}).get("ready"): return [f"Run python nhworld.py prepare {who} first"]
    if not LAUNCHER.exists(): why.append(f"Prism Launcher is not at {LAUNCHER}")
    if not port_open(int(PORT)): why.append("The server is not up")
    if port_open(c["port"]): why.append(f"Something listens on port {c['port']} already")
    if (free:=free_memory())<c["memory"]+1536: why.append(f"{free} MB of memory are free, {c['memory']+1536} are needed")
    return why

def run_client(who,dry=False,say=print):
    why=client_ready(who)
    if dry:
        say(subprocess.list2cmdline(client_command(who)))
        for w in why: say("Not yet: "+w)
        return 0
    if why: raise Refused("Nothing was started.\n  "+"\n  ".join(why))
    if own_game(who): raise Refused(f"The game of the {who} is open already")
    bridge(game(who)/"mods")
    ours(game(who)/"stop.request").unlink(missing_ok=True)
    old=ours(game(who)/"logs"/"fml-client-latest.log")
    if old.exists(): os.replace(old,old.with_name("fml-client-before.log"))  # So watch cannot take the last start for this one.
    subprocess.Popen(client_command(who),creationflags=getattr(subprocess,"DETACHED_PROCESS",0),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    say(f"Opening {CLIENTS[who]['folder']}. Bridge on port {CLIENTS[who]['port']}. Next: python nhworld.py watch {who}")
    return 0

def watch(who,wait=900,say=print,pause=2):
    """Until ready. 0 ready, 1 failed, 2 not in time. A server is ready at Done, a bot when its bridge answers."""
    root,began=game(who),time.time()
    logs=[Tail(root/("nhworld-console.log" if who=="server" else "logs/fml-client-latest.log"))]
    known={c["file"] for c in crashes(who)}
    recent=time.time()-120  # A report from before this call, but of this start.
    known={f for f in known if Path(f).stat().st_mtime<recent}
    ran,said=False,set()
    while True:
        for c in crashes(who):
            if c["file"] not in known:
                say(f"Crash: {c['what']}. {c['error']} ({c['file']})")
                return 1
        up=own_server() if who=="server" else own_game(who)
        ran=ran or bool(up)
        for log in logs:
            for line in log.lines():
                found=sign(line)
                if not found or found in said or not up: continue
                said.add(found)
                say(f"{found[0]}: {found[1]}")
                if found[0] in BAD: return 1
                if found[0]==("done" if who=="server" else "bridge"): return 0
        if ran and not up:
            say("It closed before it was ready")
            return 1
        if time.time()-began>wait:
            say(f"Not ready after {wait} s")
            return 2
        time.sleep(pause)


# State and stop

def state():
    rows=javas()
    out={"memory_free":free_memory(),"disk_free_gb":shutil.disk_usage(HERE).free>>30,"light.json":LIGHT.exists()}
    for who in ("server",*CLIENTS):
        port=int(PORT) if who=="server" else CLIENTS[who]["port"]
        pid=own_server(rows) if who=="server" else own_game(who,rows)
        out[who]=dict(folder=str(folder(who)),ready=bool((mark(who) or {}).get("ready")),pid=pid,port=port,listening=port_open(port),
            memory=used_memory(pid) if pid else 0,crashes=crashes(who)[-3:])
    out["server"]["eula"]=eula()
    try: out["server"]["last"]=json.loads((SERVER/"nhworld-state.json").read_text(encoding="utf-8"))
    except (OSError,ValueError): pass
    return out

def stop(dry=False,say=print,wait=120):
    """The games first, so they leave the world before the server closes. Asks, waits, and never forces."""
    for who in ("worker","bot","server"):
        pid=own_server() if who=="server" else own_game(who)
        if not pid: say(f"The {who} is not running"); continue
        if dry: say(f"Would ask the {who} (process {pid}) to save and close"); continue
        request=game(who)/"stop.request"
        write(request,"")
        end=time.time()+wait
        while alive(pid) and time.time()<end: time.sleep(1)
        ours(request).unlink(missing_ok=True)
        if alive(pid): raise Refused(f"The {who} did not close within {wait} s. Close it by hand. Nothing was forced")
        say(f"The {who} saved and closed")


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    dry=argparse.ArgumentParser(add_help=False)
    dry.add_argument("--dry-run",action="store_true")
    sub=p.add_subparsers(dest="do",required=True)
    c=sub.add_parser("prepare",parents=[dry]); c.add_argument("who",nargs="?",choices=("server",*CLIENTS))
    c=sub.add_parser("server",parents=[dry]); c.add_argument("--memory",type=int,default=HEAP,help="MB")
    c=sub.add_parser("client",parents=[dry]); c.add_argument("who",choices=tuple(CLIENTS))
    c=sub.add_parser("watch"); c.add_argument("who",choices=("server",*CLIENTS)); c.add_argument("--wait",type=int,default=900,help="seconds")
    c=sub.add_parser("backup",parents=[dry]); c.add_argument("name")
    sub.add_parser("state"); sub.add_parser("stop",parents=[dry])
    a=p.parse_args(argv)
    try:
        if a.do=="prepare":
            for who in [a.who] if a.who else ["server",*CLIENTS]: prepare(who,a.dry_run)
        elif a.do=="server": return run_server(a.memory,a.dry_run)
        elif a.do=="client": return run_client(a.who,a.dry_run)
        elif a.do=="watch": return watch(a.who,a.wait)
        elif a.do=="backup": backup(a.name,a.dry_run)
        elif a.do=="state": print(json.dumps(state(),indent=1))
        else: stop(a.dry_run)
    except Refused as e: print(e); return 1
    return 0


if __name__=="__main__": sys.exit(main())
