"""The programs of the plans, played by stand-ins. No real one was started."""
from pathlib import Path
from unittest import TestCase, main
import json, os, sys, tempfile, time

import plans, worker

CALL = dict(say="Hi", program="game", words=["stop"])
J = json.dumps


class Talk(TestCase):
    def talk(self, kind, *answers, **conf):
        self.sent, answers = [], list(answers)
        def send(words, text, folder, timeout): self.sent.append((words, text, folder)); return answers.pop(0)
        worker.PLANS[kind].signed.clear()
        return worker.PLANS[kind](dict(dict(program="P", model="m"), **conf), "", "rules", "task", send)

    def test_claude(self):
        ok = (0, J(dict(authMethod="claude.ai")), ""); got = lambda **k: (0, J(dict(dict(is_error=False, session_id="talk-0001", usage=dict(input_tokens=5, cache_read_input_tokens=90, output_tokens=7)), **k)), "")
        c = self.talk("claude_plan", ok, got(structured_output=CALL), got(result="No thanks", structured_output=None), got(result="", stop_reason="refusal"))
        r = c.ask(); self.assertEqual((r.call, r.tokens), (CALL, 102)); words = self.sent[1][0]
        self.assertEqual(words[words.index("--tools") + 1], ""); self.assertNotIn("--resume", words); self.assertEqual(self.sent[1][1], "task"); self.assertIn("rules", Path(self.sent[1][2], "rules.md").read_text())
        c.tell("done"); r = c.ask(); self.assertEqual((r.call, r.say), (None, "No thanks")); self.assertEqual((self.sent[2][0][-2:], self.sent[2][1]), (["--resume", "talk-0001"], "done"))
        c.tell("x"); self.assertTrue(c.ask().refused)

    def test_only_with_a_plan(self):
        for kind, out in (("claude_plan", J(dict(authMethod="api_key"))), ("claude_plan", "{}"), ("codex", "Logged in using an API key")):
            c = self.talk(kind, (0, out, ""))
            with self.assertRaises(worker.Dead) as e: c.ask()
            self.assertTrue(e.exception.good); self.assertEqual(len(self.sent), 1)

    def test_codex(self):
        def out(n, *items): return 0, "\n".join(["noise", J(dict(type="thread.started", thread_id="talk-0002")), *(J(dict(type="item.completed", item=i)) for i in items), J(dict(type="turn.completed", usage=dict(input_tokens=n, output_tokens=0)))]), ""
        say = dict(type="agent_message", text=J(CALL))
        c = self.talk("codex", (0, "", "Logged in using ChatGPT"), out(1000, dict(type="reasoning", text="hm"), say), out(1500, say), out(2000, dict(type="command_execution", command="dir"), say))
        r = c.ask(); self.assertEqual((r.call, r.tokens), (CALL, 1000)); self.assertEqual(self.sent[1][0][-1], "-"); c.tell("done")
        self.assertEqual(c.ask().tokens, 500); self.assertEqual(self.sent[2][0][-3:], ["resume", "talk-0002", "-"]); c.tell("x")
        with self.assertRaises(worker.Dead) as e: c.ask()
        self.assertTrue(e.exception.good); self.assertIn("command_execution", str(e.exception))

    def test_antigravity(self):
        def out(tool="", agent="bot", **k): return 0, "\n".join([J(dict(event="init", init=dict(agent=agent, tools=["run_command"]))), *([J(dict(event="step_update", step_update=dict(step_type="tool", tool_name=tool)))] if tool else []), J(dict(event="result", result=dict(dict(conversation_id="talk-0003", status="SUCCESS", response=J(CALL) + "\n", usage=dict(total_tokens=900)), **k)))]), ""
        c = self.talk("antigravity", out(), out("run_command"), out(agent=None))
        self.assertEqual(c.ask().call, CALL); self.assertEqual(json.loads(self.sent[0][1])["message"]["content"], "task"); self.assertIn("excludeDefaultComponents: true", Path(self.sent[0][2], ".agents/agents/bot.md").read_text()); c.tell("x")
        with self.assertRaises(worker.Dead) as e: c.ask()
        self.assertIn("run_command", str(e.exception)); self.assertIn("talk-0003", self.sent[1][0])
        with self.assertRaises(worker.Dead): c.ask()

    def test_used_up_waits_and_no_sign_in_stops(self):
        for text, good, wait in (("You've hit your session limit", False, 300), ("authentication required", True, 0), ("socket closed", False, 0)):
            c = self.talk("antigravity", (1, "", text))
            with self.assertRaises(worker.Dead) as e: c.ask()
            self.assertEqual((e.exception.good, e.exception.wait), (good, wait))

    def test_keys_stay_here(self):
        env = dict(PATH="p", OPENAI_API_KEY="x", ANTHROPIC_BASE_URL="x", CLAUDECODE="1", CODEX_HOME="h", MY_TOKEN="x", GEMINI_API_KEY="x", USERPROFILE="u")
        self.assertEqual(plans.clean(env), dict(PATH="p", CODEX_HOME="h", USERPROFILE="u"))

    def test_a_real_process(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = plans.run([sys.executable, "-X", "utf8", "-c", "import sys; print(sys.stdin.read().upper(), sys.argv[1])", J(CALL)], "ü", d, 20); self.assertEqual((code, out.strip()), (0, "Ü " + J(CALL)))
            t = time.monotonic(); code, _, _ = plans.run([sys.executable, "-c", "import subprocess,sys; subprocess.run([sys.executable,'-c','import time; time.sleep(30)'])"], "", d, 1); self.assertIsNone(code); self.assertLess(time.monotonic() - t, 15)

    def test_config(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "claude.cmd"; f.write_text(""); self.assertIn(".exe", " ".join(worker.faults(dict(kind="claude_plan", model="m", program=str(f)))))
        self.assertEqual(worker.faults(dict(kind="codex", model="m", program=__file__)), []); self.assertTrue(worker.faults(dict(kind="codex", model="a b", program=__file__))); self.assertTrue(worker.faults(dict(kind="codex", model="m", program="nowhere")))


if __name__ == "__main__": main()
