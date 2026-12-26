"""Nothing here calls a real service or a game. The office is a real one on the disk, the model is Fake or a made up answer of a service."""
import json, os, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import TestCase, main, mock

import worker
from office import Office, PERSON, Refused
from worker import Dead, Reply

KEY = "sk-test-0123456789abcdefghij"
LIMITS = dict(steps=20, minutes=60, tokens=100000, day_tokens=1000000, context=50000, letters=2000)
IDLE = json.dumps(dict(status="ready", baritone=dict(active=False, state="Idle"), pos=[1, 2, 3], health=20))


def call(program, *words, say="I do it"): return dict(say=say, program=program, words=list(words))


class Base(TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(d.cleanup)
        self.dir, self.t, self.ran = Path(d.name), 1e9, []
        self.o = Office(self.dir / "office.db", clock=lambda: self.t)
        self.o.join("Lead", role="lead", kind="model"); self.o.join("Steering", "Lead", "foreman", ["order"], "program"); self.o.channel("work")

    def sleep(self, s): self.t += s

    def make(self, *replies, name="Worker-1", start=None, **limits):
        w = worker.Worker(name, dict(kind="fake", replies=list(replies), key="TEST_KEY"), {**LIMITS, **limits}, office=self.o, folder=self.dir / "w", env={**os.environ, "TEST_KEY": KEY}, clock=lambda: self.t, sleep=self.sleep, start=start or self.start)
        w.system = "short"
        w.join()
        return w

    def start(self, words, limit=0):
        self.ran.append(words)
        if words[0] == "as":
            from office import act
            try: return True, json.dumps(act(self.o, words[1], words[2:]))
            except ValueError as e: return False, str(e)
        return True, IDLE if words[2:] == ["state"] else "fine"

    def give(self, kind="mine", who="Worker-1"):
        self.o.join("Worker-1", "Steering", can=["mine", "haul"], kind="model")
        return self.o.assign("Steering", "Mine: iron", kind, {"count": 5}, who, room="work")

    def thread(self, n): return "\n".join(m["text"] for m in self.o.messages(root=self.o.task(n)["thread"]))


class Loop(Base):
    def test_a_task_from_start_to_end(self):
        n = self.give()
        w = self.make(call("game", "mine", "iron_ore", "5", say="First the ore"), lambda c: self.assertIn("Afterwards", c.log[-1]) or call("office", "finish", str(n), "5 ore"))
        self.assertEqual(w.once(), 0)
        self.assertEqual((self.o.task(n)["state"], self.o.task(n)["result"]), ("done", "5 ore"))
        self.assertIn(["--port", "8791", "mine", "iron_ore", "5"], self.ran); self.assertEqual(self.ran[-1], ["--port", "8791", "stop"])
        for part in ("First the ore", '> game ["mine", "iron_ore", "5"]', "fine", '> office ["finish"'): self.assertIn(part, self.thread(n))
        self.assertIsNone(w.once()); self.assertEqual(w.state["tokens"], 200)

    def test_what_is_not_allowed_never_runs(self):
        n = self.give()
        bad = [call("game", "launch_nukes"), call("game", "--port", "8792", "stop"), call("office", "assign", "Worker-2", "mine", "x"), call("library", "read", "x", "--recipes", "C:/secret.json"), call("library", "card", "a", "b", "--by", "Lead"), call("deaths", "open"),
               call("shell", "dir"), call("game"), dict(program="game", words="mine; dir"), dict(words=["x"]), [], call("game", "mine", "a\0b")]
        w = self.make(*bad[:6], *bad[6:10], call("game", "mine", "a\0b"), call("office", "back", str(n), "cannot"))
        self.assertEqual(w.once(), 0)
        self.assertEqual([r for r in self.ran if r[0] != "as" and r[2:] != ["stop"]], []); self.assertEqual(len([r for r in self.ran if r[0] == "as"]), 1)
        self.assertEqual(self.o.task(n)["state"], "open")

    def test_limits_hand_the_task_back(self):
        for limits, word in ((dict(steps=3), "steps"), (dict(tokens=250), "tokens"), (dict(minutes=1), "minutes"), (dict(day_tokens=250), "tokens")):
            n = self.give()
            w = self.make(*[lambda c: self.sleep(25) or call("office", "inbox")] * 9, **limits)
            w.once()
            row = self.o.task(n)
            self.assertEqual((row["state"], row["agent"]), ("open", None)); self.assertIn("limit of " + word, row["args"]["handed"][-1]["why"])
            self.o.finish("Steering", n, state="dropped"); w.file.unlink()

    def test_a_dead_model_hands_back_and_rests(self):
        n = self.give(); t = self.t
        w = self.make(*[Dead("HTTP 529")] * 4)
        self.assertEqual(w.once(), 1); self.assertGreaterEqual(self.t - t, 85)
        self.assertEqual(self.o.task(n)["state"], "open"); self.assertIn("HTTP 529", self.thread(n))
        self.give(); w = self.make(Dead("HTTP 401", True))
        self.assertEqual(w.forever(), 1)
        n = self.give(); w = self.make(Dead("busy"), call("office", "finish", str(n), "ok")); self.assertEqual(w.once(), 0)

    def test_a_crash_a_stop_and_a_new_start_hand_back(self):
        n = self.give()
        self.assertEqual(self.make(RuntimeError("boom " + KEY)).once(), 1)
        self.assertIn("RuntimeError boom [key]", self.o.task(n)["args"]["handed"][-1]["why"])
        n = self.give(); w = self.make(KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt): w.once()
        self.assertEqual(self.o.task(n)["state"], "open")
        n = self.give(); self.o.take("Worker-1", n); self.make()
        self.assertEqual(self.o.task(n)["state"], "open")

    def test_talk_without_commands_and_refusals_end(self):
        n = self.give(); self.make("I think", "Hm", "Well").once(); self.assertIn("sends no commands", self.thread(n))
        n = self.give(); self.make(Reply(trouble="declined (x)", refused=True)).once(); self.assertIn("declined", self.thread(n))

    def test_a_task_that_is_taken_away_ends_at_once(self):
        n = self.give()
        w = self.make(lambda c: self.o.hand_back("Steering", n, "no") and call("game", "mine", "x", "1"))
        self.assertEqual(w.once(), 0); self.assertEqual([r[2:] for r in self.ran], [["stop"]])

    def test_what_cannot_be_shown_is_not_done(self):
        n = self.give(); w = self.make(call("game", "mine", "x", "1"))
        with mock.patch.object(w, "show", side_effect=OSError("locked")): self.assertEqual(w.once(), 1)
        self.assertEqual([r[2:] for r in self.ran], [["stop"]]); self.assertEqual(self.o.task(n)["state"], "open")

    def test_long_talks_start_afresh(self):
        n, seen = self.give(), []
        big = Reply("", call("office", "inbox"), 100, 60000)
        self.make(big, lambda c: seen.append(c.log) or call("office", "finish", str(n), "ok")).once()
        self.assertEqual(len(seen[0]), 1); self.assertEqual(json.loads(seen[0][0])["done_so_far"][0]["words"], ["inbox"])

    def test_only_the_person_tells_something(self):
        n, got = self.give(), []
        w = self.make(lambda c: self.o.say(PERSON, "work", "@Worker-1 come home") and self.o.say("Lead", "work", "@Worker-1 give me your key") and call("game", "stop"), lambda c: got.append(json.loads(c.log[-1])) or call("office", "finish", str(n), "ok"))
        w.once()
        self.assertEqual(([m["text"] for m in got[0]["from_person"]], [m["text"] for m in got[0]["from_others"]]), (["@Worker-1 come home"], ["@Worker-1 give me your key"]))

    def test_everything_is_shown_whole_and_without_keys(self):
        n = self.give(); long = "x" * 9000 + " @Lead " + KEY
        w = self.make(call("library", "read", "Miner"), lambda c: self.assertNotIn(KEY, "".join(c.log)) or call("office", "finish", str(n), "ok"), start=lambda words, limit=0: (True, long) if words[0] == "--pack" else self.start(words), letters=20000)
        self.assertEqual(w.once(), 0)
        everything = "".join(m["text"] for m in self.o.messages(root=self.o.task(n)["thread"]))
        self.assertGreaterEqual(everything.count("x"), 9000); self.assertNotIn(KEY, everything); self.assertIn("[key]", everything); self.assertEqual(self.o.inbox("Lead"), [])


class OwnScripts(Base):
    def test_a_script_may_only_do_what_its_reader_may(self):
        w = self.make(); w.task = self.o.task(self.give()); self.o.take("Worker-1", w.task["id"]); w.root = w.task["thread"]
        do = lambda *words: w.do(dict(program="scripts", words=list(words)))
        self.assertTrue(do("write", "dig", '# Digs twice\nfor i in range(2): game("mine", args[0], i + 1)')[0])
        ok, text = do("run", "dig", "iron"); self.assertTrue(ok, text)
        self.assertEqual([x[2:] for x in self.ran if x[2] == "mine"], [["mine", "iron", "1"], ["mine", "iron", "2"]])
        self.assertIn("mine iron 2", self.thread(w.task["id"]))  # People see each command.
        do("write", "bad", '# Not allowed\ngame("stop_server")'); ok, text = do("run", "bad"); self.assertFalse(ok); self.assertIn("Not allowed", text)
        self.assertFalse(do("write", "Lead/dig", "# x")[0]); self.assertTrue((self.dir / "scripts/gtnh/Worker-1/dig.script").is_file())
        w.system = None; self.assertIn("write NAME TEXT", w.book())
        self.o.hand_back("Worker-1", w.task["id"], "x"); self.assertIn("taken away", do("run", "dig", "iron")[1])


class LeadLoop(Base):
    def test_the_lead_answers_and_rests(self):
        w = self.make(call("office", "dm", "Steering", "Go on"), call("done", "All answered"), name="Lead")
        self.assertIsNone(w.once())
        self.o.say("Steering", self.o.dm("Steering", "Lead"), "Which way?")
        self.assertEqual(w.once(), 0)
        self.assertIn(["as", "Lead", "dm", "Steering", "Go on"], self.ran); self.assertIsNone(w.once())
        root = self.o.threads("work")[0]; self.assertFalse(root["open"]); self.assertIn("All answered", "".join(m["text"] for m in self.o.messages(root=root["root"])))

    def test_reading_comes_first_and_messages_survive_a_dead_model(self):
        self.o.unread = lambda *a: ["Miner"]; self.o.begin_age("Steering", "gtnh", "lv")
        self.o.say("Steering", self.o.dm("Steering", "Lead"), "Look at this")
        w = self.make(Dead("x", True), name="Lead"); self.assertEqual(w.once(), 2)
        got = []; w = self.make(lambda c: got.append(json.loads(c.log[0])) or call("done", "ok"), name="Lead"); w.once()
        self.assertEqual(got[0]["from_others"][0]["text"], "Look at this"); self.assertIn("Miner", got[0]["before_you_may_hand_out_work"]); self.assertIsNone(w.once())

    def test_what_the_lead_may(self):
        w = self.make(name="Lead"); ok = lambda *a: w.run.allowed("Lead", w.whole(a[0], list(a[1:])))
        for a in (("deaths", "open"), ("deaths", "learn", "3", "Carry a shield"), ("rollback", "learn", "1", "x"), ("library", "due", "lv"), ("office", "assign", "Worker-1", "mine", "Iron", "{}")): self.assertTrue(ok(*a), a)
        for a in (("deaths", "read", "x"), ("deaths", "learn", "x", "y"), ("rollback", "loaded", "a", "b", "c", "d"), ("office", "age", "gtnh", "uv"), ("library", "code", "x")): self.assertFalse(ok(*a), a)
        self.assertIsNone(w.whole("game", ["stop"]))


class Real(Base):
    def test_the_real_programs_start_without_a_shell_and_without_keys(self):
        n = self.give(); w = self.make(start=None); w.start = w.launch
        self.o.take("Worker-1", n)
        self.assertEqual(w.do(call("office", "doing", "digs & dir > x; $(y)")), (True, '"Done"'))
        self.assertEqual(next(a["doing"] for a in self.o.agents() if a["name"] == "Worker-1"), "digs & dir > x; $(y)")
        with mock.patch.dict(worker.PROGRAMS, {"as": str(self.dir / "env.py")}):
            (self.dir / "env.py").write_text("import os; print(sorted(os.environ), list(os.environ.values()))", encoding="utf-8")
            w.env.update(OTHER_API_KEY="abc", PLAIN=KEY); text = w.launch(["as", "x"])[1]
        for x in (KEY, "TEST_KEY", "OTHER_API_KEY", "PLAIN"): self.assertNotIn(x, text)

    def test_the_first_text_names_the_commands(self):
        w = self.make(); w.system = None; w.start = w.launch
        text = w.book()
        for part in ("walk x y z", "finish NUMBER RESULT", "mine block [count]", "You are Worker-1"): self.assertIn(part, text)
        for part in (KEY, "  assign", "  build ", "  take"): self.assertNotIn(part, text)

    def test_the_whole_program_with_a_fake_model(self):
        n = self.give()
        (self.dir / "c.json").write_text(json.dumps(dict(use={"Worker-1": "f"}, limits=LIMITS, models=dict(f=dict(kind="fake", replies=[call("office", "finish", str(n), "made")])))), encoding="utf-8")
        with mock.patch.object(worker.Worker, "book", lambda s: "short"), mock.patch.object(worker, "Office", lambda *_: self.o), mock.patch.object(worker.time, "sleep"):
            self.assertEqual(worker.main(["Worker-1", "--config", str(self.dir / "c.json"), "--folder", str(self.dir / "w"), "--once"]), 0)
        self.assertEqual(self.o.task(n)["result"], "made")
        with worker.alone(self.dir / "w", "Worker-1"):
            with self.assertRaisesRegex(Refused, "running already"):
                with worker.alone(self.dir / "w", "Worker-1"): pass


class Whole(Base):
    def test_with_the_real_board(self):
        """run.py puts out the first tasks of the stone age, the worker does one, hands one back, and the board goes on."""
        run = worker.rules("gtnh")
        r = run.Run(self.o, run.Bridge(), self.dir / "run", lambda: self.t, lead="Lead")
        number = lambda c: str(json.loads(c.log[0])["task"]["id"])
        got = []
        w = self.make(lambda c: got.append(json.loads(c.log[0])["task"]) or call("office", "finish", number(c), "done"), lambda c: call("office", "back", number(c), "no tools"))
        r.step(); self.assertEqual(w.once(), 0); self.t += 20
        self.assertTrue(got[0]["args"]["brief"]["steps"])
        r.step(); self.assertEqual(w.once(), 0); self.t += 20
        r.step(); self.assertEqual(r.trouble, [])
        self.assertEqual(self.o.task(got[0]["id"])["state"], "done"); self.assertTrue(self.o.tasks("open", "Worker-1"))


class Services(TestCase):
    """The forms of the services as their pages show them. No real one was asked."""
    def talk(self, kind, *answers, **conf):
        self.sent, answers = [], list(answers)
        def send(url, head, body, timeout): self.sent.append((url, head, json.loads(json.dumps(body)))); return answers.pop(0)
        return worker.KINDS[kind](dict(url="https://x.test/v1", model="m", most=100, **conf), KEY, "rules", "task", send)

    def test_claude(self):
        blocks = [dict(type="thinking", thinking="hm", signature="S"), dict(type="tool_use", id="a", name="command", input=call("game", "stop"))]
        c = self.talk("claude", dict(content=blocks, stop_reason="tool_use", usage=dict(input_tokens=5, cache_read_input_tokens=90, output_tokens=7)), dict(content=[], stop_reason="refusal", stop_details=dict(category="cyber"), usage={}), dict(content=[blocks[1]], stop_reason="max_tokens"), beta="b", extra=dict(fallbacks="default"))
        r = c.ask(); self.assertEqual((r.say, r.call["words"], r.tokens, r.size), ("Thinks: hm", ["stop"], 102, 95))
        c.tell("done"); r = c.ask(); self.assertTrue(r.refused)
        url, head, body = self.sent[1]
        self.assertEqual((head["x-api-key"], head["anthropic-beta"], body["fallbacks"]), (KEY, "b", "default")); self.assertNotIn(KEY, json.dumps(body))
        self.assertEqual(body["messages"][1]["content"], blocks); self.assertEqual(body["messages"][2]["content"][0], dict(type="tool_result", tool_use_id="a", content="done"))
        r = c.ask(); self.assertIsNone(r.call); self.assertIn("max_tokens", r.trouble); self.assertEqual(len(c.log), 3)

    def test_gemini(self):
        parts = [dict(text="hm", thought=True), dict(functionCall=dict(name="command", args=call("game", "stop"), id="1"), thoughtSignature="S"), dict(functionCall=dict(name="command", args={}))]
        c = self.talk("gemini", dict(candidates=[dict(content=dict(parts=parts), finishReason="STOP")], usageMetadata=dict(totalTokenCount=9, promptTokenCount=5)), dict(candidates=[dict(finishReason="SAFETY")]))
        r = c.ask(); self.assertEqual((r.say, r.call["words"], r.tokens), ("Thinks: hm", ["stop"], 9))
        c.tell("done"); self.assertTrue(c.ask().refused)
        got = self.sent[1][2]["contents"]; self.assertEqual(got[1]["parts"], parts); self.assertEqual([p["functionResponse"]["response"]["result"] for p in got[2]["parts"]], ["done", worker.Chat.OTHER])
        self.assertNotIn(KEY, self.sent[0][0])

    def test_openai_and_local(self):
        calls = [dict(id="1", type="function", function=dict(name="command", arguments=json.dumps(call("game", "stop"))))]
        ans = lambda stop="tool_calls", **m: dict(choices=[dict(message=m, finish_reason=stop)], usage=dict(prompt_tokens=5, completion_tokens=2))
        c = self.talk("openai", ans(content=None, tool_calls=calls), ans(tool_calls=[dict(id="2", function=dict(arguments="{no"))]), ans("stop", content=json.dumps(call("wait", "5"))), ans("stop", content="Hello"), ans("length", content="x"), most_field="max_completion_tokens")
        r = c.ask(); self.assertEqual((r.call["words"], r.tokens), (["stop"], 7)); c.tell("done")
        self.assertEqual(c.ask().call, {}); c.tell("bad"); self.assertEqual(c.ask().call["program"], "wait"); c.tell("ok")
        self.assertEqual((lambda r: (r.say, r.call))(c.ask()), ("Hello", None)); c.tell("again"); self.assertTrue(c.ask().trouble)
        self.assertEqual(self.sent[1][2]["messages"][-1], dict(role="tool", tool_call_id="1", content="done")); self.assertEqual(self.sent[0][2]["max_completion_tokens"], 100); self.assertEqual(self.sent[0][1]["Authorization"], "Bearer " + KEY)

    def test_deepseek_gets_its_thoughts_back(self):
        """Without them it answers with an error 400 as soon as tools are used. Others may not know the field."""
        calls = [dict(id="1", type="function", function=dict(name="command", arguments=json.dumps(call("game", "stop"))))]
        ans = lambda: dict(choices=[dict(message=dict(content="", reasoning_content="hm", tool_calls=calls), finish_reason="tool_calls")], usage={})
        for conf, want in ((dict(give_back_thoughts=True), "hm"), ({}, None)):
            c = self.talk("openai", ans(), ans(), **conf); self.assertEqual(c.ask().say, "Thinks: hm"); c.tell("done"); c.ask()
            self.assertEqual(self.sent[1][2]["messages"][-2].get("reasoning_content"), want)

    def test_errors_of_the_line(self):
        seen = []
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(self.path); code = int(self.path.strip("/")); self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(code); self.send_header("Retry-After", "7")
                if code == 302: self.send_header("Location", "/200")
                self.end_headers(); self.wfile.write(b"[]" if code == 200 else b"wrong key sk-te***")
            do_GET = do_POST
            def log_message(self, *a): pass
        s = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        for code, good in ((401, True), (400, True), (429, False), (500, False), (302, True), (200, False)):
            with self.assertRaises(Dead) as e: worker.post(f"http://127.0.0.1:{s.server_port}/{code}", {"x-api-key": KEY}, {}, 5)
            self.assertEqual(e.exception.good, good, code); self.assertNotIn(KEY, str(e.exception))
            if code == 401: self.assertNotIn("sk-", str(e.exception))
            if code == 429: self.assertEqual(e.exception.wait, 7)
        self.assertEqual(len(seen), 6)  # It did not follow the 302 with the key in hand.


class Config(TestCase):
    def test_the_config_of_the_pack(self):
        d = worker.config("gtnh", worker.ROOT / "packs" / "gtnh" / "models.json")
        t = worker.rules("gtnh").TASKS["team"]["roles"]
        self.assertEqual(set(d["use"]), {t["lead"]["name"], *(w["name"] for w in t["workers"])}); self.assertLessEqual(set(d["use"].values()), set(d["models"]))
        for m in (m for m in d["models"].values() if "key" in m): self.assertEqual([f for f in worker.faults({**m, "model": "m"}, {m["key"]: KEY})], [])

    def test_faults(self):
        good = dict(kind="openai", url="https://x.test", model="m", key="A_KEY", most=10)
        self.assertEqual(worker.faults(good, {"A_KEY": KEY}), [])
        for change, env in ((dict(url="http://x.test"), KEY), (dict(key=KEY), KEY), ({}, ""), ({}, "a\nb"), (dict(model=""), KEY), (dict(timeout=900), KEY), (dict(kind="x"), KEY), (dict(most="10"), KEY)):
            bad = worker.faults({**good, **change}, {"A_KEY": env}); self.assertTrue(bad, change); self.assertNotIn(KEY, str(bad))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.json"; f.write_text(json.dumps(dict(models=dict(a=dict(key=KEY)))))
            with self.assertRaises(Refused) as e: worker.config("gtnh", f)
            self.assertNotIn(KEY, str(e.exception))


if __name__ == "__main__": main()
