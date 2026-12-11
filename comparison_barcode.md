# Regex vs AI vs hybrid (2026-12-11)

- AI provider: gemini (gemini-3.5-flash-lite)
- Labels: 12. All three engines read the same cached OCR text, so differences come from the extraction step only.
- AI values dropped because they were not in the label text: 2.
- Warnings and Storage Conditions are mostly printed as symbols; text OCR cannot read those, so they stay low for every engine until the Week 3 image reading.

## Overall

| Measure | regex | ai | hybrid |
|---|---:|---:|---:|
| Field accuracy (empty-when-empty counts) | 70% | 80% | 80% |
| Recall (found / on label) | 35% | 55% | 57% |
| Precision (correct / reported) | 53% | 80% | 76% |
| Correct | 23 | 36 | 37 |
| Wrong value | 15 | 7 | 9 |
| Missed | 27 | 22 | 19 |
| Spurious | 5 | 2 | 3 |
| Best-match country | 11/12 | 10/12 | 11/12 |

## Field accuracy per engine

| Field | regex | ai | hybrid |
|---|---:|---:|---:|
| Device Name | 8% | 75% | 75% |
| Manufacturer | 50% | 75% | 75% |
| UDI | 92% | 100% | 100% |
| Lot Number | 100% | 100% | 100% |
| Expiry Date | 83% | 100% | 92% |
| Warnings | 33% | 33% | 33% |
| Storage Conditions | 50% | 50% | 50% |
| MAH | 92% | 92% | 92% |
| UK Responsible Person | 92% | 92% | 92% |
| License Numbers | 92% | 92% | 92% |
| Rx Only | 67% | 75% | 75% |
| UKCA Mark | 92% | 83% | 92% |
| CE Mark | 58% | 75% | 75% |
