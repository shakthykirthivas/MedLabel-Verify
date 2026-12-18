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