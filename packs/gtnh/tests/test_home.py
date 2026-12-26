import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import home

def at(x,**more):
    g=dict(biome="Plains",humidity=.4,rain=True,rough=5,same=1,water=.1); g.update({k:v for k,v in more.items() if k in g}); return dict(at=[x,0],ground=g,**{k:v for k,v in more.items() if k not in g})

class HomeTest(unittest.TestCase):
    def test_damp_beats_flat(self):
        r=home.choose([at(1,rough=0),at(2,biome="Swampland",humidity=.9,rough=8)]); self.assertEqual((r["at"],r["settle"]),([2,0],True))
    def test_a_dry_place_only_after_looking_around(self):
        self.assertFalse(home.choose([at(1)])["settle"]); r=home.choose([at(i) for i in range(home.TRIES)]); self.assertTrue(r["settle"]); self.assertIn("humidity",r["bad"][0])
    def test_no_rain_mountain_or_sea(self):
        for bad in (dict(rain=False),dict(rough=40),dict(water=.9)): self.assertFalse(home.choose([at(1,humidity=.9,**bad)])["settle"],bad)
    def test_ores_and_oil_break_a_tie(self): self.assertEqual(home.choose([at(1,humidity=.9),at(2,humidity=.9,oil=300,ores=["Copper Ore","Tin Ore"])])["at"],[2,0])
    def test_nothing_seen(self): self.assertFalse(home.choose([])["settle"])

if __name__=="__main__": unittest.main()
