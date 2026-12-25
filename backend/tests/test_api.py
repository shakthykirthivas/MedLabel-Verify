"""API tests. OCR is replaced by fixed text where possible, so they run without Tesseract."""
import io

import pytest
from fastapi.testclient import TestClient

import main
import ocr_engine


@pytest.fixture()
def client():
    with TestClient(main.app) as c:       # runs the lifespan, which creates/seeds the database
        yield c


def post_png(client, name="label.png"):
    return client.post("/upload", files={"file": (name, b"not-a-real-image", "image/png")})


def test_search_known_device(client):
    r = client.get("/search", params={"device": "Thermometer"})
    assert r.status_code == 200
    body = r.json()
    assert body["device"]["name"] == "Thermometer"
    assert set(body["requirements"]) == {"USA", "UK", "India", "Japan"}


def test_search_unknown_device(client):
    body = client.get("/search", params={"device": "Flux Capacitor"}).json()
    assert body["error"] == "Device not found"


def test_requirements_endpoint_lists_every_country(client):
    body = client.get("/requirements").json()
    assert set(body) == {"USA", "UK", "India", "Japan"}
    import compliance
    for country, info in body.items():
        assert info["required"] == compliance.COUNTRY_RULES[country]
        assert info["full_name"] and info["flag"]
    assert body["USA"]["manual_check"] == ["FDA-compliant labeling"]
    assert body["Japan"]["manual_check"] == ["Japanese-language label"]
    assert body["UK"]["manual_check"] == []


def test_upload_with_empty_ocr_returns_empty_fields(client, monkeypatch):
    monkeypatch.setattr(ocr_engine, "extract_text", lambda data, content_type: "")
    body = post_png(client).json()
    assert body["raw_text"] == ""
    assert all(v is None for v in body["extracted_fields"].values())
    assert set(body["compliance"]) == {"USA", "UK", "India", "Japan"}
    assert body["best_match"] is None            # not "USA": with no text read, no country is the best match


def test_upload_parses_fields_from_ocr_text(client, monkeypatch):
    text = "Manufacturer: Acme Corp\n(01)38902095201122(17)300831(10)1082325K\nRx Only"
    monkeypatch.setattr(ocr_engine, "extract_text", lambda data, content_type: text)
    body = post_png(client).json()
    f = body["extracted_fields"]
    assert f["Lot Number"] == "1082325K"
    assert f["Expiry Date"] == "2030-08-31"
    assert f["Rx Only"] == "Rx Only"
    assert body["best_match"] == "USA"


def test_upload_best_match_uses_priority_rules(client, monkeypatch):
    monkeypatch.setattr(ocr_engine, "extract_text", lambda data, content_type: "label text")
    # Every USA field is present, so USA has the highest score - but UKCA is the stronger signal.
    fields = {"Device Name": "X", "Manufacturer": "Acme", "UDI": "(01)1", "Lot Number": "A1",
              "Expiry Date": "2030-01-01", "Warnings": "w", "Rx Only": "Rx Only", "UKCA Mark": "UKCA 0120"}
    monkeypatch.setattr(ocr_engine, "parse_fields", lambda text: fields)
    assert post_png(client).json()["best_match"] == "UK"


@pytest.mark.skipif(not ocr_engine.TESSERACT_OK, reason="Tesseract is not installed")
def test_real_ocr_reads_simple_image(client):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1400, 400), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=60)
    draw.text((40, 40), "Manufacturer: Acme Corp", fill="black", font=font)
    draw.text((40, 160), "Expiry: 2030-08-31", fill="black", font=font)
    draw.text((40, 280), "Rx Only", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    r = client.post("/upload", files={"file": ("sample.png", buf.getvalue(), "image/png")})
    f = r.json()["extracted_fields"]
    assert f["Rx Only"] == "Rx Only"
    assert f["Expiry Date"] == "2030-08-31"
    assert "Acme" in (f["Manufacturer"] or "")


def test_upload_includes_udi_check(client, monkeypatch):
    import udi
    text = "Abbott Vascular XIENCE ALPINE stent\n(01)08717648200274(17)141120(10)7654321D\nLOT 7654321D"
    monkeypatch.setattr(ocr_engine, "extract_text", lambda data, content_type: text)
    monkeypatch.setattr(udi, "lookup_gudid", lambda gtin: (
        "found", {"brandName": "XIENCE ALPINE", "companyName": "ABBOTT VASCULAR INC."}))
    body = post_png(client).json()
    assert body["udi_check"]["status"] == "verified"
    assert body["udi_check"]["parts"]["gtin"] == "08717648200274"


def test_upload_survives_gudid_being_down(client, monkeypatch):
    import udi
    text = "Abbott Vascular\n(01)08717648200274(17)141120(10)7654321D"
    monkeypatch.setattr(ocr_engine, "extract_text", lambda data, content_type: text)
    monkeypatch.setattr(udi, "lookup_gudid", lambda gtin: ("unavailable", None))
    body = post_png(client).json()
    assert body["udi_check"]["status"] == "unavailable"
    assert "extracted_fields" in body                    # the rest of the result is still returned


def test_upload_without_udi_reports_no_udi(client, monkeypatch):
    monkeypatch.setattr(ocr_engine, "extract_text", lambda data, content_type: "")
    assert post_png(client).json()["udi_check"]["status"] == "no_udi"


# ---------- the device list comes from the database ----------
def test_devices_lists_every_supported_device(client):
    body = client.get("/devices").json()
    names = [d["name"] for d in body]
    assert len(names) == 15 and len(set(names)) == 15
    assert "Syringe" in names and "X-Ray Machine" in names
    assert all(d["category"] for d in body)


def test_search_returns_device_and_its_requirements_per_country(client):
    body = client.get("/search", params={"device": "Syringe"}).json()
    assert body["device"]["name"] == "Syringe" and body["device"]["image_url"]
    assert set(body["requirements"]) == {"USA", "UK", "India", "Japan"}
    assert all(isinstance(v, list) and v for v in body["requirements"].values())