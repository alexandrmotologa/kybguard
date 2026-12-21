"use client";

import { useState } from "react";
import { Check, Copy, Loader2, Send } from "lucide-react";
import { dispatchWebhook, submitDecision } from "@/lib/api";
import { formatDateTime, formatStatusLabel } from "@/lib/scenarios";
import type { DecisionAction, DossierRecord, WebhookDispatchRecord } from "@/lib/types";

interface DecisionGateProps {
  dossier: DossierRecord;
  webhooks: WebhookDispatchRecord[];
  onDossierUpdated: (updated: DossierRecord) => void;
  onWebhookRecorded: (record: WebhookDispatchRecord) => void;
}

function initialDecisionForStatus(status: DossierRecord["status"]): DecisionAction {
  if (status === "approved" || status === "rejected" || status === "escalated_hold") {
    return status;
  }
  if (status === "cleared") {
    return "approved";
  }
  return "hitl_review";
}

export function DecisionGate({
  dossier,
  webhooks,
  onDossierUpdated,
  onWebhookRecorded,
}: DecisionGateProps) {
  const [decision, setDecision] = useState<DecisionAction>(() => initialDecisionForStatus(dossier.status));
  const [reviewerName, setReviewerName] = useState(dossier.reviewer_name ?? "");
  const [decisionNote, setDecisionNote] = useState(dossier.decision_note ?? "");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const [webhookUrl, setWebhookUrl] = useState("");
  const [webhookEvent, setWebhookEvent] = useState("kyb.dossier.escalated");
  const [sendingWebhook, setSendingWebhook] = useState(false);
  const [webhookFeedback, setWebhookFeedback] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const isOverride = Boolean(dossier.decided_at && (dossier.status === "approved" || dossier.status === "rejected"));

  async function handleDecisionSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFeedback(null);
    if (reviewerName.trim().length < 2) {
      setFeedback({ kind: "error", text: "Enter the compliance officer name (at least 2 characters)." });
      return;
    }
    if (decisionNote.trim().length < 10) {
      setFeedback({ kind: "error", text: "Provide a decision rationale of at least 10 characters." });
      return;
    }
    setSaving(true);
    try {
      const updated = await submitDecision(dossier.dossier_id, {
        workspace_id: dossier.workspace_id,
        decision,
        reviewer_name: reviewerName.trim(),
        decision_note: decisionNote.trim(),
      });
      onDossierUpdated(updated);
      setFeedback({ kind: "ok", text: `Decision saved as ${formatStatusLabel(updated.status)}.` });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to save compliance decision.",
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleWebhookSubmit(event: React.FormEvent) {
    event.preventDefault();
    setWebhookFeedback(null);
    if (!webhookUrl.trim()) {
      setWebhookFeedback({ kind: "error", text: "Enter an HTTPS n8n webhook URL." });
      return;
    }
    setSendingWebhook(true);
    try {
      const record = await dispatchWebhook(dossier.dossier_id, {
        workspace_id: dossier.workspace_id,
        target_url: webhookUrl.trim(),
        event_type: webhookEvent,
      });
      onWebhookRecorded(record);
      if (record.status === "delivered") {
        setWebhookFeedback({ kind: "ok", text: `Signed payload delivered (HTTP ${record.http_status}).` });
      } else {
        setWebhookFeedback({
          kind: "error",
          text: `${record.status === "blocked" ? "Blocked by policy" : "Delivery failed"}: ${record.error_message ?? "Unknown error"}`,
        });
      }
    } catch (err) {
      setWebhookFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Webhook dispatch failed.",
      });
    } finally {
      setSendingWebhook(false);
    }
  }

  async function handleCopySignature(id: string, signature: string) {
    try {
      await navigator.clipboard.writeText(signature);
      setCopiedId(id);
      setTimeout(() => setCopiedId((curr) => (curr === id ? null : curr)), 1600);
    } catch {
      // Clipboard unavailable in restricted context
    }
  }

  return (
    <div className="no-print grid grid-cols-1 gap-4 lg:grid-cols-2">
      <section aria-labelledby="decision-gate-heading" className="rounded border border-rule bg-parchment p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="decision-gate-heading" className="font-serif text-lg font-semibold text-navy">
            Officer sign-off
          </h2>
          {isOverride ? (
            <span className="nowrap-control rounded border border-amber-warn/35 bg-amber-tint px-2 py-0.5 text-[11px] font-medium text-amber-warn">
              Overrides {formatStatusLabel(dossier.status)}
            </span>
          ) : null}
        </div>

        <form onSubmit={handleDecisionSubmit} className="mt-3 space-y-3">
          <div>
            <label htmlFor="decision-action" className="block text-xs font-medium text-navy">
              Decision outcome
            </label>
            <select
              id="decision-action"
              value={decision}
              onChange={(e) => setDecision(e.target.value as DecisionAction)}
              className="mt-1 w-full rounded border border-rule-strong bg-sheet px-3 py-2 text-sm text-navy"
            >
              <option value="approved">Approve onboarding</option>
              <option value="hitl_review">Keep in HITL review</option>
              <option value="escalated_hold">Place escalated hold</option>
              <option value="rejected">Reject application</option>
            </select>
          </div>

          <div>
            <label htmlFor="reviewer-name" className="block text-xs font-medium text-navy">
              Compliance officer name
            </label>
            <input
              id="reviewer-name"
              type="text"
              required
              minLength={2}
              value={reviewerName}
              onChange={(e) => setReviewerName(e.target.value)}
              placeholder="Elena Dumitru"
              className="mt-1 w-full rounded border border-rule-strong bg-sheet px-3 py-2 text-sm text-navy placeholder:text-slate-ink/60"
            />
          </div>

          <div>
            <label htmlFor="decision-note" className="block text-xs font-medium text-navy">
              Audit rationale (minimum 10 characters)
            </label>
            <textarea
              id="decision-note"
              required
              minLength={10}
              rows={3}
              value={decisionNote}
              onChange={(e) => setDecisionNote(e.target.value)}
              placeholder="Document supporting registry checks, UBO verification, or watchlist disposition."
              className="mt-1 w-full rounded border border-rule-strong bg-sheet px-3 py-2 text-sm text-navy placeholder:text-slate-ink/60"
            />
          </div>

          {feedback ? (
            <p
              role={feedback.kind === "error" ? "alert" : "status"}
              className={`rounded border px-3 py-2 text-xs ${
                feedback.kind === "ok"
                  ? "border-emerald-ok/30 bg-emerald-tint text-emerald-ok"
                  : "border-burgundy/30 bg-burgundy-tint text-burgundy"
              }`}
            >
              {feedback.text}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={saving}
            className="nowrap-control inline-flex items-center gap-2 rounded border border-navy bg-navy px-4 py-2 text-sm font-medium text-paper transition-colors hover:bg-navy-accent disabled:opacity-60"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            <span>{isOverride ? "Update recorded decision" : "Record decision"}</span>
          </button>
        </form>
      </section>

      <section aria-labelledby="webhook-heading" className="rounded border border-rule bg-parchment p-4 sm:p-5">
        <h2 id="webhook-heading" className="font-serif text-lg font-semibold text-navy">
          n8n webhook dispatch
        </h2>

        <form onSubmit={handleWebhookSubmit} className="mt-3 space-y-3">
          <div>
            <label htmlFor="webhook-url" className="block text-xs font-medium text-navy">
              HTTPS endpoint URL
            </label>
            <input
              id="webhook-url"
              type="url"
              required
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              placeholder="https://n8n.example.com/webhook/kyb-escalation"
              className="mt-1 w-full rounded border border-rule-strong bg-sheet px-3 py-2 font-mono text-xs text-navy placeholder:text-slate-ink/60"
            />
          </div>

          <div>
            <label htmlFor="webhook-event" className="block text-xs font-medium text-navy">
              Event type
            </label>
            <select
              id="webhook-event"
              value={webhookEvent}
              onChange={(e) => setWebhookEvent(e.target.value)}
              className="mt-1 w-full rounded border border-rule-strong bg-sheet px-3 py-2 text-sm text-navy"
            >
              <option value="kyb.dossier.escalated">kyb.dossier.escalated</option>
              <option value="kyb.dossier.approved">kyb.dossier.approved</option>
              <option value="kyb.dossier.rejected">kyb.dossier.rejected</option>
            </select>
          </div>

          {webhookFeedback ? (
            <p
              role={webhookFeedback.kind === "error" ? "alert" : "status"}
              className={`rounded border px-3 py-2 text-xs ${
                webhookFeedback.kind === "ok"
                  ? "border-emerald-ok/30 bg-emerald-tint text-emerald-ok"
                  : "border-burgundy/30 bg-burgundy-tint text-burgundy"
              }`}
            >
              {webhookFeedback.text}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={sendingWebhook}
            className="nowrap-control inline-flex items-center gap-2 rounded border border-rule-strong bg-sheet px-4 py-2 text-sm font-medium text-navy transition-colors hover:border-navy hover:bg-paper disabled:opacity-60"
          >
            {sendingWebhook ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>Send signed webhook</span>
          </button>
        </form>

        {webhooks.length > 0 ? (
          <div className="mt-4 border-t border-rule pt-3">
            <h3 className="text-xs font-semibold text-navy">Recent deliveries</h3>
            <ul className="mt-2 max-h-44 space-y-1.5 overflow-y-auto text-xs" tabIndex={0} role="region" aria-label="Webhook delivery history">
              {webhooks.map((wh) => (
                <li key={wh.id} className="rounded border border-rule bg-sheet p-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                      <span className="font-semibold text-navy">{wh.status}</span>
                      {wh.http_status ? <span className="text-slate-ink">HTTP {wh.http_status}</span> : null}
                      <span className="text-slate-ink">{wh.event_type}</span>
                    </div>
                    <span className="text-[11px] text-slate-ink">{formatDateTime(wh.created_at)}</span>
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[11px] text-slate-ink">{wh.target_url}</div>
                  {wh.signature ? (
                    <div className="mt-1 flex items-center justify-between gap-2 border-t border-rule pt-1 font-mono text-[10px] text-slate-ink">
                      <span className="truncate">{wh.signature.slice(0, 26)}...</span>
                      <button
                        type="button"
                        onClick={() => handleCopySignature(wh.id, wh.signature)}
                        className="nowrap-control inline-flex items-center gap-1 rounded border border-rule px-1.5 py-0.5 text-[10px] text-navy hover:border-navy"
                        aria-label={`Copy HMAC signature for ${wh.event_type}`}
                      >
                        {copiedId === wh.id ? (
                          <Check className="h-3 w-3 text-emerald-ok" aria-hidden="true" />
                        ) : (
                          <Copy className="h-3 w-3" aria-hidden="true" />
                        )}
                        <span>{copiedId === wh.id ? "Copied" : "Copy sig"}</span>
                      </button>
                    </div>
                  ) : null}
                  {wh.error_message ? (
                    <div className="mt-0.5 text-[11px] text-burgundy">{wh.error_message}</div>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>
    </div>
  );
}
