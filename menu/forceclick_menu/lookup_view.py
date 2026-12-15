"""The Look Up card body, after macOS: a fixed-size scrolling page per
source (summary, dictionary + thesaurus, translation, Wikipedia, the action list)
and a tab bar at the bottom. Sources load asynchronously; a source with
nothing to say loses its tab."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import lookup, summary, translate  # noqa: E402
from .entries import TABS  # noqa: E402

WIDTH = 420
HEIGHT = 330
SCROLL_STEP = 60


def esc(text):
    return GLib.markup_escape_text(text or "")


def label(markup, css=None, **props):
    widget = Gtk.Label(xalign=0, wrap=True, use_markup=True, **props)
    widget.set_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR
    widget.set_markup(markup)
    if css:
        widget.add_css_class(css)
    return widget


def sense_markup(number, sense):
    head = f"<b>{number}</b>  " if number else ""
    tags = (f'<span size="small" alpha="60%">{esc(", ".join(sense.labels).upper())}</span> '
            if sense.labels else "")
    text = esc(sense.text)
    if sense.example:
        text = f'{esc(sense.text.rstrip("."))}: <i><span alpha="60%">{esc(sense.example)}</span></i>'
    return head + tags + text


def word_header(word, pos, index=0, phonetic=""):
    sup = f"<sup>{index}</sup>" if index else ""
    reading = f'  <span alpha="55%">|  {esc(phonetic)}  |</span>' if phonetic else ""
    return (f'<span font_family="serif" size="x-large" weight="bold">{esc(word)}</span>'
            f'{sup}{reading}  <i>{esc(pos)}</i>')


class LookupView(Gtk.Box):
    """text: what to translate; word: what to define (may be empty);
    actions: the action list widget; on_open(url): a "more" link;
    long_text: what to summarize (may be empty)."""

    def __init__(self, text, word, actions, on_open, long_text=""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.text, self.word, self.on_open = text, word, on_open
        self.long_text, self.summary_label = long_text, None
        self.actions = actions
        self.pages, self.buttons, self.urls = {}, {}, {}
        self._cancels = []
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                               transition_duration=120)
        self.stack.set_size_request(WIDTH, HEIGHT)
        self.append(self.stack)
        self.append(self.build_tabbar())
        for _key, name, _title in TABS:
            self.add_page(name)
        self.set_page(self.pages["actions"], [actions])
        if not word:
            self.drop("dictionary")
            self.drop("wikipedia")
        if not long_text:
            self.drop("summary")
        self.show_tab("summary" if long_text else "dictionary" if word else "translation")

    def cancel_all(self):
        """The card closed: drop pending sources, stop calling back."""
        for cancel in self._cancels:
            cancel()
        self._cancels.clear()

    # Structure ------------------------------------------------------------

    def build_tabbar(self):
        bar = Gtk.Box(halign=Gtk.Align.CENTER)
        bar.add_css_class("lookup-tabs")
        group = None
        for _key, name, title in TABS:
            button = Gtk.ToggleButton(label=title, can_focus=False)
            button.set_group(group)
            group = group or button
            button.connect("toggled", self.on_toggled, name)
            self.buttons[name] = button
            bar.append(button)
        return bar

    def add_page(self, name):
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.add_css_class("lookup-page")
        scroller.set_child(box)
        self.stack.add_named(scroller, name)
        self.pages[name] = box
        self.set_page(box, [Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                        vexpand=True, width_request=32, height_request=32)])

    def set_page(self, box, widgets, url=None):
        while (child := box.get_first_child()) is not None:
            box.remove(child)
        for widget in widgets:
            box.append(widget)
        name = next(n for n, b in self.pages.items() if b is box)
        self.urls.pop(name, None)  # a stale link must not stay "More"
        if url:
            self.urls[name] = url
            more = label(f'<a href="{esc(url)}">{esc(self.more_label(name))}</a>',
                         "lookup-more", halign=Gtk.Align.END, valign=Gtk.Align.END,
                         vexpand=True, can_focus=False)
            more.connect("activate-link", lambda _l, uri: self.on_open(uri) or True)
            box.append(more)

    @staticmethod
    def more_label(name):
        return {"dictionary": "More on Wiktionary ›",
                "translation": "Open in Google Translate ›",
                "wikipedia": "Read on Wikipedia ›"}.get(name, "More ›")

    def set_error(self, name, message):
        self.set_page(self.pages[name], [label(f'<span alpha="60%">{esc(message)}</span>',
                                               vexpand=True, xalign=0.5)])

    # Tabs -----------------------------------------------------------------

    def visible_tabs(self):
        return [n for _k, n, _t in TABS if self.buttons[n].get_visible()]

    @property
    def current(self):
        return self.stack.get_visible_child_name()

    def on_toggled(self, button, name):
        if button.get_active():
            self.stack.set_visible_child_name(name)
            if name == "actions" and (row := self.actions.get_selected_row()):
                row.grab_focus()

    def show_tab(self, name):
        if name in self.visible_tabs():
            self.buttons[name].set_active(True)
            self.on_toggled(self.buttons[name], name)

    def next_tab(self, delta):
        tabs = self.visible_tabs()
        here = tabs.index(self.current) if self.current in tabs else 0
        self.show_tab(tabs[(here + delta) % len(tabs)])

    def drop(self, name):
        """A source with nothing to show: its tab goes."""
        was_current = self.current == name
        self.buttons[name].set_visible(False)
        if was_current:
            tabs = self.visible_tabs()
            # The first tab is the summary, which is still loading.
            self.show_tab(next((t for t in tabs if t in ("dictionary", "translation",
                                                         "wikipedia", "actions")),
                               tabs[0]))

    def scroll(self, steps):
        scroller = self.stack.get_visible_child()
        adj = scroller.get_vadjustment()
        adj.set_value(adj.get_value() + steps * SCROLL_STEP)

    def activate_more(self):
        url = self.urls.get(self.current)
        if url:
            self.on_open(url)
        return bool(url)

    # Loading --------------------------------------------------------------

    def _track(self, cancel):
        self._cancels.append(cancel)

    def start(self):
        if self.long_text:
            self._track(summary.stream(self.long_text, self.on_summary_text,
                                       self.on_summary_done))
        kinds = translate.WORD_KINDS if self.word else translate.TEXT_KINDS
        self._track(translate.fetch_json(
            translate.request_url(self.text, "fr", kinds), self.on_first))

    def on_first(self, data, error):
        source = translate.parse_translation(data)[1] if data else ""
        if self.word:
            self._track(translate.fetch_json(
                lookup.wikipedia_url(self.word, lookup.wiki_lang(source)),
                self.on_wikipedia))
        if error:
            self.set_error("translation", f"Translation failed: {error}")
            if self.word:
                self.drop("dictionary")
            return
        if self.word:
            self.show_dictionary(lookup.parse_dictionary(self.word, data), source)
        target = translate.target_for(self.text, data)
        if target:
            self._track(translate.fetch_json(
                translate.request_url(self.text, target, ("t", "bd")),
                lambda d, e: self.on_translation(d, e, target)))
        else:
            self.on_translation(data, None, "fr")

    def on_translation(self, data, error, target):
        if error:
            self.set_error("translation", f"Translation failed: {error}")
            return
        text, source = translate.parse_translation(data)
        self.show_translation(lookup.Translation(
            text=text, source=source, target=target,
            alternatives=lookup.parse_alternatives(data)))

    def on_summary_text(self, text):
        if self.summary_label is None:
            self.summary_label = label("", "lookup-result")
            self.set_page(self.pages["summary"], [self.summary_label])
        self.summary_label.set_markup(esc(text))

    def on_summary_done(self, error):
        if error:
            self.set_error("summary", error)
            return
        if self.summary_label is None:  # "done" with no text at all
            self.set_error("summary", "Empty summary")
        elif not self.summary_label.get_text().strip():
            self.drop("summary")

    def on_wikipedia(self, data, _error):
        article = lookup.parse_article(data)
        if article:
            self.show_article(article)
        else:
            self.drop("wikipedia")

    # Pages ----------------------------------------------------------------

    def show_dictionary(self, entry, source):
        if entry.empty:
            self.drop("dictionary")
            return
        widgets = []
        many = len(entry.senses) > 1
        for index, group in enumerate(entry.senses, 1):
            widgets.append(label(word_header(entry.word, group.pos, index if many else 0,
                                             entry.phonetic if index == 1 else ""),
                                 "lookup-heading"))
            numbered = len(group.items) > 1
            for number, sense in enumerate(group.items, 1):
                widgets.append(label(sense_markup(number if numbered else 0, sense),
                                     "lookup-sense"))
        if entry.synonyms:
            widgets += self.thesaurus(entry, source)
        self.set_page(self.pages["dictionary"], widgets,
                      lookup.wiktionary_page(entry.word, source))

    @staticmethod
    def thesaurus(entry, source):
        title = Gtk.Box(spacing=10, margin_top=10)
        title.append(label(f'<span font_family="serif" size="large">'
                           f'{esc(lookup.language_name(source))} Thesaurus</span>',
                           "lookup-section"))
        title.append(Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER))
        widgets = [title]
        for group in entry.synonyms:
            widgets.append(label(f'<span font_family="serif" weight="bold">'
                                 f'{esc(entry.word)}</span>  <i>{esc(group.pos)}</i>',
                                 "lookup-heading"))
            for words in group.items:
                head, rest = words[0], ", ".join(words[1:])
                widgets.append(label(f"<b>{esc(head.upper())}</b>"
                                     + (f", {esc(rest)}" if rest else ""), "lookup-sense"))
        return widgets

    def show_translation(self, result):
        if not result.text:
            self.set_error("translation", "No translation")
            return
        widgets = [label(f'<span size="small" alpha="60%">'
                         f'{esc(lookup.language_name(result.source))} → '
                         f'{esc(lookup.language_name(result.target))}</span>'),
                   label(f'<span size="large">{esc(result.text)}</span>', "lookup-result")]
        widgets += [label(f"<i>{esc(group.pos)}</i>  {esc(', '.join(group.items))}",
                          "lookup-sense") for group in result.alternatives]
        self.set_page(self.pages["translation"], widgets,
                      lookup.translate_page(self.text, result.target))

    def show_article(self, article):
        widgets = [label(f'<span font_family="serif" size="x-large" weight="bold">'
                         f'{esc(article.title)}</span>', "lookup-heading")]
        if article.description:
            widgets.append(label(f'<i><span alpha="60%">{esc(article.description)}</span></i>'))
        extract = (f"“{article.title}” may refer to several topics."
                   if article.disambiguation else article.extract)
        widgets.append(label(esc(extract), "lookup-sense"))
        self.set_page(self.pages["wikipedia"], widgets, article.url)
