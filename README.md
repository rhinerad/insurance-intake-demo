# Insurance paperwork into the tracking sheet, with a person checking what the AI may have got wrong

Certificates of insurance, policy declarations pages and new-business applications arrive by email, scanner and phone camera. This demo reads each one, fills in the tracking sheet, sends only the fields it is unsure about to a person, and warns about certificates that are expiring or have limits below what the agency requires.

> **Sample data.** The agency (Marlow & Finch Insurance Agency), its clients, carriers, people, addresses, phone numbers and policy numbers were all invented by [scripts/generate_data.py](scripts/generate_data.py). The page layouts are look-alikes written for this demo; they do not copy ACORD or any carrier's forms.

![Scoreboard: documents fully right by quality, documents needing no human touch, errors that got past review](docs/scoreboard.png)

## Results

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

The numbers are written by [scripts/scoreboard.py](scripts/scoreboard.py) from the saved answers in `results/`, not typed in. This README is written from them by [scripts/write_readme.py](scripts/write_readme.py).

**What this shows**

- **Fine-tuning made a 1.5B model nearly as accurate as a 14B one, at small-model speed.** Documents fully right: 84.6% fine-tuned vs 87.7% for the larger local model, at 3.77 s vs 5.6 s per document. It also learned to tell the three document types apart (100% right, against 74.1% for the plain small model).
- **Set loosely, too many errors slip through for an office to trust it.** The loose setting (chosen on validation documents so that at most 1% of the fields it accepts are wrong) sent 92% of test documents straight into the sheet, but 16 wrong fields went with them: 9.9 per 100 documents. On the test documents 0.81% of accepted fields were wrong, so the 1% aim held. The aim itself is the problem: with 11 to 14 fields per document, 1% of fields left 9.9% of documents carrying an error nobody was told about.
- **Set strictly, nothing slipped through, but a person checks far more.** The strict setting (chosen on validation documents so that no wrong field got past review there) let 0 wrong fields through on the test documents, but sent 53% of fields to a person and put every document in front of one. The model's confidence separates right from wrong only partly, so here it saves typing, not checking. The trade-off table above shows the range between: about 2 errors per 100 documents costs checking about 16.3% of fields. That table is read from the test documents and was not used to choose either setting.
- **The larger model's and the cloud model's confidence is no better.** For the 14B model no cut-off short of checking every field let zero errors through on validation. The cloud model, run through Claude Code, gives no token probabilities, so its only rule is "flag a value that is not in the text or is malformed": 3 errors past review (1.9 per 100 documents), and nothing stricter short of checking everything.
- **Always checking dates, amounts and policy numbers does not fix it.** On top of the loose setting it sends 46.2% of fields to a person and still lets 6.2 errors per 100 documents through, because most of the misses are names and counts: the agency's own name read as the carrier, a misspelled insured, years in business.
- **Rewriting the prompt helped only a little.** GEPA raised its own score on tuning documents from 0.83 to 0.91; on the test set the prompt-tuned model got 28.4% of documents fully right against 25.9% for the plain one, a difference the test set is too small to call. The small model's main problem was recognizing the document type, which the tuned instructions do not cover, and a document read as the wrong type counts as entirely wrong. Both send almost every field to a person (99.1% and 98.5%), which is why they show no errors past review.
- **Two scorer fixes, both after seeing test results.** The first GEPA score was wrong: the tuned instructions led the model to answer certificates in JSON, which the scorer could not read (no other column changed). Then, reading the errors that got past review, several turned out to be a prior carrier of "none" answered as "none" and counted wrong. Both fixes were to the scorer only, apply to every system and split, and have tests. Nothing about the models or the review settings' rules changed.
- **With a vision model reading the page, scans and photos come close to PDFs.** Fine-tuned model, documents fully right: 87% digital, 83.3% scan, 83.3% photo. Classic OCR found only 54.2% of the values on scans and 47.9% on photos; the local vision model found 98.3% and 99.2%, at about 3.65 s a page.
- **Local and cloud, side by side.** The cloud model got 98.1% of documents fully right with 3 errors past review, at about $0.91 per 1,000 documents. The fine-tuned local model got 84.6% with 16, at about $0.04 in electricity on a PC the office already owns. Cloud means the document text leaves the building; local means someone has to look after the PC.
- **The warnings are plain code, not AI.** Expiry within 30 days, limits below the requirement, no additional insured and impossible dates are checked by rules on the reviewed values. With the fine-tuned model, 66 of 66 warnings were raised, plus 5 false alarms at the loose setting, caused by wrong dates that got past review.

## See it work

![Review screen walkthrough](docs/demo.gif)

The same walkthrough as a video: [docs/demo.mp4](docs/demo.mp4). The review screen uses the loose setting, so few fields are amber; at the strict setting 53% of fields would be. Recorded outputs for six documents (two each digital, scan, photo, including ones the model got wrong and review caught) are in [results/replay/](results/replay/) for the website click-through.

## How it works

```mermaid
flowchart LR
    D["Document arrives<br/>PDF, scan or phone photo"] --> R["Read the text<br/>PDF text layer, or OCR / vision model"]
    R --> C["What kind is it?<br/>certificate, declarations, application"]
    C --> X["Fill in the fields<br/>small local model, tuned"]
    X --> S["Confidence per field"]
    S -->|sure| T["Tracking sheet<br/>Excel / CSV"]
    S -->|unsure| P["Person checks it<br/>in the review screen"]
    P --> T
    T --> W["Rules: expiring soon,<br/>limit too low, no additional insured"]
    P --> L["Audit log:<br/>who changed what"]
```

1. **Sample documents** ([scripts/generate_data.py](scripts/generate_data.py)). 120 invented documents (3 types x 4 layouts x 10), each produced as a digital PDF, an office scan (grey, slightly rotated, noise, a fax header or a RECEIVED stamp) and a phone photo (tilted, uneven light, a handwritten note in the margin): 360 in all. One layout of each type is kept out of tuning and appears only in the test set. Splits are by source document, so the same content is never in both training and test.
2. **Reading** ([scripts/read_documents.py](scripts/read_documents.py), [scripts/choose_reader.py](scripts/choose_reader.py)). Digital PDFs use their own text layer. For scans and photos two readers were compared on validation documents only: RapidOCR (classic OCR on the CPU) and a local vision model (vision was chosen for scans, vision for photos).
3. **Filling in the fields** ([intake/program.py](intake/program.py)). One small model (Qwen2.5 1.5B) classifies the document and fills in 11-14 fields for its type. It was tuned two ways, as in [ai-document-extractor-demo](https://github.com/rhinerad/ai-document-extractor-demo): [DSPy GEPA](https://dspy.ai/api/optimizers/GEPA/) rewrote the instructions ([scripts/tune_prompt.py](scripts/tune_prompt.py)), and a LoRA fine-tune taught it the answers for the training documents ([scripts/train_lora.py](scripts/train_lora.py)).
4. **Confidence and review** ([intake/scoring.py](intake/scoring.py)). Each field gets a confidence from the model's own token probabilities, lowered if the value cannot be found in the text that was read, and zero if it is malformed. The cut-off is set on validation documents so that at most 1% of the fields accepted without review are wrong; anything under it goes to a person.
5. **Business checks** ([intake/checks.py](intake/checks.py)). Plain rules on the reviewed values; the requirements are settings in [.env.example](.env.example).
6. **Review screen** ([app/](app/)). A small Python server and one HTML page: the document on the left with the selected value highlighted, the fields on the right with the unsure ones in amber, a dashboard, an audit log, and Excel/CSV export. Nothing leaves the computer.

## Quick start

**See the review screen** (no GPU, no model; uses the recorded answers):

```bash
git clone https://github.com/rhinerad/insurance-intake-demo
cd insurance-intake-demo
pip install -r requirements.txt
python app/server.py --open        # http://127.0.0.1:8642
```

Type your name in the top right, pick a document, check the amber fields, approve. Delete the `review/` folder to start over.

**Rebuild the results:** `python run_all.py`. Each step is skipped if its output exists, so from a clean clone this rebuilds the scoreboard, chart, in-tray and replay from the saved answers in seconds. `python run_all.py --fresh` redoes everything from scratch; that needs [Ollama](https://ollama.com) with `qwen2.5:1.5b`, `qwen3:14b` and `qwen3.5:9b`, an NVIDIA GPU, and for the fine-tune a separate Python with Unsloth (`TRAIN_PYTHON`, see [requirements-train.txt](requirements-train.txt)).

**Try it on a document:** `python demo.py examples/certificate_phone_photo.jpg examples/declarations_page.pdf`

**Tests:** `python -m pytest tests` (no GPU needed).

## Limits

- **Generated scans are still cleaner than real ones.** The scans and photos are made by a script from clean pages: real faxes, crumpled paper, coffee rings, multi-page documents and handwriting in the fields are not here. These numbers say the method works on hard-ish paperwork; they do not predict accuracy on a real agency's documents. A real project starts from a few hundred of that office's own documents.
- **Twelve layouts.** Real certificates come in many more. One layout per type was held out of tuning to test that, but three held-out layouts is not much variety.
- **The test set is small**: 162 documents (54 per quality level). Differences of a few points between systems are not meaningful.
- **The review step is simulated in the scoring.** The scoreboard assumes a person who checks a flagged field gets it right. In real use people make mistakes too; the audit log is there so they can be found.
- **Confidence is only a partial safety net, and the settings rest on few documents.** Both review settings were chosen on 72 validation documents, too few to tell 1 error per 100 documents from 2; a strict setting with "zero errors" on them is partly luck. In a real office the setting would be chosen on that office's own checked documents and watched over time.
- **The cloud column was run through Claude Code**, on a subscription (`claude -p` with Claude Haiku 5.5, no tools), not through a direct API key. Its cost per 1,000 documents is computed from the token counts Claude Code reported, at the vendor's API list price checked on 2026-12-04, and includes Claude Code's own prompt overhead, so it is slightly high. It was run on the test documents only, so its review rule is fixed (flag a value that is not in the text or is malformed) rather than tuned; it gives no token probabilities.
- **Speed was measured on one RTX 5080** shared with other work, with the model already loaded. Local cost counts electricity only, at an assumed 320 W and $0.13/kWh; it leaves out the PC itself.
- **Time saved is not measured here.** 
## Layout

```
data/        sample documents (docs/), page images (pages/), what each reader read (text/), right answers and splits
intake/      the task: fields, reading, the model program, confidence, checks, export
scripts/     one script per step, run in order by run_all.py
app/         the review screen (server.py + static/)
results/     tuned prompt, every answer, scoreboard, review in-tray, replay, site card
examples/    three held-out sample documents for demo.py
docs/        chart, recording, README template
tests/       quick checks that need no model
```

## Related

- [ai-document-extractor-demo](https://github.com/rhinerad/ai-document-extractor-demo): the same method on clean plumbing invoices.
- [ai-email-triage-demo](https://github.com/rhinerad/ai-email-triage-demo): sorting and answering front-desk email.

## License

MIT. See [LICENSE](LICENSE).
