from collections import Counter
import io
import json
import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from advisor import Advisor
from planner import FURNACE, Graph
from review import decision, order
from runlog import RunLog, load, summarize
from test_progress import RECIPES, STEEL, PBF


class TestAdvice(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log=RunLog(folder.name,through="steel",port=8788)
        self.log.event("stage",name="bronze machines")
        self.keys=patch.dict(os.environ,DEEPSEEK_API_KEY="mock-private-key")
        self.keys.start()
        self.addCleanup(self.keys.stop)

    def reply(self,answer):
        return patch("urllib.request.urlopen",return_value=io.BytesIO(json.dumps(
            {"choices":[{"message":{"content":json.dumps(answer)}}]}).encode()))

    def test_offline_review_redacts_raw_failure_and_never_moves(self):
        self.log.action("return",{"x":-72,"y":64,"z":18},120,error="private details",halt=False)
        self.log.event("end",result="Stopped. private details")
        rows=load(self.log.path)
        self.assertEqual(decision(rows)["recommendation"],"return_home_in_bounded_legs")
        with self.reply({"choice":1}) as call:
            result=decision(rows,advisor=Advisor("deepseek","test",1))
        self.assertEqual(result["recommendation"],"inspect_escape_route")
        req=call.call_args[0][0]
        self.assertNotIn(b"private details",req.data)
        self.assertNotIn(b"-72",req.data)
        self.assertNotIn(b"mock-private-key",req.data)
        self.assertEqual(json.loads(req.data)["response_format"]["type"],"json_object")

    def test_shadow_and_applying_a_choice_are_distinct(self):
        jobs=[(1,"minecraft:clay_ball",96),(2,"minecraft:oak_log",32)]
        for mode in ("shadow","jobs"):
            advisor=Advisor("deepseek","test",1,mode)
            with self.reply({"choice":1}) as call:
                result=advisor.errands(jobs,dict(target="lv"),self.log)
                self.assertEqual(result,jobs if mode=="shadow" else jobs[::-1])
                self.assertEqual(advisor.errands(jobs,dict(target="mv"),self.log),jobs)
                self.assertEqual(call.call_count,1)
        s=summarize(load(self.log.path))
        self.assertEqual(s["advice"],dict(recommendations=2,disagreements=2,changed_job=1,local=2))

    def test_reject_extra_fields_booleans_out_of_range_and_unfinished_runs(self):
        rows=load(self.log.path)
        with patch("urllib.request.urlopen") as call:
            self.assertEqual(decision(rows,advisor=Advisor("deepseek","test"))["recommendation"],
                             "check_if_runner_is_active")
            call.assert_not_called()
        for reply in ({"choice":True},{"choice":-1},{"choice":2},{"choice":1,"cmd":"mine"}):
            a=Advisor("deepseek","test")
            with self.reply(reply):
                self.assertEqual(a.choose("decide",["first","second"],{}),0)
                self.assertEqual(a.last_source,"fallback")

    def test_planning_excludes_held_stock_and_accounts_for_five_redstone_per_ore(self):
        graph=Graph(dict(recipes=RECIPES))
        plan=order(graph,"minecraft:redstone",12,Counter({"gtceu:raw_redstone":2}),{FURNACE:{}})
        self.assertEqual(plan["raw"],{"minecraft:redstone":2})
        self.assertEqual(plan["jobs"][0]["batches"],2)
        self.assertFalse(plan["build_stations"])
        plan=order(graph,STEEL,3,Counter({STEEL:3}),{})
        self.assertFalse(plan["jobs"])
        self.assertFalse(plan["build_stations"])
        plan=order(graph,STEEL,3,Counter(),{})
        self.assertIn(PBF,plan["build_stations"])
        self.assertIn("gtceu:compressor",plan["build_stations"])
        self.assertEqual(plan["steel_ingots"],3)
