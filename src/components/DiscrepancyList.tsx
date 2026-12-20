import { CheckCircle2 } from "lucide-react";
import { SeverityPill } from "@/components/StatusPill";
import type { DiscrepancyFinding } from "@/lib/types";

export function DiscrepancyList({ findings }: { findings: DiscrepancyFinding[] }) {
  return (
    <section aria-labelledby="discrepancy-heading" className="rounded border border-rule bg-parchment p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="discrepancy-heading" className="font-serif text-lg font-semibold text-navy">
          Registry discrepancies
        </h2>
        <span className="nowrap-control rounded border border-rule-strong bg-sheet px-2 py-0.5 font-mono text-xs text-slate-ink tabular-nums">
          {findings.length} {findings.length === 1 ? "flag" : "flags"}
        </span>
      </div>

      {findings.length === 0 ? (
        <div className="flex items-center gap-2 rounded border border-emerald-ok/25 bg-emerald-tint p-3 text-sm text-emerald-ok">
          <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Declared data matches the commercial registry extract and IBAN checks.</span>
        </div>
      ) : (
        <ul className="space-y-2.5">
          {findings.map((finding, idx) => (
            <li
              key={`${finding.code}-${idx}`}
              className="rounded border border-rule bg-sheet p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-semibold text-navy">{finding.title}</span>
                <SeverityPill severity={finding.severity} />
              </div>
              <p className="mt-1 text-xs text-slate-ink">{finding.detail}</p>
              <dl className="mt-2 grid grid-cols-1 gap-2 border-t border-rule pt-2 text-xs sm:grid-cols-2">
                <div className="min-w-0">
                  <dt className="text-slate-ink">Declared</dt>
                  <dd className="break-words font-mono text-navy">{finding.declared_value}</dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-slate-ink">Registry / rule</dt>
                  <dd className="break-words font-mono text-navy">{finding.registry_value}</dd>
                </div>
              </dl>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
