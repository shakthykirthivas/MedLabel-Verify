"""The saved cache: results of the paid services survive a restart of the server (memory cleared)."""
import time

import pytest

import ai_extractor as ai
import llama_parse_engine as lp
import saved_cache
from test_llama_parse_engine import FakeClient, result, use, LABEL


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("LLAMA_CLOUD_API_KEY", "test-key")
    monkeypatch.delenv("LLAMAPARSE_TIER", raising=False)
    monkeypatch.setattr(lp, "SDK_OK", True)
    for name in ("PARALLEL_API_KEY", "GEMINI_API_KEY", "AI_PROVIDER", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    lp.clear_cache()
    ai.clear_cache()
    yield
    lp.clear_cache()
    ai.clear_cache()


def test_put_get_roundtrip_and_miss():
    assert saved_cache.get("x", "k") is None
    saved_cache.put("x", "k", {"a": [1, 2], "jp": "医療機器"})
    assert saved_cache.get("x", "k") == {"a": [1, 2], "jp": "医療機器"}
    assert saved_cache.get("x", "other") is None and saved_cache.get("y", "k") is None


def test_old_entries_are_ignored(monkeypatch):
    saved_cache.put("x", "k", {"a": 1})
    monkeypatch.setattr(saved_cache, "MAX_AGE_SECONDS", -1)
    assert saved_cache.get("x", "k") is None


def test_only_newest_rows_are_kept(monkeypatch):
    monkeypatch.setattr(saved_cache, "MAX_ROWS", 3)
    for i in range(6):
        saved_cache.put("x", str(i), {"i": i})
        time.sleep(0.01)
    assert saved_cache.get("x", "0") is None and saved_cache.get("x", "5") == {"i": 5}


def test_clear():
    saved_cache.put("x", "k", {"a": 1})
    saved_cache.clear()
    assert saved_cache.get("x", "k") is None


def test_broken_database_never_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(saved_cache.database, "DB_PATH", str(tmp_path))     # a folder, not a file
    assert saved_cache.get("x", "k") is None
    saved_cache.put("x", "k", {"a": 1})          # must not raise


def test_llamaparse_result_survives_a_restart(monkeypatch):
    fake = use(monkeypatch, FakeClient(reply=result(pages=(LABEL,))))
    first = lp.parse(b"image-bytes", "l.png", "image/png", None, "abc123")
    assert first["ok"] and not first["cached"] and len(fake.calls) == 1
    lp.clear_cache()                                # "restart": memory is empty, the database file remains
    again = lp.parse(b"image-bytes", "l.png", "image/png", None, "abc123")
    assert again["ok"] and again["cached"] and again["text"] == first["text"]
    assert len(fake.calls) == 1                     # no second paid call


def test_failed_llamaparse_is_not_saved(monkeypatch):
    fake = use(monkeypatch, FakeClient(error=RuntimeError("boom")))
    assert not lp.parse(b"i", "l.png", "image/png", None, "zzz")["ok"]
    use(monkeypatch, FakeClient(reply=result(pages=("ok text",))))
    assert lp.parse(b"i", "l.png", "image/png", None, "zzz")["cached"] is False


def test_different_tier_is_not_mixed_up(monkeypatch):
    fake = use(monkeypatch, FakeClient(reply=result(pages=(LABEL,))))
    lp.parse(b"i", "l.png", "image/png", "fast", "same")
    lp.clear_cache()
    lp.parse(b"i", "l.png", "image/png", "agentic", "same")
    assert len(fake.calls) == 2


def test_ai_result_survives_a_restart(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "test-key")
    calls = []

    def fake_provider(text, timeout):
        calls.append(text)
        return '{"Device Name": "Acme Syringe", "Manufacturer": "Acme Medical Ltd"}'
    monkeypatch.setitem(ai._PROVIDERS, "parallel", fake_provider)
    text = "Acme Syringe\nManufacturer: Acme Medical Ltd\nLOT 12345"
    first = ai.extract(text)
    assert first["ok"] and not first["cached"] and len(calls) == 1
    ai.clear_cache()                                # "restart"
    again = ai.extract(text)
    assert again["ok"] and again["cached"] and again["fields"] == first["fields"]
    assert len(calls) == 1