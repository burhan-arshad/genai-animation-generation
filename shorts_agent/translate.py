"""Urdu / Hindi channel: the verified English script becomes the spoken script, just before the voice.

Why after the fact-check: the research, the script writer, the fact-check and the line checks all work on English sources and
English text. Translating the finished, verified script keeps every one of those gates exactly as it is.

script.json keeps the English: lines[i].text_en, hook.text_en, hook.end_question_en and the English `title`.
`text` (what is spoken, timed, captioned and storyboarded) becomes the translation, and `language` / `title_local` are added.
restore_english() puts the English back (a job sent back to the fact-check must see English).
script.json is saved as plain ASCII (JSON \\u escapes), so every reader works whatever its default text encoding is (Windows: cp1252).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel

from . import lang, styles
from .llm import generate_structured

TRIES = 3
CHUNK = 30                                      # a seven minute episode has 100+ lines: they are translated 30 at a time, each chunk with the lines before it as context


class Titles(BaseModel):
    items: list[str]


class Translated(BaseModel):
    lines: list[str]
    title: str
    hook_text: str
    end_question: str


NATIVE_PUNCT = {"\u06d4": ".", "\u061f": "?", "\u060c": ",", "\u061b": ",", "\u0964": ".", "\u0965": "."}


def clean(t: str) -> str:
    """Native punctuation -> . , ? ! (the timing, caption and sentence code of the engine knows only those)."""
    for a, b in NATIVE_PUNCT.items():
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def system(code: str) -> str:
    i = lang.info(code)
    return (f"You translate the narration of a 45-second YouTube Short from English into {i['script']}, for a {i['audience']} audience. "
            "A voice actor will speak it aloud: write natural spoken language, not formal or literary language, in short punchy sentences.\n"
            "RULES:\n"
            "- Return exactly one translated line for every English line, in the same order. Never merge, split, add or drop a line.\n"
            "- Keep every fact, name and number exactly as the English has it. Add nothing and leave nothing out.\n"
            "- Write numbers and years as words in that language. Never use digits.\n"
            "- Keep the tension of the first lines and the question or punchline of the last line.\n"
            "- Use only the native script. A name with no common spelling is written in the native script, by sound. No English words, no Latin letters.\n"
            "- Punctuation: ONLY the ASCII marks . , ? ! (a full stop is '.', never the native full stop). No dashes, hyphens, quotation marks or brackets.\n"
            "- `title`: the video title in that language, 8 words at most. `hook_text`: the on-screen claim, 3-6 words. "
            "`end_question`: the on-screen question to the viewer, 26 characters at most.")


def problems(src: list[str], out: Translated) -> list[str]:
    p: list[str] = []
    if len(out.lines) != len(src):
        return [f"You returned {len(out.lines)} lines; there are {len(src)} English lines. Return exactly {len(src)}, one for each."]
    for i, t in enumerate(out.lines):
        if not clean(t):
            p.append(f"Line {i} is empty.")
        if re.search(r"\d", t):
            p.append(f"Line {i}: write the number as words, no digits.")
        if re.search(r"[A-Za-z]", t):
            p.append(f"Line {i}: no Latin letters; write every word in the native script.")
    a, b = sum(len(s.split()) for s in src), sum(len(clean(t).split()) for t in out.lines)
    if not 0.5 <= b / max(a, 1) <= 2.5:
        p.append(f"The translation has {b} words for {a} English words: it must say the same things.")
    return p


def translate_lines(src: list[str], title: str, hook_text: str, end_question: str, code: str, before: list[str] | None = None) -> Translated:
    listing = "\n".join(f"{i}: {t}" for i, t in enumerate(src))
    ctx = ("PREVIOUS LINES, already translated (for the story so far; do NOT translate them again):\n" + "\n".join(before[-4:]) + "\n\n") if before else ""
    base = f"TITLE: {title}\nON-SCREEN CLAIM: {hook_text}\nON-SCREEN QUESTION: {end_question}\n\n{ctx}ENGLISH LINES:\n{listing}\n\nTranslate."
    feedback, out = "", None
    for attempt in range(TRIES):
        out = generate_structured(base + feedback, Translated, system=system(code), temperature=0.3, task="script")
        bad = problems(src, out)
        if not bad:
            return out
        print(f"[translate] try {attempt + 1}/{TRIES}: {len(bad)} problem(s): {bad[0]}")
        feedback = "\n\nPROBLEMS WITH YOUR LAST ANSWER (fix them all):\n" + "\n".join("- " + b for b in bad[:12])
    if out is None or len(out.lines) != len(src):
        raise RuntimeError(f"the translation to {lang.info(code)['label']} does not have one line for every English line")
    print(f"[translate] used the last answer with {len(bad)} small problem(s) left (digits or Latin letters): listen to this video")
    return out


def translate_many(src: list[str], title: str, hook_text: str, end_question: str, code: str) -> Translated:
    """translate_lines for any length: a long episode is cut in chunks (the last chunk is never shorter than 8 lines)."""
    if len(src) <= CHUNK + 8:
        return translate_lines(src, title, hook_text, end_question, code)
    cuts = list(range(0, len(src), CHUNK))
    if len(src) - cuts[-1] < 8:
        cuts.pop()
    parts = [src[a:b] for a, b in zip(cuts, cuts[1:] + [len(src)])]
    first = translate_lines(parts[0], title, hook_text, end_question, code)
    lines = [clean(t) for t in first.lines]
    for part in parts[1:]:
        lines += [clean(t) for t in translate_lines(part, title, hook_text, end_question, code, before=lines).lines]
    return Translated(lines=lines, title=first.title, hook_text=first.hook_text, end_question=first.end_question)


def translate_titles(titles: list[str], code: str) -> list[str]:
    """The names of the chapters of an episode (a few words each)."""
    if not titles:
        return []
    listing = "\n".join(f"{i}: {t}" for i, t in enumerate(titles))
    sysmsg = f"Translate these chapter names of a documentary into {lang.info(code)['script']}. Return exactly {len(titles)} items in the same order, 2-4 words each, native script only, no digits, no punctuation marks."
    for _ in range(2):
        out = generate_structured(listing, Titles, system=sysmsg, temperature=0.2, task="script")
        if len(out.items) == len(titles) and all(clean(t) for t in out.items):
            return [clean(t)[:40] for t in out.items]
    return list(titles)


def _cut(t: str, n: int) -> str:
    t = clean(t)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0]


def translate_project(project: Path, code: str | None = None) -> bool:
    """Translate project/script.json for the channel language. False = nothing to do (English, or already translated).
    An English channel puts the English back into a script that an earlier try had translated."""
    code = code or lang.code()
    if code == "en":
        return restore_english(project)
    f = project / "script.json"
    S = json.loads(f.read_text(encoding="utf-8"))
    if S.get("language") == code and all("text_en" in l for l in S["lines"]):
        return False
    if S.get("language"):
        restore_english(project)
        S = json.loads(f.read_text(encoding="utf-8"))
    if styles.active().caps_mode != "auto":
        raise RuntimeError(f"{lang.info(code)['label']} videos need a niche whose captions the engine makes (caps_mode auto)")
    hook = S.get("hook") or {}
    src = [l["text"] for l in S["lines"]]
    out = translate_many(src, S["title"], str(hook.get("text") or ""), str(hook.get("end_question") or ""), code)
    for l, t in zip(S["lines"], out.lines):
        l["text_en"], l["text"] = l["text"], clean(t)
    S["language"], S["title_local"] = code, _cut(out.title, 95)
    if S.get("chapters"):                                                           # an episode: the chapter names are shown on screen and listed in the description
        new = translate_titles([c["title"] for c in S["chapters"]], code)
        for c, t in zip(S["chapters"], new):
            c["title_en"], c["title"] = c.get("title_en", c["title"]), t
    if hook:
        hook["text_en"], hook["end_question_en"] = hook.get("text", ""), hook.get("end_question", "")
        hook["text"], hook["end_question"] = _cut(out.hook_text, 30), _cut(out.end_question, 26)
        S["hook"] = hook
    f.write_text(json.dumps(S, indent=2), encoding="utf-8")
    print(f"[translate] {len(src)} lines -> {lang.info(code)['label']}")
    return True


def restore_english(project: Path) -> bool:
    """Undo translate_project (no-op for an English script)."""
    f = project / "script.json"
    if not f.exists():
        return False
    S = json.loads(f.read_text(encoding="utf-8"))
    if not S.get("language"):
        return False
    for l in S["lines"]:
        if "text_en" in l:
            l["text"] = l.pop("text_en")
    hook = S.get("hook")
    if hook:
        hook["text"], hook["end_question"] = hook.pop("text_en", hook.get("text", "")), hook.pop("end_question_en", hook.get("end_question", ""))
    for c in S.get("chapters") or []:
        if "title_en" in c:
            c["title"] = c.pop("title_en")
    S.pop("language", None)
    S.pop("title_local", None)
    f.write_text(json.dumps(S, indent=2), encoding="utf-8")
    return True
