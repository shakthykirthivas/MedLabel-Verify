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
    s = compliance.score_compliance({"Manufacturer": "X"}, "UK")
    assert "Lot Number" in s["missing"]
    assert s["found"] == ["Manufacturer"]
    assert s["percentage"] == round(100 / len(s["required"]), 1)


def test_blank_values_do_not_count():
    s = compliance.score_compliance({"Manufacturer": "   "}, "UK")
    assert "Manufacturer" in s["missing"]


def test_ukca_mark_satisfies_ukca_requirement():
    s = compliance.score_compliance({"UKCA Mark": "UKCA 0120"}, "UK")
    assert "UKCA or CE marking" in s["found"]


def test_ce_mark_is_accepted_in_the_uk_and_uk_rp_is_then_not_required():
    # MHRA: CE is accepted for a limited time; a CE-only device needs no UK Responsible Person
    s = compliance.score_compliance({"CE Mark": "CE 0086"}, "UK")
    assert "UKCA or CE marking" in s["found"]
    assert s["not_required"] == ["UK Responsible Person"]
    assert "UK Responsible Person" not in s["missing"]
    checkable = len(s["required"]) - len(s["manual_check"]) - 1
    assert checkable == 4


def test_uk_responsible_person_still_required_with_a_ukca_mark():
    s = compliance.score_compliance({"UKCA Mark": "UKCA", "CE Mark": "CE"}, "UK")
    assert "UK Responsible Person" in s["missing"] and s["not_required"] == []


def test_neither_mark_means_both_uk_items_missing():
    s = compliance.score_compliance({"Manufacturer": "X"}, "UK")
    assert "UKCA or CE marking" in s["missing"] and "UK Responsible Person" in s["missing"]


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


# ---- gap 3: no guessed requirements ------------------------------------------
def test_fda_labeling_is_not_invented():
    s = compliance.score_compliance(FULL_USA, "USA")
    assert "FDA-compliant labeling" not in s["found"]


def test_japanese_language_is_not_invented():
    fields = {"MAH": "Olympus Medical Systems Corp."}
    assert "Japanese-language label" not in compliance.score_compliance(fields, "Japan")["found"]


def test_one_licence_does_not_satisfy_both_kinds_in_a_device_list():
    s = compliance.score_compliance({"License Numbers": "MFG/MD/2023/000124"}, "India",
                                    ["Manufacturing License No.", "Import License No."])
    assert not ({"Manufacturing License No.", "Import License No."} <= set(s["found"]))


# ---- best_match priority + fallback ----------------------------------------
def test_japanese_regulatory_text_gives_japan():
    f = {k: None for k in ocr_engine.parse_fields("x").keys()}
    assert compliance.best_match({"USA": {"percentage": 90}}, f, "製造販売届出番号 12B3X00039MFS001") == "Japan"


def test_no_signal_falls_back_to_highest_score():
    f = {k: None for k in ocr_engine.parse_fields("x").keys()}
    scores = {"USA": {"percentage": 10}, "UK": {"percentage": 80}}
    assert compliance.best_match(scores, f, "nothing here") == "UK"


def test_unverifiable_requirements_are_listed_for_manual_check():
    s = compliance.score_compliance(FULL_USA, "USA")
    assert s["manual_check"] == ["FDA-compliant labeling"]
    assert "FDA-compliant labeling" not in s["found"] + s["missing"]


def test_manual_items_count_as_not_found_in_the_percentage():
    # USA has 5 requirements, 1 is manual (not proven) -> 4 of 5 found = 80%
    s = compliance.score_compliance(FULL_USA, "USA")
    assert s["percentage"] == 80.0 and s["passed"]


def test_manual_items_do_not_favour_a_country():
    # a manual item stays in the total, so it never raises a country's percentage
    one = {"Device Name": "X"}
    usa = compliance.score_compliance(one, "USA")
    assert "FDA-compliant labeling" in usa["manual_check"]
    assert usa["percentage"] == round(100 / len(usa["required"]), 1)
    japan = compliance.score_compliance(one, "Japan")
    assert japan["percentage"] == round(100 / len(japan["required"]), 1)


def test_japan_language_requirement_is_manual():
    s = compliance.score_compliance({"MAH": "Olympus"}, "Japan")
    assert "Japanese-language label" in s["manual_check"]


def test_licence_kind_is_recognised():
    both = ["Manufacturing License No.", "Import License No."]
    mfg = compliance.score_compliance({"License Numbers": "MFG/MD/2023/000124"}, "India", both)
    assert "Manufacturing License No." in mfg["found"] and "Import License No." in mfg["missing"]
    imp = compliance.score_compliance({"License Numbers": "IMP/MD/2023/000567"}, "India", both)
    assert "Import License No." in imp["found"] and "Manufacturing License No." in imp["missing"]


def test_either_kind_of_licence_satisfies_the_india_rule():
    # rules.json in-licence: "Manufacturing or import licence number" - one of them is enough
    for lic in ("MFG/MD/2023/000124", "IMP/MD/2023/000567", "AB-1234-XY"):
        s = compliance.score_compliance({"License Numbers": lic}, "India")
        assert "Manufacturing or import licence no." in s["found"]
    assert "Manufacturing or import licence no." in compliance.score_compliance({}, "India")["missing"]


def test_unknown_kind_of_licence_goes_to_manual_check_in_a_device_list():
    both = ["Manufacturing License No.", "Import License No."]
    s = compliance.score_compliance({"License Numbers": "AB-1234-XY"}, "India", both)
    assert set(both) <= set(s["manual_check"])
    assert not (set(both) & set(s["found"]))


# ---- scoring follows rules.json ----------------------------------------------
def test_every_required_item_is_backed_by_a_rule():
    import rules_engine
    rules = rules_engine.load_rules()
    for country, items in compliance.COUNTRY_RULES.items():
        ids = {r["id"] for r in rules[country]}
        assert set(compliance.ITEM_RULES[country]) == set(items)
        for item, rule_id in compliance.ITEM_RULES[country].items():
            assert rule_id in ids, (country, item, rule_id)


def test_udi_is_not_required_in_the_uk_or_india():
    assert "UDI" not in compliance.COUNTRY_RULES["UK"] and "UDI" not in compliance.COUNTRY_RULES["India"]
    for country in ("UK", "India"):
        s = compliance.score_compliance({}, country, ["Device Name", "UDI"])
        assert "UDI" not in s["required"] + s["missing"]
    assert "UDI" in compliance.score_compliance({}, "USA", ["Device Name", "UDI"])["missing"]


def test_regulations_page_lists_the_same_required_items_as_the_score():
    import ask_regulations
    for r in ask_regulations.page_info()["regulators"]:
        assert sorted(f["name"] for f in r["requiredFields"]) == sorted(compliance.COUNTRY_RULES[r["country"]])