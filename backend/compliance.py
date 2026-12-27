"""
compliance.py — Country-specific label requirements and compliance scoring
Required items follow the verified rules in rules.json (see ITEM_RULES).
"""

import re

# ---------------------------------------------------------------------------
# Required items per country — each one is backed by a rule in rules.json
# ---------------------------------------------------------------------------
COUNTRY_RULES = {
    "USA": [
        "Device Name",
        "Manufacturer",
        "UDI",
        "Rx Only",
        "FDA-compliant labeling",
    ],
    "UK": [
        "Manufacturer",
        "Lot Number",
        "Expiry Date",
        "UKCA or CE marking",
        "UK Responsible Person",
    ],
    "India": [
        "Device Name",
        "Manufacturer",
        "Lot Number",
        "Expiry Date",
        "Warnings",
        "Manufacturing or import licence no.",
    ],
    "Japan": [
        "Device Name",
        "Lot Number",
        "Expiry Date",
        "MAH",
        "Japanese-language label",
    ],
}

# Every item above is backed by a rule in rules.json (verified source). The tests check this map,
# so a "missing" item in the score always has a rule, a reason and a source behind it.
ITEM_RULES = {
    "USA": {"Device Name": "usa-device-name", "Manufacturer": "usa-manufacturer", "UDI": "usa-udi",
            "Rx Only": "usa-rx-only", "FDA-compliant labeling": "usa-english"},
    "UK": {"Manufacturer": "uk-manufacturer", "Lot Number": "uk-lot-expiry", "Expiry Date": "uk-lot-expiry",
           "UKCA or CE marking": "uk-marking", "UK Responsible Person": "uk-rp"},
    "India": {"Device Name": "india-device-name", "Manufacturer": "in-manufacturer", "Lot Number": "in-lot",
              "Expiry Date": "in-dates", "Warnings": "in-warnings",
              "Manufacturing or import licence no.": "in-licence"},
    "Japan": {"Device Name": "jp-name", "Lot Number": "jp-lot", "Expiry Date": "jp-expiry",
              "MAH": "jp-mah", "Japanese-language label": "jp-language"},
}

# A device's own list (database) can name items the law does not require on the label.
# UDI is not a label requirement in the UK (UK MDR 2002) or India (MDR 2017) today.
NOT_A_LABEL_RULE = {"UK": {"UDI"}, "India": {"UDI"}}

# ---------------------------------------------------------------------------
# Field aliases — map OCR-extracted keys → compliance rule keys
# ---------------------------------------------------------------------------
FIELD_ALIASES = {
    # OCR key                  → compliance rule key
    "License Numbers":         ["Manufacturing License No.", "Import License No.", "Manufacturing or import licence no."],
    "UKCA Mark":               ["UKCA marking", "UKCA or CE marking"],
    "CE Mark":                 ["UKCA or CE marking"],
    "MAH":                     ["MAH"],
    "UK Responsible Person":   ["UK Responsible Person"],
    "Rx Only":                 ["Rx Only"],
    "UDI":                     ["UDI"],
    # "FDA-compliant labeling" and "Japanese-language label" are NOT guessed from other fields:
    # see MANUAL_CHECK_FIELDS below (a person checks them by eye).
}

# ---------------------------------------------------------------------------
# Requirements the app cannot verify from OCR text yet. They are reported under
# "manual_check" instead of being guessed as found/missing.
# ---------------------------------------------------------------------------
MANUAL_CHECK_FIELDS = {"FDA-compliant labeling", "Japanese-language label"}

# ---------------------------------------------------------------------------
# Per-device rules (the device table uses its own wording). A rule name found here is
# checked against the matching extracted field. Any other rule name (Model Number,
# Intended Use, symbols, "FDA labeling" ...) cannot be read from the label yet, so it is
# reported under "manual_check" instead of being guessed.
# ---------------------------------------------------------------------------
DEVICE_RULE_TO_FIELD = {
    "Device Name": "Device Name", "Product Name": "Device Name",
    "Manufacturer": "Manufacturer",
    "UDI": "UDI",
    "Lot Number": "Lot Number",
    "Expiry Date": "Expiry Date",
    "Warnings": "Warnings", "Safety Warnings": "Warnings", "MRI Safety Warnings": "Warnings",
    "Storage Conditions": "Storage Conditions",
    "MAH": "MAH",
    "UK Responsible Person": "UK Responsible Person",
    "UKCA": "UKCA Mark", "UKCA marking": "UKCA Mark",
    "UKCA or CE marking": "UKCA or CE marking",
    "Rx Only": "Rx Only",
    "License Numbers": "License Numbers",
    "Manufacturing License No.": "Manufacturing License No.",
    "Import License No.": "Import License No.",
    "Manufacturing or import licence no.": "License Numbers",   # rule in-licence: either kind is enough
}

# ---------------------------------------------------------------------------
# Country metadata
# ---------------------------------------------------------------------------
COUNTRY_META = {
    "USA":   {"flag": "🇺🇸", "full_name": "United States"},
    "UK":    {"flag": "🇬🇧", "full_name": "United Kingdom"},
    "India": {"flag": "🇮🇳", "full_name": "India"},
    "Japan": {"flag": "🇯🇵", "full_name": "Japan"},
}


def _licence_kinds(lic: str):
    """Return (is_manufacturing, is_import) for a licence string. (False, False) = unknown."""
    u = (lic or "").upper()
    mfg = bool(re.search(r"\bMFG\b|MFG/|MANUFACTUR|\bM\.?L\b", u))
    imp = bool(re.search(r"\bIMP\b|IMP/|IMPORT", u))
    return mfg, imp


def _resolve_fields(extracted_fields: dict) -> dict:
    """
    Expand extracted OCR fields into the compliance rule keys they genuinely satisfy.
    'UKCA Mark' satisfies 'UKCA marking'. A licence number satisfies ONLY the kind of
    licence it is (manufacturing or import). Nothing is inferred from unrelated fields.
    """
    resolved = dict(extracted_fields)  # start with original

    lic = extracted_fields.get("License Numbers")
    if lic and lic.strip():
        mfg, imp = _licence_kinds(lic)
        if mfg:
            resolved["Manufacturing License No."] = lic
        if imp:
            resolved["Import License No."] = lic

    ukca = extracted_fields.get("UKCA Mark")
    ce = extracted_fields.get("CE Mark")
    if ukca and ukca.strip():
        resolved["UKCA marking"] = ukca
        resolved["UKCA or CE marking"] = ukca
    elif ce and ce.strip():
        # MHRA: a CE marking is accepted in Great Britain for a limited time (see rules.json, uk-marking)
        resolved["UKCA or CE marking"] = ce

    return resolved


def _not_required(extracted_fields: dict, country: str) -> set:
    """Requirements that do not apply to this label. MHRA: a CE-only device (no UKCA mark) does not
    need a UK Responsible Person on its label."""
    ukca = (extracted_fields.get("UKCA Mark") or "").strip()
    ce = (extracted_fields.get("CE Mark") or "").strip()
    if country == "UK" and ce and not ukca:
        return {"UK Responsible Person"}
    return set()


def _manual_fields(extracted_fields: dict) -> set:
    """Rule keys that need a human check for this label."""
    manual = set(MANUAL_CHECK_FIELDS)
    lic = extracted_fields.get("License Numbers")
    if lic and lic.strip() and _licence_kinds(lic) == (False, False):
        # We found a licence number but cannot tell which kind it is.
        manual |= {"Manufacturing License No.", "Import License No."}
    return manual


def score_compliance(extracted_fields: dict, country: str, required=None) -> dict:
    """
    Compare extracted OCR fields against a country's requirements.

    `required` overrides the country's generic list (used for per-device rules).

    Requirements that cannot be machine-checked are listed in "manual_check" and are
    shown separately; they count as NOT found in the percentage until a person confirms them.

    Returns:
        {
          "country", "flag", "full_name",
          "required": list[str],       # every requirement for the country
          "found": list[str],
          "missing": list[str],
          "manual_check": list[str],   # needs a human check
          "not_required": list[str],   # does not apply to this label (e.g. UK RP on a CE-only device)
          "percentage": float,         # found / (required - not_required)  (manual items count as not found)
          "passed": bool,              # all automatically checkable fields found
        }
    """
    resolved = _resolve_fields(extracted_fields)
    manual_set = _manual_fields(extracted_fields)
    not_required_set = _not_required(extracted_fields, country)
    required = list(required) if required is not None else COUNTRY_RULES.get(country, [])
    required = [f for f in required if f not in NOT_A_LABEL_RULE.get(country, ())]
    found, missing, manual, not_required = [], [], [], []

    for field in required:
        val = resolved.get(DEVICE_RULE_TO_FIELD.get(field, field))
        if field in not_required_set:
            not_required.append(field)
        elif field in manual_set or field not in DEVICE_RULE_TO_FIELD:
            manual.append(field)
        elif val and str(val).strip():
            found.append(field)
        else:
            missing.append(field)

    # Manual-check items are NOT removed from the total: they are not proven yet, so they
    # count as "not found". This keeps countries comparable (otherwise a country with more
    # manual items would look better).
    total = len(required) - len(not_required)
    checkable = total - len(manual)
    percentage = round((len(found) / total) * 100, 1) if total else 0.0

    return {
        "country": country,
        "flag": COUNTRY_META[country]["flag"],
        "full_name": COUNTRY_META[country]["full_name"],
        "required": required,
        "found": found,
        "missing": missing,
        "manual_check": manual,
        "not_required": not_required,        # do not apply to this label; left out of the percentage
        "percentage": percentage,
        "passed": checkable > 0 and not missing,
    }


def score_all_countries(extracted_fields: dict, rules: dict = None) -> dict:
    """Score compliance for all four countries.

    `rules` = {country: [required fields]} from a chosen device; missing countries fall
    back to the generic list."""
    rules = rules or {}
    return {country: score_compliance(extracted_fields, country, rules.get(country))
            for country in COUNTRY_RULES}


def best_match(scores: dict, extracted_fields: dict = None, raw_text: str = None) -> str:
    """Priority rules first; if no rule has any signal, fall back to the highest score."""
    if extracted_fields:
        priority = classify_country_priority(extracted_fields, raw_text)
        if priority:
            return priority
    return max(scores, key=lambda c: scores[c]["percentage"])


def classify_country_priority(extracted_fields: dict, raw_text: str = None):
    """Returns None when the label carries no country signal."""
    f = extracted_fields
    if f.get("UKCA Mark"):
        return "UK"
    if f.get("UK Responsible Person"):
        return "UK"
    manufacturer = str(f.get("Manufacturer") or "").upper()
    if f.get("MAH") or "JAPAN" in manufacturer or _has_japanese(raw_text):
        return "Japan"
    lic = str(f.get("License Numbers") or "")
    if any(x in lic.upper() for x in ["CDSCO", "MFG", "IMP", "MDL", "MRP"]):
        return "India"
    if f.get("Rx Only"):
        return "USA"
    if raw_text and re.search(r"\bJapan\b", raw_text, re.IGNORECASE):
        return "Japan"
    return None


def _has_japanese(raw_text):
    import ocr_engine
    return ocr_engine.has_japanese_text(raw_text or "")