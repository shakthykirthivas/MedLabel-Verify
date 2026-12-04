# Baseline accuracy (2026-12-04)

> Note: Warnings and Storage Conditions are mostly printed as symbols on these samples. Tesseract cannot read symbols, so those two fields are expected to score low until the Week 3 AI reading.

Labels: 12   Best-match country accuracy: 11/12 (92%)   Total time: 0s

| Field | On label | Correct | Wrong | Missed | Spurious | Accuracy | Recall | Precision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Device Name | 8 | 1 | 7 | 0 | 4 | 8% | 12% | 8% |
| Manufacturer | 10 | 4 | 3 | 3 | 0 | 50% | 40% | 57% |
| UDI | 5 | 1 | 4 | 0 | 0 | 67% | 20% | 20% |
| Lot Number | 5 | 5 | 0 | 0 | 0 | 100% | 100% | 100% |
| Expiry Date | 4 | 3 | 1 | 0 | 1 | 83% | 75% | 60% |
| Warnings | 8 | 0 | 2 | 6 | 0 | 33% | 0% | 0% |
| Storage Conditions | 6 | 0 | 0 | 6 | 0 | 50% | 0% | - |
| MAH | 1 | 0 | 0 | 1 | 0 | 92% | 0% | - |
| UK Responsible Person | 1 | 0 | 1 | 0 | 0 | 92% | 0% | 0% |
| License Numbers | 4 | 3 | 0 | 1 | 0 | 92% | 75% | 100% |
| Rx Only | 5 | 1 | 0 | 4 | 0 | 67% | 20% | 100% |
| UKCA Mark | 2 | 1 | 0 | 1 | 0 | 92% | 50% | 100% |
| CE Mark | 6 | 1 | 0 | 5 | 0 | 58% | 17% | 100% |
| **All fields** | 65 | 20 | 18 | 27 | 5 | 68% | 31% | 47% |

Correct = right value found. Wrong = a value was reported but it is not the printed one. Missed = on the label but nothing found. Spurious = reported although the label has no such field. Accuracy counts correctly empty fields as right; Recall = Correct / On label; Precision = Correct / (Correct + Wrong + Spurious).

## Best-match country, per label

| Label | Expected | Predicted | OK |
|---|---|---|---|
| label_01.png | USA | USA | yes |
| label_02.png | USA | USA | yes |
| label_03.png | USA | USA | yes |
| label_04.png | USA | USA | yes |
| label_05.png | UK | UK | yes |
| label_06.png | UK | USA | NO |
| label_07.png | UK | UK | yes |
| label_08.png | India | India | yes |
| label_09.png | India | India | yes |
| label_10.png | India | India | yes |
| label_11.png | Japan | Japan | yes |
| label_12.png | Japan | Japan | yes |
