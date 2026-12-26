"""Small programs that the AIs write for themselves.

Each AI has a folder of its own, runtime/scripts/PACK/NAME, and may only write there. It may read and run what the others wrote.
A script looks like Python but is not run by Python. This file walks through it and knows only the words below, so a script
can reach no file, no network and no other program. Whatever it does in the game goes through the same check as every other command."""
import ast, json, operator, re, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LARGE = 200000  # Letters and values in one thing.
LARGEST, MOST, STEPS, COMMANDS, MINUTES = 20000, 100, 50000, 200, 15  # Letters in a script, scripts in a folder, and what one run may use.
HELP = """scripts: small programs in a subset of Python, for what you would otherwise do again and again.
Known: numbers, text, lists, dicts, if, for, while, def, return, f-strings, list comprehensions, len range min max sum abs round sorted int float str enumerate zip any all.
game("mine", "iron_ore", "64") runs a command and gives its answer, as data if it is JSON. office(...) and library(...) do the same. A command that fails ends the script; try_game(...) gives None instead.
wait(30) waits until the bot stands idle. say("text") writes into the thread. args is the list of words given to run. No import, no files."""
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
       ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
       ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b, ast.Is: operator.is_, ast.IsNot: operator.is_not,
       ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Not: operator.not_}
METHODS = {str: {"split", "strip", "lower", "upper", "startswith", "endswith", "replace", "join", "find", "isdigit", "splitlines"},
           list: {"append", "pop", "extend", "index", "count", "sort", "insert"}, dict: {"get", "keys", "values", "items", "pop"}}
PLAIN = {"len": len, "min": min, "max": max, "sum": sum, "abs": abs, "round": round, "sorted": sorted, "int": int, "float": float, "str": str, "any": any, "all": all,
         "range": lambda *a: capped(range(*a)), "enumerate": lambda x: list(enumerate(x)), "zip": lambda *x: list(zip(*x))}


class Wrong(ValueError): pass
class Leave(Exception):
    def __init__(self, value=None): self.value = value
class Break(Exception): pass
class Next(Exception): pass


def capped(v):
    """Nothing may grow so large that it fills the memory. Counts lists inside lists too, since a few of them can hold themselves many times."""
    if isinstance(v, int) and v.bit_length() > 256 or isinstance(v, range) and len(v) > LARGE: raise Wrong("That gets too large")
    size, todo = 0, [v]
    while todo:
        x = todo.pop()
        size += len(x) if isinstance(x, str) else 1
        if isinstance(x, (list, tuple)): size += len(x)
        if isinstance(x, dict): size += 2 * len(x)
        if size > LARGE: raise Wrong("That gets too large")
        if isinstance(x, (list, tuple)): todo += x
        if isinstance(x, dict): todo += [*x, *x.values()]
    return v


class Script:
    def __init__(self, text, tools, args=(), clock=time.monotonic):
        try: self.tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as e: raise Wrong(f"Not readable: {e}") from None
        self.tools, self.clock, self.defs, self.steps, self.depth, self.made, self.end = tools, clock, {}, 0, 0, 0, clock() + MINUTES * 60
        self.all = {"args": list(args), "True": True, "False": False, "None": None}

    def run(self):
        try: self.body(self.tree.body, self.all)
        except Leave as e: return capped(e.value)
        except (Break, Next): raise Wrong("break or continue stands outside a loop") from None
        except Wrong: raise
        except RecursionError: raise Wrong("Nested too deep") from None
        except (TypeError, ValueError, KeyError, IndexError, ZeroDivisionError, OverflowError, AttributeError) as e: raise Wrong(f"{type(e).__name__}: {e}") from None

    def keep(self, v):
        """Text that was made counts for the whole run, else many large ones fill the memory together."""
        capped(v)
        if isinstance(v, (str, list)): self.made += len(v)
        if self.made > 100 * LARGE: raise Wrong("The script makes too much text")
        return v

    def tick(self, node):
        self.steps += 1
        if self.steps > STEPS: raise Wrong(f"More than {STEPS} steps, an endless loop?")
        if self.clock() > self.end: raise Wrong(f"Longer than {MINUTES} minutes")

    def body(self, nodes, names):
        for n in nodes: self.do(n, names)

    def do(self, n, names):
        self.tick(n)
        match n:
            case ast.Expr(): self.of(n.value, names)
            case ast.Assign():
                v = self.of(n.value, names)
                for t in n.targets: self.put(t, v, names)
            case ast.AugAssign(): self.put(n.target, self.two(n.op, self.of(n.target, names), self.of(n.value, names)), names)
            case ast.If(): self.body(n.body if self.of(n.test, names) else n.orelse, names)
            case ast.For(orelse=[]):
                for v in list(self.of(n.iter, names)):
                    self.put(n.target, v, names)
                    try: self.body(n.body, names)
                    except Break: break
                    except Next: pass
            case ast.While(orelse=[]):
                while self.of(n.test, names):
                    self.tick(n)
                    try: self.body(n.body, names)
                    except Break: break
                    except Next: pass
            case ast.FunctionDef(decorator_list=[]):
                a = n.args
                if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs or a.defaults: raise Wrong(f"Line {n.lineno}: def takes only plain names")
                self.defs[n.name] = n
            case ast.Return(): raise Leave(self.of(n.value, names) if n.value else None)
            case ast.Break(): raise Break
            case ast.Continue(): raise Next
            case ast.Pass(): pass
            case _: raise Wrong(f"Line {n.lineno}: {type(n).__name__} is not known here")

    def put(self, t, v, names):
        match t:
            case ast.Name(): names[t.id] = v
            case ast.Tuple() | ast.List():
                v = list(v)
                if len(v) != len(t.elts): raise Wrong(f"Line {t.lineno}: {len(t.elts)} names for {len(v)} values")
                for x, y in zip(t.elts, v): self.put(x, y, names)
            case ast.Subscript():
                box = self.of(t.value, names)
                if type(box) not in (list, dict): raise Wrong(f"Line {t.lineno}: only lists and dicts can be changed")
                box[self.of(t.slice, names)] = v; self.keep(box)
            case _: raise Wrong(f"Line {t.lineno}: cannot be set")

    def two(self, op, a, b):
        if type(op) not in OPS: raise Wrong(f"{type(op).__name__} is not known here")
        if isinstance(op, ast.Mult):  # Checked before, since the result itself would fill the memory.
            for x, k in ((a, b), (b, a)):
                if isinstance(x, (str, list, tuple)) and isinstance(k, int) and len(x) * k > LARGE: raise Wrong("That gets too large")
        if isinstance(op, ast.Mod) and isinstance(a, str): raise Wrong("Use an f-string instead of %")
        return self.keep(OPS[type(op)](a, b))

    def of(self, n, names):
        self.tick(n)
        go = lambda x: self.of(x, names)
        match n:
            case ast.Constant():
                if not isinstance(n.value, (str, int, float, bool, type(None))): raise Wrong(f"Line {n.lineno}: not known here")
                return self.keep(n.value)
            case ast.Name():
                if n.id in names: return names[n.id]
                if n.id in self.all: return self.all[n.id]
                raise Wrong(f"Line {n.lineno}: {n.id} is not known")
            case ast.List() | ast.Tuple(): return [go(x) for x in n.elts]
            case ast.Dict():
                if None in n.keys: raise Wrong(f"Line {n.lineno}: ** is not known here")
                return {go(k): go(v) for k, v in zip(n.keys, n.values)}
            case ast.BinOp(): return self.two(n.op, go(n.left), go(n.right))
            case ast.UnaryOp() if type(n.op) in OPS: return OPS[type(n.op)](go(n.operand))
            case ast.BoolOp():
                for x in n.values:
                    v = go(x)
                    if bool(v) != isinstance(n.op, ast.And): return v
                return v
            case ast.Compare():
                a = go(n.left)
                for op, x in zip(n.ops, n.comparators):
                    b = go(x); capped(a); capped(b)
                    if not OPS[type(op)](a, b): return False
                    a = b
                return True
            case ast.IfExp(): return go(n.body if go(n.test) else n.orelse)
            case ast.Subscript():
                if isinstance(n.slice, ast.Slice): return go(n.value)[slice(*(x and go(x) for x in (n.slice.lower, n.slice.upper, n.slice.step)))]
                return go(n.value)[go(n.slice)]
            case ast.JoinedStr(): return self.keep("".join(x.value if isinstance(x, ast.Constant) else str(capped(go(x.value))) for x in n.values if self.plain(x)))
            case ast.ListComp(generators=[g]):
                inner, out = dict(names), []
                for v in list(go(g.iter)):
                    self.put(g.target, v, inner)
                    if all(self.of(c, inner) for c in g.ifs): out.append(self.of(n.elt, inner))
                return out
            case ast.Call(keywords=[]):
                if any(isinstance(x, ast.Starred) for x in n.args): raise Wrong(f"Line {n.lineno}: * is not known here")
                if isinstance(n.func, ast.Attribute):
                    box, name = go(n.func.value), n.func.attr
                    if name not in METHODS.get(type(box), ()): raise Wrong(f"Line {n.lineno}: .{name} is not known here")
                    a = [capped(go(x)) for x in n.args]
                    if type(box) is str and name in ("join", "replace"):  # Both can make a giant out of small parts.
                        size = sum(len(x) for x in a[0]) + len(box) * len(a[0]) if name == "join" else (len(box) + 1) * (len(a[1]) + 1)
                        if size > LARGE: raise Wrong("That gets too large")
                    out = getattr(box, name)(*a)
                    self.keep(box)
                    return self.keep(list(out) if name in ("keys", "values", "items") else out)
                if not isinstance(n.func, ast.Name): raise Wrong(f"Line {n.lineno}: cannot be called")
                return self.call(n, n.func.id, [capped(go(x)) for x in n.args])
        raise Wrong(f"Line {n.lineno}: {type(n).__name__} is not known here")

    @staticmethod
    def plain(x):
        if isinstance(x, ast.FormattedValue) and (x.format_spec or x.conversion not in (-1, None)): raise Wrong(f"Line {x.lineno}: only plain names in braces, use round() for numbers")
        return True

    def call(self, n, name, args):
        if name in self.defs:
            d = self.defs[name]; want = [a.arg for a in d.args.args]
            if len(want) != len(args): raise Wrong(f"Line {n.lineno}: {name} takes {len(want)} values")
            if self.depth > 20: raise Wrong("Nested too deep")
            self.depth += 1
            try: self.body(d.body, dict(zip(want, args)))
            except Leave as e: return e.value
            finally: self.depth -= 1
            return None
        if name in self.tools: return self.keep(self.tools[name](*args))
        if name in PLAIN: return self.keep(PLAIN[name](*args))
        raise Wrong(f"Line {n.lineno}: {name} is not known")


class Shelf:
    """The folders of all AIs of one pack. Only the owner writes into a folder."""
    def __init__(self, pack, who, root=None):
        for x in (pack, who):
            if not re.fullmatch(r"[A-Za-z0-9][\w-]{0,40}", x): raise Wrong("That is no name")
        self.root, self.who = Path(root or ROOT / "runtime" / "scripts") / pack, who

    def path(self, name):
        """NAME is one of the own scripts, WHO/NAME one of somebody else."""
        who, _, name = name.rpartition("/")
        who = who or self.who
        if not re.fullmatch(r"[A-Za-z0-9][\w-]{0,40}", who) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", name): raise Wrong("A script is called name or who/name, with small letters, digits, - and _")
        if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)", name): raise Wrong("Windows keeps that name for itself")
        p = self.root / who / f"{name}.script"
        if p.resolve().parent != (self.root / who).resolve() or p.is_symlink(): raise Wrong("That leads out of the folder")
        return p

    def rows(self):
        out = []
        for p in sorted(self.root.glob("*/*.script")): out.append(f"{p.parent.name}/{p.stem}: {(p.read_text(encoding='utf-8').splitlines() or [''])[0].lstrip('# ')[:150]}")
        return "\n".join(out) or "No scripts yet"

    def read(self, name):
        p = self.path(name)
        if not p.is_file(): raise Wrong(f"There is no script {name}. There are:\n{self.rows()}")
        return p.read_text(encoding="utf-8")

    def write(self, name, text):
        p = self.path(name)
        if p.parent != self.root / self.who: raise Wrong("You only write into your own folder. Read it and save your own version")
        if len(text) > LARGEST: raise Wrong(f"At most {LARGEST} letters")
        if not text.lstrip().startswith("#"): raise Wrong("Begin with a line # that says what it does, so others find it")
        Script(text, {})  # Only looks whether it can be read.
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() and len(list(p.parent.glob("*.script"))) >= MOST: raise Wrong(f"At most {MOST} scripts, delete one first")
        if p.exists(): p.replace(p.with_suffix(".old"))
        p.write_text(text, encoding="utf-8")
        return f"Saved {self.who}/{p.stem}"

    def delete(self, name):
        p = self.path(name)
        if p.parent != self.root / self.who: raise Wrong("That is not yours")
        if not p.is_file(): raise Wrong("There is no such script")
        p.replace(p.with_suffix(".old"))
        return f"Deleted {p.stem}. The last version stays beside it as .old"


def tools(command, wait, say, log=lambda t: None):
    """What a script may call. command(program, words) gives (went well, text) and checks what is allowed."""
    used = [0]
    def one(program, words, must):
        used[0] += 1
        if used[0] > COMMANDS: raise Wrong(f"More than {COMMANDS} commands in one run")
        words = [json.dumps(w) if isinstance(w, (dict, list)) else str(w) for w in words]
        ok, text = command(program, words)
        log(f"{program} {' '.join(words)[:200]}: {'' if ok else 'did not work, '}{text[:200]}")
        if not ok and must: raise Wrong(f"{program} {' '.join(words)[:200]} did not work: {text[:500]}")
        if not ok: return None
        try: return json.loads(text)
        except ValueError: return text
    out = {f"{t}{p}": lambda *w, p=p, t=t: one(p, w, not t) for p in ("game", "office", "library") for t in ("", "try_")}
    def pause(n=30):
        used[0] += 1
        if used[0] > COMMANDS: raise Wrong(f"More than {COMMANDS} commands in one run")
        t = wait(min(240, max(1, int(n))))
        try: return json.loads(t)
        except ValueError: return t
    def tell(t):
        used[0] += 1
        if used[0] > COMMANDS: raise Wrong(f"More than {COMMANDS} commands in one run")
        say(str(t)[:2000])
    return dict(out, wait=pause, say=tell)
