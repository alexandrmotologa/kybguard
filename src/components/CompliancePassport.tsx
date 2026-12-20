import { formatControlBasis, formatDateTime, formatStatusLabel } from "@/lib/scenarios";
import type { DossierRecord } from "@/lib/types";

export function CompliancePassport({ dossier }: { dossier: DossierRecord }) {
  return (
    <article
      aria-label="A4 KYB Compliance Passport"
      className="print-only-passport hidden rounded border border-rule-strong bg-sheet p-8 text-navy"
    >
      <header className="border-b border-navy pb-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="font-serif text-2xl font-bold text-navy">KYB Compliance Passport</h1>
            <p className="mt-1 text-sm text-slate-ink">{dossier.company_name}</p>
          </div>
          <div className="text-right font-mono text-xs tabular-nums">
            <div className="font-semibold">{dossier.dossier_id}</div>
            <div>Tier: {dossier.risk_tier} ({dossier.risk_score}/100)</div>
            <div>Status: {formatStatusLabel(dossier.status)}</div>
          </div>
        </div>
      </header>

      <section className="mt-5 grid grid-cols-2 gap-4 text-xs">
        <div>
          <div className="font-semibold text-navy">Registration ID</div>
          <div className="font-mono">{dossier.registration_id}</div>
        </div>
        <div>
          <div className="font-semibold text-navy">Jurisdiction</div>
          <div className="font-mono">{dossier.jurisdiction}</div>
        </div>
        <div>
          <div className="font-semibold text-navy">Settlement IBAN</div>
          <div className="font-mono">{dossier.iban || "Not provided"}</div>
        </div>
        <div>
          <div className="font-semibold text-navy">Registered address</div>
          <div>{dossier.registry_payload.address || dossier.declared_payload.address || "Not provided"}</div>
        </div>
      </section>

      <section className="mt-6">
        <h2 className="border-b border-rule pb-1 font-serif text-base font-semibold">Beneficial owners (UBO)</h2>
        <table className="mt-2 w-full border-collapse text-xs">
          <thead>
            <tr className="border-b border-rule text-left text-slate-ink">
              <th className="py-1.5">Name</th>
              <th className="py-1.5">Basis</th>
              <th className="py-1.5 text-right">Effective stake</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {dossier.ubo_summary.ubos.map((u) => (
              <tr key={u.entity_name}>
                <td className="py-1.5 font-medium">{u.entity_name}</td>
                <td className="py-1.5">{formatControlBasis(u.control_basis)}</td>
                <td className="py-1.5 text-right font-mono tabular-nums">{u.effective_stake_pct}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="mt-6">
        <h2 className="border-b border-rule pb-1 font-serif text-base font-semibold">Compliance summary</h2>
        <p className="mt-2 text-xs leading-relaxed text-navy">{dossier.compliance_memo.summary}</p>
        <p className="mt-1 text-[11px] text-slate-ink">{dossier.compliance_memo.confidence_note}</p>
      </section>

      <section className="mt-6">
        <h2 className="border-b border-rule pb-1 font-serif text-base font-semibold">Discrepancies ({dossier.discrepancies.length})</h2>
        {dossier.discrepancies.length === 0 ? (
          <p className="mt-2 text-xs text-slate-ink">None detected.</p>
        ) : (
          <ul className="mt-2 list-disc space-y-1 pl-4 text-xs">
            {dossier.discrepancies.map((d, idx) => (
              <li key={idx}>
                {d.title} ({d.severity}): {d.detail}
              </li>
            ))}
          </ul>
        )}
      </section>

      <footer className="mt-8 border-t border-rule pt-4 text-xs">
        <div className="grid grid-cols-2 gap-4">
          <div>
            <div className="font-semibold">Reviewer</div>
            <div>{dossier.reviewer_name ?? "Pending officer sign-off"}</div>
          </div>
          <div>
            <div className="font-semibold">Decision timestamp</div>
            <div>{formatDateTime(dossier.decided_at)}</div>
          </div>
        </div>
        {dossier.decision_note ? <p className="mt-2 text-slate-ink">Rationale: {dossier.decision_note}</p> : null}
      </footer>
    </article>
  );
}
