"""How to win the fights that the way to the next age needs. survival.py says whether a bot is ready, this says how it goes.

    python packs/gtnh/fights.py plan wither | list | cage X Y Z

cage gives the blocks of a wither cage for the command pattern, in parts and in the order to build them. X Y Z is the lowest north west block inside."""
from pathlib import Path
import json, sys

DATA = json.loads((Path(__file__).resolve().parent / "fights.json").read_text(encoding="utf-8"))["fights"]
WALL, SAND, SKULL = "EnderIO:blockReinforcedObsidian:0", "minecraft:soul_sand:0", "minecraft:skull:1"


def cage():
    """{part: [[block, x, y, z]]} around a room of 3 x 4 x 1. The wither is as high as the room and one wide, so it cannot turn into a way out.

    Two holes on the south side: the window in front of the middle skull, shut as soon as the skull is on, and the slit at its feet, where the sword goes in.
    Only faces need the strong block. An edge or a corner that breaks opens no way, because nothing fits through diagonally."""
    room = {(x, y, 0) for x in range(3) for y in range(4)}
    shell = sorted({(x + a, y + b, z + c) for x, y, z in room for a, b, c in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))} - room, key=lambda p: (p[1], p[2], p[0]))
    window, slit = (1, 2, 1), (1, 0, 1)
    body = [(1, 0, 0), (0, 1, 0), (1, 1, 0), (2, 1, 0)]
    put = lambda block, cells: [[block, *c] for c in cells]
    return {"shell": put(WALL, [c for c in shell if c not in (window, slit)]), "body": put(SAND, body), "skulls": put(SKULL, [(0, 2, 0), (2, 2, 0)]),
            "last skull": put(SKULL, [(1, 2, 0)]), "window": put(WALL, [window]), "slit": [list(slit)]}


def plan(name):
    if name not in DATA: raise ValueError("Known fights: " + ", ".join(DATA))
    return DATA[name]


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    if args == ["list"]: print("\n".join(f"{k}: {v['what']}, {v['age']}" for k, v in DATA.items()))
    elif len(args) == 2 and args[0] == "plan":
        try: print(json.dumps(plan(args[1]), indent=1))
        except ValueError as e: sys.exit(str(e))
    elif len(args) == 4 and args[0] == "cage":
        x, y, z = map(int, args[1:])
        print(json.dumps({"at": [x, y, z], **cage()}))
    else: sys.exit(__doc__)


if __name__ == "__main__": main()
