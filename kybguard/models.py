"""Pydantic v2 schemas for kybguard requests, responses, and domain records."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from kybguard.config import MAX_DIRECTORS, MAX_GRAPH_EDGES, MAX_UPLOAD_CHARS, WORKSPACE_ID_PATTERN

EntityType = Literal["applicant", "legal_entity", "natural_person", "senior_manager"]
WatchlistEntityType = Literal["individual", "entity", "pep"]
DossierStatus = Literal["cleared", "hitl_review", "escalated_hold", "approved", "rejected"]
RiskTier = Literal["LOW", "MEDIUM", "HIGH"]
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
MatchClassification = Literal["high_confidence_hit", "fuzzy_review", "cleared"]
DecisionAction = Literal["approved", "hitl_review", "escalated_hold", "rejected"]


class OwnershipEdgeInput(BaseModel):
    owner_name: str = Field(..., min_length=2, max_length=160)
    owner_type: Literal["legal_entity", "natural_person", "senior_manager"] = "natural_person"
    target_name: str = Field(..., min_length=2, max_length=160)
    ownership_pct: str = Field(..., description="Percentage in (0, 100], exact decimal string or number")

    @field_validator("ownership_pct", mode="before")
    @classmethod
    def coerce_pct_to_str(cls, value: object) -> str:
        if isinstance(value, bool):
            raise ValueError("ownership_pct cannot be a boolean")
        return str(value).strip()


class DeclaredPayload(BaseModel):
    company_name: str = Field(..., min_length=2, max_length=200)
    registration_id: str = Field(..., min_length=2, max_length=80)
    jurisdiction: str = Field(..., min_length=2, max_length=2)
    address: str = Field(default="", max_length=320)
    iban: str = Field(default="", max_length=64)
    cross_border_iban_rationale: str = Field(default="", max_length=500)
    directors: list[str] = Field(default_factory=list, max_length=MAX_DIRECTORS)

    @field_validator("jurisdiction")
    @classmethod
    def uppercase_iso2(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 2 or not cleaned.isalpha():
            raise ValueError("jurisdiction must be a 2-letter ISO country code")
        return cleaned

    @field_validator("directors")
    @classmethod
    def clean_directors(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item and item.strip()][:MAX_DIRECTORS]


class RegistryPayload(BaseModel):
    company_name: str = Field(..., min_length=2, max_length=200)
    registration_id: str = Field(..., min_length=2, max_length=80)
    jurisdiction: str = Field(..., min_length=2, max_length=2)
    address: str = Field(default="", max_length=320)
    directors: list[str] = Field(default_factory=list, max_length=MAX_DIRECTORS)
    source_format: str = Field(default="manual", max_length=32)

    @field_validator("jurisdiction")
    @classmethod
    def uppercase_iso2(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 2 or not cleaned.isalpha():
            raise ValueError("jurisdiction must be a 2-letter ISO country code")
        return cleaned

    @field_validator("directors")
    @classmethod
    def clean_directors(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item and item.strip()][:MAX_DIRECTORS]


class DossierCreateRequest(BaseModel):
    workspace_id: str = Field(default="eu-demo-desk", pattern=WORKSPACE_ID_PATTERN)
    declared: DeclaredPayload
    registry: RegistryPayload
    ownership_edges: list[OwnershipEdgeInput] = Field(default_factory=list, max_length=MAX_GRAPH_EDGES)
    notes: str = Field(default="", max_length=1000)


class RegistryParseRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=MAX_UPLOAD_CHARS)
    filename: str = Field(default="extract.txt", max_length=120)


class RegistryParseResponse(BaseModel):
    parsed: RegistryPayload
    detected_format: str
    warnings: list[str] = Field(default_factory=list)


class UboPreviewRequest(BaseModel):
    applicant_name: str = Field(..., min_length=2, max_length=200)
    edges: list[OwnershipEdgeInput] = Field(default_factory=list, max_length=MAX_GRAPH_EDGES)
    directors: list[str] = Field(default_factory=list, max_length=MAX_DIRECTORS)


class OwnershipPathContribution(BaseModel):
    path: list[str]
    edge_percentages: list[str]
    contribution_pct: str
    contribution_bps: int


class UboNodeResult(BaseModel):
    entity_name: str
    entity_type: EntityType
    parent_name: str | None = None
    ownership_pct: str = "0.00"
    effective_stake_pct: str = "0.00"
    effective_stake_bps: int = 0
    is_ubo: bool = False
    control_basis: Literal[
        "equity_threshold",
        "senior_management_fallback",
        "intermediate_holding",
        "applicant",
        "none",
    ] = "none"
    paths: list[OwnershipPathContribution] = Field(default_factory=list)


class NodeAllocationSummary(BaseModel):
    target_name: str
    allocated_pct: str
    unallocated_pct: str
    over_allocated: bool


class UboSummary(BaseModel):
    applicant_name: str
    threshold_pct: str = "25.00"
    fallback_triggered: bool = False
    fallback_reason: str = ""
    total_direct_allocation_pct: str = "0.00"
    over_allocated_nodes: list[NodeAllocationSummary] = Field(default_factory=list)
    allocations: list[NodeAllocationSummary] = Field(default_factory=list)
    ubos: list[UboNodeResult] = Field(default_factory=list)
    nodes: list[UboNodeResult] = Field(default_factory=list)
    edges: list[OwnershipEdgeInput] = Field(default_factory=list)


class ScreeningMatchCandidate(BaseModel):
    watchlist_id: str
    list_source: str
    entity_name: str
    normalized_name: str
    normalized_core: str
    entity_type: WatchlistEntityType
    country: str
    program: str
    is_synthetic: bool
    lexical_score: float
    jaro_winkler: float
    token_jaccard: float
    cosine_similarity: float
    composite_score: float
    classification: MatchClassification


class SubjectScreeningResult(BaseModel):
    subject_name: str
    subject_role: str
    normalized_full: str
    normalized_core: str
    phonetic_tokens: list[str]
    highest_score: float
    classification: MatchClassification
    top_match: ScreeningMatchCandidate | None = None
    candidates: list[ScreeningMatchCandidate] = Field(default_factory=list)


class DiscrepancyFinding(BaseModel):
    code: str
    severity: Severity
    title: str
    field: str
    declared_value: str
    registry_value: str
    detail: str


class ComplianceMemo(BaseModel):
    headline: str = Field(..., min_length=4, max_length=220)
    summary: str = Field(..., min_length=10, max_length=1400)
    key_risk_factors: list[str] = Field(default_factory=list, max_length=8)
    recommended_checks: list[str] = Field(default_factory=list, max_length=8)
    confidence_note: str = Field(..., min_length=4, max_length=300)
    source: Literal["gemini", "openai", "deterministic"] = "deterministic"


class DossierRecord(BaseModel):
    dossier_id: str
    workspace_id: str
    company_name: str
    registration_id: str
    jurisdiction: str
    iban: str
    iban_country: str
    declared_payload: DeclaredPayload
    registry_payload: RegistryPayload
    ubo_summary: UboSummary
    screening_results: list[SubjectScreeningResult]
    discrepancies: list[DiscrepancyFinding]
    compliance_memo: ComplianceMemo
    risk_score: int
    risk_tier: RiskTier
    status: DossierStatus
    reviewer_name: str | None = None
    decision_note: str | None = None
    decided_at: str | None = None
    created_at: str
    updated_at: str


class DecisionRequest(BaseModel):
    workspace_id: str = Field(default="eu-demo-desk", pattern=WORKSPACE_ID_PATTERN)
    decision: DecisionAction
    reviewer_name: str = Field(..., min_length=2, max_length=120)
    decision_note: str = Field(..., min_length=10, max_length=1200)


class WatchlistCreateRequest(BaseModel):
    workspace_id: str = Field(default="eu-demo-desk", pattern=WORKSPACE_ID_PATTERN)
    entity_name: str = Field(..., min_length=2, max_length=200)
    entity_type: WatchlistEntityType = "entity"
    country: str = Field(default="", max_length=2)
    program: str = Field(default="Workspace Custom Watchlist", max_length=160)
    list_source: str = Field(default="CUSTOM_INTERNAL", max_length=48)

    @field_validator("country")
    @classmethod
    def clean_country(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned and (len(cleaned) != 2 or not cleaned.isalpha()):
            raise ValueError("country must be empty or a 2-letter ISO code")
        return cleaned


class WatchlistEntry(BaseModel):
    id: str
    workspace_id: str
    list_source: str
    entity_name: str
    normalized_name: str
    normalized_core: str
    entity_type: WatchlistEntityType
    country: str
    program: str
    is_synthetic: bool
    created_at: str | None = None


class WatchlistSearchRequest(BaseModel):
    workspace_id: str = Field(default="eu-demo-desk", pattern=WORKSPACE_ID_PATTERN)
    query: str = Field(..., min_length=2, max_length=200)
    limit: int = Field(default=10, ge=1, le=25)


class WebhookDispatchRequest(BaseModel):
    workspace_id: str = Field(default="eu-demo-desk", pattern=WORKSPACE_ID_PATTERN)
    target_url: str = Field(..., min_length=8, max_length=500)
    event_type: str = Field(default="kyb.dossier.escalated", max_length=80)


class WebhookDispatchRecord(BaseModel):
    id: str
    workspace_id: str
    dossier_id: str
    target_url: str
    event_type: str
    signature: str
    status: Literal["delivered", "failed", "blocked"]
    http_status: int | None = None
    error_message: str | None = None
    created_at: str


class AuditEventRecord(BaseModel):
    id: str
    workspace_id: str
    dossier_id: str | None = None
    event_type: str
    actor: str
    details: dict[str, object]
    created_at: str
