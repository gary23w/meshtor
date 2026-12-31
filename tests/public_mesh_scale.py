"""Sample forwarding on virtual peer graphs. No Tor, sockets or simulated clocks."""
from collections import deque
from pathlib import Path
from statistics import mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
from public_mesh import branches, HOPS, LIMITS, Relay
from pages import create


def neighbors(node, population):
    # Undirected binary de Bruijn graph, at most four contacts. Generate
    # adjacency only for the sampled nodes, even at a million addresses.
    i = int(node)
    half = population // 2
    return {str(n) for n in (2*i % population, (2*i+1) % population,
                             i//2, i//2+half) if n != i}


def propagate(population, source, seed, allowance, paths=None):
    seen = {}
    sends = 0
    pending = deque([(source, "", 0, allowance)])
    while pending:
        here, previous, hops, budget = pending.popleft()
        if here in seen:
            continue
        contacts = neighbors(here, population) - {previous}
        known = paths.get(here, ()) if paths else ()
        targets = branches(contacts, seed, budget, known) if hops < HOPS else []
        assert len(targets) <= 2 and sum(1 + left for _, left in targets) <= budget
        seen[here] = ((previous,) if previous else ()) + tuple(p for p, _ in targets)
        for peer, left in targets:
            sends += 1
            pending.append((peer, here, hops+1, left))
    assert sends <= allowance
    return sends, seen


def sample(population, kind, count=512):
    sends, readers = [], []
    returns = 0
    for i in range(count):
        source = str((i * 48271 + 123) % population)
        sent, paths = propagate(population, source, f"{kind}{i}".encode(), LIMITS[kind])
        sends.append(sent)
        readers.append(len(paths) - 1)
        if kind == "post":
            # Reply from the last distinct recipient, often the deepest.
            last = next(reversed(paths))
            _, reply = propagate(population, last, f"reply{i}".encode(), LIMITS[kind], paths)
            returns += source in reply
    print(f"{population:>8} {kind:>4} samples={count} mean_sends={mean(sends):.2f} "
          f"max_sends={max(sends)} mean_distinct={mean(readers):.2f} "
          + (f"replies_to_origin={returns}/{count}" if kind == "post" else ""))


def pressure(seconds=60):
    # Eight separate sources send two posts a second plus one rotating
    # listing. Use actual signatures, input and output quotas, and a logical
    # clock. Only a single intermediary is under test.
    class Sink:
        def __init__(self, peers):
            self.peers = self.relays = peers
            self.frames = []

        def post(self, peer, payload):
            assert peer in self.peers
            self.frames.append(payload)

    peers = {str(i): Relay() for i in range(8)}
    owners = {p: create("Listing " + p, "sky", True, False, "") for p in peers}
    origin, forwarded = Sink({"middle"}), Sink(set(peers))
    relay = Relay()
    offered = 0
    for elapsed in range(2 * seconds):
        now = 500 + elapsed / 2
        for addr, source in peers.items():
            if elapsed % 44 == 2 * int(addr):
                source.advertise(origin, owners[addr], now, now)
            source.publish(origin, addr, str(elapsed) + " ☀" * 115, now, now)
            for raw in origin.frames:
                relay.receive(forwarded, addr, raw, now, now)
                offered += 1
            origin.frames.clear()
    count = len(forwarded.frames)
    volume = sum(map(len, forwarded.frames))
    listings = sum('["list",' in frame for frame in forwarded.frames)
    assert 0 < listings < count <= (seconds + 2) * 5
    assert volume <= (seconds + 2) * 4096
    print(f"Single relay, {seconds} simulated seconds, 8 senders. "
          f"Input={offered} forwarded={count} listings={listings} payload_bytes={volume}")


if __name__ == "__main__":
    print("Virtual network, ideal links. Counts cover forwarded envelopes only.")
    for nodes in (1_000, 10_000, 100_000, 1_000_000):
        for family in LIMITS:
            sample(nodes, family)
    pressure()
