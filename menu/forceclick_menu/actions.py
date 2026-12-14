"""Run the picked menu entry. Long-lived programs (browser, screenshots)
start in their own systemd unit; short helpers run with a timeout."""

import time
from urllib.parse import quote

from . import desktop, wm
from .entries import editor_target, is_page_url

# The popup has to be gone before Firefox gets the keys.
POPUP_GONE_S = 0.2
CLIPBOARD_SETTLE_S = 0.1


def _keys(*args):
    time.sleep(POPUP_GONE_S)
    desktop.keys(*args)


def open_url(url, ctx):
    """In the Firefox the press was in, else through the browser picker."""
    desktop.launch(["firefox", "--new-tab", url] if ctx.firefox else ["browser", url])


def do_search(ctx):
    open_url(f"https://duckduckgo.com/?q={quote(ctx.first, safe='')}", ctx)


def do_copy(ctx):
    if desktop.set_clipboard(ctx.selection):
        desktop.notify("Copied", ctx.short)


def current_page():
    """URL of the Firefox tab, read through the address bar; the user's
    clipboard (text, image...) is put back."""
    saved = desktop.save_clipboard()
    _keys("-M", "ctrl", "-k", "l", "-k", "c", "-m", "ctrl", "-k", "Escape")
    time.sleep(CLIPBOARD_SETTLE_S)
    url = desktop.clipboard_text()
    desktop.restore_clipboard(saved)
    return url if is_page_url(url) else None


def to_container(name, ctx):
    """Deep press on a link, then pick a container: the link opens there and
    the tab it also navigated (lifting the finger clicked it) goes back."""
    url = current_page()
    if not url:
        desktop.notify("forceclick", "could not read the page URL")
        return
    if wm.focused_window().title != ctx.window.title:
        desktop.keys("-M", "alt", "-k", "Left", "-m", "alt")
    desktop.launch(["firefox", f"ext+container:name={name}&url={quote(url, safe='')}"])


def reopen(_ctx):
    url = current_page()
    if url:
        desktop.launch(["browser", url])
    else:
        desktop.notify("forceclick", "could not read the page URL")


def kitty_rc(ctx, *args):
    """Remote control of the kitty instance that had focus (listen_on
    unix:@kitty in kitty.nix, one socket per instance)."""
    desktop.run(["kitty", "@", "--to", f"unix:@kitty-{ctx.window.pid}", *args])


ACTIONS = {
    "o": lambda c: desktop.launch(["browser", c.first]),
    "s": do_search,
    "c": do_copy,
    "P": lambda c: to_container("Personal", c),
    "W": lambda c: to_container("Work", c),
    "u": reopen,
    "e": lambda c: kitty_rc(c, "launch", "--type=tab", "--cwd=current",
                            c.editor, editor_target(c.first)),
    "l": lambda c: kitty_rc(c, "action", "kitten", "hints", "--type", "url"),
    "f": lambda c: kitty_rc(c, "action", "kitten", "hints", "--type", "path"),
    "h": lambda c: kitty_rc(c, "action", "show_scrollback"),
    "n": lambda c: kitty_rc(c, "launch", "--type=os-window", "--cwd=current"),
    "p": lambda _c: _keys("-M", "ctrl", "-M", "shift", "-k", "bracketright",
                          "-m", "shift", "-m", "ctrl"),
    "r": lambda _c: desktop.launch(["screenshot-area"]),
    "x": lambda _c: desktop.launch(["screenshot-ocr"]),
}


def run(key, ctx):
    """key: an entry's key, or ("open", url) from a Look Up "more" link."""
    if isinstance(key, tuple):
        open_url(key[1], ctx)
        return
    action = ACTIONS.get(key)
    if action:
        action(ctx)
