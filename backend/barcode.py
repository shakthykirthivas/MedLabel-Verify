"""Read the GS1 barcode on a label directly from the image (Week 2 Day 5 stretch).

OCR reads the small digits printed under a barcode and sometimes gets a letter wrong (the O in
"P00553986X" read as "PO"). The barcode itself is machine-readable, so when one can be decoded
it is more trustworthy than OCR for UDI, Lot Number and Expiry Date.

Needs the optional `pyzbar` package and the native zbar library. If either is missing, or no
barcode can be read, everything here quietly returns nothing and the app carries on with OCR.
pyzbar reads Code 128 / GS1-128, EAN and QR codes; it cannot read DataMatrix codes.
"""
import io
import logging
import re

import udi

logger = logging.getLogger("medlabel.barcode")

try:                                                    # optional dependency
    from pyzbar import pyzbar
    from PIL import Image
    BARCODE_OK = True
except Exception:                                       # noqa: BLE001 - ImportError or missing zbar DLL
    pyzbar = None
    BARCODE_OK = False

GS = "\x1d"                                             # GS1 group separator after a variable-length element
FIXED = {"01": 14, "11": 6, "13": 6, "15": 6, "17": 6}  # application identifier -> data length
VARIABLE = ("10", "21")                                 # lot, serial: run to the separator or the end
ORDER = ("01", "11", "13", "15", "17", "10", "21")


def parse_bare_gs1(data: str):
    """Split the text of a GS1 barcode that has no brackets, e.g. 0100643169862999172302241 0P0055...
    Returns {AI: value} or None unless the whole string is understood."""
    pos, out = 0, {}
    data = data or ""
    while pos < len(data):
        if data[pos] == GS:
            pos += 1
            continue
        ai = data[pos:pos + 2]
        if ai in FIXED:
            length = FIXED[ai]
            value = data[pos + 2:pos + 2 + length]
            if len(value) != length or not value.isdigit():
                return None
            out.setdefault(ai, value)
            pos += 2 + length
        elif ai in VARIABLE:
            end = data.find(GS, pos + 2)
            end = len(data) if end == -1 else end
            value = data[pos + 2:end]
            if not value or not re.fullmatch(r"[\x21-\x7e]+", value):
                return None
            out.setdefault(ai, value)
            pos = end
        else:
            return None                                 # not a GS1 string (for example a plain EAN-13)
    return out or None


def _decode_strings(image_bytes: bytes):
    """Every barcode text pyzbar can read (tries the image at 1x, 2x and 3x). Tests replace this."""
    if not BARCODE_OK:
        return []
    img = Image.open(io.BytesIO(image_bytes)).convert("L")
    found = []
    for scale in (1, 2, 3):
        view = img if scale == 1 else img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
        for symbol in pyzbar.decode(view):
            text = symbol.data.decode("utf-8", "replace")
            if text not in found:
                found.append(text)
        if found:
            break
    return found


def decode_image(image_bytes: bytes):
    """Return {"elements": {AI: value}, "udi": "(01)..(17)..(10)..", "raw": [...]} or None.

    Several barcodes on one label (one per element string) are merged. The GTIN check digit
    must be valid, otherwise the result is ignored."""
    try:
        raw = _decode_strings(image_bytes)
    except Exception as exc:                            # noqa: BLE001 - never break an upload
        logger.info("Barcode decode skipped: %s", type(exc).__name__)
        return None
    elements = {}
    for text in raw:
        parsed = parse_bare_gs1(text)
        if parsed:
            for ai, value in parsed.items():
                elements.setdefault(ai, value)
    gtin = elements.get("01")
    if not gtin or not udi.gtin_is_valid(gtin):
        return None
    text = "".join(f"({ai}){elements[ai]}" for ai in ORDER if ai in elements)
    return {"elements": elements, "udi": text, "raw": raw}


def apply(fields: dict, decoded) -> dict:
    """Let the decoded barcode override UDI, Lot Number and Expiry Date. Returns a new dict."""
    if not decoded:
        return fields
    out = dict(fields)
    el = decoded["elements"]
    out["UDI"] = decoded["udi"]
    if el.get("10"):
        out["Lot Number"] = el["10"]
    expiry = udi._gs1_date(el.get("17", ""))
    if expiry:
        out["Expiry Date"] = expiry
    return out