"""
eval.py - measure how well the OCR + parsing pipeline matches samples/ground_truth.json

Run from the backend folder (venv active):
    python eval.py                 # run on every labelled image, print the table
    python eval.py --refresh       # ignore cached OCR text (use after changing OCR code)
    python eval.py --only label_03.png label_12.png

It runs exactly what POST /upload runs today (ocr_engine.extract_text, parse_fields,
compliance.score_all_countries, compliance.best_match) and compares each field with
your hand-written ground truth. Nothing here is tuned to make the numbers look good.

Outputs
    ../baseline.md        markdown table (commit this - it is your recorded baseline)
    ../eval_results.json  per-label detail (git-ignored)
    ../samples/.ocr_cache OCR text cache, keyed by image hash (git-ignored)
"""
import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import compliance
import ocr_engine

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
GT_FILE = SAMPLES / "ground_truth.json"
CACHE = SAMPLES / ".ocr_cache"

FIELDS = [
    "Device Name", "Manufacturer", "UDI", "Lot Number", "Expiry Date",
    "Warnings", "Storage Conditions", "MAH", "UK Responsible Person",
    "License Numbers", "Rx Only", "UKCA Mark", "CE Mark",
]
# Only "is it present?" is scored (the exact wording of a mark such as "CE 0123" varies).
PRESENCE = {"Rx Only", "UKCA Mark", "CE Mark"}
# Free text: normalised similarity is accepted. Everything else must match exactly
# after ignoring case, spaces and punctuation.
FUZZY = {"Device Name", "Manufacturer", "UK Responsible Person", "MAH",
         "Warnings", "Storage Conditions"}


# Lists of items (separated by ";"): scored by how many of the real items were found, not by exact wording.
LIST_FIELDS = {"Warnings", "Storage Conditions"}


def _item_key(item):
    item = re.sub(r"(?i)^\s*(temperature|humidity|atmospheric pressure|additional)\s*:\s*", "", item)
    return norm(item)


def _synonym_key(item):
    """Wordings of the same warning ("Do not reuse", "Single Use") share one key."""
    pairs = (("reuse", "single_use"), ("singleuse", "single_use"), ("resteril", "resterilize"),
             ("packageisdamaged", "damaged"), ("undamaged", "damaged"), ("consultinstructions", "ifu"),
             ("instructionsforuse", "ifu"), ("sunlight", "sunlight"), ("keepdry", "dry"), ("caution", "caution"),
             ("sterile", "sterile"))
    k = norm(item)
    for needle, key in pairs:
        if needle in k:
            return key
    return None


def _item_recall(truth, pred):
    items = [i for i in re.split(r"[;\n]+", truth) if _item_key(i)]
    if not items:
        return 0.0
    pred_items = [i for i in re.split(r"[;\n]+", pred) if _item_key(i)]
    pred_keys = [_item_key(i) for i in pred_items]
    pred_syn = {_synonym_key(i) for i in pred_items} - {None}
    hit = 0
    for item in items:
        k, syn = _item_key(item), _synonym_key(item)
        if (syn and syn in pred_syn) or any(k in pk or pk in k for pk in pred_keys):
            hit += 1
    return hit / len(items)


def norm(s):
    return re.sub(r"[\W_]+", "", str(s).casefold())


def as_text(v):
    """Ground truth may be plain text, a list (e.g. symbols) or a dict (e.g. storage ranges)."""
    if v is None:
        return ""
    if isinstance(v, list):
        return "; ".join(str(x) for x in v)
    if isinstance(v, dict):
        return "; ".join(f"{k}: {x}" for k, x in v.items())
    return str(v)


def judge(field, gt, pred):
    g = as_text(gt).strip()
    p = pred.strip() if isinstance(pred, str) else ""
    if not g and not p:
        return "TN"            # correctly found nothing
    if not g:
        return "SPURIOUS"      # reported something that is not on the label
    if not p:
        return "MISSED"        # label has it, pipeline found nothing
    if field in PRESENCE:
        return "TP"
    ng, npred = norm(g), norm(p)
    if ng == npred:
        return "TP"
    if field in LIST_FIELDS and _item_recall(g, p) >= 0.5:
        return "TP"            # a list of warnings / storage limits: at least half of the real items found
    if field in FUZZY:
        short, long_ = sorted((ng, npred), key=len)
        if short and short in long_ and len(short) / len(long_) >= 0.7:
            return "TP"
        if SequenceMatcher(None, ng, npred).ratio() >= 0.8:
            return "TP"
    return "WRONG"             # reported a value, but not the right one


def mime_for(path):
    ext = path.suffix.lower()
    return "application/pdf" if ext == ".pdf" else "image/" + ("jpeg" if ext in (".jpg", ".jpeg") else ext.lstrip("."))


def get_ocr_text(path, refresh):
    data = path.read_bytes()
    key = hashlib.sha1(data).hexdigest()
    cache_file = CACHE / (key + ".txt")
    if cache_file.exists() and not refresh:
        return cache_file.read_text(encoding="utf-8"), True
    text = ocr_engine.extract_text(data, mime_for(path))
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(text or "", encoding="utf-8")
    return text or "", False


def pct(n, d):
    return "-" if d == 0 else f"{100.0 * n / d:.0f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="ignore the OCR cache")
    ap.add_argument("--only", nargs="*", help="only these image file names")
    ap.add_argument("--md", default=str(ROOT / "baseline.md"), help="where to write the markdown table")
    args = ap.parse_args()

    if not ocr_engine.TESSERACT_OK:
        sys.exit("Tesseract is not available - install it (see setup steps) before running eval.py")
    if not GT_FILE.exists():
        sys.exit(f"{GT_FILE} not found")

    gt_all = json.loads(GT_FILE.read_text(encoding="utf-8"))
    names = [n for n in sorted(gt_all) if (SAMPLES / n).exists()]
    if args.only:
        names = [n for n in names if n in args.only]
    if not names:
        sys.exit("No labelled images found in samples/")

    counts = {f: {"TP": 0, "TN": 0, "WRONG": 0, "MISSED": 0, "SPURIOUS": 0} for f in FIELDS}
    details, best_ok, used_cache = {}, 0, 0
    t0 = time.time()

    for i, name in enumerate(names, 1):
        gt = gt_all[name]
        start = time.time()
        text, cached = get_ocr_text(SAMPLES / name, args.refresh)
        used_cache += cached
        fields = ocr_engine.parse_fields(text) if text.strip() else {}
        scores = compliance.score_all_countries(fields)
        best = compliance.best_match(scores, fields, text)   # same call as main.py

        per_field = {}
        for f in FIELDS:
            outcome = judge(f, gt.get(f), fields.get(f))
            counts[f][outcome] += 1
            per_field[f] = {"truth": gt.get(f), "pred": fields.get(f), "outcome": outcome}
        ok = best == gt.get("best_match")
        best_ok += ok
        details[name] = {"fields": per_field, "best_match": {"truth": gt.get("best_match"), "pred": best, "ok": ok},
                         "ocr_chars": len(text), "seconds": round(time.time() - start, 1), "ocr_cached": cached}
        bad = [f for f in FIELDS if per_field[f]["outcome"] in ("WRONG", "MISSED", "SPURIOUS")]
        print(f"[{i}/{len(names)}] {name:14s} {'cached' if cached else f'{time.time()-start:4.1f}s':>7s}  "
              f"best_match {best:5s} ({'ok' if ok else 'expected ' + str(gt.get('best_match'))})  problems: {len(bad)}")

    # ---- table -------------------------------------------------------------
    n = len(names)
    lines = ["| Field | On label | Correct | Wrong | Missed | Spurious | Accuracy | Recall | Precision |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    tot = {"TP": 0, "TN": 0, "WRONG": 0, "MISSED": 0, "SPURIOUS": 0}
    for f in FIELDS:
        c = counts[f]
        for k in tot:
            tot[k] += c[k]
        present = c["TP"] + c["WRONG"] + c["MISSED"]
        predicted = c["TP"] + c["WRONG"] + c["SPURIOUS"]
        lines.append(f"| {f} | {present} | {c['TP']} | {c['WRONG']} | {c['MISSED']} | {c['SPURIOUS']} | "
                     f"{pct(c['TP'] + c['TN'], n)} | {pct(c['TP'], present)} | {pct(c['TP'], predicted)} |")
    present = tot["TP"] + tot["WRONG"] + tot["MISSED"]
    predicted = tot["TP"] + tot["WRONG"] + tot["SPURIOUS"]
    lines.append(f"| **All fields** | {present} | {tot['TP']} | {tot['WRONG']} | {tot['MISSED']} | {tot['SPURIOUS']} | "
                 f"{pct(tot['TP'] + tot['TN'], n * len(FIELDS))} | {pct(tot['TP'], present)} | {pct(tot['TP'], predicted)} |")
    table = "\n".join(lines)

    summary = (f"Labels: {n}   Best-match country accuracy: {best_ok}/{n} ({pct(best_ok, n)})   "
               f"Total time: {time.time() - t0:.0f}s")
    legend = ("Correct = right value found. Wrong = a value was reported but it is not the printed one. "
              "Missed = on the label but nothing found. Spurious = reported although the label has no such field. "
              "Accuracy counts correctly empty fields as right; Recall = Correct / On label; "
              "Precision = Correct / (Correct + Wrong + Spurious).")
    print("\n" + table + "\n\n" + summary + "\n" + legend)
    if used_cache:
        print(f"\n({used_cache} of {n} OCR results came from the cache; use --refresh after changing OCR code.)")

    note = ("> Note: Warnings and Storage Conditions are mostly printed as symbols on these samples. "
            "Tesseract cannot read symbols, so those two fields are expected to score low until the "
            "Week 3 AI reading.")
    md = (f"# Baseline accuracy ({date.today().isoformat()})\n\n{note}\n\n{summary}\n\n{table}\n\n{legend}\n\n"
          "## Best-match country, per label\n\n| Label | Expected | Predicted | OK |\n|---|---|---|---|\n" +
          "\n".join(f"| {k} | {v['best_match']['truth']} | {v['best_match']['pred']} | {'yes' if v['best_match']['ok'] else 'NO'} |"
                    for k, v in details.items()) + "\n")
    Path(args.md).write_text(md, encoding="utf-8")
    (ROOT / "eval_results.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {args.md}\nWrote {ROOT / 'eval_results.json'} (details per label)")


if __name__ == "__main__":
    main()