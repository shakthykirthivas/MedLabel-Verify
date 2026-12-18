import ai_extractor as a


def test_manufacturer_address_is_dropped():
    assert a.clean_manufacturer("Emboss Medical Limited, Kemp House, 160 City Road, London, UK") == "Emboss Medical Limited"
    assert a.clean_manufacturer("Integra Corp\n11 Cabot Boulevard") == "Integra Corp"


def test_company_suffix_is_kept():
    assert a.clean_manufacturer("Acme Medical, Inc., 5 Main St") == "Acme Medical, Inc."


def test_regex_junk_is_removed_in_hybrid():
    out = a.merge_hybrid({"Lot Number": "code", "UK Responsible Person": "]",
                          "Manufacturer": "Class I general medical"}, {})
    assert out["Lot Number"] is None and out["UK Responsible Person"] is None and out["Manufacturer"] is None


def test_real_values_survive():
    out = a.merge_hybrid({"Lot Number": "33A"}, {"Manufacturer": "OLYMPUS MEDICAL SYSTEMS CORP."})
    assert out["Lot Number"] == "33A" and out["Manufacturer"] == "OLYMPUS MEDICAL SYSTEMS CORP."


def test_markdown_is_stripped_from_values():
    assert a.strip_markdown("# HANDYNEB SMART - Piston Nebulizer") == "HANDYNEB SMART - Piston Nebulizer"
    assert a.strip_markdown("**MEDTECH** LIFE") == "MEDTECH LIFE"
    assert a.strip_markdown(None) is None


def test_confidence_high_medium_low():
    final = {"Manufacturer": "Acme Inc.", "Lot Number": "A1", "Device Name": "Pump", "Expiry Date": None}
    rx = {"Manufacturer": "ACME INC", "Lot Number": "A1", "Device Name": None}
    ai = {"Manufacturer": "Acme Inc.", "Lot Number": "B2", "Device Name": "Pump"}
    got = a.field_confidence(rx, ai, final)
    assert got == {"Manufacturer": "high", "Lot Number": "low", "Device Name": "medium"}


def test_confidence_without_ai_is_medium_and_lists_share_items():
    assert a.field_confidence({"Lot Number": "A1"}, None, {"Lot Number": "A1"}) == {"Lot Number": "medium"}
    got = a.field_confidence({"Warnings": "Single Use; Keep dry"}, {"Warnings": "Keep dry; Sterile"},
                             {"Warnings": "x"})
    assert got == {"Warnings": "high"}