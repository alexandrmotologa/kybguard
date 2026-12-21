export type EntityType = "applicant" | "legal_entity" | "natural_person" | "senior_manager";
export type WatchlistEntityType = "individual" | "entity" | "pep";
export type DossierStatus = "cleared" | "hitl_review" | "escalated_hold" | "approved" | "rejected";
export type RiskTier = "LOW" | "MEDIUM" | "HIGH";
export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type MatchClassification = "high_confidence_hit" | "fuzzy_review" | "cleared";
export type DecisionAction = "approved" | "hitl_review" | "escalated_hold" | "rejected";

export interface OwnershipEdgeInput {
  owner_name: string;
  owner_type: "legal_entity" | "natural_person" | "senior_manager";
  target_name: string;
  ownership_pct: string;
}

export interface DeclaredPayload {
  company_name: string;
  registration_id: string;
  jurisdiction: string;
  address: string;
  iban: string;
  cross_border_iban_rationale: string;
  directors: string[];
}

export interface RegistryPayload {
  company_name: string;
  registration_id: string;
  jurisdiction: string;
  address: string;
  directors: string[];
  source_format: string;
}

export interface OwnershipPathContribution {
  path: string[];
  edge_percentages: string[];
  contribution_pct: string;
  contribution_bps: number;
}

export interface UboNodeResult {
  entity_name: string;
  entity_type: EntityType;
  parent_name: string | null;
  ownership_pct: string;
  effective_stake_pct: string;
  effective_stake_bps: number;
  is_ubo: boolean;
  control_basis:
    | "equity_threshold"
    | "senior_management_fallback"
    | "intermediate_holding"
    | "applicant"
    | "none";
  paths: OwnershipPathContribution[];
}

export interface NodeAllocationSummary {
  target_name: string;
  allocated_pct: string;
  unallocated_pct: string;
  over_allocated: boolean;
}

export interface UboSummary {
  applicant_name: string;
  threshold_pct: string;
  fallback_triggered: boolean;
  fallback_reason: string;
  total_direct_allocation_pct: string;
  over_allocated_nodes: NodeAllocationSummary[];
  allocations: NodeAllocationSummary[];
  ubos: UboNodeResult[];
  nodes: UboNodeResult[];
  edges: OwnershipEdgeInput[];
}

export interface ScreeningMatchCandidate {
  watchlist_id: string;
  list_source: string;
  entity_name: string;
  normalized_name: string;
  normalized_core: string;
  entity_type: WatchlistEntityType;
  country: string;
  program: string;
  is_synthetic: boolean;
  lexical_score: number;
  jaro_winkler: number;
  token_jaccard: number;
  cosine_similarity: number;
  composite_score: number;
  classification: MatchClassification;
}

export interface SubjectScreeningResult {
  subject_name: string;
  subject_role: string;
  normalized_full: string;
  normalized_core: string;
  phonetic_tokens: string[];
  highest_score: number;
  classification: MatchClassification;
  top_match: ScreeningMatchCandidate | null;
  candidates: ScreeningMatchCandidate[];
}

export interface DiscrepancyFinding {
  code: string;
  severity: Severity;
  title: string;
  field: string;
  declared_value: string;
  registry_value: string;
  detail: string;
}

export interface ComplianceMemo {
  headline: string;
  summary: string;
  key_risk_factors: string[];
  recommended_checks: string[];
  confidence_note: string;
  source: "gemini" | "openai" | "deterministic";
}

export interface DossierRecord {
  dossier_id: string;
  workspace_id: string;
  company_name: string;
  registration_id: string;
  jurisdiction: string;
  iban: string;
  iban_country: string;
  declared_payload: DeclaredPayload;
  registry_payload: RegistryPayload;
  ubo_summary: UboSummary;
  screening_results: SubjectScreeningResult[];
  discrepancies: DiscrepancyFinding[];
  compliance_memo: ComplianceMemo;
  risk_score: number;
  risk_tier: RiskTier;
  status: DossierStatus;
  reviewer_name: string | null;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface OverviewStats {
  workspace_id: string;
  storage_backend: string;
  is_ephemeral?: boolean;
  total_dossiers: number;
  sanctions_alert_dossiers: number;
  watchlist_count: number;
  audit_event_count: number;
  by_status: Record<DossierStatus, number>;
  by_tier: Record<RiskTier, number>;
}

export interface WatchlistEntry {
  id: string;
  workspace_id: string;
  list_source: string;
  entity_name: string;
  normalized_name: string;
  normalized_core: string;
  entity_type: WatchlistEntityType;
  country: string;
  program: string;
  is_synthetic: boolean;
  created_at: string | null;
}

export interface WebhookDispatchRecord {
  id: string;
  workspace_id: string;
  dossier_id: string;
  target_url: string;
  event_type: string;
  signature: string;
  status: "delivered" | "failed" | "blocked";
  http_status: number | null;
  error_message: string | null;
  created_at: string;
}

export interface AuditEventRecord {
  id: string;
  workspace_id: string;
  dossier_id: string | null;
  event_type: string;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface RegistryParseResponse {
  parsed: RegistryPayload;
  detected_format: string;
  warnings: string[];
}
