"""PipeWire devices for the current desktop user. Keep routing in WirePlumber."""
import json
import os
import re
import subprocess
from typing import NamedTuple

OUTPUT = "Audio/Sink"
INPUT = "Audio/Source"


class Device(NamedTuple):
    id: str
    serial: int
    name: str
    title: str
    kind: str


def command(*args):
    return subprocess.run(args, text=True, capture_output=True, check=True,
                          env={**os.environ, "LC_ALL": "C"}, timeout=4).stdout


def devices():
    groups = {OUTPUT: [], INPUT: []}
    defaults = {}
    for obj in json.loads(command("pw-dump")):
        if obj.get("props", {}).get("metadata.name") == "default":
            for prop in obj.get("metadata", []):
                value = prop.get("value")
                if isinstance(value, dict) and prop.get("subject") == 0:
                    defaults[prop["key"]] = value.get("name")
        props = obj.get("info", {}).get("props", {})
        kind = props.get("media.class")
        name = props.get("node.name")
        if (kind not in groups or not name or name == "auto_null" or
                name.endswith(".monitor") or "object.serial" not in props):
            continue
        title = props.get("node.description") or props.get("node.nick") or name
        groups[kind].append(Device(str(obj["id"]), props["object.serial"], name, title, kind))
    for kind, key in ((OUTPUT, "default.audio.sink"), (INPUT, "default.audio.source")):
        groups[kind].sort(key=lambda d: d.name != defaults.get(key))
    return groups


def level(device):
    result = command("wpctl", "get-volume", device.id)
    match = re.search(r"Volume:\s+(\d+(?:\.\d+)?)", result)
    if not match:
        raise ValueError("Device volume unavailable")
    return round(float(match[1]) * 100), "[MUTED]" in result


def read():
    state = {}
    for kind, group in devices().items():
        try:
            current = level(group[0]) if group else None
        except (ValueError, OSError, subprocess.SubprocessError):
            current = None
        state[kind] = group, current
    return state


def change(device, action, value=None):
    # PipeWire can recycle a numeric id after a headset disconnects.
    if device not in devices()[device.kind]:
        raise ValueError("Device disconnected")
    if action == "default":
        command("wpctl", "set-default", device.id)
    elif action == "volume" and 0 <= value <= 100:
        command("wpctl", "set-volume", device.id, f"{value}%")
    elif action == "mute":
        command("wpctl", "set-mute", device.id, "1" if value else "0")
    elif action == "test" and device.kind == OUTPUT:
        volume, muted = level(device)
        if muted or not volume:
            raise ValueError("Output muted")
        command("pw-play", f"--target={device.serial}", "--volume=0.5",
                "/usr/share/sounds/freedesktop/stereo/audio-test-signal.oga")
    else:
        raise ValueError("Invalid sound control")
    return level(device)
