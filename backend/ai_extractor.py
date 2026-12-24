"""AI field extraction from OCR text (Week 2, Days 3-4).

The OCR text of a label goes to an LLM, which returns the same 13 fields that the regex
parser (ocr_engine.parse_fields) produces. Two providers are supported, chosen by which
API key is set in the environment:

    PARALLEL_API_KEY   Parallel AI Responses API (the one in the schedule; needs a card for credits)
    GEMINI_API_KEY     Google Gemini API (free tier, no card)
    AI_PROVIDER        optional: "parallel" or "gemini" to force one when both keys exist
    GEMINI_MODEL       optional, default gemini-3.5-flash-lite
    AI_TIMEOUT_SECONDS optional, default 45

With no key the AI engine is simply unavailable and the app falls back to regex.

Rules that always hold:
  * extract() never raises. Every failure (no key, timeout, rate limit, HTTP error, bad
    JSON) comes back as ok=False with a short reason, and the caller falls back to regex.
  * The model is told to use only the label text, never search the web, and return null for
    anything missing. Parallel's API cannot switch web research off, so a prompt alone is
    not enough: any returned value that does not actually appear in the label text is
    dropped (reported under "dropped").

Try it from the backend folder:
    python ai_extractor.py path\\to\\label.png
"""
import difflib
import calendar
import hashlib
import json
import logging
import os
import re
import socket
import time
import urllib.error
import urllib.request
from collections import OrderedDict

import saved_cache

logger = logging.getLogger("medlabel.ai")

FIELDS = [
    "Device Name", "Manufacturer", "UDI", "Lot Number", "Expiry Date", "Warnings",
    "Storage Conditions", "MAH", "UK Responsible Person", "License Numbers", "Rx Only",
    "UKCA Mark", "CE Mark",
]

PARALLEL_URL = "https://api.parallel.ai/v1/responses"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
MAX_TEXT_CHARS = 12000                      # Parallel limits input + instructions to 20,000 chars

SCHEMA = {
    "type": "object",
    "properties": {name: {"type": ["string", "null"]} for name in FIELDS},
    "required": FIELDS,
    "additionalProperties": False,
}

INSTRUCTIONS = """You extract fields from the text of a medical device label. The text was read by OCR, \
so it may contain typing mistakes and broken lines.

Rules:
1. Use only this label text. Do not search the web and do not use outside knowledge.
2. Return null for any field that is not present in the label text. Never guess or invent a value.
3. Copy each value exactly as printed on the label (keep the original spelling, dates and codes). \
Do not translate, reformat or correct it.
4. Return one JSON object with exactly these keys: {keys}.

Field meanings:
- Device Name: the product name. On a Japanese label include the Japanese product name exactly as printed \
(for example "FC-510 ERV＆NC マーキュリーフリー血圧計"); if there is none, use the line after 販売名 or 一般名称.
- Manufacturer: the company that makes the device (the factory icon / "Manufactured by" line; Japanese: 製造元, 製造業者). \
A company printed next to the manufacturer symbol is the Manufacturer even if its name ends in "(UK) Ltd". Give the company name only, never its street address.
- UDI: the human-readable barcode text, for example (01)00643169862999(17)230224(10)ABC123.
- Lot Number: the lot or batch code after "LOT" or "Batch" (Japanese: ロット番号, 製造番号).
- Expiry Date: the use-by / expiry date (Japanese: 使用期限, 有効期限). \
A manufacture / production date (the hourglass-less "date of manufacture" symbol, or (11) in a barcode) is NOT an expiry date: return null for it.
- Warnings: warning or caution statements, joined with "; " (Japanese: 警告, 禁忌・禁止, 使用上の注意; copy the Japanese sentences as printed).
- Storage Conditions: storage temperature, humidity or handling statements (Japanese: 保管方法, 貯蔵方法, 保存方法).
- MAH: the Japanese marketing authorisation holder: the company after "MAH", 製造販売業者, 製造販売元 or 販売元. \
Only a company name counts; a notification number (届出番号) is not an MAH.
- UK Responsible Person: only when the text says "UK RP" or "UK Responsible Person" next to the name and address; \
otherwise null (a UK address without that wording is not a UK Responsible Person).
- License Numbers: manufacturing or import licence numbers (for India, for example MFG/... or IMP/...). \
For Japan use 製造販売届出番号, 製造販売承認番号, 製造販売認証番号, 承認番号 or 認証番号 (for example 12B3X00039MFS001).
- Rx Only: the statement "Rx only" or its equivalent, if printed.
- UKCA Mark: the UKCA marking text, if printed.
- CE Mark: the CE marking, with the notified body number if printed (for example CE 0086)."""


# --------------------------------------------------------------------------- environment
def provider() -> str | None:
    """Which provider will be used, or None when no API key is set."""
    forced = os.getenv("AI_PROVIDER", "").strip().lower()
    have = {"parallel": bool(os.getenv("PARALLEL_API_KEY")), "gemini": bool(os.getenv("GEMINI_API_KEY"))}
    if forced in have:
        return forced if have[forced] else None
    for name in ("parallel", "gemini"):
        if have[name]:
            return name
    return None


def _timeout() -> float:
    try:
        return float(os.getenv("AI_TIMEOUT_SECONDS", "45"))
    except ValueError:
        return 45.0


def build_instructions() -> str:
    return INSTRUCTIONS.format(keys=", ".join(f'"{name}"' for name in FIELDS))


# --------------------------------------------------------------------------- network
class AIError(Exception):
    """A short, user-safe failure reason in .reason (never contains the API key)."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _post_json(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    """The only function that touches the network (tests replace it)."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:                                      # noqa: BLE001
            pass
        if exc.code == 429:
            raise AIError("rate_limited", detail) from exc
        if exc.code in (401, 403):
            raise AIError("auth_failed", detail) from exc
        raise AIError(f"http_{exc.code}", detail) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise AIError("timeout") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise AIError("timeout") from exc
        raise AIError("network_error", str(exc.reason)) from exc
    except json.JSONDecodeError as exc:
        raise AIError("bad_json", "provider reply was not JSON") from exc


RETRY_WAITS = (1.5, 3.0)          # seconds to wait before retry 1 and retry 2
RETRYABLE = ("rate_limited", "http_500", "http_502", "http_503", "http_504", "timeout", "network_error")


def _post_with_retry(url: str, headers: dict, payload: dict, timeout: float) -> dict:
    """_post_json, retried (twice at most) when the provider is only busy for a moment."""
    for wait in RETRY_WAITS:
        try:
            return _post_json(url, headers, payload, timeout)
        except AIError as exc:
            if exc.reason not in RETRYABLE:
                raise
            time.sleep(wait)
    return _post_json(url, headers, payload, timeout)


# --------------------------------------------------------------------------- providers
def _parallel_call(text: str, timeout: float) -> str:
    payload = {
        "model": "parallel",
        "instructions": build_instructions(),
        "input": f"LABEL TEXT:\n{text}",
        "reasoning": {"effort": "low"},
        "text": {"format": {"type": "json_schema", "name": "label_fields", "schema": SCHEMA}},
    }
    reply = _post_with_retry(PARALLEL_URL, {"x-api-key": os.environ["PARALLEL_API_KEY"]}, payload, timeout)
    for item in reply.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text" and part.get("text"):
                    return part["text"]
    raise AIError("bad_json", "no output_text in Parallel reply")


def _gemini_call(text: str, timeout: float) -> str:
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    url = GEMINI_URL.format(model=model)
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}
    base = {
        "systemInstruction": {"parts": [{"text": build_instructions()}]},
        "contents": [{"parts": [{"text": f"LABEL TEXT:\n{text}"}]}],
    }
    structured = {**base, "generationConfig": {"temperature": 0, "responseFormat": {
        "text": {"mimeType": "application/json", "schema": SCHEMA}}}}
    try:
        reply = _post_with_retry(url, headers, structured, timeout)
    except AIError as exc:
        if exc.reason != "http_400":
            raise
        # The schema field name differs between API versions: retry asking for JSON only.
        plain = {**base, "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
        reply = _post_with_retry(url, headers, plain, timeout)
    for cand in reply.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            if part.get("text"):
                return part["text"]
    raise AIError("bad_json", "no text in Gemini reply")


_PROVIDERS = {"parallel": _parallel_call, "gemini": _gemini_call}


# --------------------------------------------------------------------------- cleaning
def _parse_json_object(text: str) -> dict:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned)          # strip code fences
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AIError("bad_json", "model output was not valid JSON") from exc
    if not isinstance(data, dict):
        raise AIError("bad_json", "model output was not a JSON object")
    return data


def normalize(data: dict) -> dict:
    """Keep only the known fields; every value is a stripped string or None."""
    out = {}
    for name in FIELDS:
        value = data.get(name)
        if isinstance(value, (list, tuple)):
            value = "; ".join(str(v) for v in value if v not in (None, ""))
        if value is not None and not isinstance(value, str):
            value = str(value)
        value = (value or "").strip()
        out[name] = value if value and value.lower() not in ("null", "none", "n/a") else None
    return out


def _squash(s: str) -> str:
    """Lower-case and keep only letters and digits of ANY script (Japanese included)."""
    return re.sub(r"[\W_]+", "", (s or "").casefold())


def _word_in_text(word: str, squashed_text: str, text_words: list) -> bool:
    w = _squash(word)
    if w in squashed_text:
        return True
    if len(w) >= 5:                                   # tolerate one or two OCR typing mistakes
        return bool(difflib.get_close_matches(w, text_words, n=1, cutoff=0.85))
    return False


_MARK_VALUE = re.compile(r"^(?:CE|UKCA)(?:\s*(\d{4}))?$", re.IGNORECASE)


_DEGREE_VARIANTS = str.maketrans({"º": "°", "˚": "°", "\u2218": "°", "*": "°"})
_TEMP = re.compile(r"(\d+)\s*°\s*([CFcf])\b")


def _temperatures_match(value: str, label_text: str) -> bool:
    """Every temperature like 60°C in the value must appear in the label with the same unit
    (the AI sometimes mixes the Celsius and Fahrenheit numbers of one range)."""
    text = label_text.translate(_DEGREE_VARIANTS)
    for number, unit in _TEMP.findall(value.translate(_DEGREE_VARIANTS)):
        if not re.search(rf"(?<!\d){number}\s*°\s*{unit}\b", text, re.IGNORECASE):
            return False
    return True


def is_supported(value: str, label_text: str, field: str = "") -> bool:
    """True when the value really appears in the label text (ignoring case, spaces, punctuation).
    Otherwise every number in the value must appear in the label text (numbers are where the
    AI makes silent mistakes), and for longer values at least 80% of the words must appear
    (a word with a small OCR typo still counts)."""
    squashed_text = _squash(label_text)
    squashed_value = _squash(value)
    if not squashed_value:
        return False
    if not _temperatures_match(value, label_text):
        return False
    if squashed_value in squashed_text:
        return True
    # CE / UKCA marks: OCR often reads the logo badly ("C€ 0123") so accept the mark when its
    # four-digit notified-body number really is in the text as a separate number.
    mark = _MARK_VALUE.match(value.strip()) if field in ("CE Mark", "UKCA Mark") else None
    if mark and mark.group(1):
        return re.search(rf"(?<!\d){mark.group(1)}(?!\d)", label_text) is not None
    if any(n not in squashed_text for n in re.findall(r"\d+", value)):
        return False
    words = [w for w in re.findall(r"\w+", value) if len(w) > 2 and w != "_"]
    if len(words) < 3:
        return False
    text_words = [_squash(w) for w in re.findall(r"\w+", label_text) if len(w) >= 5]
    hits = sum(1 for w in words if _word_in_text(w, squashed_text, text_words))
    return hits / len(words) >= 0.8


def _iso(year2: int, month: int, day: int):
    year = 2000 + year2
    if not 1 <= month <= 12:
        return None
    if day == 0:                                      # GS1: day 00 means the end of the month
        day = calendar.monthrange(year, month)[1]
    if not 1 <= day <= calendar.monthrange(year, month)[1]:
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def fix_with_udi(fields: dict) -> dict:
    """Repair two common AI slips using the barcode text the AI itself returned:
    - Expiry Date written as the raw barcode digits (240229) -> ISO (2024-02-29)
    - Lot Number cut short or typed differently from the (10) lot in the same UDI."""
    out = dict(fields)
    udi = out.get("UDI") or ""
    m17 = re.search(r"\(17\)(\d{2})(\d{2})(\d{2})", udi)
    expiry = (out.get("Expiry Date") or "").strip()
    if m17 and expiry:
        digits = re.sub(r"\D", "", expiry)
        if digits == "".join(m17.groups()):           # same digits as the barcode date
            iso = _iso(*(int(g) for g in m17.groups()))
            if iso:
                out["Expiry Date"] = iso
    m10 = re.search(r"\(10\)([A-Za-z0-9\-./]+?)(?=\(\d{2}\)|$|\s)", udi)
    lot = (out.get("Lot Number") or "").strip()
    if m10 and lot:
        udi_lot = m10.group(1)
        if lot != udi_lot and udi_lot.upper().startswith(lot.upper()):
            out["Lot Number"] = udi_lot
    return out


_UK_RP_WORDS = re.compile(r"uk\s*rp|ukrp|responsible\s*person|uk\s*rep\b", re.IGNORECASE)


def drop_unsupported(fields: dict, label_text: str):
    """Remove values the label text does not contain.
    Returns (clean_fields, dropped_names, dropped_values)."""
    clean, dropped, dropped_values = {}, [], {}
    for name, value in fields.items():
        wrongly_assigned = (name == "UK Responsible Person" and value
                            and not _UK_RP_WORDS.search(label_text))
        if value and (wrongly_assigned or not is_supported(value, label_text, name)):
            dropped.append(name)
            dropped_values[name] = value
            clean[name] = None
        else:
            clean[name] = value
    return clean, dropped, dropped_values


# Hybrid priority per field, chosen from the 12-label comparison (see comparison.md):
# the AI is first for free-text fields where regex is weak, regex is first for codes and marks.
AI_FIRST = ("Device Name", "Manufacturer", "UDI", "Expiry Date", "Warnings", "Storage Conditions")
# Regex is wrong far more often than right for these (Device Name: 1 of 12 labels), so an empty
# AI answer is kept empty instead of being filled with a regex fragment.
NO_REGEX_FALLBACK = ("Device Name",)


_COMPANY_SUFFIX = re.compile(r"^(inc|incorporated|ltd|limited|llc|l\.l\.c|corp|corporation|co|gmbh|ag|sa|s\.a|bv|b\.v|plc|uab|kk|pty|pte|oy|ab|as|srl|spa)\b\.?", re.I)


def clean_manufacturer(value):
    """Keep the company name only: drop a street address that follows it."""
    if not isinstance(value, str):
        return value
    first = value.strip().splitlines()[0].strip() if value.strip() else ""
    parts = [p.strip() for p in first.split(",")]
    kept = [parts[0]]
    for part in parts[1:]:
        if _COMPANY_SUFFIX.match(part):          # "Acme, Inc." stays together
            kept.append(part)
            continue
        break
    return ", ".join(kept).strip(" ,;") or value


def strip_markdown(value):
    """LlamaParse writes markdown: "# Title", "**bold**". Values should be plain text."""
    if not isinstance(value, str):
        return value
    cleaned = re.sub(r"\*\*|__|`", "", value)
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s+", "", cleaned)
    return cleaned.strip() or value


SYMBOL_TAG = re.compile(r"\[SYMBOL:[^\]]*\]", re.IGNORECASE)


def clean_symbol_values(fields: dict) -> dict:
    """LlamaParse marks printed symbols as "[SYMBOL: manufacturer]". That tag is not a field value:
    remove it, and drop the value when nothing else is left."""
    out = {}
    for name, value in fields.items():
        if isinstance(value, str) and SYMBOL_TAG.search(value):
            value = " ".join(SYMBOL_TAG.sub(" ", value).split()).strip(" ;,-:") or None
        out[name] = value
    return out


def drop_udi_without_digits(fields: dict) -> dict:
    """A real UDI always contains a run of digits (a GS1 barcode, or a HIBC / ICCBBA code). When the label only
    has the UDI symbol, the reader may return the word "UDI" itself: that is not an identifier, so remove it."""
    out = dict(fields)
    udi = out.get("UDI")
    if isinstance(udi, str) and sum(ch.isdigit() for ch in udi) < 6:
        out["UDI"] = None
    return out


def drop_production_date_as_expiry(fields: dict) -> dict:
    """In a GS1 barcode (11) is the production date and only (17) is the expiry. If the Expiry Date is
    just the (11) date, and the barcode has no (17), it is not an expiry: remove it."""
    out = dict(fields)
    udi = out.get("UDI") or ""
    expiry = out.get("Expiry Date")
    m11 = re.search(r"\(11\)(\d{2})(\d{2})(\d{2})", udi)
    if not (m11 and isinstance(expiry, str) and expiry.strip()) or re.search(r"\(17\)\d", udi):
        return out
    digits = re.sub(r"\D", "", expiry)
    yy, mm, dd = m11.groups()
    if digits in (yy + mm + dd, "20" + yy + mm + dd):
        out["Expiry Date"] = None
    return out


def mah_from_japanese_header(raw_text: str, fields: dict) -> dict:
    """製造販売元 is the Japanese word for the marketing authorisation holder. When the label has that
    header and the manufacturer company is printed right after it, the company is also the MAH."""
    out = dict(fields)
    manufacturer = out.get("Manufacturer")
    if out.get("MAH") or not manufacturer or "製造販売元" not in (raw_text or ""):
        return out
    start = raw_text.index("製造販売元")
    window = re.sub(r"\s+", " ", raw_text[start:start + 200]).lower()
    if re.sub(r"\s+", " ", manufacturer).lower() in window:
        out["MAH"] = manufacturer
    return out


def plausible(name: str, value) -> bool:
    """Reject obvious junk that the regex fallback sometimes picks up."""
    if not isinstance(value, str):
        return True
    v = value.strip()
    if name == "Lot Number":
        return bool(re.search(r"\d", v))                       # a lot always has a digit
    if name == "UK Responsible Person":
        return len(re.findall(r"[A-Za-z]", v)) >= 6
    if name == "Manufacturer":
        return len(re.findall(r"[A-Za-z]", v)) >= 4 and not re.match(r"(?i)class\s+[iv]+\b", v)
    return True


def merge_hybrid(regex_fields: dict, ai_fields: dict) -> dict:
    """Hybrid: for each field the preferred engine wins; the other one only fills a gap."""
    merged = dict(regex_fields)
    for name in ("Lot Number", "UK Responsible Person", "Manufacturer"):
        if merged.get(name) and not plausible(name, merged[name]):
            merged[name] = None
    regex_fields = dict(merged)
    for name in FIELDS:
        rx = (regex_fields.get(name) or "").strip() if isinstance(regex_fields.get(name), str) else regex_fields.get(name)
        ai_value = ai_fields.get(name)
        if name in AI_FIRST:
            if ai_value:
                merged[name] = clean_manufacturer(ai_value) if name == "Manufacturer" else ai_value
            elif name in NO_REGEX_FALLBACK:
                merged[name] = None
        elif not rx and ai_value:
            merged[name] = ai_value
    return merged


# --------------------------------------------------------------------------- confidence
LIST_FIELDS = ("Warnings", "Storage Conditions")


def _same(a: str, b: str) -> bool:
    """Do two readings of one field mean the same thing? (case, spaces and punctuation ignored)"""
    x, y = _squash(a), _squash(b)
    if not x or not y:
        return False
    if x == y or x in y or y in x:
        return True
    return difflib.SequenceMatcher(None, x, y).ratio() >= 0.85


def _agree(name: str, a: str, b: str) -> bool:
    if name in LIST_FIELDS:                         # lists agree when they share at least one item
        items_a = [i for i in re.split(r"[;\n]+", a) if _squash(i)]
        items_b = [i for i in re.split(r"[;\n]+", b) if _squash(i)]
        return any(_same(i, j) for i in items_a for j in items_b)
    return _same(a, b)


def field_confidence(regex_fields: dict, ai_fields, final_fields: dict) -> dict:
    """How sure we are of each value that was found:
    high   = the regex reader and the AI both found it and agree
    medium = only one of them found it (or only one reader was available)
    low    = both found something but they disagree."""
    def has(v):
        return isinstance(v, str) and bool(v.strip())
    out = {}
    for name in FIELDS:
        if not has(final_fields.get(name)):
            continue
        rx = regex_fields.get(name)
        ai = (ai_fields or {}).get(name)
        if has(rx) and has(ai):
            out[name] = "high" if _agree(name, rx, ai) else "low"
        else:
            out[name] = "medium"
    return out


# --------------------------------------------------------------------------- cache
_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
_CACHE_MAX = 128


def clear_cache():
    _CACHE.clear()


# --------------------------------------------------------------------------- public
def extract(raw_text: str) -> dict:
    """Ask the AI for the fields. Never raises.

    Returns {"ok", "fields", "provider", "seconds", "error", "dropped", "cached"}.
    """
    started = time.monotonic()
    result = {"ok": False, "fields": None, "provider": provider(), "seconds": 0.0,
              "error": None, "dropped": [], "dropped_values": {}, "cached": False}
    try:
        if not result["provider"]:
            raise AIError("no_api_key")
        text = (raw_text or "").strip()
        if not text:
            raise AIError("empty_text")
        text = text[:MAX_TEXT_CHARS]
        key = (result["provider"], os.getenv("GEMINI_MODEL", ""), hash(text))
        if key in _CACHE:
            _CACHE.move_to_end(key)
            hit = dict(_CACHE[key])
            hit.update(cached=True, seconds=round(time.monotonic() - started, 2))
            return hit
        disk_key = hashlib.sha256(
            f"{result['provider']}|{os.getenv('GEMINI_MODEL', '')}|{text}".encode("utf-8")).hexdigest()
        saved = saved_cache.get("ai", disk_key)                    # saved by an earlier run of the server
        if saved and saved.get("ok") and saved.get("fields"):
            _CACHE[key] = dict(saved)
            return dict(saved, cached=True, seconds=round(time.monotonic() - started, 2))
        answer = _PROVIDERS[result["provider"]](text, _timeout())
        fields = normalize(_parse_json_object(answer))
        fields, dropped, dropped_values = drop_unsupported(fields, text)
        fields = fix_with_udi(fields)
        result.update(ok=True, fields=fields, dropped=dropped, dropped_values=dropped_values)
        _CACHE[key] = dict(result)
        saved_cache.put("ai", disk_key, result)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    except AIError as exc:
        result["error"] = exc.reason
        logger.warning("AI extraction failed (%s): %s", exc.reason, exc.detail)
    except Exception as exc:                                    # noqa: BLE001 - must never break an upload
        result["error"] = "unexpected_error"
        logger.warning("AI extraction crashed: %s", type(exc).__name__)
    result["seconds"] = round(time.monotonic() - started, 2)
    return result


def run_engine(engine: str, raw_text: str, regex_fields: dict):
    """Combine the regex result with the AI according to the engine.

    Returns (fields, info) where info = {"requested", "used", "note", "provider", "seconds", "dropped"}.
    """
    info = {"requested": engine, "used": "regex", "note": None, "provider": None,
            "seconds": None, "dropped": [], "ai_fields": None}      # ai_fields is for the caller; main.py removes it
    if engine == "regex":
        return regex_fields, info
    ai = extract(raw_text)
    info.update(provider=ai["provider"], seconds=ai["seconds"], dropped=ai["dropped"], ai_fields=ai["fields"])
    if not ai["ok"]:
        info["note"] = f"AI engine unavailable ({ai['error']}); used regex instead."
        return regex_fields, info
    if engine == "ai":
        info["used"] = "ai"
        return ai["fields"], info
    info["used"] = "hybrid"
    return merge_hybrid(regex_fields, ai["fields"]), info


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        sys.exit("usage: python ai_extractor.py path\\to\\label.png")
    import mimetypes
    import ocr_engine
    path = sys.argv[1]
    ctype = mimetypes.guess_type(path)[0] or "image/png"
    with open(path, "rb") as fh:
        text = ocr_engine.extract_text(fh.read(), ctype)
    regex = ocr_engine.parse_fields(text)
    ai = extract(text)
    print(f"provider: {ai['provider']}   ok: {ai['ok']}   error: {ai['error']}   seconds: {ai['seconds']}")
    for name, value in (ai.get("dropped_values") or {}).items():
        print(f"dropped (not in the label text): {name} = {value!r}")
    print(f"\n{'field':24s} | {'regex':32s} | AI")
    for name in FIELDS:
        a = (ai["fields"] or {}).get(name)
        print(f"{name:24s} | {str(regex.get(name))[:32]:32s} | {a}")