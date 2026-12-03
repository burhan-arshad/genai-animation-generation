"""Script text -> text that is safe to SPEAK.

A text-to-speech voice reads some symbols out loud (a hyphen, a dash, an asterisk, a slash, brackets, an ampersand ...) or stumbles on them.
Only the text sent to the voice is cleaned. script.json keeps its own text, so the captions do not change.

    speakable("a ten-foot giant - and then, wait... what?")  ->  "a ten foot giant, and then, wait. what?"
"""
from __future__ import annotations

import re
import unicodedata

_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")
_DASH_PAUSE = re.compile(r"\s*[\u2012\u2013\u2014\u2015\u2212]+\s*|\s+-+\s+|\s*-{2,}\s*")     # long dashes, a spaced hyphen, a double hyphen: a pause
_INNER_HYPHEN = re.compile(r"(?<=\w)[-\u2010\u2011](?=\w)")                                   # twenty-five, ten-foot: two words
_LONE_HYPHEN = re.compile(r"(?<!\w)-+|-+(?!\w)")                                                # a hyphen that joins nothing
_ELLIPSIS = re.compile(r"\.{2,}|\u2026")
_SPACE_SYMBOLS = re.compile(r"[*_#~^|\\/<>=+@\[\]{}`]")                                        # silent, but they split words
_QUOTES = re.compile("[\"\u201c\u201d\u00ab\u00bb]")


def speakable(text: str) -> str:
    t = (text or "").replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'")
    t = _URL.sub(" ", t)
    t = _EMOJI.sub("", t)
    t = _DASH_PAUSE.sub(", ", t)
    t = _INNER_HYPHEN.sub(" ", t)
    t = _LONE_HYPHEN.sub(" ", t)
    t = _ELLIPSIS.sub(". ", t)
    t = t.replace("&", " and ").replace("%", " percent ")
    t = _QUOTES.sub("", t)
    t = t.replace("(", ", ").replace(")", ", ").replace(";", ", ").replace(":", ", ")
    t = _SPACE_SYMBOLS.sub(" ", t)
    t = "".join(ch if (ch.isalnum() or ch in " .,!?'\u200c\u200d" or unicodedata.category(ch).startswith("M")) else " " for ch in t)     # whatever else is left is silent
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([,.!?])", r"\1", t)
    t = re.sub(r",(\s*,)+", ",", t)
    t = re.sub(r",\s*([.!?])", r"\1", t)
    t = re.sub(r"([.!?])(\s*[.,])+", r"\1", t)
    t = re.sub(r"^[\s,.]+", "", t)
    return t.strip()
