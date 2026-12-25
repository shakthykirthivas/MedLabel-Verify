from fastapi import Body, Response, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio
import json
import hashlib
import os
import logging
import database
import ocr_engine
import compliance
import udi
import storage
import ai_extractor
import llama_parse_engine
import barcode
import rules_engine
import updates
import ask_regulations
import report
import upload_limits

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

# Only our own website may call this API from a browser. Set ALLOWED_ORIGINS (comma-separated) to change the list,
# for example when the site gets its own domain.
DEFAULT_ORIGINS = ["https://med-label-verify.vercel.app", "http://localhost:3000", "http://127.0.0.1:3000"]


def allowed_origins() -> list:
    raw = os.getenv("ALLOWED_ORIGINS", "")
    listed = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    return listed or DEFAULT_ORIGINS


app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

@app.get("/search")
async def search(device: str):
    result = await database.search_device(device)
    if not result:
        return {"error": "Device not found", "device": None}
    return {"device": result, "requirements": result.pop("requirements")}

@app.get("/devices")
async def devices():
    """The supported devices (name and category). The website builds its search list and dropdown from this."""
    return await database.get_all_devices()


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

@app.get("/rules")
async def rules():
    """The label rules per country, with their sources (rules.json)."""
    return {"about": rules_engine.about(), "rules": rules_engine.load_rules()}

@app.get("/updates")
async def regulatory_updates(refresh: bool = False):
    """Recent labelling updates from the official FDA, MHRA, CDSCO and PMDA sites (cached 6 hours)."""
    return await asyncio.to_thread(updates.get_updates, refresh)


@app.post("/ask")
async def ask(payload: dict = Body(...)):
    """Answer a question about label rules, using only rules.json. Body: {"question": "..."}"""
    question = payload.get("question") if isinstance(payload, dict) else None
    return await asyncio.to_thread(ask_regulations.ask, question if isinstance(question, str) else "")


@app.post("/upload")
async def upload(file: UploadFile = File(...), device: str = Form(None),
                 engine: str = Query(None, pattern="^(regex|ai|hybrid|llamaparse)$"),
                 tier: str = Query(None, pattern="^(fast|cost_effective|agentic|agentic_plus)$")):
    logger.info("Upload received: filename=%s, content_type=%s", file.filename, file.content_type)
    contents = await upload_limits.read_limited(file)            # 413 when over the size limit
    ctype = upload_limits.check_upload(file.filename, file.content_type, contents)   # 400 empty / 415 wrong kind
    logger.info("File size: %d bytes, type %s", len(contents), ctype)
    if engine is None:      # default: LlamaParse when it is set up (key + library), otherwise the Tesseract hybrid
        engine = "llamaparse" if llama_parse_engine.is_available() else "hybrid"

    # Optional: the user picked a device first -> use that device's own requirements.
    picked = await database.get_device_rules(device) if device else None
    device_name, device_rules = picked if picked else (None, None)

    # Keep the original image in the private bucket (skipped if S3 is not configured).
    sha256 = hashlib.sha256(contents).hexdigest()
    stored = await storage.save_file_async(file.filename, contents, ctype, sha256)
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

    # engine=llamaparse reads the label with LlamaParse; if that fails, Tesseract is used instead.
    # The extraction step after it is the normal hybrid one.
    ocr_info = {"source": "tesseract", "tier": None, "pages": None, "seconds": None,
                "credits": None, "credits_estimated": False, "note": None, "cached": False}
    raw_text = ""
    if engine == "llamaparse":
        lp = await asyncio.to_thread(llama_parse_engine.parse, contents, file.filename,
                                     ctype, tier, sha256)
        if lp["ok"]:
            raw_text = lp["text"]
            ocr_info.update(source="llamaparse", tier=lp["tier"], pages=lp["pages"], seconds=lp["seconds"],
                            credits=lp["credits"], credits_estimated=lp["credits_estimated"],
                            cached=bool(lp.get("cached")))
            if lp["error"]:
                ocr_info["note"] = f"LlamaParse partly failed ({lp['error']})."
        else:
            ocr_info["note"] = f"LlamaParse unavailable ({lp['error']}); used Tesseract instead."
            logger.warning("LlamaParse unavailable (%s); falling back to Tesseract", lp["error"])
    if not raw_text.strip():
        raw_text = ocr_engine.extract_text(contents, ctype)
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
            "best_match": None,          # nothing was read, so no country can be the best match
            "udi_check": {"status": "no_udi", "message": "No UDI was found on this label.",
                          "parts": None, "gudid": None},
        })

    logger.info("OCR extracted %d characters of text", len(raw_text))
    fields = ocr_engine.parse_fields(raw_text)
    regex_fields = dict(fields)
    # engine=hybrid (default): AI + regex per-field rules. ai: AI only. regex: no AI. Any AI failure falls back to regex.
    extraction = "hybrid" if engine == "llamaparse" else engine
    fields, engine_info = await asyncio.to_thread(ai_extractor.run_engine, extraction, raw_text, fields)
    fields = {k: ai_extractor.strip_markdown(v) for k, v in fields.items()}
    fields = ai_extractor.clean_symbol_values(fields)
    fields = ai_extractor.drop_udi_without_digits(fields)
    fields = ai_extractor.drop_production_date_as_expiry(fields)
    fields = ai_extractor.mah_from_japanese_header(raw_text, fields)
    ai_fields = engine_info.pop("ai_fields", None)
    engine_info["requested"] = engine
    engine_info["ocr"] = ocr_info
    symbols = llama_parse_engine.detect_symbols(raw_text) if ocr_info["source"] == "llamaparse" else []
    if symbols:     # the symbols the parser saw are warnings too: list them with what the AI read
        fields["Warnings"] = llama_parse_engine.merge_warnings(fields.get("Warnings"), symbols) or fields.get("Warnings")
    logger.info("OCR source: %s tier=%s pages=%s seconds=%s credits=%s note=%s", ocr_info["source"], ocr_info["tier"],
                ocr_info["pages"], ocr_info["seconds"], ocr_info["credits"], ocr_info["note"])
    logger.info("Engine: requested=%s used=%s note=%s", engine, engine_info["used"], engine_info["note"])
    # A barcode that can be decoded from the image beats OCR for UDI, Lot Number and Expiry Date.
    decoded = None
    if (ctype or "").startswith("image/"):
        decoded = await asyncio.to_thread(barcode.decode_image, contents)
    fields = barcode.apply(fields, decoded)
    engine_info["barcode"] = bool(decoded)
    confidence = ai_extractor.field_confidence(regex_fields, ai_fields, fields)
    if decoded:                                     # a decoded barcode is exact, not a guess
        for name in ("UDI", "Lot Number", "Expiry Date"):
            if name in confidence:
                confidence[name] = "high"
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
        "symbols": symbols,
        "explanations": rules_engine.evaluate(fields),
        "confidence": confidence,
        "udi_check": udi_check,
        "raw_text": raw_text
    })

MAX_REPORT_BYTES = 400_000


@app.post("/report")
async def compliance_report(payload: dict = Body(...)):
    """The compliance report (PDF) for a scan result. Body: the /upload response (plus optional file_name)."""
    try:
        size = len(json.dumps(payload))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="The scan result could not be read.")
    if size > MAX_REPORT_BYTES:
        raise HTTPException(status_code=413, detail="The scan result is too large for a report.")
    if not isinstance(payload.get("compliance"), dict) or not payload["compliance"]:
        raise HTTPException(status_code=422, detail="This is not a scan result: there are no compliance scores.")
    payload = {k: v for k, v in payload.items() if k != "raw_text"}
    try:
        pdf = await asyncio.to_thread(report.build_pdf, payload)
    except Exception:                                            # noqa: BLE001
        logger.exception("Report could not be built")
        raise HTTPException(status_code=500, detail="The report could not be built.")
    name = "medlabel-report" + (f"-{int(payload['scan_id'])}" if isinstance(payload.get("scan_id"), int) else "") + ".pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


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