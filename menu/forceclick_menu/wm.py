"""Compositor IPC over its socket (sway i3-ipc, niri JSON), no swaymsg/jq."""

import json
import os
import socket
import stat
import struct
import sys

from .entries import Window

SWAY_MAGIC = b"i3-ipc"
SWAY_HEADER = struct.Struct("=6sII")  # magic, payload length, type
SWAY_RUN_COMMAND = 0
SWAY_GET_TREE = 4
TIMEOUT = 1.0


def _socket_path(var):
    path = os.environ.get(var, "")
    try:
        return path if path and stat.S_ISSOCK(os.stat(path).st_mode) else ""
    except OSError:
        return ""


def current():
    """"niri", "sway" or "". Test the socket, not the variable: after a
    switch, a stale SWAYSOCK or NIRI_SOCKET can linger (as wm-current)."""
    if _socket_path("NIRI_SOCKET"):
        return "niri"
    if _socket_path("SWAYSOCK"):
        return "sway"
    return ""


def _recv_exact(sock, size):
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("compositor closed the IPC socket")
        data += chunk
    return data


def sway_pack(kind, payload=b""):
    return SWAY_HEADER.pack(SWAY_MAGIC, len(payload), kind) + payload


def sway_request(kind, payload=b""):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.connect(os.environ["SWAYSOCK"])
        sock.sendall(sway_pack(kind, payload))
        magic, size, _kind = SWAY_HEADER.unpack(_recv_exact(sock, SWAY_HEADER.size))
        if magic != SWAY_MAGIC:
            raise ConnectionError("not an i3-ipc reply")
        return json.loads(_recv_exact(sock, size))


def niri_request(request):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(TIMEOUT)
        sock.connect(os.environ["NIRI_SOCKET"])
        sock.sendall(json.dumps(request).encode() + b"\n")
        line = b""
        while not line.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            line += chunk
        reply = json.loads(line)
        if "Err" in reply:
            raise ConnectionError(f"niri: {reply['Err']}")
        return reply["Ok"]


def sway_focused(tree):
    """The focused node of a sway tree as a Window, or an empty Window."""
    stack = [tree]
    while stack:
        node = stack.pop()
        if node.get("focused"):
            props = node.get("window_properties") or {}
            return Window(app_id=node.get("app_id") or props.get("class") or "",
                          pid=node.get("pid") or 0,
                          title=node.get("name") or "")
        stack.extend(node.get("nodes", []))
        stack.extend(node.get("floating_nodes", []))
    return Window()


def focused_window():
    """The focused window, or an empty Window when it cannot be asked."""
    try:
        wm = current()
        if wm == "sway":
            return sway_focused(sway_request(SWAY_GET_TREE))
        if wm == "niri":
            win = niri_request("FocusedWindow").get("FocusedWindow") or {}
            return Window(app_id=win.get("app_id") or "",
                          pid=win.get("pid") or 0,
                          title=win.get("title") or "")
    except (OSError, ValueError, KeyError) as err:
        print(f"forceclick-menu: focused window: {err}", file=sys.stderr)
    return Window()


def sway_nudge_pointer():
    """Net-zero pointer move, so the overlay learns where the pointer is.
    Exact on sway (no acceleration); False when not on sway."""
    if current() != "sway":
        return False
    try:
        sway_request(SWAY_RUN_COMMAND,
                     b"seat - cursor move 1 0; seat - cursor move -1 0")
        return True
    except (OSError, ValueError):
        return False
