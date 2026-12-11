"""Barcode decoding tests. The image decoder is replaced, so no barcode image or zbar library is needed."""
import pytest
from fastapi.testclient import TestClient

import barcode
import main

GS = barcode.GS


def test_bare_gs1_string_is_split():
    assert barcode.parse_bare_gs1("01006431698629991723022410P00553986X") == {
        "01": "00643169862999", "17": "230224", "10": "P00553986X"}


def test_variable_lot_stops_at_the_separator():
    got = barcode.parse_bare_gs1(f"0100643169862999" f"10ABC{GS}17230224")
    assert got == {"01": "00643169862999", "10": "ABC", "17": "230224"}


@pytest.mark.parametrize("text", ["5060645211068", "8906099801196", "", "HELLO", "0100643169862", "17ABCDEF"])
def test_plain_barcodes_and_junk_are_not_gs1(text):
    assert barcode.parse_bare_gs1(text) is None


def test_several_barcodes_are_merged(monkeypatch):
    monkeypatch.setattr(barcode, "_decode_strings", lambda b: ["17240229105905558", "0110381780514558"])
    got = barcode.decode_image(b"img")
    assert got["udi"] == "(01)10381780514558(17)240229(10)5905558"


def test_invalid_check_digit_is_ignored(monkeypatch):
    monkeypatch.setattr(barcode, "_decode_strings", lambda b: ["0100643169862998"])    # last digit wrong
    assert barcode.decode_image(b"img") is None


def test_no_barcode_or_crash_means_none(monkeypatch):
    monkeypatch.setattr(barcode, "_decode_strings", lambda b: [])
    assert barcode.decode_image(b"img") is None

    def boom(b):
        raise RuntimeError("zbar missing")
    monkeypatch.setattr(barcode, "_decode_strings", boom)
    assert barcode.decode_image(b"img") is None


def test_apply_overrides_the_ocr_values(monkeypatch):
    monkeypatch.setattr(barcode, "_decode_strings", lambda b: ["01006431698629991723022410P00553986X"])
    fields = {"UDI": "(01)00643169862999(17)230224(10)PO0553986X", "Lot Number": "PO0553986X",
              "Expiry Date": "2023-02-24", "Manufacturer": "Medtronic"}
    out = barcode.apply(fields, barcode.decode_image(b"img"))
    assert out["Lot Number"] == "P00553986X" and out["UDI"].endswith("(10)P00553986X")
    assert out["Manufacturer"] == "Medtronic" and fields["Lot Number"] == "PO0553986X"   # input untouched


def test_apply_without_a_barcode_changes_nothing():
    fields = {"UDI": "x"}
    assert barcode.apply(fields, None) is fields


def test_missing_expiry_in_barcode_keeps_the_ocr_expiry(monkeypatch):
    monkeypatch.setattr(barcode, "_decode_strings", lambda b: ["0104953170233937112303071033A"])   # (11) only
    out = barcode.apply({"Expiry Date": "2030-01-01"}, barcode.decode_image(b"img"))
    assert out["Expiry Date"] == "2030-01-01" and out["Lot Number"] == "33A"


def test_upload_uses_the_barcode(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "LOT PO0553986X")
    monkeypatch.setattr(main.ocr_engine, "parse_fields",
                        lambda t: {"UDI": "(01)00643169862999(17)230224(10)PO0553986X", "Lot Number": "PO0553986X"})
    monkeypatch.setattr(barcode, "_decode_strings", lambda b: ["01006431698629991723022410P00553986X"])
    with TestClient(main.app) as client:
        body = client.post("/upload?engine=regex", files={"file": ("l.png", b"x", "image/png")}).json()
    assert body["extracted_fields"]["Lot Number"] == "P00553986X"
    assert body["engine"]["barcode"] is True


def test_upload_without_a_barcode_still_works(monkeypatch):
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "LOT 1")
    monkeypatch.setattr(main.ocr_engine, "parse_fields", lambda t: {"Lot Number": "1"})
    with TestClient(main.app) as client:
        body = client.post("/upload?engine=regex", files={"file": ("l.png", b"x", "image/png")}).json()
    assert body["extracted_fields"]["Lot Number"] == "1" and body["engine"]["barcode"] is False