# Regex vs AI vs hybrid (2026-12-10)

- AI provider: gemini (gemini-3.5-flash-lite)
- Labels: 12. All three engines read the same cached OCR text, so differences come from the extraction step only.
- AI values dropped because they were not in the label text: 1.
- Warnings and Storage Conditions are mostly printed as symbols; text OCR cannot read those, so they stay low for every engine until the Week 3 image reading.

## Overall

| Measure | regex | ai | hybrid |
|---|---:|---:|---:|
| Field accuracy (empty-when-empty counts) | 68% | 79% | 79% |
| Recall (found / on label) | 31% | 52% | 54% |
| Precision (correct / reported) | 47% | 76% | 73% |
| Correct | 20 | 34 | 35 |
| Wrong value | 18 | 9 | 10 |
| Missed | 27 | 22 | 20 |
| Spurious | 5 | 2 | 3 |
| Best-match country | 11/12 | 11/12 | 11/12 |

## Field accuracy per engine

| Field | regex | ai | hybrid |
|---|---:|---:|---:|
| Device Name | 8% | 67% | 67% |
| Manufacturer | 50% | 75% | 75% |
| UDI | 67% | 92% | 92% |
| Lot Number | 100% | 92% | 100% |
| Expiry Date | 83% | 100% | 92% |
| Warnings | 33% | 33% | 33% |
| Storage Conditions | 50% | 50% | 50% |
| MAH | 92% | 92% | 92% |
| UK Responsible Person | 92% | 92% | 92% |
| License Numbers | 92% | 92% | 92% |
| Rx Only | 67% | 75% | 75% |
| UKCA Mark | 92% | 92% | 92% |
| CE Mark | 58% | 75% | 75% |
