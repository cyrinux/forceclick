"""Summary of a long selection by a small local model, through Ollama's
streaming /api/generate. The request and reply parsing are pure (unit
tested); stream() runs on the GTK main loop like translate.fetch_json."""

import json
import os
import re

DEFAULT_URL = "http://127.0.0.1:11434"
# Small, multilingual (French and English) and no thinking phase.
DEFAULT_MODEL = "qwen2.5:1.5b"
# Below this, the selection is read faster than it is summarized.
MIN_CHARS = 600
MAX_CHARS = 16000
# ~4 chars a token: MAX_CHARS plus the prompt and the summary.
NUM_CTX = 8192
# Per I/O operation: a cold model takes a while to load on CPU.
TIMEOUT_S = 120
# Free the model's memory soon after the last press.
KEEP_ALIVE = "5m"
SYSTEM = ("You summarize text. Reply with 3 to 5 short bullet points starting "
          "with \"• \", in the language of the text, and nothing else.")
THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)

_session = None


def wanted(text):
    return len(text.strip()) >= MIN_CHARS


def config(env=None):
    """(base URL, model) from FORCECLICK_OLLAMA_URL / FORCECLICK_SUMMARY_MODEL."""
    env = os.environ if env is None else env
    url = env.get("FORCECLICK_OLLAMA_URL") or DEFAULT_URL
    return url.rstrip("/"), env.get("FORCECLICK_SUMMARY_MODEL") or DEFAULT_MODEL


def request_body(text, model):
    return json.dumps({
        "model": model,
        "system": SYSTEM,
        "prompt": text.strip()[:MAX_CHARS],
        "stream": True,
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": 0.2, "num_ctx": NUM_CTX},
    }).encode()


def parse_line(line):
    """One streamed JSON line -> (text piece, done, error)."""
    try:
        data = json.loads(line)
    except ValueError:
        return "", False, None
    if not isinstance(data, dict):
        return "", False, None
    if data.get("error"):
        return "", True, str(data["error"])
    return data.get("response") or "", bool(data.get("done")), None


def clean(text):
    """Drop a <think> block (models with a thinking phase), even unfinished,
    and put each bullet on its own line (small models run them together)."""
    head, *bullets = THINK_RE.sub("", text).split("•")
    lines = [head.strip()] + [f"• {b.strip()}" for b in bullets if b.strip()]
    return "\n".join(line for line in lines if line)


def error_message(status, body, model):
    """A failed request (status 0: no connection) -> what to tell the user."""
    _piece, _done, error = parse_line(body or "")
    if status == 404 and "not found" in (error or ""):
        return f"Model {model} is missing: ollama pull {model}"
    if status == 0:
        return "Ollama is not running"
    return f"Summary failed: {error or f'HTTP {status}'}"


def stream(text, on_text, done):
    """POST to Ollama; on_text(summary so far) as pieces arrive, then
    done(error) with error None on success."""
    import gi
    gi.require_version("Soup", "3.0")
    from gi.repository import Gio, GLib, Soup

    global _session
    if _session is None:
        _session = Soup.Session(timeout=TIMEOUT_S, idle_timeout=TIMEOUT_S)
    base, model = config()
    msg = Soup.Message.new("POST", f"{base}/api/generate")
    if msg is None:
        done(f"Bad FORCECLICK_OLLAMA_URL: {base}")
        return
    msg.set_request_body_from_bytes("application/json",
                                    GLib.Bytes.new(request_body(text, model)))
    parts = []

    def failed(body):
        done(error_message(msg.get_status(), body, model))

    def read_line(stream_in, result):
        try:
            line, _len = stream_in.read_line_finish_utf8(result)
        except GLib.Error as err:
            done(f"Summary failed: {err.message}")
            return
        if line is None:
            done(None if parts else "Empty summary")
            return
        piece, finished, error = parse_line(line)
        if error:
            done(f"Summary failed: {error}")
            return
        if piece:
            parts.append(piece)
            on_text(clean("".join(parts)))
        if finished:
            done(None)
            return
        stream_in.read_line_async(GLib.PRIORITY_DEFAULT, None, read_line)

    def sent(session, result):
        try:
            body_in = session.send_finish(result)
        except GLib.Error:
            failed("")
            return
        lines = Gio.DataInputStream.new(body_in)
        if msg.get_status() != 200:
            def got_error(stream_in, res):
                try:
                    failed(stream_in.read_line_finish_utf8(res)[0] or "")
                except GLib.Error:
                    failed("")
            lines.read_line_async(GLib.PRIORITY_DEFAULT, None, got_error)
            return
        lines.read_line_async(GLib.PRIORITY_DEFAULT, None, read_line)

    _session.send_async(msg, GLib.PRIORITY_DEFAULT, None, sent)
