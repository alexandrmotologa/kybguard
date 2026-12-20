"""Realistic European KYB dossiers and synthetic evaluation watchlist records."""

from __future__ import annotations

from kybguard.models import DeclaredPayload, DossierCreateRequest, OwnershipEdgeInput, RegistryPayload

# All records are fictionalized synthetic evaluation entries for safe testing.
SEED_WATCHLIST_RECORDS: list[dict[str, object]] = [
    {
        "id": "wl-syn-001",
        "entity_name": "Stefan Popescu",
        "entity_type": "pep",
        "country": "RO",
        "program": "EU-PEP-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-002",
        "entity_name": "Hans Mueller",
        "entity_type": "individual",
        "country": "DE",
        "program": "FIN-SANCTIONS-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-003",
        "entity_name": "Nordstern Meridian Holdings AG",
        "entity_type": "entity",
        "country": "CH",
        "program": "EXPORT-CONTROL-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-004",
        "entity_name": "Elena Dragomir",
        "entity_type": "pep",
        "country": "MD",
        "program": "REGIONAL-PEP-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-005",
        "entity_name": "Lukasz Kowalski",
        "entity_type": "individual",
        "country": "PL",
        "program": "ASSET-FREEZE-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-006",
        "entity_name": "Valkyrie Trade Logistics Ltd",
        "entity_type": "entity",
        "country": "VG",
        "program": "SHELL-CORP-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-007",
        "entity_name": "Francois Lefevre",
        "entity_type": "pep",
        "country": "FR",
        "program": "EU-PEP-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-008",
        "entity_name": "Danube Freight Corridor SRL",
        "entity_type": "entity",
        "country": "RO",
        "program": "DUAL-USE-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-009",
        "entity_name": "Andrei Moraru",
        "entity_type": "individual",
        "country": "MD",
        "program": "CORRUPTION-WATCH-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
    {
        "id": "wl-syn-010",
        "entity_name": "Solvay Harbor Capital BV",
        "entity_type": "entity",
        "country": "NL",
        "program": "TERROR-FIN-EVAL (Synthetic)",
        "list_source": "EVAL_SYNTHETIC",
        "is_synthetic": True,
    },
]


def build_seed_dossiers(workspace_id: str) -> list[DossierCreateRequest]:
    """Return four realistic European KYB dossiers exercising every rule path."""
    return [
        # 1. Clean multi-tier German GmbH with diamond UBO reaching exactly 25.00%
        DossierCreateRequest(
            workspace_id=workspace_id,
            declared=DeclaredPayload(
                company_name="RheinPay Clearing GmbH",
                registration_id="HRB 248910",
                jurisdiction="DE",
                address="Bockenheimer Landstrasse 44, 60323 Frankfurt am Main",
                iban="DE89370400440532013000",
                directors=["Anna Becker", "Lukas Weber"],
            ),
            registry=RegistryPayload(
                company_name="RheinPay Clearing GmbH",
                registration_id="HRB-248910",
                jurisdiction="DE",
                address="Bockenheimer Landstrasse 44, 60323 Frankfurt am Main",
                directors=["Anna Becker", "Lukas Weber"],
                source_format="json",
            ),
            ownership_edges=[
                OwnershipEdgeInput(
                    owner_name="RheinHold Nord GmbH",
                    owner_type="legal_entity",
                    target_name="RheinPay Clearing GmbH",
                    ownership_pct="40",
                ),
                OwnershipEdgeInput(
                    owner_name="RheinHold Sud AG",
                    owner_type="legal_entity",
                    target_name="RheinPay Clearing GmbH",
                    ownership_pct="30",
                ),
                OwnershipEdgeInput(
                    owner_name="Lukas Weber",
                    owner_type="natural_person",
                    target_name="RheinPay Clearing GmbH",
                    ownership_pct="30",
                ),
                OwnershipEdgeInput(
                    owner_name="Anna Becker",
                    owner_type="natural_person",
                    target_name="RheinHold Nord GmbH",
                    ownership_pct="40",
                ),
                OwnershipEdgeInput(
                    owner_name="Anna Becker",
                    owner_type="natural_person",
                    target_name="RheinHold Sud AG",
                    ownership_pct="30",
                ),
            ],
            notes="Diamond holding structure demonstrating exact 16.00% + 9.00% = 25.00% UBO aggregation.",
        ),
        # 2. Romanian/Moldovan SRL with diacritic PEP transliteration hit
        DossierCreateRequest(
            workspace_id=workspace_id,
            declared=DeclaredPayload(
                company_name="Carpatia Logistics S.R.L.",
                registration_id="J40/18294/2023",
                jurisdiction="RO",
                address="Bulevardul Unirii 18, Sector 4, Bucuresti",
                iban="RO49AAAA1B31007593840000",
                directors=["Ștefan Popescu", "Ioana Radu"],
            ),
            registry=RegistryPayload(
                company_name="Carpatia Logistics SRL",
                registration_id="J40/18294/2023",
                jurisdiction="RO",
                address="Bulevardul Unirii 18, Sector 4, Bucuresti",
                directors=["Ștefan Popescu", "Ioana Radu"],
                source_format="markdown",
            ),
            ownership_edges=[
                OwnershipEdgeInput(
                    owner_name="Ștefan Popescu",
                    owner_type="natural_person",
                    target_name="Carpatia Logistics S.R.L.",
                    ownership_pct="60",
                ),
                OwnershipEdgeInput(
                    owner_name="Ioana Radu",
                    owner_type="natural_person",
                    target_name="Carpatia Logistics S.R.L.",
                    ownership_pct="40",
                ),
            ],
            notes="Demonstrates Romanian diacritic normalization (Ștefan -> Stefan) catching synthetic PEP hit.",
        ),
        # 3. Cross-border IBAN mismatch, registration ID typo & omitted registry director
        DossierCreateRequest(
            workspace_id=workspace_id,
            declared=DeclaredPayload(
                company_name="Baltic Cloud Settlement B.V.",
                registration_id="NL-88410291",
                jurisdiction="NL",
                address="Herengracht 420, 1017 BZ Amsterdam",
                iban="GB29NWBK60161331926819",
                cross_border_iban_rationale="",
                directors=["Pieter de Vries"],
            ),
            registry=RegistryPayload(
                company_name="Baltic Cloud Settlement BV",
                registration_id="NL-88410921",
                jurisdiction="NL",
                address="Keizersgracht 118, 1015 CW Amsterdam",
                directors=["Pieter de Vries", "Marek Nowak"],
                source_format="csv",
            ),
            ownership_edges=[
                OwnershipEdgeInput(
                    owner_name="Baltic Ventures Holding B.V.",
                    owner_type="legal_entity",
                    target_name="Baltic Cloud Settlement B.V.",
                    ownership_pct="80",
                ),
                OwnershipEdgeInput(
                    owner_name="Pieter de Vries",
                    owner_type="natural_person",
                    target_name="Baltic Ventures Holding B.V.",
                    ownership_pct="55",
                ),
            ],
            notes="Triggers registration mismatch, omitted director, address drift, and cross-border IBAN warning.",
        ),
        # 4. Dispersed ownership fallback (no natural person >= 25.00%)
        DossierCreateRequest(
            workspace_id=workspace_id,
            declared=DeclaredPayload(
                company_name="Helvetia Microgrid SaaS AG",
                registration_id="CHE-412.908.331",
                jurisdiction="CH",
                address="Bahnhofstrasse 72, 8001 Zurich",
                iban="CH9300762011623852957",
                directors=["Claire Moreau", "Jonas Keller"],
            ),
            registry=RegistryPayload(
                company_name="Helvetia Microgrid SaaS AG",
                registration_id="CHE-412.908.331",
                jurisdiction="CH",
                address="Bahnhofstrasse 72, 8001 Zurich",
                directors=["Claire Moreau", "Jonas Keller"],
                source_format="json",
            ),
            ownership_edges=[
                OwnershipEdgeInput(
                    owner_name="Claire Moreau",
                    owner_type="senior_manager",
                    target_name="Helvetia Microgrid SaaS AG",
                    ownership_pct="18",
                ),
                OwnershipEdgeInput(
                    owner_name="Jonas Keller",
                    owner_type="senior_manager",
                    target_name="Helvetia Microgrid SaaS AG",
                    ownership_pct="17",
                ),
                OwnershipEdgeInput(
                    owner_name="Martin Vogel",
                    owner_type="natural_person",
                    target_name="Helvetia Microgrid SaaS AG",
                    ownership_pct="20",
                ),
                OwnershipEdgeInput(
                    owner_name="Sofia Lindholm",
                    owner_type="natural_person",
                    target_name="Helvetia Microgrid SaaS AG",
                    ownership_pct="22",
                ),
            ],
            notes="All shareholders hold below 25.00%, triggering Senior Managing Official fallback.",
        ),
    ]
