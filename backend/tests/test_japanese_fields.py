from ocr_engine import parse_fields


def test_japanese_label_fields():
    text = (
        "販売名：FC-510 ERV＆NC マーキュリーフリー血圧計\n"
        "製 造 販 売 業 者：フォーカル株式会社\n"
        "製造元：東京工場\n"
        "製造販売届出番号：12B3X00039MFS001\n"
        "ロット番号：A1234\n"
        "使用期限：2028-05\n"
        "保管方法：温度 5〜40℃\n"
        "警告：分解しないこと\n"
    )
    f = parse_fields(text)
    assert f["MAH"] == "フォーカル株式会社"
    assert f["Manufacturer"] == "東京工場"
    assert f["License Numbers"] == "12B3X00039MFS001"
    assert f["Lot Number"] == "A1234"
    assert f["Expiry Date"]
    assert "5" in f["Storage Conditions"]
    assert "分解" in f["Warnings"]
    assert "血圧計" in f["Device Name"]


def test_no_japanese_labels_leaves_fields_empty():
    f = parse_fields("クラスI 一般医療機器\nJMDNコード：16156000")
    assert f["MAH"] is None and f["Lot Number"] is None


# ---- Olympus-style label: symbol tags, production date, MAH header
import ai_extractor


def test_symbol_tag_is_not_a_value():
    f = ai_extractor.clean_symbol_values({"MAH": "[SYMBOL: manufacturer]", "Manufacturer": "ACME [SYMBOL: factory] Ltd",
                                          "Lot Number": "A1"})
    assert f["MAH"] is None and f["Manufacturer"] == "ACME Ltd" and f["Lot Number"] == "A1"


def test_japanese_label_skips_symbol_tag_and_uses_the_next_line():
    f = parse_fields("製造販売元 [SYMBOL: manufacturer]\nOLYMPUS MEDICAL SYSTEMS CORP.\nTokyo, Japan")
    assert f["MAH"] == "OLYMPUS MEDICAL SYSTEMS CORP."


def test_barcode_production_date_is_not_an_expiry():
    udi = "(01)04953170233937(11)230307(10)33A"
    assert ai_extractor.drop_production_date_as_expiry({"UDI": udi, "Expiry Date": "2023-03-07"})["Expiry Date"] is None
    assert ai_extractor.drop_production_date_as_expiry({"UDI": udi, "Expiry Date": "230307"})["Expiry Date"] is None
    keep = "(01)04953170233937(11)230307(17)260101(10)33A"
    assert ai_extractor.drop_production_date_as_expiry({"UDI": keep, "Expiry Date": "2026-01-01"})["Expiry Date"] == "2026-01-01"
    assert ai_extractor.drop_production_date_as_expiry({"UDI": udi, "Expiry Date": "2027-05-01"})["Expiry Date"] == "2027-05-01"


def test_regex_does_not_take_the_production_date_as_expiry():
    f = parse_fields("(01)04953170233937(11)230307(10)33A\nDate of manufacture 2023-03-07")
    assert f["Expiry Date"] is None


def test_manufacturer_after_the_japanese_mah_header_is_also_the_mah():
    raw = "製造販売元\nOLYMPUS MEDICAL SYSTEMS CORP.\nTokyo"
    out = ai_extractor.mah_from_japanese_header(raw, {"Manufacturer": "OLYMPUS MEDICAL SYSTEMS CORP.", "MAH": None})
    assert out["MAH"] == "OLYMPUS MEDICAL SYSTEMS CORP."
    other = ai_extractor.mah_from_japanese_header("製造販売元\nJapan Co\n", {"Manufacturer": "Other Corp", "MAH": None})
    assert other["MAH"] is None
    assert ai_extractor.mah_from_japanese_header("no header", {"Manufacturer": "X Corp", "MAH": None})["MAH"] is None