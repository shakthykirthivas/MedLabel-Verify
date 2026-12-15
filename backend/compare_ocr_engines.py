"""
compare_ocr_engines.py - Tesseract vs LlamaParse (Cost Effective, Agentic) on the labelled samples (Week 3, Days 1-2)

Run from the backend folder (venv active; GEMINI_API_KEY and LLAMA_CLOUD_API_KEY set in this window,
for example with setkey.bat):
    python compare_ocr_engines.py                         # tesseract + cost_effective + agentic, all labels
    python compare_ocr_engines.py --tiers agentic         # only one LlamaParse tier
    python compare_ocr_engines.py --only label_03.png label_05.png
    python compare_ocr_engines.py --refresh-llama         # parse again (uses credits); otherwise answers are cached
    python compare_ocr_engines.py --delay 6               # seconds between AI calls (free-tier limits)

For every source the text is run through the SAME extraction (regex, and regex + AI hybrid as the app does)
and scored against samples/ground_truth.json with the same rules as eval.py, so the sources are comparable.
The barcode reader is left out on purpose: it does not depend on the OCR source.

Credits: Cost Effective = 3 per page, Agentic = 10 per page; the free plan has 10,000 a month. A full run on
12 one-page labels is about 12 x (3 + 10) = 156 credits. LlamaParse answers are cached on disk, so re-runs are free.

Outputs
    ../ocr_engines_comparison.md      the table to paste in the pull request (commit this)
    ../ocr_engines_results.json       per-label detail (git-ignored)
    ../samples/.llama_cache/          LlamaParse answers, by tier (git-ignored)
"""
import argparse
import json
import sys
import time
from datetime import date

import ai_extractor
import llama_parse_engine as lp
import ocr_engine
from eval import FIELDS, GT_FILE, ROOT, SAMPLES, as_text, get_ocr_text, judge, mime_for, pct
from eval_engines import cached_ai

LLAMA_CACHE = SAMPLES / ".llama_cache"
OUTCOMES = ("TP", "TN", "WRONG", "MISSED", "SPURIOUS")


def llama_text(path, tier, refresh):
    """(result dict, from_cache). Successful LlamaParse answers are cached on disk by tier."""
    cache_file = LLAMA_CACHE / tier / (path.stem + ".json")
    if cache_file.exists() and not refresh:
        return json.loads(cache_file.read_text(encoding="utf-8")), True
    result = lp.parse(path.read_bytes(), path.name, mime_for(path), tier=tier)
    if result["ok"]:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result, False


def tesseract_text(path, use_cache=False):
    if use_cache:                                   # reuse the OCR text cached by eval.py (no timing)
        text = get_ocr_text(path, False)
        text = text[0] if isinstance(text, tuple) else text
        return {"ok": bool(text.strip()), "text": text, "seconds": 0, "credits": 0, "pages": 1,
                "error": None, "tier": None}
    started = time.time()
    text = ocr_engine.extract_text(path.read_bytes(), mime_for(path))
    return {"ok": bool(text.strip()), "text": text, "seconds": round(time.time() - started, 2),
            "credits": 0, "pages": 1, "error": None, "tier": None}


def score(truth, fields):
    out = {}
    for f in FIELDS:
        out[f] = judge(f, truth.get(f), fields.get(f))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="only these image file names")
    ap.add_argument("--tiers", nargs="*", default=["cost_effective", "agentic"], choices=list(lp.TIERS))
    ap.add_argument("--refresh-llama", action="store_true", help="parse again with LlamaParse (uses credits)")
    ap.add_argument("--refresh-ai", action="store_true", help="ignore cached AI answers")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds to wait after each AI call")
    ap.add_argument("--cached-tesseract", action="store_true",
                    help="reuse the cached Tesseract text instead of running it again (faster; no Tesseract timing)")
    ap.add_argument("--md", default=str(ROOT / "ocr_engines_comparison.md"))
    args = ap.parse_args()

    if not lp.is_available():
        sys.exit("LlamaParse is not available: install it with  python -m pip install \"llama-cloud>=2.21\"  "
                 "and set LLAMA_CLOUD_API_KEY in this window.")

    gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
    names = [n for n in sorted(gt) if (SAMPLES / n).exists() and (not args.only or n in args.only)]
    if not names:
        sys.exit("No labelled images found.")
    sources = ["tesseract"] + [f"llamaparse:{t}" for t in args.tiers]
    budget = sum(lp.CREDITS_PER_PAGE[t] for t in args.tiers) * len(names)
    print(f"{len(names)} labels, sources: {', '.join(sources)}. Worst case {budget} LlamaParse credits "
          f"(cached answers cost nothing).\n")

    counts = {s: {f: dict.fromkeys(OUTCOMES, 0) for f in FIELDS} for s in sources}
    hybrid_counts = {s: {f: dict.fromkeys(OUTCOMES, 0) for f in FIELDS} for s in sources}
    seconds = {s: 0.0 for s in sources}
    credits = {s: 0.0 for s in sources}
    failures = {s: [] for s in sources}
    symbols_seen = {}
    details = {}
    t0 = time.time()

    for i, name in enumerate(names, 1):
        path, truth = SAMPLES / name, gt[name]
        details[name] = {}
        line = f"[{i}/{len(names)}] {name:14s}"
        for source in sources:
            if source == "tesseract":
                read = tesseract_text(path, args.cached_tesseract)
                cached = False
            else:
                tier = source.split(":")[1]
                read, cached = llama_text(path, tier, args.refresh_llama)
            if not read["ok"]:
                failures[source].append(f"{name} ({read['error']})")
                regex_fields = {f: None for f in FIELDS}
                hybrid_fields = regex_fields
                text = ""
            else:
                text = read["text"]
                regex_fields = ocr_engine.parse_fields(text)
                ai, ai_cached = cached_ai(text, args.refresh_ai, args.delay)
                hybrid_fields = ai_extractor.merge_hybrid(regex_fields, ai["fields"]) if ai["ok"] else regex_fields
                if not ai["ok"]:
                    failures[source].append(f"{name} (AI {ai['error']}; regex used)")
                if source != "tesseract":              # same step the live app does
                    hybrid_fields = dict(hybrid_fields)
                    merged = lp.merge_warnings(hybrid_fields.get("Warnings"), lp.detect_symbols(text))
                    hybrid_fields["Warnings"] = merged or hybrid_fields.get("Warnings")
            r_scores, h_scores = score(truth, regex_fields), score(truth, hybrid_fields)
            for f in FIELDS:
                counts[source][f][r_scores[f]] += 1
                hybrid_counts[source][f][h_scores[f]] += 1
            seconds[source] += read["seconds"] or 0
            credits[source] += read["credits"] or 0
            problems = sum(1 for f in FIELDS if h_scores[f] in ("WRONG", "MISSED", "SPURIOUS"))
            line += f"  {source.split(':')[-1][:6]:>6s} {read['seconds'] or 0:5.1f}s {'cache' if cached else '     '} p{problems:2d}"
            syms = lp.detect_symbols(text) if source == "llamaparse:agentic" and text else []
            if syms:
                for s in syms:
                    symbols_seen.setdefault(s["name"], []).append(name)
            details[name][source] = {"seconds": read["seconds"], "credits": read["credits"], "ok": read["ok"],
                                     "error": read["error"], "text_length": len(text),
                                     "regex": r_scores, "hybrid": h_scores,
                                     "values": {f: {"truth": as_text(truth.get(f)), "hybrid": hybrid_fields.get(f),
                                                    "regex": regex_fields.get(f), "outcome": h_scores[f]}
                                                for f in FIELDS if h_scores[f] not in ("TN",)},
                                     "symbols": [s["name"] for s in syms],
                                     "symbols_named_by_parser": [s["name"] for s in syms if s["named_by_parser"]]}
        print(line)

    n = len(names)

    def totals(table, source):
        tot = dict.fromkeys(OUTCOMES, 0)
        for f in FIELDS:
            for k in tot:
                tot[k] += table[source][f][k]
        return tot

    def acc(t):
        return pct(t["TP"] + t["TN"], n * len(FIELDS))

    rows = ["| Source | Hybrid accuracy | Regex-only accuracy | Correct | Wrong | Missed | Spurious | Avg seconds / label | Credits used |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    hybrid_acc = {}
    for s in sources:
        h, r = totals(hybrid_counts, s), totals(counts, s)
        hybrid_acc[s] = (h["TP"] + h["TN"]) / (n * len(FIELDS))
        rows.append(f"| {s} | {acc(h)} | {acc(r)} | {h['TP']} | {h['WRONG']} | {h['MISSED']} | {h['SPURIOUS']} | "
                    f"{seconds[s] / n:.1f} | {credits[s]:.0f} |")
    overall = "\n".join(rows)

    head = "| Field (hybrid accuracy) | " + " | ".join(sources) + " |\n|---|" + "---:|" * len(sources)
    field_rows = "\n".join(
        f"| {f} | " + " | ".join(pct(hybrid_counts[s][f]["TP"] + hybrid_counts[s][f]["TN"], n) for s in sources) + " |"
        for f in FIELDS)

    sym_lines = ""
    if "llamaparse:agentic" in sources:
        if symbols_seen:
            sym_lines = "\n".join(f"| {name} | {len(set(labels))} of {n} | {', '.join(sorted(set(labels)))} |"
                                  for name, labels in sorted(symbols_seen.items(), key=lambda kv: -len(set(kv[1]))))
            sym_lines = ("\n## Symbols found in the Agentic output\n\n| Symbol (ISO 15223-1 / marks) | Labels | Which |\n|---|---:|---|\n"
                         + sym_lines + "\n")
        else:
            sym_lines = "\n## Symbols found in the Agentic output\n\nNone detected.\n"

    best = max(sources, key=lambda s: (round(hybrid_acc[s], 3), -seconds[s]))
    base = hybrid_acc["tesseract"]
    notes = [f"Labels: {n}. Same extraction (regex, and regex + {ai_extractor.provider()} hybrid) on every source; barcode reading left out.",
             f"Highest hybrid accuracy: {best} ({hybrid_acc[best] * 100:.0f}%) vs Tesseract {base * 100:.0f}%.",
             "Credits: Cost Effective 3 and Agentic 10 per page (LlamaParse pricing); counted from the job when LlamaParse reports it, "
             "else estimated per page. LlamaParse answers are cached, so cached labels show their original credits and time."]
    for s, items in failures.items():
        if items:
            notes.append(f"{s}: " + ", ".join(items))
    md = (f"# OCR source comparison ({date.today().isoformat()})\n\n" + "\n".join(f"- {x}" for x in notes) +
          f"\n\n## Overall\n\n{overall}\n\n## Field accuracy by source\n\n{head}\n{field_rows}\n{sym_lines}")
    from pathlib import Path
    Path(args.md).write_text(md, encoding="utf-8")
    (ROOT / "ocr_engines_results.json").write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n" + overall + "\n\n" + head + "\n" + field_rows + ("\n" + sym_lines if sym_lines else ""))
    print(f"\nTotal time {time.time() - t0:.0f}s. Wrote {args.md}")


if __name__ == "__main__":
    main()