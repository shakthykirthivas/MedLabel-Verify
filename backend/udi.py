"""
udi.py - UDI verification for MedLabel Verify

  1. parse_gs1()        split a GS1 UDI such as (01)08717648200274(17)141120(10)7654321D(21)10
                        into GTIN / expiry / lot / serial and validate the GTIN check digit
  2. lookup_gudid()     look the device identifier up in the FDA AccessGUDID database
  3. check_udi()        combine both and return a badge status for the Results page

Badge statuses returned by check_udi():
  verified             found in GUDID and the brand or company name appears on the label
  mismatch             found in GUDID but neither name appears on the label text
  found_unchecked      found in GUDID but the label text was too short/poor to compare
  not_found            not in GUDID (normal for non-US devices)
  invalid_check_digit  the GTIN check digit is wrong -> the number was probably misread
  unparsed             a UDI was found but it is not a GS1 string we can split
  unavailable          GUDID could not be reached (timeout, network error)
  no_udi               the label has no UDI

Standard library only (no new dependencies).

Try it from the backend folder:   python udi.py "(01)08717648200274(17)141120(10)7654321D(21)10"
"""
import asyncio
import calendar
import json
import logging
import math
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher

logger = logging.getLogger(__name__)

GUDID_LOOKUP_URL = "https://accessgudid.nlm.nih.gov/api/v3/devices/lookup.json"
GUDID_TIMEOUT_SECONDS = 6

# ---------------------------------------------------------------------------
# 1. GS1 parsing and check digit
# ---------------------------------------------------------------------------

def gs1_check_digit(body: str) -> int:
    """GS1 mod-10 check digit for the digits that come BEFORE the check digit.

    Starting from the right-most data digit, multiply by 3, 1, 3, 1 ... and sum.
    The check digit is whatever brings the sum up to the next multiple of 10.
    """
    total = 0
    for i, ch in enumerate(reversed(body)):
        total += int(ch) * (3 if i % 2 == 0 else 1)
    return (10 - total % 10) % 10


def gtin_is_valid(gtin: str) -> bool:
    """True if `gtin` is all digits and its last digit is the correct GS1 check digit."""
    if not gtin or not gtin.isdigit() or len(gtin) < 8:
        return False
    return gs1_check_digit(gtin[:-1]) == int(gtin[-1])


def _gs1_date(yymmdd: str):
    """Convert a GS1 YYMMDD date to YYYY-MM-DD. Day 00 means 'last day of the month'.
    Returns None if it is not a real date (e.g. a misread digit)."""
    if not re.fullmatch(r"\d{6}", yymmdd or ""):
        return None
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    year = 2000 + yy
    if not 1 <= mm <= 12:
        return None
    last_day = calendar.monthrange(year, mm)[1]
    if dd == 0:
        dd = last_day
    if not 1 <= dd <= last_day:
        return None
    return f"{year:04d}-{mm:02d}-{dd:02d}"


def parse_gs1(udi_text):
    """Split a GS1 UDI string written with bracketed application identifiers.

    Returns a dict:
      gtin, gtin_check_ok (True/False/None), expiry, production_date, lot, serial,
      expiry_raw, errors (list of problems found), recognised (True if an (01) GTIN was found)
    """
    result = {
        "raw": udi_text, "recognised": False,
        "gtin": None, "gtin_check_ok": None,
        "expiry": None, "expiry_raw": None, "production_date": None,
        "lot": None, "serial": None, "errors": [],
    }
    if not udi_text:
        return result

    compact = re.sub(r"\s+", "", str(udi_text))
    pairs = re.findall(r"\((\d{2,4})\)([^()]*)", compact)
    elements = {}
    for ai, value in pairs:
        elements.setdefault(ai, value)          # first occurrence wins

    gtin = elements.get("01")
    if not gtin:
        return result
    result["recognised"] = True

    if not gtin.isdigit() or len(gtin) != 14:
        result["gtin"] = gtin
        result["gtin_check_ok"] = False
        result["errors"].append(f"GTIN should be 14 digits, found {len(gtin)} characters")
    else:
        result["gtin"] = gtin
        result["gtin_check_ok"] = gtin_is_valid(gtin)
        if not result["gtin_check_ok"]:
            result["errors"].append("GTIN check digit is wrong")

    if "17" in elements:
        result["expiry_raw"] = elements["17"]
        result["expiry"] = _gs1_date(elements["17"])
        if result["expiry"] is None:
            result["errors"].append(f"Expiry (17) '{elements['17']}' is not a valid date")
    if "11" in elements:
        result["production_date"] = _gs1_date(elements["11"])
    if "10" in elements:
        result["lot"] = elements["10"] or None
    if "21" in elements:
        result["serial"] = elements["21"] or None
    return result


# ---------------------------------------------------------------------------
# 2. GUDID lookup
# ---------------------------------------------------------------------------

_cache = {}     # di -> ("found", device) or ("not_found", None). Failures are never cached.


def _candidate_dis(gtin: str):
    """GUDID stores the DI as the labeler submitted it, so try the 14-digit GTIN first,
    then the same number without leading zeros (13 and 12 digits)."""
    out = [gtin]
    stripped = gtin
    while stripped.startswith("0") and len(stripped) > 12:
        stripped = stripped[1:]
        out.append(stripped)
    return out


def _fetch_di(di: str):
    """One GUDID request. Returns ('found', device_dict) | ('not_found', None) | ('unavailable', None)."""
    if di in _cache:
        return _cache[di]
    url = f"{GUDID_LOOKUP_URL}?{urllib.parse.urlencode({'di': di})}"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "MedLabelVerify/1.0"})
        with urllib.request.urlopen(req, timeout=GUDID_TIMEOUT_SECONDS) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            _cache[di] = ("not_found", None)
            return _cache[di]
        logger.warning("GUDID returned HTTP %s for di=%s", e.code, di)
        return ("unavailable", None)
    except Exception as e:                       # timeout, DNS, TLS, bad JSON ...
        logger.warning("GUDID lookup failed for di=%s: %s", di, e)
        return ("unavailable", None)

    device = (data.get("gudid") or {}).get("device") if isinstance(data, dict) else None
    if not device:
        _cache[di] = ("not_found", None)
    else:
        _cache[di] = ("found", device)
    return _cache[di]


def lookup_gudid(gtin: str):
    """Look a GTIN up in GUDID. Returns (state, device) where state is
    'found', 'not_found' or 'unavailable'."""
    for di in _candidate_dis(gtin):
        state, device = _fetch_di(di)
        if state in ("found", "unavailable"):
            return state, device
    return "not_found", None


# ---------------------------------------------------------------------------
# 3. Comparing GUDID names with the label
# ---------------------------------------------------------------------------

_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "llc", "lp",
    "plc", "gmbh", "ag", "sa", "bv", "pvt", "private", "usa", "us", "the", "and", "of",
}


def _tokens(text):
    return [t for t in re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split() if t]


def _significant(name):
    return [t for t in _tokens(name) if t not in _SUFFIXES and len(t) > 1]


def name_appears(name, haystack_text):
    """True if (most of) the significant words of `name` appear in the label text.
    Tolerant of OCR noise: a word counts if it matches a label word at >= 85% similarity."""
    words = _significant(name)
    if not words:
        return False
    label_words = set(_tokens(haystack_text))
    if not label_words:
        return False
    hits = 0
    for w in words:
        if w in label_words or any(
            abs(len(w) - len(lw)) <= 2 and SequenceMatcher(None, w, lw).ratio() >= 0.85
            for lw in label_words
        ):
            hits += 1
    return hits >= max(1, math.ceil(0.6 * len(words)))


# ---------------------------------------------------------------------------
# 4. Putting it together
# ---------------------------------------------------------------------------

def _gudid_summary(device):
    if not device:
        return None
    return {
        "brandName": device.get("brandName"),
        "companyName": device.get("companyName"),
        "versionModelNumber": device.get("versionModelNumber"),
        "catalogNumber": device.get("catalogNumber"),
        "deviceDescription": device.get("deviceDescription"),
    }


def _parts_summary(parts):
    summary = {k: parts.get(k) for k in ("gtin", "gtin_check_ok", "expiry", "production_date", "lot", "serial")}
    summary["errors"] = list(parts.get("errors") or [])
    return summary


def check_udi(udi_text, fields=None, raw_text=None):
    """Verify the UDI on a label. `fields` are the parsed label fields, `raw_text` the OCR text."""
    fields = fields or {}
    if not udi_text or not str(udi_text).strip():
        return {"status": "no_udi", "message": "No UDI was found on this label.", "parts": None, "gudid": None}

    parts = parse_gs1(udi_text)
    summary = _parts_summary(parts)

    if not parts["recognised"]:
        return {"status": "unparsed",
                "message": "A UDI was found but it is not in a GS1 format that can be split into parts.",
                "parts": summary, "gudid": None}

    if parts["gtin_check_ok"] is False:
        return {"status": "invalid_check_digit",
                "message": "The GTIN check digit does not validate, so this number was probably misread "
                           "by the OCR (or is wrong on the label). It was not looked up.",
                "parts": summary, "gudid": None}

    state, device = lookup_gudid(parts["gtin"])
    if state == "unavailable":
        return {"status": "unavailable",
                "message": "The FDA GUDID service could not be reached, so the UDI was not verified.",
                "parts": summary, "gudid": None}
    if state == "not_found":
        return {"status": "not_found",
                "message": "Not found in FDA GUDID. This is normal for devices sold outside the US.",
                "parts": summary, "gudid": None}

    gudid = _gudid_summary(device)
    haystack = " ".join(str(x) for x in (fields.get("Manufacturer"), fields.get("Device Name"), raw_text) if x)
    company_ok = name_appears(gudid["companyName"], haystack)
    brand_ok = name_appears(gudid["brandName"], haystack)

    if company_ok or brand_ok:
        what = " and ".join(n for n, ok in (("company", company_ok), ("brand", brand_ok)) if ok)
        return {"status": "verified",
                "message": f"Found in FDA GUDID as {gudid['brandName']} by {gudid['companyName']}; "
                           f"the {what} name appears on the label.",
                "parts": summary, "gudid": gudid}

    if len(_tokens(haystack)) < 8:
        return {"status": "found_unchecked",
                "message": f"Found in FDA GUDID as {gudid['brandName']} by {gudid['companyName']}, "
                           "but too little label text was read to compare the names.",
                "parts": summary, "gudid": gudid}

    return {"status": "mismatch",
            "message": f"FDA GUDID lists this UDI as {gudid['brandName']} by {gudid['companyName']}, "
                       "but neither name was found in the label text. Check the label by hand.",
            "parts": summary, "gudid": gudid}


async def check_udi_async(udi_text, fields=None, raw_text=None):
    """Run check_udi in a worker thread so the network call never blocks the API.
    Never raises: any unexpected error becomes an 'unavailable' result."""
    try:
        return await asyncio.to_thread(check_udi, udi_text, fields, raw_text)
    except Exception as e:                           # pragma: no cover - safety net
        logger.exception("UDI check failed")
        return {"status": "unavailable", "message": f"UDI check failed: {e}", "parts": None, "gudid": None}


if __name__ == "__main__":
    text = sys.argv[1] if len(sys.argv) > 1 else "(01)08717648200274(17)141120(10)7654321D(21)10"
    print("PARTS:", json.dumps(parse_gs1(text), indent=2))
    print("CHECK:", json.dumps(check_udi(text, {}, ""), indent=2))