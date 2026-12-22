"use client";

import { useEffect, useState } from "react";
import { Download, Loader2, Search, Trash2 } from "lucide-react";
import { ScreeningPill } from "@/components/StatusPill";
import {
  DEFAULT_WORKSPACE,
  createWatchlistEntry,
  deleteWatchlistEntry,
  fetchAuditEventsWithTotal,
  fetchWatchlist,
  screenWatchlistAdHoc,
} from "@/lib/api";
import { formatDateTime } from "@/lib/scenarios";
import type {
  AuditEventRecord,
  SubjectScreeningResult,
  WatchlistEntityType,
  WatchlistEntry,
} from "@/lib/types";

function sortWatchlistEntries(items: WatchlistEntry[]): WatchlistEntry[] {
  return [...items].sort((a, b) => {
    if (a.is_synthetic !== b.is_synthetic) return a.is_synthetic ? 1 : -1;
    return a.entity_name.localeCompare(b.entity_name);
  });
}

export default function WatchlistPage() {
  const [watchlist, setWatchlist] = useState<WatchlistEntry[]>([]);
  const [watchlistFilter, setWatchlistFilter] = useState("");
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEventRecord[]>([]);
  const [auditTotalCount, setAuditTotalCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [query, setQuery] = useState("Ștefan Popescu");
  const [screening, setScreening] = useState(false);
  const [screenResult, setScreenResult] = useState<SubjectScreeningResult | null>(null);

  const [newName, setNewName] = useState("");
  const [newType, setNewType] = useState<WatchlistEntityType>("entity");
  const [newCountry, setNewCountry] = useState("DE");
  const [newProgram, setNewProgram] = useState("Internal Enhanced Watch");
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      fetchWatchlist(DEFAULT_WORKSPACE),
      fetchAuditEventsWithTotal(DEFAULT_WORKSPACE),
    ])
      .then(([wl, audit]) => {
        if (cancelled) return;
        setWatchlist(wl);
        setAuditEvents(audit.events);
        setAuditTotalCount(audit.totalCount);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load watchlist and audit records.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function refreshAudit() {
    void fetchAuditEventsWithTotal(DEFAULT_WORKSPACE)
      .then((audit) => {
        setAuditEvents(audit.events);
        setAuditTotalCount(audit.totalCount);
      })
      .catch(() => undefined);
  }

  async function runScreenQuery(rawQuery: string) {
    const cleaned = rawQuery.trim();
    if (cleaned.length < 2) return;
    setQuery(cleaned);
    setScreening(true);
    setError(null);
    try {
      const res = await screenWatchlistAdHoc(cleaned, DEFAULT_WORKSPACE, 8);
      setScreenResult(res);
      refreshAudit();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Screening query failed.");
    } finally {
      setScreening(false);
    }
  }

  async function handleScreen(event: React.FormEvent) {
    event.preventDefault();
    await runScreenQuery(query);
  }

  async function handleAddEntry(event: React.FormEvent) {
    event.preventDefault();
    if (newName.trim().length < 2) return;
    setAdding(true);
    setError(null);
    try {
      const created = await createWatchlistEntry({
        workspace_id: DEFAULT_WORKSPACE,
        entity_name: newName.trim(),
        entity_type: newType,
        country: newCountry.trim().toUpperCase(),
        program: newProgram.trim() || "Internal Enhanced Watch",
      });
      setWatchlist((prev) => sortWatchlistEntries([...prev, created]));
      setNewName("");
      refreshAudit();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add watchlist entry.");
    } finally {
      setAdding(false);
    }
  }

  async function handleDelete(entryId: string) {
    setError(null);
    try {
      await deleteWatchlistEntry(entryId, DEFAULT_WORKSPACE);
      setWatchlist((prev) => prev.filter((item) => item.id !== entryId));
      setPendingDeleteId(null);
      refreshAudit();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete entry.");
    }
  }

  const filteredWatchlist = watchlistFilter.trim()
    ? watchlist.filter((item) => {
        const needle = watchlistFilter.trim().toLowerCase();
        return (
          item.entity_name.toLowerCase().includes(needle) ||
          item.normalized_core.toLowerCase().includes(needle) ||
          item.program.toLowerCase().includes(needle) ||
          item.country.toLowerCase().includes(needle)
        );
      })
    : watchlist;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 border-b border-rule pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1
            className="font-serif font-semibold tracking-tight text-navy"
            style={{ fontSize: "clamp(1.65rem, 2.5vw, 2.25rem)", lineHeight: 1.15 }}
          >
            Watchlist screener and audit ledger
          </h1>
          <p className="mt-1 text-sm text-slate-ink">
            Test European diacritic normalization, manage custom entries, and export compliance audit logs.
          </p>
        </div>
        <a
          href={`/api/audit/export/csv?workspace_id=${encodeURIComponent(DEFAULT_WORKSPACE)}`}
          className="nowrap-control inline-flex items-center gap-1.5 rounded border border-rule-strong bg-sheet px-3 py-1.5 text-sm font-medium text-navy hover:border-navy"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Export audit CSV</span>
        </a>
      </header>

      {error ? (
        <div role="alert" className="rounded border border-burgundy/35 bg-burgundy-tint p-3 text-sm text-burgundy">
          {error}
        </div>
      ) : null}

      <section className="rounded border border-rule bg-parchment p-4 sm:p-5">
        <h2 className="font-serif text-lg font-semibold text-navy">Hybrid name screener</h2>
        <form onSubmit={handleScreen} className="mt-3 flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-ink" aria-hidden="true" />
            <input
              type="text"
              aria-label="Entity or person name to screen"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Try: Ștefan Popescu, Hans Müller, or Nordstern AG"
              className="w-full rounded border border-rule-strong bg-sheet py-2 pl-9 pr-3 text-sm text-navy"
            />
          </div>
          <button
            type="submit"
            disabled={screening}
            className="nowrap-control inline-flex items-center justify-center gap-1.5 rounded border border-navy bg-navy px-4 py-2 text-sm font-medium text-paper disabled:opacity-60"
          >
            {screening ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            <span>Run screening</span>
          </button>
        </form>

        {screenResult ? (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded border border-rule bg-sheet p-3 text-xs">
              <div>
                <span className="text-slate-ink">Normalized full: </span>
                <span className="font-mono text-navy">{screenResult.normalized_full}</span>
              </div>
              <div>
                <span className="text-slate-ink">Core: </span>
                <span className="font-mono text-navy">{screenResult.normalized_core}</span>
              </div>
              <div>
                <span className="text-slate-ink">Phonetic: </span>
                <span className="font-mono text-navy">{screenResult.phonetic_tokens.join(", ") || "none"}</span>
              </div>
              <div className="sm:ml-auto">
                <ScreeningPill classification={screenResult.classification} />
              </div>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-label="Hybrid screening score breakdown table"
              className="overflow-x-auto rounded border border-rule-strong bg-sheet focus-visible:outline-navy-accent"
            >
              <table className="w-full min-w-[600px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-rule bg-paper font-medium text-slate-ink">
                    <th className="px-3 py-2">Watchlist entry</th>
                    <th className="px-3 py-2">Normalized core</th>
                    <th className="px-3 py-2 text-right">JW</th>
                    <th className="px-3 py-2 text-right">Jaccard</th>
                    <th className="px-3 py-2 text-right">Cosine</th>
                    <th className="px-3 py-2 text-right">Composite</th>
                    <th className="px-3 py-2 text-right">Classification</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {screenResult.candidates.map((cand) => (
                    <tr key={cand.watchlist_id}>
                      <td className="px-3 py-2">
                        <div className="font-medium text-navy">{cand.entity_name}</div>
                        <div className="text-[11px] text-slate-ink">{cand.program}</div>
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-ink">{cand.normalized_core}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">{cand.jaro_winkler.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">{cand.token_jaccard.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums">{cand.cosine_similarity.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right font-mono font-semibold tabular-nums text-navy">
                        {cand.composite_score.toFixed(2)}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <ScreeningPill classification={cand.classification} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </section>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <section className="space-y-4 rounded border border-rule bg-parchment p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-serif text-lg font-semibold text-navy">Watchlist entries</h2>
            <span className="font-mono text-xs text-slate-ink tabular-nums">
              {filteredWatchlist.length === watchlist.length
                ? `${watchlist.length} total`
                : `${filteredWatchlist.length} of ${watchlist.length}`}
            </span>
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-ink" aria-hidden="true" />
            <input
              type="search"
              aria-label="Filter watchlist entries"
              value={watchlistFilter}
              onChange={(e) => setWatchlistFilter(e.target.value)}
              placeholder="Filter watchlist by name, program, or country"
              className="w-full rounded border border-rule-strong bg-sheet py-1.5 pl-8 pr-3 text-xs text-navy"
            />
          </div>

          <form onSubmit={handleAddEntry} className="grid grid-cols-1 gap-2 rounded border border-rule bg-sheet p-3 sm:grid-cols-[minmax(0,1fr)_110px_70px_auto]">
            <input
              aria-label="Custom watchlist entity name"
              required
              minLength={2}
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Add custom entity or person"
              className="rounded border border-rule-strong bg-paper px-2.5 py-1.5 text-xs text-navy"
            />
            <select
              aria-label="Watchlist entity type"
              value={newType}
              onChange={(e) => setNewType(e.target.value as WatchlistEntityType)}
              className="rounded border border-rule-strong bg-paper px-2 py-1.5 text-xs text-navy"
            >
              <option value="entity">Entity</option>
              <option value="individual">Individual</option>
              <option value="pep">PEP</option>
            </select>
            <input
              aria-label="Watchlist ISO-2 country"
              maxLength={2}
              value={newCountry}
              onChange={(e) => setNewCountry(e.target.value.toUpperCase())}
              placeholder="ISO"
              className="rounded border border-rule-strong bg-paper px-2 py-1.5 font-mono text-xs text-navy"
            />
            <button
              type="submit"
              disabled={adding}
              className="nowrap-control rounded border border-navy bg-navy px-3 py-1.5 text-xs font-medium text-paper disabled:opacity-60"
            >
              Add entry
            </button>
            <input
              aria-label="Watchlist program label"
              value={newProgram}
              onChange={(e) => setNewProgram(e.target.value)}
              placeholder="Program / source note"
              className="rounded border border-rule-strong bg-paper px-2.5 py-1.5 text-xs text-navy sm:col-span-4"
            />
          </form>

          {loading ? (
            <p className="text-xs text-slate-ink">Loading watchlist...</p>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-label="Watchlist entries table"
              className="max-h-[420px] overflow-auto rounded border border-rule-strong bg-sheet focus-visible:outline-navy-accent"
            >
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="sticky top-0 border-b border-rule bg-paper font-medium text-slate-ink">
                    <th className="px-3 py-2">Name</th>
                    <th className="px-3 py-2">Type</th>
                    <th className="px-3 py-2">Source</th>
                    <th className="px-3 py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {filteredWatchlist.map((item) => (
                    <tr key={item.id}>
                      <td className="px-3 py-2">
                        <div className="font-medium text-navy">{item.entity_name}</div>
                        <div className="text-[11px] text-slate-ink">
                          {item.program}
                          {item.country ? ` (${item.country})` : ""}
                        </div>
                      </td>
                      <td className="px-3 py-2 font-mono uppercase text-slate-ink">{item.entity_type}</td>
                      <td className="px-3 py-2">
                        <span className="nowrap-control rounded border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] text-slate-ink">
                          {item.is_synthetic ? "SYNTHETIC" : "CUSTOM"}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right">
                        <div className="inline-flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => void runScreenQuery(item.entity_name)}
                            aria-label={`Test ${item.entity_name} in screener`}
                            title="Test in screener"
                            className="nowrap-control inline-flex items-center rounded border border-rule p-1 text-slate-ink hover:border-navy hover:text-navy"
                          >
                            <Search className="h-3.5 w-3.5" aria-hidden="true" />
                          </button>
                          {item.is_synthetic ? (
                            <span className="nowrap-control px-1 text-[11px] text-slate-ink">Protected</span>
                          ) : pendingDeleteId === item.id ? (
                            <>
                              <button
                                type="button"
                                onClick={() => void handleDelete(item.id)}
                                className="nowrap-control rounded border border-burgundy bg-burgundy px-2 py-0.5 text-[11px] font-medium text-paper"
                              >
                                Confirm
                              </button>
                              <button
                                type="button"
                                onClick={() => setPendingDeleteId(null)}
                                className="nowrap-control rounded border border-rule bg-paper px-2 py-0.5 text-[11px] text-slate-ink hover:text-navy"
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setPendingDeleteId(item.id)}
                              aria-label={`Delete ${item.entity_name}`}
                              className="nowrap-control inline-flex items-center rounded border border-rule p-1 text-slate-ink hover:border-burgundy hover:text-burgundy"
                            >
                              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {filteredWatchlist.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="px-3 py-4 text-center text-xs text-slate-ink">
                        No watchlist entries match this filter.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="space-y-4 rounded border border-rule bg-parchment p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-serif text-lg font-semibold text-navy">Compliance audit ledger</h2>
            <span className="font-mono text-xs text-slate-ink tabular-nums">
              {auditTotalCount !== null && auditTotalCount > auditEvents.length
                ? `Showing ${auditEvents.length} of ${auditTotalCount} events`
                : `${auditEvents.length} events`}
            </span>
          </div>

          {loading ? (
            <p className="text-xs text-slate-ink">Loading audit log...</p>
          ) : auditEvents.length === 0 ? (
            <p className="text-sm text-slate-ink">No audit events recorded yet.</p>
          ) : (
            <ul className="max-h-[500px] space-y-2 overflow-y-auto">
              {auditEvents.map((ev) => (
                <li key={ev.id} className="rounded border border-rule bg-sheet p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-medium text-navy">{ev.event_type}</span>
                    <span className="text-[11px] text-slate-ink">{formatDateTime(ev.created_at)}</span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-ink">
                    <span>Actor: {ev.actor}</span>
                    {ev.dossier_id ? <span className="font-mono">Dossier: {ev.dossier_id}</span> : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
