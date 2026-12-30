"""Bounded edits in a visible Neovim workspace. Save to disk from Neovim."""
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
import time


def source(root, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", name):
        raise ValueError()
    path = root / name
    if path.resolve() != path or path.is_symlink():
        raise ValueError()
    if path.exists():
        stat = path.stat()
        if not path.is_file() or stat.st_uid != os.getuid() or stat.st_nlink != 1 or stat.st_size > 524288:
            raise ValueError()
    return path


# Runs as one RPC operation. Model text is data only. No Ex, Lua source,
# simulated keystrokes, writes, commands or path expressions from the model.
BUFFER = r"""
local path, action, expected, first, count, text = ...
local api=vim.api
if action=="open" then
    local b=vim.fn.bufadd(path)
    vim.fn.bufload(b)
    api.nvim_set_current_buf(b)
end
local b=api.nvim_get_current_buf()
local function check(flag, why)
    if not flag then error(why) end
end
check(api.nvim_buf_get_name(b)==path and vim.bo[b].buftype=="", "wrong buffer")
local version=api.nvim_buf_get_changedtick(b)
local n=api.nvim_buf_line_count(b)
if action=="replace" then
    if version~=expected then return {error="Buffer changed. Read it again before editing."} end
    check(first>0 and first-1+count<=n, "bad range")
    local rows=text=="" and {} or vim.split(text,"\n",{plain=true})
    api.nvim_buf_set_lines(b,first-1,first-1+count,true,rows)
    n=api.nvim_buf_line_count(b)
    api.nvim_win_set_cursor(0,{math.min(first,n),0})
end
local result={revision=api.nvim_buf_get_changedtick(b), lines=n, modified=vim.bo[b].modified}
if action=="read" then
    check(first>0 and first<=n, "bad range")
    result.text=table.concat(api.nvim_buf_get_lines(b,first-1,math.min(n,first-1+count),true),"\n")
    check(#result.text<=12000, "select fewer lines")
end
return result
"""


class Editor:
    def __init__(self, channel, root=None):
        self.sock = channel.parent / "editor.sock"
        self.root = root or Path.home() / "Projects" / "Garrett"
        self.stopped = threading.Event()
        self.process = None

    def stop(self):
        self.stopped.set()
        # Leave the editor and unsaved work open, remove our RPC endpoint.
        self.sock.unlink(missing_ok=True)

    def open(self):
        if self.root.resolve() != self.root:
            raise ValueError()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.stat().st_uid != os.getuid() or self.root.stat().st_mode & 0o022:
            raise ValueError()
        if not self.sock.is_socket():
            self.process = subprocess.Popen([
                "/usr/bin/xfce4-terminal", "--disable-server", "--title=Neovim · Agent Garrett",
                "--working-directory=" + str(self.root), "--execute", "/usr/bin/nvim",
                "--clean", "-i", "NONE", "-n", "--listen", str(self.sock),
                "--cmd", "set nomodeline noexrc noswapfile noundofile nobackup hidden number",
            ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(80):
                if self.stopped.wait(.05) or self.sock.is_socket():
                    break

    def call(self, args):
        import msgpack
        action = args["action"]
        if self.stopped.is_set():
            raise ValueError()
        path = source(self.root, args["file"])
        if action == "open":
            self.open()
        params = [str(path), action, args.get("revision"), args.get("first", 1),
                  args.get("count", 60), args.get("text", "")]
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(2)
            sock.connect(str(self.sock))
            if self.stopped.is_set():
                raise ValueError()
            sock.sendall(msgpack.packb([0, 1, "nvim_exec_lua", [BUFFER, params]], use_bin_type=True))
            stream = msgpack.Unpacker(raw=False, max_buffer_size=65536)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                chunk = sock.recv(16384)
                if not chunk:
                    break
                stream.feed(chunk)
                for response in stream:
                    if response[:2] == [1, 1]:
                        _, _, error, result = response
                        if error or not isinstance(result, dict):
                            return {"error": "Check the active file, revision and line range in Neovim."}
                        return {"file": args["file"], **result}
        raise ValueError()
