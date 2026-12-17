"""Label rules per country (rules.json) and plain-English explanations for failed rules.

Each rule in rules.json has: id, title, field (an extracted field name, a list of names where any one
satisfies the rule, or "manual" when it cannot be read from the text), severity (critical / major /
minor), why, how_to_fix and a source. The "why" and "how_to_fix" texts are written in the file; this
module only picks them, so an explanation never says more than the rule does.

evaluate(fields) returns {country: [rule result, ...]} where each result has status
"pass", "fail", "manual" or "not_required".
"""
import json
import os

RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")
SEVERITIES = ("critical", "major", "minor")
_ORDER = {"fail": 0, "manual": 1, "not_required": 2, "pass": 3}
_cache = None


def load_rules() -> dict:
    """The rules, without the _about note. Cached after the first read."""
    global _cache
    if _cache is None:
        with open(RULES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        _cache = {k: v for k, v in data.items() if not k.startswith("_")}
    return _cache


def about() -> str:
    with open(RULES_FILE, encoding="utf-8") as fh:
        return json.load(fh).get("_about", "")


def _present(fields: dict, name: str) -> bool:
    value = fields.get(name)
    return bool(isinstance(value, str) and value.strip())


def _status(rule: dict, fields: dict) -> str:
    field = rule["field"]
    if field == "manual":
        return "manual"
    skip = rule.get("skip_if")
    if skip and all(_present(fields, n) for n in skip.get("has", [])) \
            and not any(_present(fields, n) for n in skip.get("lacks", [])):
        return "not_required"
    names = field if isinstance(field, list) else [field]
    return "pass" if any(_present(fields, n) for n in names) else "fail"


def evaluate(fields: dict) -> dict:
    out = {}
    for country, rules in load_rules().items():
        results = []
        for rule in rules:
            results.append({
                "id": rule["id"], "title": rule["title"], "field": rule["field"],
                "severity": rule["severity"], "status": _status(rule, fields),
                "condition": rule.get("condition"),
                "why": rule["why"], "how_to_fix": rule["how_to_fix"], "source": rule["source"],
            })
        results.sort(key=lambda r: (_ORDER[r["status"]], SEVERITIES.index(r["severity"])))
        out[country] = results
    return out