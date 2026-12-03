# SATARKA AI · TenderGuard

An evidence-first procurement audit prototype. Risk indicators are for human review and are not findings of fraud. Every modeled record carries a source reference, and every dossier lists benign checks.

## Start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe data_generator.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The core modules also work without API credentials. To enable Claude tool-calling responses, set `ANTHROPIC_API_KEY` and optionally `ANTHROPIC_MODEL`; voice actions use `ANTHROPIC_VOICE_MODEL` (defaults to a Haiku model). Deterministic local tools remain the source of tender facts and the fallback when the API is unavailable. Voice transcription and neural speech use `faster-whisper` and `edge-tts`; the Whisper model downloads on first transcription.

## Modules

- `schemas.py`: Pydantic-validated, source-aware Tender, Bid, Amendment, Payment, Company, CitizenReport, and Evidence models.
- `ingestion.py`: CSV, JSON, Excel, and PDF readers, clause extraction, source-page references, and restrictive-wording review.
- `entity_graph.py`: vendor name normalization, fuzzy aliases, shared director/address/phone graph, co-bids, and optional TF-IDF bid-text similarity.
- `audit_engine.py`: department/category/financial-year peer comparison, red flags, citizen corroboration, risk bands, and dossier export.
- `agents.py`, `voice_agent.py`: role-separated deterministic copilots and typed/voice helpers.
- `data_generator.py`: reproducible 500-tender dataset across three departments and financial years, with separate award, bid, amendment, payment, and citizen ledgers in CSV/JSON/Excel plus sample PDFs.
- `app.py`: Streamlit auditor, bidder, citizen report, and simulator screens.
- `storage.py`: batched SQLite source record store, versioned demo seeding, and ingestion audit log.

## Source input format

JSON files may contain a list of objects. CSV columns should follow the `Tender`, `Bid`, `Amendment`, `Payment`, `Company`, or `CitizenReport` field names in `schemas.py`. PDF extraction preserves page references and returns text and candidate clauses. Ingested citizen reports should use a privacy-preserving stable reporter token for cluster independence checks.

## Scope and review notes

The demo implements contextual price checks, amendment/payment spikes, single bids, short windows, cover-bid spread patterns, repeated co-bidding with alternating winners, similar bid text, shared registry attributes, restrictive-wording review, and a minimum three-report ground-truth corroboration gate. Isolation Forest runs only when a peer group has at least ten records. Threshold clustering uses illustrative ceilings and must be configured for the applicable procurement jurisdiction before operational use. This implements core OCP-style indicators, not the complete 73-flag catalog. No CPPP/KPPP or live commodity-index service is connected. Citizen reporter tokens in the demo are browser-session scoped; production deployments need a privacy-reviewed identity and abuse-control design. Risk scoring is deterministic; without an API key, agent actions use deterministic local tools.
