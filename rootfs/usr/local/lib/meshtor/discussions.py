"""Session-only public discussions. Older Chat clients can read every line."""
from collections import OrderedDict, deque
from dataclasses import dataclass, field
import hashlib
import re
import time

HANDLE = re.compile(r"[A-Za-z0-9_]{1,16}")
BYLINE = re.compile(r"@([A-Za-z0-9_]{1,16}) · (.+)")
REPLY = re.compile(r"Re \[([0-9a-f]{16})\] (.+)")
LISTING = re.compile(r"Internet \[([0-9a-f]{32})\] (.+)")
CREDENTIAL = re.compile(r"mt1\.[tl][A-Za-z0-9_-]{64}|(?<![A-Za-z0-9])(?:[A-Za-z2-7]{5}[- ]?){5}[A-Za-z2-7]{4}(?![A-Za-z0-9])")


@dataclass(frozen=True)
class Message:
    author: str
    body: str
    peer: str = ""
    topic: str = ""
    invitation: str = ""
    listing: str = ""
    stamp: str = field(default_factory=lambda: time.strftime("%H:%M"))


@dataclass
class Topic:
    first: Message
    replies: deque = field(default_factory=lambda: deque(maxlen=49))
    activity: int = 0

    @property
    def latest(self):
        return self.replies[-1] if self.replies else self.first


def line(body, handle="", topic=""):
    """Any name is a self-reported label. Destinations are always full addresses."""
    prefix = f"@{handle} · " if handle else ""
    return prefix + (f"Re [{topic}] " if topic else "") + body


class Discussions:
    def __init__(self):
        self.topics = OrderedDict()
        self.names = OrderedDict()
        self.serial = 0

    def receive(self, address, body, mine=False):
        # Match the same post on adjacent peers without announcing an index,
        # requesting older messages or relaying somebody else's text.
        key = hashlib.sha256((address + "\n" + body).encode()).hexdigest()[:16]
        author = "You" if mine else address[2:12]
        byline = BYLINE.fullmatch(body)
        if byline:
            name, body = byline.groups()
            if not mine:
                self.names[address] = name
                self.names.move_to_end(address)
                if len(self.names) > 256:
                    self.names.popitem(last=False)
                author = name + "  ·  " + author
        reply = REPLY.fullmatch(body)
        if reply:
            key, body = reply.groups()
        listing = LISTING.fullmatch(body)
        message = Message(author, listing[2] if listing else body, "" if mine else address,
                          key, listing=listing[1] if listing else "")
        self.serial += 1
        if key in self.topics:
            self.topics[key].replies.append(message)
        else:
            if reply:
                # A reply can arrive without its parent on a partial mesh.
                topic = Topic(Message("MeshTor", "Earlier post unavailable on this link.", topic=key))
                topic.replies.append(message)
            else:
                topic = Topic(message)
            self.topics[key] = topic
        self.topics[key].activity = self.serial
        if len(self.topics) > 120:
            oldest = min(self.topics, key=lambda k: self.topics[k].activity)
            del self.topics[oldest]
        return message

    def ranked(self, query="", newest=False):
        words = query.casefold().split()
        rows = []
        for key, topic in reversed(self.topics.items()):
            if words:
                text = " ".join(m.author + " " + m.body for m in (topic.first, *topic.replies)).casefold()
                if not all(word in text for word in words):
                    continue
            rows.append((key, topic))
        if not newest:
            # A little weight for participation, capped so old threads age out.
            rows.sort(key=lambda r: r[1].activity + min(12, len(r[1].replies)), reverse=True)
        return rows
