"""LlamaParse as an OCR engine (Week 3, Days 1-2).

LlamaParse reads the label straight from the image (or a multi-page PDF) and returns markdown text.
That text then goes through the same extraction as before (regex + AI), so this module only has to
answer one question: "what text is on this label?". Tesseract stays as the fallback.

Settings (environment variables)
    LLAMA_CLOUD_API_KEY       your LlamaCloud key (free plan: 10,000 credits a month)
    LLAMAPARSE_TIER           fast | cost_effective (default) | agentic | agentic_plus
    LLAMAPARSE_TIMEOUT_SECONDS  how long to wait for one parse (default 120)

Credits per page (LlamaParse pricing): fast 1, cost_effective 3, agentic 10, agentic_plus 25.

parse() never raises: it returns {"ok": False, "error": "..."} so the caller can use Tesseract instead.
"""
import logging
import os
import re
import threading
import time

import saved_cache

logger = logging.getLogger("medlabel.llamaparse")

try:                                                    # optional dependency
    from llama_cloud import LlamaCloud
    SDK_OK = True
except Exception:                                       # noqa: BLE001
    LlamaCloud = None
    SDK_OK = False

TIERS = ("fast", "cost_effective", "agentic", "agentic_plus")
CREDITS_PER_PAGE = {"fast": 1, "cost_effective": 3, "agentic": 10, "agentic_plus": 25}
DEFAULT_TIER = "agentic"
AGENTIC_TIERS = ("agentic", "agentic_plus")             # only these accept a custom prompt

# Ask the agentic parser to name every standard symbol in words, so the markdown contains them.
SYMBOL_PROMPT = (
    "This is a photo or scan of a medical device label. Read all printed text exactly as written. "
    "When you see a standard medical device symbol (ISO 15223-1), write it on its own line as "
    "[SYMBOL: name], using these names where they fit: manufacturer, date of manufacture, use-by date, "
    "batch code, catalogue number, sterile, do not resterilize, do not use if package is damaged, "
    "do not re-use, consult instructions for use, caution, keep dry, keep away from sunlight, "
    "temperature limit, humidity limitation, atmospheric pressure limitation, CE mark, UKCA mark, "
    "medical device, unique device identifier. For a temperature, humidity or pressure symbol also "
    "write the printed limits next to it. Only describe symbols that are actually visible; do not guess."
)

_CACHE = {}                                             # (sha256, tier) -> result; saves credits on repeats
_CACHE_MAX = 64


def api_key() -> str:
    return os.getenv("LLAMA_CLOUD_API_KEY", "").strip()


def configured_tier() -> str:
    tier = os.getenv("LLAMAPARSE_TIER", DEFAULT_TIER).strip().lower()
    return tier if tier in TIERS else DEFAULT_TIER


def is_available() -> bool:
    return bool(SDK_OK and api_key())


def clear_cache():
    _CACHE.clear()


def _client():
    return LlamaCloud(api_key=api_key())


def _reason(exc: Exception) -> str:
    """Short, stable error code for an exception from the llama_cloud SDK."""
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    if status == 402:
        return "out_of_credits"
    if name in ("AuthenticationError", "PermissionDeniedError") or status in (401, 403):
        return "auth_failed"
    if name == "RateLimitError" or status == 429:
        return "rate_limited"
    if name in ("PollingTimeoutError", "APITimeoutError"):
        return "timeout"
    if name == "APIConnectionError":
        return "network_error"
    if isinstance(status, int):
        return f"http_{status}"
    return name


def _pages_text(result):
    """(text, page_count, failed_pages) from the markdown part of a parse result."""
    pages = getattr(getattr(result, "markdown", None), "pages", None) or []
    texts, failed = [], 0
    for page in pages:
        text = getattr(page, "markdown", None)
        if getattr(page, "success", True) and isinstance(text, str):
            texts.append(text)
        else:
            failed += 1
    return "\n\n".join(t for t in texts if t.strip()), len(pages), failed


_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()


def parse(file_bytes: bytes, filename: str = "label.png", content_type: str = "image/png",
          tier: str = None, sha256: str = None) -> dict:
    """Parse one label (image or PDF). Returns
    {ok, text, pages, tier, seconds, credits, credits_estimated, error, cached}.

    Two requests for the same file at the same moment (a double click, a page that sends twice) share one
    parse, so the credits are spent once."""
    tier = tier if tier in TIERS else configured_tier()
    if not sha256:
        return _parse(file_bytes, filename, content_type, tier, sha256)
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault((sha256, tier), threading.Lock())
    with lock:
        return _parse(file_bytes, filename, content_type, tier, sha256)


def _parse(file_bytes, filename, content_type, tier, sha256):
    tier = tier if tier in TIERS else configured_tier()
    out = {"ok": False, "text": "", "pages": 0, "tier": tier, "seconds": 0.0, "credits": None,
           "credits_estimated": False, "error": None, "cached": False}
    if not SDK_OK:
        out["error"] = "sdk_missing"
        return out
    if not api_key():
        out["error"] = "no_api_key"
        return out

    key = (sha256, tier) if sha256 else None
    if key and key in _CACHE:
        return dict(_CACHE[key], cached=True, seconds=0.0)
    if key:                                             # saved on disk by an earlier run of the server
        saved = saved_cache.get("llamaparse", f"{sha256}:{tier}")
        if saved and saved.get("ok") and saved.get("text"):
            _CACHE[key] = dict(saved)
            return dict(saved, cached=True, seconds=0.0)

    options = {}
    if (content_type or "").startswith("image/"):
        # A phone photo: find the label edges, straighten the perspective, even out the light.
        options["input_options"] = {"image": {"camera_photo_correction": True}}
    if tier in AGENTIC_TIERS:
        options["agentic_options"] = {"custom_prompt": SYMBOL_PROMPT}

    timeout = float(os.getenv("LLAMAPARSE_TIMEOUT_SECONDS", "120"))
    started = time.time()
    try:
        result = _client().parsing.parse(
            tier=tier, version="latest", upload_file=(filename or "label", file_bytes, content_type or "application/octet-stream"),
            expand=["markdown"], timeout=timeout, **options)
    except Exception as exc:                            # noqa: BLE001 - the caller falls back to Tesseract
        out["error"] = _reason(exc)
        out["seconds"] = round(time.time() - started, 2)
        logger.warning("LlamaParse failed (%s): %s", out["error"], str(exc)[:200])
        return out
    out["seconds"] = round(time.time() - started, 2)

    text, pages, failed = _pages_text(result)
    out["pages"] = pages
    if not text.strip():
        out["error"] = "empty_text" if not failed else "all_pages_failed"
        return out
    out["ok"], out["text"] = True, text
    if failed:
        out["error"] = f"{failed}_pages_failed"         # partial success: keep the text, tell the caller

    credits = getattr(getattr(getattr(result, "job", None), "usage", None), "credits", None)
    if credits is None:                                 # billing may not be recorded yet
        credits, out["credits_estimated"] = CREDITS_PER_PAGE[tier] * max(pages, 1), True
    out["credits"] = credits

    if key:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = dict(out)
        if not out["error"]:                            # only whole successes are kept on disk
            saved_cache.put("llamaparse", f"{sha256}:{tier}", out)
    return out


# ------------------------------------------------------------------ ISO 15223-1 symbols
# (key, name, ISO 15223-1 reference, regex on the parsed text). The agentic prompt makes the parser
# write "[SYMBOL: name]"; the plain-word patterns also catch symbols printed with their caption.
SYMBOLS = [
    ("manufacturer", "Manufacturer", "5.1.1", r"\[symbol:\s*manufacturer\]|manufactured by|\bmanufacturer\b"),
    ("date_of_manufacture", "Date of manufacture", "5.1.3", r"\[symbol:\s*date of manufacture\]|date of manufacture"),
    ("use_by", "Use-by date", "5.1.4", r"\[symbol:\s*use-?by[^\]]*\]|use[\s-]by|expir(?:y|ation) date"),
    ("batch_code", "Batch code", "5.1.5", r"\[symbol:\s*batch code\]|\bbatch code\b|\blot\b"),
    ("catalogue_number", "Catalogue number", "5.1.6", r"\[symbol:\s*catalogue number\]|catalogue number|\bREF\b"),
    ("sterile", "Sterile", "5.2.x", r"\[symbol:\s*sterile[^\]]*\]|\bsterile\b|sterilized using|sterilised using"),
    ("do_not_resterilize", "Do not resterilize", "5.2.6", r"\[symbol:\s*do not resterili[sz]e\]|do not re-?sterili[sz]e"),
    ("do_not_use_if_damaged", "Do not use if package is damaged", "5.2.8",
     r"\[symbol:\s*do not use if package is damaged\]|do not use if (?:the )?package is damaged"),
    ("single_use", "Do not re-use (single use)", "5.4.2",
     r"\[symbol:\s*do not re-?use\]|do not re-?use|single[\s-]use"),
    ("consult_instructions", "Consult instructions for use", "5.4.3",
     r"\[symbol:\s*consult instructions[^\]]*\]|consult (?:the )?instructions|read (?:the )?instructions"),
    ("caution", "Caution", "5.4.4", r"\[symbol:\s*caution\]"),
    ("keep_dry", "Keep dry", "5.3.4", r"\[symbol:\s*keep dry\]|keep dry"),
    ("keep_from_sunlight", "Keep away from sunlight", "5.3.2",
     r"\[symbol:\s*keep away from sunlight\]|keep away from sun(?:light)?"),
    ("temperature_limit", "Temperature limit", "5.3.7",
     r"\[symbol:\s*temperature limit\]|temperature limit|-?\d+\s*°\s*[CF]\s*(?:-|–|to)\s*-?\d+\s*°\s*[CF]"),
    ("humidity_limit", "Humidity limitation", "5.3.8", r"\[symbol:\s*humidity limitation\]|humidity limitation|\d+\s*%\s*[-–]\s*\d+\s*%"),
    ("pressure_limit", "Atmospheric pressure limitation", "5.3.9",
     r"\[symbol:\s*atmospheric pressure[^\]]*\]|atmospheric pressure|\d+\s*hPa"),
    ("medical_device", "Medical device", "5.7.7", r"\[symbol:\s*(?:MD )?medical device\]|(?<![/\w-])MD(?![/\w-])"),
    ("udi", "Unique device identifier", "5.7.10", r"\[symbol:\s*unique device identifier\]|\bUDI\b"),
    ("ce_mark", "CE mark", "-", r"\[symbol:\s*CE mark\]|\bC[E€]\s*\d{4}\b|\bCE\b"),
    ("ukca_mark", "UKCA mark", "-", r"\[symbol:\s*UKCA mark\]|\bUKCA\b"),
]


def detect_symbols(text: str) -> list:
    """Standard symbols whose name or caption appears in the parsed text.

    Returns [{"key", "name", "iso", "evidence", "named_by_parser"}], where "evidence" is the matching
    line and "named_by_parser" is True when the agentic parser itself wrote [SYMBOL: ...]. It only reports
    what the text says; it cannot see a symbol the parser did not mention."""
    found = []
    for key, name, iso, pattern in SYMBOLS:
        match = re.search(pattern, text or "", re.IGNORECASE)
        if not match:
            continue
        line_start = (text or "").rfind("\n", 0, match.start()) + 1
        line_end = (text or "").find("\n", match.end())
        line = (text or "")[line_start: line_end if line_end != -1 else None].strip()
        found.append({"key": key, "name": name, "iso": iso, "evidence": line[:160],
                      "named_by_parser": match.group(0).lower().startswith("[symbol")})
    return found


# Symbols that are safety/handling warnings (as opposed to identity or regulatory marks).
WARNING_KEYS = ("sterile", "do_not_resterilize", "do_not_use_if_damaged", "single_use",
                "consult_instructions", "caution", "keep_dry", "keep_from_sunlight")


def merge_warnings(ai_text, symbols) -> str:
    """Warnings = what the AI read + the warning symbols the parser found, each listed once.

    An AI item that is just another wording of a symbol ("do not re-use", "Single Use") is replaced by the
    symbol's standard name so the same warning is never listed twice."""
    items, seen = [], set()

    def add(text, key=None):
        ident = key or re.sub(r"[\W_]+", "", text.casefold())
        if ident and ident not in seen:
            seen.add(ident)
            items.append(text)

    for raw in re.split(r"[;\n]+", ai_text or ""):
        raw = raw.strip(" .]")
        if not raw:
            continue
        hit = [s for s in detect_symbols(raw) if s["key"] in WARNING_KEYS]
        if hit:
            add(hit[0]["name"], hit[0]["key"])
        else:
            add(raw)
    for sym in symbols or []:
        if sym["key"] in WARNING_KEYS:
            add(sym["name"], sym["key"])
    return "; ".join(items)


if __name__ == "__main__":
    # Smoke test:  python llama_parse_engine.py ..\samples\label_03.png [fast|cost_effective|agentic|agentic_plus]
    import mimetypes
    import sys
    if len(sys.argv) < 2:
        sys.exit("usage: python llama_parse_engine.py path\\to\\label.png [tier]")
    path = sys.argv[1]
    with open(path, "rb") as fh:
        data = fh.read()
    res = parse(data, os.path.basename(path), mimetypes.guess_type(path)[0] or "image/png",
                tier=sys.argv[2] if len(sys.argv) > 2 else None)
    print(f"ok: {res['ok']}   tier: {res['tier']}   pages: {res['pages']}   seconds: {res['seconds']}   "
          f"credits: {res['credits']}{' (estimated)' if res['credits_estimated'] else ''}   error: {res['error']}")
    print("\n--- text ---\n" + res["text"][:1500])
    print("\n--- symbols ---")
    for s in detect_symbols(res["text"]):
        print(f"{s['name']:34s} {'parser-named' if s['named_by_parser'] else 'caption':13s} {s['evidence'][:60]}")