"""
eval_final.py - the final accuracy numbers, measured on the REAL app (Week 4)

eval.py measures Tesseract alone. This script sends every labelled sample through the same code as the live site
(POST /upload: LlamaParse agentic + Gemini hybrid + all the clean-up steps + barcode + UDI check) and scores the
answers against samples/ground_truth.json with the same rules as eval.py.

Run from the backend folder (venv active; GEMINI_API_KEY and LLAMA_CLOUD_API_KEY set in this window, by setkey.bat):
    python eval_final.py                          # all labelled images
    python eval_final.py --only label_03.png label_12.png
    python eval_final.py --delay 6                # seconds to wait between labels that used the AI (free-tier limits)

Credits: LlamaParse agentic = 10 per page, so about 10 x (number of labels) the first time. The answers are saved in
samples/.ocr_cache/eval_app.db, so running it again is free. Your own scan history (medlabel.db) is not touched.

Outputs
    ../final_results.md           the table for the README / write-up (commit this)
    ../final_results.json         per-label detail (git-ignored)
"""
import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

import database
from eval import FIELDS, GT_FILE, ROOT, SAMPLES, CACHE, judge, mime_for, pct

CACHE.mkdir(parents=True, exist_ok=True)
database.DB_PATH = str(CACHE / "eval_app.db")          # a private database: no pollution of medlabel.db

import main as app_module                              # noqa: E402  (after DB_PATH is changed on purpose)
from fastapi.testclient import TestClient              # noqa: E402


def run(args):
    if not GT_FILE.exists():
        sys.exit(f"{GT_FILE} not found")
    gt_all = json.loads(GT_FILE.read_text(encoding="utf-8"))
    names = [n for n in sorted(gt_all) if (SAMPLES / n).exists()]
    if args.only:
        names = [n for n in names if n in args.only]
    if not names:
        sys.exit("No labelled images found in samples/")

    counts = {f: {"TP": 0, "TN": 0, "WRONG": 0, "MISSED": 0, "SPURIOUS": 0} for f in FIELDS}
    details, best_ok, sources, failures = {}, 0, {}, []
    t0 = time.time()

    with TestClient(app_module.app) as client:
        for i, name in enumerate(names, 1):
            path, gt = SAMPLES / name, gt_all[name]
            started = time.time()
            r = client.post("/upload", files={"file": (name, path.read_bytes(), mime_for(path))})
            if r.status_code != 200:
                failures.append(f"{name}: HTTP {r.status_code} {r.text[:120]}")
                print(f"[{i}/{len(names)}] {name:14s} FAILED  HTTP {r.status_code}")
                continue
            body = r.json()
            fields = body.get("extracted_fields") or {}
            best = body.get("best_match")
            ocr = (body.get("engine") or {}).get("ocr") or {}
            source = ocr.get("source", "?")
            sources[source] = sources.get(source, 0) + 1

            per_field = {}
            for f in FIELDS:
                outcome = judge(f, gt.get(f), fields.get(f))
                counts[f][outcome] += 1
                per_field[f] = {"truth": gt.get(f), "pred": fields.get(f), "outcome": outcome}
            ok = best == gt.get("best_match")
            best_ok += ok
            details[name] = {"fields": per_field, "best_match": {"truth": gt.get("best_match"), "pred": best, "ok": ok},
                             "ocr_source": source, "ocr_cached": bool(ocr.get("cached")),
                             "seconds": round(time.time() - started, 1)}
            bad = [f for f in FIELDS if per_field[f]["outcome"] in ("WRONG", "MISSED", "SPURIOUS")]
            print(f"[{i}/{len(names)}] {name:14s} {source:10s} {'cached' if ocr.get('cached') else f'{time.time()-started:4.1f}s':>7s}"
                  f"  best_match {str(best):6s} ({'ok' if ok else 'expected ' + str(gt.get('best_match'))})  problems: {len(bad)}")
            if not ocr.get("cached") and i < len(names):
                time.sleep(args.delay)                 # be kind to the free AI quota

    done = len(details)
    if not done:
        sys.exit("No label could be scanned:\n" + "\n".join(failures))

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
                     f"{pct(c['TP'] + c['TN'], done)} | {pct(c['TP'], present)} | {pct(c['TP'], predicted)} |")
    present = tot["TP"] + tot["WRONG"] + tot["MISSED"]
    predicted = tot["TP"] + tot["WRONG"] + tot["SPURIOUS"]
    lines.append(f"| **All fields** | {present} | {tot['TP']} | {tot['WRONG']} | {tot['MISSED']} | {tot['SPURIOUS']} | "
                 f"{pct(tot['TP'] + tot['TN'], done * len(FIELDS))} | {pct(tot['TP'], present)} | {pct(tot['TP'], predicted)} |")
    table = "\n".join(lines)

    src_text = ", ".join(f"{k}: {v}" for k, v in sorted(sources.items()))
    summary = (f"Labels scanned: {done} of {len(names)}   Best-match country accuracy: {best_ok}/{done} ({pct(best_ok, done)})   "
               f"Text read by - {src_text}   Total time: {time.time() - t0:.0f}s")
    legend = ("Correct = right value found. Wrong = a value was reported but it is not the printed one. "
              "Missed = on the label but nothing found. Spurious = reported although the label has no such field. "
              "Accuracy counts correctly empty fields as right; Recall = Correct / On label; "
              "Precision = Correct / (Correct + Wrong + Spurious).")
    print("\n" + table + "\n\n" + summary + "\n" + legend)
    if failures:
        print("\nNot scanned:\n" + "\n".join(failures))

    md = (f"# Final accuracy on the real app ({date.today().isoformat()})\n\n"
          "Every sample was sent through the same code as the live site (`POST /upload`).\n\n"
          f"{summary}\n\n{table}\n\n{legend}\n\n"
          "## Best-match country, per label\n\n| Label | Expected | Predicted | OK |\n|---|---|---|---|\n" +
          "\n".join(f"| {k} | {v['best_match']['truth']} | {v['best_match']['pred']} | {'yes' if v['best_match']['ok'] else 'NO'} |"
                    for k, v in details.items()) + "\n")
    Path(args.md).write_text(md, encoding="utf-8")
    (ROOT / "final_results.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {args.md}\nWrote {ROOT / 'final_results.json'} (details per label)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="only these image file names")
    ap.add_argument("--delay", type=float, default=6.0, help="seconds between labels that used the AI")
    ap.add_argument("--md", default=str(ROOT / "final_results.md"), help="where to write the markdown table")
    run(ap.parse_args())