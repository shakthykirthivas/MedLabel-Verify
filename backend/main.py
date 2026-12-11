from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio
import hashlib
import os
import logging
import database
import ocr_engine
import compliance
import udi
import storage
import ai_extractor
import barcode

# Configure logging so OCR debug output is visible
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    await database.init_db()
    if storage.is_enabled():
        logger.info("Storage: ON  (bucket=%s, endpoint=%s)", os.getenv("S3_BUCKET"),
                    os.getenv("S3_ENDPOINT_URL") or "AWS default")
    else:
        logger.info("Storage: OFF (S3_BUCKET is not set in this process)")
    logger.info("Barcode reader: %s", "ON" if barcode.BARCODE_OK else "OFF (pyzbar or libzbar0 is missing)")
    yield

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/search")
async def search(device: str):
    result = await database.search_device(device)
    if not result:
        return {"error": "Device not found", "device": None}
    return {"device": result, "requirements": result.pop("requirements")}

@app.get("/requirements")
async def requirements():
    """Single source of truth for per-country label requirements (used by the frontend)."""
    return {
        country: {
            "full_name": compliance.COUNTRY_META[country]["full_name"],
            "flag": compliance.COUNTRY_META[country]["flag"],
            "required": fields,
            "manual_check": [f for f in fields if f in compliance.MANUAL_CHECK_FIELDS],
        }
        for country, fields in compliance.COUNTRY_RULES.items()
    }

@app.post("/upload")
async def upload(file: UploadFile = File(...), device: str = Form(None),
                 engine: str = Query("hybrid", pattern="^(regex|ai|hybrid)$")):
    logger.info("Upload received: filename=%s, content_type=%s", file.filename, file.content_type)
    contents = await file.read()
    logger.info("File size: %d bytes", len(contents))

    # Optional: the user picked a device first -> use that device's own requirements.
    picked = await database.get_device_rules(device) if device else None
    device_name, device_rules = picked if picked else (None, None)

    # Keep the original image in the private bucket (skipped if S3 is not configured).
    sha256 = hashlib.sha256(contents).hexdigest()
    stored = await storage.save_file_async(file.filename, contents, file.content_type, sha256)
    s3_key = stored["key"] if stored else None

    async def finish(result):
        """Record the scan, then add scan_id and a 15-minute image link to the response."""
        try:
            result["scan_id"] = await database.save_scan(s3_key, file.filename, sha256, result)
        except Exception:                                      # noqa: BLE001 - never break the upload
            logger.exception("Could not record scan")
            result["scan_id"] = None
        result["image_url"] = await storage.get_url_async(s3_key)
        return result

    raw_text = ocr_engine.extract_text(contents, file.content_type)
    if not raw_text or not raw_text.strip():
        logger.warning("OCR returned empty text for file: %s", file.filename)
        return await finish({
            "error": None,
            "raw_text": "",
            "extracted_fields": {k: None for k in [
                "Device Name", "Manufacturer", "UDI", "Lot Number",
                "Expiry Date", "Warnings", "Storage Conditions", "MAH",
                "UK Responsible Person", "License Numbers", "Rx Only",
                "UKCA Mark", "CE Mark",
            ]},
            "compliance": compliance.score_all_countries({}, device_rules),
            "device": device_name,
            "best_match": "USA",
            "udi_check": {"status": "no_udi", "message": "No UDI was found on this label.",
                          "parts": None, "gudid": None},
        })

    logger.info("OCR extracted %d characters of text", len(raw_text))
    fields = ocr_engine.parse_fields(raw_text)
    # engine=hybrid (default): AI + regex per-field rules. ai: AI only. regex: no AI. Any AI failure falls back to regex.
    fields, engine_info = await asyncio.to_thread(ai_extractor.run_engine, engine, raw_text, fields)
    logger.info("Engine: requested=%s used=%s note=%s", engine, engine_info["used"], engine_info["note"])
    # A barcode that can be decoded from the image beats OCR for UDI, Lot Number and Expiry Date.
    decoded = None
    if (file.content_type or "").startswith("image/"):
        decoded = await asyncio.to_thread(barcode.decode_image, contents)
    fields = barcode.apply(fields, decoded)
    engine_info["barcode"] = bool(decoded)
    if decoded:
        logger.info("Barcode: %s", decoded["udi"])
    elif not barcode.BARCODE_OK:
        logger.info("Barcode: reader is OFF (pyzbar or the libzbar0 system library is missing)")
    else:
        logger.info("Barcode: none decoded (reader is ON, no GS1 barcode found in this image)")
    logger.info("Parsed fields: %s", {k: (v[:60] + '...' if v and len(v) > 60 else v) for k, v in fields.items()})

    scores = compliance.score_all_countries(fields, device_rules)
    best = compliance.best_match(scores, fields, raw_text)

    # Split the UDI, validate its check digit and look it up in FDA GUDID (never breaks the upload)
    udi_check = await udi.check_udi_async(fields.get("UDI"), fields, raw_text)
    logger.info("UDI check: %s", udi_check["status"])

    return await finish({
        "extracted_fields": fields,
        "compliance": scores,
        "best_match": best,
        "device": device_name,
        "engine": engine_info,
        "udi_check": udi_check,
        "raw_text": raw_text
    })

@app.get("/scans/{scan_id}")
async def get_scan(scan_id: int):
    """A past scan with its saved results and a fresh 15-minute link to the stored image."""
    scan = await database.get_scan(scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    scan["image_url"] = await storage.get_url_async(scan["s3_key"])
    return scan

@app.post("/debug-ocr")
async def debug_ocr(file: UploadFile = File(...)):
    contents = await file.read()
    raw_text = ocr_engine.extract_text(contents, file.content_type)
    fields = ocr_engine.parse_fields(raw_text)
    return {"raw_text": raw_text, "parsed_fields": fields}