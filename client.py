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
    for op in ("place","inspect","insert","extract","fill","drain","ae_info","ae_request","ae_store","ae_take"):
        command = commands.add_parser(op)
        for axis in "xyz":
            command.add_argument(axis, type=int)
        if op != "place":
            command.add_argument("side", choices=("up","down","east","west","north","south"))
        if op != "inspect":
            command.add_argument("item")
        if op in ("insert","extract","ae_request","ae_store","ae_take"):
            command.add_argument("count", type=int)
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
    opts = vars(parser.parse_args())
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
        state = client.state()
        if action == "state":
            print(json.dumps(state, indent=2))
            return
        if action != "stop":
            if state["status"] != "ready":
                parser.error(state.get("reason") or state["status"])
            if state["baritone"]["active"] or state["baritone"]["state"] != "Idle":
                parser.error("Baritone is busy")
            if abs(time.time() * 1000 - state["time"]) > 5000:
                parser.error("Stale snapshot")
        result = client.submit(action, session=state.get("session", ""), **opts)
        print(json.dumps(result))
    except urllib.error.HTTPError as exc:
        parser.error(f"Bridge HTTP {exc.code} - {exc.read().decode(errors='replace')}")
    except (OSError, ValueError) as exc:
        parser.error(f"Cannot use local bridge at {client.url} - {exc}")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
