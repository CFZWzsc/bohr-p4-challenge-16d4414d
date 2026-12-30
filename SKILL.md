---
name: claim-trace-peer-review
description: Deterministic offline peer-review workflow for scientific manuscripts: extracts anchored claims, checks cohort and table arithmetic, calibrates causal strength, isolates controls and citations from defects, and writes grounded companion deliverables.
---

# ClaimTrace Peer Review Workflow

Execute scientific argument and cross-section consistency auditing through a fast four-turn deterministic pipeline. The single Turn-1 command produces the full verified deliverable bundle immediately so the agent can review the compact brief, optionally contribute brief interpretive notes via a tiny overlay, and finalize cleanly within the execution budget.

## Hard Guarantees & Epistemic Rules

- **Three-way honest classification**: label every cross-section check strictly as `consistent_confirmed` (aligned across two distinct anchors), `verified_inconsistency` (contradiction or overreach backed by two verbatim excerpts), or `reporting_omission_unverifiable` (missing underlying records or unfulfilled promise).
- **Zero false-positive defect inflation**: intentionally designed negative controls, abiotic baselines, sensitivity runs, clearly marked hypotheses, and cited external literature (`et al. (YEAR)`) belong in `false_positive_exclusions` rather than defect lists.
- **Dual distinct locators**: every cross-section comparison cites two different sentence or table anchors (`anchor_a != anchor_b`) with verbatim source quotes.
- **Zero fabricated numbers in edits**: proposed synchronized revisions may reference only numeric values already present in the input manuscript or tables, plus benign editorial labels (`Table 1`, `Section 3`, `p < 0.05`).
- **Clean empty/missing degradation**: when inputs are absent or contain no readable text, return `missing_input` or `insufficient_evidence` with empty findings and zero invented content.

## Four-Turn Execution Protocol

### Turn 1 — Full Deterministic Audit & Bundle Generation

Run the unified CLI once against `/input` (supports `/input/case.json`, `/input/input.json`, direct manuscript files, or explicit `--case <path>`):

```bash
python3 /skills/weekly-skill/scripts/run_skill.py --input /input --work /app/work --out /app/output
```

Turn 1 parses Markdown, TXT, CSV, TSV, JSON, HTML, and text-layer PDFs (via `pymupdf` or `pypdf` when installed) and writes every deliverable in one pass:

| Artifact | Path | Purpose |
| --- | --- | --- |
| Primary JSON | `/app/output/result.json` | Complete minified structured verdict (`<= 18,500` B), positive terminal status (`answered` when readable), superset of `output_contract` and anchor schema keys. |
| Full Report | `/app/output/consistency-audit-report.md` | Bilingual structured peer-review report with facet verdicts, dual-anchor findings, exclusions, and uncertainties. |
| Numeric Snapshot | `/app/output/section-numeric-snapshots.csv` | Extracted sample sizes, percentages, and p-values keyed by canonical section anchor. |
| Matrix View | `/app/output/cross-section-matrix.csv` | Tabular finding index linking facets, verdicts, severities, anchors, and edits. |
| Typed Findings | `/app/output/typed-findings.json` | Structured findings plus false-positive exclusions and verdict counts. |
| Revision Checklist | `/app/output/synchronized-revisions.md` | Paired dual-location edits ready for author rebuttal or revision. |
| Agent Brief | `/app/work/brief.md` | Compact digest (`<= 4,500` B) summarizing counts, findings, exclusions, and contract keys. |
| Grounding Cache | `/app/work/corpus_state.json` | Cached numbers, raw corpus text, and anchor index for fast Turn-4 checks. |

### Turn 2 — Inspect the Compact Brief

Call `read_file` on `/app/work/brief.md` (and `/input/task.md` when extra task nuances matter) to verify:

1. Every declared `review_facets` item received an accurate verdict and severity tier (`critical`, `major`, `minor`, `info_consistent`).
2. Controls, third-party citations, and hedged hypotheses appear under `false_positive_exclusions`.
3. Any missing-data or parse warning (such as scanned PDFs lacking embedded text) is honestly surfaced under `uncertainties`.

### Turn 3 — Optional Tiny Overlay (`<= 2,500` B)

If you have brief domain commentary or clarifying notes to attach, write a single small JSON file to `/app/work/agent_overlay.json` (`<= 2,500` bytes). Keep the full `result.json` managed by the CLI rather than rewriting it directly.

Supported additive overlay keys:

- `summary_append`: concise sentence appended to `summary`.
- `overlay_notes`: short reviewer commentary string.
- `facet_notes`: mapping from facet name to one-line rationale.
- `severity_notes`: mapping from finding ID to impact/fixability note.
- `extra_uncertainties`: list of `{kind, detail}` objects or short strings.

### Turn 4 — Non-Destructive Finalize & Size Enforcement

Merge any overlay, snap minor (`>= 0.90`) punctuation or whitespace quote drift, check `anchor_a != anchor_b`, confirm zero fabricated revision numbers, refresh companion files, and enforce `result.json <= 18,500` bytes:

```bash
python3 /skills/weekly-skill/scripts/run_skill.py finalize --input /input --work /app/work --out /app/output --autofix
```

The CLI also accepts `--finalize --autofix`. Once stdout reports `"ok": true`, conclude immediately with a concise factual summary citing the output counts, status, and verified companion paths.

## Flaw Taxonomy & Severity Calibration

| Flaw Class | Typical Severity | Calibration Criterion |
| --- | --- | --- |
| `numeric_cross_section_conflict` | `critical` | Headline metric differs between Abstract/Discussion/Conclusion and Results/Table. |
| `significance_overclaim` | `critical` | Non-significant result (`p >= 0.05`) described as statistically significant. |
| `causal_overclaim` | `critical` | Observational/cross-sectional design framed with direct causal verbs. |
| `sample_cohort_mismatch` | `major` | Unreconciled denominator (`n =`) between Abstract and primary Methods cohort. |
| `unfulfilled_promise` | `major` | Introduction commits to an analysis omitted or marked unreported downstream. |
| `verified_match` | `info_consistent` | Numbers, design scope, or controls align cleanly across distinct anchors. |

## Output Schema Keys & Self-Verification

`result.json` guarantees the full anchor superset (`case_id`, `status`, `manuscript_coverage`, `facet_verdicts`, `cross_section_findings`, `false_positive_exclusions`, `synchronized_revisions`, `evidence`, `sources`, `uncertainties`) alongside `summary`, `flaw_taxonomy`, `verdict_counts`, `audit_metadata`, and every dynamic key declared in `output_contract`.

Run offline verification anytime with:

```bash
python3 /skills/weekly-skill/scripts/run_skill.py --selftest
```
