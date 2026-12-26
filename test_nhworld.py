import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import nhworld as N

CFG='# x\npollution {\n    # if true\n    B:"Activate Pollution"=true\n    I:other=80\n}\n'
UTIL="backups {\n    S:backup_timer=30m\n    I:backups_to_keep=12\n    B:delete_custom_name_backups=true\n    B:need_online_players=true\n}\n"
INSTANCE="[General]\nname=Pack\nOverrideMemory=true\nMaxMemAlloc=9000\nJvmArgs=\nuuid=abc\n\n[UI]\nname=not this\n"
# Stands in for the Java server: says Done, then closes on stop.
FAKE="""import sys,pathlib
print('[12:00:00] [Server thread/INFO]: Done (1.234s)! For help, type "help" or "?"',flush=True)
for line in sys.stdin:
    pathlib.Path('heard.txt').open('a').write(line)
    if line.strip()=='stop': print('[12:00:01] [Server thread/INFO]: Stopping server',flush=True); break
"""


class Setup(TestCase):
    """A small installed game in a temporary folder. Nothing here touches Prism or the real server."""
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=root=Path(t.name)
        prism=root/"prism"; self.source=prism/"instances"/N.PACK
        jar=root/"autoplayer.jar"; jar.write_text("bridge 1")
        for name,value in dict(PRISM=prism,SOURCE=self.source,SERVER=root/"runtime"/"nh-server",STORE=root/"runtime"/"nh-store",JAR=jar,LIGHT=root/"light.json",HERE=root,CACHES=(root/"cache",)).items():
            p=patch.object(N,name,value); p.start(); self.addCleanup(p.stop)
        for name,value in dict(javas=lambda: [],port_open=lambda port: False,free_memory=lambda: 20000).items():
            p=patch.object(N,name,value); p.start(); self.addCleanup(p.stop)
        game=self.source/".minecraft"
        for name,text in {"config/GregTech/Pollution.cfg":CFG,"serverutilities/serverutilities.cfg":UTIL,"serverutilities/server/players.txt":"p","config/txloader/big.png":"b",
                "config/defaultserverlist.cfg":"general {\n    B:enabled=true\n}\n","mods/gregtech-5.jar":"gt","mods/angelica-2.jar":"a","mods/CraftPresence-2.jar":"c","mods/+unimixins.jar":"u",
                "mods/journeymap-1.7.10.jar":"j","saves/New World/level.dat":"w","screenshots/a.png":"s","logs/latest.log":"l","backups/a.zip":"z","journeymap/data/x":"m","servers.dat":"d",
                "falsepattern/lib.jar":"f","resourcepacks/r.zip":"r","options.txt":"renderDistance:12\nkey_a:-98:CONTROL\nlang:en_US\n","TCNodeTracker/x":"n"}.items():
            p=game/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(text)
        for name,text in {"instance.cfg":INSTANCE,"mmc-pack.json":"{}","patches/me.eigenraven.lwjgl3ify.forgepatches.json":json.dumps({"+jvmArgs":["-Dfile.encoding=UTF-8"]})}.items():
            p=self.source/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(text)
        patches=self.source/"libraries"/N.PATCHES; patches.parent.mkdir(parents=True)
        with zipfile.ZipFile(patches,"w") as z: z.writestr("META-INF/MANIFEST.MF","Manifest-Version: 1.0\r\nClass-Path: libraries/a/a-1.\r\n jar forge.jar\r\nMain-Class: x\r\n")
        for p in (prism/"libraries"/"a"/"a-1.jar",prism/"libraries"/"net"/"minecraftforge"/"forge"/"1.7.10-10.13.4.1614-1.7.10"/N.FORGE): p.parent.mkdir(parents=True,exist_ok=True); p.write_text("lib")
        self.vanilla=root/"server.jar"; self.vanilla.write_text("v")
        p=patch.object(N,"vanilla",lambda: self.vanilla); p.start(); self.addCleanup(p.stop)
        self.said=[]
    def prepare(self,who,dry=False): return N.prepare(who,dry,self.said.append)
    def snapshot(self): return {str(p):(p.stat().st_mtime_ns,p.read_bytes()) for p in self.source.rglob("*") if p.is_file()}


class PrepareTest(Setup):
    def test_dry_run_writes_nothing(self):
        before=sorted(map(str,self.root.rglob("*")))
        for who in ("server","bot","worker"): self.prepare(who,True)
        self.assertEqual(before,sorted(map(str,self.root.rglob("*"))))
    def test_server_leaves_out_client_mods_and_private_files(self):
        before=self.snapshot(); self.prepare("server"); s=N.SERVER
        self.assertEqual({"gregtech-5.jar","+unimixins.jar","autoplayer-0.1.0.jar"},{p.name for p in (s/"mods").iterdir()})
        for gone in ("config/txloader","saves","options.txt","servers.dat","serverutilities/server","eula.txt","instance.cfg"): self.assertFalse((s/gone).exists(),gone)
        for there in (N.FORGE,N.PATCHES,N.VANILLA[0],"libraries/a/a-1.jar"): self.assertTrue((s/there).is_file(),there)
        self.assertIn('"Activate Pollution"=false',(s/"config/GregTech/Pollution.cfg").read_text())
        util=(s/"serverutilities/serverutilities.cfg").read_text()
        for row in ("backup_timer=2h","backups_to_keep=5","delete_custom_name_backups=false"): self.assertIn(row,util)
        self.assertEqual(before,self.snapshot())
    def test_server_is_for_this_pc_only(self):
        self.prepare("server")
        for key,value in {"server-ip":"127.0.0.1","server-port":"25568","online-mode":"false","white-list":"true","level-seed":N.SEED,"level-type":"RWG2_CONTINENTS"}.items(): self.assertEqual(value,N.setting(key),key)
        self.assertEqual({"AutoPlayer","AutoWorker1"},{r["name"] for r in json.loads((N.SERVER/"whitelist.json").read_text())})
        self.assertEqual("[]",(N.SERVER/"ops.json").read_text())
    def test_bot_copy(self):
        before=self.snapshot(); self.prepare("bot"); g=N.game("bot")
        for gone in ("saves","screenshots","logs","backups","journeymap","servers.dat","TCNodeTracker","mods/CraftPresence-2.jar"): self.assertFalse((g/gone).exists(),gone)
        for there in ("mods/angelica-2.jar","mods/autoplayer-0.1.0.jar","resourcepacks/r.zip"): self.assertTrue((g/there).exists(),there)
        cfg=(N.folder("bot")/"instance.cfg").read_text(); head=cfg.split("[UI]")[0]
        for row in ("name=GTNH Bot","JvmArgs=-Dautoplayer.port=8791","MaxMemAlloc=3072","OverrideJavaArgs=true"): self.assertIn(row,head)
        self.assertNotIn("uuid=abc",cfg); self.assertIn("name=not this",cfg)
        options=(g/"options.txt").read_text()
        for row in ("pauseOnLostFocus:false","key_a:-98:CONTROL","renderDistance:6"): self.assertIn(row,options)
        self.assertIn("enabled=false",(g/"config/defaultserverlist.cfg").read_text())
        self.assertEqual(before,self.snapshot())
    def test_copies_share_with_each_other_never_with_the_installed_game(self):
        self.prepare("server"); self.prepare("bot")
        name="mods/gregtech-5.jar"
        self.assertTrue(os.path.samefile(N.SERVER/name,N.game("bot")/name))
        self.assertFalse(os.path.samefile(self.source/".minecraft"/name,N.SERVER/name))
        self.assertFalse(os.path.samefile(N.SERVER/"mods/autoplayer-0.1.0.jar",N.game("bot")/"mods/autoplayer-0.1.0.jar"))
        self.assertFalse(os.path.samefile(N.SERVER/"config/GregTech/Pollution.cfg",N.game("bot")/"config/GregTech/Pollution.cfg"))
    def test_again_keeps_changes_and_renews_our_mod(self):
        self.prepare("server")
        (N.SERVER/"server.properties").write_text("server-ip=127.0.0.1\nview-distance=5\n"); N.JAR.write_text("bridge 2")
        self.assertEqual([],self.prepare("server"))
        self.assertEqual("5",N.setting("view-distance")); self.assertEqual("bridge 2",(N.SERVER/"mods/autoplayer-0.1.0.jar").read_text())
        self.assertTrue(N.mark("server")["ready"]); self.assertEqual(N.SEED,N.mark("server")["seed"])
    def test_goes_on_after_a_stop(self):
        real,n=N.put,[]
        def broken(*a):
            n.append(1)
            if len(n)>3: raise OSError("disk")
            return real(*a)
        with patch.object(N,"put",broken),self.assertRaises(OSError): self.prepare("bot")
        self.assertFalse(N.mark("bot")["ready"]); self.assertFalse((N.folder("bot")/"instance.cfg").exists())
        self.prepare("bot"); self.assertTrue(N.mark("bot")["ready"])
    def test_refuses_a_folder_of_somebody_else(self):
        (N.folder("bot")).mkdir(parents=True); (N.folder("bot")/"instance.cfg").write_text("mine")
        with self.assertRaises(N.Refused): self.prepare("bot")
        self.assertEqual("mine",(N.folder("bot")/"instance.cfg").read_text())
    def test_never_writes_into_the_installed_game(self):
        for p in (self.source/"x",self.source/".minecraft"/"mods"/"a.jar",N.SERVER/".."/".."/"x",N.PRISM/"accounts.json"):
            with self.assertRaises(N.Refused): N.ours(p)
    def test_missing_piece_is_named_with_its_source(self):
        with patch.object(N,"vanilla",lambda: None),self.assertRaises(N.Refused) as e: self.prepare("server")
        self.assertIn(f"{N.VANILLA[1]}/server.jar (9605030 bytes)",str(e.exception)); self.assertFalse(N.SERVER.exists())
    def test_installed_game_running_or_disk_full(self):
        with patch.object(N,"javas",lambda: [(5,f"javaw.exe -Djava.library.path=C:/P/instances/{N.PACK}/natives")]),self.assertRaises(N.Refused): self.prepare("bot")
        with patch.object(N.shutil,"disk_usage",lambda p: type("D",(),dict(free=2**30))),self.assertRaises(N.Refused): self.prepare("bot")
    def test_light_options(self):
        N.LIGHT.write_text(json.dumps(dict(options=dict(renderDistance=4,fancyGraphics=False),leave_out=["angelica-"],
            configs=[dict(file="config/GregTech/Pollution.cfg",key="other",value=7),dict(file="config/none.cfg",key="a",value=1)])))
        with redirect_stdout(io.StringIO()) as out: self.prepare("bot")
        g=N.game("bot"); options=(g/"options.txt").read_text()
        self.assertIn("renderDistance:4",options); self.assertIn("fancyGraphics:false",options); self.assertIn("pauseOnLostFocus:false",options)
        self.assertFalse((g/"mods/angelica-2.jar").exists()); self.assertIn("I:other=7",(g/"config/GregTech/Pollution.cfg").read_text()); self.assertIn("none.cfg",out.getvalue())
    def test_light_json_and_java_options(self):
        (self.source/".minecraft"/"config"/"o.json").write_text('{"reducer":{"limit":10,"on":false}}')
        N.LIGHT.write_text(json.dumps(dict(jvm=["-Dautoplayer.dark=true"],notes="x",configs=[dict(file="config/o.json",key="reducer.limit",value=30),dict(file="config/o.json",key="reducer.none",value=1)])))
        with redirect_stdout(io.StringIO()) as out: self.prepare("bot")
        self.assertEqual({"reducer":{"limit":30,"on":False}},json.loads((N.game("bot")/"config/o.json").read_text())); self.assertIn("reducer.none",out.getvalue())
        self.assertIn("-Dautoplayer.server=25568 -Dautoplayer.dark=true",(N.folder("bot")/"instance.cfg").read_text())
    def test_the_real_light_file(self):
        with patch.object(N,"LIGHT",Path(N.__file__).parent/"packs"/"gtnh"/"light.json"): real=N.light()
        self.assertEqual({"options","configs","leave_out","jvm"},set(real)); self.assertIn("-Dautoplayer.dark=true",real["jvm"])
    def test_a_new_light_file_is_used_later(self):
        self.prepare("bot"); g=N.game("bot"); self.assertIn("renderDistance:6",(g/"options.txt").read_text())
        N.LIGHT.write_text(json.dumps(dict(options=dict(renderDistance=3),leave_out=["angelica-"]))); self.prepare("bot")
        self.assertIn("renderDistance:3",(g/"options.txt").read_text()); self.assertFalse((g/"mods/angelica-2.jar").exists()); self.assertTrue((g/"mods/gregtech-5.jar").exists())


class TextTest(TestCase):
    def test_setting_must_be_there_once(self):
        self.assertIn("I:other=5",N.set_cfg(CFG,"other","5"))
        for text in ("",CFG+CFG):
            with self.assertRaises(N.Refused): N.set_cfg(text,"other","5")
    def test_manifest_lines_are_joined(self):
        with tempfile.TemporaryDirectory() as t:
            with zipfile.ZipFile(Path(t)/"a.jar","w") as z: z.writestr("META-INF/MANIFEST.MF","Class-Path: libraries/x/lon\r\n g.jar libraries/y.jar mc.jar\r\n")
            self.assertEqual(["libraries/x/long.jar","libraries/y.jar"],N.libraries(Path(t)/"a.jar"))


class LogTest(TestCase):
    def kind(self,line): return (N.sign(line) or (None,))[0]
    def test_signs(self):
        for kind,line in {"done":'[1] [Server thread/INFO]: Done (93.1s)! For help, type "help"',"eula":"[1] [Server thread/INFO]: You need to agree to the EULA in order to run the server.",
                "port":"[1] [Server thread/WARN]: **** FAILED TO BIND TO PORT!","memory":"java.lang.OutOfMemoryError: Java heap space","crash":"---- Minecraft Crash Report ----",
                "bridge":"[1] [Client thread/INFO] [Auto Player/]: Auto Player bridge ready at http://127.0.0.1:8791","ours":"\tat dev.autoplayer.forge.Wire.register(Wire.java:9)",
                "joined":"[1] [Server thread/INFO]: AutoPlayer joined the game","stopping":"[1] [Server thread/INFO]: Stopping server"}.items(): self.assertEqual(kind,self.kind(line),line)
        self.assertEqual(("bridge","http://127.0.0.1:8791"),N.sign("x: Auto Player bridge ready at http://127.0.0.1:8791"))
    def test_chat_and_plain_lines_say_nothing(self):
        for line in ('[1] [Server thread/INFO]: <AutoPlayer> Done (1s)! For help',"[1] [Server thread/INFO]: Preparing spawn area: 12%"): self.assertIsNone(N.sign(line))
    def test_tail(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.log"; tail=N.Tail(p)
            self.assertEqual([],tail.lines())
            p.write_bytes(b"one\r\ntw"); self.assertEqual(["one"],tail.lines())
            with p.open("ab") as f: f.write(b"o\n")
            self.assertEqual(["two"],tail.lines())
            p.write_bytes(b"new\n"); self.assertEqual(["new"],tail.lines())
    def test_crash_report(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"crash-1-server.txt"
            p.write_text("---- Minecraft Crash Report ----\n// Hi\n\nTime: 1\nDescription: Initializing game\n\njava.lang.RuntimeException: outer\n\tat a.B.c(B.java:1)\nCaused by: java.lang.NoSuchMethodError: inner\n"
                "\tat dev.autoplayer.forge.Host.opened(Host.java:3)\n\nA detailed walkthrough of the error\nCaused by: not this\n")
            c=N.crash(p)
            self.assertEqual(("Initializing game","java.lang.NoSuchMethodError: inner",True),(c["what"],c["error"],c["ours"]))


class ProcessTest(TestCase):
    def test_only_our_games_are_meant(self):
        rows=[(1,"java -Dautoplayer.port=8788 -Djava.library.path=C:/x/instances/GregTech Community Pack Modern Bot/natives"),(2,"javaw -Dautoplayer.port=8791 C:/x/instances/Other/natives"),
              (3,"java -Xmx5G -Dautoplayer.bot=AutoPlayer @libraries/win_args.txt nogui")]
        self.assertIsNone(N.own_game("bot",rows)); self.assertIsNone(N.own_server(rows))
        rows+=[(4,"javaw -Dautoplayer.port=8791 -Djava.library.path=C:/x/instances/GTNH Bot/natives"),(5,"java -Dautoplayer.setup=nh-server -jar x nogui")]
        self.assertEqual(4,N.own_game("bot",rows)); self.assertIsNone(N.own_game("worker",rows)); self.assertEqual(5,N.own_server(rows))


class RunTest(Setup):
    def setUp(self):
        super().setUp(); self.prepare("server")
        p=patch.object(N,"JAVA",Path(sys.executable)); p.start(); self.addCleanup(p.stop)
        (self.root/"fake.py").write_text(FAKE)
    def accept(self): (N.SERVER/"eula.txt").write_text("eula=true\n")
    def test_without_eula_nothing_starts_and_nobody_accepts_it(self):
        with patch.object(N.subprocess,"Popen") as popen,self.assertRaises(N.Refused) as e: N.run_server(say=self.said.append)
        popen.assert_not_called(); self.assertIn("EULA",str(e.exception)); self.assertFalse((N.SERVER/"eula.txt").exists())
        (N.SERVER/"eula.txt").write_text("#eula=true\neula=false\n"); self.assertFalse(N.eula())
    def test_reasons_against_a_start(self):
        self.accept(); self.assertEqual([],N.server_ready(4096))
        with patch.object(N,"free_memory",lambda: 7000): self.assertIn("7168",N.server_ready(4096)[0])
        with patch.object(N,"port_open",lambda p: True): self.assertTrue(N.server_ready(4096))
        p=N.SERVER/"server.properties"; p.write_text(p.read_text().replace("127.0.0.1","0.0.0.0")); self.assertIn("127.0.0.1",N.server_ready(4096)[0])
    def test_dry_run_starts_nothing(self):
        with patch.object(N.subprocess,"Popen") as popen: self.assertEqual(0,N.run_server(dry=True,say=self.said.append))
        popen.assert_not_called(); self.assertIn("-Xmx4096M",self.said[-2]); self.assertIn("EULA",self.said[-1])
    def run_fake(self,during):
        self.accept(); out=[]
        with patch.object(N,"server_command",lambda memory: [sys.executable,str(self.root/"fake.py")]):
            t=threading.Thread(target=lambda: out.append(N.run_server(say=self.said.append))); t.start()
            try:
                end=time.time()+20
                while not any("done: 1.234" in s for s in self.said) and time.time()<end: time.sleep(.05)
                during()
            finally: N.write(N.SERVER/"stop.request","")
            t.join(30)
        self.assertFalse(t.is_alive()); return out[0]
    def test_done_backup_and_clean_stop(self):
        def during():
            N.write(N.SERVER/"backup.request","before-nether")
            end=time.time()+10
            while (N.SERVER/"backup.request").exists() and time.time()<end: time.sleep(.05)
        self.assertEqual(0,self.run_fake(during))
        self.assertEqual(["backup start before-nether","stop"],(N.SERVER/"heard.txt").read_text().split("\n")[:2])
        last=json.loads((N.SERVER/"nhworld-state.json").read_text()); self.assertEqual(("stopped",0),(last["phase"],last["code"]))
    def test_a_crash_report_makes_it_fail(self):
        def during():
            p=N.SERVER/"crash-reports"/"crash-1-server.txt"; p.parent.mkdir(); p.write_text("Description: Ticking\n\njava.lang.Error: x\n")
        self.assertEqual(1,self.run_fake(during)); self.assertTrue(any("Ticking" in s for s in self.said))
    def test_backup_names(self):
        with patch.object(N,"port_open",lambda p: True):
            for bad in ("a b","x\nstop","","a;b"):
                with self.assertRaises(N.Refused): N.backup(bad,say=self.said.append)
            N.backup("before-boiler",say=self.said.append)
        self.assertEqual("before-boiler",(N.SERVER/"backup.request").read_text())
    def test_client_needs_the_server_and_memory(self):
        self.prepare("bot")
        with patch.object(N.subprocess,"Popen") as popen,patch.object(N,"LAUNCHER",Path(sys.executable)):
            with self.assertRaises(N.Refused): N.run_client("bot",say=self.said.append)
            popen.assert_not_called()
            with patch.object(N,"port_open",lambda p: p==25568): N.run_client("bot",say=self.said.append)
        self.assertEqual(["--launch","GTNH Bot","--offline","AutoPlayer","--server","127.0.0.1:25568"],popen.call_args[0][0][1:])
    def test_watch(self):
        log=N.SERVER/"nhworld-console.log"; log.write_text('[1] [Server thread/INFO]: Done (3.0s)! For help\n')
        with patch.object(N,"own_server",lambda: 7): self.assertEqual(0,N.watch("server",5,self.said.append,.01))
        log.write_text("java.lang.OutOfMemoryError\n")
        with patch.object(N,"own_server",lambda: 7): self.assertEqual(1,N.watch("server",5,self.said.append,.01))
        with patch.object(N,"own_server",lambda: None): self.assertEqual(2,N.watch("server",0,self.said.append,.01))
    def test_stop_asks_games_first_and_never_forces(self):
        self.prepare("bot"); calls,asked=[],[]
        with patch.object(N,"own_game",lambda who: 11 if who=="bot" else None),patch.object(N,"own_server",lambda: 12),patch.object(N.subprocess,"run",lambda c,**k: calls.append(c)), \
                patch.object(N,"alive",lambda pid: asked.append((pid,(N.game("bot" if pid==11 else "server")/"stop.request").exists())) and False): N.stop(say=self.said.append)
        self.assertEqual([],calls); self.assertEqual([(11,True),(11,False),(12,True),(12,False)],asked); self.assertIn("bot saved",self.said[-2]); self.assertIn("server saved",self.said[-1])
        with patch.object(N,"own_game",lambda who: None),patch.object(N,"own_server",lambda: 12),patch.object(N,"alive",lambda pid: True),self.assertRaises(N.Refused): N.stop(say=self.said.append,wait=0)
        self.assertFalse((N.SERVER/"stop.request").exists())
