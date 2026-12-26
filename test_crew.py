"""A lead writes a board, a worker takes tasks from it and brings the result to its crates."""
from collections import Counter
import json
from types import SimpleNamespace
from unittest.mock import patch

import crew
import depot
import test_progress
from desk import Desk, LEAD
from office import Office, PERSON
from planner import BENCH, FURNACE, Factory, Graph
from progress import PBF
from quests import Book
from runner import Blocked, Driver, Left
from test_depot import BOX, Hall, Route
from test_progress import FULL_SET, RECIPES, START

HAMMER="gtceu:iron_mining_hammer"


class TestCrew(Route):
    def crewed(self):
        self.clock.now+=10000
        bag={**START,"minecraft:iron_pickaxe":1,BENCH:2,FURNACE:13,depot.CRATE:6,BOX:len(depot.BOXES),HAMMER:5,"minecraft:iron_shovel":2}
        world=Hall(self.clock,bag,features=[*FULL_SET])
        world.blocks[1,64,0]="minecraft:chest"
        world.chests[1,64,0]=Counter()
        lead=self.open(world)
        lead.keep(home=[0,64,0],chest=[1,64,0],stored={},platform=dict(corner=[20,63,0],size=16,done=True),
                  stations={"gtceu:compressor":dict(block="gtceu:lp_steam_compressor",pos=[0,65,1],own=True)})
        lead.factory.home=[0,64,0]
        lead.depot.save(drawer=BOX)
        lead.depot.build()
        other=Hall(self.clock,{},features=[*FULL_SET,"single"])
        other.blocks,other.boxes,other.chests,other.furnaces=world.blocks,world.boxes,world.chests,world.furnaces
        lead.factory.shovel="minecraft:iron_shovel"
        worker=crew.Worker(Factory(Graph(dict(recipes=RECIPES)),Driver(other,4000),None,Book(None)),self.save,"1",through="steel")
        return world,lead,other,worker

    def setUp(self):
        super().setUp()
        p=patch.object(crew,"time",self.clock)
        p.start()
        self.addCleanup(p.stop)

    def test_a_task_from_the_board_ends_in_storage(self):
        world,lead,other,worker=self.crewed()
        self.assertFalse(lead.crew.active())
        lead.crew.serve()
        self.assertEqual(lead.crew.crates(),[])  # Nothing changes without a worker.
        worker.keep(seen=self.clock.time())
        lead.factory.outlook.clear()
        lead.factory.outlook["minecraft:copper_ingot"]=300
        worker.turn({"mine":worker.mine})
        self.assertEqual(worker.data["wants"],dict(id=1,items={"hammer":4,"shovel":1}))
        # Two of the five hammers in the bag of the lead are its own, the others go along. It once kept seven, and nothing fitted in any more.
        with patch.object(lead.factory,"ensure",lambda item,n=1,*a: world.bag.update({item:max(0,n-world.bag[item])})):
            lead.crew.serve()
            lead.crew.serve()
        self.assertEqual((len(lead.crew.crates()),world.bag[HAMMER]),(2,2))
        self.assertEqual(lead.data["crew"]["tasks"][0]["item"],"minecraft:copper_ingot")
        self.assertFalse(lead.factory.helped("minecraft:copper_ingot"))
        asked=[]
        mine=lambda task: asked.append(worker.data["wants"]) or worker.mine(task)
        worker.turn({"mine":mine})
        self.assertEqual(asked,[dict(id=2,items={"hammer":4,"shovel":1})])  # The next set, before it leaves.
        self.assertEqual((other.bag[HAMMER],other.bag["minecraft:raw_copper"]),(4,0))
        brought=worker.data["delivered"]
        self.assertGreater(brought["minecraft:raw_copper"],100)
        self.assertTrue(lead.factory.helped("minecraft:raw_copper"))
        lead.crew.sync()
        lead.crew.sync()  # Once only.
        self.assertEqual(lead.data["stored"]["minecraft:raw_copper"],brought["minecraft:raw_copper"])
        self.assertLess(lead.factory.outlook["minecraft:copper_ingot"],200)
        had=world.bag["minecraft:raw_copper"]
        lead.fetch("minecraft:raw_copper",70)
        self.assertEqual(world.bag["minecraft:raw_copper"]-had,70)
        lead.keep(uncounted=True)
        lead.recount()
        lead.crew.sync()
        self.assertEqual(lead.data["stored"]["minecraft:raw_copper"],brought["minecraft:raw_copper"]-70)

    def test_tools_are_made_during_a_wait(self):
        """The worker stood still for nine minutes because the lead only looked after it between two parts of its job."""
        world,lead,other,worker=self.crewed()
        worker.keep(seen=self.clock.time())
        lead.crew.crate(1)
        worker.keep(wants=dict(id=1,items={"hammer":2}))
        self.assertEqual(lead.crew.waiting(),[("1",dict(id=1,items={"hammer":2}))])
        seen=[]
        def make(item,n=1,*a):
            seen.append(lead.factory.local)
            world.bag[item]=max(world.bag[item],n)
        with patch.object(lead.factory,"ensure",make):
            lead.factory.running={"gtceu:bender":7}
            lead.errand("g:something",20)
            self.assertEqual(seen,[])  # The bender is taken.
            lead.factory.running={}
            self.assertTrue(lead.errand("g:something",20))
        self.assertEqual((seen,lead.factory.local,lead.crew.waiting()),([True],False,[]))
        self.assertEqual(world.boxes[tuple(lead.crew.crates()[0])][HAMMER],2)

    def test_a_wait_in_between_does_not_raise_the_number_of_tools(self):
        """Every wait ended the job halfway, and the next one asked for four hammers on top of those already made."""
        world,lead,other,worker=self.crewed()
        worker.keep(seen=self.clock.time())
        lead.crew.crate(1)
        world.bag[HAMMER]=1
        worker.keep(wants=dict(id=1,items={"hammer":4}))
        goals=[]
        def make(item,n=1,*a):
            goals.append(n)
            world.bag[item]=min(n,world.bag[item]+2)
            if world.bag[item]<n: raise Left(dict(target=item))
        with patch.object(lead.factory,"ensure",make):
            for _ in range(5):
                if lead.crew.waiting(): lead.crew.between()
        self.assertEqual((goals,lead.crew.waiting()),([5,5],[]))
        self.assertEqual((world.bag[HAMMER],world.boxes[tuple(lead.crew.crates()[0])][HAMMER]),(1,4))

    def test_a_full_crate_is_no_reason_to_wait(self):
        """The first crate was full of ore, so the tools did not fit and the order was put off."""
        world,lead,other,worker=self.crewed()
        worker.keep(seen=self.clock.time())
        lead.crew.crate(2)
        first,second=map(tuple,lead.crew.crates())
        transfer=lead.driver.transfer
        def full(action,pos,*a,**k):
            if tuple(pos)==first and action=="insert": raise Blocked("Port refused transfer")
            return transfer(action,pos,*a,**k)
        world.bag[HAMMER]=2
        with patch.object(lead.driver,"transfer",full): lead.crew.stow(HAMMER)
        self.assertEqual((world.boxes[second][HAMMER],world.bag[HAMMER]),(1,1))
        with patch.object(lead.driver,"transfer",side_effect=Blocked("Port refused transfer")),self.assertRaises(Blocked): lead.crew.stow(HAMMER)
        port=worker.driver.port
        def only_second(action,pos,*a,**k):
            if tuple(pos)==first and action=="insert": raise Blocked("Port refused transfer")
            return port(action,pos,*a,**k)
        other.bag["minecraft:raw_copper"]=64
        with patch.object(worker.driver,"port",only_second): worker.deliver()
        self.assertEqual(worker.data["tight"],2)
        with patch.object(lead.crew,"board",lambda: None),patch.object(lead.crew,"waiting",lambda: []),patch.object(lead.crew,"crate") as crate: lead.crew.serve()
        self.assertEqual([c.args[0] for c in crate.call_args_list],[1,3])

    def test_surplus_ore_is_pressed_before_it_goes_into_the_crates(self):
        """4000 graphite filled a quarter of all crates, and nobody could unload."""
        world,lead,other,worker=self.crewed()
        worker.keep(seen=self.clock.time())
        lead.crew.crate(2)
        raw,block="gtceu:raw_graphite","gtceu:raw_graphite_block"
        other.bag[raw],other.bag["minecraft:raw_copper"]=100,64
        do=worker.driver.do
        def craft(action,**a):
            if action!="craft": return do(action,**a)
            self.assertLessEqual(a["count"],7)
            other.bag[raw]-=9*a["count"]
            other.bag[block]+=a["count"]
        with patch.object(worker,"presses",lambda: {raw:"press"}),patch.object(worker.driver,"do",craft): worker.deliver()
        gave=worker.data["delivered"]
        self.assertEqual((gave[raw],gave[block],gave["minecraft:raw_copper"]),(1,11,64))

    def test_the_stock_grows_when_nothing_is_missing(self):
        """The board was empty and the worker stood beside the lead."""
        world,lead,other,worker=self.crewed()
        lead.factory.outlook.clear()
        level=[1]
        with patch.object(lead.crew,"have",lambda key,owned: level[0]*crew.STOCK.get(key,0)):
            for level[0],empty in ((1,False),(2,False),(4,True)):
                lead.crew.board()
                tasks=lead.data["crew"]["tasks"]
                self.assertEqual(not tasks,empty)
                for t in tasks: self.assertEqual(t["count"],max(crew.FEW,level[0]*crew.STOCK[t["item"]]))

    def test_new_tools_come_before_the_grave(self):
        """Without a shovel the worker could not dig its way to the grave under water."""
        world,lead,other,worker=self.crewed()
        order=[]
        with patch.object(worker,"deliver",lambda: order.append("deliver")),patch.object(worker,"rest",lambda why: order.append(why)), \
             patch.object(worker,"exhume",lambda: order.append("grave")),patch.object(worker,"choose",lambda kinds: None):
            for ready in (False,True):
                with patch.object(worker,"equipped",lambda: ready): worker.turn({})
        self.assertEqual(order,["deliver","Waiting for tools","deliver","grave","Nothing on the board"])

    def test_a_delivery_changes_the_board_at_once(self):
        _,lead,_,worker=self.crewed()
        lead.crew.save(at=self.clock.time()-100,tasks=[])
        with patch.object(lead.crew,"board") as board:
            worker.keep(delivered={"minecraft:coal":640})
            lead.crew.sync()
            lead.crew.sync()
        board.assert_called_once()

    def test_choice(self):
        _,lead,_,worker=self.crewed()
        kinds={"mine":None}
        lead.crew.save(at=self.clock.time(),tasks=[dict(kind="cook",item="a",count=1),dict(kind="mine",item="b",count=9),dict(kind="mine",item="c",count=9)])
        self.assertEqual(worker.choose(kinds)["item"],"b")  # The first one of a kind that it knows.
        worker.keep(lately={"b":self.clock.time()+5})
        self.assertEqual(worker.choose(kinds)["item"],"b")  # Only begun.
        worker.keep(brought={"b":self.clock.time()+5})
        self.assertEqual(worker.choose(kinds)["item"],"c")  # The board does not know yet that b was done.
        crew.write(self.save.with_name("progress.worker-2.json"),dict(seen=self.clock.time(),task=dict(kind="mine",item="c",count=9)))
        self.assertIsNone(worker.choose(kinds))  # Only what it just brought. It waits for the new board.
        worker.keep(brought={"b":self.clock.time()-200})
        lead.crew.save(at=self.clock.time()-300)
        self.assertEqual(worker.choose(kinds)["item"],"b")  # None came.
        crew.write(crew.orders(self.save),dict(next=4,tasks=[dict(id=4,kind="mine",item="d",count=50)]))
        self.assertEqual(worker.choose(kinds)["item"],"d")  # By hand comes first.
        worker.report(worker.choose(kinds),20)
        self.assertEqual(worker.choose(kinds)["count"],30)
        worker.report(worker.choose(kinds),30)
        self.assertEqual(json.loads(crew.orders(self.save).read_text())["tasks"],[])

    def test_a_person_comes_before_the_board(self):
        world,lead,other,worker=self.crewed()
        office=Office(":memory:")
        worker.log=SimpleNamespace(desk=Desk("Worker-1",LEAD,can=["mine"],office=office,clock=self.clock),event=lambda *a,**k: None)
        lead.keep(crew=dict(tasks=[dict(kind="mine",item="minecraft:iron_ingot",count=64)],at=0))
        n=office.assign(PERSON,"Mine 200 copper","mine",dict(item="copper",count=200))
        task=worker.choose({"mine":worker.mine})
        self.assertEqual((task["office"],task["item"],task["count"]),(n,"minecraft:copper_ingot",200))
        worker.log.desk.begin(task)
        worker.settle(task,150,Counter({"minecraft:raw_copper":150}))
        self.assertEqual(worker.choose({"mine":worker.mine})["count"],50)
        worker.log.desk.begin(task)
        worker.settle(worker.choose({"mine":worker.mine}),60,Counter({"minecraft:raw_copper":60}))
        self.assertEqual((office.task(n)["state"],worker.choose({"mine":worker.mine})["item"]),("done","minecraft:iron_ingot"))
