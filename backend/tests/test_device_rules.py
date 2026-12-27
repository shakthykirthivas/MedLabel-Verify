"""Per-device rules (Week 1 stretch): when a device is picked first, its own requirements are used."""
import pytest
from fastapi.testclient import TestClient

import compliance
import database
import main

FIELDS = {"Device Name": "Thermo X", "Manufacturer": "Acme", "Lot Number": "L1", "Expiry Date": "2030-01-01",
          "UDI": "(01)00643169862999", "Warnings": "Do not reuse"}


def test_generic_rules_unchanged_without_device():
    a = compliance.score_compliance(FIELDS, "USA")
    b = compliance.score_compliance(FIELDS, "USA", None)
    assert a == b and a["required"] == compliance.COUNTRY_RULES["USA"]


def test_device_rules_replace_the_generic_list():
    rules = database.DEVICE_COUNTRY_FIELDS["Thermometer"]["USA"]
    s = compliance.score_compliance(FIELDS, "USA", rules)
    assert s["required"] == rules
    assert "Model Number" in s["manual_check"]            # cannot be read from the label yet
    assert "Model Number" not in s["missing"]
    assert "Rx Only" in s["missing"]
    assert {"Device Name", "Manufacturer", "UDI", "Lot Number", "Expiry Date", "Warnings"} <= set(s["found"])


def test_device_wording_maps_to_extracted_fields():
    rules = ["Product Name", "Safety Warnings", "UKCA", "Model Number", "Sterile Symbol"]
    s = compliance.score_compliance({"Device Name": "Mask", "Warnings": "Single use", "UKCA Mark": "UKCA"},
                                    "UK", rules)
    assert s["found"] == ["Product Name", "Safety Warnings", "UKCA"]
    assert s["manual_check"] == ["Model Number", "Sterile Symbol"]
    assert s["percentage"] == 60.0   # 3 found of 5; the 2 manual items are not proven


def test_unknown_rule_names_never_count_as_found_or_missing():
    s = compliance.score_compliance({}, "India", ["Importer details", "CDSCO requirements", "Device Name"])
    assert s["manual_check"] == ["Importer details", "CDSCO requirements"]
    assert s["missing"] == ["Device Name"]


def test_every_device_rule_name_is_handled():
    """No rule name in the device table may crash scoring."""
    for device, countries in database.DEVICE_COUNTRY_FIELDS.items():
        for country, rules in countries.items():
            s = compliance.score_compliance(FIELDS, country, rules)
            kept = [r for r in rules if r not in compliance.NOT_A_LABEL_RULE.get(country, ())]
            assert len(s["found"]) + len(s["missing"]) + len(s["manual_check"]) == len(kept)


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "Rx Only\nLOT L1")
    monkeypatch.setattr(main.ocr_engine, "parse_fields", lambda t: dict(FIELDS))
    with TestClient(main.app) as c:
        yield c


def upload(client, **data):
    return client.post("/upload", files={"file": ("l.png", b"x", "image/png")}, data=data).json()


def test_upload_with_device_uses_device_rules(client):
    body = upload(client, device="Thermometer")
    assert body["device"] == "Thermometer"
    uk = [r for r in database.DEVICE_COUNTRY_FIELDS["Thermometer"]["UK"] if r != "UDI"]   # UDI is no UK label rule
    assert body["compliance"]["UK"]["required"] == uk


def test_device_name_is_case_insensitive(client):
    assert upload(client, device="surgical mask")["device"] == "Surgical Mask"


def test_upload_without_device_uses_generic_rules(client):
    body = upload(client)
    assert body["device"] is None
    assert body["compliance"]["USA"]["required"] == compliance.COUNTRY_RULES["USA"]


def test_unknown_device_falls_back_to_generic(client):
    body = upload(client, device="Flux Capacitor")
    assert body["device"] is None
    assert body["compliance"]["USA"]["required"] == compliance.COUNTRY_RULES["USA"]