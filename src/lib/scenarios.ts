import type { DeclaredPayload, OwnershipEdgeInput, RegistryPayload } from "@/lib/types";

export interface IntakeScenario {
  id: string;
  title: string;
  description: string;
  declared: DeclaredPayload;
  registry: RegistryPayload;
  ownership_edges: OwnershipEdgeInput[];
  raw_extract: string;
  raw_filename: string;
}

export const INTAKE_SCENARIOS: IntakeScenario[] = [
  {
    id: "de-diamond",
    title: "German GmbH diamond holding",
    description: "Two holding entities where Anna Becker aggregates 16.00% + 9.00% = 25.00% exact UBO stake.",
    declared: {
      company_name: "RheinPay Clearing GmbH",
      registration_id: "HRB 248910",
      jurisdiction: "DE",
      address: "Bockenheimer Landstrasse 44, 60323 Frankfurt am Main",
      iban: "DE89370400440532013000",
      cross_border_iban_rationale: "",
      directors: ["Anna Becker", "Lukas Weber"],
    },
    registry: {
      company_name: "RheinPay Clearing GmbH",
      registration_id: "HRB-248910",
      jurisdiction: "DE",
      address: "Bockenheimer Landstrasse 44, 60323 Frankfurt am Main",
      directors: ["Anna Becker", "Lukas Weber"],
      source_format: "json",
    },
    ownership_edges: [
      { owner_name: "RheinHold Nord GmbH", owner_type: "legal_entity", target_name: "RheinPay Clearing GmbH", ownership_pct: "40" },
      { owner_name: "RheinHold Sud AG", owner_type: "legal_entity", target_name: "RheinPay Clearing GmbH", ownership_pct: "30" },
      { owner_name: "Lukas Weber", owner_type: "natural_person", target_name: "RheinPay Clearing GmbH", ownership_pct: "30" },
      { owner_name: "Anna Becker", owner_type: "natural_person", target_name: "RheinHold Nord GmbH", ownership_pct: "40" },
      { owner_name: "Anna Becker", owner_type: "natural_person", target_name: "RheinHold Sud AG", ownership_pct: "30" },
    ],
    raw_filename: "rheinpay-registry.json",
    raw_extract: JSON.stringify(
      {
        company_name: "RheinPay Clearing GmbH",
        registration_id: "HRB-248910",
        jurisdiction: "DE",
        address: "Bockenheimer Landstrasse 44, 60323 Frankfurt am Main",
        directors: ["Anna Becker", "Lukas Weber"],
      },
      null,
      2,
    ),
  },
  {
    id: "ro-diacritic",
    title: "Romanian SRL diacritic check",
    description: "Tests NFKD and European transliteration catching Ștefan Popescu against synthetic PEP records.",
    declared: {
      company_name: "Carpatia Freight S.R.L.",
      registration_id: "J40/18294/2023",
      jurisdiction: "RO",
      address: "Bulevardul Unirii 18, Sector 4, Bucuresti",
      iban: "RO49AAAA1B31007593840000",
      cross_border_iban_rationale: "",
      directors: ["Ștefan Popescu", "Ioana Radu"],
    },
    registry: {
      company_name: "Carpatia Freight SRL",
      registration_id: "J40/18294/2023",
      jurisdiction: "RO",
      address: "Bulevardul Unirii 18, Sector 4, Bucuresti",
      directors: ["Ștefan Popescu", "Ioana Radu"],
      source_format: "markdown",
    },
    ownership_edges: [
      { owner_name: "Ștefan Popescu", owner_type: "natural_person", target_name: "Carpatia Freight S.R.L.", ownership_pct: "65" },
      { owner_name: "Ioana Radu", owner_type: "natural_person", target_name: "Carpatia Freight S.R.L.", ownership_pct: "35" },
    ],
    raw_filename: "carpatia-registry.md",
    raw_extract: `# Commercial Registry Extract
- Company Name: Carpatia Freight SRL
- Registration ID: J40/18294/2023
- Jurisdiction: RO
- Address: Bulevardul Unirii 18, Sector 4, Bucuresti

## Directors
- Ștefan Popescu
- Ioana Radu`,
  },
  {
    id: "nl-drift",
    title: "Cross-border IBAN and drift",
    description: "Surfaces registration ID mismatch, omitted registry director, address drift, and GB IBAN on NL company.",
    declared: {
      company_name: "Baltic Cloud Settlement B.V.",
      registration_id: "NL-88410291",
      jurisdiction: "NL",
      address: "Herengracht 420, 1017 BZ Amsterdam",
      iban: "GB29NWBK60161331926819",
      cross_border_iban_rationale: "",
      directors: ["Pieter de Vries"],
    },
    registry: {
      company_name: "Baltic Cloud Settlement BV",
      registration_id: "NL-88410921",
      jurisdiction: "NL",
      address: "Keizersgracht 118, 1015 CW Amsterdam",
      directors: ["Pieter de Vries", "Marek Nowak"],
      source_format: "csv",
    },
    ownership_edges: [
      { owner_name: "Baltic Ventures Holding B.V.", owner_type: "legal_entity", target_name: "Baltic Cloud Settlement B.V.", ownership_pct: "80" },
      { owner_name: "Pieter de Vries", owner_type: "natural_person", target_name: "Baltic Ventures Holding B.V.", ownership_pct: "55" },
    ],
    raw_filename: "baltic-cloud-registry.csv",
    raw_extract: `company_name,registration_id,jurisdiction,address,directors
Baltic Cloud Settlement BV,NL-88410921,NL,"Keizersgracht 118, 1015 CW Amsterdam",Pieter de Vries;Marek Nowak`,
  },
  {
    id: "ch-fallback",
    title: "Dispersed ownership fallback",
    description: "All equity stakes sit below 25.00%, triggering Senior Managing Official fallback.",
    declared: {
      company_name: "Helvetia Microgrid SaaS AG",
      registration_id: "CHE-412.908.331",
      jurisdiction: "CH",
      address: "Bahnhofstrasse 72, 8001 Zurich",
      iban: "CH9300762011623852957",
      cross_border_iban_rationale: "",
      directors: ["Claire Moreau", "Jonas Keller"],
    },
    registry: {
      company_name: "Helvetia Microgrid SaaS AG",
      registration_id: "CHE-412.908.331",
      jurisdiction: "CH",
      address: "Bahnhofstrasse 72, 8001 Zurich",
      directors: ["Claire Moreau", "Jonas Keller"],
      source_format: "json",
    },
    ownership_edges: [
      { owner_name: "Claire Moreau", owner_type: "senior_manager", target_name: "Helvetia Microgrid SaaS AG", ownership_pct: "18" },
      { owner_name: "Jonas Keller", owner_type: "senior_manager", target_name: "Helvetia Microgrid SaaS AG", ownership_pct: "17" },
      { owner_name: "Martin Vogel", owner_type: "natural_person", target_name: "Helvetia Microgrid SaaS AG", ownership_pct: "20" },
      { owner_name: "Sofia Lindholm", owner_type: "natural_person", target_name: "Helvetia Microgrid SaaS AG", ownership_pct: "22" },
    ],
    raw_filename: "helvetia-registry.json",
    raw_extract: JSON.stringify(
      {
        company_name: "Helvetia Microgrid SaaS AG",
        registration_id: "CHE-412.908.331",
        jurisdiction: "CH",
        address: "Bahnhofstrasse 72, 8001 Zurich",
        directors: ["Claire Moreau", "Jonas Keller"],
      },
      null,
      2,
    ),
  },
];

export function formatStatusLabel(status: string): string {
  switch (status) {
    case "cleared":
      return "Cleared";
    case "hitl_review":
      return "HITL review";
    case "escalated_hold":
      return "Escalated hold";
    case "approved":
      return "Approved";
    case "rejected":
      return "Rejected";
    default:
      return status;
  }
}

export function formatClassificationLabel(classification: string): string {
  switch (classification) {
    case "high_confidence_hit":
      return "High-confidence hit";
    case "fuzzy_review":
      return "Fuzzy review";
    case "cleared":
      return "Cleared";
    default:
      return classification;
  }
}

export function formatControlBasis(basis: string): string {
  switch (basis) {
    case "equity_threshold":
      return "Equity >= 25.00%";
    case "senior_management_fallback":
      return "Senior management fallback";
    case "intermediate_holding":
      return "Intermediate holding";
    case "applicant":
      return "Applicant entity";
    default:
      return "Below threshold";
  }
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "Not recorded";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}
