"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Download, Loader2, Printer, RefreshCw, Search } from "lucide-react";
import { CompliancePassport } from "@/components/CompliancePassport";
import { DecisionGate } from "@/components/DecisionGate";
import { DiscrepancyList } from "@/components/DiscrepancyList";
import { SanctionsMatchTable } from "@/components/SanctionsMatchTable";
import { StatusPill, TierPill } from "@/components/StatusPill";
import { UboOwnershipTree } from "@/components/UboOwnershipTree";
import {
  DEFAULT_WORKSPACE,
  fetchDossiers,
  fetchOverview,
  fetchWebhooks,
  rescreenDossier,
  seedWorkspace,
} from "@/lib/api";
import { formatDateTime } from "@/lib/scenarios";
import type { DossierRecord, OverviewStats, WebhookDispatchRecord } from "@/lib/types";

const STATUS_FILTERS = [
  { value: "", label: "All" },
  { value: "escalated_hold", label: "Escalated" },
  { value: "hitl_review", label: "HITL" },
  { value: "cleared", label: "Cleared" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];

export default function ComplianceDeskPage() {
  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [dossiers, setDossiers] = useState<DossierRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [webhooks, setWebhooks] = useState<WebhookDispatchRecord[]>([]);

  const [statusFilter, setStatusFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [seeding, setSeeding] = useState(false);
  const [rescreening, setRescreening] = useState(false);
  const [rescreenNotice, setRescreenNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);

  function selectDossier(id: string) {
    setSelectedId(id);
    setRescreenNotice(null);
    const url = new URL(window.location.href);
    url.searchParams.set("dossier", id);
    window.history.replaceState(null, "", url.toString());
  }

  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams(window.location.search);
    const idFromUrl = params.get("dossier");
    Promise.all([
      fetchOverview(DEFAULT_WORKSPACE),
      fetchDossiers(DEFAULT_WORKSPACE, {
        status: statusFilter || undefined,
        q: searchQuery || undefined,
      }),
    ])
      .then(([ov, list]) => {
        if (cancelled) return;
        setOverview(ov);
        setDossiers(list);
        setError(null);
        setSelectedId((current) => {
          const target = idFromUrl ?? current;
          if (target && list.some((d) => d.dossier_id === target)) return target;
          return list[0]?.dossier_id ?? null;
        });
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load compliance dossiers.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [statusFilter, searchQuery, refreshTick]);

  const selected = dossiers.find((d) => d.dossier_id === selectedId) ?? null;

  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    fetchWebhooks(selectedId, DEFAULT_WORKSPACE)
      .then((rows) => {
        if (!cancelled) setWebhooks(rows);
      })
      .catch(() => {
        if (!cancelled) setWebhooks([]);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  async function handleSeed() {
    setSeeding(true);
    setError(null);
    try {
      await seedWorkspace(DEFAULT_WORKSPACE);
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluation dossiers.");
    } finally {
      setSeeding(false);
    }
  }

  function handleDossierUpdated(updated: DossierRecord) {
    setDossiers((prev) => prev.map((d) => (d.dossier_id === updated.dossier_id ? updated : d)));
    void fetchOverview(DEFAULT_WORKSPACE).then(setOverview).catch(() => undefined);
  }

  async function handleRescreen() {
    if (!selected) return;
    setRescreening(true);
    setRescreenNotice(null);
    setError(null);
    const prevScore = selected.risk_score;
    const prevStatus = selected.status;
    try {
      const updated = await rescreenDossier(selected.dossier_id, DEFAULT_WORKSPACE);
      handleDossierUpdated(updated);
      if (updated.risk_score !== prevScore || updated.status !== prevStatus) {
        setRescreenNotice(
          `Re-screened against current watchlist: risk score ${prevScore} to ${updated.risk_score}, status ${prevStatus} to ${updated.status}.`,
        );
      } else {
        setRescreenNotice(
          `Re-screened against current watchlist: risk score (${updated.risk_score}/100) and status (${updated.status}) unchanged.`,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to re-screen dossier.");
    } finally {
      setRescreening(false);
    }
  }

  function handleWebhookRecorded(record: WebhookDispatchRecord) {
    setWebhooks((prev) => [record, ...prev]);
  }

  return (
    <div className="space-y-6">
      <div className="no-print flex flex-col gap-4 border-b border-rule pb-5 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1
            className="font-serif font-semibold tracking-tight text-navy"
            style={{ fontSize: "clamp(1.65rem, 2.5vw, 2.25rem)", lineHeight: 1.15 }}
          >
            Compliance triage desk
          </h1>
          <p className="mt-1 text-sm text-slate-ink">
            Multi-layer UBO resolution, European diacritic-safe sanctions screening, and officer sign-off.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={`/api/dossiers/export/csv?workspace_id=${encodeURIComponent(DEFAULT_WORKSPACE)}`}
            className="nowrap-control inline-flex items-center gap-1.5 rounded border border-rule-strong bg-sheet px-3 py-1.5 text-sm font-medium text-navy transition-colors hover:border-navy hover:bg-parchment"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Export CSV</span>
          </a>
          {selected ? (
            <button
              type="button"
              onClick={() => window.print()}
              className="nowrap-control inline-flex items-center gap-1.5 rounded border border-rule-strong bg-sheet px-3 py-1.5 text-sm font-medium text-navy transition-colors hover:border-navy hover:bg-parchment"
            >
              <Printer className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Print A4 passport</span>
            </button>
          ) : null}
          <Link
            href="/intake"
            className="nowrap-control inline-flex items-center rounded border border-navy bg-navy px-3.5 py-1.5 text-sm font-medium text-paper transition-colors hover:bg-navy-accent"
          >
            New onboarding
          </Link>
        </div>
      </div>

      {overview ? (
        <dl className="no-print flex flex-wrap items-center gap-x-8 gap-y-3 border-b border-rule pb-4 text-sm">
          <div>
            <dt className="text-xs text-slate-ink">Active dossiers</dt>
            <dd className="font-mono text-lg font-semibold text-navy tabular-nums">{overview.total_dossiers}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-ink">High risk</dt>
            <dd className="font-mono text-lg font-semibold text-burgundy tabular-nums">{overview.by_tier.HIGH}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-ink">HITL review</dt>
            <dd className="font-mono text-lg font-semibold text-amber-warn tabular-nums">{overview.by_status.hitl_review}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-ink">Sanctions alerts</dt>
            <dd className="font-mono text-lg font-semibold text-navy tabular-nums">{overview.sanctions_alert_dossiers}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-ink">Watchlist entries</dt>
            <dd className="font-mono text-lg font-semibold text-navy tabular-nums">{overview.watchlist_count}</dd>
          </div>
          <div className="sm:ml-auto">
            <dt className="text-xs text-slate-ink">Storage</dt>
            <dd className="font-mono text-xs font-medium uppercase text-slate-ink">
              {overview.storage_backend}
              {overview.is_ephemeral ? " (ephemeral)" : ""}
            </dd>
          </div>
        </dl>
      ) : null}

      {overview?.is_ephemeral ? (
        <div role="status" className="no-print rounded border border-amber-warn/35 bg-amber-tint px-3 py-2 text-xs text-navy">
          Running on ephemeral serverless SQLite storage. Changes may reset on cold starts until Postgres credentials are configured.
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="no-print rounded border border-burgundy/35 bg-burgundy-tint p-3 text-sm text-burgundy">
          {error}
        </div>
      ) : null}

      {loading ? (
        <div className="no-print flex items-center gap-2 py-12 text-sm text-slate-ink">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          <span>Loading compliance dossiers...</span>
        </div>
      ) : dossiers.length === 0 ? (
        <div className="no-print rounded border border-rule bg-parchment p-8 text-center">
          <h2 className="font-serif text-lg font-semibold text-navy">No dossiers match this filter</h2>
          <p className="mt-1 text-sm text-slate-ink">
            Reset filters, load the European evaluation dossiers, or submit a new corporate application.
          </p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <button
              type="button"
              onClick={() => {
                setStatusFilter("");
                setSearchQuery("");
              }}
              className="nowrap-control rounded border border-rule-strong bg-sheet px-3 py-1.5 text-sm font-medium text-navy hover:border-navy"
            >
              Reset filters
            </button>
            <button
              type="button"
              onClick={handleSeed}
              disabled={seeding}
              className="nowrap-control inline-flex items-center gap-1.5 rounded border border-navy bg-navy px-3 py-1.5 text-sm font-medium text-paper disabled:opacity-60"
            >
              {seeding ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
              <span>Load demo dossiers</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
          <aside className="no-print space-y-3" aria-label="Dossier queue">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-ink" aria-hidden="true" />
              <input
                type="search"
                aria-label="Search dossiers by name, ID, or country"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search company, ID, or ISO-2"
                className="w-full rounded border border-rule-strong bg-sheet py-2 pl-9 pr-3 text-sm text-navy placeholder:text-slate-ink/60"
              />
            </div>

            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
              {STATUS_FILTERS.map((f) => {
                const active = statusFilter === f.value;
                return (
                  <button
                    key={f.value || "all"}
                    type="button"
                    onClick={() => setStatusFilter(f.value)}
                    className={`nowrap-control rounded border px-2.5 py-1 text-xs font-medium transition-colors ${
                      active
                        ? "border-navy bg-navy text-paper"
                        : "border-rule bg-sheet text-slate-ink hover:border-rule-strong hover:text-navy"
                    }`}
                  >
                    {f.label}
                  </button>
                );
              })}
            </div>

            <ul className="space-y-2">
              {dossiers.map((dossier) => {
                const isSelected = dossier.dossier_id === selectedId;
                return (
                  <li key={dossier.dossier_id}>
                    <button
                      type="button"
                      onClick={() => selectDossier(dossier.dossier_id)}
                      aria-current={isSelected ? "true" : undefined}
                      className={`w-full rounded border p-3 text-left transition-colors ${
                        isSelected
                          ? "border-navy bg-sheet"
                          : "border-rule bg-parchment/70 hover:border-rule-strong hover:bg-sheet"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="min-w-0 break-words text-sm font-semibold text-navy">
                          {dossier.company_name}
                        </span>
                        <span className="nowrap-control font-mono text-[11px] text-slate-ink tabular-nums">
                          {dossier.jurisdiction}
                        </span>
                      </div>
                      <div className="mt-1 font-mono text-[11px] text-slate-ink tabular-nums">
                        {dossier.dossier_id} | {dossier.registration_id}
                      </div>
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        <StatusPill status={dossier.status} />
                        <TierPill tier={dossier.risk_tier} score={dossier.risk_score} />
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          </aside>

          <div className="min-w-0 space-y-5">
            {selected ? (
              <>
                <article className="no-print space-y-5">
                  <header className="rounded border border-rule bg-sheet p-5">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0">
                        <h2 className="break-words font-serif text-2xl font-semibold text-navy">
                          {selected.company_name}
                        </h2>
                        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs text-slate-ink tabular-nums">
                          <span>{selected.dossier_id}</span>
                          <span>Reg: {selected.registration_id}</span>
                          <span>Jurisdiction: {selected.jurisdiction}</span>
                          <span>IBAN: {selected.iban || "Omitted"}</span>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusPill status={selected.status} />
                        <TierPill tier={selected.risk_tier} score={selected.risk_score} />
                        <button
                          type="button"
                          onClick={handleRescreen}
                          disabled={rescreening}
                          className="nowrap-control inline-flex items-center gap-1.5 rounded border border-rule-strong bg-paper px-2.5 py-1 text-xs font-medium text-navy transition-colors hover:border-navy hover:bg-parchment disabled:opacity-60"
                        >
                          {rescreening ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                          ) : (
                            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          <span>Re-screen</span>
                        </button>
                      </div>
                    </div>

                    {rescreenNotice ? (
                      <div
                        role="status"
                        className="mt-3 rounded border border-navy/25 bg-paper px-3 py-2 text-xs text-navy"
                      >
                        {rescreenNotice}
                      </div>
                    ) : null}

                    <div className="mt-4 border-t border-rule pt-4">
                      <h3 className="text-sm font-semibold text-navy">{selected.compliance_memo.headline}</h3>
                      <p className="mt-1.5 max-w-[75ch] text-sm leading-relaxed text-slate-ink">
                        {selected.compliance_memo.summary}
                      </p>
                      <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div className="rounded border border-rule bg-paper p-3">
                          <h4 className="text-xs font-semibold text-navy">Risk factors</h4>
                          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-slate-ink">
                            {selected.compliance_memo.key_risk_factors.map((f, idx) => (
                              <li key={idx}>{f}</li>
                            ))}
                          </ul>
                        </div>
                        <div className="rounded border border-rule bg-paper p-3">
                          <h4 className="text-xs font-semibold text-navy">Recommended checks</h4>
                          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-slate-ink">
                            {selected.compliance_memo.recommended_checks.map((c, idx) => (
                              <li key={idx}>{c}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                      <p className="mt-2 text-xs text-slate-ink">
                        {selected.compliance_memo.confidence_note} (Source: {selected.compliance_memo.source})
                        {selected.reviewer_name
                          ? ` | Last sign-off: ${selected.reviewer_name} on ${formatDateTime(selected.decided_at)}`
                          : ""}
                      </p>
                    </div>
                  </header>

                  <UboOwnershipTree summary={selected.ubo_summary} />

                  <SanctionsMatchTable results={selected.screening_results} />
                  <DiscrepancyList findings={selected.discrepancies} />

                  <DecisionGate
                    key={selected.dossier_id}
                    dossier={selected}
                    webhooks={webhooks}
                    onDossierUpdated={handleDossierUpdated}
                    onWebhookRecorded={handleWebhookRecorded}
                  />
                </article>

                <CompliancePassport dossier={selected} />
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
