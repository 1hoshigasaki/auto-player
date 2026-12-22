"""Read FTB Quests chapters locally. No scripts or embedded commands are executed."""
from pathlib import Path
import json
import os
import re

DEFAULT = Path(os.getenv("APPDATA",".")) / "PrismLauncher/instances/GregTech Community Pack Modern/minecraft"
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[{}\[\]:]|[^\s{}\[\]:,"]+')
ID = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")


def parse(text):
    # FTB SNBT allows whitespace in place of commas. Only strings and structure are needed.
    tokens = iter(TOKEN.findall(text))
    def scalar(raw):
        if not raw.startswith('"'):
            return raw
        try:
            return json.loads(raw)
        except ValueError:
            return raw[1:-1]

    def value(t):
        if t == "{":
            out = {}
            while (key := next(tokens)) != "}":
                if next(tokens) != ":":
                    raise ValueError(f"Missing colon after {key!r}")
                out[scalar(key)] = value(next(tokens))
            return out
        if t == "[":
            out = []
            while (entry := next(tokens)) != "]":
                out.append(value(entry))
            return out
        return scalar(t)
    try:
        return value(next(tokens))
    except StopIteration as e:
        raise ValueError("Incomplete chapter") from e


def item_ids(item):
    if isinstance(item, str):
        if ID.fullmatch(item):
            yield item
    elif isinstance(item, dict):
        key = item.get("id", "")
        if key.startswith("itemfilters:"):
            for alt in item.get("tag", {}).get("items", []):
                yield from item_ids(alt)
        else:
            yield from item_ids(key)


def rewards(quest):
    """Plain item rewards only. Choice, loot and command rewards are left to the player."""
    out={}
    for r in quest.get("rewards", []):
        item = r.get("item")
        key = item if isinstance(item, str) else (item or {}).get("id")
        if r.get("type") == "item" and key and ID.fullmatch(key):
            count = str(r.get("count", item.get("Count", 1) if isinstance(item, dict) else 1))
            out[key] = out.get(key, 0) + int(re.sub(r"[^0-9]", "", count) or 1)
    return out


def tasks(quest):
    """Each item task as (acceptable items, count). An item tag has no expanded list, so it comes back empty."""
    out = []
    for t in quest.get("tasks", []):
        if t.get("type") == "item":
            out.append((list(item_ids(t.get("item"))), int(re.sub(r"[^0-9]", "", str(t.get("count", 1))) or 1)))
    return out


def clean(text):
    return re.sub(r"&[0-9a-fk-or]|\{@[^}]*\}", "", str(text), flags=re.I).strip()


class Book:
    def __init__(self, game=DEFAULT):
        self.quests = {}
        self.errors = []
        if not game:
            return
        chapters = Path(game) / "config/ftbquests/quests/chapters"
        for path in sorted(chapters.glob("*.snbt")):
            try:
                chapter = parse(path.read_text(encoding="utf-8-sig"))
                for q in chapter.get("quests", []):
                    items = list(dict.fromkeys(i for t in q.get("tasks", []) for i in item_ids(t.get("item"))))
                    text = q.get("description", [])
                    if isinstance(text, list):
                        text = " ".join(text)
                    self.quests[q["id"]] = dict(chapter=path.stem, id=q["id"],
                        title=clean(q.get("title") or (items or [q["id"]])[0]),
                        items=items, tasks=tasks(q), rewards=rewards(q), depends=q.get("dependencies", []), hint=clean(text)[:600])
            except (ValueError, TypeError, KeyError, AttributeError) as e:
                self.errors.append(f"{path.name} - {e}")

    def search(self, term, limit=6):
        term = term.lower()
        matches = [q for q in self.quests.values() if term in
                   " ".join([q["title"],q["chapter"],q["id"],*q["items"],q["hint"]]).lower()]
        matches.sort(key=lambda q: (term not in q["items"],term not in q["title"].lower()))
        return [dict(q, prerequisites=[self.quests.get(i,{}).get("title",i)
                                      for i in q["depends"]]) for q in matches[:limit]]
