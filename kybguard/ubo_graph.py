"""Exact Decimal recursive UBO ownership graph solver with cycle, duplicate, and cap validation."""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from kybguard.config import MAX_GRAPH_DEPTH, OWNERSHIP_CAP_PCT, UBO_THRESHOLD_BPS, UBO_THRESHOLD_PCT
from kybguard.models import (
    EntityType,
    NodeAllocationSummary,
    OwnershipEdgeInput,
    OwnershipPathContribution,
    UboNodeResult,
    UboSummary,
)

QUANT_INTERNAL = Decimal("0.0001")
QUANT_DISPLAY = Decimal("0.01")
HUNDRED = Decimal("100")


class OwnershipGraphError(ValueError):
    """Raised when an ownership graph contains cycles, self-loops, duplicates, or invalid values."""

    def __init__(self, message: str, cycle_path: list[str] | None = None) -> None:
        super().__init__(message)
        self.cycle_path = cycle_path or []


def _parse_percentage(raw_value: str) -> Decimal:
    cleaned = raw_value.replace("%", "").replace(",", ".").strip()
    try:
        pct = Decimal(cleaned)
    except InvalidOperation as exc:
        raise OwnershipGraphError(f"Invalid ownership percentage: {raw_value!r}") from exc
    if pct <= Decimal("0") or pct > OWNERSHIP_CAP_PCT:
        raise OwnershipGraphError(
            f"Ownership percentage {pct}% must be strictly greater than 0 and at most 100."
        )
    return pct.quantize(QUANT_INTERNAL, rounding=ROUND_HALF_UP)


def _fmt_pct(value: Decimal) -> str:
    return str(value.quantize(QUANT_DISPLAY, rounding=ROUND_HALF_UP))


def _to_bps(value: Decimal) -> int:
    return int((value * HUNDRED).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _entity_key(name: str) -> str:
    return " ".join(name.strip().split()).casefold()


def resolve_ubo_graph(
    applicant_name: str,
    edges: list[OwnershipEdgeInput],
    directors: list[str] | None = None,
) -> UboSummary:
    """Resolve effective beneficial ownership stakes using exact Decimal arithmetic.

    Model: each edge owner -> target with weight w means `owner` directly owns w% of `target`.
    All entity names are canonicalized case-insensitively so intermediate holdings aggregate
    reliably across diamond paths. Duplicate `(owner, target)` edges are rejected explicitly.
    Full Decimal precision is preserved during DFS and rounded only for display/bps output.
    """
    applicant_clean = " ".join(applicant_name.strip().split())
    if not applicant_clean:
        raise OwnershipGraphError("Applicant legal name is required for UBO resolution.")

    applicant_key = _entity_key(applicant_clean)
    canonical_names: dict[str, str] = {applicant_key: applicant_clean}
    entity_types: dict[str, EntityType] = {applicant_key: "applicant"}

    def intern_name(raw_name: str, preferred_type: EntityType | None = None) -> str:
        cleaned = " ".join(raw_name.strip().split())
        if not cleaned:
            return ""
        key = _entity_key(cleaned)
        if key not in canonical_names:
            canonical_names[key] = cleaned
        if preferred_type is not None and key != applicant_key:
            existing_type = entity_types.get(key)
            if existing_type is None:
                entity_types[key] = preferred_type
            elif existing_type == "legal_entity" and preferred_type in ("natural_person", "senior_manager"):
                entity_types[key] = preferred_type
            elif existing_type == "natural_person" and preferred_type == "senior_manager":
                entity_types[key] = preferred_type
        return key

    incoming: dict[str, list[tuple[str, Decimal, str]]] = defaultdict(list)
    outgoing_targets: dict[str, list[str]] = defaultdict(list)
    seen_edges: set[tuple[str, str]] = set()
    canonical_edges: list[OwnershipEdgeInput] = []

    for edge in edges:
        owner_raw = edge.owner_name.strip()
        target_raw = edge.target_name.strip()
        pct = _parse_percentage(edge.ownership_pct)

        if not owner_raw or not target_raw:
            raise OwnershipGraphError("Every ownership edge requires both owner_name and target_name.")

        owner_key = intern_name(owner_raw, edge.owner_type)
        target_key = intern_name(target_raw, "legal_entity")
        owner_display = canonical_names[owner_key]
        target_display = canonical_names[target_key]

        if owner_key == target_key:
            raise OwnershipGraphError(
                f"Self-ownership cycle detected for '{owner_display}'.",
                cycle_path=[owner_display, target_display],
            )
        if (owner_key, target_key) in seen_edges:
            raise OwnershipGraphError(
                f"Duplicate ownership edge detected from '{owner_display}' to '{target_display}'."
            )
        seen_edges.add((owner_key, target_key))

        incoming[target_key].append((owner_key, pct, edge.owner_type))
        outgoing_targets[owner_key].append(target_key)

        canonical_edges.append(
            OwnershipEdgeInput(
                owner_name=owner_display,
                owner_type=edge.owner_type,
                target_name=target_display,
                ownership_pct=_fmt_pct(pct),
            )
        )

    # Global cycle detection across the entire submitted graph (including disconnected subgraphs).
    visited_state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited
    stack: list[str] = []

    def detect_cycle(node_key: str) -> None:
        visited_state[node_key] = 1
        stack.append(node_key)
        for nxt_key in outgoing_targets.get(node_key, []):
            state = visited_state.get(nxt_key, 0)
            if state == 1:
                idx = stack.index(nxt_key)
                cycle = [canonical_names[k] for k in stack[idx:]] + [canonical_names[nxt_key]]
                raise OwnershipGraphError(
                    f"Circular shareholding cycle detected: {' -> '.join(cycle)}",
                    cycle_path=cycle,
                )
            if state == 0:
                detect_cycle(nxt_key)
        stack.pop()
        visited_state[node_key] = 2

    all_keys = sorted(set(entity_types.keys()) | set(outgoing_targets.keys()) | set(incoming.keys()))
    for key in all_keys:
        if visited_state.get(key, 0) == 0:
            detect_cycle(key)

    # Allocation & over-allocation checks for every node with incoming shareholders.
    allocations: list[NodeAllocationSummary] = []
    over_allocated: list[NodeAllocationSummary] = []
    for target_key in sorted(incoming.keys(), key=lambda k: canonical_names[k]):
        total = sum((pct for _, pct, _ in incoming[target_key]), start=Decimal("0"))
        is_over = total > OWNERSHIP_CAP_PCT
        unallocated = max(Decimal("0"), OWNERSHIP_CAP_PCT - total)
        summary = NodeAllocationSummary(
            target_name=canonical_names[target_key],
            allocated_pct=_fmt_pct(total),
            unallocated_pct=_fmt_pct(unallocated),
            over_allocated=is_over,
        )
        allocations.append(summary)
        if is_over:
            over_allocated.append(summary)

    # Reverse DFS from applicant keeping exact Decimal products (zero intermediate rounding drift).
    effective_stakes: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    node_paths: dict[str, list[OwnershipPathContribution]] = defaultdict(list)

    def traverse_upstream(
        current_target_key: str,
        current_factor: Decimal,
        path_keys: list[str],
        path_pcts: list[Decimal],
        depth: int,
    ) -> None:
        if depth > MAX_GRAPH_DEPTH:
            raise OwnershipGraphError(
                f"Ownership graph exceeds maximum supported depth of {MAX_GRAPH_DEPTH} layers."
            )
        for owner_key, pct, _ in incoming.get(current_target_key, []):
            if owner_key in path_keys:
                cycle = [canonical_names[k] for k in path_keys[path_keys.index(owner_key) :]] + [
                    canonical_names[owner_key]
                ]
                raise OwnershipGraphError(
                    f"Circular shareholding cycle detected: {' -> '.join(cycle)}",
                    cycle_path=cycle,
                )
            next_factor = current_factor * (pct / HUNDRED)
            effective_pct = next_factor * HUNDRED
            new_path_keys = [owner_key] + path_keys
            new_path_pcts = [pct] + path_pcts

            effective_stakes[owner_key] += effective_pct
            node_paths[owner_key].append(
                OwnershipPathContribution(
                    path=[canonical_names[k] for k in new_path_keys],
                    edge_percentages=[_fmt_pct(p) for p in new_path_pcts],
                    contribution_pct=_fmt_pct(effective_pct),
                    contribution_bps=_to_bps(effective_pct),
                )
            )
            traverse_upstream(owner_key, next_factor, new_path_keys, new_path_pcts, depth + 1)

    traverse_upstream(applicant_key, Decimal("1"), [applicant_key], [], 0)

    # Direct parent lookup for tree display (first direct edge target where entity appears).
    direct_edge_map: dict[str, tuple[str, Decimal]] = {}
    for edge in canonical_edges:
        o_key = _entity_key(edge.owner_name)
        direct_edge_map.setdefault(o_key, (edge.target_name, _parse_percentage(edge.ownership_pct)))

    result_nodes: list[UboNodeResult] = [
        UboNodeResult(
            entity_name=applicant_clean,
            entity_type="applicant",
            parent_name=None,
            ownership_pct="100.00",
            effective_stake_pct="100.00",
            effective_stake_bps=10000,
            is_ubo=False,
            control_basis="applicant",
            paths=[],
        )
    ]

    ubo_candidates: list[UboNodeResult] = []
    for key in sorted(effective_stakes.keys(), key=lambda k: canonical_names[k]):
        stake = effective_stakes[key]
        bps = _to_bps(stake)
        etype = entity_types.get(key, "legal_entity")
        parent_name, direct_pct = direct_edge_map.get(key, (applicant_clean, Decimal("0")))
        is_natural = etype in ("natural_person", "senior_manager")
        is_ubo = is_natural and bps >= UBO_THRESHOLD_BPS

        if is_ubo:
            control_basis = "equity_threshold"
        elif etype == "legal_entity":
            control_basis = "intermediate_holding"
        else:
            control_basis = "none"

        node_result = UboNodeResult(
            entity_name=canonical_names[key],
            entity_type=etype,
            parent_name=parent_name,
            ownership_pct=_fmt_pct(direct_pct),
            effective_stake_pct=_fmt_pct(stake),
            effective_stake_bps=bps,
            is_ubo=is_ubo,
            control_basis=control_basis,
            paths=node_paths[key],
        )
        result_nodes.append(node_result)
        if is_ubo:
            ubo_candidates.append(node_result)

    fallback_triggered = False
    fallback_reason = ""
    if not ubo_candidates:
        fallback_triggered = True
        senior_nodes = [n for n in result_nodes if n.entity_type == "senior_manager"]
        if senior_nodes:
            fallback_reason = (
                "No natural person reached the 25.00% EU AML equity threshold. "
                "Listed senior managing officials are promoted under fallback control rules."
            )
            for node in senior_nodes:
                node.is_ubo = True
                node.control_basis = "senior_management_fallback"
                ubo_candidates.append(node)
        elif directors:
            fallback_reason = (
                "No natural person reached the 25.00% EU AML equity threshold. "
                "Declared applicant directors are promoted as Senior Managing Official UBOs."
            )
            seen_directors: set[str] = set()
            for director in directors:
                clean_dir = " ".join(director.strip().split())
                if not clean_dir:
                    continue
                dir_key = _entity_key(clean_dir)
                if dir_key in seen_directors:
                    continue
                seen_directors.add(dir_key)
                existing = next((n for n in result_nodes if _entity_key(n.entity_name) == dir_key), None)
                if existing:
                    existing.is_ubo = True
                    existing.control_basis = "senior_management_fallback"
                    ubo_candidates.append(existing)
                else:
                    fallback_node = UboNodeResult(
                        entity_name=clean_dir,
                        entity_type="senior_manager",
                        parent_name=applicant_clean,
                        ownership_pct="0.00",
                        effective_stake_pct="0.00",
                        effective_stake_bps=0,
                        is_ubo=True,
                        control_basis="senior_management_fallback",
                        paths=[],
                    )
                    result_nodes.append(fallback_node)
                    ubo_candidates.append(fallback_node)
        else:
            fallback_reason = "No natural person reached the 25.00% threshold and no senior managing officials were provided."

    direct_total = sum((pct for _, pct, _ in incoming.get(applicant_key, [])), start=Decimal("0"))

    return UboSummary(
        applicant_name=applicant_clean,
        threshold_pct=_fmt_pct(UBO_THRESHOLD_PCT),
        fallback_triggered=fallback_triggered,
        fallback_reason=fallback_reason,
        total_direct_allocation_pct=_fmt_pct(direct_total),
        over_allocated_nodes=over_allocated,
        allocations=allocations,
        ubos=sorted(ubo_candidates, key=lambda n: (-n.effective_stake_bps, n.entity_name)),
        nodes=result_nodes,
        edges=canonical_edges,
    )
