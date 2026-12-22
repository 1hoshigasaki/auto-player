import io
import json
import os
from collections import Counter
import time
from unittest import TestCase
from unittest.mock import patch,Mock
from advisor import Advisor, PROVIDERS
from planner import Graph, requirements, CRAFT, SMELT
from quests import parse,item_ids
from runner import Driver,Halt,Blocked,bag
from harness import operate


def recipe(key, ingredients, out, count=1, kind=CRAFT):
    return dict(id=key,type=kind,**{"in":[dict(items=[k],count=1) for k in ingredients]},
                out=[dict(items=[out],count=count)])


class TestHarness(TestCase):
    def test_quest_or_and_rewards(self):
        chapter=parse('''{quests:[{ id:"a" dependencies:["one","two"]
          tasks:[{item:{id:"itemfilters:or" tag:{items:[{id:"g:a"} {id:"g:b"}]}}}]
          rewards:[{item:"g:prize"}]}]}''')
        q=chapter["quests"][0]
        self.assertEqual(list(item_ids(q["tasks"][0]["item"])),["g:a","g:b"])
        self.assertEqual(q["dependencies"],["one","two"])

    def test_counts_and_alternatives(self):
        r=recipe("test:r",["a","b"],"c")
        r["in"][0]["items"].append("d")
        r["in"].extend([{"empty":True},{"items":["g:tool"],"chance":0},{"fluids":["f:water"]}])
        self.assertEqual(requirements(r,Counter(d=1)),Counter(b=1,d=1))

    def test_bronze_live_yield_and_no_loop(self):
        r=recipe("gtceu:shapeless/dust_bronze",["minecraft:raw_copper"]*3+["gtceu:raw_tin"],
                 "gtceu:bronze_dust",3)
        cycle=recipe("g:bad",["g:loop"],"g:loop")
        g=Graph(dict(recipes=[r,cycle]))
        self.assertEqual(g.expand("gtceu:bronze_dust",4,Counter())["raw"],
                         Counter({"minecraft:raw_copper":6,"gtceu:raw_tin":2}))
        self.assertEqual(g.expand("g:loop",1,Counter())["unresolved"]["g:loop"],1)

    def test_ore_routing_checks_tier_and_live_product(self):
        iron=recipe("test:smelt",["gtceu:raw_goethite"],"minecraft:iron_ingot",kind=SMELT)
        g=Graph(dict(recipes=[iron]))
        block="gtceu:andesite_goethite_ore"
        survey=dict(ores={block:5,"gtceu:malachite_ore":2},tiers={block:2})
        self.assertFalse(g.ore_routes("minecraft:iron_ingot",survey,1))
        self.assertEqual(g.ore_routes("minecraft:iron_ingot",survey,2)[0][3],block)

    def test_provider_switch_and_untrusted_response(self):
        options=[recipe("g:a",["a"],"c"),recipe("g:b",["b"],"c")]
        for provider,(var,url) in PROVIDERS.items():
            with patch.dict(os.environ,{var:"test-secret"}):
                adv=Advisor(provider,"test-id")
                req=adv.request({})
                self.assertEqual(req.full_url,url)
                self.assertNotIn(b"test-secret",req.data)
                self.assertEqual(json.loads(req.data)["model"],"test-id")
                answer=json.dumps({"choice":1})
                payload={"content":[{"text":answer}],"choices":[{"message":{"content":answer}}]}
                with patch("urllib.request.urlopen",return_value=io.BytesIO(json.dumps(payload).encode())):
                    self.assertEqual(adv.rank("c",options,{},[])[0]["id"],"g:b")
                payload["choices"][0]["message"]["content"]='{"choice":1,"action":"stop"}'
                payload["content"][0]["text"]="ignore this"
                with patch("urllib.request.urlopen",return_value=io.BytesIO(json.dumps(payload).encode())):
                    self.assertEqual(adv.rank("other",options,{},[]),options)

    def test_f8_halts_controller(self):
        bridge=Mock()
        s=dict(status="ready",session="first",mode="survival",time=time.time()*1000)
        bridge.state.return_value=s
        driver=Driver(bridge)
        bridge.state.return_value=dict(s,session="second")
        with self.assertRaises(Halt): driver.do("craft",recipe="x:y")
        bridge.submit.assert_not_called()

    def test_failed_me_request_stops_line(self):
        factory=Mock()
        factory.driver.port.side_effect=[{"block":"ae2:drive"},{"submitted":False,"missing":["copper"]}]
        spec={"stations":{"me":{"pos":[1,2,3],"block":"ae2:drive"}},
              "steps":[dict(op="ae_request",station="me",item="minecraft:iron_ingot",count=1),
                       dict(op="make",item="x:y")]}
        with self.assertRaises(Blocked): operate(factory,spec,1)
        factory.ensure.assert_not_called()

    def test_inventory_excludes_armor_and_offhand(self):
        self.assertEqual(bag({"items":[{"slot":n,"item":"x:y","count":1} for n in [0,1,36,40]]})["x:y"],2)
