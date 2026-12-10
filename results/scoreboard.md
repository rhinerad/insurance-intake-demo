Test set: 162 sample documents (54 each as digital PDF, office scan and phone photo), none used for tuning. Both review settings were chosen on validation documents only. Loose: at most 1% of the fields accepted without review wrong. Strict: no wrong field past review on the validation documents (never looser than the loose setting). The cloud model was run on test documents only, so it has one fixed rule, shown as its loose setting.

| | Plain small local model | Prompt-tuned small local (GEPA) | Fine-tuned small local (LoRA) | Larger local model (14B) | Cloud model |
|---|---|---|---|---|---|
| Documents with every field right: digital PDF | 22.2% | 25.9% | 87% | 88.9% | 100% |
| ...office scan | 29.6% | 25.9% | 83.3% | 85.2% | 96.3% |
| ...phone photo | 25.9% | 33.3% | 83.3% | 88.9% | 98.1% |
| ...on a layout never seen in tuning | 32.2% | 32.2% | 86.7% | 87.8% | 100% |
| **Loose setting:** documents needing no human touch | **0%** | **0%** | **92%** | **98.8%** | **92%** |
| ...fields sent to a person for checking | 99.1% | 98.5% | 0.7% | 0.1% | 1.2% |
| ...**errors that got past review** (wrong, but marked confident) | **0** (0 per 100 docs) | **0** (0 per 100 docs) | **16** (9.9 per 100 docs) | **19** (11.7 per 100 docs) | **3** (1.9 per 100 docs) |
| **Strict setting:** fields sent to a person for checking | 99.1% | 98.5% | 53% | 100% | n/a (no validation runs) |
| ...documents a person has to open | 100% | 100% | 100% | 100% | n/a (no validation runs) |
| ...**errors that got past review** | **0** | **0** | **0** | **0** | n/a (no validation runs) |
| Expiry, low-limit and other warnings caught | 66 of 66 | 66 of 66 | 66 of 66 | 66 of 66 | 66 of 66 |
| ...false alarms | 0 | 0 | 5 | 0 | 0 |
| Document type recognized | 74.1% | 73.5% | 100% | 100% | 100% |
| Fields right before review | 65.9% | 66.7% | 98.6% | 98.9% | 99.8% |
| Seconds per document (median, reading + model) | 3.82 s | 3.82 s | 3.77 s | 5.6 s | 9.13 s |
| Running cost per 1,000 documents | $0.04 | $0.04 | $0.04 | $0.06 | $0.91 |

Cost basis: Plain small: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Prompt-tuned small: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Fine-tuned small: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Larger local: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Cloud: token counts x API list price (Anthropic pricing page, checked 2026-12-04); run through Claude Code, whose scaffolding tokens are included, so slightly high.

Trade-off on the test documents: fields sent to a person / errors past review per 100 documents, at a range of confidence cut-offs. For reading the trade-off only; no setting was chosen from this table.

| Cut-off | Fine-tuned small | Larger local | Cloud |
|---|---|---|---|
| 0.5 | 2.0% / 7.4 | 0.5% / 6.8 | 1.2% / 1.9 |
| 0.7 | 3.5% / 5.6 | 2.0% / 6.8 | 1.2% / 1.9 |
| 0.9 | 6.4% / 3.7 | 2.4% / 6.8 | 1.2% / 1.9 |
| 0.95 | 10.8% / 2.5 | 5.3% / 6.2 | 100.0% / 0.0 |
| 0.98 | 16.3% / 1.9 | 5.6% / 5.6 | 100.0% / 0.0 |
| 0.99 | 20.8% / 1.2 | 5.9% / 5.6 | 100.0% / 0.0 |
| 0.999 | 63.6% / 0.0 | 8.5% / 4.3 | 100.0% / 0.0 |
| Loose setting, plus always check dates, money amounts and policy numbers | 46.2% / 6.2 | 45.9% / 4.9 | 45.9% / 1.2 |

Warnings by kind (caught / missed / false alarms):

| Warning | Plain small | Prompt-tuned small | Fine-tuned small | Larger local | Cloud |
|---|---|---|---|---|---|
| expiring soon | 12 / 0 / 0 | 12 / 0 / 0 | 12 / 0 / 0 | 12 / 0 / 0 | 12 / 0 / 0 |
| expired | 12 / 0 / 0 | 12 / 0 / 0 | 12 / 0 / 2 | 12 / 0 / 0 | 12 / 0 / 0 |
| low limit | 30 / 0 / 0 | 30 / 0 / 0 | 30 / 0 / 0 | 30 / 0 / 0 | 30 / 0 / 0 |
| no additional insured | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 |
| bad dates | 3 / 0 / 0 | 3 / 0 / 0 | 3 / 0 / 3 | 3 / 0 / 0 | 3 / 0 / 0 |

Readers for scans and photos (validation documents; values readable = right values found as printed in the text):

| Quality | Reader | Values readable | Seconds per page |
|---|---|---|---|
| scan | ocr | 54.2% | 1.44 |
| scan | vision (chosen) | 98.3% | 3.65 |
| photo | ocr | 47.9% | 1.31 |
| photo | vision (chosen) | 99.2% | 3.44 |
