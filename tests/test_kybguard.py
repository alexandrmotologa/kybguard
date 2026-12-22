"""Comprehensive automated test suite for the kybguard KYB/AML engine."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from kybguard.ai_client import generate_compliance_memo
from kybguard.config import Settings
from kybguard.discrepancies import detect_discrepancies, parse_registry_extract, validate_iban
from kybguard.models import DeclaredPayload, OwnershipEdgeInput, RegistryPayload
from kybguard.normalizer import normalize_entity_name
from kybguard.screener import compute_risk_assessment, screen_name_against_entries
from kybguard.seed import SEED_WATCHLIST_RECORDS
from kybguard.server import create_app
from kybguard.ubo_graph import OwnershipGraphError, resolve_ubo_graph
from kybguard.webhook import UnsafeWebhookURLError, compute_hmac_signature, validate_webhook_url


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "supabase_url": "",
        "supabase_service_role_key": "",
        "sqlite_path": str(tmp_path / "test_kybguard.db"),
        "webhook_secret": "test-hmac-secret-key",
        "allow_http_webhook": False,
        "gemini_api_key": "",
        "gemini_model": "gemini-2.5-flash",
        "openai_api_key": "",
        "openai_model": "gpt-4o-mini",
        "rate_limit_per_min": 100,
        "default_workspace": "test-desk",
        "cors_origins": ("http://localhost:3000",),
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


# ------------------------------------------------------------------ UBO Graph Solver


def test_ubo_diamond_exact_decimal_threshold() -> None:
    edges = [
        OwnershipEdgeInput(
            owner_name="HoldCo Nord GmbH",
            owner_type="legal_entity",
            target_name="Target GmbH",
            ownership_pct="40",
        ),
        OwnershipEdgeInput(
            owner_name="HoldCo Sud AG",
            owner_type="legal_entity",
            target_name="Target GmbH",
            ownership_pct="30",
        ),
        OwnershipEdgeInput(
            owner_name="Anna Becker",
            owner_type="natural_person",
            target_name="HoldCo Nord GmbH",
            ownership_pct="40",
        ),
        OwnershipEdgeInput(
            owner_name="Anna Becker",
            owner_type="natural_person",
            target_name="HoldCo Sud AG",
            ownership_pct="30",
        ),
    ]
    summary = resolve_ubo_graph("Target GmbH", edges)
    assert summary.fallback_triggered is False
    assert len(summary.ubos) == 1
    anna = summary.ubos[0]
    assert anna.entity_name == "Anna Becker"
    assert anna.effective_stake_pct == "25.00"
    assert anna.effective_stake_bps == 2500
    assert anna.control_basis == "equity_threshold"
    assert len(anna.paths) == 2


def test_ubo_cycle_and_self_loop_rejected() -> None:
    with pytest.raises(OwnershipGraphError) as exc_info:
        resolve_ubo_graph(
            "Target Ltd",
            [
                OwnershipEdgeInput(
                    owner_name="Alpha HoldCo",
                    owner_type="legal_entity",
                    target_name="Beta HoldCo",
                    ownership_pct="50",
                ),
                OwnershipEdgeInput(
                    owner_name="Beta HoldCo",
                    owner_type="legal_entity",
                    target_name="Alpha HoldCo",
                    ownership_pct="50",
                ),
                OwnershipEdgeInput(
                    owner_name="Alpha HoldCo",
                    owner_type="legal_entity",
                    target_name="Target Ltd",
                    ownership_pct="100",
                ),
            ],
        )
    assert "cycle" in str(exc_info.value).lower()
    assert len(exc_info.value.cycle_path) >= 3

    with pytest.raises(OwnershipGraphError):
        resolve_ubo_graph(
            "Target Ltd",
            [
                OwnershipEdgeInput(
                    owner_name="Target Ltd",
                    owner_type="legal_entity",
                    target_name="Target Ltd",
                    ownership_pct="50",
                )
            ],
        )


def test_ubo_over_allocation_flagged() -> None:
    summary = resolve_ubo_graph(
        "Target BV",
        [
            OwnershipEdgeInput(
                owner_name="Owner One",
                owner_type="natural_person",
                target_name="Target BV",
                ownership_pct="60",
            ),
            OwnershipEdgeInput(
                owner_name="Owner Two",
                owner_type="natural_person",
                target_name="Target BV",
                ownership_pct="55",
            ),
        ],
    )
    assert len(summary.over_allocated_nodes) == 1
    assert summary.over_allocated_nodes[0].allocated_pct == "115.00"


def test_ubo_dispersed_ownership_fallback() -> None:
    summary = resolve_ubo_graph(
        "Dispersed AG",
        [
            OwnershipEdgeInput(
                owner_name="Minor A",
                owner_type="natural_person",
                target_name="Dispersed AG",
                ownership_pct="20",
            ),
            OwnershipEdgeInput(
                owner_name="Minor B",
                owner_type="natural_person",
                target_name="Dispersed AG",
                ownership_pct="22",
            ),
        ],
        directors=["Claire Moreau"],
    )
    assert summary.fallback_triggered is True
    assert len(summary.ubos) == 1
    assert summary.ubos[0].entity_name == "Claire Moreau"
    assert summary.ubos[0].control_basis == "senior_management_fallback"


# ------------------------------------------------------------------ Normalizer & Screener


@pytest.mark.parametrize(
    ("raw_query", "expected_core"),
    [
        ("Ștefan Popescu", "stefan popescu"),
        ("Hans Müller", "hans mueller"),
        ("Łukasz Kowalski", "lukasz kowalski"),
        ("Carpatia Logistics S.R.L.", "carpatia logistics"),
        ("Nordstern Meridian Holdings AG", "nordstern meridian"),
    ],
)
def test_european_name_normalization(raw_query: str, expected_core: str) -> None:
    norm = normalize_entity_name(raw_query)
    assert norm.normalized_core == expected_core


def test_hybrid_sanctions_screening_diacritics() -> None:
    res_ro = screen_name_against_entries("Ștefan Popescu", "ubo", SEED_WATCHLIST_RECORDS)
    assert res_ro.classification == "high_confidence_hit"
    assert res_ro.top_match is not None
    assert res_ro.top_match.entity_name == "Stefan Popescu"

    res_de = screen_name_against_entries("Hans Müller", "ubo", SEED_WATCHLIST_RECORDS)
    assert res_de.classification == "high_confidence_hit"
    assert res_de.top_match is not None
    assert res_de.top_match.entity_name == "Hans Mueller"

    res_clean = screen_name_against_entries("Olivia Bergstrom", "ubo", SEED_WATCHLIST_RECORDS)
    assert res_clean.classification == "cleared"
    assert res_clean.highest_score < 0.72


# ------------------------------------------------------------------ IBAN, Registry & Discrepancies


def test_iban_mod97_validation() -> None:
    ok, norm, country = validate_iban("DE89 3704 0044 0532 0130 00")
    assert ok is True
    assert norm == "DE89370400440532013000"
    assert country == "DE"

    bad, _, bad_country = validate_iban("DE00370400440532013000")
    assert bad is False
    assert bad_country == "DE"


def test_parse_registry_formats() -> None:
    json_res, fmt_j, _ = parse_registry_extract(
        json.dumps(
            {
                "company_name": "Klara Pay GmbH",
                "registration_id": "HRB 102030",
                "jurisdiction": "de",
                "address": "Mainzer Landstrasse 10, Frankfurt",
                "directors": ["Klara Neumann", "Jan Schmidt"],
            }
        ),
        "extract.json",
    )
    assert fmt_j == "json"
    assert json_res.jurisdiction == "DE"
    assert len(json_res.directors) == 2

    csv_res, fmt_c, _ = parse_registry_extract(
        "company_name,registration_id,jurisdiction,address,directors\n"
        "Vistula Tech Sp. z o.o.,KRS 0000812345,PL,Marszalkowska 10,Jan Kowal;Eva Nowak\n",
        "extract.csv",
    )
    assert fmt_c == "csv"
    assert csv_res.jurisdiction == "PL"
    assert csv_res.directors == ["Jan Kowal", "Eva Nowak"]

    md_res, fmt_m, _ = parse_registry_extract(
        "# Registry Extract\n"
        "- Company Name: Alba Pay SRL\n"
        "- Registration ID: J40/999/2024\n"
        "- Jurisdiction: RO\n"
        "## Directors\n"
        "- Mihai Ionescu\n",
        "extract.md",
    )
    assert fmt_m == "markdown"
    assert md_res.company_name == "Alba Pay SRL"
    assert md_res.directors == ["Mihai Ionescu"]


def test_discrepancies_and_risk_tiers() -> None:
    declared = DeclaredPayload(
        company_name="Baltic Cloud BV",
        registration_id="NL-1111",
        jurisdiction="NL",
        address="Herengracht 10 Amsterdam",
        iban="GB29NWBK60161331926819",
        directors=["Pieter de Vries"],
    )
    registry = RegistryPayload(
        company_name="Baltic Cloud BV",
        registration_id="NL-2222",
        jurisdiction="NL",
        address="Keizersgracht 99 Utrecht",
        directors=["Pieter de Vries", "Marek Nowak"],
    )
    ubo = resolve_ubo_graph("Baltic Cloud BV", [])
    findings, _, iban_country = detect_discrepancies(declared, registry, ubo)
    codes = {f.code for f in findings}
    assert iban_country == "GB"
    assert "registration_id_mismatch" in codes
    assert "director_omitted_in_declaration" in codes
    assert "iban_country_mismatch" in codes

    score, tier, status = compute_risk_assessment([], findings, ubo)
    assert score >= 55
    assert tier == "HIGH"
    assert status == "escalated_hold"


# ------------------------------------------------------------------ Memo Fallback & Anti-SSRF


def test_compliance_memo_deterministic_fallback(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    ubo = resolve_ubo_graph(
        "Clean GmbH",
        [
            OwnershipEdgeInput(
                owner_name="Max Weber",
                owner_type="natural_person",
                target_name="Clean GmbH",
                ownership_pct="100",
            )
        ],
    )
    memo = generate_compliance_memo(settings, "Clean GmbH", "DE", 0, "LOW", ubo, [], [])
    assert memo.source == "deterministic"
    assert "Clean GmbH" in memo.headline


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/webhook",
        "https://localhost/webhook",
        "https://127.0.0.1/webhook",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.15/internal",
        "https://user:pass@example.com/webhook",
    ],
)
def test_webhook_ssrf_guard_blocks_unsafe_targets(bad_url: str) -> None:
    with pytest.raises(UnsafeWebhookURLError):
        validate_webhook_url(bad_url)


def test_hmac_signature_format() -> None:
    body = b'{"dossier_id":"KYB-1234"}'
    sig = compute_hmac_signature("secret", "1700000000", body)
    expected = "sha256=" + hmac.new(b"secret", b"1700000000." + body, hashlib.sha256).hexdigest()
    assert sig == expected


# ------------------------------------------------------------------ Full API Integration


def test_api_end_to_end_lifecycle(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"accepted": True})

    settings = _make_settings(tmp_path, allow_http_webhook=True)
    app = create_app(settings, auto_seed=True, webhook_transport=httpx.MockTransport(mock_handler))
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["storage_backend"] == "sqlite"

    overview = client.get("/api/overview", params={"workspace_id": "test-desk"})
    assert overview.status_code == 200
    assert overview.json()["total_dossiers"] == 4

    # Cycle payload returns 422
    cycle_resp = client.post(
        "/api/dossiers",
        json={
            "workspace_id": "test-desk",
            "declared": {
                "company_name": "Loop Holdings AG",
                "registration_id": "CHE-1",
                "jurisdiction": "CH",
                "directors": ["Alice"],
            },
            "registry": {
                "company_name": "Loop Holdings AG",
                "registration_id": "CHE-1",
                "jurisdiction": "CH",
                "directors": ["Alice"],
            },
            "ownership_edges": [
                {"owner_name": "A", "owner_type": "legal_entity", "target_name": "B", "ownership_pct": "50"},
                {"owner_name": "B", "owner_type": "legal_entity", "target_name": "A", "ownership_pct": "50"},
            ],
        },
    )
    assert cycle_resp.status_code == 422

    # Create valid dossier with diacritic PEP match
    create_resp = client.post(
        "/api/dossiers",
        json={
            "workspace_id": "test-desk",
            "declared": {
                "company_name": "Mures Payments SRL",
                "registration_id": "J12/555/2025",
                "jurisdiction": "RO",
                "address": "Strada Eroilor 12, Cluj-Napoca",
                "iban": "RO49AAAA1B31007593840000",
                "directors": ["Ștefan Popescu"],
            },
            "registry": {
                "company_name": "Mures Payments SRL",
                "registration_id": "J12/555/2025",
                "jurisdiction": "RO",
                "address": "Strada Eroilor 12, Cluj-Napoca",
                "directors": ["Ștefan Popescu"],
            },
            "ownership_edges": [
                {
                    "owner_name": "Ștefan Popescu",
                    "owner_type": "natural_person",
                    "target_name": "Mures Payments SRL",
                    "ownership_pct": "75",
                }
            ],
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    dossier_id = created["dossier_id"]
    assert created["risk_tier"] == "HIGH"
    assert created["status"] == "escalated_hold"

    # Reject short decision note (<10 chars)
    bad_dec = client.post(
        f"/api/dossiers/{dossier_id}/decision",
        json={
            "workspace_id": "test-desk",
            "decision": "rejected",
            "reviewer_name": "Elena",
            "decision_note": "no",
        },
    )
    assert bad_dec.status_code == 422

    # Valid human sign-off decision
    dec = client.post(
        f"/api/dossiers/{dossier_id}/decision",
        json={
            "workspace_id": "test-desk",
            "decision": "rejected",
            "reviewer_name": "Elena Dumitru",
            "decision_note": "Confirmed PEP match after passport review and board extract verification.",
        },
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "rejected"

    # Signed webhook dispatch
    wh = client.post(
        f"/api/dossiers/{dossier_id}/webhook",
        json={
            "workspace_id": "test-desk",
            "target_url": "http://127.0.0.1:9999/n8n-hook",
            "event_type": "kyb.dossier.rejected",
        },
    )
    assert wh.status_code == 200
    assert wh.json()["status"] == "delivered"
    assert wh.json()["signature"].startswith("sha256=")
    assert len(captured) == 1
    assert captured[0].headers["X-KYBGuard-Signature"] == wh.json()["signature"]

    # Custom watchlist CRUD + ad-hoc screen
    wl_add = client.post(
        "/api/watchlist",
        json={
            "workspace_id": "test-desk",
            "entity_name": "Orion Freight Systems GmbH",
            "entity_type": "entity",
            "country": "AT",
            "program": "Internal Watch",
        },
    )
    assert wl_add.status_code == 201
    entry_id = wl_add.json()["id"]

    screen_res = client.post(
        "/api/watchlist/screen",
        json={"workspace_id": "test-desk", "query": "Orion Freight Systems", "limit": 5},
    )
    assert screen_res.status_code == 200
    assert screen_res.json()["top_match"]["watchlist_id"] == entry_id

    wl_del = client.delete(f"/api/watchlist/{entry_id}", params={"workspace_id": "test-desk"})
    assert wl_del.status_code == 200

    # CSV exports
    d_csv = client.get("/api/dossiers/export/csv", params={"workspace_id": "test-desk"})
    assert d_csv.status_code == 200
    assert "dossier_id,company_name" in d_csv.text

    a_csv = client.get("/api/audit/export/csv", params={"workspace_id": "test-desk"})
    assert a_csv.status_code == 200
    assert "event_type" in a_csv.text


# ------------------------------------------------------------------ Regression Tests (Audit Fixes)


def test_ubo_case_insensitive_intermediate_and_duplicate_edge_guard() -> None:
    # Different casing on intermediate holding still aggregates into exact 25.00% diamond
    summary = resolve_ubo_graph(
        "Target GmbH",
        [
            OwnershipEdgeInput(
                owner_name="HoldCo Nord GmbH",
                owner_type="legal_entity",
                target_name="Target GmbH",
                ownership_pct="40",
            ),
            OwnershipEdgeInput(
                owner_name="HoldCo Sud AG",
                owner_type="legal_entity",
                target_name="Target GmbH",
                ownership_pct="30",
            ),
            OwnershipEdgeInput(
                owner_name="Anna Becker",
                owner_type="natural_person",
                target_name="holdco nord gmbh",
                ownership_pct="40",
            ),
            OwnershipEdgeInput(
                owner_name="anna becker",
                owner_type="natural_person",
                target_name="HOLDCO SUD AG",
                ownership_pct="30",
            ),
        ],
    )
    assert len(summary.ubos) == 1
    assert summary.ubos[0].effective_stake_pct == "25.00"
    assert len(summary.ubos[0].paths) == 2

    # Duplicate (owner, target) edge rejected
    with pytest.raises(OwnershipGraphError, match="Duplicate"):
        resolve_ubo_graph(
            "Target GmbH",
            [
                OwnershipEdgeInput(
                    owner_name="Owner X",
                    owner_type="natural_person",
                    target_name="Target GmbH",
                    ownership_pct="30",
                ),
                OwnershipEdgeInput(
                    owner_name="owner x",
                    owner_type="natural_person",
                    target_name="target gmbh",
                    ownership_pct="20",
                ),
            ],
        )


def test_ubo_exact_decimal_no_intermediate_rounding_drift() -> None:
    # Three 1/3 paths summing to 100.00% (33.3333 * 3 -> ~99.9999, rounds to 100.00)
    summary = resolve_ubo_graph(
        "Precision AG",
        [
            OwnershipEdgeInput(
                owner_name="H1", owner_type="legal_entity", target_name="Precision AG", ownership_pct="50"
            ),
            OwnershipEdgeInput(
                owner_name="H2", owner_type="legal_entity", target_name="Precision AG", ownership_pct="50"
            ),
            OwnershipEdgeInput(
                owner_name="Elena", owner_type="natural_person", target_name="H1", ownership_pct="25.0001"
            ),
            OwnershipEdgeInput(
                owner_name="Elena", owner_type="natural_person", target_name="H2", ownership_pct="24.9999"
            ),
        ],
    )
    assert len(summary.ubos) == 1
    assert summary.ubos[0].effective_stake_pct == "25.00"
    assert summary.ubos[0].effective_stake_bps == 2500


def test_director_name_order_insensitivity_and_iban_length() -> None:
    declared = DeclaredPayload(
        company_name="Carpatia SRL",
        registration_id="J40/1/2025",
        jurisdiction="RO",
        iban="DE8937040044053201",  # Only 18 chars; German IBANs must be 22 chars
        directors=["Popescu Ștefan"],
    )
    registry = RegistryPayload(
        company_name="Carpatia SRL",
        registration_id="J40/1/2025",
        jurisdiction="RO",
        directors=["Ștefan Popescu"],
    )
    ubo = resolve_ubo_graph("Carpatia SRL", [])
    findings, _, _ = detect_discrepancies(declared, registry, ubo)
    codes = {f.code for f in findings}
    assert "director_missing_in_registry" not in codes
    assert "director_omitted_in_declaration" not in codes
    assert "invalid_iban_checksum" in codes


def test_parse_missing_jurisdiction_warns_instead_of_defaulting_de() -> None:
    parsed, fmt, warnings = parse_registry_extract(
        json.dumps({"company_name": "Mystery Entity SRL", "registration_id": "RO12345"}),
        "extract.json",
    )
    assert fmt == "json"
    assert parsed.jurisdiction == "XX"
    assert any("jurisdiction" in w.lower() for w in warnings)

    csv_parsed, csv_fmt, csv_warnings = parse_registry_extract(
        "company_name,registration_id\nCsv Entity BV,NL999\n",
        "extract.csv",
    )
    assert csv_fmt == "csv"
    assert csv_parsed.jurisdiction == "XX"
    assert any("jurisdiction" in w.lower() for w in csv_warnings)


def test_webhook_blocks_when_secret_missing(tmp_path: Path) -> None:
    from kybguard.webhook import dispatch_signed_webhook

    settings = _make_settings(tmp_path, webhook_secret="", allow_http_webhook=True)
    res = dispatch_signed_webhook(
        settings,
        "http://127.0.0.1:9999/hook",
        "kyb.dossier.escalated",
        {"dossier_id": "KYB-TEST"},
    )
    assert res.status == "blocked"
    assert res.signature == ""
    assert "KYBGUARD_WEBHOOK_SECRET" in (res.error_message or "")


def test_ubo_preview_accepts_directors_fallback(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings, auto_seed=False)
    client = TestClient(app)

    resp = client.post(
        "/api/ubo/preview",
        json={
            "applicant_name": "Dispersed SaaS AG",
            "edges": [
                {
                    "owner_name": "Minor A",
                    "owner_type": "natural_person",
                    "target_name": "Dispersed SaaS AG",
                    "ownership_pct": "20",
                }
            ],
            "directors": ["Claire Moreau"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["fallback_triggered"] is True
    assert data["ubos"][0]["entity_name"] == "Claire Moreau"
    assert data["ubos"][0]["control_basis"] == "senior_management_fallback"


# ------------------------------------------------------------------ Regression Tests (Audit Pass 2)


@pytest.mark.parametrize(
    ("raw_query", "expected_core"),
    [
        ("AB Trading", "ab trading"),
        ("SE Energy", "se energy"),
        ("The Company Store", "the company store"),
        ("Apex Holding S.R.L.", "apex"),
        ("S.R.L.", "s r l"),
    ],
)
def test_legal_suffix_stripping_trailing_only(raw_query: str, expected_core: str) -> None:
    norm = normalize_entity_name(raw_query)
    assert norm.normalized_core == expected_core


def test_deterministic_memo_notes_extra_discrepancies_and_gemini_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kybguard.ai_client import _build_prompt, build_deterministic_memo
    from kybguard.models import DiscrepancyFinding

    ubo = resolve_ubo_graph("Drift GmbH", [])
    discs = [
        DiscrepancyFinding(
            code="address_drift",
            severity="MEDIUM",
            title=f"Drift {idx}",
            field="address",
            declared_value="A",
            registry_value="B",
            detail=f"Detail {idx}",
        )
        for idx in range(7)
    ]
    memo = build_deterministic_memo("Drift GmbH", "DE", 60, "HIGH", ubo, [], discs)
    assert any("+2 more" in factor for factor in memo.key_risk_factors)

    prompt = _build_prompt("Drift GmbH", "DE", 60, "HIGH", ubo, [], discs)
    assert "untrusted data" in prompt.lower()
    assert "<dossier_facts>" in prompt

    captured: list[httpx.Request] = []

    class FakeClient:
        def __init__(self, timeout: float = 8.0) -> None:
            self.timeout = timeout

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, **kwargs: object) -> httpx.Response:
            headers = kwargs.get("headers") or {}
            req = httpx.Request("POST", url, headers=headers)  # type: ignore[arg-type]
            captured.append(req)
            body = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "headline": "Gemini headline",
                                            "summary": "Gemini summary text.",
                                            "key_risk_factors": ["Risk 1"],
                                            "recommended_checks": ["Check 1"],
                                            "confidence_note": "Gemini note",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
            return httpx.Response(200, json=body, request=req)

    monkeypatch.setattr("kybguard.ai_client.httpx.Client", FakeClient)
    settings = _make_settings(tmp_path, gemini_api_key="gm-test-secret-header-key")
    llm_memo = generate_compliance_memo(settings, "Drift GmbH", "DE", 10, "LOW", ubo, [], [])
    assert llm_memo.source == "gemini"
    assert len(captured) == 1
    assert "key=" not in str(captured[0].url)
    assert captured[0].headers.get("x-goog-api-key") == "gm-test-secret-header-key"


def test_rescreen_reopens_approved_dossier_and_audit_header(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings, auto_seed=False)
    client = TestClient(app)

    create_resp = client.post(
        "/api/dossiers",
        json={
            "workspace_id": "test-desk",
            "declared": {
                "company_name": "Helios Freight BV",
                "registration_id": "KVK-99887766",
                "jurisdiction": "NL",
                "address": "Damrak 10, Amsterdam",
                "iban": "NL91ABNA0417164300",
                "directors": ["Bram Vermeer"],
            },
            "registry": {
                "company_name": "Helios Freight BV",
                "registration_id": "KVK-99887766",
                "jurisdiction": "NL",
                "address": "Damrak 10, Amsterdam",
                "directors": ["Bram Vermeer"],
            },
            "ownership_edges": [
                {
                    "owner_name": "Bram Vermeer",
                    "owner_type": "natural_person",
                    "target_name": "Helios Freight BV",
                    "ownership_pct": "100",
                }
            ],
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    dossier_id = created["dossier_id"]
    assert created["status"] == "cleared"

    approved = client.post(
        f"/api/dossiers/{dossier_id}/decision",
        json={
            "workspace_id": "test-desk",
            "decision": "approved",
            "reviewer_name": "Elena Dumitru",
            "decision_note": "Clean initial onboarding check with verified Dutch extract.",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    wl_resp = client.post(
        "/api/watchlist",
        json={
            "workspace_id": "test-desk",
            "entity_name": "Bram Vermeer",
            "entity_type": "pep",
            "country": "NL",
            "program": "Internal Escalation Watch",
        },
    )
    assert wl_resp.status_code == 201

    rescreen_resp = client.post(
        f"/api/dossiers/{dossier_id}/rescreen",
        params={"workspace_id": "test-desk"},
    )
    assert rescreen_resp.status_code == 200
    rescreened = rescreen_resp.json()
    assert rescreened["risk_tier"] == "HIGH"
    assert rescreened["status"] == "escalated_hold"
    assert rescreened["risk_score"] >= 65

    audit_resp = client.get("/api/audit", params={"workspace_id": "test-desk", "limit": 2})
    assert audit_resp.status_code == 200
    assert int(audit_resp.headers["X-Total-Count"]) >= 4
    events = audit_resp.json()
    assert events[0]["event_type"] == "dossier.rescreened"
    assert events[0]["details"]["reopened_from_approved"] is True


def test_sqlite_hybrid_watchlist_retains_lexical_match_beyond_limit(tmp_path: Path) -> None:
    from kybguard.storage import KybStorage

    settings = _make_settings(tmp_path)
    storage = KybStorage(settings)
    for idx in range(55):
        storage.add_watchlist_entry(
            workspace_id="test-desk",
            entity_name=f"Filler Alpha {idx} GmbH",
            entity_type="entity",
            country="DE",
            program="Synthetic Load",
            list_source="CUSTOM_INTERNAL",
        )
    target = storage.add_watchlist_entry(
        workspace_id="test-desk",
        entity_name="Zedora Maritime Holdings Ltd",
        entity_type="entity",
        country="CY",
        program="Exact Lexical Check",
        list_source="CUSTOM_INTERNAL",
    )
    candidates = storage.query_watchlist_candidates("test-desk", "Zedora Maritime", limit=5)
    assert any(c["id"] == target.id for c in candidates)
    assert all("embedding" not in c for c in candidates)
    storage.close()


def test_supabase_storage_reuses_http_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from kybguard.storage import KybStorage

    monkeypatch.setattr(KybStorage, "_ensure_supabase_seed_watchlist", lambda self: None)
    settings = _make_settings(
        tmp_path,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="fake-test-key",
    )
    storage = KybStorage(settings)
    c1 = storage._client()
    c2 = storage._client()
    assert c1 is c2
    storage.close()
