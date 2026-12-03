"""Unit tests for ocr_engine.parse_fields (pure text in, fields out - no OCR needed).

Tests marked xfail(strict=True) document KNOWN BUGS. They are expected to fail today.
When you fix the bug the test starts passing, pytest reports it as a failure
("XPASS strict"), and you simply delete the xfail marker.
"""
import pytest

import ocr_engine

ALL_FIELDS = [
    "Device Name", "Manufacturer", "UDI", "Lot Number", "Expiry Date", "Warnings",
    "Storage Conditions", "MAH", "UK Responsible Person", "License Numbers", "Rx Only",
    "UKCA Mark", "CE Mark",
]


def parse(text):
    return ocr_engine.parse_fields(text)


def test_empty_text_gives_all_none():
    fields = parse("")
    assert set(fields) == set(ALL_FIELDS)
    assert all(v is None for v in fields.values())


# ---- Rx Only (replaces the old test_rx.py script) -------------------------
@pytest.mark.parametrize("text", [
    "Rx Only", "Rx only", "RxOnly", "R Only",
    "Federal law restricts this device to sale by or on the order of a physician",
    "prescription only",
])
def test_rx_only_detected(text):
    assert parse(text)["Rx Only"] == "Rx Only"


@pytest.mark.parametrize("text", ["Only", "Sterile", "Store in a dry place"])
def test_rx_only_not_detected(text):
    assert parse(text)["Rx Only"] is None


# ---- GS1 / UDI, lot, expiry ----------------------------------------------
def test_udi_lot_and_expiry_from_gs1_line():
    f = parse("Poly Medicure\n(01)38902095201122(17)300831(10)1082325K")
    assert f["UDI"] == "(01)38902095201122(17)300831(10)1082325K"
    assert f["Lot Number"] == "1082325K"          # letters in a lot number are kept
    assert f["Expiry Date"] == "2030-08-31"


def test_lot_with_label():
    f = parse("LOT P00553986X\nUse-by 2023-02-24")
    assert f["Lot Number"] == "P00553986X"
    assert f["Expiry Date"] == "2023-02-24"


def test_expiry_with_label():
    assert parse("EXP: 2030-08-31")["Expiry Date"] == "2030-08-31"


# ---- other text fields -----------------------------------------------------
def test_manufacturer_with_label():
    assert parse("Manufacturer: Acme Corp\nLOT 123")["Manufacturer"] == "Acme Corp"


def test_mah_with_label():
    assert parse("MAH: Olympus Medical Systems Corp.")["MAH"] == "Olympus Medical Systems Corp."


def test_uk_responsible_person_with_label():
    f = parse("UK REP\nMDSS-UK RP Ltd.\n6 Wilmslow Road\nManchester M14 5TP\nUnited Kingdom")
    assert "MDSS-UK RP" in f["UK Responsible Person"]


def test_storage_conditions():
    assert "2-8" in parse("Store at 2-8°C. Keep dry.")["Storage Conditions"]


def test_warnings():
    assert "Do not reuse" in parse("WARNING: Do not reuse. Keep out of reach of children.")["Warnings"]


# ---- KNOWN BUGS (xfail) ----------------------------------------------------
def test_ec_rep_is_not_uk_responsible_person():
    f = parse("EC REP\nMedtronic Ireland\nParkmore Business Park West, Galway")
    assert f["UK Responsible Person"] is None


def test_manufacturing_licence_with_dash_separator():
    f = parse("M.L - MFG/MD/2023/000124")
    assert f["License Numbers"] == "MFG/MD/2023/000124"


def test_import_licence_with_dash_separator():
    f = parse("Import Licence No - IMP/MD/2023/000567")
    assert f["License Numbers"] == "IMP/MD/2023/000567"


def test_ukca_mark_detected():
    assert parse("UKCA 0120").get("UKCA Mark")


def test_ce_mark_detected():
    assert parse("CE 0086").get("CE Mark")


# ---- UK / Japan / India regression tests -----------------------------------
def test_maharashtra_is_not_an_mah():
    assert parse("Mfg At: Plot 5, Morai, Maharashtra, INDIA.")["MAH"] is None


def test_ukca_when_uk_glyph_is_dropped():
    assert parse("Omnitex masks\nCA CE\nLOT")["UKCA Mark"] == "UKCA"


def test_uk_rp_company_is_uk_responsible_person():
    f = parse("MDSS-UK RP Ltd., 6 Wilmslow Road, Rusholme, Manchester M14 5TP")
    assert f["UK Responsible Person"] and "MDSS-UK RP" in f["UK Responsible Person"]