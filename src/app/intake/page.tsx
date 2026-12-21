"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Plus, Trash2, Upload } from "lucide-react";
import { UboOwnershipTree } from "@/components/UboOwnershipTree";
import {
  DEFAULT_WORKSPACE,
  createDossier,
  parseRegistryExtract,
  previewUboGraph,
} from "@/lib/api";
import { INTAKE_SCENARIOS, type IntakeScenario } from "@/lib/scenarios";
import type { OwnershipEdgeInput, UboSummary } from "@/lib/types";

export default function IntakePage() {
  const router = useRouter();
  const initial = INTAKE_SCENARIOS[0];

  const [companyName, setCompanyName] = useState(initial.declared.company_name);
  const [registrationId, setRegistrationId] = useState(initial.declared.registration_id);
  const [jurisdiction, setJurisdiction] = useState(initial.declared.jurisdiction);
  const [address, setAddress] = useState(initial.declared.address);
  const [iban, setIban] = useState(initial.declared.iban);
  const [ibanRationale, setIbanRationale] = useState(initial.declared.cross_border_iban_rationale);
  const [declaredDirectors, setDeclaredDirectors] = useState(initial.declared.directors.join(", "));

  const [regCompanyName, setRegCompanyName] = useState(initial.registry.company_name);
  const [regRegistrationId, setRegRegistrationId] = useState(initial.registry.registration_id);
  const [regJurisdiction, setRegJurisdiction] = useState(initial.registry.jurisdiction);
  const [regAddress, setRegAddress] = useState(initial.registry.address);
  const [regDirectors, setRegDirectors] = useState(initial.registry.directors.join(", "));
  const [regFormat, setRegFormat] = useState(initial.registry.source_format);

  const [rawExtract, setRawExtract] = useState(initial.raw_extract);
  const [rawFilename, setRawFilename] = useState(initial.raw_filename);
  const [parsing, setParsing] = useState(false);
  const [parseMessage, setParseMessage] = useState<string | null>(null);

  const [edges, setEdges] = useState<OwnershipEdgeInput[]>(initial.ownership_edges);
  const [preview, setPreview] = useState<UboSummary | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  function loadScenario(scenario: IntakeScenario) {
    setCompanyName(scenario.declared.company_name);
    setRegistrationId(scenario.declared.registration_id);
    setJurisdiction(scenario.declared.jurisdiction);
    setAddress(scenario.declared.address);
    setIban(scenario.declared.iban);
    setIbanRationale(scenario.declared.cross_border_iban_rationale);
    setDeclaredDirectors(scenario.declared.directors.join(", "));

    setRegCompanyName(scenario.registry.company_name);
    setRegRegistrationId(scenario.registry.registration_id);
    setRegJurisdiction(scenario.registry.jurisdiction);
    setRegAddress(scenario.registry.address);
    setRegDirectors(scenario.registry.directors.join(", "));
    setRegFormat(scenario.registry.source_format);

    setRawExtract(scenario.raw_extract);
    setRawFilename(scenario.raw_filename);
    setEdges(scenario.ownership_edges.map((e) => ({ ...e })));
    setPreview(null);
    setPreviewError(null);
    setParseMessage(null);
    setSubmitError(null);
  }

  async function handleFileUpload(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      setParseMessage("File exceeds the 2 MB upload limit.");
      return;
    }
    const text = await file.text();
    setRawExtract(text.slice(0, 25000));
    setRawFilename(file.name);
    setParseMessage(`Loaded ${file.name}. Run Parse extract to populate registry fields.`);
  }

  async function handleParseExtract() {
    if (!rawExtract.trim()) return;
    setParsing(true);
    setParseMessage(null);
    try {
      const res = await parseRegistryExtract(rawExtract, rawFilename);
      setRegCompanyName(res.parsed.company_name);
      setRegRegistrationId(res.parsed.registration_id);
      setRegJurisdiction(res.parsed.jurisdiction);
      setRegAddress(res.parsed.address);
      setRegDirectors(res.parsed.directors.join(", "));
      setRegFormat(res.detected_format);
      setParseMessage(
        `Parsed as ${res.detected_format.toUpperCase()}.${
          res.warnings.length > 0 ? ` Warnings: ${res.warnings.join(" ")}` : ""
        }`,
      );
    } catch (err) {
      setParseMessage(err instanceof Error ? err.message : "Could not parse extract.");
    } finally {
      setParsing(false);
    }
  }

  function updateEdge(idx: number, patch: Partial<OwnershipEdgeInput>) {
    setEdges((prev) => prev.map((edge, i) => (i === idx ? { ...edge, ...patch } : edge)));
    setPreview(null);
    setPreviewError(null);
  }

  function addEdge() {
    setEdges((prev) => [
      ...prev,
      {
        owner_name: "",
        owner_type: "natural_person",
        target_name: companyName || "Applicant Entity",
        ownership_pct: "25",
      },
    ]);
    setPreview(null);
    setPreviewError(null);
  }

  function removeEdge(idx: number) {
    setEdges((prev) => prev.filter((_, i) => i !== idx));
    setPreview(null);
    setPreviewError(null);
  }

  function loadCyclicDemo() {
    setCompanyName("Circular Test Holding AG");
    setEdges([
      {
        owner_name: "Alpha Holding AG",
        owner_type: "legal_entity",
        target_name: "Beta Holding AG",
        ownership_pct: "50",
      },
      {
        owner_name: "Beta Holding AG",
        owner_type: "legal_entity",
        target_name: "Alpha Holding AG",
        ownership_pct: "50",
      },
      {
        owner_name: "Alpha Holding AG",
        owner_type: "legal_entity",
        target_name: "Circular Test Holding AG",
        ownership_pct: "100",
      },
    ]);
    setPreview(null);
    setPreviewError(null);
    setSubmitError(null);
  }

  async function handlePreviewUbo() {
    setPreviewing(true);
    setPreviewError(null);
    try {
      const validEdges = edges.filter((e) => e.owner_name.trim() && e.target_name.trim());
      const dirs = (regDirectors || declaredDirectors)
        .split(/[,;\n]+/)
        .map((item) => item.trim())
        .filter(Boolean);
      const result = await previewUboGraph(companyName.trim(), validEdges, dirs);
      setPreview(result);
    } catch (err) {
      setPreview(null);
      setPreviewError(err instanceof Error ? err.message : "UBO graph validation failed.");
    } finally {
      setPreviewing(false);
    }
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setSubmitError(null);
    try {
      const splitList = (raw: string) =>
        raw
          .split(/[,;\n]+/)
          .map((item) => item.trim())
          .filter(Boolean);

      const created = await createDossier({
        workspace_id: DEFAULT_WORKSPACE,
        declared: {
          company_name: companyName.trim(),
          registration_id: registrationId.trim(),
          jurisdiction: jurisdiction.trim().toUpperCase(),
          address: address.trim(),
          iban: iban.trim(),
          cross_border_iban_rationale: ibanRationale.trim(),
          directors: splitList(declaredDirectors),
        },
        registry: {
          company_name: regCompanyName.trim(),
          registration_id: regRegistrationId.trim(),
          jurisdiction: regJurisdiction.trim().toUpperCase(),
          address: regAddress.trim(),
          directors: splitList(regDirectors),
          source_format: regFormat,
        },
        ownership_edges: edges.filter((e) => e.owner_name.trim() && e.target_name.trim()),
      });
      router.push(`/?dossier=${encodeURIComponent(created.dossier_id)}`);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to submit KYB dossier.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="border-b border-rule pb-4">
        <h1
          className="font-serif font-semibold tracking-tight text-navy"
          style={{ fontSize: "clamp(1.65rem, 2.5vw, 2.25rem)", lineHeight: 1.15 }}
        >
          Corporate onboarding intake
        </h1>
        <p className="mt-1 text-sm text-slate-ink">
          Upload a commercial registry extract, define shareholder edges, and run KYB screening.
        </p>
      </header>

      <section aria-labelledby="scenario-heading" className="space-y-2">
        <h2 id="scenario-heading" className="text-xs font-semibold text-slate-ink">
          Evaluation scenarios
        </h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {INTAKE_SCENARIOS.map((sc) => (
            <button
              key={sc.id}
              type="button"
              onClick={() => loadScenario(sc)}
              className="rounded border border-rule bg-parchment p-3 text-left transition-colors hover:border-navy hover:bg-sheet"
            >
              <div className="text-sm font-semibold text-navy">{sc.title}</div>
              <p className="mt-1 text-xs text-slate-ink">{sc.description}</p>
            </button>
          ))}
        </div>
      </section>

      <form onSubmit={handleSubmit} className="space-y-6">
        <section aria-labelledby="extract-heading" className="rounded border border-rule bg-parchment p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="extract-heading" className="font-serif text-lg font-semibold text-navy">
              Commercial registry extract
            </h2>
            <label className="nowrap-control inline-flex cursor-pointer items-center gap-1.5 rounded border border-rule-strong bg-sheet px-3 py-1.5 text-xs font-medium text-navy hover:border-navy">
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Upload file</span>
              <input
                type="file"
                accept=".json,.md,.txt,.csv"
                onChange={handleFileUpload}
                className="sr-only"
              />
            </label>
          </div>

          <textarea
            aria-label="Raw commercial registry extract"
            rows={6}
            value={rawExtract}
            onChange={(e) => setRawExtract(e.target.value)}
            className="mt-3 w-full rounded border border-rule-strong bg-sheet p-3 font-mono text-xs text-navy"
          />

          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={handleParseExtract}
              disabled={parsing}
              className="nowrap-control inline-flex items-center gap-1.5 rounded border border-navy bg-navy px-3.5 py-1.5 text-xs font-medium text-paper disabled:opacity-60"
            >
              {parsing ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : null}
              <span>Parse extract</span>
            </button>
            {parseMessage ? <p className="text-xs text-slate-ink">{parseMessage}</p> : null}
          </div>
        </section>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <section className="space-y-3 rounded border border-rule bg-sheet p-4 sm:p-5">
            <h2 className="font-serif text-lg font-semibold text-navy">Applicant declaration</h2>
            <div>
              <label htmlFor="dec-name" className="block text-xs font-medium text-navy">Legal company name</label>
              <input id="dec-name" required value={companyName} onChange={(e) => setCompanyName(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy" />
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="dec-reg" className="block text-xs font-medium text-navy">Registration / VAT ID</label>
                <input id="dec-reg" required value={registrationId} onChange={(e) => setRegistrationId(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 font-mono text-sm text-navy" />
              </div>
              <div>
                <label htmlFor="dec-iso" className="block text-xs font-medium text-navy">Country (ISO-2)</label>
                <input id="dec-iso" required maxLength={2} value={jurisdiction} onChange={(e) => setJurisdiction(e.target.value.toUpperCase())} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 font-mono text-sm text-navy" />
              </div>
            </div>
            <div>
              <label htmlFor="dec-addr" className="block text-xs font-medium text-navy">Registered address</label>
              <input id="dec-addr" value={address} onChange={(e) => setAddress(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy" />
            </div>
            <div>
              <label htmlFor="dec-iban" className="block text-xs font-medium text-navy">Settlement IBAN</label>
              <input id="dec-iban" value={iban} onChange={(e) => setIban(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 font-mono text-sm text-navy" />
            </div>
            <div>
              <label htmlFor="dec-rationale" className="block text-xs font-medium text-navy">Cross-border IBAN rationale (optional)</label>
              <input id="dec-rationale" value={ibanRationale} onChange={(e) => setIbanRationale(e.target.value)} placeholder="Treasury hub explanation if IBAN country differs" className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy placeholder:text-slate-ink/60" />
            </div>
            <div>
              <label htmlFor="dec-dirs" className="block text-xs font-medium text-navy">Declared directors (comma-separated)</label>
              <input id="dec-dirs" value={declaredDirectors} onChange={(e) => setDeclaredDirectors(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy" />
            </div>
          </section>

          <section className="space-y-3 rounded border border-rule bg-sheet p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-serif text-lg font-semibold text-navy">Registry record</h2>
              <span className="nowrap-control rounded border border-rule bg-paper px-2 py-0.5 font-mono text-[11px] uppercase text-slate-ink">
                {regFormat}
              </span>
            </div>
            <div>
              <label htmlFor="reg-name" className="block text-xs font-medium text-navy">Registry legal name</label>
              <input id="reg-name" required value={regCompanyName} onChange={(e) => setRegCompanyName(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy" />
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="reg-id" className="block text-xs font-medium text-navy">Registry ID</label>
                <input id="reg-id" required value={regRegistrationId} onChange={(e) => setRegRegistrationId(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 font-mono text-sm text-navy" />
              </div>
              <div>
                <label htmlFor="reg-iso" className="block text-xs font-medium text-navy">Registry country (ISO-2)</label>
                <input id="reg-iso" required maxLength={2} value={regJurisdiction} onChange={(e) => setRegJurisdiction(e.target.value.toUpperCase())} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 font-mono text-sm text-navy" />
              </div>
            </div>
            <div>
              <label htmlFor="reg-addr" className="block text-xs font-medium text-navy">Registry address</label>
              <input id="reg-addr" value={regAddress} onChange={(e) => setRegAddress(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy" />
            </div>
            <div>
              <label htmlFor="reg-dirs" className="block text-xs font-medium text-navy">Registry directors (comma-separated)</label>
              <input id="reg-dirs" value={regDirectors} onChange={(e) => setRegDirectors(e.target.value)} className="mt-1 w-full rounded border border-rule-strong bg-paper px-3 py-2 text-sm text-navy" />
            </div>
          </section>
        </div>

        <section className="space-y-3 rounded border border-rule bg-parchment p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-serif text-lg font-semibold text-navy">Ownership edges</h2>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={loadCyclicDemo}
                className="nowrap-control inline-flex items-center gap-1 rounded border border-burgundy/40 bg-sheet px-3 py-1.5 text-xs font-medium text-burgundy hover:bg-burgundy-tint"
              >
                <span>Test cycle (422)</span>
              </button>
              <button
                type="button"
                onClick={addEdge}
                className="nowrap-control inline-flex items-center gap-1 rounded border border-rule-strong bg-sheet px-3 py-1.5 text-xs font-medium text-navy hover:border-navy"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add edge</span>
              </button>
              <button
                type="button"
                onClick={handlePreviewUbo}
                disabled={previewing}
                className="nowrap-control inline-flex items-center gap-1.5 rounded border border-navy-accent bg-sheet px-3 py-1.5 text-xs font-medium text-navy-accent hover:bg-navy-tint disabled:opacity-60"
              >
                {previewing ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : null}
                <span>Preview UBO tree</span>
              </button>
            </div>
          </div>

          <div className="space-y-2">
            {edges.map((edge, idx) => (
              <div
                key={idx}
                className="grid grid-cols-1 gap-2 rounded border border-rule bg-sheet p-2.5 md:grid-cols-[minmax(0,1fr)_150px_minmax(0,1fr)_96px_auto]"
              >
                <input
                  aria-label={`Owner name row ${idx + 1}`}
                  value={edge.owner_name}
                  onChange={(e) => updateEdge(idx, { owner_name: e.target.value })}
                  placeholder="Shareholder name"
                  className="rounded border border-rule-strong bg-paper px-2.5 py-1.5 text-xs text-navy"
                />
                <select
                  aria-label={`Owner type row ${idx + 1}`}
                  value={edge.owner_type}
                  onChange={(e) =>
                    updateEdge(idx, { owner_type: e.target.value as OwnershipEdgeInput["owner_type"] })
                  }
                  className="rounded border border-rule-strong bg-paper px-2 py-1.5 text-xs text-navy"
                >
                  <option value="natural_person">Natural person</option>
                  <option value="legal_entity">Legal entity</option>
                  <option value="senior_manager">Senior manager</option>
                </select>
                <input
                  aria-label={`Target entity row ${idx + 1}`}
                  value={edge.target_name}
                  onChange={(e) => updateEdge(idx, { target_name: e.target.value })}
                  placeholder="Owned entity"
                  className="rounded border border-rule-strong bg-paper px-2.5 py-1.5 text-xs text-navy"
                />
                <input
                  aria-label={`Ownership percentage row ${idx + 1}`}
                  value={edge.ownership_pct}
                  onChange={(e) => updateEdge(idx, { ownership_pct: e.target.value })}
                  placeholder="%"
                  className="rounded border border-rule-strong bg-paper px-2.5 py-1.5 text-right font-mono text-xs tabular-nums text-navy"
                />
                <button
                  type="button"
                  onClick={() => removeEdge(idx)}
                  aria-label={`Remove ownership row ${idx + 1}`}
                  className="nowrap-control inline-flex items-center justify-center rounded border border-rule bg-paper px-2.5 py-1.5 text-slate-ink hover:border-burgundy hover:text-burgundy"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            ))}
          </div>

          {previewError ? (
            <p role="alert" className="rounded border border-burgundy/35 bg-burgundy-tint p-3 text-xs text-burgundy">
              {previewError}
            </p>
          ) : null}

          {preview ? <UboOwnershipTree summary={preview} /> : null}
        </section>

        {submitError ? (
          <p role="alert" className="rounded border border-burgundy/35 bg-burgundy-tint p-3 text-sm text-burgundy">
            {submitError}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center justify-end gap-3">
          <button
            type="submit"
            disabled={submitting}
            className="nowrap-control inline-flex items-center gap-2 rounded border border-navy bg-navy px-5 py-2.5 text-sm font-medium text-paper transition-colors hover:bg-navy-accent disabled:opacity-60"
          >
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
            <span>Run KYB verification</span>
          </button>
        </div>
      </form>
    </div>
  );
}
