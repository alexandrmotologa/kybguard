"""Exact Decimal recursive UBO ownership graph solver with cycle and cap validation."""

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
    """Raised when an ownership graph contains cycles, self-loops, or invalid values."""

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


def resolve_ubo_graph(
    applicant_name: str,
    edges: list[OwnershipEdgeInput],
    directors: list[str] | None = None,
) -> UboSummary:
    """Resolve effective beneficial ownership stakes using exact Decimal arithmetic.

    Model: each edge owner -> target with weight w means `owner` directly owns w% of `target`.
    We traverse backwards from `applicant_name` to every upstream shareholder using DFS so all
    simple paths (including diamond holding paths) are summed without floating-point drift.
    """
    applicant_clean = applicant_name.strip()
    if not applicant_clean:
        raise OwnershipGraphError("Applicant legal name is required for UBO resolution.")

    incoming: dict[str, list[tuple[str, Decimal, str]]] = defaultdict(list)
    outgoing_targets: dict[str, list[str]] = defaultdict(list)
    entity_types: dict[str, EntityType] = {applicant_clean: "applicant"}
    canonical_edges: list[OwnershipEdgeInput] = []

    for edge in edges:
        owner = edge.owner_name.strip()
        target = edge.target_name.strip()
        pct = _parse_percentage(edge.ownership_pct)

        if not owner or not target:
            raise OwnershipGraphError("Every ownership edge requires both owner_name and target_name.")
        if owner.lower() == target.lower():
            raise OwnershipGraphError(
                f"Self-ownership cycle detected for '{owner}'.",
                cycle_path=[owner, target],
            )
        if target.lower() == applicant_clean.lower():
            target = applicant_clean
        if owner.lower() == applicant_clean.lower():
            owner = applicant_clean

        incoming[target].append((owner, pct, edge.owner_type))
        outgoing_targets[owner].append(target)

        if owner not in entity_types:
            entity_types[owner] = edge.owner_type
        if target not in entity_types:
            entity_types[target] = "legal_entity"

        canonical_edges.append(
            OwnershipEdgeInput(
                owner_name=owner,
                owner_type=edge.owner_type,
                target_name=target,
                ownership_pct=_fmt_pct(pct),
            )
        )

    # Global cycle detection across the entire submitted graph (including disconnected subgraphs).
    visited_state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited
    stack: list[str] = []

    def detect_cycle(node: str) -> None:
        visited_state[node] = 1
        stack.append(node)
        for nxt in outgoing_targets.get(node, []):
            state = visited_state.get(nxt, 0)
            if state == 1:
                idx = stack.index(nxt)
                cycle = stack[idx:] + [nxt]
                raise OwnershipGraphError(
                    f"Circular shareholding cycle detected: {' -> '.join(cycle)}",
                    cycle_path=cycle,
                )
            if state == 0:
                detect_cycle(nxt)
        stack.pop()
        visited_state[node] = 2

    all_nodes = sorted(set(entity_types.keys()) | set(outgoing_targets.keys()) | set(incoming.keys()))
    for node in all_nodes:
        if visited_state.get(node, 0) == 0:
            detect_cycle(node)

    # Allocation & over-allocation checks for every node with incoming shareholders.
    allocations: list[NodeAllocationSummary] = []
    over_allocated: list[NodeAllocationSummary] = []
    for target in sorted(incoming.keys()):
        total = sum((pct for _, pct, _ in incoming[target]), start=Decimal("0")).quantize(
            QUANT_INTERNAL, rounding=ROUND_HALF_UP
        )
        is_over = total > OWNERSHIP_CAP_PCT
        unallocated = max(Decimal("0"), OWNERSHIP_CAP_PCT - total)
        summary = NodeAllocationSummary(
            target_name=target,
            allocated_pct=_fmt_pct(total),
            unallocated_pct=_fmt_pct(unallocated),
            over_allocated=is_over,
        )
        allocations.append(summary)
        if is_over:
            over_allocated.append(summary)

    # Reverse DFS from applicant to accumulate exact simple-path ownership products.
    effective_stakes: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    node_paths: dict[str, list[OwnershipPathContribution]] = defaultdict(list)

    def traverse_upstream(
        current_target: str,
        current_factor: Decimal,
        path_nodes: list[str],
        path_pcts: list[Decimal],
        depth: int,
    ) -> None:
        if depth > MAX_GRAPH_DEPTH:
            raise OwnershipGraphError(
                f"Ownership graph exceeds maximum supported depth of {MAX_GRAPH_DEPTH} layers."
            )
        for owner, pct, _ in incoming.get(current_target, []):
            if owner in path_nodes:
                cycle = path_nodes[path_nodes.index(owner) :] + [owner]
                raise OwnershipGraphError(
                    f"Circular shareholding cycle detected: {' -> '.join(cycle)}",
                    cycle_path=cycle,
                )
            next_factor = (current_factor * (pct / HUNDRED)).quantize(
                Decimal("0.00000001"), rounding=ROUND_HALF_UP
            )
            effective_pct = (next_factor * HUNDRED).quantize(QUANT_INTERNAL, rounding=ROUND_HALF_UP)
            new_path_nodes = [owner] + path_nodes
            new_path_pcts = [pct] + path_pcts

            effective_stakes[owner] += effective_pct
            node_paths[owner].append(
                OwnershipPathContribution(
                    path=new_path_nodes,
                    edge_percentages=[_fmt_pct(p) for p in new_path_pcts],
                    contribution_pct=_fmt_pct(effective_pct),
                    contribution_bps=_to_bps(effective_pct),
                )
            )
            traverse_upstream(owner, next_factor, new_path_nodes, new_path_pcts, depth + 1)

    traverse_upstream(applicant_clean, Decimal("1"), [applicant_clean], [], 0)

    # Build direct parent lookup for tree display (first direct edge target where entity appears).
    direct_edge_map: dict[str, tuple[str, Decimal]] = {}
    for edge in canonical_edges:
        direct_edge_map.setdefault(edge.owner_name, (edge.target_name, _parse_percentage(edge.ownership_pct)))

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
    for name in sorted(effective_stakes.keys()):
        stake = effective_stakes[name].quantize(QUANT_INTERNAL, rounding=ROUND_HALF_UP)
        bps = _to_bps(stake)
        etype = entity_types.get(name, "legal_entity")
        parent_name, direct_pct = direct_edge_map.get(name, (applicant_clean, Decimal("0")))
        is_natural = etype in ("natural_person", "senior_manager")
        is_ubo = is_natural and bps >= UBO_THRESHOLD_BPS

        if is_ubo:
            control_basis = "equity_threshold"
        elif etype == "legal_entity":
            control_basis = "intermediate_holding"
        else:
            control_basis = "none"

        node_result = UboNodeResult(
            entity_name=name,
            entity_type=etype,
            parent_name=parent_name,
            ownership_pct=_fmt_pct(direct_pct),
            effective_stake_pct=_fmt_pct(stake),
            effective_stake_bps=bps,
            is_ubo=is_ubo,
            control_basis=control_basis,
            paths=node_paths[name],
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
            for director in directors:
                clean_dir = director.strip()
                if not clean_dir:
                    continue
                existing = next((n for n in result_nodes if n.entity_name.lower() == clean_dir.lower()), None)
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

    direct_total = sum((pct for _, pct, _ in incoming.get(applicant_clean, [])), start=Decimal("0"))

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
