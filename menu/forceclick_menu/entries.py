"""What the menu offers, from the selection and the focused window. Pure:
no I/O, so it is unit tested without a session."""

import os
import re
from dataclasses import dataclass

from . import summary
from .lookup import is_word

# What Look Up translates; a summary reads up to summary.MAX_CHARS.
MAX_SELECTION = 2000
# Look Up card tabs, picked by key like the actions (none may clash).
TABS = (("m", "summary", "Summary"), ("d", "dictionary", "Dictionary"),
        ("t", "translation", "Translation"),
        ("w", "wikipedia", "Wikipedia"), ("a", "actions", "Actions"))
URL_RE = re.compile(r"^(https?|ftp)://\S+$")
# Address-bar URLs: web/ftp links and Firefox's about:, ext+, moz-extension:...
PAGE_URL_RE = re.compile(r"^([a-z]+://|(about|ext\+[a-z-]+|moz-extension|chrome):)")


@dataclass(frozen=True)
class Window:
    app_id: str = ""
    pid: int = 0
    title: str = ""


@dataclass(frozen=True)
class Context:
    selection: str = ""
    window: Window = Window()
    firefox_playing: bool = False
    editor: str = "hx"

    @property
    def first(self):
        """First non-blank line, trimmed: menu labels and one-line actions."""
        for line in self.selection.splitlines():
            if line.strip():
                return line.strip()
        return ""

    @property
    def short(self):
        return self.first[:40]

    @property
    def is_url(self):
        return bool(URL_RE.match(self.first))

    @property
    def firefox(self):
        # Firefox profiles/containers launched with their own app_id.
        return self.window.app_id.startswith("firefox")

    @property
    def kitty(self):
        # Not aerc & co, which run with their own class.
        return self.window.app_id == "kitty"

    @property
    def editor_name(self):
        return os.path.basename(self.editor.split()[0]) if self.editor else "hx"


@dataclass(frozen=True)
class Menu:
    title: str
    subtitle: str
    entries: list
    lookup_text: str = ""   # set: show the Look Up card (translation)
    lookup_word: str = ""   # set: also dictionary and Wikipedia
    summary_text: str = ""  # set: long text, also a summary


def menu(ctx):
    text = ctx.selection.strip() if ctx.first and not ctx.is_url else ""
    one_line = "\n" not in text
    return Menu(title=menu_title(ctx), subtitle=menu_subtitle(ctx),
                entries=entries(ctx),
                lookup_text=text[:MAX_SELECTION],
                lookup_word=text if one_line and is_word(text) else "",
                summary_text=text if summary.wanted(text) else "")


def menu_title(ctx):
    return f"« {ctx.short} »" if ctx.short else "nothing selected"


def menu_subtitle(ctx):
    return ctx.window.title[:60]


def entries(ctx):
    """[(key, label)] for this context, in menu order."""
    out = []
    if ctx.first:
        # Translation and definitions are the Look Up card's tabs.
        out.append(("o", "open link") if ctx.is_url else ("s", "search web"))
        out.append(("c", "copy to clipboard"))
    if ctx.firefox:
        out += [("P", "open in Personal container"),
                ("W", "open in Work container"),
                ("u", "reopen page in... (container / other browser)")]
        if ctx.firefox_playing:
            out.append(("p", "picture-in-picture video"))
    if ctx.kitty:
        if ctx.first and not ctx.is_url:
            out.append(("e", f"edit in {ctx.editor_name}"))
        out += [("l", "open a URL shown in the terminal"),
                ("f", "open a file path shown in the terminal"),
                ("h", "scrollback in a pager"),
                ("n", "new terminal in this directory")]
    out += [("r", "screenshot area"), ("x", "OCR area to clipboard")]
    return out


def editor_target(first):
    """"src/main.c:42:7: error" or "src/main.c:42" -> "src/main.c:42";
    a bare path stays as is."""
    word = first.split(" ", 1)[0].rstrip(":")
    path, _, rest = word.partition(":")
    line = rest.split(":", 1)[0]
    return f"{path}:{line}" if line.isdigit() else path


def is_page_url(text):
    return bool(text and PAGE_URL_RE.match(text))
