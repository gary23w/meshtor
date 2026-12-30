"""Deterministic contact model. No addresses, packets, Tor timings or real peers."""
from pathlib import Path
import random
import re

SOURCE = (Path(__file__).resolve().parents[1] / "src/live.rs").read_text()


def setting(name):
    return int(re.search(rf"^const {name}: usize = ([0-9]+);", SOURCE, re.M)[1])


CAP, TARGET, HINTS = map(setting, ("MAX", "TARGET", "HANDOFF"))


class Graph:
    def __init__(self, size, seed):
        self.rng = random.Random(seed)
        self.links = [set() for _ in range(size)]
        self.attempts = self.full = self.redirected = 0

    def contact(self, a, b):
        # One initial contact, then at most one level of introductions.
        # Degree is exact in the model. Production reports may be stale.
        if a == b or b in self.links[a] or len(self.links[a]) >= TARGET:
            return
        self.attempts += 1
        if len(self.links[b]) >= CAP:
            self.full += 1
            options = [p for p in self.links[b] if len(self.links[p]) < CAP]
            self.rng.shuffle(options)
            for p in sorted(options, key=lambda x: len(self.links[x]))[:HINTS]:
                if p not in self.links[a] and p != a:
                    self.redirected += 1
                    b = p
                    break
            else:
                return
        self.links[a].add(b)
        self.links[b].add(a)

    def round(self, population, tries=3):
        nodes = list(population)
        self.rng.shuffle(nodes)
        for node in nodes:
            for _ in range(tries):
                if len(self.links[node]) >= TARGET:
                    break
                self.contact(node, self.rng.choice(nodes))

    def remove(self, a, b):
        self.links[a].remove(b)
        self.links[b].remove(a)

    def report(self, stage):
        sizes, left = [], set(range(len(self.links)))
        while left:
            stack = [left.pop()]
            size = 0
            while stack:
                node = stack.pop()
                size += 1
                for p in self.links[node]:
                    assert node in self.links[p] and p != node
                    if p in left:
                        left.remove(p)
                        stack.append(p)
            sizes.append(size)
        degree = list(map(len, self.links))
        assert max(degree) <= CAP and self.redirected <= self.full
        print(len(degree), stage, max(degree), degree.count(0), max(sizes),
              self.attempts, self.full, self.redirected)
        self.attempts = self.full = self.redirected = 0
        return max(sizes)


def simulate(size=10000, seed=17):
    g = Graph(size, seed)
    # Sustained arrivals. Discoveries are sampled from earlier arrivals.
    for n in range(1, size):
        for _ in range(6):
            g.contact(n, g.rng.randrange(n))
    g.report("arrivals")
    # Ten percent leave and rejoin with no links in each of ten rounds.
    for _ in range(10):
        for a in g.rng.sample(range(size), size//10):
            for b in tuple(g.links[a]):
                g.remove(a, b)
        g.round(range(size))
    g.report("churn")
    # Simulate a complete split, then restore uniform discovery.
    mid = size//2
    for a in range(mid):
        for b in tuple(g.links[a]):
            if b >= mid:
                g.remove(a, b)
    g.round(range(mid))
    g.round(range(mid, size))
    assert g.report("partition") <= mid
    for _ in range(4):
        g.round(range(size))
    healed = g.report("restored")
    # Deliberately concentrate every contact on two static entry points.
    # This is a negative control, not how the live network finds peers.
    limited = Graph(size, seed)
    for a in range(2, size):
        for b in (0, 1):
            limited.contact(a, b)
    stuck = limited.report("two-static-contacts")
    for _ in range(4):
        limited.round(range(size))
    recovered = limited.report("rotating-contacts")
    assert stuck < size//2 and min(healed, recovered) >= .99*size


if __name__ == "__main__":
    print("nodes scenario max_degree isolated largest_component contacts full accepted_handoffs")
    for n in (1000, 10000):
        simulate(n)
