# MedLabel Verify

Upload a photo or PDF of a medical-device label. MedLabel Verify reads it, then checks it against the labelling rules of **USA (FDA), UK (MHRA), India (CDSCO) and Japan (PMDA/MHLW)**. For every country it shows what was found, what is missing, why each rule exists, how to fix it, and which law it comes from.

- Live site: https://med-label-verify.vercel.app
- Backend API: https://medlabel-verify.onrender.com (free plan: the first request after a quiet period can take about a minute while it wakes up)

> **Not legal advice.** The tool restates public labelling rules and reads labels with OCR and AI. Readings can be wrong and rules change. Always check the cited source and the regulator's current requirements.

## Screenshots

| | |
|---|---|
| ![Home page](docs/screenshots/home.png) | ![Results page](docs/screenshots/results.png) |
| Upload a photo or PDF | Compliance result with a score per country |
| ![Why panel](docs/screenshots/why-panel.png) | ![PDF report](docs/screenshots/report.png) |
| "Why?" panel: rule, fix and source | Downloadable PDF compliance report |
| ![What's new](docs/screenshots/whats-new.png) | ![Ask the regulations](docs/screenshots/ask.png) |
| Latest updates from the regulators | Ask the regulations (chatbot) |

## Features

**Reading the label**
- Text is read with **LlamaParse** (agentic mode, with camera-photo correction). If LlamaParse is unavailable the app falls back to **Tesseract** automatically.
- A **Gemini** model and rule-based (regex) readers work together (hybrid). Each field gets a confidence badge: High = both agree or a barcode was decoded, Medium = one reader found it, Low = they disagree.
- GS1 barcodes are decoded, the **UDI** is split into its parts, its check digit is validated, and it is looked up in the **FDA GUDID** database.
- Japanese labels are supported (Japanese-language fields such as the marketing authorization holder).
- Printed symbols (do not re-use, keep dry, temperature limit, CE mark and so on) are read and listed as warnings.

**Checking the rules**
- Rules live in `backend/rules.json`: one entry per rule with the country, the field, why it is required, how to fix it, its severity and the exact legal source. Sources were read from the law text; one rule (Japan notification number) is marked as a common-practice check, not a confirmed legal rule.
- Every item the score can call "missing" is backed by a rule in `rules.json` (a test checks this), so a failed item always comes with a reason and a legal source. For example, UDI is scored for the USA only: UK and Indian law do not require it on the label today.
- The score is the share of a country's required items found. Items that need a person to check by eye count as not found until confirmed, and items a country does not require for this label are left out. PASS is 80% or more, PARTIAL is 50% or more, otherwise FAIL.
- Pick a device first and its own requirements are used.

**Around the scan**
- **PDF compliance report** (fields, scores, failures, fixes and sources).
- **Upload limits**: JPG, PNG, WebP, TIFF or PDF, up to 10 MB, checked by file name, declared type and the file's first bytes, with clear error messages.
- **Saved results**: LlamaParse and Gemini answers are cached by image hash, so scanning the same file again spends no credits.
- **What's new**: recent labelling updates from the FDA, MHRA, CDSCO and PMDA, summarised by Gemini and cached for 6 hours.
- **Ask the regulations**: a chatbot that answers from the app's own rules and pages, says when it is adding general background, and declines off-topic questions.

## How it works

```
photo / PDF -> upload checks -> LlamaParse (or Tesseract) -> text
            -> barcode reader + regex + Gemini (hybrid) -> fields + confidence
            -> clean-up steps -> UDI check (GUDID)
            -> rules engine (rules.json) -> score per country -> best match
            -> results page / PDF report
```

Stack: **FastAPI** + SQLite (backend, Docker on Render), **React** (frontend, Vercel), Tesseract, LlamaParse, Gemini, ReportLab.

## Run it on your computer

You need Python 3.10 or newer (the tests run on 3.11 and 3.14 in GitHub Actions; the macOS built-in Python 3.9 does not work), Node.js, [Tesseract](https://github.com/tesseract-ocr/tesseract) (with the Japanese language data), [Poppler](https://poppler.freedesktop.org/) (to open PDFs) and the zbar library (barcodes).

```
# backend
cd backend
python -m venv venv
venv\scripts\activate            # Windows (Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
set GEMINI_API_KEY=your-key       # see the table below
set LLAMA_CLOUD_API_KEY=your-key
python -m uvicorn main:app --reload

# frontend (second window)
cd frontend
npm install
npm start                         # http://localhost:3000
```

The app also works with no keys at all: it then uses Tesseract and the regex reader only.

### Settings (environment variables)

Never commit keys. Locally keep them in a git-ignored file; on Render use the service's Environment page.

| Name | Needed? | What it does |
|---|---|---|
| `GEMINI_API_KEY` | recommended | Gemini key (free tier) for the AI reader, the chatbot and the update summaries |
| `LLAMA_CLOUD_API_KEY` | recommended | LlamaParse key; without it Tesseract is used |
| `LLAMAPARSE_TIER` | no | `fast`, `cost_effective`, `agentic` (default) or `agentic_plus` |
| `GEMINI_MODEL` | no | Gemini model name (default `gemini-3.5-flash-lite`) |
| `MAX_UPLOAD_MB` | no | Upload size limit (default 10) |
| `ALLOWED_ORIGINS` | no | Comma-separated websites allowed to call the API (default: the live site and localhost:3000) |
| `AI_TIMEOUT_SECONDS`, `LLAMAPARSE_TIMEOUT_SECONDS` | no | How long to wait for the AI services |
| `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | no | Keep original uploads in a private bucket (storage is off when `S3_BUCKET` is unset) |

### Tests

```
cd backend
pip install -r requirements-dev.txt     # the app packages plus pytest, httpx and moto
python -m pytest -q
```

More than 300 tests (backend: 312, frontend: 8), none of which call a paid service. GitHub Actions runs them on every pull request (`.github/workflows/tests.yml`).

## Accuracy

Measured on 12 real labels (USA, UK, India and Japan) that were read by hand into `samples/ground_truth.json`. `eval.py` measures Tesseract alone; `eval_final.py` sends every label through the real app (`POST /upload`).

| | Before (Tesseract only, 2026-12-04) | Final (LlamaParse + Gemini hybrid, 2026-12-27) |
|---|---:|---:|
| Fields correct (empty fields counted) | 68% | **93%** |
| Recall (printed fields that were found) | 31% | **88%** |
| Precision (reported values that were right) | 47% | **85%** |
| Best-match country | 11 / 12 | 11 / 12 |

Per field (final): UDI, Lot Number, Expiry Date, MAH, License Numbers, UKCA mark and CE mark reach 100% recall; Device Name 88%; Manufacturer 90%; Storage Conditions 83%; Rx Only 80%; Warnings 62%; UK Responsible Person 0% (one label). The full table is in [`final_results.md`](final_results.md) and the starting point in [`baseline.md`](baseline.md). AI answers vary a little from run to run, so read these as "about 93%".

The scoring was aligned with `rules.json` after the baseline was taken. That change affects the percentages shown per country, not how well fields are read, so the numbers above are unaffected. Twelve labels is a small test set: it shows the direction, not a guarantee.

## Known limits

- **CDSCO (India) updates cannot be read from Render.** The Indian government site does not answer requests from foreign servers, so on the live site the "What's new" page shows a friendly message for India. It works when the backend runs on an Indian connection (for example locally).
- **FDA updates** are read through the US Federal Register API because fda.gov refuses Render's requests. On some computers an antivirus that scans HTTPS can block this call; certificate checking is never switched off.
- **Gemini replaces Parallel AI.** The original plan used Parallel for live updates, but Parallel needs a credit card. Gemini's free tier does the same job here. **LlamaExtract** was looked at and skipped: LlamaParse plus Gemini already covers it.
- **Saved results last only while the server runs on Render's free plan**, because its disk is wiped on every restart or redeploy. On your own computer they last for good.
- **The UK has no device-name rule** in the rule set because UK law has no explicit device-name requirement; USA (over-the-counter devices only), India and Japan do.
- Free hosting means slow first requests, and free AI plans have rate limits, so scans can occasionally fall back to the simpler reader.
- **Warnings** are the weakest field (62% recall), and the "Regulations" page and chatbot text are a summary written from the same rules, not legal advice.
- Rules need a regular review: this is a snapshot of the law, not a live legal database.

## Project layout

```
backend/    FastAPI app, rules.json, readers, tests, eval scripts
frontend/   React app (pages: Home, Results, Regulations, Help)
samples/    12 labelled sample labels and ground_truth.json
.github/    GitHub Actions workflow that runs the tests
```