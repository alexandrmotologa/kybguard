"""Dual persistence layer: Supabase Postgres (pgvector + RPC) and local SQLite WAL fallback."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from kybguard.config import GLOBAL_WATCHLIST_WORKSPACE, Settings
from kybguard.embeddings import cosine_similarity, embed_entity_text, format_pgvector
from kybguard.models import AuditEventRecord, DossierRecord, WatchlistEntry, WebhookDispatchRecord
from kybguard.normalizer import normalize_entity_name
from kybguard.seed import SEED_WATCHLIST_RECORDS

logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class InMemoryRateLimiter:
    """Thread-safe fixed-window rate limiter used in local SQLite mode."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, int]] = {}

    def consume(self, bucket_key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int, int]:
        now = time.monotonic()
        with self._lock:
            start, count = self._buckets.get(bucket_key, (now, 0))
            if now - start >= window_seconds:
                start, count = now, 1
            else:
                count += 1
            self._buckets[bucket_key] = (start, count)
            if count > limit:
                retry = max(1, int(window_seconds - (now - start)) + 1)
                return False, count, retry
            return True, count, 0


class KybStorage:
    """Unified repository supporting Supabase Postgres REST/RPC and local SQLite WAL."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.backend = "supabase" if settings.uses_supabase else "sqlite"
        self._mem_limiter = InMemoryRateLimiter()
        self._sqlite_lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._http_client: httpx.Client | None = None
        if self.backend == "sqlite":
            self._init_sqlite()
        else:
            self._http_client = httpx.Client(
                timeout=httpx.Timeout(10.0, connect=5.0),
                limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
            )
            self._ensure_supabase_seed_watchlist()

    def close(self) -> None:
        if self._http_client is not None:
            self._http_client.close()
            self._http_client = None
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # ------------------------------------------------------------------ SQLite setup

    def _init_sqlite(self) -> None:
        path = self.settings.sqlite_path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS kybguard_workspaces (
                workspace_id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS kybguard_dossiers (
                dossier_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                company_name TEXT NOT NULL,
                registration_id TEXT NOT NULL,
                jurisdiction TEXT NOT NULL,
                iban TEXT NOT NULL DEFAULT '',
                iban_country TEXT NOT NULL DEFAULT '',
                declared_payload TEXT NOT NULL,
                registry_payload TEXT NOT NULL,
                ubo_summary TEXT NOT NULL,
                screening_results TEXT NOT NULL,
                discrepancies TEXT NOT NULL,
                compliance_memo TEXT NOT NULL,
                risk_score INTEGER NOT NULL,
                risk_tier TEXT NOT NULL,
                status TEXT NOT NULL,
                reviewer_name TEXT,
                decision_note TEXT,
                decided_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS kybguard_ubo_nodes (
                id TEXT PRIMARY KEY,
                dossier_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                entity_name TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                parent_name TEXT,
                ownership_pct TEXT NOT NULL,
                effective_stake_pct TEXT NOT NULL,
                is_ubo INTEGER NOT NULL,
                control_basis TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (dossier_id) REFERENCES kybguard_dossiers(dossier_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS kybguard_watchlist (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                list_source TEXT NOT NULL,
                entity_name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                normalized_core TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                country TEXT NOT NULL,
                program TEXT NOT NULL,
                is_synthetic INTEGER NOT NULL DEFAULT 1,
                embedding TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS kybguard_audit_log (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                dossier_id TEXT,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS kybguard_webhook_outbox (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                dossier_id TEXT NOT NULL,
                target_url TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                signature TEXT NOT NULL,
                status TEXT NOT NULL,
                http_status INTEGER,
                error_message TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
        self._conn = conn
        self._seed_sqlite_watchlist()

    def _seed_sqlite_watchlist(self) -> None:
        assert self._conn is not None
        now = utc_now_iso()
        with self._sqlite_lock:
            for item in SEED_WATCHLIST_RECORDS:
                name = str(item["entity_name"])
                norm = normalize_entity_name(name)
                emb = embed_entity_text(name)
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO kybguard_watchlist
                    (id, workspace_id, list_source, entity_name, normalized_name, normalized_core,
                     entity_type, country, program, is_synthetic, embedding, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(item["id"]),
                        GLOBAL_WATCHLIST_WORKSPACE,
                        str(item["list_source"]),
                        name,
                        norm.normalized_full,
                        norm.normalized_core,
                        str(item["entity_type"]),
                        str(item["country"]),
                        str(item["program"]),
                        1 if item.get("is_synthetic", True) else 0,
                        json.dumps(emb),
                        now,
                    ),
                )
            self._conn.commit()

    # ------------------------------------------------------------------ Supabase HTTP helper

    def _sb_headers(self, *, prefer: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.settings.supabase_service_role_key,
            "Authorization": f"Bearer {self.settings.supabase_service_role_key}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _sb_url(self, path: str) -> str:
        return f"{self.settings.supabase_url}/rest/v1/{path.lstrip('/')}"

    def _client(self) -> httpx.Client:
        if self._http_client is None:
            self._http_client = httpx.Client(
                timeout=httpx.Timeout(10.0, connect=5.0),
                limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
            )
        return self._http_client

    def _ensure_supabase_seed_watchlist(self) -> None:
        try:
            client = self._client()
            rows = []
            for item in SEED_WATCHLIST_RECORDS:
                name = str(item["entity_name"])
                norm = normalize_entity_name(name)
                emb = embed_entity_text(name)
                rows.append(
                    {
                        "id": str(item["id"]),
                        "workspace_id": GLOBAL_WATCHLIST_WORKSPACE,
                        "list_source": str(item["list_source"]),
                        "entity_name": name,
                        "normalized_name": norm.normalized_full,
                        "normalized_core": norm.normalized_core,
                        "entity_type": str(item["entity_type"]),
                        "country": str(item["country"]),
                        "program": str(item["program"]),
                        "is_synthetic": bool(item.get("is_synthetic", True)),
                        "embedding": format_pgvector(emb),
                    }
                )
            resp = client.post(
                self._sb_url("kybguard_watchlist"),
                headers=self._sb_headers(prefer="resolution=ignore-duplicates,return=minimal"),
                params={"on_conflict": "id"},
                json=rows,
                timeout=8.0,
            )
            if resp.status_code >= 400:
                logger.warning("Supabase watchlist seed returned %s: %s", resp.status_code, resp.text)
        except httpx.HTTPError as exc:
            logger.warning("Supabase watchlist seed failed: %s", exc)

    # ------------------------------------------------------------------ Workspaces & rate limit

    def ensure_workspace(
        self, workspace_id: str, label: str = "KYB Compliance Desk", is_demo: bool = False
    ) -> None:
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO kybguard_workspaces (workspace_id, label, is_demo, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (workspace_id, label, 1 if is_demo else 0, utc_now_iso()),
                )
                self._conn.commit()
            return

        resp = self._client().post(
            self._sb_url("kybguard_workspaces"),
            headers=self._sb_headers(prefer="resolution=ignore-duplicates,return=minimal"),
            params={"on_conflict": "workspace_id"},
            json=[{"workspace_id": workspace_id, "label": label, "is_demo": is_demo}],
            timeout=8.0,
        )
        resp.raise_for_status()

    def consume_rate_limit(
        self, bucket_key: str, limit: int, window_seconds: int = 60
    ) -> tuple[bool, int, int]:
        if self.backend == "sqlite":
            return self._mem_limiter.consume(bucket_key, limit, window_seconds)
        try:
            resp = self._client().post(
                self._sb_url("rpc/kybguard_consume_rate_limit"),
                headers=self._sb_headers(),
                json={
                    "p_bucket_key": bucket_key,
                    "p_limit": limit,
                    "p_window_seconds": window_seconds,
                },
                timeout=4.0,
            )
            resp.raise_for_status()
            rows = resp.json()
            if rows:
                row = rows[0]
                return bool(row["allowed"]), int(row["current_count"]), int(row["retry_after_seconds"])
        except httpx.HTTPError as exc:
            logger.warning("Supabase rate limit RPC fallback: %s", exc)
        return self._mem_limiter.consume(bucket_key, limit, window_seconds)

    # ------------------------------------------------------------------ Watchlist operations

    def list_watchlist(self, workspace_id: str) -> list[WatchlistEntry]:
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                cur = self._conn.execute(
                    """
                    SELECT id, workspace_id, list_source, entity_name, normalized_name, normalized_core,
                           entity_type, country, program, is_synthetic, created_at
                    FROM kybguard_watchlist
                    WHERE workspace_id IN (?, ?)
                    ORDER BY is_synthetic ASC, entity_name ASC
                    """,
                    (GLOBAL_WATCHLIST_WORKSPACE, workspace_id),
                )
                rows = cur.fetchall()
            return [
                WatchlistEntry(
                    id=r["id"],
                    workspace_id=r["workspace_id"],
                    list_source=r["list_source"],
                    entity_name=r["entity_name"],
                    normalized_name=r["normalized_name"],
                    normalized_core=r["normalized_core"],
                    entity_type=r["entity_type"],
                    country=r["country"],
                    program=r["program"],
                    is_synthetic=bool(r["is_synthetic"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]

        resp = self._client().get(
            self._sb_url("kybguard_watchlist"),
            headers=self._sb_headers(),
            params={
                "select": "id,workspace_id,list_source,entity_name,normalized_name,normalized_core,entity_type,country,program,is_synthetic,created_at",
                "workspace_id": f"in.({GLOBAL_WATCHLIST_WORKSPACE},{workspace_id})",
                "order": "is_synthetic.asc,entity_name.asc",
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        return [WatchlistEntry.model_validate(item) for item in resp.json()]

    def query_watchlist_candidates(
        self, workspace_id: str, query: str, limit: int = 12
    ) -> list[dict[str, object]]:
        norm = normalize_entity_name(query)
        query_vec = embed_entity_text(query)

        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                cur = self._conn.execute(
                    """
                    SELECT id, workspace_id, list_source, entity_name, normalized_name, normalized_core,
                           entity_type, country, program, is_synthetic, embedding
                    FROM kybguard_watchlist
                    WHERE workspace_id IN (?, ?)
                    """,
                    (GLOBAL_WATCHLIST_WORKSPACE, workspace_id),
                )
                rows = cur.fetchall()
            cap = max(1, min(limit, 50))
            query_tokens = set(norm.tokens)
            scored: list[dict[str, object]] = []
            for r in rows:
                emb = json.loads(r["embedding"])
                cos = cosine_similarity(query_vec, emb)
                row_core = str(r["normalized_core"] or "")
                row_tokens = set(row_core.split()) if row_core else set()
                token_hits = len(query_tokens & row_tokens) if query_tokens else 0
                exact_sub = bool(norm.normalized_core and norm.normalized_core in row_core)
                lexical_rank = float(token_hits) + (2.0 if exact_sub else 0.0)
                scored.append(
                    {
                        "id": r["id"],
                        "workspace_id": r["workspace_id"],
                        "list_source": r["list_source"],
                        "entity_name": r["entity_name"],
                        "normalized_name": r["normalized_name"],
                        "normalized_core": r["normalized_core"],
                        "entity_type": r["entity_type"],
                        "country": r["country"],
                        "program": r["program"],
                        "is_synthetic": bool(r["is_synthetic"]),
                        "cosine_similarity": cos,
                        "lexical_rank": lexical_rank,
                    }
                )
            # Combine top vector hits with lexical hits so exact token matches are never dropped.
            vec_top = sorted(scored, key=lambda x: -float(x["cosine_similarity"]))[:cap]  # type: ignore[arg-type]
            lex_top = sorted(
                (x for x in scored if float(x["lexical_rank"]) > 0.0),  # type: ignore[arg-type]
                key=lambda x: (-float(x["lexical_rank"]), -float(x["cosine_similarity"])),  # type: ignore[arg-type]
            )[:cap]
            merged_by_id: dict[str, dict[str, object]] = {}
            for item in lex_top + vec_top:
                merged_by_id.setdefault(str(item["id"]), item)
            merged = list(merged_by_id.values())
            merged.sort(
                key=lambda x: (
                    -max(float(x["cosine_similarity"]), 0.8 if float(x["lexical_rank"]) > 0.0 else 0.0),  # type: ignore[arg-type]
                    -float(x["cosine_similarity"]),  # type: ignore[arg-type]
                )
            )
            return merged[:cap]

        resp = self._client().post(
            self._sb_url("rpc/kybguard_match_watchlist"),
            headers=self._sb_headers(),
            json={
                "p_workspace_id": workspace_id,
                "p_query_embedding": format_pgvector(query_vec),
                "p_query_text": norm.normalized_core,
                "p_limit": max(1, min(limit, 50)),
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        return list(resp.json())

    def add_watchlist_entry(
        self,
        workspace_id: str,
        entity_name: str,
        entity_type: str,
        country: str,
        program: str,
        list_source: str,
    ) -> WatchlistEntry:
        self.ensure_workspace(workspace_id)
        entry_id = f"wl-{uuid.uuid4().hex[:12]}"
        norm = normalize_entity_name(entity_name)
        emb = embed_entity_text(entity_name)
        now = utc_now_iso()

        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                self._conn.execute(
                    """
                    INSERT INTO kybguard_watchlist
                    (id, workspace_id, list_source, entity_name, normalized_name, normalized_core,
                     entity_type, country, program, is_synthetic, embedding, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        entry_id,
                        workspace_id,
                        list_source,
                        entity_name.strip(),
                        norm.normalized_full,
                        norm.normalized_core,
                        entity_type,
                        country,
                        program,
                        json.dumps(emb),
                        now,
                    ),
                )
                self._conn.commit()
            return WatchlistEntry(
                id=entry_id,
                workspace_id=workspace_id,
                list_source=list_source,
                entity_name=entity_name.strip(),
                normalized_name=norm.normalized_full,
                normalized_core=norm.normalized_core,
                entity_type=entity_type,  # type: ignore[arg-type]
                country=country,
                program=program,
                is_synthetic=False,
                created_at=now,
            )

        row = {
            "id": entry_id,
            "workspace_id": workspace_id,
            "list_source": list_source,
            "entity_name": entity_name.strip(),
            "normalized_name": norm.normalized_full,
            "normalized_core": norm.normalized_core,
            "entity_type": entity_type,
            "country": country,
            "program": program,
            "is_synthetic": False,
            "embedding": format_pgvector(emb),
        }
        resp = self._client().post(
            self._sb_url("kybguard_watchlist"),
            headers=self._sb_headers(prefer="return=representation"),
            json=[row],
            timeout=8.0,
        )
        resp.raise_for_status()
        created = resp.json()[0]
        created.pop("embedding", None)
        created.pop("tsv", None)
        return WatchlistEntry.model_validate(created)

    def delete_watchlist_entry(self, workspace_id: str, entry_id: str) -> bool:
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                cur = self._conn.execute(
                    """
                    DELETE FROM kybguard_watchlist
                    WHERE id = ? AND workspace_id = ? AND is_synthetic = 0
                    """,
                    (entry_id, workspace_id),
                )
                self._conn.commit()
                return cur.rowcount > 0

        resp = self._client().delete(
            self._sb_url("kybguard_watchlist"),
            headers=self._sb_headers(prefer="return=representation"),
            params={
                "id": f"eq.{entry_id}",
                "workspace_id": f"eq.{workspace_id}",
                "is_synthetic": "eq.false",
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        return bool(resp.json())

    # ------------------------------------------------------------------ Dossiers

    def _row_to_dossier(self, row: dict[str, Any] | sqlite3.Row) -> DossierRecord:
        get = row.__getitem__

        def parse_json(val: Any) -> Any:
            return json.loads(val) if isinstance(val, str) else val

        return DossierRecord(
            dossier_id=get("dossier_id"),
            workspace_id=get("workspace_id"),
            company_name=get("company_name"),
            registration_id=get("registration_id"),
            jurisdiction=get("jurisdiction"),
            iban=get("iban") or "",
            iban_country=get("iban_country") or "",
            declared_payload=parse_json(get("declared_payload")),
            registry_payload=parse_json(get("registry_payload")),
            ubo_summary=parse_json(get("ubo_summary")),
            screening_results=parse_json(get("screening_results")),
            discrepancies=parse_json(get("discrepancies")),
            compliance_memo=parse_json(get("compliance_memo")),
            risk_score=int(get("risk_score")),
            risk_tier=get("risk_tier"),
            status=get("status"),
            reviewer_name=get("reviewer_name"),
            decision_note=get("decision_note"),
            decided_at=get("decided_at"),
            created_at=get("created_at"),
            updated_at=get("updated_at"),
        )

    def save_dossier(self, dossier: DossierRecord, *, skip_if_exists: bool = False) -> DossierRecord | None:
        self.ensure_workspace(dossier.workspace_id)
        if self.backend == "sqlite":
            assert self._conn is not None
            insert_sql = "INSERT OR IGNORE" if skip_if_exists else "INSERT"
            with self._sqlite_lock:
                cur = self._conn.execute(
                    f"""
                    {insert_sql} INTO kybguard_dossiers (
                        dossier_id, workspace_id, company_name, registration_id, jurisdiction,
                        iban, iban_country, declared_payload, registry_payload, ubo_summary,
                        screening_results, discrepancies, compliance_memo, risk_score, risk_tier,
                        status, reviewer_name, decision_note, decided_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        dossier.dossier_id,
                        dossier.workspace_id,
                        dossier.company_name,
                        dossier.registration_id,
                        dossier.jurisdiction,
                        dossier.iban,
                        dossier.iban_country,
                        dossier.declared_payload.model_dump_json(),
                        dossier.registry_payload.model_dump_json(),
                        dossier.ubo_summary.model_dump_json(),
                        json.dumps([r.model_dump() for r in dossier.screening_results]),
                        json.dumps([d.model_dump() for d in dossier.discrepancies]),
                        dossier.compliance_memo.model_dump_json(),
                        dossier.risk_score,
                        dossier.risk_tier,
                        dossier.status,
                        dossier.reviewer_name,
                        dossier.decision_note,
                        dossier.decided_at,
                        dossier.created_at,
                        dossier.updated_at,
                    ),
                )
                if skip_if_exists and cur.rowcount == 0:
                    return None
                for node in dossier.ubo_summary.nodes:
                    self._conn.execute(
                        """
                        INSERT INTO kybguard_ubo_nodes (
                            id, dossier_id, workspace_id, entity_name, entity_type,
                            parent_name, ownership_pct, effective_stake_pct, is_ubo,
                            control_basis, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            str(uuid.uuid4()),
                            dossier.dossier_id,
                            dossier.workspace_id,
                            node.entity_name,
                            node.entity_type,
                            node.parent_name,
                            node.ownership_pct,
                            node.effective_stake_pct,
                            1 if node.is_ubo else 0,
                            node.control_basis,
                            dossier.created_at,
                        ),
                    )
                self._conn.commit()
            return dossier

        payload = {
            "dossier_id": dossier.dossier_id,
            "workspace_id": dossier.workspace_id,
            "company_name": dossier.company_name,
            "registration_id": dossier.registration_id,
            "jurisdiction": dossier.jurisdiction,
            "iban": dossier.iban,
            "iban_country": dossier.iban_country,
            "declared_payload": dossier.declared_payload.model_dump(),
            "registry_payload": dossier.registry_payload.model_dump(),
            "ubo_summary": dossier.ubo_summary.model_dump(),
            "screening_results": [r.model_dump() for r in dossier.screening_results],
            "discrepancies": [d.model_dump() for d in dossier.discrepancies],
            "compliance_memo": dossier.compliance_memo.model_dump(),
            "risk_score": dossier.risk_score,
            "risk_tier": dossier.risk_tier,
            "status": dossier.status,
            "reviewer_name": dossier.reviewer_name,
            "decision_note": dossier.decision_note,
            "decided_at": dossier.decided_at,
            "created_at": dossier.created_at,
            "updated_at": dossier.updated_at,
        }
        nodes_rows = [
            {
                "dossier_id": dossier.dossier_id,
                "workspace_id": dossier.workspace_id,
                "entity_name": node.entity_name,
                "entity_type": node.entity_type,
                "parent_name": node.parent_name,
                "ownership_pct": float(node.ownership_pct),
                "effective_stake_pct": float(node.effective_stake_pct),
                "is_ubo": node.is_ubo,
                "control_basis": node.control_basis,
            }
            for node in dossier.ubo_summary.nodes
        ]
        prefer_header = (
            "resolution=ignore-duplicates,return=representation"
            if skip_if_exists
            else "return=representation"
        )
        client = self._client()
        params = {"on_conflict": "dossier_id"} if skip_if_exists else None
        resp = client.post(
            self._sb_url("kybguard_dossiers"),
            headers=self._sb_headers(prefer=prefer_header),
            params=params,
            json=[payload],
            timeout=10.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        if skip_if_exists and not rows:
            return None
        if nodes_rows:
            n_resp = client.post(
                self._sb_url("kybguard_ubo_nodes"),
                headers=self._sb_headers(prefer="return=minimal"),
                json=nodes_rows,
                timeout=10.0,
            )
            n_resp.raise_for_status()
        return self._row_to_dossier(rows[0])

    def list_dossiers(
        self,
        workspace_id: str,
        *,
        status: str | None = None,
        risk_tier: str | None = None,
        query: str | None = None,
    ) -> list[DossierRecord]:
        if self.backend == "sqlite":
            assert self._conn is not None
            sql = "SELECT * FROM kybguard_dossiers WHERE workspace_id = ?"
            params: list[Any] = [workspace_id]
            if status:
                sql += " AND status = ?"
                params.append(status)
            if risk_tier:
                sql += " AND risk_tier = ?"
                params.append(risk_tier)
            sql += " ORDER BY created_at DESC"
            with self._sqlite_lock:
                cur = self._conn.execute(sql, params)
                rows = cur.fetchall()
            records = [self._row_to_dossier(r) for r in rows]
        else:
            params_sb: dict[str, str] = {
                "workspace_id": f"eq.{workspace_id}",
                "order": "created_at.desc",
                "limit": "100",
            }
            if status:
                params_sb["status"] = f"eq.{status}"
            if risk_tier:
                params_sb["risk_tier"] = f"eq.{risk_tier}"
            resp = self._client().get(
                self._sb_url("kybguard_dossiers"),
                headers=self._sb_headers(),
                params=params_sb,
                timeout=8.0,
            )
            resp.raise_for_status()
            records = [self._row_to_dossier(r) for r in resp.json()]

        if query and query.strip():
            q = query.strip().lower()
            records = [
                r
                for r in records
                if q in r.company_name.lower()
                or q in r.registration_id.lower()
                or q in r.dossier_id.lower()
                or q in r.jurisdiction.lower()
            ]
        return records

    def get_dossier(self, workspace_id: str, dossier_id: str) -> DossierRecord | None:
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                cur = self._conn.execute(
                    "SELECT * FROM kybguard_dossiers WHERE workspace_id = ? AND dossier_id = ?",
                    (workspace_id, dossier_id),
                )
                row = cur.fetchone()
            return self._row_to_dossier(row) if row else None

        resp = self._client().get(
            self._sb_url("kybguard_dossiers"),
            headers=self._sb_headers(),
            params={
                "workspace_id": f"eq.{workspace_id}",
                "dossier_id": f"eq.{dossier_id}",
                "limit": "1",
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return self._row_to_dossier(rows[0]) if rows else None

    def update_dossier_decision(
        self,
        workspace_id: str,
        dossier_id: str,
        status: str,
        reviewer_name: str,
        decision_note: str,
    ) -> DossierRecord | None:
        now = utc_now_iso()
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                cur = self._conn.execute(
                    """
                    UPDATE kybguard_dossiers
                    SET status = ?, reviewer_name = ?, decision_note = ?, decided_at = ?, updated_at = ?
                    WHERE workspace_id = ? AND dossier_id = ?
                    """,
                    (status, reviewer_name, decision_note, now, now, workspace_id, dossier_id),
                )
                self._conn.commit()
                if cur.rowcount == 0:
                    return None
            return self.get_dossier(workspace_id, dossier_id)

        resp = self._client().patch(
            self._sb_url("kybguard_dossiers"),
            headers=self._sb_headers(prefer="return=representation"),
            params={
                "workspace_id": f"eq.{workspace_id}",
                "dossier_id": f"eq.{dossier_id}",
            },
            json={
                "status": status,
                "reviewer_name": reviewer_name,
                "decision_note": decision_note,
                "decided_at": now,
                "updated_at": now,
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return self._row_to_dossier(rows[0]) if rows else None

    def update_dossier_rescreen(
        self,
        dossier: DossierRecord,
    ) -> DossierRecord | None:
        now = utc_now_iso()
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                cur = self._conn.execute(
                    """
                    UPDATE kybguard_dossiers
                    SET screening_results = ?, compliance_memo = ?, risk_score = ?,
                        risk_tier = ?, status = ?, updated_at = ?
                    WHERE workspace_id = ? AND dossier_id = ?
                    """,
                    (
                        json.dumps([r.model_dump() for r in dossier.screening_results]),
                        dossier.compliance_memo.model_dump_json(),
                        dossier.risk_score,
                        dossier.risk_tier,
                        dossier.status,
                        now,
                        dossier.workspace_id,
                        dossier.dossier_id,
                    ),
                )
                self._conn.commit()
                if cur.rowcount == 0:
                    return None
            return self.get_dossier(dossier.workspace_id, dossier.dossier_id)

        resp = self._client().patch(
            self._sb_url("kybguard_dossiers"),
            headers=self._sb_headers(prefer="return=representation"),
            params={
                "workspace_id": f"eq.{dossier.workspace_id}",
                "dossier_id": f"eq.{dossier.dossier_id}",
            },
            json={
                "screening_results": [r.model_dump() for r in dossier.screening_results],
                "compliance_memo": dossier.compliance_memo.model_dump(),
                "risk_score": dossier.risk_score,
                "risk_tier": dossier.risk_tier,
                "status": dossier.status,
                "updated_at": now,
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return self._row_to_dossier(rows[0]) if rows else None

    # ------------------------------------------------------------------ Audit log & webhooks

    def record_audit_event(
        self,
        workspace_id: str,
        event_type: str,
        actor: str,
        details: dict[str, object],
        dossier_id: str | None = None,
    ) -> AuditEventRecord:
        self.ensure_workspace(workspace_id)
        event_id = str(uuid.uuid4())
        now = utc_now_iso()
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                self._conn.execute(
                    """
                    INSERT INTO kybguard_audit_log (id, workspace_id, dossier_id, event_type, actor, details, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (event_id, workspace_id, dossier_id, event_type, actor, json.dumps(details), now),
                )
                self._conn.commit()
            return AuditEventRecord(
                id=event_id,
                workspace_id=workspace_id,
                dossier_id=dossier_id,
                event_type=event_type,
                actor=actor,
                details=details,
                created_at=now,
            )

        resp = self._client().post(
            self._sb_url("kybguard_audit_log"),
            headers=self._sb_headers(prefer="return=representation"),
            json=[
                {
                    "id": event_id,
                    "workspace_id": workspace_id,
                    "dossier_id": dossier_id,
                    "event_type": event_type,
                    "actor": actor,
                    "details": details,
                }
            ],
            timeout=8.0,
        )
        resp.raise_for_status()
        return AuditEventRecord.model_validate(resp.json()[0])

    def list_audit_events(
        self,
        workspace_id: str,
        *,
        dossier_id: str | None = None,
        limit: int = 100,
    ) -> list[AuditEventRecord]:
        capped = max(1, min(limit, 300))
        if self.backend == "sqlite":
            assert self._conn is not None
            sql = "SELECT * FROM kybguard_audit_log WHERE workspace_id = ?"
            params: list[Any] = [workspace_id]
            if dossier_id:
                sql += " AND dossier_id = ?"
                params.append(dossier_id)
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(capped)
            with self._sqlite_lock:
                rows = self._conn.execute(sql, params).fetchall()
            return [
                AuditEventRecord(
                    id=r["id"],
                    workspace_id=r["workspace_id"],
                    dossier_id=r["dossier_id"],
                    event_type=r["event_type"],
                    actor=r["actor"],
                    details=json.loads(r["details"]),
                    created_at=r["created_at"],
                )
                for r in rows
            ]

        params_sb = {
            "workspace_id": f"eq.{workspace_id}",
            "order": "created_at.desc",
            "limit": str(capped),
        }
        if dossier_id:
            params_sb["dossier_id"] = f"eq.{dossier_id}"
        resp = self._client().get(
            self._sb_url("kybguard_audit_log"),
            headers=self._sb_headers(),
            params=params_sb,
            timeout=8.0,
        )
        resp.raise_for_status()
        return [AuditEventRecord.model_validate(r) for r in resp.json()]

    def count_audit_events(self, workspace_id: str) -> int:
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS cnt FROM kybguard_audit_log WHERE workspace_id = ?",
                    (workspace_id,),
                ).fetchone()
            return int(row["cnt"]) if row else 0

        try:
            resp = self._client().get(
                self._sb_url("kybguard_audit_log"),
                headers=self._sb_headers(prefer="count=exact"),
                params={"select": "id", "workspace_id": f"eq.{workspace_id}", "limit": "1"},
                timeout=6.0,
            )
            resp.raise_for_status()
            content_range = resp.headers.get("content-range", "")
            if "/" in content_range:
                total_str = content_range.split("/")[-1]
                if total_str.isdigit():
                    return int(total_str)
        except httpx.HTTPError as exc:
            logger.warning("Supabase audit count fallback: %s", exc)
        return len(self.list_audit_events(workspace_id, limit=300))

    def record_webhook_dispatch(
        self,
        workspace_id: str,
        dossier_id: str,
        target_url: str,
        event_type: str,
        payload: dict[str, object],
        signature: str,
        status: str,
        http_status: int | None,
        error_message: str | None,
    ) -> WebhookDispatchRecord:
        record_id = str(uuid.uuid4())
        now = utc_now_iso()
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                self._conn.execute(
                    """
                    INSERT INTO kybguard_webhook_outbox (
                        id, workspace_id, dossier_id, target_url, event_type,
                        payload, signature, status, http_status, error_message, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        workspace_id,
                        dossier_id,
                        target_url,
                        event_type,
                        json.dumps(payload),
                        signature,
                        status,
                        http_status,
                        error_message,
                        now,
                    ),
                )
                self._conn.commit()
            return WebhookDispatchRecord(
                id=record_id,
                workspace_id=workspace_id,
                dossier_id=dossier_id,
                target_url=target_url,
                event_type=event_type,
                signature=signature,
                status=status,  # type: ignore[arg-type]
                http_status=http_status,
                error_message=error_message,
                created_at=now,
            )

        resp = self._client().post(
            self._sb_url("kybguard_webhook_outbox"),
            headers=self._sb_headers(prefer="return=representation"),
            json=[
                {
                    "id": record_id,
                    "workspace_id": workspace_id,
                    "dossier_id": dossier_id,
                    "target_url": target_url,
                    "event_type": event_type,
                    "payload": payload,
                    "signature": signature,
                    "status": status,
                    "http_status": http_status,
                    "error_message": error_message,
                }
            ],
            timeout=8.0,
        )
        resp.raise_for_status()
        data = resp.json()[0]
        data.pop("payload", None)
        return WebhookDispatchRecord.model_validate(data)

    def list_webhook_dispatches(self, workspace_id: str, dossier_id: str) -> list[WebhookDispatchRecord]:
        if self.backend == "sqlite":
            assert self._conn is not None
            with self._sqlite_lock:
                rows = self._conn.execute(
                    """
                    SELECT id, workspace_id, dossier_id, target_url, event_type, signature,
                           status, http_status, error_message, created_at
                    FROM kybguard_webhook_outbox
                    WHERE workspace_id = ? AND dossier_id = ?
                    ORDER BY created_at DESC LIMIT 30
                    """,
                    (workspace_id, dossier_id),
                ).fetchall()
            return [
                WebhookDispatchRecord(
                    id=r["id"],
                    workspace_id=r["workspace_id"],
                    dossier_id=r["dossier_id"],
                    target_url=r["target_url"],
                    event_type=r["event_type"],
                    signature=r["signature"],
                    status=r["status"],
                    http_status=r["http_status"],
                    error_message=r["error_message"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

        resp = self._client().get(
            self._sb_url("kybguard_webhook_outbox"),
            headers=self._sb_headers(),
            params={
                "select": "id,workspace_id,dossier_id,target_url,event_type,signature,status,http_status,error_message,created_at",
                "workspace_id": f"eq.{workspace_id}",
                "dossier_id": f"eq.{dossier_id}",
                "order": "created_at.desc",
                "limit": "30",
            },
            timeout=8.0,
        )
        resp.raise_for_status()
        return [WebhookDispatchRecord.model_validate(r) for r in resp.json()]
