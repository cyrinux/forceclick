"""forceclick-menu: run by forceclick on a trackpad deep press. Actions on
the primary selection (whatever text is highlighted) and on the focused
window, in one process: compositor, MPRIS and notifications are spoken to
over their sockets, so showing the menu starts no other program."""

import fcntl
import os
import signal
import sys

from . import actions, desktop, wm
from .entries import Context, menu

# Last resort against a stuck menu or action piling up (as trans did).
MENU_DEADLINE_S = 300
ACTION_DEADLINE_S = 60


def take_lock():
    """A deep press while the menu is open does nothing."""
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "forceclick-menu.lock")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def main():
    # An older forceclick daemon leaves SIGCHLD ignored, breaking wait().
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(MENU_DEADLINE_S)
    lock = take_lock()
    if lock is None:
        return 0

    # Taken at the deep press, while the button is still held: lifting the
    # finger then clicks, so a pressed link opens in the current tab. The
    # title tells whether that happened (see actions.to_container).
    window = wm.focused_window()
    playing = window.app_id.startswith("firefox") and desktop.firefox_playing()
    editor = os.environ.get("EDITOR") or "hx"
    ctx = Context(window=window, firefox_playing=playing, editor=editor)

    def make_menu(selection):
        nonlocal ctx
        ctx = Context(selection=selection, window=window,
                      firefox_playing=playing, editor=editor)
        return menu(ctx)

    try:
        from .popup import choose  # GTK only once the cheap work is done
        choice = choose(make_menu)
    finally:
        os.close(lock)  # released before long actions (screenshots, browser)
    if choice is None:
        return 1
    signal.alarm(ACTION_DEADLINE_S)
    actions.run(choice, ctx)
    signal.alarm(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
