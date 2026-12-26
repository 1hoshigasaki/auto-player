"""A rubber tree farm near the base. It gives resin and logs, and saplings for the next round."""
from math import dist
import time

from planner import CENTRIFUGE, HOMEGROWN
from runner import Blocked, Halt

SIZE=25  # Trees.
FEWEST=2  # Saplings worth a walk.
RIPE=4  # Logs worth a visit.
REST=300  # Seconds before looking again at a farm that gave nothing.
LONG=1800  # The same when logs are there but out of reach, such as the top of a tree that was cut by hand.
LEASH=32  # Blocks from the farm. Beyond that Baritone is after wild trees.
LOG,SAPLING="gtceu:rubber_log","gtceu:rubber_sapling"
LOGS,SPIN=32,10  # How many logs stay for planks, and seconds in the centrifuge for each of the others.
GIVES=(LOG,"gtceu:sticky_resin")
SAPLINGS={SAPLING:32}  # How many to keep.
FLOOR=16  # Side of the dirt floor for the trees (flat and in rows).
ROWS=(2,5,8,11,14)  # Three blocks apart. A rubber tree needs two free blocks around its crown, and leaves or trunks do not count.
GAP=6  # Blocks between the farm and anything of the base.
DIRT,TURF="minecraft:dirt","minecraft:grass_block"
AWAY=40  # The dirt comes from this far beyond the farm, so that no pits lie on the way to it.


class Grove:
    def __init__(self,route):
        self.route=route
        self.driver=route.driver
        self.resting=0  # No harvest before this, and no planting before the other.
        self.sown=0
        self.busy=False
        self.settle()

    def settle(self):
        """From the first planted tree on, planks and sticks are made of rubber wood."""
        HOMEGROWN["wood"]="gtceu:rubber" if self.route.data.get("grove") else "minecraft:oak"

    def able(self):
        return ("grove" in self.driver.features and self.route.data.get("home") and not self.busy
                and self.driver.state().get("dimension","minecraft:overworld")=="minecraft:overworld")

    def lane(self):
        """Where to stand on the farm. The middle of the floor is a place for a tree, and once that grew nobody could get there."""
        if not self.farm.get("laid"): return self.route.data["grove"]
        x,y,z=self.farm["corner"]
        return [x+FLOOR//2-1,y+1,z+FLOOR//2-1]

    def look(self,centre):
        return self.driver.do("grove",**dict(zip("xyz",centre)),count=SIZE)

    def harvest(self,key,count):
        """Cut grown trees of the farm. True when that gave some of what is needed. Tools and parts wait in the chests when the bag is full.
        The bot once left 20 grown trees for a wild one 370 blocks away, where the same full bag would have stopped it."""
        parked=None
        if key in GIVES and self.route.data.get("grove") and time.monotonic()>=self.resting and self.able() and self.route.factory.crowded():
            parked=self.route.park()
        try: return self.cut(key,count)
        finally:
            if parked: self.route.unpark(parked)

    def cut(self,key,count):
        site=self.route.data.get("grove")
        if key not in GIVES or not site or time.monotonic()<self.resting or not self.able(): return False
        self.busy=True
        try:
            before=self.route.factory.stock()[key]
            self.driver.walk(self.lane(),recover=True)
            logs=self.look(site)["logs"].get(LOG,0)
            grown=logs-self.route.data.get("snags",0)
            if grown>=RIPE and self.route.factory.crowded():  # Or cutting ends at once, and the trees would count as out of reach.
                print("No room in the bag for the harvest",flush=True)
                self.resting=time.monotonic()+REST
                return False
            if grown>=RIPE:
                if "loadout" in self.driver.features: self.driver.do("loadout")
                before_leash,self.driver.leash=getattr(self.driver,"leash",180),LEASH
                try: self.driver.do("mine",block=LOG,count=min(64,grown,max(count,grown)))
                except Halt: raise
                except Blocked as e: print("Left the farm for other trees.",e,flush=True)
                finally: self.driver.leash=before_leash
            gain=self.route.factory.stock()[key]-before
            if gain<=0:
                self.resting=time.monotonic()+(LONG if grown>=RIPE else REST)
                if grown>=RIPE:  # Logs in the air. They are no grown trees, and no wild ones either.
                    self.route.keep(snags=logs)
                    self.route.factory.shun(LOG,site)
            elif logs<self.route.data.get("snags",0): self.route.keep(snags=logs)
            if grown>=RIPE and not (self.flat() and not self.farm.get("laid")): self.sow()  # Walks over the ground where the leaves have dropped more saplings.
            return gain>0
        except Halt: raise
        except Blocked as e:
            print("The tree farm has to wait.",e,flush=True)
            self.resting=time.monotonic()+REST
            return self.route.factory.stock()[key]>before  # A way back that failed does not undo the harvest.
        finally: self.busy=False

    def tend(self):
        """Plant what the trips have brought home."""
        owned=self.route.owned()
        if not self.able() or owned[SAPLING]<FEWEST or time.monotonic()<self.sown: return
        self.busy=True
        try:
            if self.flat() and not self.farm.get("laid"): self.level()
            self.route.go_home()
            self.route.fetch(SAPLING,min(SIZE,owned[SAPLING])-self.route.factory.stock()[SAPLING])
            self.sow()
        except Halt: raise
        except Blocked as e: print("No trees planted.",e,flush=True)
        finally:
            self.sown=time.monotonic()+REST
            self.busy=False

    def separate(self):
        """Spare logs go through the centrifuge on the side. Two of three give another resin, about as many as the harvest itself did."""
        route,factory=self.route,self.route.factory
        station,due=factory.stations.get(CENTRIFUGE),route.data.get("separating",0)
        if "liquids" not in self.driver.features or not (station or {}).get("own") or not self.able() or time.time()<due: return
        if CENTRIFUGE in factory.running or tuple(station["pos"]) in factory.left: return  # At work for something else.
        spare=min(64,route.owned()[LOG]-LOGS)
        if spare<16 and not due: return
        self.busy=True
        try:
            route.go_home()
            if spare>=16: route.fetch(LOG,spare-factory.stock()[LOG])
            self.driver.walk(station["stand"],recover=True)
            for row in self.driver.port("inspect",station["pos"],"down")["items"]:
                if row["extractable"]: self.driver.transfer("extract",station["pos"],"down",row["item"],row["count"])
            left=sum(row["count"] for row in self.driver.port("inspect",station["pos"],"up")["items"])
            if left:  # Not enough power on the way, or a load of something else.
                route.keep(separating=round(time.time()+left*SPIN))
                return
            spare=min(spare,factory.stock()[LOG])
            if spare<16:
                route.keep(separating=0)
                return
            route.liquids.clear(station,side="down")  # A full tank of methane would stop it.
            self.driver.transfer("insert",station["pos"],"up",LOG,spare)
            route.keep(separating=round(time.time()+spare*SPIN))
            print("Separating",spare,"rubber logs on the side",flush=True)
            route.log.event("note",text=f"Separating {spare} rubber logs on the side")
        except Halt: raise
        except Blocked as e:
            print("No logs separated.",e,flush=True)
            route.keep(separating=round(time.time()+REST))
        finally: self.busy=False

    def scout(self):
        """No farm yet and no saplings. One trip to wild rubber trees brings the first ones, with resin and logs that LV needs anyway."""
        if self.route.data.get("grove") or not self.able() or self.route.owned()[SAPLING]>=FEWEST: return
        self.busy=True
        try:
            print("Fetching the first rubber saplings",flush=True)
            for _ in range(3):
                self.route.factory.collect("gtceu:sticky_resin",16,())
                if self.route.owned()[SAPLING]>=FEWEST: break
        except Halt: raise
        except Blocked as e: print("No rubber saplings yet.",e,flush=True)
        finally: self.busy=False

    # The floor

    @property
    def farm(self): return self.route.data.get("farm") or {}
    def flat(self): return "soil" in self.driver.features and bool(self.route.data.get("platform",{}).get("done"))

    def clear_of_base(self,corner):
        """Leaves would grow into machines, and the strip north of the platform is taken as well."""
        data,taken=self.route.data,[]
        x,_,z=data["platform"]["corner"]
        n=data["platform"]["size"]
        taken+=[(x,z-FLOOR,x+n,z+n)]
        spots=[data["home"],data.get("lawn"),*(s.get("pos") for s in data.get("stations",{}).values()),*data.get("boilers",{}).values(),data.get("boiler")]
        taken+=[(p[0],p[2],p[0]+1,p[2]+1) for p in spots if p]
        a,b=corner[0],corner[2]
        return all(a>=x1+GAP or a+FLOOR+GAP<=x0 or b>=z1+GAP or b+FLOOR+GAP<=z0 for x0,z0,x1,z1 in taken)

    def level(self):
        """Lay a square of dirt near the lawn, once. The saplings then stand in rows."""
        route,plan=self.route,self.farm
        if not plan:
            x,_,z=route.data.get("grove") or route.data.get("lawn") or route.data["home"]
            for dx,dz in ((16,0),(16,24),(16,-24),(40,0)):
                self.driver.hop(x+dx,z+dz)
                found=self.driver.do("plot",count=FLOOR)
                if found and self.clear_of_base(found["corner"]): break
            else: raise Blocked("No open ground for a tree farm")
            plan=dict(corner=found["corner"])
            route.keep(farm=plan)
        corner=plan["corner"]
        area=dict(zip("xyz",corner),count=FLOOR,side="down")
        middle=[corner[0]+FLOOR//2,corner[1]+1,corner[2]+FLOOR//2]
        before,route.quarrying,last=route.quarrying,True,None  # Or the dirt would go in the trash.
        try:
            for _ in range(20):
                self.driver.hop(middle[0],middle[2])
                left=self.driver.do("gaps",**area)
                if not left["missing"] and not left["above"]: break
                if last==left: raise Blocked(f"The tree farm at {corner} makes no progress. Left {left}")
                last=left
                if route.factory.stock()[DIRT]<min(64,left["missing"]): self.dig(middle,left["missing"]+4)
                self.driver.hop(middle[0],middle[2])
                self.driver.do("platform",**area)
            else: raise Blocked("The tree farm is taking too long")
        finally: route.quarrying=before
        route.keep(farm=dict(plan,laid=True),grove=middle)
        self.settle()
        route.log.event("note",text=f"Laid a dirt floor for {len(ROWS)**2} trees at {corner}")

    def dig(self,middle,count):
        """Turf from beyond the farm. The spade takes nine at once and only the top layer goes."""
        factory,home=self.route.factory,self.route.data["home"]
        factory.ensure(factory.shovel)
        self.route.tidy(True,(DIRT,SAPLING,factory.shovel))
        far=max(1,dist(middle[::2],home[::2]))
        self.driver.hop(*(round(m+(m-h)*AWAY/far) for m,h in zip(middle[::2],home[::2])))
        for _ in range(8):
            short=count-factory.stock()[DIRT]
            if short<=0: break
            self.driver.do("loadout")
            held=factory.stock()[DIRT]
            self.driver.do("mine",block=TURF,count=min(64,max(9,short)))
            if factory.stock()[DIRT]<=held: raise Blocked("No dirt from the turf")

    def rows(self,view):
        """Places on the floor without a tree, in rows. Each with the spot beside it to stand on."""
        x,y,z=self.farm["corner"]
        taken={(p[0],p[2]) for p in view.get("taken",[])}
        return [dict(pos=[x+a,y+1,z+b],stand=[x+a+1,y+1,z+b]) for b in ROWS for a in ROWS
                if not any(abs(x+a-i)<2 and abs(z+b-j)<2 for i,j in taken)]

    def sow(self):
        site=self.route.data.get("grove")
        if self.farm.get("laid"):
            self.driver.walk(self.lane(),recover=True)
            view=self.look(site)
            spots=self.rows(view)
        elif site:
            self.driver.walk(site,recover=True)
            view=self.look(site)
            spots=view["spots"]
        else:
            view=self.look(self.route.factory.home)
            spots=view["site"]
            if len(spots)<FEWEST: raise Blocked("No open soil near the base")
            site=spots[0]["stand"]
            self.route.keep(grove=site)
            self.settle()
            view=dict(saplings={},logs={})
        growing=view["saplings"].get(SAPLING,0)+(view["logs"].get(LOG,0)+3)//5
        planted=0
        for spot in spots if self.farm.get("laid") else spots[:max(0,SIZE-growing)]:
            if not self.route.factory.stock()[SAPLING]: break
            try:
                self.driver.walk(spot["stand"],recover=True)
                self.driver.do("place",item=SAPLING,**dict(zip("xyz",spot["pos"])))
                planted+=1
            except Halt: raise
            except Blocked as e: print("Skipping one spot.",e,flush=True)
        if planted:
            print("Planted",planted,"rubber trees",flush=True)
            self.route.log.event("note",text=f"Planted {planted} rubber trees at {site}. {growing+planted} grow there now")
