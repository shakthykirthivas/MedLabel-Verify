"""
"Ask the regulations": questions about the Regulations page, answered from the app's own content.

Three kinds of content are put in the prompt (it is small, so there is no search step to get wrong):
  RULES    rules.json: the label rules with their sources (the authority)
  PAGE     page_info.json: the page's regulator overviews, field lists and comparison table
  UPDATES  the latest "What's new" items, if they have already been loaded (never fetched here)
The AI may also add a SHORT general background about the four regulators or the standards named on the page;
that part is flagged (general = true) so the person knows it is not from the app's rules.
Sources shown to the person are built from the ids the AI returns, never from its own text; unknown ids are dropped.
Questions that are not about medical device labelling regulation are declined. Not legal advice.
"""
import json
import logging
from pathlib import Path
import threading
import time

import ai_extractor
import rules_engine
import updates

logger = logging.getLogger("medlabel.ask")

MIN_QUESTION, MAX_QUESTION = 3, 300
CACHE_MAX = 200
RATE_LIMIT, RATE_WINDOW = 12, 60.0          # at most 12 AI questions a minute for the whole app (free-tier friendly)
MAX_ANSWER_CHARS = 1100

_cache = {}
_calls = []
_lock = threading.Lock()

PAGE_FILE = Path(__file__).with_name("page_info.json")

SYSTEM = (
    "You are the assistant on the Regulations page of MedLabel Verify, a tool that checks medical device labels "
    "against rules for the USA (FDA), UK (MHRA), India (CDSCO) and Japan (PMDA). You answer questions about "
    "that page: the four regulators, their frameworks, label rules and fields, the comparison table, and the "
    "latest updates. Content below is in three blocks: RULES (the authority: each rule has an id and a source), "
    "PAGE (the page's overview text) and UPDATES (latest items from the regulators' sites). "
    "Rules: (1) Prefer RULES, then PAGE, then UPDATES. If PAGE and RULES disagree, trust RULES and say the page "
    "overview is a simplified summary. (2) You may add a SHORT general background about the four regulators or the "
    "standards named on the page (what the body is, what a framework is called) from your own knowledge when the "
    "blocks do not cover it; set \"general\" to true when you did, and never invent numbers, dates, article numbers "
    "or requirements that way. (3) If you are not sure, say so. (4) If the question is not about medical device "
    "regulation or labelling, or is about a country or regulator other than these four, say briefly that you only "
    "answer questions about this page. (5) Do not give legal advice. (6) Under 130 words, plain English, name the "
    "country for every point. Return JSON: {\"answer\": \"...\", \"rule_ids\": [ids from RULES used], "
    "\"page_ids\": [country names from PAGE used, e.g. \"UK\"], \"update_ids\": [numbers from UPDATES used], "
    "\"general\": true or false}."
)


def all_rules() -> dict:
    """{rule_id: (country, rule)} for every rule in rules.json."""
    out = {}
    for country, items in rules_engine.load_rules().items():
        for rule in items:
            out[rule["id"]] = (country, rule)
    return out


def build_context() -> str:
    lines = []
    for rid, (country, r) in all_rules().items():
        src = r.get("source") or {}
        field = r.get("field")
        field = ", ".join(field) if isinstance(field, list) else field
        parts = [f"[{rid}] {country} | {r.get('title')} | field: {field} | severity: {r.get('severity')}",
                 f"  why: {r.get('why')}", f"  how to fix: {r.get('how_to_fix')}"]
        if r.get("condition"):
            parts.append(f"  applies: {r['condition']}")
        parts.append(f"  source: {src.get('reference')} ({'confirmed' if src.get('status') == 'read' else 'NOT confirmed'})")
        lines.append("\n".join(parts))
    return "RULES\n" + "\n".join(lines)


def page_info() -> dict:
    try:
        return json.loads(PAGE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def build_page_context() -> str:
    info = page_info()
    if not info:
        return "PAGE\n(not available)"
    lines = ["PAGE"]
    for r in info.get("regulators", []):
        req = "; ".join(f"{f['name']} ({f['note']})" for f in r.get("requiredFields", []))
        opt = "; ".join(f"{f['name']} ({f['note']})" for f in r.get("optionalFields", []))
        lines += [f"[{r['country']}] {r['authority']} = {r['fullName']}. Framework: {r['framework']}.",
                  f"  Summary: {r['summary']}", f"  Required fields: {req}", f"  Optional fields: {opt}",
                  f"  Marks: {', '.join(r.get('regulatoryMarks', []))}",
                  f"  Standard warnings: {' | '.join(r.get('warnings', []))}",
                  f"  Country-specific: {' | '.join(r.get('countrySpecific', []))}"]
    cols = info.get("matrix_columns", [])
    if info.get("matrix"):
        lines.append("Comparison table (yes/no per country): " + "; ".join(
            f"{m['parameter']}: " + ", ".join(f"{c}={'yes' if m.get(c) else 'no'}" for c in cols) for m in info["matrix"]))
    if info.get("comparison"):
        lines.append("Authority comparison: " + "; ".join(
            f"{c['country']}: marks {c['mark']}; unique requirement: {c['unique_requirement']}" for c in info["comparison"]))
    return "\n".join(lines)


def cached_updates() -> list:
    """Items of the last loaded "What's new" list. Never fetches anything."""
    data = updates._cache.get("data") or {}
    return [i for i in data.get("items", []) if isinstance(i, dict)][:12]


def build_updates_context(items) -> str:
    if not items:
        return "UPDATES\n(none loaded)"
    return "UPDATES\n" + "\n".join(
        f"{n}. [{i.get('source')}] {i.get('date') or 'no date'}: {i.get('title')} - {i.get('summary')}"
        for n, i in enumerate(items, 1))


def _allow_call() -> bool:
    now = time.time()
    with _lock:
        _calls[:] = [t for t in _calls if now - t < RATE_WINDOW]
        if len(_calls) >= RATE_LIMIT:
            return False
        _calls.append(now)
        return True


def _sources(rule_ids, page_ids=(), update_ids=(), items=()) -> list:
    rules = all_rules()
    out, seen = [], set()
    for rid in rule_ids or []:
        if isinstance(rid, str) and rid in rules and rid not in seen:
            seen.add(rid)
            country, r = rules[rid]
            src = r.get("source") or {}
            out.append({"kind": "rule", "id": rid, "country": country, "title": r.get("title"),
                        "reference": src.get("reference"), "url": src.get("url"),
                        "confirmed": src.get("status") == "read"})
    known_pages = {r["country"]: r for r in page_info().get("regulators", [])}
    for country in page_ids or []:
        if isinstance(country, str) and country in known_pages and ("page", country) not in seen:
            seen.add(("page", country))
            r = known_pages[country]
            out.append({"kind": "page", "id": "page-" + country, "country": country,
                        "title": f"Regulations page: {r['authority']} overview", "reference": None, "url": None,
                        "confirmed": True})
    for n in update_ids or []:
        if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(items) and ("update", n) not in seen:
            seen.add(("update", n))
            it = items[n - 1]
            out.append({"kind": "update", "id": f"update-{n}", "country": it.get("source"), "title": it.get("title"),
                        "reference": "Latest update" + (f", {it['date']}" if it.get("date") else ""),
                        "url": it.get("url"), "confirmed": True})
    return out


def ask(question: str) -> dict:
    """{answer, sources, cached} or {error, message}. Never raises."""
    q = " ".join((question or "").split())
    if len(q) < MIN_QUESTION:
        return {"error": "too_short", "message": "Type a question about label rules."}
    if len(q) > MAX_QUESTION:
        return {"error": "too_long", "message": f"Keep the question under {MAX_QUESTION} characters."}
    key = q.lower()
    with _lock:
        if key in _cache:
            return {**_cache[key], "cached": True}
    if ai_extractor.os.getenv("GEMINI_API_KEY") in (None, ""):
        return {"error": "ai_unavailable", "message": "The question box needs the AI key, which is not set on this server."}
    if not _allow_call():
        return {"error": "busy", "message": "Many questions at once. Try again in a minute."}
    try:
        items = cached_updates()
        context = "\n\n".join((build_context(), build_page_context(), build_updates_context(items)))
        data = updates._gemini_json(SYSTEM, f"{context}\n\nQUESTION: {q}")
    except ai_extractor.AIError as exc:
        logger.info("ask failed: %s", exc.reason)
        return {"error": exc.reason, "message": "The AI could not answer right now. Try again in a moment."}
    answer = data.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        return {"error": "bad_answer", "message": "The AI did not give an answer. Try rephrasing."}
    result = {"answer": answer.strip()[:MAX_ANSWER_CHARS],
              "sources": _sources(data.get("rule_ids"), data.get("page_ids"), data.get("update_ids"), items),
              "general": data.get("general") is True}
    with _lock:
        if len(_cache) >= CACHE_MAX:
            _cache.pop(next(iter(_cache)))
        _cache[key] = result
    return {**result, "cached": False}