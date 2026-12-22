import type {
  AuditEventRecord,
  DecisionAction,
  DeclaredPayload,
  DossierRecord,
  OverviewStats,
  OwnershipEdgeInput,
  RegistryParseResponse,
  RegistryPayload,
  SubjectScreeningResult,
  UboSummary,
  WatchlistEntityType,
  WatchlistEntry,
  WebhookDispatchRecord,
} from "@/lib/types";

export const DEFAULT_WORKSPACE = "eu-demo-desk";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });
  if (!response.ok) {
    let payload: unknown = null;
    let message = `Request failed (${response.status})`;
    try {
      payload = await response.json();
      if (payload && typeof payload === "object" && "detail" in payload) {
        const detail = (payload as { detail: unknown }).detail;
        if (typeof detail === "string") {
          message = detail;
        } else if (detail && typeof detail === "object" && "message" in detail) {
          message = String((detail as { message: unknown }).message);
        }
      }
    } catch {
      // Keep default status message
    }
    throw new ApiError(response.status, message, payload);
  }
  return response.json() as Promise<T>;
}

export function fetchOverview(workspaceId = DEFAULT_WORKSPACE): Promise<OverviewStats> {
  return requestJson<OverviewStats>(`/api/overview?workspace_id=${encodeURIComponent(workspaceId)}`);
}

export function fetchDossiers(
  workspaceId = DEFAULT_WORKSPACE,
  params?: { status?: string; tier?: string; q?: string },
): Promise<DossierRecord[]> {
  const search = new URLSearchParams({ workspace_id: workspaceId });
  if (params?.status) search.set("status", params.status);
  if (params?.tier) search.set("tier", params.tier);
  if (params?.q?.trim()) search.set("q", params.q.trim());
  return requestJson<DossierRecord[]>(`/api/dossiers?${search.toString()}`);
}

export function createDossier(body: {
  workspace_id?: string;
  declared: DeclaredPayload;
  registry: RegistryPayload;
  ownership_edges: OwnershipEdgeInput[];
  notes?: string;
}): Promise<DossierRecord> {
  return requestJson<DossierRecord>("/api/dossiers", {
    method: "POST",
    body: JSON.stringify({
      workspace_id: body.workspace_id ?? DEFAULT_WORKSPACE,
      declared: body.declared,
      registry: body.registry,
      ownership_edges: body.ownership_edges,
      notes: body.notes ?? "",
    }),
  });
}

export function rescreenDossier(
  dossierId: string,
  workspaceId = DEFAULT_WORKSPACE,
): Promise<DossierRecord> {
  return requestJson<DossierRecord>(
    `/api/dossiers/${encodeURIComponent(dossierId)}/rescreen?workspace_id=${encodeURIComponent(workspaceId)}`,
    { method: "POST" },
  );
}

export function submitDecision(
  dossierId: string,
  body: {
    workspace_id?: string;
    decision: DecisionAction;
    reviewer_name: string;
    decision_note: string;
  },
): Promise<DossierRecord> {
  return requestJson<DossierRecord>(`/api/dossiers/${encodeURIComponent(dossierId)}/decision`, {
    method: "POST",
    body: JSON.stringify({
      workspace_id: body.workspace_id ?? DEFAULT_WORKSPACE,
      decision: body.decision,
      reviewer_name: body.reviewer_name,
      decision_note: body.decision_note,
    }),
  });
}

export function dispatchWebhook(
  dossierId: string,
  body: {
    workspace_id?: string;
    target_url: string;
    event_type: string;
  },
): Promise<WebhookDispatchRecord> {
  return requestJson<WebhookDispatchRecord>(`/api/dossiers/${encodeURIComponent(dossierId)}/webhook`, {
    method: "POST",
    body: JSON.stringify({
      workspace_id: body.workspace_id ?? DEFAULT_WORKSPACE,
      target_url: body.target_url,
      event_type: body.event_type,
    }),
  });
}

export function fetchWebhooks(
  dossierId: string,
  workspaceId = DEFAULT_WORKSPACE,
): Promise<WebhookDispatchRecord[]> {
  return requestJson<WebhookDispatchRecord[]>(
    `/api/dossiers/${encodeURIComponent(dossierId)}/webhooks?workspace_id=${encodeURIComponent(workspaceId)}`,
  );
}

export function parseRegistryExtract(
  content: string,
  filename: string,
): Promise<RegistryParseResponse> {
  return requestJson<RegistryParseResponse>("/api/registry/parse", {
    method: "POST",
    body: JSON.stringify({ content, filename }),
  });
}

export function previewUboGraph(
  applicantName: string,
  edges: OwnershipEdgeInput[],
  directors: string[] = [],
): Promise<UboSummary> {
  return requestJson<UboSummary>("/api/ubo/preview", {
    method: "POST",
    body: JSON.stringify({
      applicant_name: applicantName,
      edges,
      directors,
    }),
  });
}

export function fetchWatchlist(workspaceId = DEFAULT_WORKSPACE): Promise<WatchlistEntry[]> {
  return requestJson<WatchlistEntry[]>(
    `/api/watchlist?workspace_id=${encodeURIComponent(workspaceId)}`,
  );
}

export function createWatchlistEntry(body: {
  workspace_id?: string;
  entity_name: string;
  entity_type: WatchlistEntityType;
  country: string;
  program: string;
  list_source?: string;
}): Promise<WatchlistEntry> {
  return requestJson<WatchlistEntry>("/api/watchlist", {
    method: "POST",
    body: JSON.stringify({
      workspace_id: body.workspace_id ?? DEFAULT_WORKSPACE,
      entity_name: body.entity_name,
      entity_type: body.entity_type,
      country: body.country,
      program: body.program,
      list_source: body.list_source ?? "CUSTOM_INTERNAL",
    }),
  });
}

export function deleteWatchlistEntry(
  entryId: string,
  workspaceId = DEFAULT_WORKSPACE,
): Promise<{ deleted: boolean; id: string }> {
  return requestJson<{ deleted: boolean; id: string }>(
    `/api/watchlist/${encodeURIComponent(entryId)}?workspace_id=${encodeURIComponent(workspaceId)}`,
    { method: "DELETE" },
  );
}

export function screenWatchlistAdHoc(
  query: string,
  workspaceId = DEFAULT_WORKSPACE,
  limit = 10,
): Promise<SubjectScreeningResult> {
  return requestJson<SubjectScreeningResult>("/api/watchlist/screen", {
    method: "POST",
    body: JSON.stringify({ workspace_id: workspaceId, query, limit }),
  });
}

export async function fetchAuditEventsWithTotal(
  workspaceId = DEFAULT_WORKSPACE,
  dossierId?: string,
): Promise<{ events: AuditEventRecord[]; totalCount: number | null }> {
  const search = new URLSearchParams({ workspace_id: workspaceId, limit: "120" });
  if (dossierId) search.set("dossier_id", dossierId);
  const response = await fetch(`/api/audit?${search.toString()}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new ApiError(response.status, `Request failed (${response.status})`);
  }
  const headerTotal = response.headers.get("x-total-count");
  const totalCount = headerTotal && /^\d+$/.test(headerTotal) ? Number(headerTotal) : null;
  const events = (await response.json()) as AuditEventRecord[];
  return { events, totalCount };
}

export function fetchAuditEvents(
  workspaceId = DEFAULT_WORKSPACE,
  dossierId?: string,
): Promise<AuditEventRecord[]> {
  return fetchAuditEventsWithTotal(workspaceId, dossierId).then((res) => res.events);
}

export function seedWorkspace(workspaceId = DEFAULT_WORKSPACE): Promise<{ created_dossiers: number }> {
  return requestJson<{ created_dossiers: number }>(
    `/api/seed?workspace_id=${encodeURIComponent(workspaceId)}`,
    { method: "POST" },
  );
}
