"""Unit tests for the pure parts of forceclick-menu (no session, no GTK)."""

import json
import unittest

from forceclick_menu import lookup, summary, translate, wm
from forceclick_menu.entries import (TABS, Context, Window, editor_target, entries,
                                     is_page_url, menu, menu_subtitle, menu_title)
from forceclick_menu.placement import ARROW_H, EDGE, place

FIREFOX = Window(app_id="firefox-aws", pid=10, title="AWS console")
KITTY = Window(app_id="kitty", pid=42, title="~/src")


def keys(ctx):
    return [k for k, _label in entries(ctx)]


class EntriesTest(unittest.TestCase):
    def test_nothing_selected_anywhere(self):
        ctx = Context()
        self.assertEqual(keys(ctx), ["r", "x"])
        self.assertEqual(menu_title(ctx), "nothing selected")

    def test_text_selection(self):
        ctx = Context(selection="\n   bonjour le monde  \nsecond")
        self.assertEqual(ctx.first, "bonjour le monde")
        self.assertEqual(keys(ctx), ["s", "c", "r", "x"])
        self.assertEqual(menu_title(ctx), "« bonjour le monde »")

    def test_url_selection(self):
        ctx = Context(selection="https://example.org/a?b=c")
        self.assertEqual(keys(ctx), ["o", "c", "r", "x"])

    def test_firefox_entries_and_pip_only_when_playing(self):
        self.assertEqual(keys(Context(window=FIREFOX)), ["P", "W", "u", "r", "x"])
        playing = Context(window=FIREFOX, firefox_playing=True)
        self.assertIn("p", keys(playing))

    def test_kitty_edit_uses_editor_name(self):
        ctx = Context(selection="src/main.c:42", window=KITTY, editor="/usr/bin/nvim")
        self.assertEqual(dict(entries(ctx))["e"], "edit in nvim")
        self.assertNotIn("e", keys(Context(selection="https://x.y", window=KITTY)))

    def test_short_and_subtitle_are_truncated(self):
        ctx = Context(selection="x" * 100, window=Window(title="t" * 100))
        self.assertEqual(len(ctx.short), 40)
        self.assertEqual(len(menu_subtitle(ctx)), 60)

    def test_keys_are_unique_and_leave_the_tab_keys_free(self):
        for window in (KITTY, FIREFOX):
            ctx = Context(selection="word", window=window, firefox_playing=True)
            all_keys = keys(ctx) + [k for k, _n, _t in TABS]
            self.assertEqual(len(all_keys), len(set(all_keys)))


class MenuTest(unittest.TestCase):
    def test_word_gets_the_full_look_up(self):
        m = menu(Context(selection="  maison "))
        self.assertEqual((m.lookup_text, m.lookup_word), ("maison", "maison"))

    def test_sentence_is_only_translated(self):
        m = menu(Context(selection="the quick brown fox jumps"))
        self.assertEqual(m.lookup_text, "the quick brown fox jumps")
        self.assertEqual(m.lookup_word, "")
        self.assertEqual(menu(Context(selection="a\nb")).lookup_word, "")

    def test_long_text_also_gets_a_summary(self):
        long = "word " * 200
        m = menu(Context(selection=long))
        self.assertEqual(m.summary_text, long.strip())
        self.assertEqual(len(m.lookup_text), 1000 - 1)
        self.assertEqual(menu(Context(selection="short text")).summary_text, "")

    def test_translation_is_capped_but_not_the_summary(self):
        long = "x" * 5000
        m = menu(Context(selection=long))
        self.assertEqual(len(m.lookup_text), 2000)
        self.assertEqual(len(m.summary_text), 5000)

    def test_url_and_nothing_get_the_plain_menu(self):
        for sel in ("https://example.org", ""):
            m = menu(Context(selection=sel))
            self.assertEqual((m.lookup_text, m.lookup_word), ("", ""))


class SummaryTest(unittest.TestCase):
    def test_config_defaults_and_env(self):
        self.assertEqual(summary.config({}), (summary.DEFAULT_URL, summary.DEFAULT_MODEL))
        env = {"FORCECLICK_OLLAMA_URL": "http://box:1234/",
               "FORCECLICK_SUMMARY_MODEL": "llama3.2:1b"}
        self.assertEqual(summary.config(env), ("http://box:1234", "llama3.2:1b"))

    def test_request_body(self):
        body = json.loads(summary.request_body("  " + "a" * 20000, "m:1b"))
        self.assertEqual(body["model"], "m:1b")
        self.assertTrue(body["stream"])
        self.assertEqual(len(body["prompt"]), summary.MAX_CHARS)
        self.assertIn("bullet", body["system"])

    def test_parse_line(self):
        self.assertEqual(summary.parse_line('{"response": "• a", "done": false}'),
                         ("• a", False, None))
        self.assertEqual(summary.parse_line('{"response": "", "done": true}'),
                         ("", True, None))
        self.assertEqual(summary.parse_line('{"error": "boom"}'), ("", True, "boom"))
        self.assertEqual(summary.parse_line("garbage"), ("", False, None))
        self.assertEqual(summary.parse_line("[1]"), ("", False, None))

    def test_clean_drops_thinking(self):
        self.assertEqual(summary.clean("<think>hmm</think>\n• a"), "• a")
        self.assertEqual(summary.clean("<think>still thinking"), "")
        self.assertEqual(summary.clean(" • a "), "• a")
        self.assertEqual(summary.clean("• a. • b\n•c"), "• a.\n• b\n• c")
        self.assertEqual(summary.clean("Summary:\n• a"), "Summary:\n• a")

    def test_stream_cleaner_matches_clean(self):
        # Feed one character at a time: same result as clean() on the whole.
        text = "<think>hmm</think>\n• one. • two <b>\n•three"
        cleaner = summary.StreamCleaner()
        for ch in text:
            cleaner.feed(ch)
        self.assertEqual(cleaner._render(), summary.clean(text))
        # An open think block hides its content while streaming.
        self.assertEqual(summary.StreamCleaner().feed("<think>st"), "")
        self.assertEqual(summary.StreamCleaner().feed("<think>st</think>• a"),
                         "• a")
        # Pieces split anywhere, including inside markers.
        c = summary.StreamCleaner()
        for piece in ("• a", " • ", "b<th", "ink>x</think>", "• c"):
            c.feed(piece)
        self.assertEqual(c._render(),
                         summary.clean("• a • b<think>x</think>• c"))

    def test_error_message(self):
        missing = '{"error": "model \'q:1b\' not found"}'
        self.assertEqual(summary.error_message(404, missing, "q:1b"),
                         "Model q:1b is missing: ollama pull q:1b")
        self.assertEqual(summary.error_message(0, "", "q"), "Ollama is not running")
        self.assertEqual(summary.error_message(500, '{"error": "oom"}', "q"),
                         "Summary failed: oom")
        self.assertEqual(summary.error_message(502, "", "q"), "Summary failed: HTTP 502")
        self.assertEqual(summary.status_message(400, missing, "q:1b"),
                         "Model q:1b is missing: ollama pull q:1b")
        self.assertEqual(summary.status_message(500, '{"error": "oom"}', "q"),
                         "Summary failed: oom")

    def test_wanted(self):
        self.assertFalse(summary.wanted(" " * 1000))
        self.assertTrue(summary.wanted("x" * summary.MIN_CHARS))


class HelpersTest(unittest.TestCase):
    def test_editor_target(self):
        self.assertEqual(editor_target("src/main.c:42:7: error: boom"), "src/main.c:42")
        self.assertEqual(editor_target("src/main.c:42"), "src/main.c:42")
        self.assertEqual(editor_target("src/main.c: note"), "src/main.c")
        self.assertEqual(editor_target("README.md"), "README.md")
        self.assertEqual(editor_target("a.c:x"), "a.c")

    def test_is_page_url(self):
        self.assertTrue(is_page_url("https://a.b"))
        self.assertTrue(is_page_url("about://config"))
        self.assertTrue(is_page_url("ext+container:name=x&url=y"))
        self.assertTrue(is_page_url("moz-extension://abc/page.html"))
        self.assertFalse(is_page_url("not a url"))
        self.assertFalse(is_page_url("mailto:x"))
        self.assertFalse(is_page_url(None))


class SwayTest(unittest.TestCase):
    def test_pack(self):
        msg = wm.sway_pack(wm.SWAY_GET_TREE)
        self.assertEqual(msg[:6], b"i3-ipc")
        self.assertEqual(len(msg), wm.SWAY_HEADER.size)

    def test_focused_in_nested_and_floating_nodes(self):
        tree = {"nodes": [{"nodes": [{"focused": False, "app_id": "a"}],
                           "floating_nodes": [{"focused": True, "app_id": "kitty",
                                               "pid": 42, "name": "~/src"}]}]}
        self.assertEqual(wm.sway_focused(tree), KITTY)

    def test_focused_xwayland_uses_class(self):
        tree = {"nodes": [{"focused": True, "app_id": None, "pid": 1, "name": "x",
                           "window_properties": {"class": "Steam"}}]}
        self.assertEqual(wm.sway_focused(tree).app_id, "Steam")

    def test_no_focus(self):
        self.assertEqual(wm.sway_focused({"nodes": []}), Window())


class TranslateTest(unittest.TestCase):
    def test_request_url(self):
        url = translate.request_url("a&b c", "fr", ["t", "md"])
        self.assertIn("dt=t&dt=md", url)
        self.assertIn("q=a%26b+c", url)
        self.assertTrue(url.startswith("https://"))

    def test_parse_translation(self):
        data = json.loads('[[["Bonjour ","Hello ",null],["le monde","world",null]],'
                          'null,"en"]')
        self.assertEqual(translate.parse_translation(data), ("Bonjour le monde", "en"))

    def test_parse_translation_garbage(self):
        self.assertEqual(translate.parse_translation(None), ("", ""))
        self.assertEqual(translate.parse_translation([]), ("", ""))

    def test_target(self):
        to_fr = [[["principal", "main"]], None, "en"]
        self.assertIsNone(translate.target_for("main", to_fr))
        self.assertEqual(translate.target_for("maison", [[["maison", "maison"]], None, "fr"]),
                         "en")


# Trimmed gtx reply for "main" (dt=t,bd,md,ss,rm, hl=fr).
MAIN = [
    [["principal", "main", None, None, 10], [None, None, None, "mān"]],
    [["adjectif", ["principal", "essentiel"], [], "main", 3]],
    "en", None, None, None, 0.9, [], [["en"]], None, None,
    [["adjectif", [[["principal", "chief", "head"], "id5"]], "main", 3],
     ["nom", [[["sea", "ocean"], "id17", [["archaic", "literary"]]]], "main", 1]],
    [["adjectif", [["chief in size or importance.", "id5", "a main road"]], "main", 3],
     ["nom", [["the open ocean.", "id17", None, [["archaic", "literary"]]],
              ["short for mainsail.", "id20", None, [None, None, ["Nautical"]]]],
      "main", 1]],
]


class LookupTest(unittest.TestCase):
    def test_dictionary(self):
        entry = lookup.parse_dictionary("main", MAIN)
        self.assertEqual(entry.phonetic, "mān")
        self.assertEqual([g.pos for g in entry.senses], ["adjectif", "nom"])
        self.assertEqual(entry.senses[0].items[0],
                         lookup.Sense("chief in size or importance.", "a main road"))
        self.assertEqual(entry.senses[1].items[0].labels, ("archaic", "literary"))
        self.assertEqual(entry.senses[1].items[1].labels, ("Nautical",))
        self.assertEqual(entry.synonyms[0].items, (("principal", "chief", "head"),))
        self.assertFalse(entry.empty)

    def test_dictionary_garbage(self):
        for data in (None, [], [None] * 14, "x"):
            entry = lookup.parse_dictionary("w", data)
            self.assertTrue(entry.empty)
            self.assertEqual(entry.phonetic, "")

    def test_alternatives(self):
        self.assertEqual(lookup.parse_alternatives(MAIN),
                         (lookup.Group("adjectif", ("principal", "essentiel")),))

    def test_article(self):
        data = {"type": "disambiguation", "title": "Main", "description": "d",
                "extract": "Main may refer to:",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Main"}}}
        article = lookup.parse_article(data)
        self.assertTrue(article.disambiguation)
        self.assertEqual(article.url, "https://en.wikipedia.org/wiki/Main")
        self.assertIsNone(lookup.parse_article({"title": "x"}))
        self.assertIsNone(lookup.parse_article(None))

    def test_urls(self):
        self.assertEqual(lookup.wikipedia_url("New York", "fr"),
                         "https://fr.wikipedia.org/api/rest_v1/page/summary/"
                         "New_York?redirect=true")
        self.assertEqual(lookup.wiki_lang("zh-CN"), "en")
        self.assertIn("text=a+b", lookup.translate_page("a b", "en"))

    def test_is_word(self):
        self.assertTrue(lookup.is_word("gas main"))
        self.assertFalse(lookup.is_word("one two three four five"))
        self.assertFalse(lookup.is_word("x" * 61))
        self.assertFalse(lookup.is_word(""))


class PlacementTest(unittest.TestCase):
    SCREEN = (1000, 800)

    def test_above_centred(self):
        p = place((500, 500), (400, 300), self.SCREEN)
        self.assertTrue(p.arrow_down)
        self.assertEqual(p.card_x, 300)
        self.assertTrue(0 < 500 - (p.arrow_y + ARROW_H) <= 10)  # tip just above
        self.assertEqual(p.arrow_y, p.card_y + 300 - 1)

    def test_below_when_no_room_above(self):
        p = place((500, 100), (400, 300), self.SCREEN)
        self.assertFalse(p.arrow_down)
        self.assertGreater(p.card_y, 100)
        self.assertEqual(p.arrow_y, p.card_y - ARROW_H + 1)

    def test_clamped_to_screen_arrow_stays_at_pointer(self):
        p = place((5, 500), (400, 300), self.SCREEN)
        self.assertEqual(p.card_x, EDGE)
        self.assertGreaterEqual(p.arrow_x, p.card_x + 14)
        p = place((995, 500), (400, 300), self.SCREEN)
        self.assertEqual(p.card_x, 1000 - 400 - EDGE)


if __name__ == "__main__":
    unittest.main()
