"""
"What's new": recent labelling / medical-device updates from the official regulator sites.

How it works
  1. Fetch ONE official page per regulator (FDA, MHRA, CDSCO, PMDA) and pull out its links.
  2. Keep only links on that regulator's own domain (official domains only).
  3. Ask Gemini to pick the few links about medical devices / labelling.
  4. Fetch each picked page (when it is a web page, not a PDF) and ask Gemini for a 2-line summary.
  5. Never trust the AI for a link: a URL is shown only if it was in the page's link list.
If there is no Gemini key, or the AI fails, the list still shows the official titles and links.
The result is cached in memory (6 hours); the Refresh button passes refresh=true.
"""
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import ai_extractor

logger = logging.getLogger("medlabel.updates")

SOURCES = [
    # fda.gov refuses requests from cloud servers (HTTP 401), so FDA's official notices are read from the
    # US Federal Register (the government's official journal), filtered to the FDA.
    {"id": "FDA", "name": "FDA (USA) via Federal Register", "kind": "federal_register",
     "url": "https://www.federalregister.gov/api/v1/documents.json?conditions%5Bagencies%5D%5B%5D="
            "food-and-drug-administration&conditions%5Bterm%5D=medical+device&order=newest&per_page=25",
     "page_url": "https://www.fda.gov/medical-devices/medical-devices-news-and-events/cdrhnew-news-and-updates",
     "hosts": ("federalregister.gov", "fda.gov")},
    {"id": "MHRA", "name": "MHRA (UK)",
     "url": "https://www.gov.uk/search/all?keywords=medical+devices+UKCA+labelling+guidance&organisations%5B%5D="
            "medicines-and-healthcare-products-regulatory-agency&order=updated-newest",
     "more_urls": ["https://www.gov.uk/drug-device-alerts"],
     "hosts": ("gov.uk",)},
    {"id": "CDSCO", "name": "CDSCO (India)",
     "url": "https://cdsco.gov.in/opencms/opencms/en/Notifications/Public-Notices/",
     "more_urls": ["https://cdsco.gov.in/opencms/opencms/en/Notifications/Circulars/"],
     "timeout": 40.0,                       # the Indian site is slow when called from abroad
     "hosts": ("cdsco.gov.in",)},
    {"id": "PMDA", "name": "PMDA (Japan)",
     "url": "https://www.pmda.go.jp/english/index.html",
     "hosts": ("pmda.go.jp",)},
]

CACHE_SECONDS = 6 * 3600
MIN_REFRESH_SECONDS = 60   # the Refresh button cannot hammer the regulators or use up AI credits
MAX_LINKS = 80             # links offered to the AI per source
MAX_PICKED = 3             # updates shown per source
MAX_PAGE_BYTES = 600_000
PAGE_SNIPPET_CHARS = 2500
SUMMARY_MAX_CHARS = 280
# Some regulator sites (FDA) refuse requests that do not look like a normal browser.
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_cache = {"data": None, "at": 0.0}
_lock = threading.Lock()


# --------------------------------------------------------------------------- html helpers
class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []          # (href, text)
        self._href = None
        self._text = []
        self._last = None        # latest readable text outside a link (a notice's title)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)
        elif len(data.strip()) >= 15:
            self._last = " ".join(data.split())

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = " ".join("".join(self._text).split())
            if len(text) < 15 and self._last:
                # "View" / "PDF" links: the notice title is the text just before the link
                text, self._last = self._last, None
            self.links.append((self._href, text))
            self._href = None


class _TextParser(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "noscript", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def host_allowed(url: str, hosts) -> bool:
    """True only for http(s) URLs on one of the hosts (or a sub-domain of it)."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host == h or host.endswith("." + h) for h in hosts)


def extract_links(html: str, base_url: str, hosts, limit: int = MAX_LINKS) -> list:
    """[{title, url}] for readable links on the official hosts, de-duplicated, in page order."""
    parser = _LinkParser()
    try:
        parser.feed(html)
    except Exception:                                           # noqa: BLE001 - broken HTML is normal
        pass
    seen, out = set(), []
    for href, text in parser.links:
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        url = urljoin(base_url, href).split("#")[0]
        if len(text) < 15 or url in seen or not host_allowed(url, hosts):
            continue
        seen.add(url)
        out.append({"title": text[:200], "url": url})
        if len(out) >= limit:
            break
    return out


def links_from_federal_register(body: str, hosts, limit: int = MAX_LINKS) -> list:
    """[{title, url}] from a Federal Register API reply; the publication date is put in the title."""
    try:
        results = json.loads(body).get("results") or []
    except (ValueError, AttributeError):
        return []
    out = []
    for doc in results:
        if not isinstance(doc, dict):
            continue
        url, title, date = doc.get("html_url"), doc.get("title"), doc.get("publication_date") or ""
        if isinstance(url, str) and isinstance(title, str) and host_allowed(url, hosts):
            out.append({"title": f"{date} {title}".strip()[:200], "url": url})
        if len(out) >= limit:
            break
    return out


def page_text(html: str, limit: int = PAGE_SNIPPET_CHARS) -> str:
    parser = _TextParser()
    try:
        parser.feed(html)
    except Exception:                                           # noqa: BLE001
        pass
    return re.sub(r"\s+", " ", " ".join(parser.parts))[:limit]


# --------------------------------------------------------------------------- network
def _fetch(url: str, timeout: float = 15.0) -> str:
    """The only function that downloads regulator pages (tests replace it)."""
    req = urllib.request.Request(url, headers=BROWSER_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_PAGE_BYTES)
        charset = resp.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, "replace")


def _gemini_json(system: str, user: str, timeout: float = 40.0) -> dict:
    """One Gemini call that must return a JSON object. Raises ai_extractor.AIError."""
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise ai_extractor.AIError("no_key")
    model = os.getenv("GEMINI_MODEL", ai_extractor.DEFAULT_GEMINI_MODEL)
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    reply = ai_extractor._post_with_retry(ai_extractor.GEMINI_URL.format(model=model),
                                          {"x-goog-api-key": key}, payload, timeout)
    for cand in reply.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            if part.get("text"):
                return ai_extractor._parse_json_object(part["text"])
    raise ai_extractor.AIError("bad_json", "no text in Gemini reply")


# --------------------------------------------------------------------------- AI steps
PICK_SYSTEM = (
    "You help a medical device labelling team. You get a numbered list of links from one regulator's "
    "website. Pick up to {n} links that are a specific, recent update about medical devices: a news "
    "item, notice, circular, alert, guidance or rule change (labelling and UDI first). Do NOT pick "
    "general section or landing pages (for example 'Medical Devices', 'Acts and Rules', 'Contact us'). "
    "The item must be about medical devices (including in vitro diagnostics): skip items that are only about medicines, drugs, vaccines, food or cosmetics. Prefer items that show a recent date. Use ONLY the list; never invent a link. "
    "Return JSON: {{\"picks\": [<list numbers>]}}. If none are relevant, return {{\"picks\": []}}."
)

SUMMARY_SYSTEM = (
    "Summarise each update in at most 2 short sentences (under 40 words) for a regulatory team. "
    "Use ONLY the title and page text given; if the page text is empty, summarise from the title alone "
    "and do not add facts. Also give the publication date as YYYY-MM-DD only if it is written in the "
    "title or page text, otherwise an empty string. Return JSON: "
    "{\"items\": [{\"summary\": \"...\", \"date\": \"...\"}, ...]} with one entry per item, same order."
)


def pick_links(links: list, n: int = MAX_PICKED) -> list:
    """AI picks the relevant links. Falls back to the first n links if the AI is unavailable."""
    if not links:
        return []
    listing = "\n".join(f"{i + 1}. {item['title']}" for i, item in enumerate(links))
    try:
        data = _gemini_json(PICK_SYSTEM.format(n=n), listing)
        picks = []
        for number in data.get("picks") or []:
            if isinstance(number, int) and 1 <= number <= len(links) and links[number - 1] not in picks:
                picks.append(links[number - 1])
        return picks[:n]
    except ai_extractor.AIError as exc:
        logger.info("pick_links: AI unavailable (%s); using the first links", exc.reason)
        return links[:n]


def _is_pdf(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".pdf")


def summarise(items: list) -> list:
    """Adds a 'summary' to every item: 2-line AI summary, or the official title when the AI fails."""
    snippets = []
    for item in items:
        text = ""
        if not _is_pdf(item["url"]):
            try:
                text = page_text(_fetch(item["url"]))
            except Exception as exc:                            # noqa: BLE001 - one bad page is fine
                logger.info("page fetch failed for %s: %s", item["url"], exc)
        snippets.append(text)
    user = "\n\n".join(f"ITEM {i + 1}\nTitle: {it['title']}\nPage text: {snippets[i]}"
                       for i, it in enumerate(items))
    summaries = []
    try:
        data = _gemini_json(SUMMARY_SYSTEM, user)
        summaries = data.get("items") or []
    except ai_extractor.AIError as exc:
        logger.info("summarise: AI unavailable (%s); showing titles only", exc.reason)
    out = []
    for i, item in enumerate(items):
        entry = summaries[i] if i < len(summaries) and isinstance(summaries[i], dict) else {}
        s = entry.get("summary") if isinstance(entry.get("summary"), str) else ""
        s = re.sub(r"\s+", " ", s).strip()[:SUMMARY_MAX_CHARS]
        date = entry.get("date") if isinstance(entry.get("date"), str) else ""
        date = date.strip() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date.strip()) else ""
        title = item["title"]
        lead = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(.+)$", title)     # Federal Register titles start with the date
        if lead:
            date, title = date or lead.group(1), lead.group(2)
        out.append({**item, "title": title, "summary": s or title, "ai_summary": bool(s), "date": date})
    return out


# --------------------------------------------------------------------------- main entry
def fetch_source(source: dict) -> dict:
    """{items, error} for one regulator. Never raises."""
    timeout = source.get("timeout", 15.0)
    try:
        html = _fetch(source["url"], timeout)
    except urllib.error.HTTPError as exc:
        logger.warning("%s: HTTP %s", source["id"], exc.code)
        return {"items": [], "error": f"http_{exc.code}"}
    except Exception as exc:                                    # noqa: BLE001
        logger.warning("%s: fetch failed: %r", source["id"], exc)
        if isinstance(exc, TimeoutError):
            return {"items": [], "error": "timeout"}
        reason = getattr(exc, "reason", None) or exc            # URLError keeps the cause in .reason
        return {"items": [], "error": f"unreachable ({type(reason).__name__}: {str(reason)[:80]})"}
    if source.get("kind") == "federal_register":
        links = links_from_federal_register(html, source["hosts"])
    else:
        links = extract_links(html, source["url"], source["hosts"])
    for more in source.get("more_urls", []):                    # extra pages: a failure here is ignored
        try:
            seen = {l["url"] for l in links}
            links += [l for l in extract_links(_fetch(more, timeout), more, source["hosts"]) if l["url"] not in seen]
        except Exception as exc:                                # noqa: BLE001
            logger.info("%s: extra page %s skipped: %r", source["id"], more, exc)
    links = links[:MAX_LINKS]
    if not links:
        return {"items": [], "error": "no_links_found"}
    picked = pick_links(links)
    if not picked:
        return {"items": [], "error": "no_recent_device_updates_found"}
    items = summarise(picked)
    return {"items": [{"source": source["id"], "source_name": source["name"], **it} for it in items],
            "error": None}


def get_updates(refresh: bool = False) -> dict:
    """All regulators' updates. Cached; refresh=True ignores the cache."""
    with _lock:
        fresh = _cache["data"] is not None and (time.time() - _cache["at"]) < CACHE_SECONDS
        age = time.time() - _cache["at"]
        if fresh and (not refresh or age < MIN_REFRESH_SECONDS):
            return {**_cache["data"], "cached": True}
        with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
            results = list(pool.map(fetch_source, SOURCES))
        items, errors = [], {}
        for source, res in zip(SOURCES, results):
            items.extend(res["items"])
            if res["error"]:
                errors[source["id"]] = res["error"]
        data = {
            "updated_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
            "items": items,
            "errors": errors,
            "ai": bool(os.getenv("GEMINI_API_KEY")),
            "sources": [{"id": s["id"], "name": s["name"], "url": s.get("page_url", s["url"])} for s in SOURCES],
        }
        # Do not keep a result where every regulator failed: the next visit should retry.
        if items:
            _cache["data"], _cache["at"] = data, time.time()
        return {**data, "cached": False}