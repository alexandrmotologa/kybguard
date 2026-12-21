import { ScreeningPill } from "@/components/StatusPill";
import type { SubjectScreeningResult } from "@/lib/types";

export function SanctionsMatchTable({ results }: { results: SubjectScreeningResult[] }) {
  return (
    <section aria-labelledby="sanctions-heading" className="rounded border border-rule bg-parchment p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="sanctions-heading" className="font-serif text-lg font-semibold text-navy">
          Hybrid sanctions screening
        </h2>
        <span className="nowrap-control rounded border border-rule-strong bg-sheet px-2 py-0.5 text-xs text-slate-ink">
          Synthetic evaluation watchlist
        </span>
      </div>

      {results.length === 0 ? (
        <p className="text-sm text-slate-ink">No subjects screened for this dossier.</p>
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-label="Sanctions screening results table"
          className="overflow-x-auto rounded border border-rule-strong bg-sheet focus-visible:outline-navy-accent"
        >
          <table className="w-full min-w-[540px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-rule bg-paper text-xs font-medium text-slate-ink">
                <th className="px-3 py-2.5">Subject</th>
                <th className="px-3 py-2.5">Normalized</th>
                <th className="px-3 py-2.5">Closest entry</th>
                <th className="whitespace-nowrap px-3 py-2.5 text-right">Lex / Vec / Score</th>
                <th className="whitespace-nowrap px-3 py-2.5 text-right">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule">
              {results.map((item) => {
                const top = item.top_match;
                return (
                  <tr key={`${item.subject_name}-${item.subject_role}`} className="hover:bg-paper/60">
                    <td className="px-3 py-2.5 align-top">
                      <div className="font-medium text-navy">{item.subject_name}</div>
                      <div className="text-xs text-slate-ink">{item.subject_role.replace(/_/g, " ")}</div>
                    </td>
                    <td className="px-3 py-2.5 align-top font-mono text-xs text-slate-ink">
                      {item.normalized_core || "n/a"}
                    </td>
                    <td className="px-3 py-2.5 align-top">
                      {top ? (
                        <div>
                          <div className="font-medium text-navy">{top.entity_name}</div>
                          <div className="text-xs text-slate-ink">
                            {top.program}
                            {top.country ? ` (${top.country})` : ""}
                          </div>
                        </div>
                      ) : (
                        <span className="text-xs text-slate-ink">None</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-mono text-xs tabular-nums text-navy">
                      {top ? (
                        <span>
                          {top.lexical_score.toFixed(2)} / {top.cosine_similarity.toFixed(2)} /{" "}
                          <strong className="font-semibold">{top.composite_score.toFixed(2)}</strong>
                        </span>
                      ) : (
                        "0.00"
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right align-top">
                      <ScreeningPill classification={item.classification} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
