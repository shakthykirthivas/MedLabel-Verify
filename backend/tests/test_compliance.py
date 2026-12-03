"""Tests for compliance.py scoring and country selection."""
import pytest

import compliance
import ocr_engine

FULL_USA = {
    "Device Name": "Syringe", "Manufacturer": "Acme", "UDI": "(01)123", "Lot Number": "A1",
    "Expiry Date": "2030-01-01", "Warnings": "Do not reuse", "Rx Only": "Rx Only",
}


def test_every_country_has_rules_and_metadata():
    for country in ("USA", "UK", "India", "Japan"):
        assert compliance.COUNTRY_RULES[country]
        assert compliance.COUNTRY_META[country]["flag"]


def test_score_all_countries_returns_four():
    scores = compliance.score_all_countries({})
    assert set(scores) == {"USA", "UK", "India", "Japan"}
    assert all(s["percentage"] == 0.0 and not s["passed"] for s in scores.values())


def test_missing_fields_are_listed():
    s = compliance.score_compliance({"Device Name": "X"}, "UK")
    assert "Manufacturer" in s["missing"]
    assert s["found"] == ["Device Name"]
    assert s["percentage"] == round(100 / len(s["required"]), 1)


def test_blank_values_do_not_count():
    s = compliance.score_compliance({"Device Name": "   "}, "UK")
    assert "Device Name" in s["missing"]


def test_ukca_mark_satisfies_ukca_requirement():
    s = compliance.score_compliance({"UKCA Mark": "UKCA 0120"}, "UK")
    assert "UKCA marking" in s["found"]


# ---- country priority rules -------------------------------------------------
@pytest.mark.parametrize("fields, expected", [
    ({"UKCA Mark": "UKCA"}, "UK"),
    ({"MAH": "Olympus"}, "Japan"),
    ({"License Numbers": "MFG/MD/2023/000124"}, "India"),
    ({"UK Responsible Person": "MDSS-UK RP Ltd."}, "UK"),
    ({"Rx Only": "Rx Only"}, "USA"),
])
def test_country_priority_rules(fields, expected):
    assert compliance.classify_country_priority(fields) == expected


def test_best_match_uses_fields_when_given():
    scores = compliance.score_all_countries({"UKCA Mark": "UKCA"})
    assert compliance.best_match(scores, {"UKCA Mark": "UKCA"}) == "UK"


# ---- KNOWN BUGS (xfail) -----------------------------------------------------
@pytest.mark.xfail(strict=True, reason="gap 3: 'FDA-compliant labeling' is inferred from Rx Only/UDI instead of 'manual check needed'")
def test_fda_labeling_is_not_invented():
    s = compliance.score_compliance(FULL_USA, "USA")
    assert "FDA-compliant labeling" not in s["found"]


@pytest.mark.xfail(strict=True, reason="gap 3: 'Japanese-language label' is inferred from MAH")
def test_japanese_language_is_not_invented():
    fields = {"MAH": "Olympus Medical Systems Corp."}
    assert "Japanese-language label" not in compliance.score_compliance(fields, "Japan")["found"]


@pytest.mark.xfail(strict=True, reason="gap 3: one licence number is counted as BOTH manufacturing and import licence")
def test_one_licence_does_not_satisfy_both():
    s = compliance.score_compliance({"License Numbers": "MFG/MD/2023/000124"}, "India")
    assert not ({"Manufacturing License No.", "Import License No."} <= set(s["found"]))


# ---- best_match priority + fallback ----------------------------------------
def test_japanese_regulatory_text_gives_japan():
    f = {k: None for k in ocr_engine.parse_fields("x").keys()}
    assert compliance.best_match({"USA": {"percentage": 90}}, f, "製造販売届出番号 12B3X00039MFS001") == "Japan"


def test_no_signal_falls_back_to_highest_score():
    f = {k: None for k in ocr_engine.parse_fields("x").keys()}
    scores = {"USA": {"percentage": 10}, "UK": {"percentage": 80}}
    assert compliance.best_match(scores, f, "nothing here") == "UK"