Test set: 162 sample documents (54 each as digital PDF, office scan and phone photo), none used for tuning. Review threshold set on validation documents only.

| | Plain small local model | Prompt-tuned small local (GEPA) | Fine-tuned small local (LoRA) | Larger local model (14B) | Cloud model |
|---|---|---|---|---|---|
| Documents with every field right: digital PDF | 22.2% | 25.9% | 81.5% | 83.3% | 92.6% |
| ...office scan | 29.6% | 25.9% | 77.8% | 79.6% | 88.9% |
| ...phone photo | 25.9% | 33.3% | 77.8% | 81.5% | 90.7% |
| ...on a layout never seen in tuning | 32.2% | 32.2% | 80% | 81.1% | 93.3% |
| **Documents needing no human touch** | **0%** | **0%** | **92%** | **96.9%** | **92%** |
| Fields sent to a person for checking | 99.1% | 98.5% | 0.7% | 0.3% | 1.2% |
| **Errors that got past review** (wrong, but marked confident) | **0** (0 per 100 docs) | **0** (0 per 100 docs) | **28** (17.3 per 100 docs) | **26** (16 per 100 docs) | **15** (9.3 per 100 docs) |
| Expiry, low-limit and other warnings caught | 66 of 66 | 66 of 66 | 66 of 66 | 66 of 66 | 66 of 66 |
| ...false alarms | 0 | 0 | 5 | 0 | 0 |
| Document type recognized | 74.1% | 73.5% | 100% | 100% | 100% |
| Fields right before review | 66.4% | 67.2% | 98% | 98.4% | 99.2% |
| Seconds per document (median, reading + model) | 3.82 s | 3.82 s | 3.77 s | 5.6 s | 9.13 s |
| Running cost per 1,000 documents | $0.04 | $0.04 | $0.04 | $0.06 | $0.91 |

Cost basis: Plain small: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Prompt-tuned small: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Fine-tuned small: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Larger local: electricity only: 320 W while working x 0.13 $/kWh (estimate; hardware not included); Cloud: token counts x API list price (Anthropic pricing page, checked 2026-12-04); run through Claude Code, whose scaffolding tokens are included, so slightly high.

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
