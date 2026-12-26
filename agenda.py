"""The queue of building projects, by tier. The end goal comes last and every task names what has to stand before it.

The local order is the order of this list. A model may only choose which of the tasks that are ready comes next.
"""
from collections import Counter

import lines
import works
import os
from runner import Blocked

PACK=os.getenv("AUTO_PLAYER_PACK") or "community-modern"  # Whose checklists count.
EARLY=("blast furnace strip","steam oven","lv_alloy_smelter")  # Projects to build before the rest of the LV machines.
WHY={"steam grinder":"the four boilers have just enough steam for the oven"}  # High pressure boilers, not the large one.
ME={"ae2:energy_acceptor":1,"ae2:controller":1,"ae2:drive":1,"ae2:item_storage_cell_1k":1}
SOURCES={"gtceu:creosote_bucket","minecraft:water_bucket"}  # Delivered by a supplier, not by a recipe.


CLEAN=("row turbines","naphtha washer","naphtha cables","naphtha generators","furnace cables","closer generators","hatch cables","old steam line","row generators")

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
            yield dict(name=name,tier="hv" if name in works.LATE else "mv" if name in ("oil turbines",*CLEAN) else "lv",after={"oil turbines":["blast furnace power"],"boiler field":["blast furnace strip"],"water line":["boiler field"],"turbines":["boiler field"],
                "blast furnace power":["turbines"],"steam grinder":["steam oven"],"steam oven":["blast furnace strip"],"naphtha washer":["oil power"],"row turbines":["oil power"],"naphtha cables":["naphtha washer"],"naphtha generators":["naphtha cables","row turbines"],"furnace cables":["naphtha generators"],"closer generators":["furnace cables"],"hatch cables":["closer generators"],"old steam line":["closer generators"],"row generators":["naphtha generators"],"tall cables":["tall row"],"strong furnace":["mv_laser_engraver","mv_assembler","mv_cutter"],**{n:["tall row" if works.TALL[k][1]<works.FIRST_CABLES else "tall cables"] for n,k in works.LATE.items() if k},"mv_cutter":["mv_mixer","mv_electrolyzer"],"mv_laser_engraver":["mv_sifter","mv_ore_washer"],"steam drum":["steam oven"],"hot coils":["strong furnace","mv_chemical_bath"]}.get(name,[]),done=done,work=work,block=lambda n=name: self.before_oil() if n=="oil turbines" else None if n=="old steam line" and w.done("closer generators") else "comes right after the first oil" if n in CLEAN else (None if r.beyond("mv") else "only for HV") if n in works.LATE else WHY.get(n),
                why={"blast furnace strip":"floor for the steam oven and the electric blast furnace","boiler field":"240 mB of steam a tick for the electric blast furnace",
                     "water line":"water for the boiler field without 115 buckets an hour",
                     "turbines":"128 EU per tick right at the blast furnace",
                     "blast furnace power":"the way to aluminium and MV",
                     "oil turbines":"a bucket of oil as naphtha is worth 8 coal in a boiler, and nobody has to carry it to sixteen of them",
                     "naphtha washer":"without sulfur a drum of naphtha gives eight times the power",
                     "naphtha cables":"washer and distillery together burned the thin cable between them",
                     "naphtha generators":"clean naphtha burns in nothing else",
                     "furnace cables":"the generators only reach one of the two energy hatches",
                     "closer generators":"every block of cable costs a volt, and most recipes of the furnace take all of the power",
                     "hatch cables":"the generators at their new place burned the thin cable of the second hatch",
                     "old steam line":"60 buckets of naphtha lie in the pipes to the cold boilers",
                     "row turbines":"the six boilers of the machine row burn 420 coal an hour, and the veins near the base are empty",
                     "row generators":"eight times the power from the same oil",
                     "tall row":"power for machines that take more than 32 volts",
                     "steam drum":"steam to crack naphtha with","mv_chemical_reactor":"plastic out of naphtha and oxygen","mv_distillery":"ethylene for plastic",
                     "mv_chemical_bath":"silicon leaves the blast furnace too hot","mv_arc_furnace":"annealed copper for the circuits",
                     "tall cables":"more room at that line","hot coils":"silicon for transistors needs 2273 degrees and the coils of the furnace end at 1800","strong furnace":"stainless steel takes 480 EU a tick",
                     "mv_lathe":"lenses out of plates of gem","mv_cutter":"wafers and chips","mv_sifter":"a flawless emerald for the laser engraver",
                     "mv_ore_washer":"clean emerald ore for the sifter","mv_laser_engraver":"chips for the hatches and circuits of the next tier","mv_assembler":"coils and transistors take 120 EU a tick",
                     "mv_mixer":"stainless steel dust takes 120 EU a tick","mv_electrolyzer":"chromium from rubies takes 60 EU a tick",
                     "steam grinder":"eight dusts at a time for circuits and firebricks, never for ore",
                     "steam oven":"smelts as much as five furnaces from a full crate, without anyone near"}[name])
        if "unbuild" in r.driver.features:
            yield dict(name="second turbine",tier="lv",after=["blast furnace power"],done=lambda: r.plant.data.get("second",False),work=r.plant.build_second,
                       why="the machine row has power for one machine at a time, and everything else waits for it")
        yield dict(name="ae2 network",tier="lv",after=["blast furnace power"],done=lambda: "network" in r.plant.data,work=r.plant.network,
                   why="one place for everything instead of chests",block=lambda: self.missing(ME))
        yield dict(name="more ME storage",tier="lv",after=["ae2 network"],done=lambda: (r.plant.storage_left() or 1)>.2,work=r.plant.more_storage,
                   why="less than a fifth of the storage is free",block=lambda: self.missing({"ae2:item_storage_cell_1k":1}))
        for kind,block in lines.LATER.items():
            yield dict(name=block.split(":")[1],tier="lv",after=["steam oven"] if kind=="gtceu:alloy_smelter" else [],done=lambda k=kind: r.plant.ready(k),work=lambda k=kind,b=block: r.plant.add_machine(k,b),
                       why="rubber, invar and cupronickel in 20 minutes instead of three hours. Bronze stays with the steam oven" if kind=="gtceu:alloy_smelter" else "circuits for a fraction of the material, 256 at a time",block=lambda b=block: self.missing({b:1}))
        for kind,block in lines.FOR_MV.items():
            yield dict(name=block.split(":")[1],tier="mv",after=["blast furnace power"],done=lambda k=kind: r.plant.ready(k),work=lambda k=kind,b=block: r.plant.add_machine(k,b),
                       why="diodes for MV circuits",block=lambda: None if r.beyond("lv") else "only for MV")
        yield dict(name="second blast furnace",tier="mv",after=["blast furnace power"],done=lambda: False,work=None,
                   why="one for steel and one for everything else, with shared walls",
                   block=lambda: "the first one does all metals by hand until there is power for two and autocrafting")
        yield dict(name="oil power",tier="mv",after=["oil turbines"],done=r.oil.done,work=r.oil.work,
                   why="five drums from one trip carry the blast furnace for a day",block=self.before_oil)
        posts=r.outposts
        yield dict(name="ore miners",tier="lv",after=[],done=posts.ready,work=posts.build,why="One to begin with. It digs one chunk, 860 ores at the first place, so the next ones should be of a higher tier with a wider reach",fills=("lv/miner",),
                   block=lambda: None if posts.able() else "their generators need clean naphtha")
        yield dict(name="fuel for the miners",tier="lv",after=[],done=lambda: not posts.thirsty(),work=posts.refuel,why="a miner without power brings nothing",fills=("lv/miner",))
        yield dict(name="shaped extruders",tier="hv",after=["ae2 network"],done=lambda: False,work=None,
                   why="with autocrafting every extruder keeps one mold, so patterns never wait for a mold change",
                   block=lambda: f"no autocrafting before interfaces. {len(self.shapes())} machines, one for each of "+", ".join(self.shapes()[:6]))

    def before_oil(self):
        """User: oil comes after the MV circuits and the circuit assembler."""
        r=self.route
        if not r.beyond("lv"): return "only for MV"
        if "well" not in r.driver.features: return "the mod in the game cannot look for oil yet"
        if not r.plant.ready("gtceu:circuit_assembler"): return "comes after the MV circuits and the circuit assembler"
        return "comes right after the MV circuits"  # As a stage of its own.

    def shapes(self,kind="gtceu:extruder"):
        """Molds of one machine type, the most used ones first. Autocrafting wants a machine for each."""
        count=Counter(p["items"][0] for r in self.route.factory.graph.by_id.values() if r["type"]==kind
                      for p in r["in"] if p.get("chance")==0 and p.get("items"))
        return [i.split(":")[1].removesuffix("_extruder_mold") for i,_ in count.most_common() if i.endswith("_mold")]

    def missing(self,goals):
        f=self.route.factory
        stations={**f.stations,works.EBF:dict(electric=True,volts=works.POWER,heat=works.DEGREES["cupronickel"])}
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
        missing=self.lacks()
        while open_:
            ready=[t for t in open_.values() if not any(a in open_ or a in waiting for a in t["after"])]
            if not ready: break
            ready.sort(key=lambda t: not set(t.get("fills",()))&missing)  # User rule: what the age still lacks comes before the way to the next one.
            name=self.route.chief.pick("Which project to build next",[(t["name"],f"{t['name']} ({t['tier']}), {t['why']}") for t in ready],
                                       dict(queued=self.order,waiting=list(waiting)))
            self.order.append(name)
            del open_[name]
        self.route.keep(queue=dict(order=self.order,waiting=waiting))
        if self.order or waiting: print("Queue",", ".join(self.order) or "empty","· waiting",", ".join(waiting) or "nothing",flush=True)

    def lacks(self):
        """What the checklists of the ages until now ask for and the base does not have. It is said in the chat, also when nothing can build it yet."""
        import library
        r=self.route
        ages=library.profile(PACK)["ages"]
        try:
            now="mv" if r.beyond("lv") and r.plant.ready("gtceu:circuit_assembler") else "lv"
            have=Counter(library.standing(r.data["world"]))
            have["gtceu:lv_miner"]+=len(r.outposts.standing())
            rows=[(age,g) for age in ages[:ages.index(now)+1] for g in library.gaps(PACK,age,have) if g["known"]]
        except Exception as e:  # A list that cannot be read is no reason to stand still.
            print("No checklist.",type(e).__name__,e,flush=True)
            return set()
        names=[f"{age}/{g['id']}" for age,g in rows]
        if rows and names!=r.data.get("lacks"): r.log.event("note",text="Infrastructure we still lack: "+". ".join(f"{g['what']} ({age})" for age,g in rows))
        r.keep(lacks=names)
        return set(names)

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

    def stages(self,only=None):
        tasks={t["name"]:t for t in self.tasks()}
        names=self.order or [n for n in self.route.data.get("queue",{}).get("order",[]) if n in tasks] or [n for n,t in tasks.items() if t["work"] and "block" not in t]
        for n in dict.fromkeys(names):
            if tasks[n]["work"] and (only is None or n in only): yield n,tasks[n]["done"],tasks[n]["work"]
