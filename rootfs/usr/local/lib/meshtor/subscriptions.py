"""Session-only subscriptions to signed offers from direct Global neighbors.

No browser callbacks, persistent keys, provider search or outgoing offers.
Only an explicit local action can give a verified copy to the browser.
"""
from dataclasses import dataclass
import time

from pages import require


@dataclass
class Feed:
    title: str
    origin: str
    publisher: str
    until: float
    expires: float
    remaining: int
    seen: int
    revision: int = 0
    contributors: int = 0
    copy: object = None
    message: str = "Waiting for a provider"

    def matches(self, meta):
        assets = meta.get("assets", {})
        return (assets.get("origin") == self.origin and meta["pub"] == self.publisher
                and assets.get("revision", 0) > self.seen)


class Subscriptions:
    def __init__(self):
        self.feeds = {}
        self.worker = self.active = None

    def cancel(self, key):
        if self.active == key:
            self.worker = self.active = None
        del self.feeds[key]

    def expire(self, now):
        for key, feed in list(self.feeds.items()):
            if now >= feed.until or time.time() >= feed.expires:
                self.cancel(key)
            elif feed.copy:
                feed.copy.expire()
                if not feed.copy.complete:
                    feed.copy = None
                    feed.message = "Copy expired"

    def status(self, now):
        self.expire(now)
        return [dict(id=k, title=f.title, origin=f.origin, remaining=f.remaining,
                     revision=f.revision if f.copy else 0, message=f.message,
                     contributors=f.contributors if f.copy else 0, sync=k == self.active,
                     minutes=max(1, int((f.until-now+59)//60))) for k, f in self.feeds.items()]

    def change(self, data, listings, now):
        self.expire(now)
        action, key = data["action"], data["id"]
        require(type(key) is str)
        if action == "global-subscribe":
            require(data.get("consent") is True, "Confirm background downloads.")
            size = data.get("budget")
            require(type(size) is int and size in (1, 2, 4), "Select a download limit.")
            budget = size * 1024 * 1024
            meta = next((item[0] for k, item, _ in listings.values() if k == key), None)
            require(meta and "revision" in meta.get("assets", {}), "Select an available subscription.")
            assets = meta["assets"]
            require(len(self.feeds) < 3, "Remove a subscription first.")
            require(not any(f.origin == assets["origin"] for f in self.feeds.values()),
                    "Already subscribed for this origin.")
            require(budget >= meta["size"], "Select a larger download limit.")
            self.feeds[key] = Feed(meta["title"], assets["origin"], meta["pub"],
                                   now+3600, time.time()+3600, budget, assets["revision"]-1)
            return {}
        require(key in self.feeds, "Subscription expired.")
        if action == "global-unsubscribe":
            self.cancel(key)
            return {}
        feed = self.feeds[key]
        require(action == "global-saved" and feed.copy and type(data.get("revision")) is int
                and feed.revision == data["revision"],
                "The copy changed. Refresh first.")
        return feed.copy.change_public(dict(action="global-images", id=feed.copy.key))

    def piece(self, key, peer, tag, index, payload, now):
        self.expire(now)
        w = self.worker
        if not w or w.key != key or type(index) is not int:
            return False
        w.expire()
        if not w.fetching or (w.pending.get(index, ())[:2] != (peer, tag) and
                              w.late.get(index, ())[:2] != (peer, tag)):
            return False
        w.piece(peer, tag, index, payload, now)
        return True

    def tick(self, board, room, now):
        if not self.feeds:
            return
        self.expire(now)
        if board.fetching:
            return  # Foreground demand takes priority. No second request window.
        if not self.worker:
            for key, feed in self.feeds.items():
                offers = [(k, item) for k, item, _ in board.listings.values() if feed.matches(item[0])]
                if not offers:
                    continue
                ident, item = max(offers, key=lambda pair: pair[1][0]["assets"]["revision"])
                meta = item[0]
                feed.seen = meta["assets"]["revision"]
                if feed.remaining < meta["size"]:
                    feed.message = "Update exceeds remaining limit"
                    continue
                w = type(board)()
                w.listings = board.listings.copy()
                w.select(ident, item, now)
                w.change("global", False, dict(action="sync", id=ident))
                w.account = feed
                self.worker, self.active = w, key
                feed.message = "Updating"
                break
        w = self.worker
        if not w:
            return
        feed = self.feeds[self.active]
        w.listings = board.listings.copy()
        w.spent = board.spent
        w.turnaround = board.turnaround
        w.tick(room, now)
        board.spent = w.spent
        if w.complete and w.image_token:
            # Retain just the verified copy. No providers, transfer
            # accounting or network capabilities in the saved object.
            saved = type(board)()
            saved.select(w.key, w.item, now)
            saved.until = w.until
            saved.blocks = w.blocks
            saved.advance()
            feed.copy, feed.revision, feed.message = saved, feed.seen, "Ready"
            feed.contributors = len(w.used)
        elif not w.fetching or (not feed.remaining and not w.pending):
            feed.message = "Limit reached" if not feed.remaining else "Update stopped"
        else:
            return
        # One attempt per signed revision. Rotate to avoid starving other feeds.
        key = self.active
        self.feeds[key] = self.feeds.pop(key)
        self.worker = self.active = None
