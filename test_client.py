import argparse,re,unittest
from pathlib import Path
import client as C

JAVA=Path(__file__).parent/"mods/forge-1.7.10/src/main/java/dev/autoplayer/core/Command.java"
def ask(*line):
    p=argparse.ArgumentParser(exit_on_error=False); C.words(p.add_subparsers(dest="action",required=True)); o=vars(p.parse_args([str(x) for x in line]))
    if "at" in o: o.update(zip("xyz",o.pop("at")))
    return o

class Fake:
    def __init__(self,*states): self.states=list(states)
    def state(self):
        s=self.states.pop(0) if len(self.states)>1 else self.states[0]
        if isinstance(s,Exception): raise s
        return s
old=dict(session="A",result={},events=[{"text":"Entered a private world"}])

class ClientTest(unittest.TestCase):
    def test_words_send_exactly_the_fields_of_the_bridge(self):
        text=JAVA.read_text(encoding="utf-8"); must,may={},{}
        for actions,fields in re.findall(r'^        add\("([^"]+)"((?:,"[^"]+")*)\);',text,re.M):
            for a in actions.split(): must[a]=set(re.findall(r'"([^"]+)"',fields))
        for line in re.findall(r'^            (case .*?return set\(.*?\);)',text,re.M):
            for a in re.findall(r'case "([^"]+)"',line): may[a]=set(re.findall(r'"([^"]+)"',line.split("return")[1]))
        for a,(_,need,more) in C.NEW.items():
            self.assertEqual(set(need.split()),must[a],a)
            self.assertLessEqual({f for w in more.split() for f in ("xyz" if w=="at" else [w])},may.get(a,set()),a)
    def test_what_was_not_given_is_not_sent(self):
        self.assertEqual(ask("use","a:b"),dict(action="use",item="a:b"))
        self.assertEqual(ask("use","a:b","--at",1,-2,3,"--side","up","--kind","sneak"),dict(action="use",item="a:b",x=1,y=-2,z=3,side="up",kind="sneak"))
        self.assertEqual(ask("compare",1,2,3,'[["minecraft:stone",0,0,0]]')["blocks"],[["minecraft:stone",0,0,0]])
        self.assertEqual(ask("modify",1,2,3,"a:b","c:d","e:f")["parts"],["c:d","e:f"])
    def test_launch_waits_for_the_landing_in_the_new_world(self):
        done=dict(action="land",ok=True,data={"moved":{}})
        flying=dict(session="A",reason="In flight",result=dict(action="launch",ok=True),events=[{"text":"Started"}])
        self.assertEqual(C.arrive(Fake(flying,OSError(),dict(session="",events=[]),dict(session="B",result={},events=[]),dict(session="B",result=done,events=[])),old,pause=0),done)
        # A landing from before the start is not this one.
        with self.assertRaisesRegex(ValueError,"No landing"): C.arrive(Fake({**old,"result":done}),{**old,"result":done},seconds=.05,pause=0)
    def test_a_launch_that_is_refused_ends_at_once(self):
        with self.assertRaisesRegex(ValueError,"no fuel"): C.arrive(Fake({**old,"result":dict(action="launch",ok=False,error="no fuel")}),old,pause=0)
        with self.assertRaisesRegex(ValueError,"stale"): C.arrive(Fake({**old,"events":[{"text":"Rejected · stale session"}]}),old,pause=0)

if __name__=="__main__": unittest.main()
