"""The coke oven on the platform. Coke saves half the coal for steel, and its creosote makes treated wood."""
from math import ceil
import time

from runner import Blocked, Halt

OVEN,BRICK="gtceu:coke_oven","gtceu:coke_oven_bricks"
COAL,COKE="minecraft:coal","gtceu:coke_gem"
BUCKET,CREOSOTE="minecraft:bucket","gtceu:creosote_bucket"
SECONDS=45  # For one coal.
PER_COAL,TANK=500,32000  # Creosote in mB. The oven stops when its tank is full.
LOAD=32
STAND,BACK,FACING=(2,1,7),(2,1,6),"south"  # On the platform, south of the power house.


class Oven:
    def __init__(self,route):
        self.route=route
        self.factory=route.factory
        self.driver=route.driver
        self.due=0

    @property
    def data(self): return self.route.data.get("oven") or {}
    def ready(self): return "pos" in self.data

    def build(self):
        from progress import structure
        stand,back=self.route.plant.spot(STAND),self.route.plant.spot(BACK)
        rows=structure(stand,back,FACING,height=3,bricks=BRICK,controller=OVEN,lid=True)
        if not self.data:
            self.factory.batch({BRICK:len(rows)-1,OVEN:1})
            self.route.keep(oven=dict(placed=0,stand=back))
        pos=self.route.erect("oven",rows,OVEN,behind="north")
        self.route.keep(oven=dict(self.data,pos=pos))

    def look(self):
        """Take the coke out. Returns coal inside and creosote in the tank."""
        self.driver.walk(self.data["stand"],recover=True)
        pos=self.data["pos"]
        out=self.driver.port("inspect",pos,"down")
        if out["block"]!=OVEN or out.get("isFormed")!="true": raise Blocked("The coke oven is not complete")
        for row in out["items"]:
            if row["extractable"]: self.driver.transfer("extract",pos,"down",row["item"],row["count"])
        tank=sum(t["amount"] for t in out["tanks"] if t["fluid"]=="gtceu:creosote")
        coal=sum(i["count"] for i in self.driver.port("inspect",pos,"up")["items"] if i["item"]==COAL)
        return coal,tank

    def load(self,want):
        coal,tank=self.look()
        n=min(want,(TANK-tank)//PER_COAL)-coal
        if n<=0: return coal,tank
        self.factory.ensure(COAL,n)
        self.driver.walk(self.data["stand"],recover=True)
        self.driver.transfer("insert",self.data["pos"],"up",COAL,n)
        return coal+n,tank

    def tend(self):
        """A round. Loads only coal that is there already, because a trip for it belongs to other work."""
        if not self.ready() or time.monotonic()<self.due: return
        self.due=time.monotonic()+300
        spare=self.route.owned()[COAL]-32
        coal,_=self.load(min(LOAD,spare)) if spare>=8 else self.look()
        self.due=time.monotonic()+max(300,SECONDS*coal)

    def creosote(self,count):
        """Buckets of creosote for a recipe."""
        if not self.ready(): raise Blocked("Build the coke oven first")
        have=self.factory.stock()[CREOSOTE]
        need=count-have
        if need<=0: return
        self.factory.ensure(BUCKET,need)
        _,tank=self.look()
        if tank<1000*need: self.load(ceil((1000*need-tank)/PER_COAL))
        deadline=time.monotonic()+3*SECONDS*2*need+300
        while (tank:=self.look()[1])<1000*need:
            if time.monotonic()>deadline: raise Blocked("The coke oven gives no creosote")
            if not (self.driver.meanwhile and self.route.meanwhile(SECONDS*(1000*need-tank)/PER_COAL,CREOSOTE)):
                for _ in range(10):
                    time.sleep(2)
                    self.driver.state()
        for _ in range(need): self.driver.port("drain",self.data["pos"],"down",item=BUCKET)
        if self.factory.stock()[CREOSOTE]<count: raise Blocked("The buckets did not fill with creosote")
