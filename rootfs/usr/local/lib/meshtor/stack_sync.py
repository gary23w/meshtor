"""Send one bounded design on demand, directly to a room member."""
import json

import stacks

GET = "design-get "
DATA = "design-data "


class Transfer:
    def __init__(self):
        self.key = self.note = ""
        self.pending = None
        self.sent = {}

    def prune(self, peers):
        self.sent = {p: when for p, when in self.sent.items() if p in peers}
        if self.pending and self.pending[0] not in peers:
            self.pending = None

    def offer(self, doc, room, peer, now):
        # Called only after verifying the owner's signed document and request nonce.
        key = stacks.offered(doc)
        if key != self.key:
            self.key, self.note, self.pending = key, "", None
        if not key or self.note or (self.pending and now - self.pending[1] < 20):
            return
        bundled, saved = stacks.catalog()
        if key in bundled or key in saved:
            self.note = "In Settings"
        elif len(saved) >= stacks.CAPACITY:
            self.note = "Design shelf full. Remove a download in Settings, then rejoin."
        else:
            self.pending = (peer, now)
            room.post(peer, GET + key)

    def serve(self, doc, room, peer, payload, now):
        key = stacks.offered(doc)
        if not key or payload != GET + key or now - self.sent.get(peer, -10) < 10:
            return
        bundled, saved = stacks.catalog()
        pack = bundled.get(key) or saved.get(key)
        if pack:
            self.sent[peer] = now
            room.post(peer, DATA + stacks.encode(pack).decode("ascii"))

    def receive(self, doc, peer, payload, now):
        if not self.pending or self.pending[0] != peer or now - self.pending[1] > 30:
            return
        if self.key != stacks.offered(doc):
            return
        self.pending = None
        try:
            data = payload[len(DATA):]
            if not data.isascii() or len(data) > stacks.MAX_BYTES:
                raise ValueError
            stacks.save_download(self.key, json.loads(data))
        except (ValueError, TypeError, RecursionError, OverflowError):
            self.note = "Design could not be verified or saved."
        except OSError:
            self.note = "Design storage unavailable."
        else:
            self.note = "Added to Settings"
