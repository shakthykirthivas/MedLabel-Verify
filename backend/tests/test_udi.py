"""Tests for udi.py. GUDID is replaced by a fake so no network is needed."""
import pytest

import udi

# The example from the project plan (what GUDID's parse endpoint returns for it)
PLAN_UDI = "(01)08717648200274(17)141120(10)7654321D(21)10"

DEVICE = {"brandName": "XIENCE ALPINE", "companyName": "ABBOTT VASCULAR INC.",
          "versionModelNumber": "1012345-12", "catalogNumber": "1012345-12", "deviceDescription": "Stent"}


# ---- parsing ---------------------------------------------------------------
def test_parse_plan_example():
    p = udi.parse_gs1(PLAN_UDI)
    assert p["gtin"] == "08717648200274"
    assert p["expiry"] == "2014-11-20"
    assert p["lot"] == "7654321D"
    assert p["serial"] == "10"
    assert p["gtin_check_ok"] is True and p["errors"] == []


def test_parse_ignores_spaces_from_ocr():
    p = udi.parse_gs1("(01) 0871 7648 200274 (17) 141120 (10) 7654321D")
    assert p["gtin"] == "08717648200274" and p["lot"] == "7654321D"


def test_expiry_day_zero_means_last_day_of_month():
    assert udi.parse_gs1("(01)08717648200274(17)240200")["expiry"] == "2024-02-29"


def test_invalid_expiry_date_is_reported_not_guessed():
    p = udi.parse_gs1("(01)08717648200274(17)301234")      # month 12, day 34 does not exist
    assert p["expiry"] is None
    assert any("not a valid date" in e for e in p["errors"])


def test_production_date_is_not_expiry():
    p = udi.parse_gs1("(01)04953170233937(11)230307(10)33A")
    assert p["production_date"] == "2023-03-07" and p["expiry"] is None


def test_no_gtin_is_not_recognised():
    assert udi.parse_gs1("+H123ABC456")["recognised"] is False
    assert udi.parse_gs1(None)["recognised"] is False


def test_short_gtin_is_flagged():
    p = udi.parse_gs1("(01)8717648200274(17)141120")        # 13 digits
    assert p["gtin_check_ok"] is False


# ---- check digit -----------------------------------------------------------
@pytest.mark.parametrize("gtin", [
    "08717648200274", "10381780514558", "00613994493736", "00643169862999", "04953170233937",
])
def test_real_label_gtins_have_valid_check_digits(gtin):
    assert udi.gtin_is_valid(gtin)


def test_misread_gtin_fails_check_digit():
    assert not udi.gtin_is_valid("04953170089907")           # real OCR misread of 04953170233937
    assert not udi.gtin_is_valid("08717648200275")           # last digit altered


def test_check_digit_known_value():
    assert udi.gs1_check_digit("0871764820027") == 4


# ---- name comparison -------------------------------------------------------
def test_name_appears_ignores_company_suffixes_and_case():
    assert udi.name_appears("ABBOTT VASCULAR INC.", "Manufactured by Abbott Vascular, Santa Clara")


def test_name_appears_tolerates_ocr_noise():
    assert udi.name_appears("Medtronic Sofamor Danek USA, Inc.", "Medtronlc Sofamor Danek")


def test_name_does_not_appear():
    assert not udi.name_appears("ABBOTT VASCULAR INC.", "Acme Corporation 2025 Rx only single use")


def test_empty_name_never_matches():
    assert not udi.name_appears("", "anything at all")
    assert not udi.name_appears("Inc.", "inc")


# ---- check_udi with a fake GUDID -------------------------------------------
def fake_lookup(state, device=None):
    return lambda gtin: (state, device)


LABEL_TEXT = "Abbott Vascular Santa Clara CA XIENCE ALPINE everolimus eluting coronary stent system sterile"


def test_no_udi(monkeypatch):
    assert udi.check_udi(None)["status"] == "no_udi"
    assert udi.check_udi("   ")["status"] == "no_udi"


def test_unparsed_udi():
    assert udi.check_udi("+H123ABC456")["status"] == "unparsed"


def test_invalid_check_digit_skips_lookup(monkeypatch):
    def boom(gtin):
        raise AssertionError("lookup must not run for an invalid GTIN")
    monkeypatch.setattr(udi, "lookup_gudid", boom)
    r = udi.check_udi("(01)04953170089907(17)230307", {}, LABEL_TEXT)
    assert r["status"] == "invalid_check_digit"


def test_verified(monkeypatch):
    monkeypatch.setattr(udi, "lookup_gudid", fake_lookup("found", DEVICE))
    r = udi.check_udi(PLAN_UDI, {"Manufacturer": "Abbott Vascular"}, LABEL_TEXT)
    assert r["status"] == "verified"
    assert r["gudid"]["brandName"] == "XIENCE ALPINE"
    assert r["parts"]["lot"] == "7654321D"


def test_mismatch(monkeypatch):
    monkeypatch.setattr(udi, "lookup_gudid", fake_lookup("found", DEVICE))
    other = "Acme Corporation generic template product name quantity lot expiry date sterile single use"
    assert udi.check_udi(PLAN_UDI, {"Manufacturer": "Acme Corporation"}, other)["status"] == "mismatch"


def test_found_but_too_little_text_is_not_called_a_mismatch(monkeypatch):
    monkeypatch.setattr(udi, "lookup_gudid", fake_lookup("found", DEVICE))
    assert udi.check_udi(PLAN_UDI, {}, "xyz")["status"] == "found_unchecked"


def test_not_found(monkeypatch):
    monkeypatch.setattr(udi, "lookup_gudid", fake_lookup("not_found"))
    assert udi.check_udi(PLAN_UDI, {}, LABEL_TEXT)["status"] == "not_found"


def test_gudid_unavailable(monkeypatch):
    monkeypatch.setattr(udi, "lookup_gudid", fake_lookup("unavailable"))
    assert udi.check_udi(PLAN_UDI, {}, LABEL_TEXT)["status"] == "unavailable"


# ---- the real lookup function, with the HTTP layer faked --------------------
class FakeResponse:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_lookup_found_and_cached(monkeypatch):
    udi._cache.clear()
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        return FakeResponse(b'{"gudid": {"device": {"brandName": "XIENCE ALPINE", "companyName": "ABBOTT VASCULAR INC."}}}')

    monkeypatch.setattr(udi.urllib.request, "urlopen", fake_urlopen)
    assert udi.lookup_gudid("08717648200274")[0] == "found"
    assert udi.lookup_gudid("08717648200274")[0] == "found"
    assert len(calls) == 1 and "di=08717648200274" in calls[0]


def test_lookup_404_tries_shorter_identifiers_then_not_found(monkeypatch):
    import io
    import urllib.error
    udi._cache.clear()
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b""))

    monkeypatch.setattr(udi.urllib.request, "urlopen", fake_urlopen)
    assert udi.lookup_gudid("00613994493736") == ("not_found", None)
    assert len(calls) == 3                       # 14, 13 and 12 digit forms


def test_lookup_network_error_is_unavailable_and_not_cached(monkeypatch):
    udi._cache.clear()

    def fake_urlopen(req, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(udi.urllib.request, "urlopen", fake_urlopen)
    assert udi.lookup_gudid("08717648200274") == ("unavailable", None)
    assert udi._cache == {}


def test_problems_are_passed_to_the_page(monkeypatch):
    monkeypatch.setattr(udi, "lookup_gudid", lambda gtin: ("not_found", None))
    r = udi.check_udi("(01)08712345000738(17)301234(10)123456", {}, "text")
    assert r["parts"]["expiry"] is None
    assert any("not a valid date" in e for e in r["parts"]["errors"])