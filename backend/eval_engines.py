"""
eval_engines.py - compare the regex, AI and hybrid engines on samples/ground_truth.json (Week 2, Day 5)

Run from the backend folder (venv active, and GEMINI_API_KEY or PARALLEL_API_KEY set in this window):
    python eval_engines.py                    # all labelled images
    python eval_engines.py --only label_03.png label_05.png
    python eval_engines.py --refresh-ai       # ignore cached AI answers (they are cached on disk)
    python eval_engines.py --delay 6          # seconds to wait between AI calls (free-tier rate limits)

It reuses the OCR text cached by eval.py, runs the three engines on the SAME text and scores them
with the same rules as eval.py, so the numbers are directly comparable.

Outputs
    ../comparison.md             the table to paste in the pull request (commit this)
    ../eval_engines_results.json per-label detail (git-ignored)
    ../samples/.ai_cache/        AI answers cached by text hash, so re-runs do not use free quota
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import date
from pathlib import Path

import ai_extractor
import barcode
import compliance
import ocr_engine
from eval import FIELDS, GT_FILE, ROOT, SAMPLES, get_ocr_text, judge, pct

AI_CACHE = SAMPLES / ".ai_cache"
ENGINES = ["regex", "ai", "hybrid"]


def cached_ai(text, refresh, delay):
    """AI result for this OCR text; cached on disk (successful answers only)."""
    provider = ai_extractor.provider()
    key = hashlib.sha1(f"{provider}|{ai_extractor.os.getenv('GEMINI_MODEL', '')}|{text}".encode("utf-8")).hexdigest()
    cache_file = AI_CACHE / (key + ".json")
    if cache_file.exists() and not refresh:
        return json.loads(cache_file.read_text(encoding="utf-8")), True
    result = ai_extractor.extract(text)
    if result["error"] == "rate_limited":            # free quota: wait once and try again
        print("      rate limited - waiting 30s and retrying once")
        time.sleep(30)
        ai_extractor.clear_cache()
        result = ai_extractor.extract(text)
    if result["ok"]:
        AI_CACHE.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    time.sleep(delay)
    return result, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="only these image file names")
    ap.add_argument("--refresh-ai", action="store_true", help="ignore cached AI answers")
    ap.add_argument("--refresh-ocr", action="store_true", help="ignore cached OCR text")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between AI calls")
    ap.add_argument("--barcode", action="store_true",
                    help="let a decoded barcode override UDI / Lot / Expiry for every engine (as the app does)")
    ap.add_argument("--md", default=str(ROOT / "comparison.md"), help="where to write the markdown table")
    args = ap.parse_args()

    if not ai_extractor.provider():
        sys.exit("No AI key found in this window. Set GEMINI_API_KEY (or PARALLEL_API_KEY) first, "
                 "in the same Command Prompt window you run this from.")
    if not ocr_engine.TESSERACT_OK:
        sys.exit("Tesseract is not available - install it before running this.")
    gt_all = json.loads(GT_FILE.read_text(encoding="utf-8"))
    names = [n for n in sorted(gt_all) if (SAMPLES / n).exists()]
    if args.only:
        names = [n for n in names if n in args.only]
    if not names:
        sys.exit("No labelled images found in samples/")

    counts = {e: {f: {"TP": 0, "TN": 0, "WRONG": 0, "MISSED": 0, "SPURIOUS": 0} for f in FIELDS} for e in ENGINES}
    best_ok = {e: 0 for e in ENGINES}
    details, ai_failed, ai_dropped = {}, [], 0
    t0 = time.time()

    for i, name in enumerate(names, 1):
        gt = gt_all[name]
        text, _ = get_ocr_text(SAMPLES / name, args.refresh_ocr)
        regex_fields = ocr_engine.parse_fields(text) if text.strip() else {}
        if text.strip():
            ai_result, from_cache = cached_ai(text, args.refresh_ai, args.delay)
        else:
            ai_result, from_cache = {"ok": False, "fields": None, "error": "empty_text", "dropped": [], "seconds": 0}, True
        ai_fields = ai_result["fields"] if ai_result["ok"] else None
        if not ai_result["ok"]:
            ai_failed.append(f"{name} ({ai_result['error']})")
        ai_dropped += len(ai_result.get("dropped") or [])

        # An engine that failed behaves as the app would: it falls back to the regex result.
        per_engine = {
            "regex": regex_fields,
            "ai": ai_fields if ai_fields is not None else regex_fields,
            "hybrid": ai_extractor.merge_hybrid(regex_fields, ai_fields) if ai_fields is not None else regex_fields,
        }
        if args.barcode:
            decoded = barcode.decode_image((SAMPLES / name).read_bytes())
            per_engine = {k: barcode.apply(v, decoded) for k, v in per_engine.items()}
        row = {}
        for engine, fields in per_engine.items():
            outcomes = {}
            for f in FIELDS:
                outcome = judge(f, gt.get(f), fields.get(f))
                counts[engine][f][outcome] += 1
                outcomes[f] = {"pred": fields.get(f), "outcome": outcome}
            best = compliance.best_match(compliance.score_all_countries(fields), fields, text)
            best_ok[engine] += best == gt.get("best_match")
            row[engine] = {"fields": outcomes, "best_match": best}
        details[name] = {"truth": {f: gt.get(f) for f in FIELDS}, "ai_error": ai_result["error"],
                         "ai_dropped": ai_result.get("dropped"), "engines": row}
        problems = {e: sum(1 for f in FIELDS if row[e]["fields"][f]["outcome"] in ("WRONG", "MISSED", "SPURIOUS"))
                    for e in ENGINES}
        status = "cached" if from_cache else f"{ai_result['seconds']:.1f}s"
        print(f"[{i}/{len(names)}] {name:14s} AI {status:>7s} {'ok' if ai_result['ok'] else ai_result['error']:>12s}"
              f"   problems  regex {problems['regex']:2d}  ai {problems['ai']:2d}  hybrid {problems['hybrid']:2d}")

    n = len(names)

    def totals(engine):
        tot = {"TP": 0, "TN": 0, "WRONG": 0, "MISSED": 0, "SPURIOUS": 0}
        for f in FIELDS:
            for k in tot:
                tot[k] += counts[engine][f][k]
        return tot

    def acc(engine, f):
        c = counts[engine][f]
        return pct(c["TP"] + c["TN"], n)

    head = "| Field | " + " | ".join(ENGINES) + " |\n|---|" + "---:|" * len(ENGINES)
    field_rows = "\n".join(f"| {f} | " + " | ".join(acc(e, f) for e in ENGINES) + " |" for f in FIELDS)

    def summary_row(label, fn):
        return f"| {label} | " + " | ".join(fn(totals(e), e) for e in ENGINES) + " |"

    def recall(t, e):
        present = t["TP"] + t["WRONG"] + t["MISSED"]
        return pct(t["TP"], present)

    def precision(t, e):
        predicted = t["TP"] + t["WRONG"] + t["SPURIOUS"]
        return pct(t["TP"], predicted)

    overall = "\n".join([
        "| Measure | " + " | ".join(ENGINES) + " |", "|---|" + "---:|" * len(ENGINES),
        summary_row("Field accuracy (empty-when-empty counts)", lambda t, e: pct(t["TP"] + t["TN"], n * len(FIELDS))),
        summary_row("Recall (found / on label)", recall),
        summary_row("Precision (correct / reported)", precision),
        summary_row("Correct", lambda t, e: str(t["TP"])),
        summary_row("Wrong value", lambda t, e: str(t["WRONG"])),
        summary_row("Missed", lambda t, e: str(t["MISSED"])),
        summary_row("Spurious", lambda t, e: str(t["SPURIOUS"])),
        summary_row("Best-match country", lambda t, e: f"{best_ok[e]}/{n}"),
    ])

    provider = ai_extractor.provider()
    notes = [f"AI provider: {provider}" + (f" ({ai_extractor.os.getenv('GEMINI_MODEL') or ai_extractor.DEFAULT_GEMINI_MODEL})"
                                           if provider == "gemini" else ""),
             f"Labels: {n}. All three engines read the same cached OCR text, so differences come from the extraction step only.",
             f"AI values dropped because they were not in the label text: {ai_dropped}."]
    if ai_failed:
        notes.append("AI failed on: " + ", ".join(ai_failed) + " (counted as the regex result, as the app does).")
    notes.append("Warnings and Storage Conditions are mostly printed as symbols; text OCR cannot read those, "
                 "so they stay low for every engine until the Week 3 image reading.")
    md = (f"# Regex vs AI vs hybrid ({date.today().isoformat()})\n\n" + "\n".join(f"- {x}" for x in notes) +
          f"\n\n## Overall\n\n{overall}\n\n## Field accuracy per engine\n\n{head}\n{field_rows}\n")
    Path(args.md).write_text(md, encoding="utf-8")
    (ROOT / "eval_engines_results.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n" + overall + "\n\n" + head + "\n" + field_rows)
    print(f"\nTotal time {time.time() - t0:.0f}s. Wrote {args.md}")


if __name__ == "__main__":
    main()