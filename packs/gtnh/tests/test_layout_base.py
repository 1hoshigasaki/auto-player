"""The base plan has to hold five oxygen lines and two of each other required line at the same time."""
import sys,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(HERE))
import base,layout,lines

WANT=dict(oxygen=5,steel_fast=2,aluminium=2,stainless_steel=2,polyethylene_early=2,sulfuric_acid=2)


class Full(unittest.TestCase):
    def test_everything_stands_together(self):
        book=lines.load(); p=base.plan("iv"); done=[]
        for name,n in WANT.items():
            for _ in range(n): done.append(layout.plan(name,p=p,before=done,book=book))
        for i,l in enumerate(done): self.assertEqual(layout.check(l,p,done[:i],book),[],l["line"])
        places=[(l["hall"],i) for l in done for i in l["slots"]]; self.assertEqual(len(places),len(set(places)))
        at=[tuple(b["at"]) for l in done for b in l["blocks"]]; self.assertEqual(len(at),len(set(at)))
        steam=[n for n in done[4]["nets"] if n["key"].startswith("lane:steam")]; self.assertEqual(len(steam),1)


if __name__=="__main__": unittest.main()
