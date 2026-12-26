from argparse import Namespace
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import progress
from runlog import Quiet
from runner import Blocked, Halt
from test_production import Clock


class RetryTests(TestCase):
    def play(self,script,retries=3):
        """Each entry is what one attempt does. A number is how many stages are done before the failure."""
        clock,calls=Clock(),[]
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        class Fake:
            def __init__(self): self.data,self.driver={},Namespace(session="a",remaining=100)
            def notebook(self,stop=None): pass
            def run(self):
                done,error=script[len(calls)]
                calls.append(done)
                self.data["done"]=["x"]*done
                if error: raise error
        args=Namespace(retries=retries,wait=False,limit=100,item=None,through="steel")
        with patch.object(progress,"connect",lambda *a: Fake()),patch.object(progress,"time",clock),\
                contextlib.redirect_stdout(io.StringIO()):
            try: result=progress.play(args,None,"a",Quiet())
            except Blocked as e: result=str(e)
        return len(calls),result

    def test_recovers_and_gives_up(self):
        bad=Blocked("Walk failed")
        self.assertEqual(self.play([(1,bad),(1,bad),(2,None)]),(3,"Completed through steel"))
        self.assertEqual(self.play([(1,bad)]*9),(4,"Walk failed"))
        self.assertEqual(self.play([(1,bad)],retries=0),(1,"Walk failed"))

    def test_progress_earns_new_tries(self):
        bad=Blocked("Walk failed")
        self.assertEqual(self.play([(1,bad)]*3+[(2,bad)]*3+[(3,None)])[0],7)

    def test_one_glitch_does_not_end_the_night(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.play([(1,TypeError("odd")),(2,None)]),(2,"Completed through steel"))
            self.assertEqual(self.play([(1,TypeError("odd")),(1,TypeError("other")),(2,None)]),(3,"Completed through steel"))
            with self.assertRaises(TypeError): self.play([(1,TypeError("odd"))]*2)  # A real mistake shows up again.

    def test_stop_and_world_changes_are_final(self):
        self.assertEqual(self.play([(1,Halt("Stopped or changed world")),(1,None)]),(1,"Stopped or changed world"))


class TestFrozen(__import__("unittest").TestCase):
    def test_a_frozen_game_is_waited_for(self):
        """The computer slept for a moment at one in the morning, and the run was over."""
        import runner
        from types import SimpleNamespace
        from unittest.mock import patch
        for frozen,mode,fails in ((0,"survival",False),(20,"survival",False),(90,"survival",True),(0,"creative",True)):
            with self.subTest(frozen=frozen,mode=mode):
                clock=[1000.0]
                def sleep(n): clock[0]+=n
                snap=lambda: dict(session="a",status="ready",mode=mode,time=(994 if clock[0]<1000+frozen else clock[0])*1000)
                d=runner.Driver.__new__(runner.Driver)
                d.bridge,d.session,d.world=SimpleNamespace(state=snap),"a","w"
                with patch.object(runner.time,"sleep",sleep),patch.object(runner.time,"time",lambda: clock[0]):
                    if fails:
                        with self.assertRaises(runner.Halt): d.state()
                    else: self.assertEqual(d.state()["mode"],"survival")
                    self.assertLessEqual(clock[0],1060)
