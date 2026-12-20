# `kybguard`: Architecture, Engineering and Vercel Deployment Master Plan

> Automated European KYB (Know Your Business) onboarding, multi-hop UBO ownership resolution, hybrid sanctions screening, registry discrepancy detection, and compliance officer approval cockpit built with Python 3.12, FastAPI, PostgreSQL (`pgvector` and `tsvector`), n8n HMAC webhook integration, and Next.js.

## 1. Executive Summary and Ecosystem Positioning

### 1.1 Business Problem

European fintechs, B2B payment platforms, and SaaS marketplaces spend 3 to 7 business days manually reviewing corporate onboarding applications due to three recurring bottlenecks:

1. Multi-layer UBO (Ultimate Beneficial Owner) calculation errors: corporate registries contain nested holding structures (`Company A owns 60% of Applicant; Person X owns 50% of Company A -> effective 30.00% >= 25.00% EU AML threshold`), and analysts often miscalculate effective stakes across multi-hop or diamond paths.
2. Diacritic and transliteration misses in sanctions screening: exact SQL `ILIKE` checks miss European character variants (`Ștefan` vs `Stefan`, `Müller` vs `Mueller`, `Łukasz` vs `Lukasz`) and legal suffix variations (`SRL`, `GmbH`, `B.V.`, `Sp. z o.o.`), while plain fuzzy search creates excessive false positives.
3. Document-to-form discrepancies: applicants enter legal names, registration or VAT IDs, director names, or bank IBAN country prefixes that contradict uploaded commercial registry extracts.

### 1.2 Ecosystem Positioning Across Related Public Repositories (0% Overlap)

Every companion project below is verified as a separate public repository with a distinct domain boundary.

| Companion Repository | Primary Responsibility | Boundary vs `kybguard` |
| --- | --- | --- |
| [vendorintake](https://github.com/alexandrmotologa/vendorintake) | Pre-purchase SaaS and AI vendor risk console with GDPR DPA clause checks and InfoSec/Legal/Budget sign-off | Evaluates outbound software suppliers you buy from. Does not resolve customer UBO equity graphs or run AML sanctions screening. |
| [disputeguard](https://github.com/alexandrmotologa/disputeguard) | Stripe and Visa CE 3.0 chargeback evidence compiler and representment EV calculator | Handles post-payment card disputes. Does not perform corporate KYB onboarding or registry verification. |
| [reconcileai](https://github.com/alexandrmotologa/reconcileai) | Accounts payable 3-way matching across purchase orders, receipts, and invoices | Matches AP invoices. Unrelated to corporate ownership trees or watchlists. |
| [payrollguard](https://github.com/alexandrmotologa/payrollguard) | Pre-close employee payroll variance auditor and internal IBAN collision detector | Audits internal employee payroll runs. Does not validate corporate customer IBAN country prefixes against incorporation registries or compute UBO stakes. |
| [arautopilot](https://github.com/alexandrmotologa/arautopilot) | B2B accounts receivable aging triage, partial bank wire matching, and DSO cashflow forecasting | Manages outbound collections after onboarding. Does not verify beneficial ownership or sanctions exposure. |
| [hr-autopilot](https://github.com/alexandrmotologa/hr-autopilot) | HR hiring, onboarding checklists, leave overlap checks, and employee offboarding | Internal workforce operations. Unrelated to corporate KYB/AML verification. |
| [dsarpilot](https://github.com/alexandrmotologa/dsarpilot) | GDPR Article 15 and Article 17 data subject access and erasure fulfillment workspace | Processes individual privacy requests and retention rules. Does not evaluate corporate holdings or sanctions matches. |
| [auditforge](https://github.com/alexandrmotologa/auditforge) | Tamper-evident append-only audit ledger daemon with Merkle DAG and Ed25519 sealing | General-purpose cryptographic log store. Does not implement KYB intake, UBO traversal, or watchlist screening. |
| [governmesh](https://github.com/alexandrmotologa/governmesh) | Automated AIBOM generator and EU AI Act / ISO 42001 compliance engine | Audits AI systems and model inventories. Does not audit corporate customer onboarding dossiers. |
| [n8n-enterprise-ai-pack](https://github.com/alexandrmotologa/n8n-enterprise-ai-pack) | General enterprise n8n workflow blueprints for invoices, lead qualification, and Slack approvals | Generic workflow pack. Does not implement exact `Decimal` UBO graph math, diacritic-safe hybrid sanctions scoring, or KYB passports. |
| [hookrelay](https://github.com/alexandrmotologa/hookrelay) | Outbound webhook delivery gateway with retries and signature verification | Infrastructure delivery daemon. `kybguard` performs direct anti-SSRF HMAC-SHA256 webhook dispatch for compliance officer escalations. |
| `kybguard` (this project) | Dedicated European KYB/AML onboarding cockpit with recursive UBO solver (`>= 25.00%`), diacritic-safe hybrid sanctions screening, registry discrepancy checks, n8n HMAC webhook bridge, and A4 KYB Compliance Passport export | Dedicated fintech KYB and AML customer onboarding engine. |

### 1.3 GitHub Metadata Plan

- Topics (14 across 4 dimensions):
  - Primary domain: `kyb`, `aml-compliance`, `fintech-automation`, `applied-ai`
  - Protocols and formats: `pgvector`, `postgresql`, `n8n-webhook`, `hmac-sha256`
  - Engineering patterns: `graph-traversal`, `hybrid-search`, `human-in-the-loop`
  - Stack and category: `python`, `fastapi`, `nextjs`

## 2. System Architecture

```text
+-----------------------------------------------------------------------+
|     Next.js European Compliance Dossier & Registry Desk (src/app/)    |
|  Dossier Intake -> UBO Ownership Tree -> Sanctions & HITL Passport    |
+-----------------------------------------------------------------------+
                                   |
                         REST JSON (/api/*)
                                   v
+-----------------------------------------------------------------------+
|          Python 3.12 FastAPI KYB & AML Engine (kybguard/)             |
|                                                                       |
|  +-------------------------------+   +-----------------------------+  |
|  | Registry & Dossier Extractor  |-->| Recursive UBO Graph Solver  |  |
|  | - Parses JSON/MD/CSV extracts |   | - Exact Decimal arithmetic  |  |
|  | - IBAN mod-97 & country check |   | - Cycle & self-loop guards  |  |
|  | - VAT/Reg ID & director drift |   | - Diamond path summation    |  |
|  +-------------------------------+   +-----------------------------+  |
|                                                    |                  |
|                                                    v                  |
|  +-----------------------------------------------------------------+  |
|  |     Hybrid Sanctions/PEP Screener & Risk Decision Engine        |  |
|  |  - Unicode NFKD + RO/DE/FR/PL transliteration normalization     |  |
|  |  - pgvector cosine + Jaro-Winkler / token Jaccard scoring       |  |
|  |  - Deterministic EU AML risk tiers + optional validated LLM memo|  |
|  +-----------------------------------------------------------------+  |
+-------------------------------------|---------------------------------+
                                      |
               +----------------------+----------------------+
               v                                             v
+---------------------------------------+     +-------------------------+
| Supabase Postgres (kybguard_* with    |     | Optional n8n Webhook    |
| pgvector HNSW, tsvector & SQLite WAL) |     | (Anti-SSRF + HMAC-256)  |
+---------------------------------------+     +-------------------------+
```

## 3. Mathematical, Algorithmic and Compliance Specifications

### 3.1 Recursive UBO Effective Ownership Graph Solver

Corporate ownership is represented as a directed weighted graph $G = (V, E)$ where edge $u \xrightarrow{p} v$ means shareholder $u$ owns $p \in (0, 100]$ percent of entity $v$.

- Exact arithmetic: all percentages use `decimal.Decimal` quantized to 4 fractional digits internally and converted to integer basis points (`0..10000`) for display and threshold comparison, preventing floating-point drift (for example, preventing `25.00%` from becoming `24.999999%`).
- Effective stake formula for natural person $u$ in target applicant $T$:
  `EffectiveStake(u, T) = sum_{all simple paths P from u to T} prod_{e in P} (weight(e) / 100)`
- Diamond path summation: if `Person X` holds stakes through two separate holding companies (`HoldCo A` and `HoldCo B`), both simple paths are summed accurately and returned in `paths` for audit traceability.
- Cycle and self-loop guard: DFS tracks the active recursion stack. Circular shareholding (`A -> B -> A`) and self-ownership (`A -> A`) abort resolution and return HTTP `422` with the exact cycle path.
- Over-allocation guard: if the sum of incoming shareholder percentages for any single target node exceeds `100.00%`, the solver raises an `Ownership Cap Violation` (`CRITICAL` discrepancy) and flags the exact node and total.
- Unknown or missing shareholder equity: if a node sums to less than `100.00%`, the solver records the unallocated residual share (`unallocated_pct`) as a transparency notice instead of silently normalizing.
- EU AML 4AMLD/5AMLD threshold rule: any natural person with `EffectiveStake >= 25.00%` (`2500` bps) is classified as a mandatory `UBO` (`control_basis = "equity_threshold"`).
- Dispersed ownership fallback: if no natural person reaches `25.00%`, the solver automatically promotes listed Senior Managing Officials (`entity_type = "senior_manager"` or applicant directors) as fallback UBOs (`control_basis = "senior_management_fallback"`).
- Depth guard: graph depth is capped at `16` hops to prevent pathological input payloads.

### 3.2 Diacritic-Safe Hybrid Sanctions and PEP Screening

1. Multilingual entity normalization (`normalize_entity_name`):
   - Lowercases input and applies explicit European transliterations before folding: `ș/ş -> s`, `ț/ţ -> t`, `ă/â -> a`, `î -> i`, `ä -> ae`, `ö -> oe`, `ü -> ue`, `ß -> ss`, `ł -> l`, `đ -> d`, `ø -> o`, `æ -> ae`, `œ -> oe`.
   - Applies Unicode `NFKD` decomposition and removes combining diacritic marks (`Mn`).
   - Strips punctuation and common European legal suffixes (`SRL`, `S.R.L.`, `SA`, `S.A.`, `GmbH`, `UG`, `AG`, `B.V.`, `BV`, `N.V.`, `NV`, `Ltd`, `Limited`, `Inc`, `Corp`, `LLC`, `SAS`, `SARL`, `Sp. z o.o.`, `OÜ`, `Kft`, `S.p.A.`, `AB`, `Oy`, `ApS`) when computing core comparison tokens.
   - Keeps both `normalized_full` and `normalized_core` so audit views display exactly what was transformed.
2. Deterministic 384-dimensional embeddings (`embeddings.py`):
   - Encodes normalized word tokens, character 3-grams, character 4-grams, and phonetic consonant skeletons (Soundex-like normalized tokens) into a L2-normalized 384-float vector.
   - Runs identically in Postgres (`pgvector` cosine distance `<=>`) and Python SQLite fallback with zero external embedding API dependency.
3. Composite match score (`0.0000 .. 1.0000`):
   `MatchScore = 0.45 * LexicalScore + 0.55 * CosineSim`
   where `LexicalScore = 0.55 * JaroWinkler(a, b) + 0.45 * TokenJaccard(a, b)`.
   - `>= 0.86`: `high_confidence_hit` (`CRITICAL` risk escalation)
   - `0.72 .. 0.8599`: `fuzzy_review` (`MEDIUM` or `HIGH` HITL compliance review)
   - `< 0.72`: `cleared` (nearest candidate score is still logged for audit defensibility)
4. Screening targets: every applicant legal name, every declared/registry director, and every natural person or intermediate corporate node in the ownership graph is screened against the workspace and global evaluation watchlists.
5. Watchlist disclaimer: all seeded watchlist entries are fictionalized evaluation records clearly tagged `EVAL_SYNTHETIC` for safe testing and demonstration.

### 3.3 Registry vs Declaration Cross-Check Rules

1. Legal entity name mismatch: Jaro-Winkler similarity between normalized declared and registry core names is `< 0.85` (`HIGH` severity).
2. Registration or VAT ID mismatch: exact comparison fails after uppercasing and removing spaces, dots, hyphens, and slashes (`CRITICAL` severity).
3. Jurisdiction mismatch: declared incorporation ISO-2 country differs from registry ISO-2 country (`HIGH` severity).
4. Director or signatory drift: any declared director missing from the commercial registry extract (`HIGH`), or any registry director omitted from the declaration (`MEDIUM`).
5. IBAN validation and cross-border check:
   - Structural validation + ISO 7064 mod-97 checksum validation when a full IBAN is supplied.
   - Country prefix check: if the IBAN ISO-2 prefix differs from the incorporation country without a documented `cross_border_iban_rationale` (`>= 10` chars), logs `Cross-Border Settlement Warning` (`MEDIUM` severity).
   - High-risk jurisdiction check against a configurable list of EU/FATF enhanced-due-diligence ISO-2 codes (`HIGH` severity).
6. Ownership cap violation: any entity whose incoming ownership sums above `100.00%` (`CRITICAL` severity).
7. Address drift: significant divergence (`TokenJaccard < 0.45`) between declared registered address and registry extract address (`LOW` or `MEDIUM` severity).

### 3.4 Risk Scoring and Deterministic Compliance Decision Tiers

Risk score is an integer in `0..100` derived deterministically from findings (capped at `100`):
- High-confidence sanctions/PEP hit (`>= 0.86`): `+65`
- Fuzzy sanctions/PEP match (`0.72..0.8599`): `+30` (max `+45` across multiple fuzzy hits)
- Ownership cap violation (`> 100%`): `+40`
- Registration / VAT ID mismatch: `+35`
- Jurisdiction mismatch: `+25`
- Legal entity name mismatch: `+25`
- Missing declared director in registry: `+20`
- Registry director omitted from declaration: `+12`
- Invalid IBAN mod-97 checksum: `+20`
- Cross-border IBAN mismatch without rationale: `+15`
- Enhanced-due-diligence jurisdiction involvement: `+20`
- Dispersed ownership fallback activated: `+10`
- Address drift: `+8`

Decision tiers:
- `0..24`: `LOW` (`recommended_action = "auto_clear_eligible"`, initial status `cleared`)
- `25..54`: `MEDIUM` (`recommended_action = "hitl_review"`, initial status `hitl_review`)
- `55..100`: `HIGH` (`recommended_action = "escalated_hold"`, initial status `escalated_hold`)

### 3.5 AI Compliance Memo and Deterministic Fallback

- When `GEMINI_API_KEY` or `OPENAI_API_KEY` is configured, `ai_client.py` generates a concise executive compliance summary validated strictly through a Pydantic schema (`ComplianceMemo`: `headline`, `summary`, `key_risk_factors`, `recommended_checks`, `confidence_note`, `source`).
- When no key is configured, the provider times out, HTTP errors occur, or schema validation fails, `ai_client.py` returns a complete deterministic compliance memo derived directly from the computed UBO tree, screening hits, and discrepancy rules (`source = "deterministic"`).

### 3.6 Storage Schema (`kybguard_*` and SQLite WAL Fallback)

Supabase Postgres tables (all isolated with `kybguard_` prefix and RLS enabled):
- `kybguard_workspaces` (`workspace_id`, `label`, `is_demo`, `created_at`)
- `kybguard_dossiers` (`dossier_id`, `workspace_id`, `company_name`, `registration_id`, `jurisdiction`, `iban`, `iban_country`, `declared_payload`, `registry_payload`, `ubo_summary`, `screening_results`, `discrepancies`, `compliance_memo`, `risk_score`, `risk_tier`, `status`, `reviewer_name`, `decision_note`, `decided_at`, `created_at`, `updated_at`)
- `kybguard_ubo_nodes` (`id`, `dossier_id`, `workspace_id`, `entity_name`, `entity_type`, `parent_name`, `ownership_pct`, `effective_stake_pct`, `is_ubo`, `control_basis`)
- `kybguard_watchlist` (`id`, `workspace_id`, `list_source`, `entity_name`, `normalized_name`, `normalized_core`, `entity_type`, `country`, `program`, `is_synthetic`, `embedding vector(384)`, `tsv tsvector`, `created_at`)
- `kybguard_audit_log` (`id`, `workspace_id`, `dossier_id`, `event_type`, `actor`, `details`, `created_at`)
- `kybguard_webhook_outbox` (`id`, `workspace_id`, `dossier_id`, `target_url`, `event_type`, `payload`, `signature`, `status`, `http_status`, `error_message`, `created_at`)
- `kybguard_rate_limits` (`bucket_key`, `window_start`, `request_count`) + RPC `kybguard_consume_rate_limit`
- RPC `kybguard_match_watchlist(p_workspace_id, p_query_embedding, p_query_text, p_limit)` using `pgvector` HNSW cosine similarity.

Local and test mode uses SQLite WAL (`kybguard.db` or `:memory:` / temp path via `KYBGUARD_SQLITE_PATH`) with identical API responses and workspace scoping.

### 3.7 Security Guardrails and Edge Cases

1. Cyclic shareholding and self-loops: rejected immediately with HTTP `422` and the cycle trace.
2. Node count and depth limits: max `60` ownership edges, max depth `16`, max `20` directors per dossier.
3. Upload limits and XSS safety: uploaded registry files (`.json`, `.md`, `.txt`, `.csv`) capped at `2 MB` and `25,000` characters; all dynamic strings render as plain React text nodes with zero `dangerouslySetInnerHTML`.
4. Anti-SSRF webhook delivery (`webhook.py`):
   - Requires `https://` scheme (optional `KYBGUARD_ALLOW_HTTP_WEBHOOK=true` strictly for automated local unit tests with loopback mocks).
   - Rejects embedded credentials (`user:pass@host`).
   - Resolves DNS via `socket.getaddrinfo` and blocks private, loopback, link-local, multicast, reserved, unspecified, and cloud metadata IPs (`169.254.169.254`, `100.64.0.0/10`, etc.).
   - Disables HTTP redirects (`follow_redirects=False`) so attackers cannot bounce requests to internal hosts.
   - Signs every payload using `HMAC-SHA256` with timestamp prefix (`{timestamp}.{raw_body}`) in `X-KYBGuard-Signature` and `X-KYBGuard-Timestamp`.
5. Mandatory human sign-off: transitioning a dossier to `approved` or `rejected` requires a non-empty `reviewer_name` (`>= 2` chars) and `decision_note` (`>= 10` chars).
6. Workspace scoping and rate limiting: every mutating and screening endpoint enforces `workspace_id` validation (`[a-zA-Z0-9_-]{3,64}`) and per-IP/per-route rate limits backed by `kybguard_consume_rate_limit` (or in-memory sliding window fallback in SQLite mode).

## 4. Core Workflows and UI Routes

1. `/` (Compliance Triage Desk and Dossier Inspector):
   - Filterable list of KYB dossiers (`Cleared`, `HITL Review`, `Escalated Hold`, `Approved`, `Rejected`) with search and workspace scoping.
   - Interactive Multi-Tier UBO Ownership Tree showing exact `Decimal` stakes, diamond path contributions, `>= 25.00%` UBO threshold badges, and fallback notices.
   - Split Sanctions Hybrid Match Evidence table (lexical vs vector vs composite score, normalized form) and Registry Discrepancy Diff column.
   - Deterministic/LLM Compliance Memo panel, Compliance Officer decision gate (Approve, Hold, Reject with rationale), and optional signed n8n webhook dispatch form with delivery log.
   - Printable A4 KYB Compliance Passport view and CSV dossier export.
2. `/intake` (New Corporate Onboarding and Registry Upload):
   - Loadable European evaluation scenarios:
     - German GmbH Multi-Tier Holding (diamond path where `25.00%`+ threshold triggers across two layers)
     - Romanian/Moldovan SRL Diacritic Alias Check (`Ștefan` / `Müller` transliteration hit)
     - Cross-Border IBAN and Director Drift (mismatched registry ID, omitted director, IBAN country prefix drift)
     - Dispersed Ownership Fallback (no shareholder >= 25%, senior managing official promoted)
   - Upload or paste raw Commercial Registry Extract (`JSON`, `Markdown`, `CSV`, or `TXT`) with live parser preview.
   - Dynamic UBO cap-table edge builder with instant validation preview and full dossier submission.
3. `/watchlist` (Sanctions Screener, Watchlist Manager and Audit Ledger):
   - Live ad-hoc hybrid sanctions search tester showing raw input, normalized core name, phonetic skeleton, lexical score, cosine similarity, and composite score breakdown.
   - Create and delete workspace-scoped custom watchlist entries.
   - Filterable compliance audit log ledger, CSV ledger export, and full A4 Compliance Passport drawer/print view for any dossier.

## 5. Visual Design Identity and Stack

- Aesthetic: Editorial European RegTech light theme on warm ivory paper (`#FAF8F5`), parchment cards (`#F3EFE8`), hairline rules (`#E4DDD3`), deep Prussian navy ink (`#0F1E36`), slate secondary ink (`#475569`), verified emerald (`#15803D`), escalation burgundy (`#9F1239`), review amber (`#B45309`), navy accent (`#1E3A8A`).
- Typography: `Lora` for dossier titles and Compliance Passport headings, `Inter` for controls and tables, `JetBrains Mono` (`tabular-nums`) for registration IDs, IBANs, ownership percentages, basis points, and similarity scores.
- Responsive and anti-slop rules: zero gradients, zero neon glows, `white-space: nowrap; flex-shrink: 0` on all buttons, tabs, and badges, fluid `clamp()` headings, WCAG 2.1 AA contrast (`>= 4.5:1`), zero horizontal overflow across `320px`, `375px`, `768px`, `1024px`, `1440px`, and `1920px`.
- Stack:
  - Frontend: Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4 (`src/`).
  - Backend: Python 3.12, FastAPI, Pydantic v2, `httpx`, Supabase Postgres (`pgvector` + `tsvector`), SQLite WAL fallback (`kybguard/`, `api/index.py`).
  - Vercel deployment: `vercel.json` hybrid rewrite `/api/:path*` to `/api/index.py?__vercel_path=/api/:path*`.

## 6. Directory Structure

```text
kybguard/
├── api/
│   └── index.py                             # Vercel Python FastAPI ASGI entrypoint
├── kybguard/
│   ├── __init__.py
│   ├── config.py                            # Thresholds, env vars, limits
│   ├── models.py                            # Pydantic v2 request/response models
│   ├── normalizer.py                        # NFKD + EU diacritic & suffix normalization
│   ├── ubo_graph.py                         # Exact Decimal UBO solver + cycle/cap guards
│   ├── embeddings.py                        # Deterministic 384-dim semantic + phonetic vectors
│   ├── screener.py                          # Hybrid lexical + vector sanctions/PEP screener
│   ├── discrepancies.py                     # Registry parser, IBAN mod-97 & drift checks
│   ├── ai_client.py                         # Validated LLM memo + deterministic fallback
│   ├── webhook.py                           # Anti-SSRF n8n dispatcher + HMAC-SHA256
│   ├── storage.py                           # Supabase Postgres REST/RPC + SQLite WAL
│   ├── seed.py                              # Realistic EU dossiers & synthetic watchlist
│   └── server.py                            # FastAPI routes, validation & rate limits
├── src/
│   ├── app/                                 # /, /intake, /watchlist, layout.tsx, globals.css
│   ├── components/                          # NavBar, UboOwnershipTree, SanctionsMatchTable,
│   │                                        # DiscrepancyList, CompliancePassport, DecisionGate
│   └── lib/                                 # Typed API client, formatters, CSV export helpers
├── docs/
│   ├── ARCHITECTURE.md
│   ├── UBO_AND_SANCTIONS_RULES.md
│   ├── supabase_schema.sql
│   └── images/
├── tests/                                   # pytest suite (graph, diacritics, IBAN, SSRF, API)
├── pyproject.toml
├── requirements.txt
├── package.json
├── tsconfig.json
├── next.config.ts
├── postcss.config.mjs
├── eslint.config.mjs
├── vercel.json
├── .env.example
├── .gitignore
├── LICENSE
├── README.md
└── MASTER_PLAN.md
```

## 7. Implementation Roadmap

1. Ecosystem audit, `MASTER_PLAN.md` refinement, public GitHub repository with `About` and 14 topics, `LICENSE`, `.env.example`, `docs/`, and initial `README.md`.
2. Apply `docs/supabase_schema.sql` (`kybguard_*` tables, HNSW and GIN indexes, RLS policies, RPCs) to the isolated Supabase Postgres database and verify SQLite WAL parity.
3. Implement Python 3.12 FastAPI KYB/AML engine (`kybguard/`, `api/index.py`) and complete `pytest` + `ruff` verification.
4. Implement Next.js 16 RegTech UI (`/`, `/intake`, `/watchlist`) with interactive UBO tree, hybrid screening views, registry diff, HITL officer sign-off gate, webhook dispatch, CSV export, and A4 Compliance Passport printing.
5. Run automated QA (`pytest`, `ruff`, `tsc --noEmit`, `eslint .`, `next build`), deploy live to Vercel, configure environment variables, and verify live API, persistence, 6-viewport Playwright layout checks, and accessibility (`accesslumens`).
6. Deferred final stage: brand logo, live UI screenshots, and `docs/images/kybguard_demo.gif`.
