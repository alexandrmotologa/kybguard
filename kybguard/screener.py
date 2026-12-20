"""Hybrid sanctions and PEP screening engine with risk scoring."""

from __future__ import annotations

from kybguard.config import SANCTIONS_FUZZY_THRESHOLD, SANCTIONS_HIT_THRESHOLD
from kybguard.embeddings import cosine_similarity, embed_entity_text
from kybguard.models import (
    DiscrepancyFinding,
    DossierStatus,
    MatchClassification,
    RiskTier,
    ScreeningMatchCandidate,
    SubjectScreeningResult,
    UboSummary,
)
from kybguard.normalizer import (
    jaro_winkler_similarity,
    lexical_entity_similarity,
    normalize_entity_name,
    token_jaccard_similarity,
)


def classify_score(score: float) -> MatchClassification:
    if score >= SANCTIONS_HIT_THRESHOLD:
        return "high_confidence_hit"
    if score >= SANCTIONS_FUZZY_THRESHOLD:
        return "fuzzy_review"
    return "cleared"


def score_candidate(
    query: str,
    query_vec: list[float],
    entry: dict[str, object],
    precomputed_cosine: float | None = None,
) -> ScreeningMatchCandidate:
    """Compute composite lexical + vector match score for a watchlist entry."""
    norm_q = normalize_entity_name(query)
    entry_name = str(entry.get("entity_name", ""))
    norm_e = normalize_entity_name(entry_name)

    jw = jaro_winkler_similarity(norm_q.normalized_core, norm_e.normalized_core)
    jw_sorted = jaro_winkler_similarity(
        " ".join(sorted(norm_q.tokens)),
        " ".join(sorted(norm_e.tokens)),
    )
    jw_best = round(max(jw, jw_sorted), 4)
    jac = round(token_jaccard_similarity(norm_q.tokens, norm_e.tokens), 4)
    lex = lexical_entity_similarity(norm_q, norm_e)

    if precomputed_cosine is not None:
        cos = round(max(0.0, min(1.0, float(precomputed_cosine))), 4)
    else:
        raw_vec = entry.get("embedding")
        if isinstance(raw_vec, list) and raw_vec:
            cos = cosine_similarity(query_vec, [float(v) for v in raw_vec])
        else:
            cos = cosine_similarity(query_vec, embed_entity_text(entry_name))

    composite = round(min(1.0, max(0.0, 0.45 * lex + 0.55 * cos)), 4)

    return ScreeningMatchCandidate(
        watchlist_id=str(entry.get("id", "")),
        list_source=str(entry.get("list_source", "EVAL_SYNTHETIC")),
        entity_name=entry_name,
        normalized_name=str(entry.get("normalized_name") or norm_e.normalized_full),
        normalized_core=str(entry.get("normalized_core") or norm_e.normalized_core),
        entity_type=str(entry.get("entity_type", "entity")),  # type: ignore[arg-type]
        country=str(entry.get("country", "")),
        program=str(entry.get("program", "")),
        is_synthetic=bool(entry.get("is_synthetic", True)),
        lexical_score=lex,
        jaro_winkler=jw_best,
        token_jaccard=jac,
        cosine_similarity=cos,
        composite_score=composite,
        classification=classify_score(composite),
    )


def screen_name_against_entries(
    subject_name: str,
    subject_role: str,
    entries: list[dict[str, object]],
    limit: int = 5,
) -> SubjectScreeningResult:
    """Screen a single entity or person name against a list of watchlist records."""
    norm = normalize_entity_name(subject_name)
    query_vec = embed_entity_text(subject_name)
    candidates: list[ScreeningMatchCandidate] = []
    for entry in entries:
        pre_cos = entry.get("cosine_similarity")
        cos_val = float(pre_cos) if isinstance(pre_cos, (int, float)) else None
        candidates.append(score_candidate(subject_name, query_vec, entry, precomputed_cosine=cos_val))

    candidates.sort(key=lambda c: (-c.composite_score, -c.lexical_score, c.entity_name))
    top_candidates = candidates[:limit]
    top_match = top_candidates[0] if top_candidates else None
    highest = top_match.composite_score if top_match else 0.0

    return SubjectScreeningResult(
        subject_name=subject_name,
        subject_role=subject_role,
        normalized_full=norm.normalized_full,
        normalized_core=norm.normalized_core,
        phonetic_tokens=list(norm.phonetic_tokens),
        highest_score=highest,
        classification=classify_score(highest),
        top_match=top_match,
        candidates=top_candidates,
    )


def compute_risk_assessment(
    screening_results: list[SubjectScreeningResult],
    discrepancies: list[DiscrepancyFinding],
    ubo_summary: UboSummary,
) -> tuple[int, RiskTier, DossierStatus]:
    """Compute deterministic 0..100 EU AML risk score, tier, and initial status."""
    score = 0

    high_hits = sum(1 for r in screening_results if r.classification == "high_confidence_hit")
    fuzzy_hits = sum(1 for r in screening_results if r.classification == "fuzzy_review")
    if high_hits > 0:
        score += 65
    if fuzzy_hits > 0:
        score += min(45, 30 * fuzzy_hits)

    weights = {
        "ownership_cap_violation": 40,
        "registration_id_mismatch": 35,
        "jurisdiction_mismatch": 25,
        "legal_name_mismatch": 25,
        "director_missing_in_registry": 20,
        "invalid_iban_checksum": 20,
        "high_risk_jurisdiction": 20,
        "iban_country_mismatch": 15,
        "director_omitted_in_declaration": 12,
        "address_drift": 8,
    }
    for finding in discrepancies:
        score += weights.get(finding.code, 10)

    if ubo_summary.fallback_triggered:
        score += 10

    clamped = max(0, min(100, score))
    if clamped >= 55:
        return clamped, "HIGH", "escalated_hold"
    if clamped >= 25:
        return clamped, "MEDIUM", "hitl_review"
    return clamped, "LOW", "cleared"
