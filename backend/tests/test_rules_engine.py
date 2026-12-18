import json

import pytest
from fastapi.testclient import TestClient

import main
import rules_engine as re_


def test_every_country_has_five_or_six_complete_rules():
    rules = re_.load_rules()
    assert set(rules) == {"USA", "UK", "India", "Japan"}
    for country, items in rules.items():
        assert 5 <= len(items) <= 6, country
        ids = [r["id"] for r in items]
        assert len(ids) == len(set(ids))
        for r in items:
            assert r["severity"] in re_.SEVERITIES
            assert r["title"] and r["why"] and r["how_to_fix"]
            assert r["source"]["url"].startswith("https://") and r["source"]["reference"]
            assert r["source"]["status"] in ("read", "not_confirmed")
            assert r["field"] == "manual" or isinstance(r["field"], (str, list))


def test_missing_field_fails_and_present_field_passes():
    out = {r["id"]: r["status"] for r in re_.evaluate({"Manufacturer": "Acme Inc."})["USA"]}
    assert out["usa-manufacturer"] == "pass" and out["usa-rx-only"] == "fail" and out["usa-udi"] == "fail"


def test_manual_rules_are_not_guessed():
    out = {r["id"]: r["status"] for r in re_.evaluate({})["USA"]}
    assert out["usa-english"] == "manual" and out["usa-prominence"] == "manual"


def test_uk_marking_accepts_ukca_or_ce():
    for fields in ({"UKCA Mark": "UKCA"}, {"CE Mark": "CE 0086"}):
        out = {r["id"]: r["status"] for r in re_.evaluate(fields)["UK"]}
        assert out["uk-marking"] == "pass"
    out = {r["id"]: r["status"] for r in re_.evaluate({})["UK"]}
    assert out["uk-marking"] == "fail"


def test_uk_responsible_person_not_required_for_ce_only():
    out = {r["id"]: r["status"] for r in re_.evaluate({"CE Mark": "CE 0086"})["UK"]}
    assert out["uk-rp"] == "not_required"
    out = {r["id"]: r["status"] for r in re_.evaluate({"CE Mark": "CE", "UKCA Mark": "UKCA"})["UK"]}
    assert out["uk-rp"] == "fail"
    out = {r["id"]: r["status"] for r in re_.evaluate({"UKCA Mark": "UKCA", "UK Responsible Person": "X Ltd"})["UK"]}
    assert out["uk-rp"] == "pass"


def test_failed_rules_come_first_most_severe_first():
    results = re_.evaluate({})["India"]
    statuses = [r["status"] for r in results]
    assert statuses == sorted(statuses, key=lambda s: re_._ORDER[s])
    fails = [r["severity"] for r in results if r["status"] == "fail"]
    assert fails == sorted(fails, key=re_.SEVERITIES.index)


def test_explanation_text_is_the_rule_text():
    raw = json.load(open(re_.RULES_FILE, encoding="utf-8"))
    by_id = {r["id"]: r for c in re_.load_rules() for r in raw[c]}
    for country, results in re_.evaluate({}).items():
        for r in results:
            assert r["why"] == by_id[r["id"]]["why"] and r["how_to_fix"] == by_id[r["id"]]["how_to_fix"]


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "Acme Medical Inc. 1 Main St\nRx only\nLOT A123")
    with TestClient(main.app) as c:
        yield c


def test_upload_returns_explanations_and_rules_endpoint(client):
    body = client.post("/upload?engine=regex", files={"file": ("a.png", b"x", "image/png")}).json()
    assert set(body["explanations"]) == {"USA", "UK", "India", "Japan"}
    assert all(r["status"] in ("pass", "fail", "manual", "not_required")
               for rules in body["explanations"].values() for r in rules)
    assert isinstance(body["confidence"], dict) and "ai_fields" not in body["engine"]
    assert set(body["confidence"].values()) <= {"high", "medium", "low"}
    got = client.get("/rules").json()
    assert set(got["rules"]) == {"USA", "UK", "India", "Japan"} and got["about"]