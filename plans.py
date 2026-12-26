"""Lets a bot think with a plan instead of an API key: Claude Code (claude), Codex (codex) and Antigravity CLI (agy, Google AI plans).

Each is the unchanged program of its maker, signed in by a person in its own window. Nothing here reads, copies or keeps a sign-in.
Every step starts the program once, goes on with the same talk, and wants back one JSON object: the command. The program gets no tools of its own,
because what it reads comes from a game. It sits in an empty folder, and when it uses a tool all the same, the bot stops.

Variables with keys are taken away from it, otherwise it would quietly bill an API account instead of the plan.
"""
from pathlib import Path
import json, os, re, shutil, subprocess, tempfile

END = "\n\nHere the tool `command` is your answer itself. Answer with nothing but one JSON object with say, program and words. You have no other tools."
SIGN_IN = re.compile(r"not (logged|signed) in|log ?in|sign(ed)?[ -]in|authenticat|unauthori[sz]ed|\b401\b|\b403\b", re.I)
SPENT = re.compile(r"(usage|session|weekly|rate) limit|quota|too many requests|\b429\b", re.I)
KEEP = ("CLAUDE_CONFIG_DIR", "CODEX_HOME")
QUIET = {"ask_permission", "finish", "structured_output"}  # Tools of Antigravity that cannot touch anything.


def clean(env):
    """Without keys, and without what the program around this one told its own children."""
    bad = re.compile(r"^(ANTHROPIC|CLAUDE|OPENAI|CODEX|AZURE_OPENAI|GEMINI|GOOGLE|AWS|DASHSCOPE)|KEY$|TOKEN$|SECRET|PASSWORD", re.I)
    return {k: v for k, v in env.items() if k in KEEP or not bad.search(k)}


def find(name):
    """The program, also right after its setup, when this window does not know the new path yet."""
    home, here = Path.home(), os.environ.get("LOCALAPPDATA", "")
    spots = [home / ".local/bin" / f"{name}.exe", *(Path(here) / p / f"{name}.exe" for p in ("Microsoft/WinGet/Links", "agy/bin", "Programs/OpenAI/Codex/bin") if here)]
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(paths())) or next((str(p) for p in spots if p.is_file()), None)


def paths():
    """The path as Windows has it saved. A window that was open before a setup still has the old one."""
    if os.name != "nt": return []
    import winreg
    out = []
    for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"), (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, key) as k: out += os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]).split(os.pathsep)
        except OSError: pass
    return [x for x in out if x]


def run(words, text, folder, timeout):
    """(exit code, output, errors). After the time the whole family of processes is ended, or a child would keep the pipe open."""
    p = subprocess.Popen(words, cwd=folder, env=clean(os.environ), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try: out, err = p.communicate(text.encode(), timeout)
    except BaseException as e:
        if os.name == "nt": subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        else: p.kill()
        p.communicate()
        if isinstance(e, subprocess.TimeoutExpired): return None, "", ""
        raise
    return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def lines(text):
    """The JSON objects of an output with one in each line."""
    for row in text.splitlines():
        try: got = json.loads(row)
        except ValueError: continue
        if isinstance(got, dict): yield got


def make(Dead, Reply, SCHEMA):
    """The three kinds for worker.py, which owns the words for answers and errors."""
    class Plan:
        PROGRAM = CHECK = PLAN = ""
        signed = set()
        def __init__(self, conf, key, system, text, send=run):
            self.conf, self.system, self.send, self.talk, self.text, self.size, self.used, self.log = conf, system + END, send, None, text, len(system) + len(text), 0, []
            self.program = conf.get("program") or find(self.PROGRAM)
            if not self.program: raise Dead(f"{self.PROGRAM} is not installed", True)
            self.folder = Path(tempfile.mkdtemp(prefix="auto-player-mind-"))
            (self.folder / "rules.md").write_text(self.system, encoding="utf-8"); (self.folder / "answer.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
        def __del__(self):
            if getattr(self, "folder", None): shutil.rmtree(self.folder, ignore_errors=True)
        def start(self, words, text): return self.send([self.program, *words], text, str(self.folder), self.conf.get("timeout", 240))
        def sign(self):
            """Only with a plan. A sign-in with a key would cost money for every step."""
            if not self.CHECK or self.program in self.signed: return
            code, out, err = self.start(self.CHECK, "")
            if code != 0 or not re.search(self.PLAN, out + err): raise Dead(f"{self.PROGRAM} is not signed in with a plan. A person has to do that once in a window of their own", True)
            self.signed.add(self.program)
        def tell(self, text): self.text = text; self.size += len(text); self.log.append(text)
        def ask(self):
            self.sign()
            code, out, err = self.start(self.words(), self.input())
            if code is None: raise Dead("no answer in time")
            got = self.read(out)
            if code or got["error"]:
                why = str(got["error"] or err or out).strip()[-300:]
                if SPENT.search(why): raise Dead(f"the plan is used up for now: {why}", wait=300)
                raise Dead(why or f"{self.PROGRAM} ended with {code}", bool(SIGN_IN.search(why)))
            if got["tool"]: raise Dead(f"{self.PROGRAM} used a tool of its own ({got['tool']}). It may not have any", True)
            if got["talk"] and re.fullmatch(r"[\w-]{8,64}", got["talk"]): self.talk = got["talk"]
            elif not self.talk: raise Dead(f"{self.PROGRAM} did not say which talk this is")
            call = got["call"]
            if not isinstance(call, dict):
                try: call = json.loads(re.sub(r"^\s*```(?:json)?|```\s*$", "", got["text"] or ""))
                except ValueError: call = None
            answer = json.dumps(call) if isinstance(call, dict) else got["text"] or ""
            self.size += len(answer); now = got["tokens"]
            # Codex and Antigravity may count the whole talk again and again, so only what is new counts, and never less than what was sent.
            tokens = now if self.EACH else max(now - self.used if now >= self.used else now, self.size // 4); self.used = now
            if not answer: return Reply(tokens=tokens, trouble=got["trouble"] or "nothing was said", refused="refus" in got["trouble"])
            self.text = "Go on."
            return Reply("" if isinstance(call, dict) else answer, call if isinstance(call, dict) else None, tokens, self.size // 4)

    class ClaudePlan(Plan):
        PROGRAM, CHECK, PLAN, EACH = "claude", ["auth", "status"], r'"authMethod"\s*:\s*"claude\.ai"', True
        def words(self):
            return ["-p", "--output-format", "json", "--json-schema", json.dumps(SCHEMA), "--system-prompt-file", str(self.folder / "rules.md"), "--tools", "", "--disallowedTools", "mcp__*", "--strict-mcp-config", "--safe-mode",
                    "--disable-slash-commands", "--permission-mode", "dontAsk", "--max-turns", "4", "--model", self.conf["model"], *(["--effort", self.conf["effort"]] if self.conf.get("effort") else []), *(["--resume", self.talk] if self.talk else [])]
        def input(self): return self.text
        def read(self, out):
            got = next((x for x in reversed(list(lines(out))) if "is_error" in x), None)
            if got is None:
                try: got = json.loads(out)
                except ValueError: got = {}
            if not isinstance(got, dict): got = {}
            use = got.get("usage") or {}
            return dict(error=(got.get("result") or got.get("subtype") or "an error") if got.get("is_error") else "", tool="", talk=got.get("session_id"), call=got.get("structured_output"), text=got.get("result"), trouble=f"stopped with {got.get('stop_reason') or got.get('subtype')}",
                        tokens=sum(use.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")))

    class Codex(Plan):
        PROGRAM, CHECK, PLAN, EACH = "codex", ["login", "status"], r"ChatGPT", False
        OFF = ("features.shell_tool=false", "features.unified_exec=false", "features.apps=false", "features.multi_agent=false", "web_search=disabled", "project_doc_max_bytes=0")
        def words(self):
            sets = [*self.OFF, "model_instructions_file=" + (self.folder / "rules.md").as_posix(), *(["model_reasoning_effort=" + self.conf["effort"]] if self.conf.get("effort") else [])]
            return ["exec", "--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--sandbox", "read-only", "-C", str(self.folder), "-m", self.conf["model"], "--output-schema", str(self.folder / "answer.json"),
                    *(x for s in sets for x in ("-c", s)), *(["resume", self.talk] if self.talk else []), "-"]
        def input(self): return self.text
        def read(self, out):
            got = dict(error="", tool="", talk=None, call=None, text="", trouble="", tokens=0)
            for e in lines(out):
                kind, item = e.get("type", ""), e.get("item") or {}
                if kind == "thread.started": got["talk"] = e.get("thread_id")
                elif kind.startswith("item.") and item.get("type") == "agent_message": got["text"] = item.get("text") or got["text"]
                elif kind.startswith("item.") and item.get("type") not in ("reasoning", "error", "plan_update", "todo_list", None): got["tool"] = item["type"]
                elif kind == "turn.completed": got["tokens"] = sum((e.get("usage") or {}).get(k) or 0 for k in ("input_tokens", "output_tokens")); got["error"] = ""
                elif kind in ("turn.failed", "error"): got["error"] = str((e.get("error") or {}).get("message") if isinstance(e.get("error"), dict) else e.get("message") or "an error")
            return got

    class Antigravity(Plan):
        """No answer format here: without tools the program cannot hand in a form and asks the model again and again."""
        PROGRAM, EACH = "agy", False
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            at = self.folder / ".agents" / "agents"; at.mkdir(parents=True)
            (at / "bot.md").write_text("---\nname: bot\ndescription: Chooses the next command of a bot\ntools: []\nexcludeDefaultComponents: true\nsubagent: false\ncommandExecutionPolicy: off\n---\n\n" + self.system, encoding="utf-8")
        def words(self):
            return ["--input-format", "stream-json", "--output-format", "stream-json", "--agent", "bot", "--mode", "plan", "--sandbox", "--model", self.conf["model"], "--print-timeout", "220s",
                    *(["--conversation", self.talk] if self.talk else [])]
        def input(self): return json.dumps(dict(event="user", message=dict(content=self.text))) + "\n"
        def read(self, out):
            got = dict(error="", tool="", talk=None, call=None, text="", trouble="", tokens=0)
            for e in lines(out):
                # init lists every tool the program knows, also those our agent does not get, so only a tool that is used counts.
                if e.get("event") == "init" and (e.get("init") or {}).get("agent") != "bot": got["tool"] = "it did not take our agent without tools"
                step = e.get("step_update") or {}
                if step.get("step_type") == "tool" and step.get("tool_name") not in QUIET: got["tool"] = step.get("tool_name") or "unknown"
                if e.get("event") == "result":
                    r = e.get("result") or {}
                    got.update(talk=r.get("conversation_id"), call=r.get("structured_output"), text=r.get("response"), tokens=(r.get("usage") or {}).get("total_tokens") or 0, error="" if r.get("status") == "SUCCESS" else r.get("error") or str(r.get("status")))
            return got

    return {"claude_plan": ClaudePlan, "codex": Codex, "antigravity": Antigravity}
