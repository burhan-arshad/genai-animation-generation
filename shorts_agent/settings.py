"""Dashboard settings: read/write .env safely, field list for the Settings tab, niche creation and saving."""
from __future__ import annotations

import json
import os
import re

from . import niche
from .config import REPO, is_placeholder

ENV = REPO / ".env"
CHAINS = ["RESEARCH", "SCRIPT", "FACTCHECK", "JUDGE", "VOICE", "TOPICS", "STORYBOARD", "STORYBOARD_HARD", "PROPS", "PROPS_HARD", "VISION", "HOOK"]

# (key, label, kind, hint, group).  kind: text | number | secret | select:a,b,c | hidden
FIELDS = [
    ("NICHE", "Niche", "hidden", "", "hidden"),
    # every key the program uses (group "keys"): one place, a Test button each. A provider's URL is filled in by itself when its key is saved.
    ("GEMINI_API_KEY", "Gemini API key", "secret", "Free key: aistudio.google.com/apikey. The AI model (backup), the voice and the vision check", "keys"),
    ("GEMINI_API_KEY_2", "Gemini API key 2 (optional)", "secret", "A key from ANOTHER Google project (aistudio.google.com/apikey, 'Create API key in new project'): when the first is out of quota the next takes over, and the daily limits add up", "keys"),
    ("GEMINI_API_KEY_3", "Gemini API key 3 (optional)", "secret", "A third project: the same", "keys"),
    ("PROVIDER_GROQ_KEY", "Groq API key", "secret", "Free key: console.groq.com/keys. Writes, researches and checks (models written groq:...)", "keys"),
    ("PROVIDER_GROQ2_KEY", "Groq API key 2 (optional)", "secret", "A key from a second Groq account doubles the free limits (models written groq2:...)", "keys"),
    ("PROVIDER_OPENROUTER_KEY", "OpenRouter API key", "secret", "Free key: openrouter.ai/keys (models written openrouter:...)", "keys"),
    ("PROVIDER_CLOUDFLARE_KEY", "Cloudflare Workers AI API token", "secret", "dash.cloudflare.com > AI > Workers AI > Use REST API (models written cloudflare:...)", "keys"),
    ("CLOUDFLARE_ACCOUNT_ID", "Cloudflare account ID", "text", "The 32-character id on the same Cloudflare page. The Cloudflare models need it with the token", "keys"),
    ("TAVILY_API_KEY", "Tavily API key", "secret", "Free key: app.tavily.com. A second, independent source for the fact-check and the topic check", "keys"),
    ("GEMINI_MODEL", "AI model", "text", "Example: gemini-3.5-flash-lite", "ai"),
    ("GEMINI_TTS_MODELS", "Gemini voice models", "text", "Comma separated, tried in order. Empty = gemini-3.1-flash-tts-preview, gemini-2.5-flash-preview-tts", "ai"),
    ("PROJECTS_ROOT", "Folder where videos are saved", "text", "Empty = your home folder / faceless-shorts", "paths"),
    ("FILM_COLD_OPEN", "Cold open (seconds)", "number", "0-4. A flash of the story's key picture with a question before the host appears. 0 = off. Default 2", "adv"),
    ("FILM_LOOP", "Loop ending", "select:1,0", "1 = the last second repeats the opening picture so the video replays into itself (default)", "adv"),
    ("RELEVANCE_CHECK", "A reviewer checks the film shows the topic", "select:1,0", "1 = better films, a few minutes more", "adv"),
    ("PROPS_CRITIC", "A reviewer checks the 3D objects", "select:1,0", "1 = better objects, a few minutes more", "adv"),
    ("SOURCES_IN_DESCRIPTION", "Put source links in the description", "select:0,1", "0 = no links (recommended for now)", "youtube"),
    ("RENDER_SOFTWARE", "No graphics card (software rendering)", "select:1,0", "1 = no graphics card (default)", "paths"),
    ("SKILL_DIR", "Engine folder (faceless-shorts)", "text", "The folder that contains SKILL.md. Empty = next to this project", "paths"),
    ("SKILL_PY", "Engine Python (python.exe of its venv)", "text", "Empty = ~/.faceless-shorts/venv", "paths"),
    ("CATEGORY_ID", "YouTube category id", "text", "27 = Education, 17 = Sports. Empty = niche default", "youtube"),
    ("SYNTHETIC_DISCLOSURE", "Mark as AI/synthetic content", "select:false,true", "Read YouTube's policy before turning on", "youtube"),
    ("SMTP_USER", "Gmail address (for alerts)", "text", "Optional", "email"),
    ("SMTP_APP_PASSWORD", "Gmail app password", "secret", "Optional", "email"),
    ("ALERT_TO", "Send alerts to", "text", "Empty = same Gmail", "email"),
    ("DAILY_LIMITS", "Daily limits", "text", "model:number, comma separated", "adv"),
    ("RPM_LIMITS", "Per-minute limits", "text", "model:number, comma separated", "adv"),
    
] + [(f"GEMINI_MODEL_{c}", f"Models for {c.lower().replace('_', ' ')}", "text", "Comma separated, tried in order", "adv") for c in CHAINS]

# what the Test button of a key pings: an AI provider (a model of that provider from your model lists) or Tavily
TESTS = {"GEMINI_API_KEY": "gemini", "GEMINI_API_KEY_2": "gemini", "GEMINI_API_KEY_3": "gemini", "PROVIDER_GROQ_KEY": "groq", "PROVIDER_GROQ2_KEY": "groq2", "PROVIDER_OPENROUTER_KEY": "openrouter",
         "PROVIDER_CLOUDFLARE_KEY": "cloudflare", "TAVILY_API_KEY": "tavily"}
PROVIDER_URLS = {"GROQ": "https://api.groq.com/openai/v1", "GROQ2": "https://api.groq.com/openai/v1",
                 "OPENROUTER": "https://openrouter.ai/api/v1"}
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{}/ai/v1"
_CF_ID = re.compile(r"^[A-Za-z0-9]{8,64}$")

NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,30}$")
BASE_BLOCK = "genocide|massacre|terror|suicide|\\brape|torture|murder|\\bsex\\b"
WRITING = ("- Clear, curious documentary narration; full flowing sentences with connecting words.\n"
           "- 95-110 words. Each entry in `lines` is one CUT (2-4 s): split sentences into 1-3 lines at natural pauses.\n"
           "- Structure: the surprising fact first (hook), what and where and when, how it unfolded, the turning point, "
           "why it matters, a punchy last line that echoes the hook.\n"
           "- Explain special terms in a few words. No invented quotes or dialogue. Nothing graphic.\n"
           "- Write years and numbers as spoken words in `text`; `caps` may use digits.")


def _value(key: str) -> str:
    if key == "CLOUDFLARE_ACCOUNT_ID":                # not a .env key: it is the account part of PROVIDER_CLOUDFLARE_URL
        m = re.search(r"/accounts/([^/]+)/ai", os.environ.get("PROVIDER_CLOUDFLARE_URL", ""))
        return m.group(1) if m and m.group(1).lower() not in ("account", "your_account") and not is_placeholder(m.group(1)) else ""
    v = os.environ.get(key, "")
    return "" if is_placeholder(v) else v           # the text of .env.example is "not set", not a value


def read() -> dict:
    out = []
    for key, label, kind, hint, group in FIELDS:
        v = _value(key)
        out.append({"key": key, "label": label, "kind": kind, "hint": hint, "group": group,
                    "value": "" if kind == "secret" else v, "set": bool(v), "test": TESTS.get(key, "")})
    return {"fields": out, "niche": os.getenv("NICHE") or "history"}


def _check(key: str, kind: str, v: str) -> str | None:
    if "\n" in v or "\r" in v:
        return "line breaks are not allowed"
    if kind == "number":
        if not v.isdigit():
            return "must be a number"
        if key == "FILM_COLD_OPEN" and not 0 <= int(v) <= 4:
            return "must be 0-4"
    if kind.startswith("select:") and v not in kind[7:].split(","):
        return "invalid choice"
    if key == "NICHE" and v not in niche.available():
        return "unknown niche"
    if key == "CLOUDFLARE_ACCOUNT_ID" and not _CF_ID.match(v):
        return "letters and digits only (copy the account id from the Cloudflare page)"
    return None


def _fmt(v: str) -> str:
    return "'" + v.replace("'", "\\'") + "'" if re.search(r"""[\s#'"]""", v) else v


def write_env(changes: dict) -> None:
    """Replace/append KEY=value lines, delete the line when the value is empty, keep comments and other keys."""
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    done, out = set(), []
    for line in lines:
        m = re.match(r"\s*([A-Z0-9_]+)\s*=", line)
        k = m.group(1) if m else None
        if k in changes:
            if k in done or not changes[k]:
                continue
            out.append(f"{k}={_fmt(changes[k])}")
            done.add(k)
        else:
            out.append(line)
    for k, v in changes.items():
        if v and k not in done:
            out.append(f"{k}={_fmt(v)}")
    ENV.write_text("\n".join(out) + "\n", encoding="utf-8")


def update(values: dict) -> list[str]:
    kinds = {k: kind for k, _, kind, _, _ in FIELDS}
    clean, errs = {}, []
    for k, v in values.items():
        if k not in kinds:
            continue
        v = (v or "").strip().strip('"')
        if kinds[k] == "secret" and not v:
            continue                                  # empty secret = keep the saved one
        if v:
            e = _check(k, kinds[k], v)
            if e:
                errs.append(f"{k}: {e}")
                continue
        clean[k] = v
    if errs:
        return errs
    if "CLOUDFLARE_ACCOUNT_ID" in clean:
        acc = clean.pop("CLOUDFLARE_ACCOUNT_ID")
        if acc:
            clean["PROVIDER_CLOUDFLARE_URL"] = CLOUDFLARE_URL.format(acc)
    for P, url in PROVIDER_URLS.items():              # a key without its URL is useless: add the standard URL when it is missing
        if clean.get(f"PROVIDER_{P}_KEY") and is_placeholder(os.environ.get(f"PROVIDER_{P}_URL")):
            clean.setdefault(f"PROVIDER_{P}_URL", url)
    write_env(clean)
    for k, v in clean.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    from . import llm
    llm._client = None                                # a new Gemini key must be picked up
    niche.load.cache_clear()
    return []


# ───────────── niches ─────────────
def build_niche(name: str, label: str, theme: str, topics: str, objects: str, avoid: str) -> dict:
    req: list[str] = []
    for o in re.split(r"[,\n]", objects or ""):
        words = re.findall(r"[A-Za-z0-9]+", o)
        if words:
            ident = words[0].lower() + "".join(w.capitalize() for w in words[1:])
            if re.fullmatch(r"[a-z][A-Za-z0-9]*", ident) and ident != "backdrop" and ident not in req:
                req.append(ident)
    extra = "|".join(re.escape(w.strip()) for w in re.split(r"[,\n]", avoid or "") if w.strip())
    tag = re.sub(r"[^a-z0-9]", "", name)
    return {
        "label": label, "engine": "paper-atlas",
        "props": {"mode": "generate", "theme": theme, "required": req[:8],
                  "style_note": "Muted paper tones with one accent colour. No real logos, brands, flags or likenesses of real people."},
        "writing": {"music_options": ["bed"], "min_words": 85, "max_words": 115, "rules": WRITING},
        "research": {"plan_hint": "Prefer the Wikipedia page about the specific event, person, place or object over generic pages."},
        "topics": {
            "system": ("You propose topics for 40-second educational Shorts about: " + topics + "\n"
                       "Each topic is ONE specific, well-documented subject with its own Wikipedia article, told as a surprising true story. Rules:\n"
                       "- `year` is the year of the event or discovery (use 0 if it does not apply); `region` is the country or place.\n"
                       "- Nothing graphic, political, religious or contested.\n- `topic` is a plain noun phrase.\n"
                       "- Be varied. Never repeat a used topic."),
            "regions": [], "year_min": None, "year_max": None, "min_evidence": 4,
            "block_regex": BASE_BLOCK + ("|" + extra if extra else ""),
            "formats": ["a surprising fact with a simple explanation", "a famous moment or discovery",
                        "a record or milestone", "the origin of something familiar"]},
        "storyboard": {"rules": "\n- Show the story with the NP props generated for this niche.", "era": {"props": {}}},
        "upload": {"category_id": "27", "hashtags": f"#shorts #{tag}", "tags": [name],
                   "footer": "Narrated and animated with AI tools. The script is written from the sources above."},
    }


def save_niche(name: str, data) -> list[str]:
    if not NAME_RE.match(name):
        return ["Name: use 2-31 lowercase letters, numbers, - or _ (start with a letter)."]
    if not isinstance(data, dict):
        return ["The niche must be a JSON object."]
    errs = niche.validate(name, data)
    try:
        re.compile(((data.get("topics") or {}).get("block_regex")) or "x")
    except re.error as e:
        errs.append(f"topics.block_regex is not a valid pattern: {e}")
    if errs:
        return errs
    (niche.DIR / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    niche.load.cache_clear()
    return []


def test_key(target: str) -> tuple[bool, str]:
    """The Test button of a key: one tiny request with the SAVED key. target = gemini | groq | groq2 | openrouter | cloudflare | tavily."""
    target = (target or "").strip().lower()
    if target == "tavily":
        key = os.environ.get("TAVILY_API_KEY", "")
        if is_placeholder(key):
            return False, "not set"
        import httpx
        try:
            r = httpx.post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {key}"}, json={"query": "test", "max_results": 1}, timeout=20)
        except Exception as e:
            return False, f"{type(e).__name__}: {str(e)[:120]}"
        return r.status_code == 200, "works" if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:120]}"
    from . import llm
    if target == "gemini":
        llm.reset_clients()                                     # a new key must be picked up
    specs: list[str] = []
    for t in llm.ALL_TASKS:
        try:
            specs += [x for x in llm._models_for(t) if x not in specs]
        except RuntimeError:
            pass
    spec = next((x for x in specs if llm._split(x)[0] == target), None)
    if not spec:
        return False, f"no {target} model is in your model lists (Advanced > Models for ...): add one, for example {target}:model-name"
    ok, msg = llm.ping(spec)
    return ok, f"{spec}: {msg}"
