"""Look Up card data (dictionary, thesaurus, translation, Wikipedia), parsed
from Google's gtx reply and Wikipedia's REST summary. Pure: no I/O."""

import re
from dataclasses import dataclass
from urllib.parse import quote, urlencode

# Dictionary and Wikipedia only make sense for a word or a short phrase.
MAX_WORDS = 4
MAX_WORD_CHARS = 60
MAX_SYNONYMS = 12
MAX_SYNONYM_SETS = 4
MAX_ALTERNATIVES = 6
WIKI_LANG_RE = re.compile(r"^[a-z]{2,3}$")
LANGUAGES = {"en": "English", "fr": "French", "de": "German", "es": "Spanish",
             "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "ja": "Japanese",
             "zh-CN": "Chinese", "ru": "Russian"}


@dataclass(frozen=True)
class Sense:
    text: str
    example: str = ""
    labels: tuple = ()


@dataclass(frozen=True)
class Group:
    """One part of speech: its senses, or its synonym sets."""
    pos: str
    items: tuple


@dataclass(frozen=True)
class Dictionary:
    word: str = ""
    phonetic: str = ""
    senses: tuple = ()      # Groups of Sense
    synonyms: tuple = ()    # Groups of tuples of words

    @property
    def empty(self):
        return not self.senses and not self.synonyms


@dataclass(frozen=True)
class Translation:
    text: str = ""
    source: str = ""
    target: str = ""
    alternatives: tuple = ()  # Groups of words


@dataclass(frozen=True)
class Article:
    title: str
    description: str
    extract: str
    url: str
    disambiguation: bool = False


def is_word(text):
    return bool(text) and len(text) <= MAX_WORD_CHARS and len(text.split()) <= MAX_WORDS


def language_name(code):
    return LANGUAGES.get(code, code.upper() if code else "?")


def _at(data, index):
    return data[index] if isinstance(data, list) and len(data) > index else None


def _strings(nested):
    """Flatten gtx label lists ([["archaic", "literary"], [None, ["Nautical"]]])."""
    if isinstance(nested, str):
        return [nested]
    if isinstance(nested, list):
        return [s for item in nested for s in _strings(item)]
    return []


def parse_phonetic(data):
    """dt=rm: the last segment of block 0 carries the source reading."""
    for seg in reversed(_at(data, 0) or []):
        reading = _at(seg, 3)
        if isinstance(reading, str) and reading:
            return reading
    return ""


def parse_senses(data):
    groups = []
    for block in _at(data, 12) or []:
        senses = tuple(Sense(text=g[0], example=_at(g, 2) or "",
                             labels=tuple(_strings(_at(g, 3))))
                       for g in _at(block, 1) or [] if _at(g, 0))
        if senses:
            groups.append(Group(pos=_at(block, 0) or "", items=senses))
    return tuple(groups)


def parse_synonyms(data):
    groups = []
    for block in _at(data, 11) or []:
        sets = tuple(tuple(words[:MAX_SYNONYMS])
                     for words in (_at(s, 0) for s in _at(block, 1) or [])
                     if isinstance(words, list) and words)
        if sets:
            groups.append(Group(pos=_at(block, 0) or "", items=sets[:MAX_SYNONYM_SETS]))
    return tuple(groups)


def parse_dictionary(word, data):
    return Dictionary(word=word, phonetic=parse_phonetic(data),
                      senses=parse_senses(data), synonyms=parse_synonyms(data))


def parse_alternatives(data):
    """dt=bd: other translations by part of speech."""
    groups = []
    for block in _at(data, 1) or []:
        words = _at(block, 1)
        if isinstance(words, list) and words:
            groups.append(Group(pos=_at(block, 0) or "",
                                items=tuple(words[:MAX_ALTERNATIVES])))
    return tuple(groups)


def wiki_lang(source):
    return source if source and WIKI_LANG_RE.match(source) else "en"


def wikipedia_url(title, lang):
    return (f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/"
            f"{quote(title.replace(' ', '_'), safe='')}?redirect=true")


def parse_article(data):
    if not isinstance(data, dict) or not data.get("extract"):
        return None
    page = ((data.get("content_urls") or {}).get("desktop") or {}).get("page", "")
    return Article(title=data.get("title", ""), description=data.get("description", ""),
                   extract=data["extract"], url=page,
                   disambiguation=data.get("type") == "disambiguation")


def wiktionary_page(word, lang):
    return f"https://{wiki_lang(lang)}.wiktionary.org/wiki/{quote(word, safe='')}"


def translate_page(text, target):
    query = urlencode({"sl": "auto", "tl": target, "text": text, "op": "translate"})
    return f"https://translate.google.com/?{query}"
