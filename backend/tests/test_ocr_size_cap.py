"""Big phone photos must be shrunk before OCR so they do not exhaust the CPU and memory of a small server."""
import io

import pytest
from PIL import Image

import ocr_engine


class FakeTesseract:
    def __init__(self):
        self.sizes = []

    def image_to_string(self, img, lang="eng", config=""):
        self.sizes.append(img.size)
        return "LOT 12345\n"


@pytest.fixture
def fake(monkeypatch):
    fake = FakeTesseract()
    monkeypatch.setattr(ocr_engine, "TESSERACT_OK", True)
    monkeypatch.setattr(ocr_engine, "pytesseract", fake, raising=False)
    return fake


def png(width, height):
    buf = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buf, "PNG")
    return buf.getvalue()


def test_huge_photo_is_never_enlarged_past_the_caps(fake):
    ocr_engine._ocr_image(png(4000, 3000))
    assert fake.sizes
    assert max(max(s) for s in fake.sizes) <= max(ocr_engine.UK_PASS_MAX_SIDE, ocr_engine.CROP_MAX_SIDE)


def test_small_label_keeps_the_original_scaling(fake):
    ocr_engine._ocr_image(png(1000, 800))
    assert (3000, 2400) in fake.sizes          # main read still enlarged to about 3000 px wide
    assert (4000, 3200) in fake.sizes          # UK pass still 4x for small images