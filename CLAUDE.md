# SATARKA AI engineering notes

## Architecture

- Keep ingestion and analytics deterministic. Optional model output must not create tender IDs, evidence, scores, or citations; those come only from stored source records and audit tools.
- Preserve `source_ref` on every ingested record and include evidence references in exported dossiers.
- Treat every risk result as an investigation lead. Include a benign counter-check for each scored signal.
- Ground citizen corroboration in three or more distinct reporter tokens and distinct observations, plus a paper or payment signal. Do not expose reporter tokens in public views.
- Keep the demo usable without API credentials. Network-dependent speech and model calls must have typed/local fallback paths.

## Run

Install `requirements.txt`, generate demo files with `python data_generator.py`, then launch `streamlit run app.py`. Structured records and citizen submissions are persisted in `data/satarka.sqlite3`.

## Extension points

Add a procurement jurisdiction's real thresholds and legal review before enabling threshold flags operationally. Add authentication, authorization, encryption, retention controls, and abuse protection before deploying citizen or bidder submissions to a public service.
