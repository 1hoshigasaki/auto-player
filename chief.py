"""Decisions about amounts and order. The local rule comes first in every list, and an optional model may pick another entry.

The model only ever returns the number of an option, so it cannot invent a command, an item or an amount.
"""
from collections import Counter

from planner import DEEP, SMELT, TOOLS, METALS, GEMS, MILESTONES, powered, refined

STACK=64
TIERS=("lv","mv","hv")
WHOLE=("_hull","_casing","_hatch","_bus","_furnace","_block","_boiler","_turbine","_bricks","_frame","_mold")  # Placed once, never stocked.
POWERED=("gtceu:bender","gtceu:wiremill","gtceu:assembler","gtceu:alloy_smelter","gtceu:polarizer","gtceu:macerator","gtceu:extractor","gtceu:electric_blast_furnace","gtceu:circuit_assembler")
STEEL_GOALS=(512,256,384,768)  # The furnaces are slow, so they work ahead all the time.
SPARE_STEAM=15000  # One full tank. A glass tube takes 5000, so 58 spare ones kept the bot waiting for hours.
SPARE_TIME=600  # Seconds that spare parts may add at one machine. They are only made while another one runs.
STOCK=4*STACK  # Most of a part to have for the stages to come.


class Chief:
    def __init__(self,route):
        self.route=route
        self.factory=route.factory
        self.future=Counter()  # Parts that the stages still to come will make, by item.
        self.parts=set()  # Common parts of the coming tier.
        self.asked={}

    def pick(self,question,options,context=None):
        """Options are (value, what it means). Returns the value of the chosen one and writes down who chose it."""
        advisor=self.factory.advisor
        if len(options)==1: return options[0][0]
        key=(question,tuple(label for _,label in options))
        if key in self.asked: return options[self.asked[key]][0]
        i,source=0,"local"
        if advisor and advisor.mode=="lead":
            i=advisor.choose(question,[label for _,label in options],dict(target=self.route.through,stage=self.route.stage,
                base=self.route.atlas.brief(f"{self.route.stage} {question}"),**(context or {})))
            source=advisor.last_source
            self.route.driver.state()  # A stop while waiting for the answer still counts.
        self.asked[key]=i
        self.route.log.event("decision",question=question,choice=options[i][1],source=source)
        return options[i][0]

    def learn(self,plan):
        self.future=Counter()
        for job in plan["jobs"]: self.future[job["item"]]+=job["made"]
        self.parts=self.common_parts()
        self.factory.coming=self.coming(plan)

    def coming(self,plan):
        """What electric machines have to make for all of it. The busiest one sets the pace, so its parts come first.
        Not the steam machines on the lawn. Their boilers take minutes to fill, and the job itself would wait for that."""
        stations,busy,kinds=self.factory.stations,Counter(),{}
        for j in plan["jobs"]:
            if j["type"] not in stations or j["type"]==SMELT or "control" in stations[j["type"]] or stations[j["type"]].get("slow"): continue
            busy[j["type"]]+=j["batches"]*self.factory.graph.by_id[j["recipe"]].get("ticks",0)
            if j["item"] not in METALS and j["item"] not in GEMS and not j["item"].endswith((*WHOLE,*TOOLS)): kinds.setdefault(j["item"],j["type"])
        return {i: self.future[i] for i in sorted(kinds,key=lambda i: -busy[kinds[i]])}

    def common_parts(self):
        """What the tier after this one is made of. Parts it needs again and again are worth making by the stack."""
        graph=self.factory.graph
        i=TIERS.index(self.route.through) if self.route.through in TIERS else 0
        goals={k:1 for tier in TIERS[i:i+2] for k in MILESTONES[tier] if k in graph.by_item}
        stations={**self.factory.stations,**{k:dict(electric=True,volts=120) for k in POWERED}}
        made=Counter()
        for job in graph.expand(goals,1,Counter(),stations,limit=1800)["jobs"]: made[job["item"]]+=job["made"]
        return {k for k,n in made.items() if n>=4 and not k.endswith(WHOLE)}

    def batch(self,item):
        """How many of a common part to make at a time. The first machines come first, then batches grow with the machines."""
        have=self.factory.stations
        if item not in self.parts or not (powered(have,"gtceu:bender") and powered(have,"gtceu:wiremill")): return 0
        if item.endswith("_circuit") and powered(have,"gtceu:circuit_assembler"): return 4*STACK
        slow=item.endswith(("_circuit","_motor","_circuit_board","_piston"))
        return 32 if slow and not powered(have,"gtceu:assembler") else STACK

    def amounts(self,goals,plan):
        """More of a part than this job needs, when later stages need it too and what is owned covers it. Never a new trip."""
        graph,owned,stations=self.factory.graph,self.factory.holdings(),self.factory.stations
        now=Counter()
        for job in plan["jobs"]: now[job["item"]]+=job["made"]
        extras=Counter()
        # Half of the metal stays for tools and the blast furnaces. Using it all up sends the bot mining in the middle of a job.
        half=Counter({k:n//2 if k in METALS or refined(k) else n for k,n in owned.items()})
        base=graph.expand(goals,1,half,stations,limit=DEEP)
        def steam(plan):
            """What the small steam machines need for it. Each has a single boiler that makes 30 to 100 mB a second."""
            return sum(j["batches"]*2*graph.by_id[j["recipe"]]["ticks"]*max((e.get("eu",0) for e in graph.by_id[j["recipe"]].get("tickIn",[])),default=0)
                       for j in plan["jobs"] if stations.get(j["type"],{}).get("slow"))
        furnaces=max(1,len(self.route.smeltery.positions()))
        def longest(plan):
            """Seconds of work for the busiest machine. The job at hand has to wait for all of it."""
            busy=Counter()
            for j in plan["jobs"]:
                if j["type"]==SMELT: busy[SMELT]+=j["batches"]*graph.by_id[j["recipe"]].get("ticks",200)/20/furnaces
                elif j["type"] in stations: busy[j["type"]]+=j["batches"]*graph.by_id[j["recipe"]].get("ticks",0)/20*stations[j["type"]].get("slow",1)
            return max(busy.values(),default=0)
        def alone(plan):
            """What the blast furnace still has to do. It is so slow that the job at hand would always wait for the spare parts."""
            return sum(j["batches"]*graph.by_id[j["recipe"]].get("ticks",0) for j in plan["jobs"] if stations.get(j["type"],{}).get("apart"))
        def free(more):
            trial=graph.expand({**goals,**more},1,half,stations,limit=DEEP)
            if alone(trial)>alone(base): return False
            if steam(trial)-steam(base)>SPARE_STEAM or longest(trial)-longest(base)>SPARE_TIME: return False
            return not (trial["raw"]-base["raw"] or trial["unresolved"]-base["unresolved"])
        for item,n in now.items():
            if item in goals or item in METALS or item in GEMS or item.endswith((*TOOLS,"_ingot","_bucket")): continue
            batch=self.batch(item)
            most=max(batch,min(self.future[item],STOCK))-n
            if most<1: continue
            low,high=0,most  # Largest amount that costs nothing extra. Keep the ones already chosen.
            while low<high:
                mid=(low+high+1)//2
                if free({**extras,item:mid}): low=mid
                else: high=mid-1
            if low<8: continue  # Not worth a second thought.
            choices=[low,0,*([16] if 16<low else [])]
            extra=self.pick(f"How many {item} to make now",
                [(k,f"{n+k}, so {'only this job' if not k else str(k)+' for later'}") for k in choices],
                dict(needed_now=n,needed_later=self.future[item]-n,owned=owned[item]))
            if extra: extras[item]=extra
        if extras: self.route.log.event("note",text="Making extra for later. "+", ".join(f"{n} {k.split(':')[1]}" for k,n in extras.items()))
        return extras

    def steel_goal(self,need):
        """How much steel to have in stock before the blast furnaces may stop."""
        options=[max(n,need) for n in STEEL_GOALS]
        options=list(dict.fromkeys(options))
        return self.pick("How much steel to keep the blast furnaces working towards",
            [(n,f"{n} ingots, {n*1.5/60/max(1,len(self.route.foundry.stations())):.1f} hours of furnace time") for n in options],
            dict(known_need=need,owned=self.route.owned()["gtceu:steel_ingot"]))
