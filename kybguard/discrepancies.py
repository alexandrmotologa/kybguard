"""Commercial registry extract parser, IBAN mod-97 + length validator, and discrepancy engine."""

from __future__ import annotations

import csv
import io
import json
import re

from kybguard.config import (
    ADDRESS_DRIFT_THRESHOLD,
    HIGH_RISK_JURISDICTIONS,
    LEGAL_NAME_MISMATCH_THRESHOLD,
)
from kybguard.models import (
    DeclaredPayload,
    DiscrepancyFinding,
    RegistryPayload,
    UboSummary,
)
from kybguard.normalizer import (
    fold_european_text,
    jaro_winkler_similarity,
    normalize_entity_name,
    normalize_identifier,
    token_jaccard_similarity,
)

_IBAN_RE = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$")

# ISO 13616 standard IBAN lengths for European and major settlement jurisdictions.
_IBAN_LENGTHS: dict[str, int] = {
    "AT": 20,
    "BE": 16,
    "BG": 22,
    "CH": 21,
    "CY": 28,
    "CZ": 24,
    "DE": 22,
    "DK": 18,
    "EE": 20,
    "ES": 24,
    "FI": 18,
    "FR": 27,
    "GB": 22,
    "GR": 27,
    "HR": 21,
    "HU": 28,
    "IE": 22,
    "IS": 26,
    "IT": 27,
    "LI": 21,
    "LT": 20,
    "LU": 20,
    "LV": 21,
    "MD": 24,
    "MT": 31,
    "NL": 18,
    "NO": 15,
    "PL": 28,
    "PT": 25,
    "RO": 24,
    "SE": 24,
    "SI": 19,
    "SK": 24,
    "UA": 29,
}


def validate_iban(raw_iban: str) -> tuple[bool, str, str]:
    """Validate IBAN format, country-specific length, and ISO 7064 mod-97 checksum.

    Returns (is_valid, normalized_iban, iso2_country).
    Empty string is treated as omitted (valid=True, "", "").
    """
    cleaned = re.sub(r"[^A-Za-z0-9]", "", (raw_iban or "").upper())
    if not cleaned:
        return True, "", ""
    country = cleaned[:2] if len(cleaned) >= 2 and cleaned[:2].isalpha() else ""
    if not _IBAN_RE.match(cleaned):
        return False, cleaned, country

    expected_len = _IBAN_LENGTHS.get(country)
    if expected_len is not None and len(cleaned) != expected_len:
        return False, cleaned, country

    rearranged = cleaned[4:] + cleaned[:4]
    remainder = 0
    for ch in rearranged:
        if ch.isdigit():
            remainder = (remainder * 10 + int(ch)) % 97
        else:
            val = ord(ch) - 55
            for digit_ch in str(val):
                remainder = (remainder * 10 + int(digit_ch)) % 97
    return remainder == 1, cleaned, country


def _resolve_jurisdiction(raw_value: object, warnings: list[str]) -> str:
    candidate = str(raw_value or "").strip().upper()[:2]
    if len(candidate) == 2 and candidate.isalpha():
        return candidate
    warnings.append(
        "Jurisdiction ISO-2 code was missing or invalid in the extract; defaulted to XX (verify manually)."
    )
    return "XX"


def _names_match(
    norm_a_core: str, norm_a_tokens: tuple[str, ...], norm_b_core: str, norm_b_tokens: tuple[str, ...]
) -> bool:
    if jaro_winkler_similarity(norm_a_core, norm_b_core) >= 0.88:
        return True
    sorted_a = " ".join(sorted(norm_a_tokens))
    sorted_b = " ".join(sorted(norm_b_tokens))
    if sorted_a and sorted_b and jaro_winkler_similarity(sorted_a, sorted_b) >= 0.90:
        return True
    return False


def parse_registry_extract(
    content: str, filename: str = "extract.txt"
) -> tuple[RegistryPayload, str, list[str]]:
    """Parse a commercial registry extract supplied as JSON, CSV, Markdown, or plain text."""
    text = content.strip()
    lines = text.splitlines()
    lower_name = filename.lower()
    warnings: list[str] = []

    if not lines:
        warnings.append("Extract content was empty; placeholder values populated.")
        return (
            RegistryPayload(
                company_name="Unparsed Entity",
                registration_id="PENDING",
                jurisdiction="XX",
                address="",
                directors=[],
                source_format="text",
            ),
            "text",
            warnings,
        )

    # 1. JSON extract
    if lower_name.endswith(".json") or text.startswith("{"):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                directors_raw = data.get("directors") or data.get("officers") or []
                if isinstance(directors_raw, str):
                    directors = [p.strip() for p in re.split(r"[,;|\n]+", directors_raw) if p.strip()]
                else:
                    directors = [str(item).strip() for item in directors_raw if str(item).strip()]
                company = str(data.get("company_name") or data.get("legal_name") or "").strip()
                reg_id = str(data.get("registration_id") or data.get("vat_id") or "").strip()
                if not company:
                    warnings.append("Company name missing in JSON extract; defaulted to Unknown Entity.")
                if not reg_id:
                    warnings.append("Registration ID missing in JSON extract; defaulted to PENDING.")
                jurisdiction = _resolve_jurisdiction(
                    data.get("jurisdiction") or data.get("country"), warnings
                )
                payload = RegistryPayload(
                    company_name=company or "Unknown Entity",
                    registration_id=reg_id or "PENDING",
                    jurisdiction=jurisdiction,
                    address=str(data.get("address") or data.get("registered_address") or ""),
                    directors=directors,
                    source_format="json",
                )
                return payload, "json", warnings
        except json.JSONDecodeError as exc:
            warnings.append(f"JSON parsing failed ({exc.msg}); attempted key-value fallback.")

    # 2. CSV extract (header row + first record)
    if lower_name.endswith(".csv") or ("," in lines[0] and len(lines) >= 2):
        try:
            reader = csv.DictReader(io.StringIO(text))
            row = next(reader, None)
            if row and any(
                k and k.lower().strip() in {"company_name", "legal_name", "registration_id"} for k in row
            ):
                norm_row = {k.lower().strip(): (v or "").strip() for k, v in row.items() if k}
                dir_raw = norm_row.get("directors") or norm_row.get("officers") or ""
                directors = [p.strip() for p in re.split(r"[;|]+", dir_raw) if p.strip()]
                company = norm_row.get("company_name") or norm_row.get("legal_name") or ""
                reg_id = norm_row.get("registration_id") or norm_row.get("vat_id") or ""
                if not company:
                    warnings.append("Company name missing in CSV extract; defaulted to Unknown Entity.")
                if not reg_id:
                    warnings.append("Registration ID missing in CSV extract; defaulted to PENDING.")
                jurisdiction = _resolve_jurisdiction(
                    norm_row.get("jurisdiction") or norm_row.get("country"), warnings
                )
                payload = RegistryPayload(
                    company_name=company or "Unknown Entity",
                    registration_id=reg_id or "PENDING",
                    jurisdiction=jurisdiction,
                    address=norm_row.get("address") or norm_row.get("registered_address") or "",
                    directors=directors,
                    source_format="csv",
                )
                return payload, "csv", warnings
        except csv.Error:
            warnings.append("CSV parsing failed; attempted key-value fallback.")

    # 3. Markdown or plain-text key-value extract
    extracted: dict[str, str] = {}
    directors_found: list[str] = []
    in_directors_section = False
    kv_re = re.compile(r"^[\-\*\s]*\*{0,2}([A-Za-z0-9 _/\-]+?)\*{0,2}\s*:\s*(.+)$")

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            in_directors_section = False
            continue
        if re.match(r"^#{1,4}\s*directors", line, re.IGNORECASE):
            in_directors_section = True
            continue
        if in_directors_section and re.match(r"^[\-\*]\s+", line):
            directors_found.append(re.sub(r"^[\-\*]\s+", "", line).strip())
            continue
        match = kv_re.match(line)
        if not match:
            continue
        key = fold_european_text(match.group(1))
        val = match.group(2).strip().strip("`")
        if any(tok in key for tok in ("company", "legal name", "entity name")):
            extracted["company_name"] = val
        elif any(tok in key for tok in ("registration", "reg id", "idno", "vat", "hrb", "cui")):
            extracted["registration_id"] = val
        elif any(tok in key for tok in ("jurisdiction", "country")):
            extracted["jurisdiction"] = val[:2].upper()
        elif "address" in key:
            extracted["address"] = val
        elif any(tok in key for tok in ("director", "officer", "signator", "administrator")):
            directors_found.extend(p.strip() for p in re.split(r"[,;|]+", val) if p.strip())

    detected = "markdown" if lower_name.endswith(".md") or "#" in text else "text"
    company = extracted.get("company_name", "")
    reg_id = extracted.get("registration_id", "")
    if not company:
        warnings.append("Company name not found in extract; defaulted to placeholder.")
    if not reg_id:
        warnings.append("Registration ID not found in extract; defaulted to PENDING.")
    jurisdiction = _resolve_jurisdiction(extracted.get("jurisdiction"), warnings)

    return (
        RegistryPayload(
            company_name=company or "Unparsed Entity",
            registration_id=reg_id or "PENDING",
            jurisdiction=jurisdiction,
            address=extracted.get("address", ""),
            directors=list(dict.fromkeys(directors_found)),
            source_format=detected,
        ),
        detected,
        warnings,
    )


def detect_discrepancies(
    declared: DeclaredPayload,
    registry: RegistryPayload,
    ubo_summary: UboSummary,
) -> tuple[list[DiscrepancyFinding], str, str]:
    """Cross-check declared onboarding form data against registry extract and UBO graph.

    Returns (findings, normalized_iban, iban_country).
    """
    findings: list[DiscrepancyFinding] = []

    # 1. Legal entity name similarity
    dec_name = normalize_entity_name(declared.company_name)
    reg_name = normalize_entity_name(registry.company_name)
    name_sim = jaro_winkler_similarity(dec_name.normalized_core, reg_name.normalized_core)
    if name_sim < LEGAL_NAME_MISMATCH_THRESHOLD:
        findings.append(
            DiscrepancyFinding(
                code="legal_name_mismatch",
                severity="HIGH",
                title="Legal entity name mismatch",
                field="company_name",
                declared_value=declared.company_name,
                registry_value=registry.company_name,
                detail=(
                    f"Normalized core similarity is {name_sim:.2f}, below the "
                    f"{LEGAL_NAME_MISMATCH_THRESHOLD:.2f} verification threshold."
                ),
            )
        )

    # 2. Registration / VAT ID exact normalized match
    dec_reg = normalize_identifier(declared.registration_id)
    reg_reg = normalize_identifier(registry.registration_id)
    if dec_reg != reg_reg:
        findings.append(
            DiscrepancyFinding(
                code="registration_id_mismatch",
                severity="CRITICAL",
                title="Registration ID mismatch",
                field="registration_id",
                declared_value=declared.registration_id,
                registry_value=registry.registration_id,
                detail="Normalized commercial registration or VAT identifiers do not match.",
            )
        )

    # 3. Jurisdiction mismatch
    if declared.jurisdiction != registry.jurisdiction:
        findings.append(
            DiscrepancyFinding(
                code="jurisdiction_mismatch",
                severity="HIGH",
                title="Incorporation jurisdiction mismatch",
                field="jurisdiction",
                declared_value=declared.jurisdiction,
                registry_value=registry.jurisdiction,
                detail="Declared country of incorporation differs from the commercial registry extract.",
            )
        )

    # 4. Director and signatory comparison (diacritic-safe and token-order insensitive)
    reg_dir_norms = [normalize_entity_name(d) for d in registry.directors]
    dec_dir_norms = [normalize_entity_name(d) for d in declared.directors]

    for dec_raw, dec_norm in zip(declared.directors, dec_dir_norms, strict=True):
        matched = any(
            _names_match(dec_norm.normalized_core, dec_norm.tokens, r.normalized_core, r.tokens)
            for r in reg_dir_norms
        )
        if not matched:
            findings.append(
                DiscrepancyFinding(
                    code="director_missing_in_registry",
                    severity="HIGH",
                    title="Declared director missing in registry",
                    field="directors",
                    declared_value=dec_raw,
                    registry_value=", ".join(registry.directors) or "None listed",
                    detail=f"Signatory '{dec_raw}' does not appear in the commercial registry extract.",
                )
            )

    for reg_raw, reg_norm in zip(registry.directors, reg_dir_norms, strict=True):
        matched = any(
            _names_match(reg_norm.normalized_core, reg_norm.tokens, d.normalized_core, d.tokens)
            for d in dec_dir_norms
        )
        if not matched:
            findings.append(
                DiscrepancyFinding(
                    code="director_omitted_in_declaration",
                    severity="MEDIUM",
                    title="Registry director omitted from form",
                    field="directors",
                    declared_value=", ".join(declared.directors) or "None declared",
                    registry_value=reg_raw,
                    detail=f"Active registry officer '{reg_raw}' was omitted from the onboarding declaration.",
                )
            )

    # 5. IBAN format/length/mod-97 checksum & cross-border country prefix check
    iban_valid, iban_norm, iban_country = validate_iban(declared.iban)
    if iban_norm and not iban_valid:
        findings.append(
            DiscrepancyFinding(
                code="invalid_iban_checksum",
                severity="HIGH",
                title="Invalid IBAN checksum or length",
                field="iban",
                declared_value=iban_norm,
                registry_value="ISO 13616 length & mod-97 = 1 expected",
                detail="The settlement IBAN failed country length, format, or ISO 7064 mod-97 checksum verification.",
            )
        )

    if iban_country and registry.jurisdiction != "XX" and iban_country != registry.jurisdiction:
        has_rationale = len(declared.cross_border_iban_rationale.strip()) >= 10
        if not has_rationale:
            findings.append(
                DiscrepancyFinding(
                    code="iban_country_mismatch",
                    severity="MEDIUM",
                    title="Cross-border IBAN settlement warning",
                    field="iban_country",
                    declared_value=f"{iban_country} ({iban_norm[:6]}...)",
                    registry_value=registry.jurisdiction,
                    detail=(
                        f"Settlement IBAN country '{iban_country}' differs from incorporation country "
                        f"'{registry.jurisdiction}' without documented rationale."
                    ),
                )
            )

    # 6. High-risk jurisdiction check
    for label, country_code in (("incorporation", registry.jurisdiction), ("iban", iban_country)):
        if country_code and country_code in HIGH_RISK_JURISDICTIONS:
            findings.append(
                DiscrepancyFinding(
                    code="high_risk_jurisdiction",
                    severity="HIGH",
                    title="Enhanced due diligence jurisdiction",
                    field="jurisdiction" if label == "incorporation" else "iban_country",
                    declared_value=country_code,
                    registry_value="EU/FATF EDD list",
                    detail=(f"Country '{country_code}' ({label}) requires enhanced due diligence review."),
                )
            )

    # 7. Address drift check
    if declared.address.strip() and registry.address.strip():
        addr_dec = set(fold_european_text(declared.address).split())
        addr_reg = set(fold_european_text(registry.address).split())
        jac = token_jaccard_similarity(addr_dec, addr_reg)
        if jac < ADDRESS_DRIFT_THRESHOLD:
            findings.append(
                DiscrepancyFinding(
                    code="address_drift",
                    severity="MEDIUM",
                    title="Registered address divergence",
                    field="address",
                    declared_value=declared.address,
                    registry_value=registry.address,
                    detail=f"Address token overlap is {jac:.2f}, below the {ADDRESS_DRIFT_THRESHOLD:.2f} floor.",
                )
            )

    # 8. Ownership cap violations from UBO graph solver
    for node_alloc in ubo_summary.over_allocated_nodes:
        findings.append(
            DiscrepancyFinding(
                code="ownership_cap_violation",
                severity="CRITICAL",
                title="Ownership cap violation (>100%)",
                field="ownership_edges",
                declared_value=f"{node_alloc.allocated_pct}%",
                registry_value="<= 100.00%",
                detail=(
                    f"Incoming ownership stakes for '{node_alloc.target_name}' sum to "
                    f"{node_alloc.allocated_pct}%, exceeding 100.00%."
                ),
            )
        )

    return findings, iban_norm, iban_country
