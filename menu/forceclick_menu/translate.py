"""Google Translate's gtx endpoint (the one translate-shell uses) and the
Wikipedia summary API, fetched asynchronously on the GTK main loop. libsoup
speaks HTTP/2, which matters: Google answers 429 to HTTP/1.1 over TLS from
scripts (curl --http1.1 too)."""

import json
from urllib.parse import urlencode

ENDPOINT = "https://translate.googleapis.com/translate_a/single"
# Interface language, kept French whatever the target: with hl=en, short
# French words ("chien", "maison") are detected as English and get no
# definitions; with hl=fr both languages are detected and defined.
HL = "fr"
TIMEOUT_S = 8
# Wikimedia rejects requests without a descriptive User-Agent.
USER_AGENT = "forceclick-menu/0.6 (desktop look-up popup)"
# t: translation, bd: other translations, md: definitions, ss: synonyms,
# rm: phonetic reading, ex: examples (without it md drops them).
WORD_KINDS = ("t", "bd", "md", "ss", "rm", "ex")
TEXT_KINDS = ("t",)

_session = None


def request_url(text, target, kinds):
    params = [("client", "gtx"), ("ie", "UTF-8"), ("oe", "UTF-8"),
              *(("dt", k) for k in kinds),
              ("sl", "auto"), ("tl", target), ("hl", HL), ("q", text)]
    return f"{ENDPOINT}?{urlencode(params)}"


def _at(data, index):
    return data[index] if isinstance(data, list) and len(data) > index else None


def parse_translation(data):
    """(translated text, detected source language)."""
    parts = [seg[0] for seg in _at(data, 0) or [] if seg and isinstance(seg[0], str)]
    return "".join(parts), _at(data, 2) or ""


def target_for(text, data):
    """French text goes to English, anything else to French: None when the
    first (to French) reply already is the translation."""
    out, source = parse_translation(data)
    return "en" if source == "fr" or out.strip() == text.strip() else None


def fetch_json(url, done):
    """GET url, then done(data, error) on the main loop: data is the decoded
    JSON (None on failure), error a short message (None on success).
    Returns a cancel() function that drops the request (no callback)."""
    import gi
    gi.require_version("Soup", "3.0")
    from gi.repository import GLib, Soup

    global _session
    if _session is None:
        _session = Soup.Session(timeout=TIMEOUT_S, idle_timeout=TIMEOUT_S,
                                user_agent=USER_AGENT)
    msg = Soup.Message.new("GET", url)
    cancelled = False

    def cancel():
        nonlocal cancelled
        cancelled = True
        _session.cancel(msg)

    def finished(session, result):
        if cancelled:
            return
        try:
            body = session.send_and_read_finish(result)
        except GLib.Error as err:
            if not cancelled:
                done(None, err.message)
            return
        if cancelled:
            return
        if msg.get_status() != 200:
            done(None, f"HTTP {msg.get_status()}")
            return
        try:
            done(json.loads(body.get_data()), None)
        except ValueError:
            done(None, "unexpected reply")

    _session.send_and_read_async(msg, GLib.PRIORITY_DEFAULT, None, finished)
    return cancel
