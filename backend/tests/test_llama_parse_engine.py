"""LlamaParse engine tests. The network and the llama_cloud SDK are replaced by fakes."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import llama_parse_engine as lp
import main

LABEL = "Manufacturer: Acme Medical Ltd\nLOT 12345\n[SYMBOL: sterile]\n[SYMBOL: temperature limit] -20°C - 60°C\n"


def result(pages=("Page one text",), credits=3.0, failed=0):
    items = [SimpleNamespace(markdown=t, page_number=i + 1, success=True) for i, t in enumerate(pages)]
    items += [SimpleNamespace(error="boom", page_number=99, success=False) for _ in range(failed)]
    job = SimpleNamespace(usage=SimpleNamespace(credits=credits))
    return SimpleNamespace(markdown=SimpleNamespace(pages=items), job=job)


class FakeClient:
    def __init__(self, reply=None, error=None):
        self.calls, self.reply, self.error = [], reply, error
        self.parsing = SimpleNamespace(parse=self._parse)

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("LLAMA_CLOUD_API_KEY", "test-key")
    monkeypatch.delenv("LLAMAPARSE_TIER", raising=False)
    monkeypatch.setattr(lp, "SDK_OK", True)
    lp.clear_cache()
    yield
    lp.clear_cache()


def use(monkeypatch, fake):
    monkeypatch.setattr(lp, "_client", lambda: fake)
    return fake


def error(name, status=None):
    return type(name, (Exception,), {"status_code": status})("x")


def test_parse_returns_text_pages_and_credits(monkeypatch):
    fake = use(monkeypatch, FakeClient(result(("A", "B"), credits=6.0)))
    out = lp.parse(b"img", "l.png", "image/png", tier="cost_effective")
    assert out["ok"] and out["text"] == "A\n\nB" and out["pages"] == 2
    assert out["credits"] == 6.0 and not out["credits_estimated"] and out["tier"] == "cost_effective"
    assert fake.calls[0]["expand"] == ["markdown"] and fake.calls[0]["version"] == "latest"


def test_credits_are_estimated_when_billing_is_not_recorded_yet(monkeypatch):
    use(monkeypatch, FakeClient(result(("A", "B"), credits=None)))
    out = lp.parse(b"img", "l.png", "image/png", tier="agentic")
    assert out["credits"] == 20 and out["credits_estimated"]          # 10 credits x 2 pages


def test_photo_correction_only_for_images(monkeypatch):
    fake = use(monkeypatch, FakeClient(result()))
    lp.parse(b"img", "l.png", "image/png")
    lp.parse(b"pdf", "l.pdf", "application/pdf")
    assert fake.calls[0]["input_options"] == {"image": {"camera_photo_correction": True}}
    assert "input_options" not in fake.calls[1]


def test_symbol_prompt_only_for_agentic_tiers(monkeypatch):
    fake = use(monkeypatch, FakeClient(result()))
    lp.parse(b"a", "a.png", "image/png", tier="cost_effective")
    lp.parse(b"b", "b.png", "image/png", tier="agentic")
    assert "agentic_options" not in fake.calls[0]
    assert "ISO 15223-1" in fake.calls[1]["agentic_options"]["custom_prompt"]


def test_same_file_and_tier_is_not_parsed_twice(monkeypatch):
    fake = use(monkeypatch, FakeClient(result()))
    lp.parse(b"img", "l.png", "image/png", tier="cost_effective", sha256="abc")
    again = lp.parse(b"img", "l.png", "image/png", tier="cost_effective", sha256="abc")
    assert len(fake.calls) == 1 and again["cached"]
    lp.parse(b"img", "l.png", "image/png", tier="agentic", sha256="abc")
    assert len(fake.calls) == 2


def test_default_tier_is_agentic(monkeypatch):
    monkeypatch.delenv("LLAMAPARSE_TIER", raising=False)
    assert lp.configured_tier() == "agentic"


def test_tier_from_the_environment(monkeypatch):
    monkeypatch.setenv("LLAMAPARSE_TIER", "fast")
    fake = use(monkeypatch, FakeClient(result()))
    assert lp.parse(b"i", "l.png", "image/png")["tier"] == "fast"
    monkeypatch.setenv("LLAMAPARSE_TIER", "nonsense")
    assert lp.configured_tier() == "agentic"
    assert fake.calls


@pytest.mark.parametrize("name,status,expected", [
    ("AuthenticationError", 401, "auth_failed"), ("RateLimitError", 429, "rate_limited"),
    ("APIStatusError", 402, "out_of_credits"), ("PollingTimeoutError", None, "timeout"),
    ("APIConnectionError", None, "network_error"), ("InternalServerError", 500, "http_500"),
])
def test_errors_become_short_codes_and_never_raise(monkeypatch, name, status, expected):
    use(monkeypatch, FakeClient(error=error(name, status)))
    out = lp.parse(b"img", "l.png", "image/png")
    assert not out["ok"] and out["error"] == expected and out["text"] == ""


def test_no_key_or_no_sdk(monkeypatch):
    monkeypatch.delenv("LLAMA_CLOUD_API_KEY")
    assert lp.parse(b"i", "l.png", "image/png")["error"] == "no_api_key" and not lp.is_available()
    monkeypatch.setenv("LLAMA_CLOUD_API_KEY", "k")
    monkeypatch.setattr(lp, "SDK_OK", False)
    assert lp.parse(b"i", "l.png", "image/png")["error"] == "sdk_missing"


def test_empty_result_is_a_failure(monkeypatch):
    use(monkeypatch, FakeClient(result(("   ",))))
    assert lp.parse(b"i", "l.png", "image/png")["error"] == "empty_text"


def test_failed_page_keeps_the_good_pages(monkeypatch):
    use(monkeypatch, FakeClient(result(("Good page",), failed=1)))
    out = lp.parse(b"i", "l.pdf", "application/pdf")
    assert out["ok"] and out["text"] == "Good page" and out["error"] == "1_pages_failed"


def test_symbols_are_found_in_the_parsed_text():
    keys = {s["key"]: s for s in lp.detect_symbols(LABEL)}
    assert {"manufacturer", "sterile", "temperature_limit", "batch_code"} <= set(keys)
    assert keys["sterile"]["named_by_parser"] is True
    assert keys["temperature_limit"]["evidence"].endswith("-20°C - 60°C")
    assert "keep_dry" not in keys


def test_symbols_by_caption_and_no_false_alarms():
    keys = {s["key"] for s in lp.detect_symbols("Do not reuse. Sterilized using irradiation. CE 0086")}
    assert {"single_use", "sterile", "ce_mark"} <= keys
    assert lp.detect_symbols("nothing relevant here") == []
    assert lp.detect_symbols("") == []


# ---------------------------------------------------------------- the /upload endpoint
@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "TESSERACT TEXT LOT 9")
    monkeypatch.setattr(main.ocr_engine, "parse_fields", lambda t: {"Lot Number": "9"})
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("PARALLEL_API_KEY", raising=False)
    with TestClient(main.app) as c:
        yield c


def post(client, query=""):
    return client.post("/upload?engine=llamaparse" + query, files={"file": ("l.png", b"x", "image/png")})


def test_upload_with_llamaparse_uses_its_text(client, monkeypatch):
    use(monkeypatch, FakeClient(result((LABEL,), credits=10.0)))
    body = post(client, "&tier=agentic").json()
    ocr = body["engine"]["ocr"]
    assert ocr["source"] == "llamaparse" and ocr["tier"] == "agentic" and ocr["credits"] == 10.0
    assert body["engine"]["requested"] == "llamaparse"
    assert body["raw_text"] == LABEL
    assert {s["key"] for s in body["symbols"]} >= {"sterile", "temperature_limit"}


def test_upload_falls_back_to_tesseract_when_llamaparse_fails(client, monkeypatch):
    use(monkeypatch, FakeClient(error=error("RateLimitError", 429)))
    body = post(client).json()
    assert body["engine"]["ocr"]["source"] == "tesseract"
    assert "rate_limited" in body["engine"]["ocr"]["note"]
    assert body["raw_text"].startswith("TESSERACT") and body["symbols"] == []
    assert body["extracted_fields"]["Lot Number"] == "9"


def test_other_engines_do_not_touch_llamaparse(client, monkeypatch):
    fake = use(monkeypatch, FakeClient(result()))
    body = client.post("/upload?engine=regex", files={"file": ("l.png", b"x", "image/png")}).json()
    assert fake.calls == [] and body["engine"]["ocr"]["source"] == "tesseract"


def test_invalid_tier_is_rejected(client):
    assert post(client, "&tier=platinum").status_code == 422


def test_upload_default_engine_follows_setup(client, monkeypatch):
    import main
    monkeypatch.setattr(main.llama_parse_engine, "is_available", lambda: False)
    body = client.post("/upload", files={"file": ("a.png", b"not an image", "image/png")}).json()
    assert body["engine"]["requested"] == "hybrid"
    monkeypatch.setattr(main.llama_parse_engine, "is_available", lambda: True)
    monkeypatch.setattr(main.llama_parse_engine, "parse",
                        lambda *a, **k: {"ok": False, "text": "", "pages": 0, "tier": "agentic", "seconds": 0,
                                         "credits": None, "credits_estimated": False, "error": "no_api_key", "cached": False})
    body = client.post("/upload", files={"file": ("a.png", b"not an image", "image/png")}).json()
    assert body["engine"]["requested"] == "llamaparse"


def test_two_simultaneous_requests_for_one_file_parse_once(monkeypatch):
    import threading, time as _t

    class Slow(FakeClient):
        def _parse(self, **kw):
            _t.sleep(0.2)
            return super()._parse(**kw)

    fake = use(monkeypatch, Slow(result()))
    outs = []
    threads = [threading.Thread(target=lambda: outs.append(lp.parse(b"i", "l.png", "image/png", sha256="same")))
               for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(fake.calls) == 1 and len(outs) == 2 and all(o["ok"] for o in outs)


def test_md_inside_a_licence_number_is_not_the_medical_device_symbol():
    names = [s["name"] for s in lp.detect_symbols("M.L - MFG/MD/2023/000105")]
    assert "Medical device" not in names
    names = [s["name"] for s in lp.detect_symbols("CE MD IP21")]
    assert "Medical device" in names