# Final accuracy on the real app (2026-12-24)

Every sample was sent through the same code as the live site (`POST /upload`).

Labels scanned: 12 of 12   Best-match country accuracy: 11/12 (92%)   Text read by - llamaparse: 12   Total time: 198s

| Field | On label | Correct | Wrong | Missed | Spurious | Accuracy | Recall | Precision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Device Name | 8 | 7 | 1 | 0 | 0 | 92% | 88% | 88% |
| Manufacturer | 10 | 9 | 1 | 0 | 1 | 83% | 90% | 82% |
| UDI | 5 | 5 | 0 | 0 | 0 | 100% | 100% | 100% |
| Lot Number | 5 | 5 | 0 | 0 | 0 | 100% | 100% | 100% |
| Expiry Date | 4 | 4 | 0 | 0 | 0 | 100% | 100% | 100% |
| Warnings | 8 | 5 | 3 | 0 | 1 | 67% | 62% | 56% |
| Storage Conditions | 6 | 5 | 1 | 0 | 1 | 83% | 83% | 71% |
| MAH | 1 | 1 | 0 | 0 | 0 | 100% | 100% | 100% |
| UK Responsible Person | 1 | 0 | 1 | 0 | 0 | 92% | 0% | 0% |
| License Numbers | 4 | 4 | 0 | 0 | 0 | 100% | 100% | 100% |
| Rx Only | 5 | 4 | 0 | 1 | 0 | 92% | 80% | 100% |
| UKCA Mark | 2 | 2 | 0 | 0 | 0 | 100% | 100% | 100% |
| CE Mark | 6 | 6 | 0 | 0 | 0 | 100% | 100% | 100% |
| **All fields** | 65 | 57 | 7 | 1 | 3 | 93% | 88% | 85% |

Correct = right value found. Wrong = a value was reported but it is not the printed one. Missed = on the label but nothing found. Spurious = reported although the label has no such field. Accuracy counts correctly empty fields as right; Recall = Correct / On label; Precision = Correct / (Correct + Wrong + Spurious).

## Best-match country, per label

| Label | Expected | Predicted | OK |
|---|---|---|---|
| label_01.png | USA | USA | yes |
| label_02.png | USA | UK | NO |
| label_03.png | USA | USA | yes |
| label_04.png | USA | USA | yes |
| label_05.png | UK | UK | yes |
| label_06.png | UK | UK | yes |
| label_07.png | UK | UK | yes |
| label_08.png | India | India | yes |
| label_09.png | India | India | yes |
| label_10.png | India | India | yes |
| label_11.png | Japan | Japan | yes |
| label_12.png | Japan | Japan | yes |
