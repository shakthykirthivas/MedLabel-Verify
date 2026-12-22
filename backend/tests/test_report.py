import json

import pytest
from fastapi.testclient import TestClient

import compliance
import report
import rules_engine

FIELDS = {"Device Name": "FC-510 ERV＆NC マーキュリーフリー血圧計", "Manufacturer": "OLYMPUS <MEDICAL> & Co.",
          "UDI": "(01)04953170233937(10)33A", "Lot Number": "33A", "Expiry Date": None, "Warnings": "Do not reuse; <b>bold</b>"}


def sample(**over):
    scores = compliance.score_all_countries(FIELDS, None)
    result = {"extracted_fields": FIELDS, "compliance": scores, "best_match": "Japan", "device": "Blood Pressure Monitor",
              "explanations": rules_engine.evaluate(FIELDS), "confidence": {"Device Name": "high", "Lot Number": "medium"},
              "engine": {"used": "hybrid", "ocr": {"source": "llamaparse", "tier": "agentic"}},
              "udi_check": {"status": "ok", "message": "UDI check digit is valid."}, "scan_id": 7, "file_name": "label_12.png"}
    result.update(over)
    return result


def test_pdf_is_built_with_every_section():
    pdf = report.build_pdf(sample())
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000
    assert pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page ") >= 2      # more than one page


def test_pdf_survives_empty_or_odd_results():
    assert report.build_pdf({}).startswith(b"%PDF")
    assert report.build_pdf(sample(extracted_fields={}, explanations={}, confidence=None)).startswith(b"%PDF")
    assert report.build_pdf(sample(device=None, scan_id="x", best_match="Mars")).startswith(b"%PDF")
    assert report.build_pdf("not a dict").startswith(b"%PDF")


def test_safe_escapes_markup_and_marks_japanese():
    out = report.safe("A <b>&</b> マーキュリー")
    assert "&lt;b&gt;" in out and "&amp;" in out and '<font name="HeiseiKakuGo-W5">マーキュリー</font>' in out
    assert report.safe(None) == "" and report.safe(["a", "b"]) == "a, b"
    assert len(report.safe("x" * 5000)) <= report.MAX_TEXT
    assert "\x00" not in report.safe("a\x00b")


@pytest.mark.parametrize("pct,verdict", [(100, "PASS"), (80, "PASS"), (79.9, "PARTIAL"), (50, "PARTIAL"), (49, "FAIL"),
                                         (None, "FAIL"), ("x", "FAIL")])
def test_verdict_thresholds_match_the_results_page(pct, verdict):
    assert report.verdict_for(pct) == verdict


def test_endpoint_returns_a_pdf_download():
    import main
    with TestClient(main.app) as client:
        res = client.post("/report", json=sample())
        assert res.status_code == 200 and res.headers["content-type"] == "application/pdf"
        assert 'filename="medlabel-report-7.pdf"' in res.headers["content-disposition"]
        assert res.content.startswith(b"%PDF")


def test_endpoint_rejects_bad_input():
    import main
    with TestClient(main.app) as client:
        assert client.post("/report", json={"hello": "world"}).status_code == 422
        assert client.post("/report", json=sample(raw_text="x" * 500_000)).status_code == 413