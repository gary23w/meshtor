"""Bounded Global gossip. One instance per live Hub, independent of Chat windows."""
from collections import OrderedDict
import hashlib
import json
import re
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from discussions import CREDENTIAL, parent_id, post_id
from pages import encode, decode, listing, read_listing, require, text, verify, wire

PREFIX = '["global1","mesh2",'
LIMITS = {"post": 48, "list": 32}
HOPS = 24
MAX_PACKET = 2048
MAX_SEEN = 2048
MAX_ROUTES = 256


class Bucket:
    def __init__(self, rate, burst):
        self.rate, self.burst = rate, burst
        self.balance, self.last = burst, 0

    def take(self, now, cost=1):
        self.balance = min(self.burst, self.balance + max(0, now - self.last) * self.rate)
        self.last = now
        if self.balance < cost:
            return False
        self.balance -= cost
        return True


def branches(peers, seed, budget, preferred=(), costs=None):
    """Spend one credit per edge. Divide the remainder, never copy it."""
    if not peers or not budget:
        return []
    costs = costs or {}
    # Preserve a working reverse path for replies. For new branches use
    # the best local link first. Spread the second branch across similarly
    # responsive neighbors so small latency differences don't isolate a group.
    ready = {p for p in peers if costs.get(p) != float("inf")}
    peers = ready or peers
    choices = [p for p in preferred if p in peers]
    if len(choices) < min(2, budget):
        ranked = sorted(peers.difference(choices),
                        key=lambda p: hashlib.blake2s(seed + p.encode()).digest())
        while ranked and len(choices) < min(2, budget):
            best = min(costs.get(p, 1.5) for p in ranked)
            cutoff = best if not choices else best + max(.05, best * .20)
            pick = next(p for p in ranked if costs.get(p, 1.5) <= cutoff)
            choices.append(pick)
            ranked.remove(pick)
    count = min(2, budget, len(choices))
    share, extra = divmod(budget, count)
    return [(peer, share + int(i < extra) - 1) for i, peer in enumerate(choices[:count])]


def valid_post(body):
    text(body, 480)
    require(not CREDENTIAL.search(body))


class Relay:
    def __init__(self):
        self.key = Ed25519PrivateKey.generate()
        self.pub = encode(self.key.public_key().public_bytes_raw())
        self.seen = OrderedDict()
        self.routes = OrderedDict()
        self.senders = OrderedDict()
        self.links = OrderedDict()
        # Reserve capacity in both directions so a hot discussion can't
        # starve discovery, and frequent listings can't suppress replies.
        self.reads = {"post": Bucket(10, 20), "list": Bucket(2, 4)}
        self.writes = {"post": Bucket(4, 8), "list": Bucket(1, 2)}
        self.bytes = {"post": Bucket(3072, 6144), "list": Bucket(1024, 2048)}
        self.local = {"post": Bucket(2, 6), "list": Bucket(0.1, 2)}

    @staticmethod
    def allow(table, key, now, limit, rate, burst):
        if key not in table:
            if len(table) >= limit:
                table.popitem(last=False)
            table[key] = Bucket(rate, burst)
        table.move_to_end(key)
        return table[key].take(now)

    def remember(self, event):
        self.seen[event] = None
        if len(self.seen) > MAX_SEEN:
            self.seen.popitem(last=False)

    def send(self, stream, event, packet, now, *, peer="", hops=0, budget=None,
             topic="", reply=False):
        # Retain a small reverse tree for each active thread. Replies prefer
        # the parent and the branches that carried the conversation.
        preferred = ()
        if topic:
            if not reply:
                self.routes[topic] = (peer,) if peer else ()
            if topic in self.routes:
                self.routes.move_to_end(topic)
                preferred = self.routes[topic]
            if len(self.routes) > MAX_ROUTES:
                self.routes.popitem(last=False)
        if hops >= HOPS or budget == 0:
            return
        peers = stream.relays - {peer}
        kind = packet[0]
        credits = LIMITS[kind] if budget is None else budget
        targets = branches(peers, event, credits, preferred, getattr(stream, "link_costs", None))
        delivered = []
        for target, left in targets:
            raw = wire(["global1", "mesh2", hops + 1, left, packet])
            require(len(raw) <= MAX_PACKET)
            if peer and (not self.writes[kind].take(now) or not self.bytes[kind].take(now, len(raw))):
                break
            stream.post(target, raw)
            delivered.append(target)
        if topic and not reply:
            self.routes[topic] = preferred + tuple(delivered)

    def publish(self, stream, address, body, wall, now):
        valid_post(body)
        if not stream.relays or not self.local["post"].take(now):
            return
        # The adjacent reader already has the ordinary line. Sign the same
        # topic identifier without distributing its network address.
        tag = post_id(address, body)
        fields = [self.pub, int(wall) + 60, secrets.token_hex(8), tag, body]
        sig = self.key.sign(wire(["public-post-v2", fields]).encode())
        packet = ["post", fields, encode(sig)]
        event = hashlib.sha256(wire(packet).encode()).digest()
        self.remember(event)
        root = parent_id(body)
        self.send(stream, event, packet, now, topic=root or tag, reply=bool(root))

    def advertise(self, stream, record, wall, now):
        if not stream.relays or not self.local["list"].take(now):
            return
        packet = ["list", *json.loads(listing(record, wall, mesh=True))]
        event = hashlib.sha256(wire(packet).encode()).digest()
        if event not in self.seen:
            self.remember(event)
            self.send(stream, event, packet, now)

    def receive(self, stream, peer, raw, wall, now):
        if (peer not in stream.relays or len(raw) > MAX_PACKET
                or not self.allow(self.links, peer, now, 32, 4, 10)):
            return
        name, version, hops, budget, packet = json.loads(raw)
        require(name == "global1" and version == "mesh2" and type(packet) is list)
        kind, fields, signature = packet
        require(type(fields) is list and kind in LIMITS
                and type(hops) is int and 1 <= hops <= HOPS
                and type(budget) is int and 0 <= budget <= LIMITS[kind] - hops)
        event = hashlib.sha256(wire(packet).encode()).digest()
        if event in self.seen or not self.reads[kind].take(now):
            return
        topic = root = ""
        entry = None
        if kind == "post":
            pub, expires, nonce, tag, body = fields
            require(type(expires) is int and wall < expires <= wall + 75
                    and re.fullmatch("[0-9a-f]{16}", nonce) and re.fullmatch("[0-9a-f]{16}", tag))
            valid_post(body)
            key = decode(pub)
            verify(key, "public-post-v2", fields, signature)
            if hops == 1:
                require(post_id(peer, body) == tag)
            author = hashlib.sha256(key).hexdigest()[:32]
            root = parent_id(body)
            topic = root or tag
        else:
            author, ad = read_listing(wire([fields, signature]), wall, mesh=True)
            entry = (author, dict(ad, via=hops > 1))
        self.remember(event)
        if not self.allow(self.senders, author, now, 512, 1, 5):
            return
        if kind == "post":
            # A triangle can deliver the relay before the original. The
            # original is always sent directly, even to older clients.
            if pub == self.pub:
                return
            if hops > 1 and not any(post_id(p, body) == tag for p in stream.peers):
                stream.post(f"~{author}:{tag}", body)
        self.send(stream, event, packet, now, peer=peer, hops=hops, budget=budget,
                  topic=topic, reply=bool(root))
        return entry
