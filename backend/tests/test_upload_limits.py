"""Upload limits: size, file type and first-bytes checks, with clear error messages."""
import io
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import main
import upload_limits


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("UPLOAD_CHECK_CONTENT", "1")
    monkeypatch.setattr(main.ocr_engine, "extract_text", lambda c, t: "")
    with TestClient(main.app) as c:
        yield c


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, format="PNG")
    return buf.getvalue()


def post(client, name, data, ctype):
    return client.post("/upload?engine=regex", files={"file": (name, data, ctype)})


def test_real_png_is_accepted(client):
    assert post(client, "label.png", png_bytes(), "image/png").status_code == 200


def test_pdf_is_accepted(client, monkeypatch):
    r = post(client, "label.pdf", b"%PDF-1.4\n%fake but starts like a pdf", "application/pdf")
    assert r.status_code == 200


def test_too_large_file_gets_413_with_message(client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    r = post(client, "big.png", png_bytes() + b"0" * (2 * 1024 * 1024), "image/png")
    assert r.status_code == 413
    assert "too large" in r.json()["detail"] and "1 MB" in r.json()["detail"]


def test_file_just_under_limit_is_accepted(client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    r = post(client, "ok.png", png_bytes() + b"0" * 1000, "image/png")
    assert r.status_code == 200


def test_wrong_extension_gets_415(client):
    r = post(client, "virus.exe", b"MZ\x90\x00", "application/octet-stream")
    assert r.status_code == 415
    assert "not supported" in r.json()["detail"]


def test_wrong_declared_type_gets_415(client):
    assert post(client, "notes.png", png_bytes(), "text/plain").status_code == 415


def test_renamed_file_is_caught_by_first_bytes(client):
    r = post(client, "fake.png", b"this is just text, not a picture", "image/png")
    assert r.status_code == 415
    assert "does not look like" in r.json()["detail"]


def test_empty_file_gets_400(client):
    r = post(client, "empty.png", b"", "image/png")
    assert r.status_code == 400
    assert "empty" in r.json()["detail"]


def test_declared_type_wrong_but_content_real_uses_real_type(client):
    # a phone sometimes sends octet-stream; the real bytes decide
    assert post(client, "photo.jpg", _jpeg(), "application/octet-stream").status_code == 200


def _jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, format="JPEG")
    return buf.getvalue()


def test_sniff_type_each_kind():
    assert upload_limits.sniff_type(png_bytes()) == "image/png"
    assert upload_limits.sniff_type(_jpeg()) == "image/jpeg"
    assert upload_limits.sniff_type(b"%PDF-1.7") == "application/pdf"
    assert upload_limits.sniff_type(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert upload_limits.sniff_type(b"II*\x00rest") == "image/tiff"
    assert upload_limits.sniff_type(b"hello") is None


def test_max_bytes_default_and_bad_value(monkeypatch):
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    assert upload_limits.max_bytes() == 10 * 1024 * 1024
    monkeypatch.setenv("MAX_UPLOAD_MB", "abc")
    assert upload_limits.max_bytes() == 10 * 1024 * 1024
    monkeypatch.setenv("MAX_UPLOAD_MB", "-3")
    assert upload_limits.max_bytes() == 10 * 1024 * 1024
    monkeypatch.setenv("MAX_UPLOAD_MB", "2")
    assert upload_limits.max_bytes() == 2 * 1024 * 1024