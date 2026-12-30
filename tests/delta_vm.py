"""Disposable signed update check over a private two-guest Internet."""
import base64
from hashlib import sha256
from time import monotonic, sleep

from books_vm import usage
from peer_web_vm import api, report


def current(check, timeout):
    end = monotonic() + timeout
    while monotonic() < end:
        view = api("state")["collection"]
        if view and check(view):
            return view
        sleep(.2)
    raise TimeoutError("No matching revision")


def exercise(count, index):
    state = api("state")
    assert count == 1 and state["mode"] == "private" and state["owner"] == (index == 1)
    gen = state["generation"]
    body = b"!<arch>\ndebian-binary " + b"".join(sha256(i.to_bytes(4)).digest() for i in range(73728))
    if index == 1:
        for revision in (1, 2):
            files = [dict(name="example.deb", data=base64.b64encode(body).decode()),
                     dict(name="guide.md", data=base64.b64encode(f"Edition {revision}".encode()).decode())]
            api("library-publish", generation=gen, public=True, title="Library", files=files)
            report("published", revision, len(body))
            if revision == 1:
                sleep(85)
        return 0
    previous = None
    for revision in (1, 2):
        c = current(lambda x: x["id"] != previous and x["sources"], 105)
        assert not c["received"] and not c["sync"] and not c["sharing"]
        assert bool(c["reusable"]) == (revision == 2)
        previous = c["id"]
        before = usage()
        start = monotonic()
        api("library-sync", generation=gen, id=previous)
        c = current(lambda x: x["id"] == previous and x["complete"], 80)
        after = usage()
        report("delta", revision, c["total"], c["reused"], round(1000*(monotonic()-start)),
               after[2]-before[2], after[3]-before[3])
        assert not c["sharing"]
        if revision == 2:
            assert c["reused"] > len(body) * .98
        files = api("library-view", generation=gen, id=previous)["files"]
        assert next(f["text"] for f in files if f["name"] == "guide.md") == f"Edition {revision}"
    api("library-discard", generation=gen, id=previous)
    return 0
