"""Where the base should stand. Compares places the bots have surveyed, before the first machine makes moving hard.

    python packs/gtnh/home.py FILE.json      a list of {"at": [x, z], "ground": {...from survey...}, "oil": blocks or null, "ores": [names]}

Humidity comes first: Railcraft water tanks fill by it, and they feed the first boilers. All numbers below are our own choices."""
import json,sys

DAMP=0.8     # From here on a biome is good enough. A tank gives its full 25 L/s at 1.
ROUGH=12     # Blocks of height. More means days of digging, or a platform.
TRIES=8      # Places to look at before settling for a second best one.
FIRST=("copper","tin","iron","coal")

def score(row):
    """(points up to 100, what is wrong with it)"""
    g=row["ground"]; bad=[]; points=45*min(1,g["humidity"]/DAMP)
    if g["humidity"]<DAMP: bad.append(f"{g['biome']} has only {g['humidity']:.0%} humidity")
    if not g["rain"]: points-=20; bad.append("no rain here, so tanks fill slowly or not at all")
    rough=g.get("rough",99); points+=20*max(0,1-rough/(3*ROUGH))
    if rough>ROUGH: bad.append(f"{rough} blocks of height to level")
    points+=10*g["same"]  # A border runs through it: half of the tanks would stand in another biome.
    wet=g["water"]; points+=10 if 0<wet<.4 else 0
    if wet>=.4: bad.append("mostly water")
    elif not wet: bad.append("no lake or river in sight")
    points+=5 if row.get("oil") is not None and row["oil"]<=1000 else 0
    points+=10*sum(any(o in n.lower() for n in row.get("ores",[])) for o in FIRST)/len(FIRST)
    return round(max(0,points),1),bad

def choose(rows,tries=TRIES):
    """The best place. settle is False while a better one may still turn up nearby."""
    if not rows: return dict(settle=False,why="Nothing surveyed yet")
    ranked=sorted(((*score(r),r) for r in rows),key=lambda t:-t[0]); points,bad,best=ranked[0]; g=best["ground"]
    good=g["humidity"]>=DAMP and g["rain"] and g.get("rough",99)<=ROUGH and g["water"]<.4
    return dict(at=best["at"],points=points,bad=bad,settle=good or len(rows)>=tries,why="Damp, rainy and flat" if good else f"Best of {len(rows)}, "+("so we take it" if len(rows)>=tries else "look at more places first"))

if __name__=="__main__":
    if len(sys.argv)!=2: sys.exit(__doc__)
    with open(sys.argv[1],encoding="utf-8") as f: print(json.dumps(choose(json.load(f)),indent=1))
