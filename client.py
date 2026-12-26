"""Small standard-library client for the local Auto Player bridge (Python 3.10+)."""

import argparse
import gzip
import json
import time
import urllib.error
import urllib.request


class Bridge:
    def __init__(self, port: int = 8787):
        self.url = f"http://127.0.0.1:{int(port)}/api"
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.token = None

    def state(self) -> dict:
        with self.http.open(self.url + "/state", timeout=3) as response:
            self.token = response.headers["X-Auto-Player"]
            return json.load(response)

    def catalog(self) -> dict:
        with self.http.open(self.url + "/recipes", timeout=30) as response:
            with gzip.GzipFile(fileobj=response) as data:
                return json.load(data)

    def census(self, range: int = 96, at=None, wait: float = 15) -> dict:
        """Count what stands and lies in the loaded chunks around a place (x, y, z), or around the bot. Only reads, and never crosses a command of a worker."""
        start = time.time() * 1000
        self.submit("census", session=self.state().get("session", ""), range=range, **(dict(zip("xyz", at)) if at else {}))
        end = time.monotonic() + wait
        while time.monotonic() < end:
            time.sleep(.1)
            try:
                with self.http.open(self.url + "/census", timeout=5) as response:
                    with gzip.GzipFile(fileobj=response) as data: got = json.load(data)
            except urllib.error.HTTPError as exc:
                if exc.code != 503: raise
                continue  # Nothing counted yet.
            if got["time"] < start: continue  # The one before.
            if not got["ok"]: raise ValueError("No census - " + str(got.get("error")))
            return got["data"]
        raise ValueError(f"No census within {wait:g} seconds")

    def submit(self, action: str, *, session: str = "", **target) -> dict:
        """Queue a request bound to the observation the caller used to plan it."""
        if not self.token:
            self.state()
        data = {"action": action, **target}
        if action != "stop":
            if not session:
                raise ValueError("Read state and pass the observed world session")
            data["session"] = session
        req = urllib.request.Request(
            self.url + "/command",
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json", "X-Auto-Player": self.token},
        )
        with self.http.open(req, timeout=3) as response:
            return json.load(response)


SIDES = ("up","down","east","west","north","south")
RESCUE = ("vitals","board","wear","doff")  # These help in danger, so they also go through when the bridge holds.
FLYING = "In flight"
# Words that only the bridge of 1.7.10 knows (docs/gtnh-bridge.md): what has to be there, and what may be there as --name.
NEW = {
    "vitals": ("All numbers at once: health, air, charge, LP, warp, what is worn", "", "at"),
    "census": ("Count machines, power, tanks and storage in the loaded chunks around a place. --range 16 to 160", "", "at range"),
    "wear": ("Put on armor or space gear", "item", ""), "doff": ("Take off armor or space gear", "item", ""),
    "augment": ("Press a key of Mechanical Armor", "name", "kind"),
    "charge": ("Put an item into a charger. Again until waiting is false", "x y z item", "kind"),
    "modify": ("Put parts into Mechanical Armor on its table", "x y z item parts", ""), "strip": ("Take parts out of Mechanical Armor", "x y z item parts", ""),
    "tinker": ("Repair, upgrade or build a Tinkers' tool at a station, forge or part builder: the tool or first part, then the rest", "x y z item parts", ""),
    "fight": ("Fight up to count creatures near. Strong ones only by --creature. Leaves by itself at low health", "count", "item creature ticks kind"),
    "use": ("Right click with an item into the air, on a block or on a creature", "item", "at side creature count ticks kind"),
    "pedestal": ("One item onto a pedestal, without --item off it", "x y z", "item"), "toss": ("Throw items onto a block", "x y z item", "count"),
    "pattern": ('Set up to 256 blocks, as a JSON list ["id",dx,dy,dz]', "x y z blocks", ""), "compare": ("What is right, missing and wrong in a pattern", "x y z blocks", ""),
    "launch": ("Put up a rocket and report. With --planet fly there and wait for the landing", "x y z", "item planet"),
    "land": ("Brake, get out and empty the lander", "", ""), "unload": ("Empty a lander nearby", "", ""), "board": ("Get into the nearest rocket, where no air is used", "", ""),
    "refuel": ("A fuel container into the loader, then a report", "x y z", "item"),
    "dark": ("Stop or start drawing the world", "kind", ""),
    "dig": ("Dig one block in reach", "x y z", ""), "drift": ("Straight tunnel of 3 by 3", "x y z side count", ""), "seal": ("Fill lava in reach", "", ""),
    "harvest": ("Cut trees and ripe crops around a place and plant again", "x y z count", "item"), "bonsai": ("Plant a field of bonsais with its output", "x y z side count", "item"),
    "eat": ("Eat something fitting, or --item", "", "item"), "menu": ("Dishes that the bag and a chest allow", "", "at"), "cook": ("Cook a dish", "count", "item at"),
    "loot": ("Open loot bags", "count", "item"), "submit": ("Hand in one quest, also when it uses items up", "quest", ""),
    "pour": ("Empty a container into a tank", "x y z side item", "count"), "discard": ("Throw away plain rock", "item count", ""),
    "toggle": ("Switch a machine with a soft mallet", "x y z count", ""), "maintain": ("Repair through a maintenance hatch", "x y z", ""), "grove": ("Look at a tree farm", "x y z count", ""),
    "face": ("Turn a machine", "x y z side", ""), "cover": ("Put a cover on", "x y z side item", ""), "uncover": ("Take a cover off", "x y z side", ""), "unbuild": ("Take down a listed part or own machine", "x y z side item", ""),
    "ae_cancel": ("Stop a crafting job", "x y z side item", ""),
    "bee_bag": ("Bees in the bag", "", ""), "bee_scan": ("Scan the bee in a slot", "slot", ""), "bee_read": ("Read an apiary", "x y z", ""), "bee_scoop": ("Take a hive", "x y z", ""),
    "bee_take": ("Empty an apiary", "x y z", ""), "bee_put": ("Put a bee into an apiary", "x y z slot", "side"), "bee_fetch": ("Bees out of a chest", "x y z count", ""),
}
KINDS = {"augment": ("press","on","off"), "charge": ("bag","wear"), "use": ("plain","sneak"), "dark": ("state","on","off"), "fight": ("chase","stay")}


def words(commands):
    """The words of NEW as commands."""
    def add(command, action, name, must):
        flag = name if must else "--" + name
        more = {} if must else {"default": argparse.SUPPRESS}  # A field that was not given must not be sent.
        if name in ("x","y","z","count","slot","ticks","range"): more["type"] = int
        if name == "side": more["choices"] = SIDES
        if name == "kind": more["choices"] = KINDS[action]
        if name == "blocks": more["type"] = json.loads
        if name == "parts": more["nargs"] = "+"
        command.add_argument(flag, **more)
    for action, (text, must, may) in NEW.items():
        command = commands.add_parser(action, help=text)
        for name in must.split(): add(command, action, name, True)
        for name in may.split():
            if name == "at": command.add_argument("--at", nargs=3, type=int, metavar=("X","Y","Z"), default=argparse.SUPPRESS)
            else: add(command, action, name, False)


def arrive(client, before: dict, seconds: float = 900, pause: float = .5) -> dict:
    """After a launch the world changes and with it the session. The receipt land stands in the new one. before is the state that the launch was planned on."""
    end, seen, bad = time.monotonic() + seconds, before.get("events", [{}])[:1], 0
    while time.monotonic() < end:
        try: s = client.state()
        except (OSError, ValueError):  # The game is busy with the new world.
            time.sleep(pause)
            continue
        receipt, note = s.get("result") or {}, s.get("events", [{}])[:1]
        if s.get("session") == before["session"]:
            if receipt.get("action") == "launch" and receipt != before.get("result") and not receipt.get("ok"): raise ValueError("Launch refused - " + str(receipt.get("error")))
            if note != seen and str(note[0].get("text", "")).startswith("Rejected"): raise ValueError(note[0]["text"])
        elif s.get("session") and receipt.get("action") == "land":
            if not receipt.get("ok"): raise ValueError("Landing went wrong - " + str(receipt.get("error")))
            return receipt
        time.sleep(pause)
    raise ValueError("No landing within " + str(round(seconds / 60)) + " minutes. Look at state, the rocket may still fly")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8787, type=int)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("state", help="Print one state snapshot")
    commands.add_parser("watch", help="Stream snapshots as JSON lines")
    commands.add_parser("stop", help="Cancel Baritone")
    commands.add_parser("recipes", help="Print the live recipe catalog as JSON")
    commands.add_parser("survey",help="Read ore types in currently loaded client chunks")
    commands.add_parser("claim",help="Submit finished quests and collect plain item rewards")
    commands.add_parser("loadout",help="Put the best hammer, pickaxe, shovel and ladders in the hotbar")
    commands.add_parser("bucket",help="Fill one held bucket from visible water within reach")
    scout = commands.add_parser("scout",help="Walk to a column at any height without breaking or placing")
    scout.add_argument("x",type=int)
    scout.add_argument("z",type=int)
    commands.add_parser("craft").add_argument("recipe")
    for op in ("build","equip"):
        commands.add_parser(op).add_argument("item")
    for op in ("place","inspect","insert","extract","fill","drain","ae_info","ae_request","ae_store","ae_take","ae_place","ae_remove","ae_card","ae_filter"):
        command = commands.add_parser(op)
        for axis in "xyz":
            command.add_argument(axis, type=int)
        if op != "place":
            command.add_argument("side", choices=("up","down","east","west","north","south"))
        if op != "inspect":
            command.add_argument("item")
        if op in ("insert","extract","ae_request","ae_store","ae_take","ae_filter"):
            command.add_argument("count", type=int)
    for op,word,number in (("ae_pattern","recipe",True),("ae_setting","setting",False),("ae_tunnel",None,True),("ae_nodes",None,True)):
        command = commands.add_parser(op)
        for axis in "xyz": command.add_argument(axis,type=int)
        command.add_argument("side",choices=("up","down","east","west","north","south"))
        if word: command.add_argument(word)
        if number: command.add_argument("count",type=int)
    plot = commands.add_parser("plot",help="Find flat dry ground for a square platform")
    plot.add_argument("count",type=int,help="Side of the square, 5 to 24")
    for op,text in (("gaps","Count what a platform still needs"),("platform","Lay a platform from held stone or dirt"),
                    ("circuit","Set the circuit number of a machine")):
        command = commands.add_parser(op,help=text)
        for axis in (*"xyz","count"): command.add_argument(axis,type=int)
    for op,text in (("connect","Open one side of a cable or pipe with a held tool"),("output_items","Push items out of one side"),
                    ("output_fluids","Push fluids out of one side")):
        command = commands.add_parser(op,help=text)
        for axis in "xyz": command.add_argument(axis,type=int)
        command.add_argument("side",choices=("up","down","east","west","north","south"))
    trash = commands.add_parser("trash",help="Destroy plain rock and other listed junk")
    trash.add_argument("item")
    trash.add_argument("count",type=int)
    walk = commands.add_parser("walk", help="Walk without breaking or placing")
    recovery = commands.add_parser("return", help="Recover via common terrain and dirt placement")
    probe = commands.add_parser("probe", help="Find a safe column for a ladder shaft near a point, down to y")
    tunnel = commands.add_parser("tunnel", help="Dig to within three blocks of a point")
    commands.add_parser("lava",help="Fill one held bucket from visible still lava within reach")
    commands.add_parser("gate",help="Find flat open ground for a Nether portal")
    for op,text in (("cast","Turn held lava into obsidian on open ground, with held water"),("ignite","Light an obsidian frame with a held lighter")):
        command = commands.add_parser(op,help=text)
        for axis in "xyz": command.add_argument(axis,type=int)
    commands.add_parser("yard",help="Find flat ground for a large machine")
    picture = commands.add_parser("picture",help="Look at a point and save a screenshot like F2 does")
    for axis in "xyz": picture.add_argument(axis,type=int)
    dive = commands.add_parser("dive",help="Swim to a grave, sneak on it and come back")
    for axis in "xyz": dive.add_argument(axis,type=int)
    trek = commands.add_parser("trek",help="Go to x and z, digging and placing blocks where needed")
    for axis in "xz": trek.add_argument(axis,type=int)
    scoop = commands.add_parser("scoop",help="Dig a block such as clay from the river bed nearby")
    scoop.add_argument("block")
    scoop.add_argument("--count",type=int,default=16)
    climb = commands.add_parser("climb",help="Jump and place blocks underneath up to this height")
    climb.add_argument("y",type=int)
    shaft = commands.add_parser("shaft", help="Dig straight down from here to y with ladders. Stand on the column")
    for axis in "xyz":
        probe.add_argument(axis, type=int)
        shaft.add_argument(axis, type=int)
        tunnel.add_argument(axis, type=int)
        walk.add_argument(axis, type=int)
        recovery.add_argument(axis, type=int)
    mine = commands.add_parser("mine", help="Mine blocks and try to collect nearby drops")
    mine.add_argument("block")
    mine.add_argument("count", type=int, nargs="?", default=1)
    words(commands)
    opts = vars(parser.parse_args())
    if "at" in opts: opts.update(zip("xyz", opts.pop("at")))
    client = Bridge(opts.pop("port"))
    action = opts.pop("action")
    try:
        if action == "recipes":
            print(json.dumps(client.catalog()))
            return
        if action == "watch":
            while True:
                print(json.dumps(client.state(), separators=(",", ":")), flush=True)
                time.sleep(0.5)
        if action == "census":
            print(json.dumps(client.census(opts.get("range", 96), [opts[k] for k in "xyz"] if "x" in opts else None)))
            return
        state = client.state()
        if action == "state":
            print(json.dumps(state, indent=2))
            return
        if action != "stop":
            helps = action in RESCUE or action == "eat" and state.get("reason") in ("Starving","Low health") or action in ("launch","land") and state.get("reason") == FLYING
            if state["status"] != "ready" and not (state["status"] == "hold" and helps):
                parser.error(state.get("reason") or state["status"])
            if state["baritone"]["active"] or state["baritone"]["state"] != "Idle":
                parser.error("Baritone is busy")
            if abs(time.time() * 1000 - state["time"]) > 5000:
                parser.error("Stale snapshot")
        result = client.submit(action, session=state.get("session", ""), **opts)
        if action == "launch" and "planet" in opts: result = arrive(client, state)
        print(json.dumps(result))
    except urllib.error.HTTPError as exc:
        parser.error(f"Bridge HTTP {exc.code} - {exc.read().decode(errors='replace')}")
    except (OSError, ValueError) as exc:
        parser.error(f"Cannot use local bridge at {client.url} - {exc}")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
