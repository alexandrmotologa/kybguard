import { AlertTriangle, Building2, UserCheck, Users } from "lucide-react";
import { formatControlBasis } from "@/lib/scenarios";
import type { UboNodeResult, UboSummary } from "@/lib/types";

interface TreeItemProps {
  node: UboNodeResult;
  edgesByTarget: Map<string, Array<{ owner_name: string; ownership_pct: string; owner_type: string }>>;
  nodesByName: Map<string, UboNodeResult>;
  depth: number;
  visited: Set<string>;
}

function OwnershipBranch({ node, edgesByTarget, nodesByName, depth, visited }: TreeItemProps) {
  const children = edgesByTarget.get(node.entity_name) ?? [];
  const nextVisited = new Set(visited);
  nextVisited.add(node.entity_name);

  return (
    <div className={depth > 0 ? "mt-2 pl-4 sm:pl-6" : ""}>
      <div
        className={`flex flex-col gap-2 rounded border p-3 sm:flex-row sm:items-center sm:justify-between ${
          node.is_ubo
            ? "border-navy-accent/40 bg-navy-tint/60"
            : node.entity_type === "applicant"
              ? "border-navy/30 bg-sheet"
              : "border-rule bg-sheet"
        }`}
      >
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 shrink-0 text-slate-ink" aria-hidden="true">
            {node.entity_type === "applicant" || node.entity_type === "legal_entity" ? (
              <Building2 className="h-4 w-4" />
            ) : node.is_ubo ? (
              <UserCheck className="h-4 w-4 text-navy-accent" />
            ) : (
              <Users className="h-4 w-4" />
            )}
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="break-words text-sm font-semibold text-navy">{node.entity_name}</span>
              {node.is_ubo ? (
                <span className="nowrap-control rounded border border-navy-accent/40 bg-sheet px-1.5 py-0.5 font-mono text-[11px] font-medium text-navy-accent">
                  UBO
                </span>
              ) : null}
            </div>
            <p className="mt-0.5 text-xs text-slate-ink">{formatControlBasis(node.control_basis)}</p>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-3 font-mono text-xs tabular-nums">
          {node.entity_type !== "applicant" ? (
            <>
              <span className="text-slate-ink">
                Effective <strong className="font-semibold text-navy">{node.effective_stake_pct}%</strong>
              </span>
              <span className="text-slate-ink">{node.effective_stake_bps} bps</span>
            </>
          ) : (
            <span className="text-slate-ink">Target 100.00%</span>
          )}
        </div>
      </div>

      {children.length > 0 && depth < 6 ? (
        <div className="mt-2 border-l border-rule-strong pl-2 sm:ml-3">
          {children.map((edge, idx) => {
            if (nextVisited.has(edge.owner_name)) return null;
            const childNode = nodesByName.get(edge.owner_name);
            if (!childNode) return null;
            return (
              <div key={`${edge.owner_name}-${idx}`} className="mt-2">
                <div className="mb-1 pl-4 font-mono text-[11px] text-slate-ink tabular-nums sm:pl-6">
                  Holds {edge.ownership_pct}% direct stake
                </div>
                <OwnershipBranch
                  node={childNode}
                  edgesByTarget={edgesByTarget}
                  nodesByName={nodesByName}
                  depth={depth + 1}
                  visited={nextVisited}
                />
              </div>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

export function UboOwnershipTree({ summary }: { summary: UboSummary }) {
  const nodesByName = new Map<string, UboNodeResult>();
  for (const n of summary.nodes) {
    nodesByName.set(n.entity_name, n);
  }

  const edgesByTarget = new Map<string, Array<{ owner_name: string; ownership_pct: string; owner_type: string }>>();
  for (const e of summary.edges) {
    const existing = edgesByTarget.get(e.target_name) ?? [];
    existing.push({ owner_name: e.owner_name, ownership_pct: e.ownership_pct, owner_type: e.owner_type });
    edgesByTarget.set(e.target_name, existing);
  }

  const root =
    nodesByName.get(summary.applicant_name) ??
    summary.nodes.find((n) => n.entity_type === "applicant");

  const diamondNodes = summary.ubos.filter((u) => u.paths.length > 1);

  return (
    <section aria-labelledby="ubo-heading" className="rounded border border-rule bg-parchment p-4 sm:p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id="ubo-heading" className="font-serif text-lg font-semibold text-navy">
          UBO ownership tree
        </h2>
        <span className="nowrap-control rounded border border-rule-strong bg-sheet px-2 py-0.5 font-mono text-xs text-slate-ink tabular-nums">
          Threshold &gt;= {summary.threshold_pct}%
        </span>
      </div>

      {summary.fallback_triggered ? (
        <div role="alert" className="mb-3 flex items-start gap-2 rounded border border-amber-warn/35 bg-amber-tint p-3 text-sm text-navy">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-warn" aria-hidden="true" />
          <p>{summary.fallback_reason}</p>
        </div>
      ) : null}

      {summary.over_allocated_nodes.length > 0 ? (
        <div role="alert" className="mb-3 flex items-start gap-2 rounded border border-burgundy/35 bg-burgundy-tint p-3 text-sm text-navy">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-burgundy" aria-hidden="true" />
          <p>
            Ownership cap exceeded for{" "}
            {summary.over_allocated_nodes
              .map((n) => `${n.target_name} (${n.allocated_pct}%)`)
              .join(", ")}
            .
          </p>
        </div>
      ) : null}

      {root ? (
        <OwnershipBranch
          node={root}
          edgesByTarget={edgesByTarget}
          nodesByName={nodesByName}
          depth={0}
          visited={new Set()}
        />
      ) : (
        <p className="text-sm text-slate-ink">No ownership edges submitted.</p>
      )}

      {diamondNodes.length > 0 ? (
        <div className="mt-4 rounded border border-rule bg-sheet p-3">
          <h3 className="text-xs font-semibold text-navy">Aggregated multi-path stakes</h3>
          <ul className="mt-2 space-y-1.5 text-xs text-slate-ink">
            {diamondNodes.map((ubo) => (
              <li key={ubo.entity_name} className="space-y-1">
                <div className="font-medium text-navy">
                  {ubo.entity_name}: <span className="font-mono tabular-nums">{ubo.effective_stake_pct}%</span>
                </div>
                {ubo.paths.map((p, idx) => (
                  <div key={idx} className="break-words font-mono text-[11px] text-slate-ink tabular-nums">
                    {p.path.join(" -> ")} ({p.edge_percentages.join("% x ")}% = {p.contribution_pct}%)
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
