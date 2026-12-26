"""Schedule real primitive blast furnaces from recipe demand, setup cost and observed stock."""
from collections import Counter
from math import ceil
import time

from planner import PILE, PREFERRED, SMELT, requirements
from runner import Blocked, Halt

STEEL="gtceu:steel_ingot"
IRON="minecraft:iron_ingot"
COAL="minecraft:coal"
COKE="gtceu:coke_gem"  # One does the work of two coal.
PBF="gtceu:primitive_blast_furnace"
BRICKS="gtceu:firebricks"


def capacity(demand,existing,limit,seconds,build,feed_seconds=0):
    """Choose the smallest worthwhile bank. Charge the full serial construction cost.

    Raw material deliveries put a floor on the time saved by parallel processing.
    Keep the current capacity when competing estimates are within 5 percent.
    """
    if demand<0 or existing<1 or limit<1 or seconds<=0 or build<0 or feed_seconds<0:
        raise ValueError("Invalid foundry estimate")
    def estimate(n):
        return (n-existing)*build+max(ceil(demand/n)*seconds,feed_seconds*demand)
    best=existing
    for n in range(existing+1,min(limit,demand)+1):
        if estimate(n)<.95*estimate(best): best=n
    return best


def construction_seconds(graph,lanes,stations,measured=0):
    plan=graph.expand({BRICKS:32,PBF:1},1,Counter(),{"gtceu:compressor":{}},limit=500)
    if any(not k.split(":")[-1].startswith("raw_") for k in plan["unresolved"]): return float("inf")
    smelts=compress=0
    for j in plan["jobs"]:
        ticks=j["batches"]*graph.by_id[j["recipe"]].get("ticks",200)
        if j["type"]==SMELT: smelts+=ticks
        elif j["type"]=="gtceu:compressor":
            compress+=ticks*stations.get("gtceu:compressor",{}).get("slow",2)
    # A lower bound, without travel, tool wear, warm-up or fuel gathering.
    return max(measured,(smelts/max(1,lanes)+compress)/20)


FULL_LOAD = 64  # The furnace has three input slots, so a stack of iron and two of coal. 96 minutes of steel.
WORTH = 8  # Smallest load that is worth the walk.


def fed(items):
    """Steel that this load will give."""
    return max(0,min(items[IRON],items[COKE]+items[COAL]//2))


def shortage(items,batches,coke):
    """What to add for this many ingots. Coke first, as far as it reaches."""
    short=max(0,batches-items[COKE]-items[COAL]//2)
    use=min(short,coke)
    return +Counter({IRON:batches-items[IRON],COKE:use,COAL:2*(short-use)-items[COAL]%2 if short>use else 0})


class Foundry:
    def __init__(self,route,limit):
        self.route=route
        self.factory=route.factory
        self.driver=route.driver
        self.limit=limit
        self.recipe=self.factory.graph.by_id[PREFERRED[STEEL]]
        if (self.recipe["type"]!=PBF or requirements(self.recipe,Counter())!=Counter({IRON:1,COAL:2})
                or self.recipe["out"][0]["count"]!=1): raise Blocked("Check the live steel recipe")
        self.seconds=self.recipe["ticks"]/20
        self.forecast=0
        self.due=0  # When the emptiest furnace needs its next load.

    def stations(self):
        return [self.factory.stations[PBF],*self.route.data.get("extra_furnaces",[])]

    def plan(self,needed):
        build=construction_seconds(self.factory.graph,self.route.smeltery.number,
                                   self.factory.stations,self.route.data.get("furnace_seconds",0))
        n=len(self.stations())
        count=capacity(needed,n,self.limit,self.seconds,build,self.route.data.get("feed_seconds",0))
        print(f"Foundry needs {needed} more steel. Using {count} furnace(s), "
              f"{self.seconds:g}s per ingot, at least {build/60:.1f} min per new furnace.",flush=True)
        return count

    def visit(self,s):
        self.driver.walk(s["stand"],recover=True)
        view=self.driver.port("inspect",s["pos"],"up")
        if view["block"]!=PBF or view.get("isFormed")!="true" or "slots" not in view:
            raise Halt("Missing or unformed blast furnace at "+str(s["pos"]))
        return view

    def collect(self,s):
        self.visit(s)
        out=self.driver.port("inspect",s["pos"],"down")
        # Coke leaves another ash than coal.
        known={i for r in self.factory.graph.by_item.get(STEEL,[]) if r["type"]==PBF for p in r["out"] for i in p.get("items",[])}
        for row in out["items"]:
            if row["item"] not in known:
                raise Blocked("Unknown output in steel furnace")
            if row["extractable"]:
                self.driver.transfer("extract",s["pos"],"down",row["item"],row["count"])
                if row["item"]==STEEL:
                    self.factory.demand[STEEL]-=row["count"]
                    self.forecast=max(0,self.forecast-row["count"])
        view=self.visit(s)
        contents=Counter()
        for row in view["items"]:
            if row["item"] not in (IRON,COAL,COKE): raise Blocked("Unknown input in steel furnace")
            contents[row["item"]]+=row["count"]
        # Complete a half-loaded furnace after interruption. Never reclaim or replace a working load.
        return contents,int(view.get("getStatus")=="WORKING")

    def load(self,s,items,batches):
        needs=shortage(items,batches,self.route.owned()[COKE])
        if not needs: return
        start=time.monotonic()
        for _ in range(3):
            if needs[IRON]: self.factory.ensure(IRON,needs[IRON])
            if needs[COAL]: self.route.coal(needs[COAL])  # Cooks for the next furnaces as well. 20 at a time took a minute for each.
            if needs[COKE]: self.factory.ensure(COKE,needs[COKE])
            if not needs-self.factory.stock(): break
        else: raise Blocked("Insufficient iron and coal for the furnace")
        self.visit(s)
        for item,n in needs.items():
            while n>0:
                self.driver.transfer("insert",s["pos"],"up",item,min(64,n))
                n-=64
        if len(needs)>=2:
            elapsed=(time.monotonic()-start)/batches
            self.route.keep(feed_seconds=elapsed)

    def top_up(self,trips=True):
        """Fill the furnaces before other long work, so that none of them runs dry in the meantime.
        Without trips they only get what lies at the base."""
        self.due=time.monotonic()+600  # Also after a failure, so that a missing material is not asked for all the time.
        queue=[(s,*self.collect(s)) for s in self.stations()]
        more=self.forecast-sum(fed(items)+busy for _,items,busy in queue)
        def spare():
            """What the furnaces may have. In passing they leave a pile of coal, or nothing else at the base can smelt."""
            owned=Counter(self.route.owned())
            if not trips: owned[COAL]=max(-2*owned["gtceu:raw_coal"],owned[COAL]-PILE)
            return owned
        cold=[(s,items) for s,items,busy in queue if not busy and not fed(items)]
        if cold and more>=WORTH and (have:=min(more,fed(spare())))<min(more,FULL_LOAD*len(cold)):
            # A trip takes a quarter of an hour. Whatever is here already can smelt in the meantime.
            cold=cold[:max(1,have//WORTH)]
            for i,(s,items) in enumerate(cold):
                n=min(FULL_LOAD,have//len(cold)+(i<have%len(cold)))
                if n<WORTH: break
                try: self.load(s,items,n)
                except Halt: raise
                except Blocked as e:
                    print("Left a furnace cold for now.",e,flush=True)
                    break
                more-=n
            queue=[(s,*self.collect(s)) for s in self.stations()]
        total,left,lots,coke=Counter(),more,[],self.route.owned()[COKE]
        for _,items,_ in queue:  # One trip for all furnaces.
            loaded=fed(items)
            n=min(FULL_LOAD-loaded,left)
            lots.append(loaded+(n if n>=WORTH else 0))
            if n<WORTH: continue
            needs=shortage(items,loaded+n,coke)
            coke-=needs[COKE]
            total+=needs
            left-=n
        short=False
        try:
            for item in (COKE,COAL,IRON):
                n=total[item]
                if not trips:
                    owned=spare()
                    here=owned[item]+2*owned["gtceu:raw_coal"]*(item==COAL)
                    if here<n: n,short=here,True
                if n: self.factory.ensure(item,n)
        except Halt: raise
        except Blocked as e:
            print("Not enough iron or coal for every furnace.",e,flush=True)
            short=True
        lots=[]
        for s,items,_ in queue:
            loaded=fed(items)
            n=min(FULL_LOAD-loaded,more)
            if short: n=min(n,fed(Counter(items)+spare())-loaded)  # Whatever there is, so that it keeps running.
            lots.append(loaded)
            if n<WORTH: continue  # Not worth the walk.
            try: self.load(s,items,loaded+n)
            except Halt: raise
            except Blocked as e:
                print("Left a furnace partly filled.",e,flush=True)
                return
            more-=n
            lots[-1]+=n
        self.due=time.monotonic()+max(600,(min(lots)-8)*self.seconds)

    def ensure(self,target):
        deadline=time.monotonic()+self.seconds*max(2,target)*2+1800
        while self.factory.stock()[STEEL]<target:
            if time.monotonic()>deadline: raise Blocked("Check the steel furnace inputs and outputs")
            queue=[self.collect(s) for s in self.stations()]
            held=self.factory.stock()[STEEL]
            if held>=target: break
            pending=sum(fed(items)+busy for items,busy in queue)
            more=max(self.forecast,target-held)-pending
            empty=[(s,items) for s,(items,busy) in zip(self.stations(),queue)
                   if not busy and not fed(items)]
            if more>0 and empty:
                for i,(s,items) in enumerate(empty):
                    if more<=0: break
                    n=min(FULL_LOAD,ceil(more/(len(empty)-i)))
                    self.load(s,items,n)
                    more-=n
                continue
            if self.driver.meanwhile:
                began=time.monotonic()
                left=max(1,min((fed(items)+busy for items,busy in queue if busy),default=1))
                worked=self.driver.meanwhile(left*self.seconds,STEEL)
                deadline+=time.monotonic()-began
                if worked: continue
            for _ in range(8):
                time.sleep(1)
                self.driver.state()
        self.route.go_home()
