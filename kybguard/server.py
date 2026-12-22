"""FastAPI server exposing the kybguard KYB/AML verification cockpit API."""

from __future__ import annotations

import csv
import hashlib
import io
import ipaddress
import os
import re
import uuid
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from kybguard import __version__
from kybguard.ai_client import generate_compliance_memo
from kybguard.config import MAX_UPLOAD_BYTES, WORKSPACE_ID_PATTERN, Settings, get_settings
from kybguard.discrepancies import detect_discrepancies, parse_registry_extract
from kybguard.models import (
    AuditEventRecord,
    DecisionRequest,
    DossierCreateRequest,
    DossierRecord,
    RegistryParseRequest,
    RegistryParseResponse,
    SubjectScreeningResult,
    UboPreviewRequest,
    UboSummary,
    WatchlistCreateRequest,
    WatchlistEntry,
    WatchlistSearchRequest,
    WebhookDispatchRecord,
    WebhookDispatchRequest,
)
from kybguard.screener import compute_risk_assessment, screen_name_against_entries
from kybguard.seed import build_seed_dossiers
from kybguard.storage import KybStorage, utc_now_iso
from kybguard.ubo_graph import OwnershipGraphError, resolve_ubo_graph
from kybguard.webhook import dispatch_signed_webhook

_WS_RE = re.compile(WORKSPACE_ID_PATTERN)


def _validate_workspace_id(raw: str | None, fallback: str) -> str:
    ws = (raw or fallback).strip()
    if not _WS_RE.match(ws):
        raise HTTPException(status_code=400, detail="Invalid workspace_id format.")
    return ws


def _csv_safe(value: object) -> str:
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _collect_screening_subjects(
    declared: Any,
    registry: Any,
    ubo_summary: UboSummary,
) -> list[tuple[str, str]]:
    """Deduplicate screening subjects across applicant, directors, and UBO graph nodes."""
    subjects: list[tuple[str, str]] = []
    seen_lower: set[str] = set()

    def add_subject(name: str, role: str) -> None:
        clean = name.strip()
        if not clean:
            return
        key = clean.lower()
        if key in seen_lower:
            return
        seen_lower.add(key)
        subjects.append((clean, role))

    add_subject(declared.company_name, "applicant")
    if registry.company_name.strip().lower() != declared.company_name.strip().lower():
        add_subject(registry.company_name, "registry_legal_name")

    for node in ubo_summary.nodes:
        if node.entity_type == "applicant":
            continue
        role = "ubo" if node.is_ubo else node.entity_type
        add_subject(node.entity_name, role)

    for director in declared.directors:
        add_subject(director, "declared_director")
    for director in registry.directors:
        add_subject(director, "registry_director")

    return subjects


def _run_dossier_pipeline(
    storage: KybStorage,
    settings: Settings,
    req: DossierCreateRequest,
    *,
    fixed_dossier_id: str | None = None,
) -> DossierRecord | None:
    try:
        ubo_summary = resolve_ubo_graph(
            applicant_name=req.declared.company_name,
            edges=req.ownership_edges,
            directors=req.registry.directors or req.declared.directors,
        )
    except OwnershipGraphError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_ownership_graph",
                "message": str(exc),
                "cycle_path": exc.cycle_path,
            },
        ) from exc

    discrepancies, iban_norm, iban_country = detect_discrepancies(
        declared=req.declared,
        registry=req.registry,
        ubo_summary=ubo_summary,
    )

    subjects = _collect_screening_subjects(req.declared, req.registry, ubo_summary)

    screening_results: list[SubjectScreeningResult] = []
    for subj_name, subj_role in subjects:
        candidates = storage.query_watchlist_candidates(req.workspace_id, subj_name, limit=50)
        screening_results.append(screen_name_against_entries(subj_name, subj_role, candidates, limit=5))

    risk_score, risk_tier, initial_status = compute_risk_assessment(
        screening_results=screening_results,
        discrepancies=discrepancies,
        ubo_summary=ubo_summary,
    )

    memo = generate_compliance_memo(
        settings=settings,
        company_name=req.declared.company_name,
        jurisdiction=req.registry.jurisdiction,
        risk_score=risk_score,
        risk_tier=risk_tier,
        ubo_summary=ubo_summary,
        screening_results=screening_results,
        discrepancies=discrepancies,
    )

    now = utc_now_iso()
    dossier_id = fixed_dossier_id or f"KYB-{uuid.uuid4().hex[:8].upper()}"
    record = DossierRecord(
        dossier_id=dossier_id,
        workspace_id=req.workspace_id,
        company_name=req.declared.company_name,
        registration_id=req.declared.registration_id,
        jurisdiction=req.registry.jurisdiction,
        iban=iban_norm,
        iban_country=iban_country,
        declared_payload=req.declared,
        registry_payload=req.registry,
        ubo_summary=ubo_summary,
        screening_results=screening_results,
        discrepancies=discrepancies,
        compliance_memo=memo,
        risk_score=risk_score,
        risk_tier=risk_tier,
        status=initial_status,
        reviewer_name=None,
        decision_note=None,
        decided_at=None,
        created_at=now,
        updated_at=now,
    )
    saved = storage.save_dossier(record, skip_if_exists=fixed_dossier_id is not None)
    if saved is None:
        return None
    storage.record_audit_event(
        workspace_id=req.workspace_id,
        event_type="dossier.created",
        actor="intake-engine",
        dossier_id=saved.dossier_id,
        details={
            "company_name": saved.company_name,
            "risk_score": saved.risk_score,
            "risk_tier": saved.risk_tier,
            "status": saved.status,
            "ubo_count": len(saved.ubo_summary.ubos),
            "discrepancy_count": len(saved.discrepancies),
        },
    )
    return saved


def create_app(
    settings: Settings | None = None,
    *,
    auto_seed: bool = True,
    webhook_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    storage = KybStorage(cfg)

    def ensure_seeded(workspace_id: str) -> int:
        existing = storage.list_dossiers(workspace_id)
        if existing:
            return 0
        storage.ensure_workspace(workspace_id, label="EU Compliance Demo Desk", is_demo=True)
        created = 0
        for idx, req in enumerate(build_seed_dossiers(workspace_id), start=1):
            digest = hashlib.sha256(f"{workspace_id}:{idx}:{req.declared.company_name}".encode()).hexdigest()
            seed_id = f"KYB-SEED-{digest[:6].upper()}"
            if _run_dossier_pipeline(storage, cfg, req, fixed_dossier_id=seed_id) is not None:
                created += 1
        return created

    if auto_seed:
        try:
            ensure_seeded(cfg.default_workspace)
        except Exception:
            # Avoid crashing cold start if remote DB is transiently unavailable.
            pass

    app = FastAPI(
        title="kybguard API",
        version=__version__,
        description="European KYB/AML onboarding, UBO graph resolution, and hybrid sanctions screening API.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Workspace-Id"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > MAX_UPLOAD_BYTES:
            return JSONResponse(status_code=413, content={"detail": "Request payload exceeds 2 MB limit."})
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def _extract_client_ip(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            try:
                return str(ipaddress.ip_address(first))
            except ValueError:
                pass
        return request.client.host if request.client else "unknown"

    def enforce_rate_limit(request: Request, scope: str) -> None:
        client_host = _extract_client_ip(request)
        bucket = f"{scope}:{client_host}"
        allowed, _, retry_after = storage.consume_rate_limit(bucket, cfg.rate_limit_per_min, 60)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Retry shortly.",
                headers={"Retry-After": str(retry_after)},
            )

    is_ephemeral_storage = storage.backend == "sqlite" and os.getenv("VERCEL") == "1"

    @app.get("/api/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "service": "kybguard",
            "version": __version__,
            "storage_backend": storage.backend,
            "is_ephemeral": is_ephemeral_storage,
            "default_workspace": cfg.default_workspace,
            "llm_configured": bool(cfg.gemini_api_key or cfg.openai_api_key),
            "webhook_secret_configured": bool(cfg.webhook_secret),
        }

    @app.get("/api/overview")
    def overview(
        workspace_id: str | None = Query(default=None),
    ) -> dict[str, object]:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        dossiers = storage.list_dossiers(ws)
        watchlist = storage.list_watchlist(ws)
        audit_count = storage.count_audit_events(ws)
        by_status = {
            "cleared": 0,
            "hitl_review": 0,
            "escalated_hold": 0,
            "approved": 0,
            "rejected": 0,
        }
        by_tier = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
        sanctions_alerts = 0
        for d in dossiers:
            by_status[d.status] = by_status.get(d.status, 0) + 1
            by_tier[d.risk_tier] = by_tier.get(d.risk_tier, 0) + 1
            if any(r.classification != "cleared" for r in d.screening_results):
                sanctions_alerts += 1
        return {
            "workspace_id": ws,
            "storage_backend": storage.backend,
            "is_ephemeral": is_ephemeral_storage,
            "total_dossiers": len(dossiers),
            "sanctions_alert_dossiers": sanctions_alerts,
            "watchlist_count": len(watchlist),
            "audit_event_count": audit_count,
            "by_status": by_status,
            "by_tier": by_tier,
        }

    @app.post("/api/seed")
    def seed_workspace(
        request: Request,
        workspace_id: str | None = Query(default=None),
    ) -> dict[str, object]:
        enforce_rate_limit(request, "seed")
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        created = ensure_seeded(ws)
        return {"workspace_id": ws, "created_dossiers": created}

    @app.get("/api/dossiers", response_model=list[DossierRecord])
    def list_dossiers(
        workspace_id: str | None = Query(default=None),
        status: str | None = Query(default=None),
        tier: str | None = Query(default=None),
        q: str | None = Query(default=None),
    ) -> list[DossierRecord]:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        if status and status not in {"cleared", "hitl_review", "escalated_hold", "approved", "rejected"}:
            raise HTTPException(status_code=400, detail="Invalid status filter.")
        if tier and tier not in {"LOW", "MEDIUM", "HIGH"}:
            raise HTTPException(status_code=400, detail="Invalid risk tier filter.")
        return storage.list_dossiers(ws, status=status, risk_tier=tier, query=q)

    @app.post("/api/dossiers", response_model=DossierRecord, status_code=201)
    def create_dossier(request: Request, payload: DossierCreateRequest) -> DossierRecord:
        enforce_rate_limit(request, "create_dossier")
        created = _run_dossier_pipeline(storage, cfg, payload)
        assert created is not None
        return created

    @app.get("/api/dossiers/{dossier_id}", response_model=DossierRecord)
    def get_dossier(
        dossier_id: str,
        workspace_id: str | None = Query(default=None),
    ) -> DossierRecord:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        record = storage.get_dossier(ws, dossier_id)
        if not record:
            raise HTTPException(status_code=404, detail="Dossier not found.")
        return record

    @app.post("/api/dossiers/{dossier_id}/rescreen", response_model=DossierRecord)
    def rescreen_dossier(
        request: Request,
        dossier_id: str,
        workspace_id: str | None = Query(default=None),
    ) -> DossierRecord:
        enforce_rate_limit(request, "rescreen")
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        existing = storage.get_dossier(ws, dossier_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Dossier not found.")

        subjects = _collect_screening_subjects(
            existing.declared_payload, existing.registry_payload, existing.ubo_summary
        )
        screening_results: list[SubjectScreeningResult] = []
        for subj_name, subj_role in subjects:
            candidates = storage.query_watchlist_candidates(ws, subj_name, limit=50)
            screening_results.append(screen_name_against_entries(subj_name, subj_role, candidates, limit=5))

        risk_score, risk_tier, computed_status = compute_risk_assessment(
            screening_results=screening_results,
            discrepancies=existing.discrepancies,
            ubo_summary=existing.ubo_summary,
        )
        memo = generate_compliance_memo(
            settings=cfg,
            company_name=existing.company_name,
            jurisdiction=existing.jurisdiction,
            risk_score=risk_score,
            risk_tier=risk_tier,
            ubo_summary=existing.ubo_summary,
            screening_results=screening_results,
            discrepancies=existing.discrepancies,
        )

        # Re-open approved dossiers automatically when a newly added hit pushes risk to HIGH.
        reopened_from_approved = existing.status == "approved" and risk_tier == "HIGH"
        if existing.reviewer_name is None or reopened_from_approved:
            next_status = computed_status
        else:
            next_status = existing.status

        updated_record = existing.model_copy(
            update={
                "screening_results": screening_results,
                "compliance_memo": memo,
                "risk_score": risk_score,
                "risk_tier": risk_tier,
                "status": next_status,
            }
        )
        saved = storage.update_dossier_rescreen(updated_record)
        if not saved:
            raise HTTPException(status_code=404, detail="Dossier not found.")

        storage.record_audit_event(
            workspace_id=ws,
            event_type="dossier.rescreened",
            actor="compliance-analyst",
            dossier_id=dossier_id,
            details={
                "previous_score": existing.risk_score,
                "new_score": saved.risk_score,
                "previous_tier": existing.risk_tier,
                "new_tier": saved.risk_tier,
                "previous_status": existing.status,
                "new_status": saved.status,
                "reopened_from_approved": reopened_from_approved,
            },
        )
        return saved

    @app.post("/api/dossiers/{dossier_id}/decision", response_model=DossierRecord)
    def record_decision(
        request: Request,
        dossier_id: str,
        payload: DecisionRequest,
    ) -> DossierRecord:
        enforce_rate_limit(request, "decision")
        existing = storage.get_dossier(payload.workspace_id, dossier_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Dossier not found.")

        updated = storage.update_dossier_decision(
            workspace_id=payload.workspace_id,
            dossier_id=dossier_id,
            status=payload.decision,
            reviewer_name=payload.reviewer_name.strip(),
            decision_note=payload.decision_note.strip(),
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Dossier not found.")

        storage.record_audit_event(
            workspace_id=payload.workspace_id,
            event_type=f"dossier.decision.{payload.decision}",
            actor=payload.reviewer_name.strip(),
            dossier_id=dossier_id,
            details={
                "previous_status": existing.status,
                "new_status": payload.decision,
                "decision_note": payload.decision_note.strip(),
                "risk_score": updated.risk_score,
            },
        )
        return updated

    @app.post("/api/dossiers/{dossier_id}/webhook", response_model=WebhookDispatchRecord)
    def trigger_webhook(
        request: Request,
        dossier_id: str,
        payload: WebhookDispatchRequest,
    ) -> WebhookDispatchRecord:
        enforce_rate_limit(request, "webhook")
        dossier = storage.get_dossier(payload.workspace_id, dossier_id)
        if not dossier:
            raise HTTPException(status_code=404, detail="Dossier not found.")

        event_payload: dict[str, object] = {
            "event": payload.event_type,
            "dossier_id": dossier.dossier_id,
            "workspace_id": dossier.workspace_id,
            "company_name": dossier.company_name,
            "registration_id": dossier.registration_id,
            "jurisdiction": dossier.jurisdiction,
            "risk_score": dossier.risk_score,
            "risk_tier": dossier.risk_tier,
            "status": dossier.status,
            "ubo_count": len(dossier.ubo_summary.ubos),
            "discrepancy_count": len(dossier.discrepancies),
            "highest_screening_score": max((r.highest_score for r in dossier.screening_results), default=0.0),
            "sent_at": utc_now_iso(),
        }
        result = dispatch_signed_webhook(
            cfg,
            payload.target_url,
            payload.event_type,
            event_payload,
            transport=webhook_transport,
        )
        record = storage.record_webhook_dispatch(
            workspace_id=payload.workspace_id,
            dossier_id=dossier_id,
            target_url=payload.target_url.strip(),
            event_type=payload.event_type,
            payload=event_payload,
            signature=result.signature,
            status=result.status,
            http_status=result.http_status,
            error_message=result.error_message,
        )
        storage.record_audit_event(
            workspace_id=payload.workspace_id,
            event_type=f"webhook.{result.status}",
            actor="webhook-dispatcher",
            dossier_id=dossier_id,
            details={
                "target_url": payload.target_url.strip(),
                "http_status": result.http_status,
                "error_message": result.error_message,
            },
        )
        return record

    @app.get("/api/dossiers/{dossier_id}/webhooks", response_model=list[WebhookDispatchRecord])
    def list_webhooks(
        dossier_id: str,
        workspace_id: str | None = Query(default=None),
    ) -> list[WebhookDispatchRecord]:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        return storage.list_webhook_dispatches(ws, dossier_id)

    @app.post("/api/registry/parse", response_model=RegistryParseResponse)
    def parse_registry(request: Request, payload: RegistryParseRequest) -> RegistryParseResponse:
        enforce_rate_limit(request, "registry_parse")
        parsed, detected, warnings = parse_registry_extract(payload.content, payload.filename)
        return RegistryParseResponse(parsed=parsed, detected_format=detected, warnings=warnings)

    @app.post("/api/ubo/preview", response_model=UboSummary)
    def preview_ubo(payload: UboPreviewRequest) -> UboSummary:
        try:
            return resolve_ubo_graph(
                applicant_name=payload.applicant_name,
                edges=payload.edges,
                directors=payload.directors,
            )
        except OwnershipGraphError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "invalid_ownership_graph",
                    "message": str(exc),
                    "cycle_path": exc.cycle_path,
                },
            ) from exc

    @app.get("/api/watchlist", response_model=list[WatchlistEntry])
    def get_watchlist(workspace_id: str | None = Query(default=None)) -> list[WatchlistEntry]:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        return storage.list_watchlist(ws)

    @app.post("/api/watchlist", response_model=WatchlistEntry, status_code=201)
    def create_watchlist_entry(request: Request, payload: WatchlistCreateRequest) -> WatchlistEntry:
        enforce_rate_limit(request, "watchlist_create")
        entry = storage.add_watchlist_entry(
            workspace_id=payload.workspace_id,
            entity_name=payload.entity_name,
            entity_type=payload.entity_type,
            country=payload.country,
            program=payload.program,
            list_source=payload.list_source,
        )
        storage.record_audit_event(
            workspace_id=payload.workspace_id,
            event_type="watchlist.entry_added",
            actor="compliance-officer",
            details={
                "entry_id": entry.id,
                "entity_name": entry.entity_name,
                "entity_type": entry.entity_type,
            },
        )
        return entry

    @app.delete("/api/watchlist/{entry_id}")
    def remove_watchlist_entry(
        request: Request,
        entry_id: str,
        workspace_id: str | None = Query(default=None),
    ) -> dict[str, object]:
        enforce_rate_limit(request, "watchlist_delete")
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        deleted = storage.delete_watchlist_entry(ws, entry_id)
        if not deleted:
            raise HTTPException(
                status_code=404,
                detail="Custom watchlist entry not found (synthetic global entries cannot be deleted).",
            )
        storage.record_audit_event(
            workspace_id=ws,
            event_type="watchlist.entry_deleted",
            actor="compliance-officer",
            details={"entry_id": entry_id},
        )
        return {"deleted": True, "id": entry_id}

    @app.post("/api/watchlist/screen", response_model=SubjectScreeningResult)
    def screen_adhoc(request: Request, payload: WatchlistSearchRequest) -> SubjectScreeningResult:
        enforce_rate_limit(request, "watchlist_screen")
        candidates = storage.query_watchlist_candidates(payload.workspace_id, payload.query, limit=50)
        result = screen_name_against_entries(payload.query, "ad_hoc_query", candidates, limit=payload.limit)
        storage.record_audit_event(
            workspace_id=payload.workspace_id,
            event_type="watchlist.ad_hoc_screen",
            actor="compliance-analyst",
            details={
                "query": payload.query,
                "normalized_core": result.normalized_core,
                "highest_score": result.highest_score,
                "classification": result.classification,
            },
        )
        return result

    @app.get("/api/audit", response_model=list[AuditEventRecord])
    def list_audit(
        response: Response,
        workspace_id: str | None = Query(default=None),
        dossier_id: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=300),
    ) -> list[AuditEventRecord]:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        events = storage.list_audit_events(ws, dossier_id=dossier_id, limit=limit)
        if not dossier_id:
            response.headers["X-Total-Count"] = str(storage.count_audit_events(ws))
        return events

    @app.get("/api/dossiers/export/csv")
    def export_dossiers_csv(workspace_id: str | None = Query(default=None)) -> StreamingResponse:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        dossiers = storage.list_dossiers(ws)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "dossier_id",
                "company_name",
                "registration_id",
                "jurisdiction",
                "iban_country",
                "risk_score",
                "risk_tier",
                "status",
                "ubo_count",
                "discrepancy_count",
                "reviewer_name",
                "decided_at",
                "created_at",
            ]
        )
        for d in dossiers:
            writer.writerow(
                [
                    _csv_safe(d.dossier_id),
                    _csv_safe(d.company_name),
                    _csv_safe(d.registration_id),
                    _csv_safe(d.jurisdiction),
                    _csv_safe(d.iban_country),
                    d.risk_score,
                    _csv_safe(d.risk_tier),
                    _csv_safe(d.status),
                    len(d.ubo_summary.ubos),
                    len(d.discrepancies),
                    _csv_safe(d.reviewer_name or ""),
                    _csv_safe(d.decided_at or ""),
                    _csv_safe(d.created_at),
                ]
            )
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="kybguard-dossiers-{ws}.csv"'},
        )

    @app.get("/api/audit/export/csv")
    def export_audit_csv(workspace_id: str | None = Query(default=None)) -> StreamingResponse:
        ws = _validate_workspace_id(workspace_id, cfg.default_workspace)
        events = storage.list_audit_events(ws, limit=300)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "created_at", "event_type", "dossier_id", "actor", "details"])
        for ev in events:
            writer.writerow(
                [
                    _csv_safe(ev.id),
                    _csv_safe(ev.created_at),
                    _csv_safe(ev.event_type),
                    _csv_safe(ev.dossier_id or ""),
                    _csv_safe(ev.actor),
                    _csv_safe(ev.details),
                ]
            )
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="kybguard-audit-{ws}.csv"'},
        )

    return app


app = create_app()
