# OCR source comparison (2026-12-15)

- Labels: 12. Same extraction (regex, and regex + gemini hybrid) on every source; barcode reading left out.
- Highest hybrid accuracy: llamaparse:agentic (92%) vs Tesseract 79%.
- Credits: Cost Effective 3 and Agentic 10 per page (LlamaParse pricing); counted from the job when LlamaParse reports it, else estimated per page. LlamaParse answers are cached, so cached labels show their original credits and time.

## Overall

| Source | Hybrid accuracy | Regex-only accuracy | Correct | Wrong | Missed | Spurious | Avg seconds / label | Credits used |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| tesseract | 79% | 68% | 35 | 11 | 19 | 3 | 0.0 | 0 |
| llamaparse:cost_effective | 84% | 75% | 43 | 15 | 7 | 3 | 9.0 | 36 |
| llamaparse:agentic | 92% | 75% | 55 | 6 | 4 | 3 | 7.2 | 120 |

## Field accuracy by source

| Field (hybrid accuracy) | tesseract | llamaparse:cost_effective | llamaparse:agentic |
|---|---:|---:|---:|
| Device Name | 75% | 75% | 92% |
| Manufacturer | 75% | 75% | 92% |
| UDI | 83% | 83% | 100% |
| Lot Number | 100% | 100% | 100% |
| Expiry Date | 92% | 83% | 92% |
| Warnings | 33% | 50% | 67% |
| Storage Conditions | 50% | 50% | 92% |
| MAH | 92% | 92% | 92% |
| UK Responsible Person | 92% | 92% | 92% |
| License Numbers | 92% | 100% | 100% |
| Rx Only | 75% | 92% | 75% |
| UKCA Mark | 92% | 100% | 100% |
| CE Mark | 75% | 100% | 100% |

## Symbols found in the Agentic output

| Symbol (ISO 15223-1 / marks) | Labels | Which |
|---|---:|---|
| Manufacturer | 10 of 12 | label_01.png, label_02.png, label_04.png, label_05.png, label_06.png, label_07.png, label_08.png, label_09.png, label_10.png, label_12.png |
| Consult instructions for use | 7 of 12 | label_01.png, label_02.png, label_03.png, label_04.png, label_06.png, label_08.png, label_09.png |
| Do not use if package is damaged | 6 of 12 | label_01.png, label_03.png, label_04.png, label_06.png, label_08.png, label_09.png |
| Do not re-use (single use) | 6 of 12 | label_01.png, label_03.png, label_04.png, label_06.png, label_07.png, label_08.png |
| CE mark | 6 of 12 | label_02.png, label_03.png, label_06.png, label_07.png, label_08.png, label_09.png |
| Batch code | 5 of 12 | label_02.png, label_03.png, label_04.png, label_06.png, label_07.png |
| Keep dry | 5 of 12 | label_04.png, label_06.png, label_07.png, label_08.png, label_09.png |
| Sterile | 4 of 12 | label_01.png, label_03.png, label_04.png, label_06.png |
| Caution | 4 of 12 | label_01.png, label_03.png, label_04.png, label_06.png |
| Unique device identifier | 4 of 12 | label_01.png, label_02.png, label_08.png, label_09.png |
| Use-by date | 4 of 12 | label_02.png, label_03.png, label_04.png, label_06.png |
| Temperature limit | 4 of 12 | label_03.png, label_07.png, label_08.png, label_09.png |
| Medical device | 4 of 12 | label_06.png, label_08.png, label_09.png, label_10.png |
| Do not resterilize | 3 of 12 | label_01.png, label_04.png, label_06.png |
| Catalogue number | 3 of 12 | label_02.png, label_04.png, label_07.png |
| Humidity limitation | 3 of 12 | label_03.png, label_08.png, label_09.png |
| Keep away from sunlight | 3 of 12 | label_04.png, label_06.png, label_07.png |
| UKCA mark | 2 of 12 | label_06.png, label_07.png |
| Atmospheric pressure limitation | 2 of 12 | label_08.png, label_09.png |
| Date of manufacture | 1 of 12 | label_04.png |
