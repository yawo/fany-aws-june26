# SEC comment-letter seed corpus (FULL_REVIEW_1 E2)

Public-domain SEC comment-letter text, one letter per `.txt` file. The
filename (without extension) is the EDGAR filing id. `fany_rules.sec_ingest`
parses each letter into `status=draft` rule candidates with provenance and
upserts them into the rule store (idempotent — re-running upserts the same
drafts).

The PRD Layer 4 target is ~500 letters for a practitioner-grade library;
this seed corpus is a small exercisable sample (5 synthetic letters) so the
ingestion runs in CI without a network fetch.

> **Data debt (tracked, month-N task — FABLE_REVIEW_1 P3-5).** The *pipeline*
> is complete (`scripts/ingest_sec_corpus.py` + `fany_rules.sec_ingest`); the
> *corpus* is demo-sized. Growing it toward ~500 real EDGAR comment letters is
> a content burn-down, not an engineering gap — same shape as the CFI
> rule-library expansion (E1). Do not treat the 5-letter sample as finished.

## Adding a letter

1. Drop the comment-letter text as `<filing_id>.txt` here (e.g.
   `0001193125-24-123456.txt`).
2. Run `ingest_sec_batch` (arq) or `POST /rules/sec/ingest` (rules API).
3. Triage the resulting `draft` candidates in the rule store; promote the
   reviewed ones into a release.
