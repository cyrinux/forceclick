"""Session services over D-Bus (notifications, MPRIS, app launches) and the
few helper programs that have no in-process equivalent (wtype, wl-copy...)."""

import os
import shutil
import subprocess
import sys
import uuid

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

DBUS_TIMEOUT_MS = 2000
HELPER_TIMEOUT = 5
NOTIFY_MS = 15000
# Set by the wrapper for this process only (LD_PRELOAD loads
# gtk4-layer-shell): programs started from here must not inherit them.
PRIVATE_ENV = ("LD_PRELOAD", "PYTHONPATH", "NIX_PYTHONPATH", "GI_TYPELIB_PATH",
               "GDK_PIXBUF_MODULE_FILE", "GIO_EXTRA_MODULES", "GSK_RENDERER",
               "GDK_DEBUG")


def log(*args):
    print("forceclick-menu:", *args, file=sys.stderr, flush=True)


def child_env():
    return {k: v for k, v in os.environ.items() if k not in PRIVATE_ENV}


_bus_conn = None


def _bus():
    global _bus_conn
    if _bus_conn is None:
        _bus_conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return _bus_conn


def _call(name, path, iface, method, args, reply=None):
    return _bus().call_sync(name, path, iface, method, args,
                            GLib.VariantType(reply) if reply else None,
                            Gio.DBusCallFlags.NONE, DBUS_TIMEOUT_MS, None)


def notify(summary, body):
    """Desktop notification; the body is escaped (swaync renders markup)."""
    try:
        _call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
              "org.freedesktop.Notifications", "Notify",
              GLib.Variant("(susssasa{sv}i)", (
                  "forceclick", 0, "", summary,
                  GLib.markup_escape_text(body), [], {}, NOTIFY_MS)))
    except GLib.Error as err:
        log("notify:", err.message)


def firefox_playing():
    """Firefox publishes its media sessions over MPRIS: true while one of
    them plays (picture-in-picture is only offered then)."""
    try:
        (names,) = _call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                         "org.freedesktop.DBus", "ListNames", None, "(as)").unpack()
        for name in names:
            if not name.lower().startswith("org.mpris.mediaplayer2.firefox"):
                continue
            (status,) = _call(name, "/org/mpris/MediaPlayer2",
                              "org.freedesktop.DBus.Properties", "Get",
                              GLib.Variant("(ss)", ("org.mpris.MediaPlayer2.Player",
                                                    "PlaybackStatus")),
                              "(v)").unpack()
            if status == "Playing":
                return True
    except GLib.Error as err:
        log("mpris:", err.message)
    return False


def _sh_quote(word):
    """Single-quote one word for sh -c."""
    return "'" + word.replace("'", "'\\''") + "'"


def launch(argv):
    """Start a program in its own transient systemd unit (as `systemd-run
    --user`, over D-Bus): it gets its own cgroup instead of the forceclick
    service's, so restarting the service does not kill a browser started
    from here, and nothing is left behind in it.

    The unit runs the command through sh, as the fallback spawn does: argv[0]
    may be a shell helper (browser, screenshot-area, screenshot-ocr) or a
    function from the login shell profile. A unit does not get that profile,
    so helpers that are plain files on PATH are resolved here and run
    directly; the rest go through sh with each argument quoted."""
    exe = shutil.which(argv[0], path=os.environ.get("PATH"))
    if exe:
        exec_argv = [exe, *argv[1:]]
    else:
        sh = shutil.which("sh", path=os.environ.get("PATH")) or "/bin/sh"
        exec_argv = [sh, "-c", " ".join(_sh_quote(a) for a in argv)]
    desc = " ".join(argv)
    unit = f"app-forceclick-{os.path.basename(argv[0])}-{uuid.uuid4().hex[:8]}.service"
    env = [f"{k}={v}" for k, v in child_env().items()]
    props = [
        ("Description", GLib.Variant("s", f"forceclick: {desc[:80]}")),
        ("ExecStart", GLib.Variant("a(sasb)", [(exec_argv[0], exec_argv, False)])),
        ("Environment", GLib.Variant("as", env)),
        ("WorkingDirectory", GLib.Variant("s", os.path.expanduser("~"))),
        ("CollectMode", GLib.Variant("s", "inactive-or-failed")),
    ]
    try:
        _call("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
              "org.freedesktop.systemd1.Manager", "StartTransientUnit",
              GLib.Variant("(ssa(sv)a(sa(sv)))", (unit, "fail", props, [])), "(o)")
    except GLib.Error as err:
        log("launch via systemd failed, spawning directly:", err.message)
        program = argv if exe else ["sh", "-c", " ".join(_sh_quote(a) for a in argv)]
        subprocess.Popen(program, env=child_env(), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def run(argv, data=None, capture=False, quiet=False, timeout=HELPER_TIMEOUT):
    """Short helper call with a timeout: its output as bytes (b"" when not
    captured), or None if it failed. Output only when captured: a helper
    that forks a server (wl-copy) would hold a captured pipe open."""
    try:
        res = subprocess.run(argv, input=data, env=child_env(),
                             stdin=None if data is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL if quiet else None,
                             timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        log(f"{argv[0]}:", err)
        return None
    if res.returncode != 0:
        if not quiet:
            log(f"{argv[0]} exited with {res.returncode}")
        return None
    return res.stdout if capture else b""


def clipboard_text():
    """The clipboard as text, or None (empty, or not text: an image...)."""
    out = run(["wl-paste", "--no-newline", "--type", "text"], capture=True, quiet=True)
    return out.decode("utf-8", "replace") if out is not None else None


def save_clipboard():
    """(mime types, bytes) of the clipboard, whatever it holds, or None.
    All types are handed back to wl-copy: a text clipboard commonly offers
    text/plain;charset=utf-8, text/plain and UTF8_STRING together."""
    types = run(["wl-paste", "--list-types"], capture=True, quiet=True)
    mimes = [t for t in types.decode("utf-8", "replace").splitlines() if t.strip()] if types else []
    for mime in mimes:
        data = run(["wl-paste", "--type", mime], capture=True)
        if data is not None:
            return (mimes, data)
    return None


def restore_clipboard(saved):
    if saved:
        mimes, data = saved
        run(["wl-copy", "--type", mimes[0]], data=data)
        for mime in mimes[1:]:
            run(["wl-copy", "--type", mime])


def set_clipboard(text):
    return run(["wl-copy"], data=text.encode()) is not None


def keys(*args):
    """Key symbols through wtype (the French layout does not remap them)."""
    run(["wtype", *args])
