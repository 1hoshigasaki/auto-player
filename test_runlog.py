import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import foundry
import progress
import runlog
import runner
import smelting
from runner import Blocked
from test_production import Clock
from test_progress import NEW, START, STEEL, World, Driver, Factory, Graph, Progress, RECIPES, Book


class RunLogTests(TestCase):
    def setUp(self):
        self.folder=TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.clock=Clock()

    def test_time_is_split_into_work_waiting_and_pauses(self):
        log=runlog.RunLog(self.folder.name,self.clock,through="steel")
        def later(seconds): self.clock.now+=seconds
        log.event("stage",name="hand tools")
        later(30)
        log.action("mine",dict(block="gtceu:tin_ore",count=8),30.0,gained={"gtceu:raw_tin":8})
        for _ in range(4):
            later(1)
            log.action("inspect",{},1.0)
        later(56)
        log.action("extract",{},1.0)
        log.event("pause",reason="Game paused")
        later(500)
        log.event("note",text="back")
        later(5)
        log.action("walk",dict(x=1,y=2,z=3),5.0,error="Walk failed",halt=False)
        log.event("done",name="hand tools")
        log.event("end",result="Stopped. Walk failed")
        s=runlog.summarize(runlog.load(log.path))
        self.assertEqual(s["seconds"],595)
        self.assertEqual(s["spent"],{"paused":500,"waiting":55,"mining":30,"travel":5,"checking machines":4,"loading machines":1})
        self.assertEqual(sum(s["spent"].values()),s["seconds"])
        self.assertEqual(s["stages"]["hand tools"],dict(seconds=595,waiting=55,finished=True))
        self.assertEqual(s["mining"]["gtceu:tin_ore"]["gained"],{"gtceu:raw_tin":8})
        self.assertEqual(s["failures"],{"walk: Walk failed":1})
        self.assertEqual(s["longest_waits"],[dict(stage="hand tools",seconds=55,before="extract")])

    def test_cut_off_line_is_ignored(self):
        log=runlog.RunLog(self.folder.name,self.clock)
        with log.path.open("a") as f: f.write('{"t":1,"ki')
        self.assertEqual(len(runlog.load(log.path)),1)
        self.assertIn("still running",runlog.summarize(runlog.load(log.path))["result"])

    def test_rare_target_is_preserved_after_more_than_six_rubble_drops(self):
        log=runlog.RunLog(self.folder.name,self.clock,through="circuit")
        ore="gtceu:deepslate_redstone_ore"
        drops={f"rock{i}":20 for i in range(8)}
        drops["gtceu:raw_redstone"]=1
        log.action("mine",dict(block=ore,count=1),90,gained=drops)
        s=runlog.summarize(runlog.load(log.path))
        self.assertEqual(s["mining"][ore]["gained"]["gtceu:raw_redstone"],1)

    def simulate_return(self,stops,limit=3,reason="Travel or time limit reached",cancel=False):
        # Start, first stop and target from the December 21 redstone trip on the private server.
        world=World(self.clock,START)
        world.pos=[-18,-22,46]
        self.calls=0
        def submit(action,session,**args):
            self.assertEqual(action,"return")
            self.calls+=1
            self.clock.now+=120
            world.pos=stops[self.calls-1]
            world.events[:0]=[dict(time=self.clock.now,text=reason),
                              dict(time=self.clock.now-120,text="Returning to -72 / 64 / 18")]
            if cancel: world.paused=True
        world.submit=submit
        with patch.object(runner,"time",self.clock),contextlib.redirect_stdout(io.StringIO()):
            driver=Driver(world,limit)
            driver.log=runlog.RunLog(self.folder.name,self.clock,through="circuit")
            driver.walk([-72,64,18],recover=True)
            return driver

    def test_successful_return_continues_after_partial_climb(self):
        driver=self.simulate_return([[-91,27,47],[-72,64,18]])
        self.assertEqual(self.calls,2)
        self.assertEqual(driver.remaining,1)
        rows=runlog.load(driver.log.path)
        self.assertTrue(rows[1]["partial"])
        self.assertEqual(runlog.summarize(rows)["spent"]["travel"],240)

    def test_returns_do_not_retry_stalls_pauses_or_other_failures(self):
        for stops,options in (([[-18,-22,46]],{}),([[-91,27,47]],dict(limit=1)),
                              ([[-91,27,47]],dict(cancel=True)),
                              ([[-91,27,47]],dict(reason="Baritone stopped before reaching the target"))):
            with self.assertRaises(Blocked): self.simulate_return(stops,**options)
            self.assertEqual(self.calls,1)
        with self.assertRaises(runner.ReturnLimit):
            self.simulate_return([[-91,27,47],[-91,39,39],[-83,47,34]],limit=10)
        self.assertEqual(self.calls,3)

    def test_whole_simulated_run(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.ExitStack() as stack:
            for module in (runner,progress,smelting,foundry): stack.enter_context(patch.object(module,"time",self.clock))
            world=World(self.clock,START,features=(*NEW,"shaft"))
            driver=Driver(world,4000)
            driver.log=log=runlog.RunLog(self.folder.name,self.clock,through="steel")
            route=Progress(Factory(Graph(dict(recipes=RECIPES)),driver,None,Book(None)),
                           Path(self.folder.name)/"save.json",4,through="steel",kilns=6)
            start=self.clock.now
            route.run()
            with self.assertRaises(Blocked): driver.do("craft",recipe="minecraft:furnace")
            log.event("end",result="Completed")
            s=runlog.summarize(runlog.load(log.path))
            runlog.show(s)
            runlog.timeline(runlog.load(log.path))
        self.assertAlmostEqual(s["seconds"],self.clock.now-start,delta=2)
        self.assertAlmostEqual(sum(s["spent"].values()),s["seconds"],delta=8)
        self.assertTrue(s["stages"]["steel"]["finished"])
        self.assertEqual(sum(v["trips"] for v in s["mining"].values()),len(world.trips))
        # A full chest may refuse an item, and a spot for a new block may be taken. Both try the next one. Nothing else may fail.
        self.assertEqual({k.split(":")[0]:n for k,n in s["failures"].items() if k!="insert: Port refused transfer" and not k.startswith("place:")},{"craft":1})
        self.assertGreater(world.bag[STEEL],3)
        self.assertIn("Longest waits",out.getvalue())
