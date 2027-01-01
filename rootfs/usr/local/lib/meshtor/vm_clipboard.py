"""One text transfer per host button press over a private VirtIO port."""
import base64
import os
from pathlib import Path
import socket
import sys
import time

PORT = "meshtor.clipboard"
DEVICE = Path("/dev/virtio-ports") / PORT
MAX_TEXT = 16 * 1024
MAX_LINE = 4 * ((MAX_TEXT + 2) // 3) + 16


def encode(text):
    data = text.encode("utf-8")
    if not data or len(data) > MAX_TEXT or b"\0" in data:
        raise ValueError("Select up to 16 KiB of plain text.")
    return b"TEXT " + base64.b64encode(data) + b"\n"


def decode(line):
    if not line.startswith(b"TEXT ") or not line.endswith(b"\n") or len(line) > MAX_LINE:
        raise ValueError("No transferable text.")
    data = base64.b64decode(line[5:-1], validate=True)
    if not data or len(data) > MAX_TEXT or b"\0" in data:
        raise ValueError("Invalid clipboard text.")
    return data.decode("utf-8")


def put(root, text):
    root.clipboard_clear()
    root.clipboard_append(text, type="UTF8_STRING")


def exchange(root, request, blocked):
    """Check before reading a selection or decoding any incoming text."""
    if blocked:
        return b"EMPTY\n"
    if request == b"GET\n":
        return encode(root.clipboard_get(type="UTF8_STRING"))
    put(root, decode(request))
    return b"OK\n"


def guest():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import appearance
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    stream = DEVICE.open("r+b", buffering=0)
    pending = bytearray()

    def receive(fd, mask):
        try:
            chunk = stream.read(4096)
            if not chunk:
                return root.quit()
            pending.extend(chunk)
            if len(pending) > MAX_LINE:
                return root.quit()
            if b"\n" not in pending:
                return
            try:
                reply = exchange(root, bytes(pending), appearance.shield())
            except (tk.TclError, ValueError):
                reply = b"EMPTY\n"
            pending.clear()
            while reply:
                count = stream.write(reply)
                if not count:
                    return root.quit()
                reply = reply[count:]
        except OSError:
            root.quit()

    with stream:
        root.createfilehandler(stream, tk.READABLE, receive)
        stream.write(b"READY\n")
        root.mainloop()


def host(path):
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Clipboard")
    # This helper also ships alone on the host, outside the guest theme.
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background="#13191b", foreground="#edf5f0", font=("DejaVu Sans", 10))
    style.configure("TButton", background="#1d2929", padding=9, bordercolor="#30403f",
                    lightcolor="#1d2929", darkcolor="#1d2929")
    style.map("TButton", foreground=[("disabled", "#acbdb9"), ("active", "#59f2ad")],
              background=[("active", "#0c1011")], bordercolor=[("focus", "#59f2ad")])
    root.resizable(False, False)
    panel = ttk.Frame(root, padding=14)
    panel.pack()
    status = tk.StringVar(value="Waiting for the live desktop…")
    ttk.Label(panel, text="Transfer plain text once", font=("DejaVu Sans", 11, "bold")).grid(
        columnspan=2, sticky="w", pady=(0, 10))
    ttk.Label(panel, textvariable=status, width=42, wraplength=340).grid(row=2, columnspan=2, sticky="w", pady=(10, 0))
    conn = socket.socket(socket.AF_UNIX)
    for _ in range(100):
        try:
            conn.connect(path)
            break
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(.1)
    else:
        return
    conn.settimeout(3)
    reader = conn.makefile("rb")

    def close():
        root.deletefilehandler(conn)
        reader.close()
        conn.close()
        root.destroy()

    def transfer(to_guest):
        # The guest cannot request host clipboard data or initiate writes.
        try:
            payload = encode(root.clipboard_get(type="UTF8_STRING")) if to_guest else b"GET\n"
            conn.sendall(payload)
            reply = reader.readline(MAX_LINE + 1)
            if to_guest:
                if reply != b"OK\n":
                    raise ValueError()
                status.set("Copied to VM. Paste in the guest with Ctrl+V.")
            else:
                put(root, decode(reply))
                status.set("Copied to the host clipboard.")
        except (ValueError, tk.TclError):
            status.set("Select and copy text first. Limit 16 KiB.")
        except OSError:
            close()

    send = ttk.Button(panel, text="Copy to VM", command=lambda: transfer(True), state="disabled")
    take = ttk.Button(panel, text="Copy to host", command=lambda: transfer(False), state="disabled")
    send.grid(row=1, column=0, sticky="ew", padx=(0, 5))
    take.grid(row=1, column=1, sticky="ew", padx=(5, 0))

    def ready(fd, mask):
        try:
            if reader.readline(MAX_LINE + 1) != b"READY\n":
                return close()
        except OSError:
            return close()
        send.configure(state="normal")
        take.configure(state="normal")
        status.set("Choose a direction. No automatic sharing.")

    root.protocol("WM_DELETE_WINDOW", close)
    root.createfilehandler(conn, tk.READABLE, ready)
    root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        guest()
    else:
        host(sys.argv[1])
