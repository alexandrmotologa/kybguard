# Architecture

`kybguard` splits the system into a thin Next.js client (`src/`), a Python 3.12 FastAPI engine (`kybguard/`), and a pluggable persistence layer supporting PostgreSQL (`pgvector` and `tsvector`) or local SQLite WAL.

## Request flow

1. Client pages (`/`, `/intake`, `/watchlist`) call `/api/*` endpoints using the typed client in `src/lib/api.ts`.
2. In local development, Next.js rewrites `/api/:path*` to `http://127.0.0.1:8000/api/:path*`. On Vercel, `vercel.json` rewrites `/api/:path*` to `/api/index.py?__vercel_path=/api/:path*`, where `_VercelRewritePathMiddleware` restores the original path before passing the request to FastAPI.
3. FastAPI validates payloads with Pydantic v2, validates `workspace_id`, enforces rate limiting, and invokes the deterministic KYB modules:
   - `discrepancies.py` parses uploaded registry extracts, validates IBAN mod-97 checksums, and compares declared vs registry fields.
   - `ubo_graph.py` builds the directed ownership graph using `decimal.Decimal`, rejects cycles and self-loops with HTTP `422`, flags totals over `100.00%`, sums diamond paths, and applies the `25.00%` threshold and Senior Managing Official fallback.
   - `normalizer.py` and `embeddings.py` fold European diacritics, apply transliteration maps, strip legal suffixes, and produce L2-normalized 384-dimensional vectors.
   - `screener.py` scores every legal entity, director, and UBO node against the watchlist using composite lexical and cosine similarity.
   - `ai_client.py` calls an optional LLM provider with strict schema validation and falls back to a deterministic memo whenever unconfigured or invalid.
4. `storage.py` persists dossiers, UBO nodes, audit events, and webhook outbox records to Supabase Postgres via PostgREST and RPCs when `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are set, or to SQLite WAL otherwise.
5. `webhook.py` validates outbound n8n webhook URLs against SSRF targets after DNS resolution, disables redirects, signs payloads with `HMAC-SHA256`, and records delivery results in `kybguard_webhook_outbox`.

## Module responsibilities

| Module | Responsibility |
| --- | --- |
| `kybguard/config.py` | Threshold constants, upload caps, high-risk ISO-2 codes, and environment loading |
| `kybguard/models.py` | Pydantic v2 schemas for API requests, responses, and internal domain records |
| `kybguard/normalizer.py` | European transliteration, NFKD folding, suffix stripping, phonetic skeleton |
| `kybguard/ubo_graph.py` | Exact `Decimal` UBO solver, cycle detector, cap validator, fallback promotion |
| `kybguard/embeddings.py` | Deterministic 384-dim semantic and phonetic hashing vectors |
| `kybguard/screener.py` | Composite lexical + cosine sanctions and PEP screening engine |
| `kybguard/discrepancies.py` | JSON/MD/CSV/TXT registry parser, IBAN mod-97 validator, drift detector |
| `kybguard/ai_client.py` | Optional Gemini/OpenAI memo generator with Pydantic validation and deterministic fallback |
| `kybguard/webhook.py` | Anti-SSRF DNS guard, redirect blocking, `HMAC-SHA256` n8n webhook delivery |
| `kybguard/storage.py` | Supabase REST/RPC adapter and SQLite WAL adapter with workspace isolation |
| `kybguard/seed.py` | Realistic European evaluation dossiers and `EVAL_SYNTHETIC` watchlist records |
| `kybguard/server.py` | FastAPI endpoints, error mapping, CORS, security headers, rate limiting |
| `api/index.py` | Vercel Python ASGI wrapper restoring rewritten `/api/*` paths |

## Security boundaries

- Workspace isolation: every mutating, dossier, watchlist, and audit query scopes records by `workspace_id` matching `^[a-zA-Z0-9_-]{3,64}$`.
- Rate limiting: `kybguard_consume_rate_limit` in Postgres (sliding 60-second window) or an in-memory thread-safe counter in SQLite mode.
- Upload caps: registry uploads reject payloads above `2 MB` or `25,000` characters.
- Graph bounds: maximum `60` ownership edges, `16` hops depth, and `20` directors per dossier.
- Output safety: frontend renders all user-supplied and registry strings as plain React text nodes without HTML injection APIs.
- Human sign-off: `approved` and `rejected` transitions reject requests missing `reviewer_name` or a `decision_note` of at least 10 characters.
- Webhook safety: HTTPS enforced by default, credentials in URLs rejected, private/loopback/link-local/metadata IPs blocked after DNS resolution, redirects disabled, and payloads signed with `X-KYBGuard-Signature` (`sha256=<hex>`) and `X-KYBGuard-Timestamp`.
