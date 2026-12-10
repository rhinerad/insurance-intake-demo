# Insurance paperwork into the tracking sheet, with a person checking what the AI may have got wrong

Certificates of insurance, policy declarations pages and new-business applications arrive by email, scanner and phone camera. This demo reads each one, fills in the tracking sheet, sends only the fields it is unsure about to a person, and warns about certificates that are expiring or have limits below what the agency requires.

> **Sample data.** The agency (Marlow & Finch Insurance Agency), its clients, carriers, people, addresses, phone numbers and policy numbers were all invented by [scripts/generate_data.py](scripts/generate_data.py). The page layouts are look-alikes written for this demo; they do not copy ACORD or any carrier's forms.

![Scoreboard: documents fully right by quality, documents needing no human touch, errors that got past review](docs/scoreboard.png)

## Results

{{scoreboard}}

The numbers are written by [scripts/scoreboard.py](scripts/scoreboard.py) from the saved answers in `results/`, not typed in. This README is written from them by [scripts/write_readme.py](scripts/write_readme.py).

**What this shows**

- **Fine-tuning made a 1.5B model nearly as accurate as a 14B one, at small-model speed.** Documents fully right: {{lora.all_right}}% fine-tuned vs {{reference.all_right}}% for the larger local model, at {{lora.median_seconds}} s vs {{reference.median_seconds}} s per document. It also learned to tell the three document types apart ({{lora.classified_right}}% right, against {{baseline.classified_right}}% for the plain small model).
- **Set loosely, too many errors slip through for an office to trust it.** The loose setting (chosen on validation documents so that at most 1% of the fields it accepts are wrong) sent {{lora.no_touch}}% of test documents straight into the sheet, but {{lora.escaped_errors}} wrong fields went with them: {{lora.escaped_per_100_docs}} per 100 documents. On the test documents {{lora.accepted_wrong_pct}}% of accepted fields were wrong, so the 1% aim held. The aim itself is the problem: with 11 to 14 fields per document, 1% of fields left {{lora.docs_with_escaped_error}}% of documents carrying an error nobody was told about.
- **Set strictly, nothing slipped through, but a person checks far more.** The strict setting (chosen on validation documents so that no wrong field got past review there) let {{lora.strict.escaped_errors}} wrong fields through on the test documents, but sent {{lora.strict.fields_sent_to_review}}% of fields to a person and put every document in front of one. The model's confidence separates right from wrong only partly, so here it saves typing, not checking. The trade-off table above shows the range between: about 2 errors per 100 documents costs checking about {{lora.trade.0.98.fields_sent_to_review}}% of fields. That table is read from the test documents and was not used to choose either setting.
- **The larger model's and the cloud model's confidence is no better.** For the 14B model no cut-off short of checking every field let zero errors through on validation. The cloud model, run through Claude Code, gives no token probabilities, so its only rule is "flag a value that is not in the text or is malformed": {{cloud.escaped_errors}} errors past review ({{cloud.escaped_per_100_docs}} per 100 documents), and nothing stricter short of checking everything.
- **Always checking dates, amounts and policy numbers does not fix it.** On top of the loose setting it sends {{lora.always.fields_sent_to_review}}% of fields to a person and still lets {{lora.always.escaped_per_100_docs}} errors per 100 documents through, because most of the misses are names and counts: the agency's own name read as the carrier, a misspelled insured, years in business.
- **Rewriting the prompt helped only a little.** GEPA raised its own score on tuning documents from {{gepa.start}} to {{gepa.best}}; on the test set the prompt-tuned model got {{gepa.all_right}}% of documents fully right against {{baseline.all_right}}% for the plain one, a difference the test set is too small to call. The small model's main problem was recognizing the document type, which the tuned instructions do not cover, and a document read as the wrong type counts as entirely wrong. Both send almost every field to a person ({{baseline.fields_sent_to_review}}% and {{gepa.fields_sent_to_review}}%), which is why they show no errors past review.
- **Two scorer fixes, both after seeing test results.** The first GEPA score was wrong: the tuned instructions led the model to answer certificates in JSON, which the scorer could not read (no other column changed). Then, reading the errors that got past review, several turned out to be a prior carrier of "none" answered as "none" and counted wrong. Both fixes were to the scorer only, apply to every system and split, and have tests. Nothing about the models or the review settings' rules changed.
- **With a vision model reading the page, scans and photos come close to PDFs.** Fine-tuned model, documents fully right: {{lora.all_right.digital}}% digital, {{lora.all_right.scan}}% scan, {{lora.all_right.photo}}% photo. Classic OCR found only {{reader.scan.ocr.readable}}% of the values on scans and {{reader.photo.ocr.readable}}% on photos; the local vision model found {{reader.scan.vision.readable}}% and {{reader.photo.vision.readable}}%, at about {{reader.scan.vision.seconds}} s a page.
- **Local and cloud, side by side.** The cloud model got {{cloud.all_right}}% of documents fully right with {{cloud.escaped_errors}} errors past review, at about ${{cloud.cost_per_1000}} per 1,000 documents. The fine-tuned local model got {{lora.all_right}}% with {{lora.escaped_errors}}, at about ${{lora.cost_per_1000}} in electricity on a PC the office already owns. Cloud means the document text leaves the building; local means someone has to look after the PC.
- **The warnings are plain code, not AI.** Expiry within 30 days, limits below the requirement, no additional insured and impossible dates are checked by rules on the reviewed values. With the fine-tuned model, {{lora.warnings.caught}} of {{lora.warnings.should_raise}} warnings were raised, plus {{lora.warnings.false_alarms}} false alarms at the loose setting, caused by wrong dates that got past review.

## See it work

![Review screen walkthrough](docs/demo.gif)

The same walkthrough as a video: [docs/demo.mp4](docs/demo.mp4). The review screen uses the loose setting, so few fields are amber; at the strict setting {{lora.strict.fields_sent_to_review}}% of fields would be. Recorded outputs for six documents (two each digital, scan, photo, including ones the model got wrong and review caught) are in [results/replay/](results/replay/) for the website click-through.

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
2. **Reading** ([scripts/read_documents.py](scripts/read_documents.py), [scripts/choose_reader.py](scripts/choose_reader.py)). Digital PDFs use their own text layer. For scans and photos two readers were compared on validation documents only: RapidOCR (classic OCR on the CPU) and a local vision model ({{reader.scan}} was chosen for scans, {{reader.photo}} for photos).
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
- **The test set is small**: {{lora.documents}} documents (54 per quality level). Differences of a few points between systems are not meaningful.
- **The review step is simulated in the scoring.** The scoreboard assumes a person who checks a flagged field gets it right. In real use people make mistakes too; the audit log is there so they can be found.
- **Confidence is only a partial safety net, and the settings rest on few documents.** Both review settings were chosen on {{lora.documents_val}} validation documents, too few to tell 1 error per 100 documents from 2; a strict setting with "zero errors" on them is partly luck. In a real office the setting would be chosen on that office's own checked documents and watched over time.
<!-- if:cloud.spend -->
- **The cloud column was run through Claude Code**, on a subscription (`claude -p` with Claude Haiku 5.5, no tools), not through a direct API key. Its cost per 1,000 documents is computed from the token counts Claude Code reported, at the vendor's API list price checked on 2026-12-04, and includes Claude Code's own prompt overhead, so it is slightly high. It was run on the test documents only, so its review rule is fixed (flag a value that is not in the text or is malformed) rather than tuned; it gives no token probabilities.
<!-- end:cloud.spend -->
- **Speed was measured on one RTX 5080** shared with other work, with the model already loaded. Local cost counts electricity only, at an assumed 320 W and $0.13/kWh; it leaves out the PC itself.
- **Time saved is not measured here.** <!-- if:manual.typed -->One person typed {{manual.typed_n}} sample documents by hand (median {{manual.typed}} s each) and checked {{manual.reviewed_n}} in the review screen (median {{manual.reviewed}} s each). That is one person's timing on sample data, an estimate, not an office result.<!-- end:manual.typed -->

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
