"""
report.py - the downloadable compliance report (PDF) for one scan (Week 4, Days 2-3).

build_pdf(result) takes the same JSON the /upload endpoint returned (fields, scores, explanations, confidence,
UDI check ...) and returns the bytes of an A4 PDF: summary, extracted fields, and for every country what was
found, what failed with why / how to fix / source, and what to check by eye.

Nothing here reads the network or the database. Every value is XML-escaped before it goes into a Paragraph, and
Japanese text is drawn with a built-in Japanese font (no font file needed), so labels in Japanese print correctly.
"""
import io
import re
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

COUNTRIES = ("USA", "UK", "India", "Japan")
FIELD_ORDER = ["Device Name", "Manufacturer", "UDI", "Lot Number", "Expiry Date", "Warnings", "Storage Conditions",
               "MAH", "UK Responsible Person", "License Numbers", "Rx Only", "UKCA Mark", "CE Mark"]
JP_FONT = "HeiseiKakuGo-W5"
CJK = re.compile(r"([\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]+)")
NAVY, GREY, RED, GREEN, AMBER = (colors.HexColor(c) for c in ("#0b2e59", "#5b6770", "#b42318", "#067647", "#b54708"))
MAX_TEXT = 1500                        # one cell never grows past this many characters

_registered = False


def _fonts():
    global _registered
    if not _registered:
        pdfmetrics.registerFont(UnicodeCIDFont(JP_FONT))
        _registered = True


def safe(value, limit=MAX_TEXT) -> str:
    """Text for a Paragraph: any value -> short, XML-escaped string, with Japanese runs in the Japanese font."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value)).strip()
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    parts = CJK.split(text)
    return "".join(f'<font name="{JP_FONT}">{escape(p)}</font>' if i % 2 else escape(p) for i, p in enumerate(parts))


def _styles():
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=9, leading=12.5,
                          alignment=TA_LEFT)
    return {
        "body": body,
        "small": ParagraphStyle("small", parent=body, fontSize=7.5, leading=10, textColor=GREY),
        "cell": ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11),
        "head": ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", fontSize=8, textColor=colors.white),
        "title": ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=NAVY),
        "h2": ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=NAVY,
                             spaceBefore=12, spaceAfter=5),
        "h3": ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=7,
                             spaceAfter=3),
    }


def _table(rows, widths, header=True, extra=None):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cfd6dc")),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY)]
    table.setStyle(TableStyle(style + (extra or [])))
    return table


def verdict_for(percentage) -> str:
    """Same thresholds as the Results page."""
    try:
        p = float(percentage)
    except (TypeError, ValueError):
        return "FAIL"
    return "PASS" if p >= 80 else "PARTIAL" if p >= 50 else "FAIL"


def _colored(text, color):
    return f'<font color="{color.hexval().replace("0x", "#")}">{text}</font>'


def _source_line(rule) -> str:
    src = (rule.get("source") or {})
    ref = safe(src.get("reference"), 300)
    if not ref:
        return ""
    flag = "" if src.get("status") == "read" else _colored(" (source not verified)", AMBER)
    url = src.get("url")
    link = f'<br/><font size="7" color="#5b6770">{escape(str(url))}</font>' if isinstance(url, str) and url.startswith("http") else ""
    return f"{ref}{flag}{link}"


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    canvas.drawString(18 * mm, 10 * mm, "MedLabel Verify - compliance report. Not legal advice; check the cited sources.")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf(result: dict) -> bytes:
    """The report for one scan result, as PDF bytes. Missing parts of `result` are skipped, never an error."""
    _fonts()
    st = _styles()
    result = result if isinstance(result, dict) else {}
    fields = result.get("extracted_fields") or {}
    compliance = result.get("compliance") or {}
    explanations = result.get("explanations") or {}
    confidence = result.get("confidence") or {}
    best = result.get("best_match") if result.get("best_match") in compliance else next(iter(compliance), None)
    ocr = (result.get("engine") or {}).get("ocr") or {}
    udi_check = result.get("udi_check") or {}

    story = [Paragraph("Compliance report", st["title"]), Spacer(1, 3),
             Paragraph("MedLabel Verify · medical device label check", st["small"]), Spacer(1, 8)]

    reading = "LlamaParse" + (f" ({safe(ocr.get('tier'))})" if ocr.get("tier") else "") if ocr.get("source") == "llamaparse" \
        else "Tesseract OCR" if ocr else ""
    meta = [("Date", datetime.now().strftime("%Y-%m-%d %H:%M")), ("Label file", result.get("file_name")),
            ("Scan number", result.get("scan_id")), ("Device chosen", result.get("device")),
            ("Label read with", reading), ("Fields read by", (result.get("engine") or {}).get("used"))]
    rows = [[Paragraph(safe(k), st["cell"]), Paragraph(safe(v), st["cell"])] for k, v in meta if v not in (None, "")]
    if rows:
        story.append(_table(rows, [38 * mm, 136 * mm], header=False,
                            extra=[("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2f5"))]))

    # ---- summary
    story.append(Paragraph("Summary", st["h2"]))
    if best:
        pct = compliance[best].get("percentage")
        v = verdict_for(pct)
        vcol = GREEN if v == "PASS" else AMBER if v == "PARTIAL" else RED
        story.append(Paragraph(
            f"Best match: <b>{safe(best)}</b> at <b>{safe(pct)}%</b> - verdict "
            f"{_colored('<b>' + v + '</b>', vcol)} (PASS 80% or more, PARTIAL 50% or more, otherwise FAIL).", st["body"]))
    story.append(Paragraph(
        "The score is the share of a country's required items found on the label. Items that need a person to check "
        "by eye count as not found until confirmed, and items a country does not require for this label are left out.",
        st["small"]))
    story.append(Spacer(1, 4))
    head = [Paragraph(h, st["head"]) for h in ("Country", "Found", "Missing", "Check by eye", "Score", "Verdict")]
    rows = [head]
    for c in COUNTRIES:
        s = compliance.get(c)
        if not isinstance(s, dict):
            continue
        v = verdict_for(s.get("percentage"))
        rows.append([Paragraph(safe(c) + (" (best match)" if c == best else ""), st["cell"]),
                     Paragraph(str(len(s.get("found") or [])), st["cell"]),
                     Paragraph(str(len(s.get("missing") or [])), st["cell"]),
                     Paragraph(str(len(s.get("manual_check") or [])), st["cell"]),
                     Paragraph(f"{safe(s.get('percentage'))}%", st["cell"]), Paragraph(v, st["cell"])])
    if len(rows) > 1:
        story.append(_table(rows, [42 * mm, 20 * mm, 22 * mm, 30 * mm, 24 * mm, 36 * mm]))

    # ---- extracted fields
    story.append(Paragraph("Fields read from the label", st["h2"]))
    rows = [[Paragraph(h, st["head"]) for h in ("Field", "Value", "Confidence")]]
    names = [f for f in FIELD_ORDER if f in fields] + [f for f in fields if f not in FIELD_ORDER]
    for f in names:
        value = fields.get(f)
        shown = Paragraph(safe(value), st["cell"]) if value else Paragraph(_colored("not found", GREY), st["cell"])
        conf = confidence.get(f) if value else None
        rows.append([Paragraph(safe(f), st["cell"]), shown, Paragraph(safe(conf).capitalize() if conf else "", st["cell"])])
    if len(rows) > 1:
        story.append(_table(rows, [42 * mm, 107 * mm, 25 * mm]))
        story.append(Paragraph("Confidence: High = the regex reader and the AI agree (or a barcode was decoded); "
                               "Medium = only one reader found it; Low = the two disagree.", st["small"]))
    if udi_check.get("message"):
        story.append(Paragraph("UDI check", st["h3"]))
        story.append(Paragraph(safe(udi_check.get("message")), st["body"]))

    # ---- one section per country, best match first
    order = ([best] if best else []) + [c for c in COUNTRIES if c != best]
    for c in order:
        s = compliance.get(c)
        if not isinstance(s, dict):
            continue
        block = [Paragraph(f"{safe(c)} - {safe(s.get('percentage'))}%", st["h2"])]
        found, missing = s.get("found") or [], s.get("missing") or []
        block.append(Paragraph("<b>Found:</b> " + (safe(found) or "nothing"), st["body"]))
        block.append(Paragraph("<b>Missing:</b> " + (_colored(safe(missing), RED) if missing else "nothing"), st["body"]))
        if s.get("not_required"):
            block.append(Paragraph("<b>Not required for this label:</b> " + safe(s.get("not_required")), st["body"]))
        story.append(KeepTogether(block))

        rules = explanations.get(c) or []
        failed = [r for r in rules if r.get("status") == "fail"]
        manual = [r for r in rules if r.get("status") == "manual"]
        if failed:
            story.append(Paragraph("What failed and how to fix it", st["h3"]))
            rows = [[Paragraph(h, st["head"]) for h in ("Rule", "Why it is required", "How to fix", "Source")]]
            for r in failed:
                sev = safe(r.get("severity"))
                cond = f"<br/><font size='7' color='#5b6770'>{safe(r.get('condition'), 200)}</font>" if r.get("condition") else ""
                rows.append([Paragraph(f"<b>{safe(r.get('title'), 200)}</b><br/><font size='7' color='#5b6770'>{sev}</font>{cond}", st["cell"]),
                             Paragraph(safe(r.get("why")), st["cell"]), Paragraph(safe(r.get("how_to_fix")), st["cell"]),
                             Paragraph(_source_line(r), st["cell"])])
            story.append(_table(rows, [30 * mm, 52 * mm, 48 * mm, 44 * mm]))
        elif missing:
            story.append(Paragraph("No written explanation is available for the missing items of this country.", st["small"]))
        if manual:
            story.append(Paragraph("Check these by eye", st["h3"]))
            rows = [[Paragraph(h, st["head"]) for h in ("Item", "What to check", "Source")]]
            for r in manual:
                rows.append([Paragraph(f"<b>{safe(r.get('title'), 200)}</b>", st["cell"]),
                             Paragraph(safe(r.get("how_to_fix")), st["cell"]), Paragraph(_source_line(r), st["cell"])])
            story.append(_table(rows, [45 * mm, 85 * mm, 44 * mm]))

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "This report restates public labelling rules and was produced by software that reads label images with OCR and AI. "
        "Readings can be wrong and rules change. It is not legal advice: check the cited sources and the regulator's "
        "current requirements before relying on it.", st["small"]))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title="MedLabel Verify compliance report", author="MedLabel Verify")
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()