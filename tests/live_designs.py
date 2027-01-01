"""Run two offline transports on loopback and verify the real room transfer."""
from contextlib import ExitStack
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "rootfs/usr/local/lib/meshtor")]
from build_stack import compile_design
from hub import Hub
import stacks


def change(hub, action, **kwargs):
    return hub.change(dict(action=action, generation=hub.generation, **kwargs))


def run(exe):
    base = 30000 + secrets.randbelow(10000)
    lab = secrets.token_hex(16)
    pack = compile_design(ROOT / "profiles/harbour")
    key = stacks.identifier(pack)

    with ExitStack() as resources:
        nodes = []
        for index in range(2):
            home = Path(resources.enter_context(tempfile.TemporaryDirectory()))
            env = dict(PATH=os.environ["PATH"], HOME=str(home), MT_OFFLINE="1", MT_LAB=lab,
                       MT_OFFSET=str(base+index*4), MT_LAN_PORT=str(base+16))
            proc = subprocess.Popen([str(exe)], cwd=home, env=env)

            @resources.callback
            def finish(proc=proc):
                proc.terminate()
                try:
                    proc.wait(3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

            control = home / "control"
            deadline = time.monotonic()+8
            while not control.is_socket():
                assert time.monotonic() < deadline and proc.poll() is None
                time.sleep(.05)
            hub = Hub("offline", control)
            resources.callback(hub.close)
            nodes.append((home, hub))

        def tick():
            for home, hub in nodes:
                with patch.object(Path, "home", return_value=home), patch.object(stacks, "BUNDLED", home/"catalog"):
                    hub.tick()
            time.sleep(.04)

        (owner_home, owner), (visitor_home, visitor) = nodes
        (owner_home/"catalog").write_bytes(stacks.encode([pack]))
        with patch.object(stacks, "BUNDLED", owner_home/"catalog"):
            change(owner, "create", color="mint", title="Quay", design=key)
            invitation = change(owner, "invite")["token"]
        deadline = time.monotonic() + 25
        while not owner.state()["ready"]:
            tick()
            assert time.monotonic() < deadline
        change(visitor, "join", token=invitation, address="127.0.0.1")
        while visitor.design.note != "Added to Settings":
            tick()
            assert time.monotonic() < deadline, visitor.design.note
        assert visitor.view == owner.record["doc"]
        with patch.object(Path, "home", return_value=visitor_home), patch.object(stacks, "BUNDLED", visitor_home/"catalog"):
            assert stacks.selection() == ("", {})
            assert list(stacks.catalog()[1]) == [key]
            stacks.select(key)
            assert stacks.active() == pack
        print("Two offline nodes verified the signed page, fetched one design and applied it locally.")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
