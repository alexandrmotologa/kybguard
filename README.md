<p align="center">
  <img src="docs/images/logo.png?raw=true" alt="kybguard Watchful Stag Logo" width="130" style="border-radius: 24px;" />
</p>

<h1 align="center">kybguard</h1>

<p align="center">
  European KYB and AML onboarding cockpit for recursive UBO ownership resolution (<code>&gt;= 25.00%</code>), diacritic-safe hybrid sanctions screening, commercial registry discrepancy checks, HMAC-signed n8n escalation webhooks, and printable A4 Compliance Passports.
</p>

<p align="center">
  <a href="https://kybguard.vercel.app"><img src="https://img.shields.io/badge/Live_Demo-kybguard.vercel.app-0f1e36?style=flat-square" alt="Live Demo" /></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-16-000000?style=flat-square" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/PostgreSQL-pgvector_+_tsvector-336791?style=flat-square" alt="PostgreSQL pgvector" />
  <img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square" alt="MIT License" />
</p>

<p align="center">
  <img src="docs/images/kybguard_demo.gif" alt="kybguard live workflow demo" width="900" />
</p>

## What it does

- Computes exact effective beneficial ownership across multi-layer and diamond corporate structures using `Decimal` arithmetic and integer basis points. Rejects circular shareholding cycles, self-loops, and duplicate `(owner, target)` edges with HTTP `422`, flags ownership totals above `100.00%`, and promotes Senior Managing Officials when no natural person reaches `25.00%`.
- Screens applicant entities, directors, and every node in the ownership graph against watchlists using European transliteration (`ș/ş -> s`, `ț/ţ -> t`, `ä -> ae`, `ö -> oe`, `ü -> ue`, `ß -> ss`, `ł -> l`), Unicode NFKD folding, legal suffix stripping, Jaro-Winkler and token Jaccard similarity, and 384-dimensional cosine similarity (`pgvector` HNSW in Postgres, Python vector search in SQLite mode).
- Parses uploaded commercial registry extracts (`JSON`, `Markdown`, `CSV`, or `TXT`), validates ISO 13616 IBAN lengths and mod-97 checksums, compares IBAN country prefixes with incorporation jurisdictions, and reports legal name, registration ID, director (token-order insensitive), and address discrepancies.
- Routes dossiers into `LOW` (`0 to 24`), `MEDIUM` (`25 to 54`), or `HIGH` (`55 to 100`) risk tiers and requires explicit officer identity and decision rationale (`>= 10` characters) before recording `approved` or `rejected`.
- Dispatches outbound escalation payloads to n8n webhooks with DNS-pinned anti-SSRF protection, redirect blocking, strict required secret enforcement, and `HMAC-SHA256` signatures (`X-KYBGuard-Signature` and `X-KYBGuard-Timestamp`).
- Generates compliance memos via an optional Gemini or OpenAI endpoint with strict Pydantic validation, falling back to a deterministic memo whenever no API key is present or the provider fails.

All seeded watchlist records in this repository are synthetic evaluation entries labeled `EVAL_SYNTHETIC` for safe testing.

## Screenshots

| Compliance triage desk and diamond UBO tree | Hybrid sanctions screening and discrepancy check |
| --- | --- |
| ![Compliance triage desk](docs/images/kybguard_desk_ubo.png) | ![Hybrid sanctions screening](docs/images/kybguard_sanctions_hits.png) |

| Corporate onboarding intake with live UBO preview | Watchlist screener and compliance audit ledger |
| --- | --- |
| ![Onboarding intake preview](docs/images/kybguard_intake_preview.png) | ![Watchlist screener](docs/images/kybguard_watchlist_screener.png) |

## Ecosystem positioning

Each repository below is a separate public project with no functional overlap:

| Repository | Scope | Boundary vs `kybguard` |
| --- | --- | --- |
| [vendorintake](https://github.com/alexandrmotologa/vendorintake) | Pre-purchase SaaS and AI vendor risk audits with GDPR DPA checks | Evaluates outbound suppliers, not customer UBO graphs or AML watchlists |
| [disputeguard](https://github.com/alexandrmotologa/disputeguard) | Stripe and Visa CE 3.0 chargeback evidence compilation | Handles post-payment card disputes, not corporate onboarding |
| [reconcileai](https://github.com/alexandrmotologa/reconcileai) | Accounts payable 3-way PO, receipt, and invoice matching | Reconciles AP invoices, not commercial registry extracts |
| [payrollguard](https://github.com/alexandrmotologa/payrollguard) | Pre-close employee payroll variance and internal IBAN collision audits | Audits employee payroll runs, not corporate customer jurisdictions |
| [arautopilot](https://github.com/alexandrmotologa/arautopilot) | B2B accounts receivable aging triage and wire reconciliation | Handles collections after onboarding |
| [hr-autopilot](https://github.com/alexandrmotologa/hr-autopilot) | HR hiring, onboarding checklists, leave overlap, and offboarding | Internal workforce workflows |
| [dsarpilot](https://github.com/alexandrmotologa/dsarpilot) | GDPR Article 15 and 17 data subject access and erasure requests | Individual privacy fulfillment |
| [auditforge](https://github.com/alexandrmotologa/auditforge) | Tamper-evident append-only audit ledger with Merkle DAG sealing | General cryptographic log storage |
| [governmesh](https://github.com/alexandrmotologa/governmesh) | AIBOM generator and EU AI Act / ISO 42001 technical compliance | AI system governance, not corporate KYB |
| [n8n-enterprise-ai-pack](https://github.com/alexandrmotologa/n8n-enterprise-ai-pack) | General enterprise n8n workflow blueprints | Generic automation pack without UBO graph math or hybrid sanctions screening |
| [hookrelay](https://github.com/alexandrmotologa/hookrelay) | Outbound webhook delivery daemon with retry queues | Standalone delivery gateway |

## Stack

- Frontend: Next.js 16 App Router, React 19, TypeScript, Tailwind CSS v4 (`src/`)
- Backend: Python 3.12, FastAPI, Pydantic v2, `httpx` (`kybguard/`, `api/index.py`)
- Storage: PostgreSQL with `pgvector` HNSW and `tsvector` GIN (`docs/supabase_schema.sql`), plus local SQLite WAL fallback
- Deployment: Vercel hybrid routing (`vercel.json`)

## Routes

- `/` Compliance triage desk with filterable dossiers, multi-tier UBO ownership tree, hybrid sanctions match evidence, registry discrepancies, compliance memo, officer decision gate, n8n webhook dispatch, CSV export, and A4 Compliance Passport printing.
- `/intake` Corporate onboarding intake with JSON, Markdown, CSV, and TXT registry extract parser, dynamic cap-table edge builder, cycle check demo (`422`), live UBO preview (including Senior Managing Official fallback), and four European evaluation scenarios.
- `/watchlist` Live ad-hoc hybrid sanctions screener showing normalization and score breakdown, workspace watchlist management, audit log ledger, and CSV export.

## Local development

### 1. Python API server

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
uvicorn kybguard.server:app --reload --port 8000
```

When `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are unset, the API stores all state in a local SQLite WAL database at `KYBGUARD_SQLITE_PATH` (`./data/kybguard.db` by default) and seeds realistic evaluation dossiers and synthetic watchlist records automatically using deterministic IDs.

### 2. Next.js frontend

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. In local development, `next.config.ts` proxies `/api/*` requests to `http://127.0.0.1:8000/api/*`.

### 3. Tests and checks

```bash
pytest -q
ruff check kybguard api tests
npm run typecheck
npm run lint
npm run build
```

## Environment variables

See `.env.example` for the full list. Secrets are optional for local evaluation, except `KYBGUARD_WEBHOOK_SECRET` which is required to send outbound webhooks:

- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`: enable Postgres `pgvector` storage and RPCs (`service_role` only).
- `KYBGUARD_SQLITE_PATH`: SQLite file path for local mode.
- `KYBGUARD_WEBHOOK_SECRET`: secret key used for `HMAC-SHA256` signing of outbound n8n webhooks.
- `GEMINI_API_KEY`, `GEMINI_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL`: optional LLM memo providers.
- `KYBGUARD_RATE_LIMIT_PER_MIN`: per-client requests allowed per minute on write and screen routes.
- `KYBGUARD_DEFAULT_WORKSPACE`: workspace id used when no header or query parameter is provided.

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/UBO_AND_SANCTIONS_RULES.md](docs/UBO_AND_SANCTIONS_RULES.md)
- [docs/supabase_schema.sql](docs/supabase_schema.sql)
- [MASTER_PLAN.md](MASTER_PLAN.md)

## License

MIT. See [LICENSE](LICENSE).
