"""Context popup at the pointer, macOS Look Up style: a card with an arrow
pointing at the pressed spot. With text selected it is the Look Up card
(dictionary, translation, Wikipedia, actions); otherwise the action list.
Click an entry or press its key; Escape or clicking elsewhere closes it.

Wayland hides the pointer position from clients, except over their own
surfaces. So the popup is a transparent full-screen layer-shell overlay: the
compositor reports where the pointer enters it, and the card is drawn there.
The overlay also catches the "click elsewhere" that dismisses it. Having the
keyboard, it also receives the primary selection, so no wl-paste is needed."""

import os
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

from . import summary, wm  # noqa: E402
from .entries import TABS  # noqa: E402
from .lookup_view import LookupView  # noqa: E402
from .placement import ARROW_H, ARROW_W, place  # noqa: E402
from .style import CSS  # noqa: E402

APP_ID = "name.levis.forceclick.popup"
# Compositors only report the pointer to a new surface once it moves, and
# not at all while the deep-pressed button is still held (the window under
# it keeps the grab). So nudge it 1px and back until a position arrives.
NUDGE_MS = 80
FALLBACK_MS = 3000  # then centre the card
# The selection offer arrives ~20 ms after the overlay gets the keyboard;
# none arrives when nothing is selected.
SELECTION_WAIT_MS = 250
DEBUG = bool(os.environ.get("FORCECLICK_DEBUG"))
# FORCECLICK_BENCH=1: print the time to the first frame and quit.
BENCH = bool(os.environ.get("FORCECLICK_BENCH"))
START = time.monotonic()


def debug(*args):
    if DEBUG:
        ms = round(1000 * (time.monotonic() - START))
        print(f"forceclick-popup [{ms} ms]:", *args, file=sys.stderr, flush=True)


def ydotool_nudge():
    """niri has no pointer move action: go through ydotoold."""
    if not os.environ.get("YDOTOOL_SOCKET"):
        return False
    for dx in ("1", "-1"):
        try:
            subprocess.run(["ydotool", "mousemove", "-x", dx, "-y", "0"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            return False
    return True


def fit(label, text, max_chars):
    """Full width up to max_chars, ellipsized beyond. Gtk.Fixed (used to
    place the card) gives children their minimum size, and an ellipsized
    label's minimum is a lone "...", so the minimum must be the text."""
    label.set_ellipsize(3)  # Pango.EllipsizeMode.END
    label.set_width_chars(min(len(text), max_chars))
    label.set_max_width_chars(max_chars)


def draw_arrow(area, cr, width, height):
    """The card's pointer, filled with the arrow widget's CSS colour (set to
    the card background in style.py)."""
    color = area.get_color()
    cr.set_source_rgba(color.red, color.green, color.blue, color.alpha)
    tip, base = (height, 0) if area.down else (0, height)
    cr.move_to(0, base)
    cr.line_to(width / 2, tip)
    cr.line_to(width, base)
    cr.close_path()
    cr.fill()


class Popup(Adw.Application):
    """make_menu(selection) -> entries.Menu is called once the primary
    selection is known; choice is the picked key, or ("open", url)."""

    def __init__(self, make_menu):
        # NON_UNIQUE: a new deep press must not hand over to a stale instance.
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.make_menu = make_menu
        self.entries = []
        self.selection = None
        self.choice = None
        self.pointer = None
        self.shown = False
        self.lookup = None

    def shutdown(self):
        if self.lookup is not None:
            self.lookup.cancel_all()
        self.win.set_visible(False)  # gone before the action sends keys
        self.quit()

    def finish(self, key):
        self.choice = key
        self.shutdown()

    def build_list(self):
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        listbox.add_css_class("entries")
        for key, label in self.entries:
            row = Gtk.ListBoxRow()
            row.key = key
            box = Gtk.Box(spacing=18)
            text = Gtk.Label(label=label, xalign=0, hexpand=True)
            fit(text, label, 48)
            hint = Gtk.Label(label=key)
            hint.add_css_class("key-hint")
            box.append(text)
            box.append(hint)
            row.set_child(box)
            listbox.append(row)
        listbox.connect("row-activated", lambda _l, row: self.finish(row.key))
        return listbox

    def build_card(self, selection):
        menu = self.make_menu(selection)
        self.entries = menu.entries
        listbox = self.build_list()
        first = listbox.get_row_at_index(0)
        if first:
            listbox.select_row(first)
        if menu.lookup_text:
            self.card.add_css_class("lookup")
            self.lookup = LookupView(menu.lookup_text, menu.lookup_word, listbox,
                                     lambda url: self.finish(("open", url)),
                                     menu.summary_text)
            self.card.append(self.lookup)
            self.lookup.start()
            return
        for text, css, chars in ((menu.title, "popup-title", 48),
                                 (menu.subtitle, "popup-subtitle", 56)):
            if text:
                label = Gtk.Label(label=text, xalign=0)
                label.add_css_class(css)
                fit(label, text, chars)
                self.card.append(label)
        self.card.append(listbox)
        if first:
            first.grab_focus()

    # Selection ------------------------------------------------------------

    def got_selection(self, text):
        if self.selection is not None:
            return
        self.selection = (text or "")[:summary.MAX_CHARS]
        debug("selection", repr(self.selection[:40]))
        self.build_card(self.selection)
        self.maybe_show()

    def read_selection(self, clipboard):
        formats = clipboard.get_formats()
        if clipboard.is_local() or not formats.contain_gtype(GObject.TYPE_STRING):
            return False
        def done(cb, res):
            try:
                self.got_selection(cb.read_text_finish(res))
            except GLib.Error as err:
                debug("selection read failed:", err.message)
                self.got_selection("")
        clipboard.read_text_async(None, done)
        return True

    def watch_selection(self):
        clipboard = Gdk.Display.get_default().get_primary_clipboard()
        if not self.read_selection(clipboard):
            clipboard.connect("changed", self.read_selection)
        GLib.timeout_add(SELECTION_WAIT_MS, lambda: self.got_selection("") or False)

    # Placement ------------------------------------------------------------

    def on_pointer(self, x, y):
        if self.pointer is None:
            debug("pointer at", x, y)
            self.pointer = (x, y)
            self.maybe_show()

    def maybe_show(self):
        """Place the card and its arrow at the pointer, once both the
        pointer and the menu are known. The card keeps its size after
        (the Look Up pages scroll), so it never has to move."""
        if self.shown or self.pointer is None or self.selection is None:
            return
        if not self.win.get_mapped() or not self.win.get_width():
            GLib.idle_add(self.maybe_show)  # the surface is not sized yet
            return
        self.shown = True
        _min, nat = self.card.get_preferred_size()
        spot = place(self.pointer, (nat.width, nat.height),
                     (self.win.get_width(), self.win.get_height()))
        self.fixed.move(self.card, spot.card_x, spot.card_y)
        self.arrow.down = spot.arrow_down
        self.fixed.move(self.arrow, spot.arrow_x, spot.arrow_y)
        self.card.set_opacity(1)
        self.arrow.set_opacity(1)

    def nudge(self):
        if self.pointer is not None:
            return GLib.SOURCE_REMOVE
        if wm.sway_nudge_pointer() or ydotool_nudge():
            return GLib.SOURCE_CONTINUE
        debug("no way to nudge the pointer")
        return GLib.SOURCE_REMOVE

    def place_centered(self):
        if self.pointer is None:
            debug("no pointer position after", FALLBACK_MS, "ms: centring")
            _min, nat = self.card.get_preferred_size()
            self.on_pointer(self.win.get_width() // 2,
                            (self.win.get_height() + nat.height) // 2)
        return GLib.SOURCE_REMOVE

    # Input ----------------------------------------------------------------

    def on_lookup_key(self, keyval, char):
        """Tabs: Tab/Left/Right or their letter. Up/Down scroll the source
        pages (the action list moves its own selection); Return follows
        the page's "more" link."""
        view = self.lookup
        steps = {Gdk.KEY_Tab: 1, Gdk.KEY_Right: 1, Gdk.KEY_ISO_Left_Tab: -1,
                 Gdk.KEY_Left: -1}
        if keyval in steps:
            view.next_tab(steps[keyval])
            return True
        for key, name, _title in TABS:
            if char == key:
                view.show_tab(name)
                return True
        if view.current == "actions":
            return False
        scroll = {Gdk.KEY_Down: 1, Gdk.KEY_Up: -1, Gdk.KEY_Page_Down: 4,
                  Gdk.KEY_Page_Up: -4, Gdk.KEY_space: 4}
        if keyval in scroll:
            view.scroll(scroll[keyval])
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return view.activate_more()
        return False

    def on_key(self, _ctrl, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.shutdown()
            return True
        char = chr(Gdk.keyval_to_unicode(keyval) or 0)
        if self.lookup and self.on_lookup_key(keyval, char):
            return True
        for key, _label in self.entries:
            if char and key == char:
                self.finish(key)
                return True
        return False

    def on_press(self, gesture, _n, x, y):
        point = Graphene.Point().init(x, y)
        inside = False
        for widget in (self.card, self.arrow):
            ok, bounds = widget.compute_bounds(self.win)
            inside = inside or (ok and bounds.contains_point(point))
        if not self.shown or not inside:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.shutdown()

    # Setup ----------------------------------------------------------------

    def make_window(self):
        win = Gtk.ApplicationWindow(application=self, title="forceclick")
        win.add_css_class("forceclick")
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "forceclick")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM,
                     LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(win, edge, True)
        LayerShell.set_exclusive_zone(win, -1)  # cover bars too
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
        return win

    def add_controllers(self):
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda _c, x, y: self.on_pointer(x, y))
        motion.connect("motion", lambda _c, x, y: self.on_pointer(x, y))
        self.win.add_controller(motion)

        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self.on_press)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.win.add_controller(click)

        keys = Gtk.EventControllerKey()
        # Capture: Tab and arrows must not move the focus first.
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.win.add_controller(keys)

    def add_bench(self):
        def painted(*_):
            print(f"first frame {1000 * (time.monotonic() - START):.0f} ms",
                  file=sys.stderr, flush=True)
            self.quit()
        self.win.connect("map", lambda w: w.get_frame_clock().connect(
            "after-paint", painted))

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.win = self.make_window()
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.add_css_class("card-popup")
        self.card.set_opacity(0)  # until placed
        self.arrow = Gtk.DrawingArea(content_width=ARROW_W, content_height=ARROW_H)
        self.arrow.add_css_class("popup-arrow")
        self.arrow.down = True
        self.arrow.set_draw_func(draw_arrow)
        self.arrow.set_opacity(0)
        self.fixed = Gtk.Fixed()
        self.fixed.put(self.card, 0, 0)
        self.fixed.put(self.arrow, 0, 0)  # after: drawn over the card border
        self.win.set_child(self.fixed)
        self.add_controllers()
        if BENCH:
            self.add_bench()
        self.win.present()

        self.watch_selection()
        GLib.timeout_add(NUDGE_MS, self.nudge)
        GLib.timeout_add(FALLBACK_MS, self.place_centered)


def choose(make_menu):
    """Show the popup; the picked key, or None."""
    app = Popup(make_menu)
    app.run([])
    return app.choice
