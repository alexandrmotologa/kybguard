import { formatClassificationLabel, formatStatusLabel } from "@/lib/scenarios";

export function StatusPill({ status }: { status: string }) {
  const styles: Record<string, string> = {
    cleared: "border-emerald-ok/30 bg-emerald-tint text-emerald-ok",
    approved: "border-emerald-ok/30 bg-emerald-tint text-emerald-ok",
    hitl_review: "border-amber-warn/30 bg-amber-tint text-amber-warn",
    escalated_hold: "border-burgundy/30 bg-burgundy-tint text-burgundy",
    rejected: "border-burgundy/30 bg-burgundy-tint text-burgundy",
  };
  return (
    <span
      className={`nowrap-control inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${
        styles[status] ?? "border-rule-strong bg-parchment text-navy"
      }`}
    >
      {formatStatusLabel(status)}
    </span>
  );
}

export function TierPill({ tier, score }: { tier: string; score?: number }) {
  const styles: Record<string, string> = {
    LOW: "border-emerald-ok/30 bg-emerald-tint text-emerald-ok",
    MEDIUM: "border-amber-warn/30 bg-amber-tint text-amber-warn",
    HIGH: "border-burgundy/30 bg-burgundy-tint text-burgundy",
  };
  return (
    <span
      className={`nowrap-control inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-xs font-medium tabular-nums ${
        styles[tier] ?? "border-rule-strong bg-parchment text-navy"
      }`}
    >
      <span>{tier}</span>
      {typeof score === "number" ? <span>{score}/100</span> : null}
    </span>
  );
}

export function ScreeningPill({ classification }: { classification: string }) {
  const styles: Record<string, string> = {
    high_confidence_hit: "border-burgundy/30 bg-burgundy-tint text-burgundy",
    fuzzy_review: "border-amber-warn/30 bg-amber-tint text-amber-warn",
    cleared: "border-emerald-ok/30 bg-emerald-tint text-emerald-ok",
  };
  return (
    <span
      className={`nowrap-control inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${
        styles[classification] ?? "border-rule-strong bg-parchment text-navy"
      }`}
    >
      {formatClassificationLabel(classification)}
    </span>
  );
}

export function SeverityPill({ severity }: { severity: string }) {
  const styles: Record<string, string> = {
    CRITICAL: "border-burgundy/40 bg-burgundy-tint text-burgundy",
    HIGH: "border-burgundy/30 bg-burgundy-tint text-burgundy",
    MEDIUM: "border-amber-warn/30 bg-amber-tint text-amber-warn",
    LOW: "border-navy-accent/30 bg-navy-tint text-navy-accent",
  };
  return (
    <span
      className={`nowrap-control inline-flex items-center rounded border px-2 py-0.5 font-mono text-[11px] font-medium ${
        styles[severity] ?? "border-rule-strong bg-parchment text-navy"
      }`}
    >
      {severity}
    </span>
  );
}
