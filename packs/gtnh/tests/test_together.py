"""The parts were written separately. Here they have to agree with each other."""
import json, sys, unittest
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
import base, lines, power

AGES=["steam","lv","mv","hv","ev","iv"]
def read(name): return json.loads((HERE/f"{name}.json").read_text(encoding="utf8"))


class Together(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines,cls.progression=lines.load(),read("progression")
        cls.furnaces,cls.eu=dict.fromkeys(AGES,0),dict.fromkeys(AGES,0)
        for name,line in cls.lines["lines"].items():
            p=lines.plan(cls.lines,name)
            cls.furnaces[line["age"]]+=sum(m["count"] for m in p["machines"] if m["machine"]=="electric_blast_furnace")
            cls.eu[line["age"]]+=p["average_eu"]

    def test_the_hall_has_room_for_every_blast_furnace_of_the_lines(self):
        """The base had 8 places in all, and the lines of HV alone want 13 more than the 9 before."""
        hall=next(p for p in base.plan("iv")["plots"] if p["id"]=="smelting")
        places=[s["age"] for s in hall["slots"] if s["key"]=="ebf"]
        for n,age in enumerate(AGES[1:4],2):
            self.assertGreaterEqual(sum(a in AGES[:n] for a in places),sum(self.furnaces[a] for a in AGES[:n]),age)

    def test_power_covers_the_lines_with_reserve(self):
        for n,age in enumerate(AGES[1:],2):
            self.assertGreaterEqual(power.target(age.upper() if age!="iv" else "IV"),1.9*sum(self.eu[a] for a in AGES[:n]),age)

    def test_coils_and_volts_are_the_same_everywhere(self):
        name=lambda s: s.lower().replace("-alloy","")
        heat={name(k):v["heat"] for k,v in power.DATA["coils"].items()} if isinstance(next(iter(power.DATA["coils"].values())),dict) else {name(k):v for k,v in power.DATA["coils"].items()}
        for coil,k,_ in self.lines["coils"]: self.assertEqual(heat[name(coil)],k,coil)
        for coil in self.progression["coils"]:
            n=name(coil.get("name") or coil.get("coil") or coil.get("id")); self.assertEqual(heat[n],coil["heat"],n)
        volts=dict(zip(power.DATA["tiers"]["names"],power.DATA["tiers"]["volts"]))
        for tier,v in self.lines["tiers"].items(): self.assertEqual({k.lower(): x for k,x in volts.items()}[tier],v)
        for tier,v in read("base")["tiers"].items(): self.assertEqual(volts[tier],v)

    def test_all_parts_mean_the_same_version(self):
        self.assertEqual({read(n)["version"] for n in ("base","lines","ores","progression","tasks")}-{"2.9.x"},{"2.9.3"})


if __name__=="__main__": unittest.main()
