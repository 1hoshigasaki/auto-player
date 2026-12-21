"""Small standard-library client for the local Auto Player bridge (Python 3.10+)."""

import argparse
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
    walk = commands.add_parser("walk", help="Walk without breaking or placing")
    for axis in "xyz":
        walk.add_argument(axis, type=int)
    mine = commands.add_parser("mine", help="Mine blocks and try to collect nearby drops")
    mine.add_argument("block")
    mine.add_argument("count", type=int, nargs="?", default=1)
    opts = vars(parser.parse_args())
    client = Bridge(opts.pop("port"))
    action = opts.pop("action")
    try:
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
