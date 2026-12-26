"""What the machines of each line did over time, from plain dicts, so a survey of the game or a simulation can feed it. Times are minutes."""
from collections import Counter, deque


class Record:
    def __init__(self, keep=120): self.keep, self.seen, self.fresh = keep, deque(), {}

    def see(self, now, lines, power=None, cpu=None):
        """One look. lines: {name: {runs: finished so far, working: machines at work, count, waits: [goods it lacks, or "power"]}}.
        power: {supply, draw} in EU/t. cpu: {count, jobs}, where jobs counts the running and the waiting ones."""
        if self.seen and now <= self.seen[-1][0]: return
        for name, l in lines.items():  # What a line did before a change says nothing about it now.
            old = self.seen[-1][1].get(name) if self.seen else None
            if old and old.get("count") != l.get("count"): self.forget(name, now)
        self.seen.append((now, lines, power, cpu))
        while self.seen[0][0] < now - self.keep: self.seen.popleft()

    def forget(self, name, now): self.fresh[name] = now

    def spans(self, name=None):
        """(minutes, look) for all looks. Each one counts until the next."""
        looks = [s for s in self.seen if s[0] >= self.fresh.get(name, 0)]
        return [(b[0] - a[0], a) for a, b in zip(looks, looks[1:])]

    def line(self, name):
        """minutes watched, busy share, runs a minute, and what it waited for in more than a fifth of the time, the worst first."""
        rows = [(m, s[1][name]) for m, s in self.spans(name) if name in s[1]]
        total = sum(m for m, _ in rows)
        if not total: return dict(minutes=0, busy=None, rate=None, runs=0, waits=[])
        busy = sum(m * l["working"] / max(1, l["count"]) for m, l in rows) / total
        waits = Counter()
        for m, l in rows:
            for good in l.get("waits", ()): waits[good] += m
        ends = [l["runs"] for _, l in rows] + ([self.seen[-1][1][name]["runs"]] if name in self.seen[-1][1] else [])
        runs = sum(b - a if b >= a else b for a, b in zip(ends, ends[1:]))  # A counter that starts again after a restart.
        return dict(minutes=total, busy=busy, rate=runs / total, runs=runs, waits=[g for g, m in waits.most_common() if m > total / 5])

    def lasts(self, name, queue):
        """Minutes until the queue is empty at the measured speed, or nothing when it is not known."""
        rate = self.line(name)["rate"]
        return queue / rate if rate else None

    def cpus(self):
        """(minutes watched, how many crafting CPUs were short in more than half of them). Only looks with as many CPUs as now."""
        now = self.seen[-1][3] if self.seen else None
        rows = [(m, s[3]) for m, s in self.spans() if now and s[3] and s[3]["count"] == now["count"]]
        late = sorted(max(0, c["jobs"] - c["count"]) for _, c in rows)
        return sum(m for m, _ in rows), late[(len(late) - 1) // 2] if late else 0

    def other(self, each):
        """The most that anything outside these lines drew. each is the EU/t of one machine of each line."""
        return max((s[2]["draw"] - sum(l["working"] * each.get(n, 0) for n, l in s[1].items()) for s in self.seen if s[2]), default=0)

    def supply(self): return next((s[2]["supply"] for s in reversed(self.seen) if s[2]), 0)

    def dump(self): return dict(keep=self.keep, seen=list(self.seen), fresh=self.fresh)

    def load(self, d): self.keep, self.seen, self.fresh = d["keep"], deque(tuple(s) for s in d["seen"]), d["fresh"]
