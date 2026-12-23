"""The queue of building projects, by tier. The end goal comes last and every task names what has to stand before it.

The local order is the order of this list. A model may only choose which of the tasks that are ready comes next.
"""
from collections import Counter

import lines
import works
from runner import Blocked

ME={"ae2:energy_acceptor":1,"ae2:controller":1,"ae2:drive":1,"ae2:item_storage_cell_1k":1}
SOURCES={"gtceu:creosote_bucket","minecraft:water_bucket"}  # Delivered by a supplier, not by a recipe.


class Agenda:
    def __init__(self,route):
        self.route=route
        self.order=[]

    def tasks(self):
        r,w=self.route,self.route.works
        yield dict(name="platform home",tier="lv",after=[],done=r.depot.done,work=r.depot.build,
                   why="storage with drawers, workbench and furnaces next to the machines, so the walks to the lawn end")
        if "unbuild" in r.driver.features:
            yield dict(name="blast furnace quad",tier="lv",after=["platform home"],done=r.bank.done,work=r.bank.build,
                       why="four stacks of steel at a time instead of two, right next to the machines")
        yield dict(name="coke oven",tier="lv",after=[],done=r.oven.ready,work=r.oven.build,why="coke halves the coal for steel, creosote makes treated wood")
        for name,done,work in w.stages():
            yield dict(name=name,tier="lv",after={"pump":["coke oven","blast furnace strip"],"large boiler":["pump"],"turbines":["large boiler"],
                "blast furnace power":["turbines"],"steam grinder":["large boiler","turbines"],"steam oven":["steam grinder"]}.get(name,[]),done=done,work=work,
                why={"blast furnace strip":"floor for the line of the electric blast furnace","pump":"water without buckets",
                     "large boiler":"steam for four turbines","turbines":"128 EU per tick right at the blast furnace",
                     "blast furnace power":"the way to aluminium and MV",
                     "steam grinder":"eight dusts at a time for circuits and firebricks, never for ore",
                     "steam oven":"smelts as much as five furnaces beside the ones there are"}[name])
        yield dict(name="ae2 network",tier="lv",after=["blast furnace power"],done=lambda: "network" in r.plant.data,work=r.plant.network,
                   why="one place for everything instead of chests",block=lambda: self.missing(ME))
        yield dict(name="more ME storage",tier="lv",after=["ae2 network"],done=lambda: (r.plant.storage_left() or 1)>.2,work=r.plant.more_storage,
                   why="less than a fifth of the storage is free",block=lambda: self.missing({"ae2:item_storage_cell_1k":1}))
        for kind,block in lines.LATER.items():
            yield dict(name=block.split(":")[1],tier="lv",after=[],done=lambda k=kind: r.plant.ready(k),work=lambda k=kind,b=block: r.plant.add_machine(k,b),
                       why="circuits for a fraction of the material, 256 at a time",block=lambda b=block: self.missing({b:1}))
        yield dict(name="second blast furnace",tier="mv",after=["blast furnace power"],done=lambda: False,work=None,
                   why="one for steel and one for everything else, with shared walls",
                   block=lambda: "the first one does all metals by hand until there is power for two and autocrafting")
        yield dict(name="ore miners",tier="lv",after=[],done=lambda: False,work=None,why="ore without trips, collected in rounds",
                   block=lambda: "no oil yet for their drilling fluid")
        yield dict(name="shaped extruders",tier="hv",after=["ae2 network"],done=lambda: False,work=None,
                   why="with autocrafting every extruder keeps one mold, so patterns never wait for a mold change",
                   block=lambda: f"no autocrafting before interfaces. {len(self.shapes())} machines, one for each of "+", ".join(self.shapes()[:6]))

    def shapes(self,kind="gtceu:extruder"):
        """Molds of one machine type, the most used ones first. Autocrafting wants a machine for each."""
        count=Counter(p["items"][0] for r in self.route.factory.graph.by_id.values() if r["type"]==kind
                      for p in r["in"] if p.get("chance")==0 and p.get("items"))
        return [i.split(":")[1].removesuffix("_extruder_mold") for i,_ in count.most_common() if i.endswith("_mold")]

    def missing(self,goals):
        f=self.route.factory
        stations={**f.stations,works.EBF:dict(electric=True,volts=works.POWER)}
        plan=f.graph.expand(goals,1,self.route.owned(),stations,limit=900)
        gaps=[k for k in plan["unresolved"] if k not in SOURCES and k not in f.suppliers]
        lacking=[s for s in plan["stations"] if s not in stations and not s.startswith("minecraft:")]
        if gaps or lacking: return "no route yet for "+", ".join([k.split(":")[1] for k in (*gaps,*lacking)][:6])

    def plan(self):
        """Fix the order for this run."""
        open_,self.order,waiting={},[],{}
        for t in self.tasks():
            if t["done"](): continue
            reason=t.get("block",lambda: None)()
            if reason: waiting[t["name"]]=reason
            else: open_[t["name"]]=t
        while open_:
            ready=[t for t in open_.values() if not any(a in open_ or a in waiting for a in t["after"])]
            if not ready: break
            name=self.route.chief.pick("Which project to build next",[(t["name"],f"{t['name']} ({t['tier']}), {t['why']}") for t in ready],
                                       dict(queued=self.order,waiting=list(waiting)))
            self.order.append(name)
            del open_[name]
        self.route.keep(queue=dict(order=self.order,waiting=waiting))
        if self.order or waiting: print("Queue",", ".join(self.order) or "empty","· waiting",", ".join(waiting) or "nothing",flush=True)

    def anchors(self):
        """Chunks with something of the base in them, the fullest first."""
        from atlas import picture
        places=picture(self.route)[0]
        return [list(c) for c,_ in Counter((p[0][0]//16,p[0][2]//16) for p in places if "torch" not in p[1]).most_common()]

    def anchored(self):
        """Machines stop when nobody is near, so the chunks of the base are kept loaded with FTB Chunks."""
        kept=self.route.data.get("kept",{})
        return len(kept.get("chunks",[]))>=kept.get("most",25) or all(c in kept.get("chunks",[]) for c in self.anchors())

    def anchor(self):
        kept=self.route.data.get("kept",{}).get("chunks",[])
        most=25
        for c in self.anchors():
            if c in kept: continue
            if len(kept)>=most: break
            result=self.route.driver.do("anchor",x=c[0]*16+8,z=c[1]*16+8)
            most=result["most"]
            if result["problem"]:
                print("Chunk",c,"does not stay loaded.",result["problem"],flush=True)
                break
            kept=[*kept,c]
            self.route.keep(kept=dict(chunks=kept,most=most))
        self.route.keep(kept=dict(chunks=kept,most=min(most,len(kept))))
        self.route.atlas.gauge("chunks that stay loaded",len(kept),"chunks")

    def stages(self):
        tasks={t["name"]:t for t in self.tasks()}
        names=self.order or [n for n in self.route.data.get("queue",{}).get("order",[]) if n in tasks] or [n for n,t in tasks.items() if t["work"] and "block" not in t]
        for n in dict.fromkeys(names):
            if tasks[n]["work"]: yield n,tasks[n]["done"],tasks[n]["work"]
