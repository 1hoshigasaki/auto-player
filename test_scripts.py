import tempfile
from pathlib import Path
from unittest import TestCase, main
import scripts as S


def run(text, *args, answers=None, **tools):
    did = []
    def command(program, words):
        did.append((program, words)); return (answers or {}).get(words[0], (True, "{}"))
    return S.Script(text, dict(S.tools(command, lambda n: '{"idle":true}', did.append), **tools), args).run(), did


class Language(TestCase):
    def test_a_real_script(self):
        """Mines what is missing, looks at the answer, and stops when the bag is full."""
        got, did = run('''# Fetch ore until there is enough
def missing(name, want):
    have = 0
    for row in game("state")["bag"]:
        if row["id"] == name: have += row["count"]
    return max(0, want - have)
total = 0
for name, want in [["iron", 64], ["tin", 5]]:
    n = missing(name, want)
    if n == 0: continue
    game("mine", name, n)
    total += n
say(f"{total} ore for {args[0]}")
return {"total": total, "names": [x.upper() for x in ["a", "b"] if x != "b"]}
''', "me", answers={"state": (True, '{"bag":[{"id":"iron","count":10},{"id":"tin","count":9}]}')})
        self.assertEqual(got, {"total": 54, "names": ["A"]})
        self.assertEqual([d for d in did if d != ("game", ["state"])], [("game", ["mine", "iron", "54"]), "54 ore for me"])

    def test_a_failure_ends_it_unless_it_was_expected(self):
        bad = {"mine": (False, "no pickaxe")}
        with self.assertRaisesRegex(S.Wrong, "no pickaxe"): run('game("mine","x")', answers=bad)
        self.assertEqual(run('return try_game("mine","x") is None', answers=bad)[0], True)

    def test_no_way_out(self):
        for t in ("import os", "from os import path", "open('x')", "eval('1')", "__import__('os')", "().__class__", "''.format", "'{0.__class__}'.format(1)", "x=len\nx.__self__", "(lambda: 1)()",
                  "class A: pass", "with 1: pass", "try:\n pass\nexcept: pass", "getattr(1,'real')", "f'{1:>999999999}'", "'%999999999d' % 1", "global x", "del args", "args.__class__", "game.__globals__", "b'x'", "@len\ndef f(): pass",
                  "print(*args)", "[].sort(key=len)", "{**{}}"):
            with self.subTest(t), self.assertRaises(S.Wrong): run(t)

    def test_it_always_ends(self):
        for t in ("while True: pass", "def f(): return f()\nf()", "x='a'*10\nwhile True: x=x*10", "x=9\nwhile True: x=x*x", "2**9", "range(10**9)", "x=[1]\nwhile True: x=[x,x]\nstr(x)", "x=[]\nx.append(x)\nstr(x)",
                  "x=[]\nfor i in range(40000): x=x+['a'*1000+str(i)]", "x='a'*1000\nx=x.replace('a',x)\nx=x.replace('a',x)", "while True: game('state')", "while True: wait(1)", "while True: say('x')", "y=[]\nx=[y]*9000\nfor i in range(9000): y.append(i)\nstr(x)",
                  "(" * 500 + "1" + ")" * 500, "break", "x=1/0", "x={}['a']"):
            with self.subTest(t[:40]), self.assertRaises(S.Wrong): run(t)

    def test_time_is_limited(self):
        now = [0]
        def wait(n): now[0] += 400; return 1
        with self.assertRaisesRegex(S.Wrong, "minutes"): S.Script("while True: wait(1)", {"wait": wait}, clock=lambda: now[0]).run()


class Folders(TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup); self.d = Path(d.name)
        self.a, self.b = S.Shelf("gtnh", "Lead", self.d), S.Shelf("gtnh", "Worker-1", self.d)

    def test_everybody_reads_only_the_owner_writes(self):
        self.a.write("full_bag", "# Fills the bag\nreturn 1")
        self.assertEqual(self.b.rows(), "Lead/full_bag: Fills the bag"); self.assertIn("return 1", self.b.read("Lead/full_bag"))
        for f in (lambda: self.b.write("Lead/full_bag", "# mine"), lambda: self.b.delete("Lead/full_bag"), lambda: self.b.read("full_bag")):
            with self.assertRaises(S.Wrong): f()
        self.a.write("full_bag", "# Fills the bag\nreturn 2"); self.assertIn("return 1", (self.d / "gtnh/Lead/full_bag.old").read_text())
        self.a.delete("full_bag"); self.assertEqual(self.a.rows(), "No scripts yet")

    def test_no_name_leads_elsewhere(self):
        for n in ("../x", "../../worker", "..", "C:/x", "a/b/c", "x.py", "con", "x:y", "\\\\x\\y", "", "Lead/../x", "x\0"):
            with self.subTest(n), self.assertRaises(S.Wrong): self.a.write(n, "# x")

    def test_what_cannot_be_read_is_not_saved(self):
        for t in ("# x\nif", "return 1", "# " + "x" * 30000):
            with self.assertRaises(S.Wrong): self.a.write("x", t)


if __name__ == "__main__": main()
