"""AI extractor tests. The network is always mocked, so no API key is needed to run them."""
import json

import pytest
from fastapi.testclient import TestClient

import ai_extractor as ai
import main

LABEL = ("STERILE R Rx only\nMedtronic, Inc.\n710 Medtronic Parkway, Minneapolis\n"
         "LOT P00553986X  Use-by 2023-02-24\n(01)00643169862999(17)230224(10)P00553986X\nCE 0086")


def model_answer(**over):
    data = {name: None for name in ai.FIELDS}
    data.update({"Manufacturer": "Medtronic, Inc.", "Lot Number": "P00553986X",
                 "Expiry Date": "2023-02-24", "UDI": "(01)00643169862999(17)230224(10)P00553986X"})
    data.update(over)
    return json.dumps(data)


def parallel_reply(text):
    return {"output": [{"type": "web_search_call"},
                       {"type": "message", "content": [{"type": "output_text", "text": text}]}]}


def gemini_reply(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("PARALLEL_API_KEY", "GEMINI_API_KEY", "AI_PROVIDER", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ai, "RETRY_WAITS", (0, 0))
    ai.clear_cache()
    yield
    ai.clear_cache()


@pytest.fixture()
def parallel(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "test-key")
    calls = []

    def fake(url, headers, payload, timeout):
        calls.append((url, headers, payload))
        return parallel_reply(model_answer())
    monkeypatch.setattr(ai, "_post_json", fake)
    return calls


# ---------- provider choice ----------
def test_no_key_means_unavailable_not_a_crash():
    assert ai.provider() is None
    r = ai.extract(LABEL)
    assert r["ok"] is False and r["error"] == "no_api_key" and r["fields"] is None


def test_provider_choice(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert ai.provider() == "gemini"
    monkeypatch.setenv("PARALLEL_API_KEY", "p")
    assert ai.provider() == "parallel"
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    assert ai.provider() == "gemini"
    monkeypatch.delenv("GEMINI_API_KEY")
    assert ai.provider() is None                       # forced provider has no key


# ---------- the request ----------
def test_parallel_request_follows_the_documented_shape(parallel):
    r = ai.extract(LABEL)
    assert r["ok"] and r["fields"]["Manufacturer"] == "Medtronic, Inc."
    url, headers, payload = parallel[0]
    assert url == "https://api.parallel.ai/v1/responses"
    assert headers == {"x-api-key": "test-key"}
    assert payload["model"] == "parallel"
    assert payload["text"]["format"]["type"] == "json_schema"
    assert set(payload["text"]["format"]["schema"]["required"]) == set(ai.FIELDS)
    assert LABEL.splitlines()[0] in payload["input"]


def test_prompt_contains_the_required_rules():
    text = ai.build_instructions().lower()
    assert "use only this label text" in text
    assert "do not search the web" in text
    assert "return null" in text


def test_gemini_request_and_reply(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    seen = []

    def fake(url, headers, payload, timeout):
        seen.append((url, headers, payload))
        return gemini_reply(model_answer())
    monkeypatch.setattr(ai, "_post_json", fake)
    r = ai.extract(LABEL)
    assert r["ok"] and r["provider"] == "gemini" and r["fields"]["Lot Number"] == "P00553986X"
    url, headers, payload = seen[0]
    assert ":generateContent" in url and headers == {"x-goog-api-key": "g-key"}
    assert "systemInstruction" in payload


def test_gemini_retries_without_schema_on_http_400(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    payloads = []

    def fake(url, headers, payload, timeout):
        payloads.append(payload)
        if len(payloads) == 1:
            raise ai.AIError("http_400")
        return gemini_reply(model_answer())
    monkeypatch.setattr(ai, "_post_json", fake)
    assert ai.extract(LABEL)["ok"] is True
    assert "responseMimeType" in payloads[1]["generationConfig"]


# ---------- failures never raise ----------
@pytest.mark.parametrize("reason", ["timeout", "rate_limited", "auth_failed", "http_500", "network_error"])
def test_network_failures_are_reported(monkeypatch, reason):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")

    def boom(*a, **k):
        raise ai.AIError(reason)
    monkeypatch.setattr(ai, "_post_json", boom)
    r = ai.extract(LABEL)
    assert r["ok"] is False and r["error"] == reason


@pytest.mark.parametrize("bad", ["not json at all", "[1, 2, 3]", "", "null"])
def test_bad_model_output_is_reported(monkeypatch, bad):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")
    monkeypatch.setattr(ai, "_post_json", lambda *a, **k: parallel_reply(bad))
    r = ai.extract(LABEL)
    assert r["ok"] is False and r["error"] == "bad_json"


def test_reply_without_text_is_bad_json(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")
    monkeypatch.setattr(ai, "_post_json", lambda *a, **k: {"output": []})
    assert ai.extract(LABEL)["error"] == "bad_json"


def test_unexpected_error_is_contained(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")
    monkeypatch.setattr(ai, "_post_json", lambda *a, **k: 1 / 0)
    assert ai.extract(LABEL)["error"] == "unexpected_error"


def test_code_fenced_json_is_accepted(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")
    monkeypatch.setattr(ai, "_post_json", lambda *a, **k: parallel_reply("```json\n" + model_answer() + "\n```"))
    assert ai.extract(LABEL)["ok"] is True


# ---------- cleaning and the guard against invented values ----------
def test_normalize_keeps_known_fields_only():
    out = ai.normalize({"Manufacturer": "  Acme ", "Warnings": ["a", "b"], "Lot Number": "null",
                        "Expiry Date": "", "Bogus": "x"})
    assert out["Manufacturer"] == "Acme" and out["Warnings"] == "a; b"
    assert out["Lot Number"] is None and out["Expiry Date"] is None
    assert set(out) == set(ai.FIELDS)


def test_values_not_in_the_label_are_dropped(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")
    invented = model_answer(**{"UKCA Mark": "UKCA 0120", "Manufacturer": "Totally Invented Corp"})
    monkeypatch.setattr(ai, "_post_json", lambda *a, **k: parallel_reply(invented))
    r = ai.extract(LABEL)
    assert set(r["dropped"]) == {"UKCA Mark", "Manufacturer"}
    assert r["fields"]["UKCA Mark"] is None and r["fields"]["Manufacturer"] is None
    assert r["fields"]["Lot Number"] == "P00553986X"           # real values are kept


def test_support_check_ignores_case_spacing_and_punctuation():
    assert ai.is_supported("MEDTRONIC INC", LABEL)
    assert ai.is_supported("p00553986x", LABEL)
    assert not ai.is_supported("Boston Scientific", LABEL)
    assert not ai.is_supported("", LABEL)


def test_numbers_in_a_value_must_appear_in_the_label():
    text = "Temperature limit 140F -20F Humidity limitation 10% 90%"
    assert ai.is_supported("Temperature limit 20F; Humidity limitation 10% 90%", text)
    assert not ai.is_supported("Temperature limit -20C - 60C; Humidity limitation 10% - 90%", text)


def test_japanese_text_is_compared_not_ignored():
    text = "FC-510 ERV&NC\nマーキュリーフリー血圧計\n製造販売届出番号 : 12B3X00039MFS001"
    assert ai.is_supported("FC-510 ERV&NC マーキュリーフリー血圧計", text)
    assert ai.is_supported("12B3X00039MFS001", text)
    assert not ai.is_supported("水銀フリー体温計", text)              # Japanese words that are not on the label
    assert not ai.is_supported("FC-510 ERV&NC (mercury-free blood pressure monitor)", text)


def test_dropped_values_are_reported(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "k")
    monkeypatch.setattr(ai, "_post_json", lambda *a, **k: parallel_reply(model_answer(**{"UKCA Mark": "UKCA 0120"})))
    r = ai.extract(LABEL)
    assert r["dropped"] == ["UKCA Mark"] and r["dropped_values"] == {"UKCA Mark": "UKCA 0120"}


def test_result_is_cached(parallel):
    ai.extract(LABEL)
    second = ai.extract(LABEL)
    assert second["cached"] is True and len(parallel) == 1


# ---------- engines ----------
REGEX = {name: None for name in ai.FIELDS}
REGEX.update({"Manufacturer": "Regex Maker", "Lot Number": "P00553986x"})


def test_hybrid_uses_the_preferred_engine_per_field():
    ai_fields = ai.normalize(json.loads(model_answer(**{"Lot Number": "AI-LOT"})))
    merged = ai.merge_hybrid(REGEX, ai_fields)
    assert merged["Manufacturer"] == "Medtronic, Inc."         # AI-first field
    assert merged["Lot Number"] == "P00553986x"                # regex-first field keeps regex
    assert merged["Expiry Date"] == "2023-02-24"               # AI filled / AI-first


def test_hybrid_ai_first_field_keeps_regex_when_ai_has_nothing():
    merged = ai.merge_hybrid(REGEX, {name: None for name in ai.FIELDS})
    assert merged["Manufacturer"] == "Regex Maker"


def test_regex_first_field_is_filled_by_the_ai_when_regex_is_empty():
    merged = ai.merge_hybrid({name: None for name in ai.FIELDS}, {**{n: None for n in ai.FIELDS}, "Lot Number": "A1"})
    assert merged["Lot Number"] == "A1"


def test_uk_rp_needs_the_uk_rp_wording_in_the_label():
    fields = {n: None for n in ai.FIELDS}
    fields["UK Responsible Person"] = "Sharon Services (UK) Ltd."
    clean, dropped, _ = ai.drop_unsupported(fields, "Sharon Services (UK) Ltd. Glasgow G32 6AF")
    assert clean["UK Responsible Person"] is None and dropped == ["UK Responsible Person"]
    clean, dropped, _ = ai.drop_unsupported(fields, "UK RP Sharon Services (UK) Ltd. Glasgow G32 6AF")
    assert clean["UK Responsible Person"] and not dropped


def test_engine_regex_never_calls_the_ai(monkeypatch):
    monkeypatch.setattr(ai, "extract", lambda t: pytest.fail("AI must not be called"))
    fields, info = ai.run_engine("regex", LABEL, REGEX)
    assert fields == REGEX and info["used"] == "regex"


def test_engine_ai_and_hybrid(parallel):
    fields, info = ai.run_engine("ai", LABEL, REGEX)
    assert info["used"] == "ai" and fields["Manufacturer"] == "Medtronic, Inc."
    fields, info = ai.run_engine("hybrid", LABEL, REGEX)
    assert info["used"] == "hybrid" and fields["Manufacturer"] == "Medtronic, Inc."
    assert fields["Lot Number"] == "P00553986x"
    assert fields["Expiry Date"] == "2023-02-24"


def test_engine_falls_back_to_regex_on_failure():
    for engine in ("ai", "hybrid"):
        fields, info = ai.run_engine(engine, LABEL, REGEX)      # no key set
        assert fields == REGEX and info["used"] == "regex" and "no_api_key" in info["note"]


# ---------- /upload ----------
@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: LABEL)
    monkeypatch.setattr(main.ocr_engine, "parse_fields", lambda t: dict(REGEX))
    with TestClient(main.app) as c:
        yield c


def post(client, engine=None):
    url = "/upload" + (f"?engine={engine}" if engine else "")
    return client.post(url, files={"file": ("l.png", b"x", "image/png")})


def test_upload_default_engine_is_hybrid_and_falls_back_without_a_key(client):
    body = post(client).json()
    assert body["engine"]["requested"] == "hybrid" and body["engine"]["used"] == "regex"
    assert body["extracted_fields"]["Manufacturer"] == "Regex Maker"


def test_upload_default_uses_hybrid_when_the_ai_works(client, parallel):
    body = post(client).json()
    assert body["engine"]["used"] == "hybrid"
    assert body["extracted_fields"]["Manufacturer"] == "Medtronic, Inc."


def test_upload_regex_engine_still_available(client):
    body = post(client, "regex").json()
    assert body["engine"]["used"] == "regex"


def test_upload_ai_without_key_falls_back(client):
    body = post(client, "ai").json()
    assert body["engine"]["used"] == "regex" and "no_api_key" in body["engine"]["note"]
    assert body["extracted_fields"]["Manufacturer"] == "Regex Maker"


def test_upload_hybrid_fills_what_regex_missed(client, parallel):
    body = post(client, "hybrid").json()
    assert body["engine"]["used"] == "hybrid"
    assert body["extracted_fields"]["Lot Number"] == "P00553986x"
    assert body["extracted_fields"]["Expiry Date"] == "2023-02-24"


def test_upload_ai_uses_the_ai_values(client, parallel):
    body = post(client, "ai").json()
    assert body["engine"]["used"] == "ai"
    assert body["extracted_fields"]["Manufacturer"] == "Medtronic, Inc."


def test_upload_rejects_unknown_engine(client):
    assert post(client, "magic").status_code == 422


# ---------------------------------------------------------------- reliability fixes
def test_busy_provider_is_retried_then_succeeds(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    calls = []

    def fake(url, headers, payload, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise ai.AIError("http_503")
        return gemini_reply(model_answer())
    monkeypatch.setattr(ai, "_post_json", fake)
    result = ai.extract(LABEL)
    assert result["ok"] and len(calls) == 3


def test_busy_provider_gives_up_after_three_tries(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    calls = []

    def fake(url, headers, payload, timeout):
        calls.append(1)
        raise ai.AIError("http_503")
    monkeypatch.setattr(ai, "_post_json", fake)
    result = ai.extract(LABEL)
    assert not result["ok"] and result["error"] == "http_503" and len(calls) == 3


def test_bad_key_is_not_retried(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    calls = []

    def fake(url, headers, payload, timeout):
        calls.append(1)
        raise ai.AIError("auth_failed")
    monkeypatch.setattr(ai, "_post_json", fake)
    assert ai.extract(LABEL)["error"] == "auth_failed" and len(calls) == 1


def test_raw_barcode_expiry_becomes_iso():
    fixed = ai.fix_with_udi({"UDI": "(01)10381780514558(17)240229(10)5905558", "Expiry Date": "240229"})
    assert fixed["Expiry Date"] == "2024-02-29"


def test_expiry_day_00_is_end_of_month():
    fixed = ai.fix_with_udi({"UDI": "(01)1(17)250200(10)A", "Expiry Date": "250200"})
    assert fixed["Expiry Date"] == "2025-02-28"


def test_expiry_not_matching_the_barcode_is_left_alone():
    fixed = ai.fix_with_udi({"UDI": "(01)1(17)240229(10)A", "Expiry Date": "2025-01-01"})
    assert fixed["Expiry Date"] == "2025-01-01"


def test_short_lot_is_repaired_from_the_udi():
    fixed = ai.fix_with_udi({"UDI": "(01)10381780514558(17)240229(10)5905558", "Lot Number": "590555"})
    assert fixed["Lot Number"] == "5905558"


def test_a_different_lot_is_not_overwritten():
    fixed = ai.fix_with_udi({"UDI": "(01)1(17)240229(10)AAA", "Lot Number": "ZZZ"})
    assert fixed["Lot Number"] == "ZZZ"


def test_ce_mark_with_number_is_accepted_when_the_number_is_in_the_text():
    assert ai.is_supported("CE 0123", "ae Bc C\u20ac 0123 sterile", "CE Mark")
    assert ai.is_supported("CE 0086", "Pisee 0086", "CE Mark")


def test_ce_mark_with_an_invented_number_is_dropped():
    assert not ai.is_supported("CE 0123", "Rx only LOT 55", "CE Mark")


def test_a_small_ocr_typo_in_a_name_is_tolerated():
    text = "integra LifeSclences Production Corporation 11 Cabot Boulevard"
    assert ai.is_supported("Integra LifeSciences Production Corporation", text, "Manufacturer")


def test_a_wrong_company_name_is_still_dropped():
    assert not ai.is_supported("Acme Heart Valves Incorporated", "integra LifeSclences Production", "Manufacturer")


def test_prompt_only_allows_uk_rp_when_the_label_says_so():
    prompt = ai.build_instructions()
    assert 'next to the name and address' in prompt and "manufacturer symbol" in prompt


def test_device_name_is_not_filled_with_a_regex_fragment():
    regex = {n: None for n in ai.FIELDS}
    regex["Device Name"] = "Bory) [AN] AA RADIOPAQUE) 2s"
    merged = ai.merge_hybrid(regex, {n: None for n in ai.FIELDS})
    assert merged["Device Name"] is None
    merged = ai.merge_hybrid(regex, {**{n: None for n in ai.FIELDS}, "Device Name": "AA RADIOPAQUE"})
    assert merged["Device Name"] == "AA RADIOPAQUE"


def test_temperature_with_swapped_units_is_dropped():
    text = "Temperature limit -20\u00b0F - 140\u00b0F (-29\u00b0C - 60\u00b0C) Humidity limitation 10% - 90%"
    assert not ai.is_supported("Temperature limit -20\u00b0C - 60\u00b0F / 140\u00b0F", text, "Storage Conditions")


def test_temperature_with_the_printed_units_is_kept():
    text = "Temperature limit -20\u00b0F - 140\u00b0F (-29\u00b0C - 60\u00b0C) Humidity limitation 10% - 90%"
    assert ai.is_supported("Temperature limit -20\u00b0F - 140\u00b0F (-29\u00b0C - 60\u00b0C)", text, "Storage Conditions")
    assert ai.is_supported("-29\u00b0C - 60\u00b0C", text, "Storage Conditions")