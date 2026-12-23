"""Bounded Survival actions with session and outcome checks. No background process."""
from collections import Counter
from math import dist
import re
import time

from runlog import Quiet


SPENT=8  # A file loses about four uses with one craft, and with fewer than that left GregTech refuses it.
CRAFTERS=("_mortar","_hammer","_file","_wrench","_screwdriver","_wire_cutter","_saw","_mallet","_knife")


def spent(stack):
    """A crafting tool that no longer lasts for a craft. It lies in the bag, but recipes do not take it."""
    return stack.get("left",SPENT)<SPENT and stack["item"].endswith(CRAFTERS)


def bag(state):
    totals=Counter()
    for stack in state.get("items",[]):
        if stack["slot"]<36 and not stack.get("fluid") and not spent(stack):  # A filled cell is not an empty one.
            totals[stack["item"]]+=stack["count"]
    return totals


class Blocked(RuntimeError):
    pass


class Halt(Blocked):
    pass


class ReturnLimit(Blocked):
    """The bridge ended a return at its travel limit, with the player now idle."""
    def __init__(self,start,end):
        super().__init__(f"Return limit reached at {end}")
        self.start,self.end=start,end


class Strayed(Exception):
    """A mining job led too far away. Ends that trip, not the run."""


class Depleted(Blocked):
    """A resource produced nothing. Another source may still work."""
    def __init__(self,key,message):
        super().__init__(message)
        self.key=key


# Observations are bounded by deadlines, so only world-changing commands use the budget.
READS={"inspect","ae_info","survey","probe","yard","plot","gaps","gate","grove"}


TEST_WORLD="Auto Player Test"


class Driver:
    def __init__(self,bridge,limit=80,world=TEST_WORLD):
        self.bridge=bridge
        self.remaining=limit
        self.world=world
        self.log=Quiet()
        self.session=bridge.state().get("session")
        # Older bridges neither name the world nor offer scout, bucket and screen slots.
        first=self.state()
        self.updated="world" in first
        self.features=set(first.get("features",[]))
        self.shafts=[]  # Finished ladder shafts as dicts with a top and a bottom.
        self.standing=lambda: ()  # Where the bot stands to work. Nothing may be built on or right beside these.
        self.reserved=lambda: ()  # Positions of the furnace bank, which is not the base's own furnace.
        self.last_action=None
        self.meanwhile=None  # Called with (seconds, product) when a machine leaves time for other work.

    def state(self):
        s=self.bridge.state()
        if self.session and s.get("revived")==self.session: raise Halt("Waiting for respawn")
        if not self.session or s.get("session")!=self.session or s.get("status")!="ready":
            raise Halt(s.get("reason") or "Stopped or changed world")
        if "world" in s and s["world"]!=self.world:
            raise Halt(f"Open {self.world}. This is {s['world']}.")
        if s["mode"]!="survival" or abs(time.time()*1000-s["time"])>5000:
            raise Halt("Need a fresh Survival snapshot")
        return s

    def do(self,action,**args):
        """Retry only a time-limited return that made measurable progress toward its destination."""
        if action in ("mine","tunnel"): self.sidestep(args)
        for leg in range(3):
            began=time.monotonic()
            try:
                result,before,after=(self.dive if action=="mine" else self.command)(action,**args)
                break
            except Blocked as e:
                elapsed=time.monotonic()-began
                if isinstance(e,ReturnLimit) and leg<2 and self.remaining>0:
                    goal=tuple(args[k] for k in "xyz")
                    gain=dist(e.start,goal)-dist(e.end,goal)
                    if gain>=4:
                        self.log.action(action,args,elapsed,pos=e.end,partial=True)
                        self.log.event("note",text=f"Return leg advanced {gain:.0f} blocks. Continuing from {e.end}.")
                        continue  # command() checks session, health, freshness and action budget again.
                self.log.action(action,args,elapsed,error=str(e),halt=isinstance(e,Halt))
                raise
        extra={}
        if action in ("mine","scoop"): extra=dict(gained=dict(bag(after)-bag(before)),pos=after["pos"])
        elif action=="claim": extra=dict(gained=result["gained"])
        self.log.action(action,args,time.monotonic()-began,**extra)
        return result

    def sidestep(self,args):
        """Leave a ladder shaft to the side. Baritone cannot dig through the wall that the ladder hangs on."""
        s=self.state()
        if "ladder" not in s: return
        x,y,z=s["pos"]
        sides=[(1,0),(-1,0)] if s["ladder"] in ("north","south") else [(0,1),(0,-1)]
        if "x" in args: sides.sort(key=lambda d: -d[0]*(args["x"]-x)-d[1]*(args["z"]-z))
        for dx,dz in sides:
            # Then around the corner to behind that wall. From beside the shaft Baritone would go back through it.
            bx,bz=dict(north=(0,1),south=(0,-1),west=(1,0),east=(-1,0))[s["ladder"]]
            try:
                for to in (dict(x=x+7*dx,y=y,z=z+7*dz),dict(x=x+5*dx+8*bx,y=y,z=z+5*dz+8*bz)):
                    began=time.monotonic()
                    self.command("tunnel",**to)
                    self.log.action("tunnel",to,time.monotonic()-began)
                return
            except Halt: raise
            except Blocked as e: print("Could not leave the shaft on this side.",e,flush=True)

    def dive(self,action,**args):
        """Mine. Clay often lies under water, so come up for air and go on in the same place."""
        first,dry=None,0
        while True:
            start=self.bridge.state()
            first=first or start
            try:
                result,_,after=self.command(action,**args)
                return result,first,after
            except Halt as e:
                if str(e)!="Low air": raise
            after=self.breathe()
            # Ore under a river floods the tunnel again every time. Go on with another vein.
            if args["block"].endswith("_ore"): return after,first,after
            dry=0 if +(bag(after)-bag(start)) else dry+1
            # Two dives for nothing mean that the block is out of reach here.
            if dry>=2 or sum((bag(after)-bag(first)).values())>=args["count"]: return after,first,after
            print("Diving again",flush=True)

    def breathe(self):
        """The bridge swims up by itself, but without a job the player sinks again. Go ashore to refill the lungs."""
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            time.sleep(1)
            s=self.bridge.state()
            if s.get("session")!=self.session: raise Halt("Stopped or changed world")
            if s.get("status")=="ready":
                shore=None
                try:
                    shore=self.do("survey").get("water")
                    if shore: self.walk(shore)
                    time.sleep(4)
                    return self.state()
                except Halt as e:
                    if str(e)!="Low air": raise
                except Blocked as e:
                    print("Still swimming.",e,flush=True)
                    try:
                        here=self.state()["pos"]
                        # Straight up on placed blocks. Each round starts a little higher, on what the last one left.
                        if shore and self.tower(shore[1]+1):
                            self.do("return",**dict(zip("xyz",shore)))
                            return self.state()
                        if self.climb_out(here[0]+1,here[2]): return self.state()
                    except Halt as e:
                        if str(e)!="Low air": raise
                    except Blocked as e: print("Not out yet.",e,flush=True)
                continue
            if s.get("reason")!="Low air": raise Halt(s.get("reason") or "Not ready")
        raise Halt("Low air")

    def command(self,action,**args):
        """Returns the answer and the snapshots before and after."""
        s=self.state()
        if action not in READS and self.remaining<=0:
            raise Halt("Action budget exhausted")
        if s["baritone"]["active"] or s["baritone"]["state"]!="Idle" or s.get("busy"):
            raise Halt("Player busy")
        if action not in READS:
            self.remaining-=1
        print(">",action,args,flush=True)
        self.bridge.submit(action,session=self.session,**args)
        self.last_action=action
        motion=action in ("walk","return","mine","scout","trek","shaft","tunnel","climb","dive","scoop","platform")
        limit=145 if motion else 20
        if action=="shaft": limit=30+8*(s["pos"][1]-args["y"])
        if action=="mine" and "longmine" in self.features: limit+=4*args["count"]
        if "patient" in self.features and action in ("mine","return","tunnel","trek","scoop"):
            # The bridge has its own limit and says why it stopped. This only catches a bridge that hangs.
            limit=300+5*args["count"] if action in ("mine","scoop") else 660
        if action=="platform": limit=180+4*args["count"]**2
        deadline=time.monotonic()+limit
        previous=s["events"][0] if s["events"] else {}
        started=False
        try:
            while time.monotonic()<deadline:
                time.sleep(.15 if motion else .04 if "ticks" in self.features else .22)
                now=self.state()
                events=[]
                for event in now["events"]:
                    if event==previous:
                        break
                    events.append(event["text"])
                if any(e.startswith("Rejected") for e in events):
                    # Being nudged off the column is no reason to end the run. Every other refusal is.
                    raise (Blocked if "Stand on the column" in events[0] or action=="dive" else Halt)(events[0])
                if motion:
                    if action=="mine" and dist(now["pos"],s["pos"])>=180:
                        raise Strayed("Mining search exceeded 180 blocks")
                    if action=="mine" and not args["block"].endswith("_ore") and now["pos"][1]<s["pos"][1]-24:
                        raise Strayed("Digging far below a surface target")
                    started |= now["baritone"]["active"] or any(e.startswith(
                        ("Mining ","Walking ","Returning ","Digging ","Laying ","Diving ","Scooping ","Already at")) for e in events)
                    reason=next((e for e in events if not e.startswith(("Mining ","Walking ","Returning ","Digging ","Laying ","Diving ","Scooping ","Inventory gained"))),"")
                    if started and not now["baritone"]["active"] and now["baritone"]["state"]=="Idle":
                        if action=="platform":
                            print(reason,flush=True)  # The caller counts what is left.
                        elif action=="scoop":
                            print(reason,flush=True)
                        elif action=="dive":
                            if reason!="Grave recovered": raise Blocked(reason)
                        elif action=="tunnel":
                            if dist(now["pos"],[args[k] for k in "xyz"])>6: raise Blocked(f"Tunnel ended at {now['pos']}. {reason}")
                        elif action!="mine" and any(now["pos"]["xyz".index(k)]!=v for k,v in args.items()):
                            if action=="return" and "Travel or time limit reached" in events:
                                raise ReturnLimit(s["pos"],now["pos"])
                            raise Blocked(f"Walk failed at {now['pos']}. {reason}".rstrip(". "))
                        return now,s,now
                elif now.get("result") and now["result"]!=s.get("result"):
                    receipt=now["result"]
                    if receipt["action"]!=action:
                        raise Halt("Concurrent command detected")
                    if not receipt["ok"]:
                        raise Blocked(receipt["error"])
                    if "ticks" not in self.features: time.sleep(.30)
                    elif action not in READS:  # The server sends the changed bag a tick or two after the answer.
                        seen=now["tick"]
                        while self.state()["tick"]<seen+3 and time.monotonic()<deadline: time.sleep(.03)
                    return receipt["data"],s,self.state()
            raise Halt("Command timed out")
        except Strayed as e:
            now=self.end_trip()
            self.log.event("note",text=f"{e}. Ended the trip at {now['pos']}.")
            if +(bag(now)-bag(s)): return now,s,now  # Keep what it found and go home with it.
            raise Blocked(str(e)) from None
        except (KeyboardInterrupt,Halt):
            latest=self.bridge.state()
            if latest.get("session")==self.session and (latest.get("busy") or
                                                        latest.get("baritone",{}).get("active")):
                self.bridge.submit("stop")
            raise

    def end_trip(self):
        """Stop our own job and carry on. A stop gives the bridge a new session, just as F8 does."""
        if self.bridge.state().get("session")!=self.session: raise Halt("Stopped or changed world")
        self.bridge.submit("stop")
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            time.sleep(.5)
            s=self.bridge.state()
            if s.get("session")!=self.session and s.get("status")=="ready" and not s["baritone"]["active"] \
                    and s["baritone"]["state"]=="Idle":
                self.session=s["session"]
                return self.state()
        raise Halt("Could not end the trip")

    def hop(self,x,z):
        """Cross the surface in legs that fit the bridge's travel limits."""
        if self.shafts: self.surface()
        while (gap:=dist((here:=self.state()["pos"])[::2],(x,z)))>200:
            self.leg(round(here[0]+(x-here[0])*150/gap),round(here[2]+(z-here[2])*150/gap))
        if gap: self.leg(x,z)

    def leg(self,x,z):
        """Walking never digs or places, so mining can leave a pit that it cannot walk out of. Dig out and go on."""
        try: self.do("scout",x=x,z=z)
        except Halt: raise
        except Blocked as e:
            if "Walk failed" not in str(e): raise
            # A swamp or a thicket only needs a few blocks dug or placed on the way. A flooded pit needs the climb first.
            if self.trek(x,z): return
            if not self.climb_out(x,z): raise
            try: self.do("scout",x=x,z=z)
            except Halt: raise
            except Blocked:
                if not self.trek(x,z): raise

    def trek(self,x,z):
        if "trek" not in self.features: return False
        try: self.do("trek",x=x,z=z)
        except Halt: raise
        except Blocked as e:
            print("Could not dig through.",e,flush=True)
            return False
        print("Dug a way through",flush=True)
        return True

    def climb_out(self,x,z):
        """Dig and pillar to dry ground nearby, towards the target first. False when there is none."""
        if "shaft" not in self.features: return False
        here=self.state()["pos"]
        gap=dist(here[::2],(x,z)) or 1
        ax,az=(x-here[0])/gap,(z-here[2])/gap
        for reach in (8,16):
            for dx,dz in ((ax,az),(-az,ax),(az,-ax),(-ax,-az)):
                try: top=self.do("probe",x=round(here[0]+dx*reach),y=here[1]-40,z=round(here[2]+dz*reach))["top"]
                except Halt: raise
                except Blocked: continue
                try:
                    self.do("return",**dict(zip("xyz",top)))
                    print("Climbed out of a pit",flush=True)
                    return True
                except Halt: raise
                except Blocked:
                    if self.tower(top[1]): return True
        return False

    def tower(self,y):
        """Water in the pit stops Baritone completely. Jump and place blocks underneath instead."""
        if "climb" not in self.features or y<=self.state()["pos"][1]: return False
        held=bag(self.state())
        block=max(("minecraft:cobblestone","minecraft:dirt","minecraft:cobbled_deepslate"),key=lambda i: held[i])
        if held[block]<min(64,y-self.state()["pos"][1]): return False
        try:
            self.do("equip",item=block)
            self.do("climb",y=y)
        except Halt: raise
        except Blocked as e:
            print("Could not climb.",e,flush=True)
            return False
        print("Climbed out of a flooded pit",flush=True)
        return True

    def surface(self):
        """Climb out through the nearest ladder shaft instead of digging another way up."""
        x,y,z=self.state()["pos"]
        near=[s for s in self.shafts if y<s["top"][1]-8 and dist((x,z),s["bottom"][::2])<=64]
        if not near: return
        shaft=min(near,key=lambda s: dist((x,y,z),s["bottom"]))
        try:
            for stop in (shaft["bottom"],shaft["top"]):
                if self.state()["pos"]!=stop: self.do("return",**dict(zip("xyz",stop)))
        except Halt: raise
        except Blocked as e: print("Could not use the shaft.",e,flush=True)

    def walk(self,pos,recover=False):
        if self.shafts and recover and pos[1]>self.state()["pos"][1]+8: self.surface()
        if self.updated and recover and dist(self.state()["pos"][::2],pos[::2])>200: self.hop(pos[0],pos[2])
        if self.state()["pos"]!=list(pos):
            try: self.do("return" if recover else "walk",**dict(zip("xyz",pos)))
            except Halt: raise
            except Blocked as e:
                # Without a hammer Baritone cannot dig home from a mine. Go straight up on placed blocks.
                here=self.state()["pos"]
                if not recover or "Walk failed" not in str(e) or here[1]>pos[1]-4 or "shaft" not in self.features: raise
                try: top=self.do("probe",x=here[0],y=here[1]-20,z=here[2])["top"]
                except Halt: raise
                except Blocked: raise e
                if not self.tower(top[1]+1): raise
                self.do("return",**dict(zip("xyz",pos)))

    def left(self,item):
        """Uses left on the best held copy, or None when unknown or not held."""
        return max((row["left"] for row in self.state()["items"] if row["item"]==item and "left" in row),default=None)

    def build(self,block):
        """Put a block somewhere close by, but never where the bot has to stand or walk."""
        stands=[tuple(p) for p in self.standing()]
        if not stands: return self.do("build",item=block)["pos"]
        s=self.state()
        x,y,z=s["pos"]
        taken={tuple(r["pos"]) for r in s["nearby"]}
        own={(a,b+h,c) for a,b,c in stands for h in (0,1)}
        beside={(a+dx,b,c+dz) for a,b,c in own for dx,dz in ((1,0),(-1,0),(0,1),(0,-1))}
        spots=sorted(((x+dx,y+dy,z+dz) for dx in range(-3,4) for dy in (0,-1,1) for dz in range(-3,4)),
                     key=lambda p: abs(p[0]-x)+abs(p[1]-y)+abs(p[2]-z))
        reason=""
        for avoid in (own|beside,own):  # Beside one is better than nowhere.
            for spot in spots:
                if spot in avoid or spot in taken or (spot[0],spot[1]-1,spot[2]) in taken: continue
                try: return self.do("place",item=block,**dict(zip("xyz",spot)))["pos"]
                except Halt: raise
                except Blocked as e:
                    if "Missing" in str(e): raise
                    reason=str(e)
        raise Blocked("No clear supported site within reach. "+reason)

    def station(self,block):
        skip=[list(p) for p in self.reserved()]
        return next((row["pos"] for row in self.state()["nearby"] if row["block"]==block and list(row["pos"]) not in skip),None)

    def port(self,action,pos,side="up",**extra):
        """Use one block. When something hides it from here, step beside it and try again."""
        try: return self.port_from_here(action,pos,side,**extra)
        except Halt: raise
        except Blocked as e:
            s=self.state()
            here=s["pos"]
            if "visible and within reach" not in str(e) or dist(here,pos)>6: raise
            taken={tuple(r["pos"]) for r in s["nearby"]}
            x,_,z=pos
            spots=[(x+dx,y,z+dz) for y in (here[1],here[1]-1) for dx,dz in ((1,0),(0,1),(-1,0),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1))]
            tries=0
            for spot in sorted(spots,key=lambda p: (dist(p,here)+3*(p[1]!=here[1]))):
                if spot in taken or list(spot)==here: continue
                if (tries:=tries+1)>4: break
                try:
                    self.walk(spot)
                    return self.port_from_here(action,pos,side,**extra)
                except Halt: raise
                except Blocked: pass
            raise

    def port_from_here(self,action,pos,side="up",**args):
        return self.do(action,**dict(zip("xyz",pos)),side=side,**args)

    def transfer(self,action,pos,side,item,count):
        moved=self.port(action,pos,side,item=item,count=count)["moved"]
        if moved!=count:
            raise Blocked(f"Partial transfer of {item} ({moved}/{count}). Check the port before retrying.")

    def settle(self,pos,tend=None,limit=900):
        """Let a machine finish what an earlier run started."""
        deadline=time.monotonic()+limit
        while self.port("inspect",pos,"up").get("getStatus")=="WORKING":
            if time.monotonic()>deadline: raise Blocked("Machine is still busy with an earlier batch")
            if tend: tend()
            time.sleep(3)

    def reclaim(self,pos,target,wanted):
        """Recover an interrupted batch. Take back only the product and its known inputs, or all if wanted is None."""
        # Inputs first. Otherwise another item could finish between emptying the output and the input.
        for side,items in (("up",wanted),("down",wanted and {target})):
            for row in self.port("inspect",pos,side)["items"]:
                if (items is None or row["item"] in items) and row["extractable"]:
                    try: self.port("extract",pos,side,item=row["item"],count=min(64,row["count"]))
                    except Halt: raise
                    except Blocked: pass  # The last input finished cooking meanwhile. It is output now.

    def refuel(self,station,fuel,count):
        """Top up the fuel slot. A leftover of another fuel would refuse the insert, so take it back first."""
        pos,side,held=station["pos"],"north",0
        for row in self.port("inspect",pos,side)["items"]:
            if row["item"]==fuel:
                held+=row["count"]
            elif row["extractable"] and station["block"]=="minecraft:furnace":
                self.transfer("extract",pos,side,row["item"],row["count"])
        if held<count:
            self.transfer("insert",pos,side,fuel,count-held)

    def melt(self,station,item,count,tend):
        """Melt ingots in the machine next door. It pushes the liquid over. The turbine cannot run both at once, so wait."""
        feeder=station["feeder"]
        self.walk(feeder["stand"],recover=True)
        view=self.port("inspect",feeder["pos"],"up")
        if view["block"]!=feeder["block"]: raise Halt("Station changed")
        if view["items"]: raise Blocked("The melter still holds something else")
        if view.get("circuit"): self.do("circuit",**dict(zip("xyz",feeder["pos"])),count=0)
        self.transfer("insert",feeder["pos"],"up",item,count)
        deadline=time.monotonic()+900
        while True:
            time.sleep(3)
            self.state()
            view=self.port("inspect",feeder["pos"],"up")
            if not view["items"] and view.get("getStatus")!="WORKING": break
            if time.monotonic()>deadline: raise Blocked("The melter did not finish")
            if tend:
                tend()
                self.walk(feeder["stand"],recover=True)
        self.walk(station["stand"],recover=True)

    def process(self,recipe,station,inputs,target,fuel=None,batches=1,fuel_count=1,tend=None):
        """Load inputs for some batches on a real station, then collect only the expected product. Returns its count."""
        pos=station["pos"]
        face=station.get("input","up")
        output=station.get("output","down")
        exit=station.get("out",pos)  # A multiblock gives its product from another block.
        data=self.port("inspect",pos,face)
        if data["block"]!=station["block"]:
            raise Halt("Station changed")
        if (self.port("inspect",station["control"],"up") if "control" in station else data).get("isFormed")=="false":
            raise Blocked("Multiblock not formed")
        if data["items"] and not station.get("shared") and not station.get("mixed"):
            raise Blocked("Nonempty input port. Inspect before resuming.")
        out=self.port("inspect",exit,output)
        ready=sum(i["count"] for i in out["items"] if i["item"]==target and i["extractable"])
        if ready and not station.get("own"):
            raise Blocked("Collect previous output before running another batch")
        if ready:  # Our own earlier batch finished while steam was building up.
            self.transfer("extract",exit,output,target,min(64,ready))
        if station.get("own"):
            # An interrupted batch of something else may have ended here. It blocks the only output slot.
            for i in out["items"]:
                if i["item"]!=target and i["extractable"]:
                    self.port("extract",exit,output,item=i["item"],count=min(64,i["count"]))
        for part in recipe["in"]:
            if "fluids" in part:
                if sum(t["amount"] for t in data["tanks"] if t["fluid"] in part["fluids"])<part["count"]*batches:
                    raise Blocked("Supply fluid to machine "+str(part))
            if part.get("chance")==0 or part.get("nbt"):
                setting=re.search(r"Configuration:(\d+)",part.get("nbt",""))
                if station.get("electric") and setting:  # A setting on the machine, not an item.
                    if data.get("circuit")!=int(setting[1]): self.do("circuit",**dict(zip("xyz",pos)),count=int(setting[1]))
                    continue
                if not any(i["item"] in part.get("items",[]) for i in data["items"]):
                    raise Blocked("Set the catalyst or circuit first "+str(part))
                if part.get("nbt") and not any(i.get("nbt")==part["nbt"] for i in data["items"]):
                    raise Blocked("Verify required circuit setting "+part["nbt"])
        if fuel:
            self.refuel(station,fuel,fuel_count)
        if pour:=recipe.get("pour"):
            inputs=dict(inputs)
            inputs.pop(pour["item"],None)  # The machine that makes the liquid gets it.
            self.liquids.supply(station,recipe,batches,tend)
        if melt:=recipe.get("melt"):
            inputs=dict(inputs)
            if self.liquids: self.liquids.clear(station,keep=melt["fluid"])
            self.melt(station,melt["item"],inputs.pop(melt["item"]),tend)
        for item,n in inputs.items():
            self.transfer("insert",pos,face,item,n)
        expected=max(1,batches*sum(p.get("count",0) for p in recipe["out"]
                                   if target in p.get("items",[]) and "chance" not in p))
        nominal=batches*recipe.get("ticks",100)*station.get("slow",1)/20
        deadline=time.monotonic()+max(30,min(1800,nominal*2.5+12))
        interval=max(1,min(10,nominal/8))
        began=time.monotonic()
        worked=self.meanwhile and self.meanwhile(nominal,target)
        deadline+=time.monotonic()-began
        while time.monotonic()<deadline:
            if tend:  # Waiting for steam does not count against the recipe.
                began=time.monotonic()
                tend()
                deadline+=time.monotonic()-began
            check=time.monotonic()+(0 if worked else interval)
            worked=False
            while time.monotonic()<check:
                time.sleep(.9)
                self.state()  # Notice F8, a pause or a world change between inspections.
            result=self.port("inspect",exit,output)
            found=sum(i["count"] for i in result["items"] if i["item"]==target and i["extractable"])
            if found>=expected:
                self.transfer("extract",exit,output,target,min(64,found))
                if station.get("clean"):  # Byproducts would fill the output slots.
                    for i in result["items"]:
                        if i["item"]!=target and i["extractable"]:
                            self.port("extract",exit,output,item=i["item"],count=min(64,i["count"]))
                return found
        raise Blocked("Machine has not returned output. Inspect fuel, power, fluids and ports before retrying.")
