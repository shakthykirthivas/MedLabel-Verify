import pytest

import ai_extractor
import ask_regulations as ar
import updates


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    ar._cache.clear()
    ar._calls.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    yield
    ar._cache.clear()
    ar._calls.clear()


def fake(monkeypatch, reply):
    seen = {}

    def f(system, user, timeout=40.0):
        seen["system"], seen["user"] = system, user
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(updates, "_gemini_json", f)
    return seen


def test_context_contains_every_rule_and_flags_unconfirmed_sources():
    ctx = ar.build_context()
    for rid in ar.all_rules():
        assert f"[{rid}]" in ctx
    assert "jp-number" in ctx and "NOT confirmed" in ctx


def test_answer_sources_come_from_rules_json_not_from_the_ai(monkeypatch):
    seen = fake(monkeypatch, {"answer": "Rx only is needed in the USA.", "rule_ids": ["usa-rx-only", "made-up-id", 5, "usa-rx-only"]})
    res = ar.ask("Do I need Rx only on a US label?")
    assert res["answer"].startswith("Rx only") and res["cached"] is False
    assert [s["id"] for s in res["sources"]] == ["usa-rx-only"]
    assert res["sources"][0]["url"].startswith("https://www.ecfr.gov") and res["sources"][0]["confirmed"] is True
    assert "QUESTION: Do I need Rx only on a US label?" in seen["user"] and "RULES (the authority" in seen["system"]
    assert res["sources"][0]["kind"] == "rule" and res["general"] is False


def test_repeat_question_is_cached(monkeypatch):
    fake(monkeypatch, {"answer": "Yes.", "rule_ids": []})
    ar.ask("Is UDI needed?")
    fake(monkeypatch, RuntimeError("must not be called"))
    res = ar.ask("  is UDI   needed? ")
    assert res["cached"] is True and res["answer"] == "Yes."


def test_question_length_is_checked(monkeypatch):
    fake(monkeypatch, RuntimeError("must not be called"))
    assert ar.ask("")["error"] == "too_short"
    assert ar.ask("x" * 301)["error"] == "too_long"


def test_no_key_and_ai_failures_are_reported(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    assert ar.ask("What is UDI?")["error"] == "ai_unavailable"
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    fake(monkeypatch, ai_extractor.AIError("rate_limited"))
    assert ar.ask("What is UDI?")["error"] == "rate_limited"
    fake(monkeypatch, {"answer": "  "})
    assert ar.ask("Another question here")["error"] == "bad_answer"


def test_rate_limit(monkeypatch):
    fake(monkeypatch, {"answer": "ok", "rule_ids": []})
    for i in range(ar.RATE_LIMIT):
        assert "answer" in ar.ask(f"question number {i}")
    assert ar.ask("one more question")["error"] == "busy"


def test_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    import main
    fake(monkeypatch, {"answer": "Lot numbers are needed.", "rule_ids": ["in-lot"]})
    with TestClient(main.app) as client:
        body = client.post("/ask", json={"question": "Is a lot number needed in India?"}).json()
        assert body["answer"] == "Lot numbers are needed." and body["sources"][0]["country"] == "India"
        assert client.post("/ask", json={"question": 5}).json()["error"] == "too_short"


def test_context_includes_the_page_overview_and_latest_updates(monkeypatch):
    updates._cache["data"] = {"items": [{"source": "MHRA", "title": "Field Safety Notices", "date": "2026-12-15",
                                         "summary": "A list of notices.", "url": "https://www.gov.uk/x"}]}
    try:
        seen = fake(monkeypatch, {"answer": "ok", "rule_ids": []})
        ar.ask("What does MHRA do?")
    finally:
        updates._cache["data"] = None
    user = seen["user"]
    assert "Medicines and Healthcare products Regulatory Agency" in user and "Pharmaceuticals and Medical Devices Agency" in user
    assert "Comparison table" in user and "1. [MHRA] 2026-12-15: Field Safety Notices" in user
    assert "PAGE" in user and "UPDATES" in user and "RULES" in user


def test_page_and_update_sources_are_checked_and_general_flag_is_kept(monkeypatch):
    updates._cache["data"] = {"items": [{"source": "PMDA", "title": "Review report", "date": "2026-12-18",
                                         "summary": "s", "url": "https://www.pmda.go.jp/a"}]}
    try:
        fake(monkeypatch, {"answer": "PMDA is Japan's agency.", "rule_ids": [], "page_ids": ["Japan", "France", 3],
                           "update_ids": [1, 2, True, "x"], "general": True})
        res = ar.ask("What is PMDA?")
    finally:
        updates._cache["data"] = None
    assert res["general"] is True
    assert [(s["kind"], s["id"]) for s in res["sources"]] == [("page", "page-Japan"), ("update", "update-1")]
    assert res["sources"][1]["url"] == "https://www.pmda.go.jp/a"


def test_page_info_file_has_four_regulators():
    info = ar.page_info()
    assert [r["authority"] for r in info["regulators"]] == ["FDA", "MHRA", "CDSCO", "PMDA"]
    assert len(info["matrix"]) == 8 and len(info["comparison"]) == 4