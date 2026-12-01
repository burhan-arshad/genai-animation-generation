"""The channel language: English (default), Urdu or Hindi. One setting, brand.json -> voice.language, chosen in the dashboard (Brand tab).

A channel speaks ONE language. The research, the script and the fact-check always run in English (the sources are English);
when the channel is Urdu or Hindi the verified script is translated just before the voice (see translate.py).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import brand

LANGS = {
    "en": {"label": "English", "native": "English", "tts": "", "whisper": "en", "script": "", "audience": ""},
    "ur": {"label": "Urdu", "native": "اردو", "tts": "Urdu, with a natural Pakistani accent", "whisper": "ur",
           "script": "Urdu, written in the Urdu (Arabic) script", "audience": "Pakistani"},
    "hi": {"label": "Hindi", "native": "हिन्दी", "tts": "Hindi, with a natural Indian accent", "whisper": "hi",
           "script": "Hindi, written in the Devanagari script", "audience": "Indian"},
}

SAMPLES = {
    "ur": "اٹھارہ سو انہتر میں ایک کنویں کی کھدائی کے دوران مزدوروں کو پتھر کا ایک دیو ملا. لیکن وہ کوئی قدیم دیو نہیں تھا. وہ ایک مذاق تھا، اور یہ سب ایک بحث سے شروع ہوا.",
    "hi": "अठारह सौ उनहत्तर में कुआँ खोदते हुए मज़दूरों को पत्थर का एक विशाल आदमी मिला. लेकिन वह कोई प्राचीन दैत्य नहीं था. वह एक मज़ाक था, और यह सब एक बहस से शुरू हुआ.",
}


def code() -> str:
    c = str(brand.load().get("voice", {}).get("language") or "en").strip().lower()
    return c if c in LANGS else "en"


def info(c: str | None = None) -> dict:
    return LANGS[c or code()]


def script_code(project) -> str:
    """The language the project's script.json is written in (English until it is translated)."""
    try:
        c = json.loads((Path(project) / "script.json").read_text(encoding="utf-8")).get("language") or "en"
    except (OSError, ValueError, AttributeError):
        return "en"
    return c if c in LANGS else "en"


def tts_name(c: str | None = None) -> str:
    """What the voice must speak ('' for English)."""
    return info(c)["tts"]
