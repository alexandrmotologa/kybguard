# UBO, Sanctions Screening, and Discrepancy Rules

## 1. Effective UBO calculation

Ownership is modeled as a directed weighted graph where edge `(owner, target, ownership_pct)` means `owner` directly holds `ownership_pct` percent of `target`.

- Arithmetic uses `decimal.Decimal` quantized to 4 fractional digits internally and integer basis points (`1% = 100 bps`) for threshold checks.
- Effective stake for natural person `u` in applicant `T`:

```text
EffectiveStake(u, T) = sum over simple paths P from u to T of product over edges e in P of (ownership_pct(e) / 100)
```

- Diamond holdings sum automatically. Example: if `Anna Becker` owns `40%` of `HoldCo Nord` (which owns `40%` of `Applicant`) and `30%` of `HoldCo Sud` (which owns `30%` of `Applicant`), her effective stake is `16.00% + 9.00% = 25.00%` (`2500` bps), classifying her as a mandatory UBO.
- Cycles and self-loops are detected with active-stack DFS and rejected with HTTP `422` and the exact cycle trace.
- If incoming stakes for any single target entity sum to more than `100.00%`, the engine records a `CRITICAL` `ownership_cap_violation` discrepancy.
- If incoming stakes sum to less than `100.00%`, the remainder is recorded as `unallocated_pct` for analyst visibility.
- Any natural person with `effective_stake_pct >= 25.00` is flagged `is_ubo = true` with `control_basis = "equity_threshold"`.
- If zero natural persons reach `25.00%`, entities typed `senior_manager` (or fallback applicant directors) are flagged `is_ubo = true` with `control_basis = "senior_management_fallback"`.

## 2. Entity name normalization and hybrid screening

### Normalization pipeline

1. Lowercase and trim whitespace.
2. Replace European characters prior to NFKD folding:
   - Romanian: `ș/ş -> s`, `ț/ţ -> t`, `ă/â -> a`, `î -> i`
   - German: `ä -> ae`, `ö -> oe`, `ü -> ue`, `ß -> ss`
   - Nordic/Slavic/French: `ł -> l`, `đ -> d`, `ø -> o`, `æ -> ae`, `œ -> oe`
3. Decompose with Unicode `NFKD` and drop combining marks (`Mn`).
4. Strip punctuation and collapse whitespace into `normalized_full`.
5. Remove legal suffixes (`srl`, `sa`, `gmbh`, `ug`, `ag`, `bv`, `nv`, `ltd`, `limited`, `inc`, `corp`, `llc`, `sas`, `sarl`, `sp z o o`, `ou`, `kft`, `spa`, `ab`, `oy`, `aps`, `se`, `kg`) to form `normalized_core`.
6. Compute a compact phonetic skeleton so spelling variations (`Mueller` vs `Muller`, `Stefan` vs `Stephan`) retain similarity.

### Scoring formula

```text
LexicalScore = 0.55 * JaroWinkler(query_core, entry_core) + 0.45 * TokenJaccard(query_core, entry_core)
MatchScore   = 0.45 * LexicalScore + 0.55 * CosineSim(query_vec, entry_vec)
```

Phonetic equivalence boosts `JaroWinkler` only slightly when the normalized consonant skeletons match exactly and share the same first letter, avoiding false matches on unrelated short strings.

Thresholds:

- `MatchScore >= 0.86`: `high_confidence_hit`
- `0.72 <= MatchScore < 0.86`: `fuzzy_review`
- `MatchScore < 0.72`: `cleared` (nearest hit is still stored for auditability)

## 3. Registry discrepancy checks

| Check code | Severity | Condition |
| --- | --- | --- |
| `ownership_cap_violation` | `CRITICAL` | Incoming edges for any entity exceed `100.00%` |
| `registration_id_mismatch` | `CRITICAL` | Normalized registration or VAT ID differs between declaration and registry |
| `jurisdiction_mismatch` | `HIGH` | Declared ISO-2 jurisdiction differs from registry ISO-2 jurisdiction |
| `legal_name_mismatch` | `HIGH` | Core legal name Jaro-Winkler similarity `< 0.85` |
| `director_missing_in_registry` | `HIGH` | Declared director not found in registry extract |
| `high_risk_jurisdiction` | `HIGH` | Incorporation or IBAN country is in the enhanced-due-diligence ISO-2 set |
| `invalid_iban_checksum` | `HIGH` | Supplied IBAN fails ISO 7064 mod-97 checksum |
| `iban_country_mismatch` | `MEDIUM` | IBAN ISO-2 prefix differs from incorporation country with no rationale (`>= 10` chars) |
| `director_omitted_in_declaration` | `MEDIUM` | Registry extract lists a director absent from declaration |
| `address_drift` | `MEDIUM` | Token Jaccard similarity between normalized addresses `< 0.45` |

## 4. Risk score and decision tiers

Weights are summed and clamped to `0..100`:

- High-confidence sanctions/PEP hit: `+65`
- Fuzzy sanctions/PEP review hit: `+30` (max `+45` total)
- Ownership cap violation: `+40`
- Registration / VAT ID mismatch: `+35`
- Jurisdiction mismatch: `+25`
- Legal name mismatch: `+25`
- Declared director missing in registry: `+20`
- Invalid IBAN checksum: `+20`
- High-risk jurisdiction: `+20`
- Cross-border IBAN mismatch without rationale: `+15`
- Registry director omitted in declaration: `+12`
- Dispersed ownership fallback: `+10`
- Address drift: `+8`

Decision tiers:

- `0 to 24`: `LOW` (`cleared`)
- `25 to 54`: `MEDIUM` (`hitl_review`)
- `55 to 100`: `HIGH` (`escalated_hold`)

## 5. Synthetic evaluation data notice

Seeded watchlist entries carry `is_synthetic = true` and `list_source = "EVAL_SYNTHETIC"`. Replace or augment them with licensed OFAC, EU Consolidated, or UN sanctions feeds via the workspace watchlist API before any production compliance decision.
