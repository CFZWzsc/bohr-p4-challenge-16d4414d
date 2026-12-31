---
name: bilingual-arg-review-v4
description: Single-command Chinese and English peer-review workflow for scientific manuscripts: grounded cross-section consistency verification, verbatim quotes, false-positive exclusions, and companion deliverables.
---

# Bilingual Argument & Cross-Section Review

Audit Chinese, English, and mixed-language manuscripts in one deterministic command with distinct verbatim anchors, calibrated severities, false-positive exclusions, and actionable sentence-level rewrites.

## Core Boundaries

- **Run the CLI directly**: Do NOT read `SUBMISSION.md` or any `/skills/weekly-skill/scripts/*.py` source code before or after running.
- **Stop immediately on `DONE_STOP_NOW`**: Once stdout prints `"ok": true` and `"signal": "DONE_STOP_NOW"`, emit your final answer IMMEDIATELY using only stdout `final_summary`. Do NOT read `/app/output/*`, `/app/work/*`, or run extra verification commands.

## Single Command

```bash
python3 /skills/weekly-skill/scripts/run_skill.py extract --input /input --work /app/work --out /app/output
```

Parses `/input` (`case.json`, `input.json`, Markdown, TXT, CSV, TSV, JSON, HTML, and text-layer PDFs) and writes all six deliverables in one pass:

- `/app/output/result.json` — minified terminal verdict (`100..19,000 B`, `status: "answered"`, sequential `F-001..F-NNN`, exact `severity_summary`, 1:1 `evidence[]`, full `output_contract` coverage).
- `/app/output/consistency-audit-report.md` — peer-review report with facet verdicts, dual-anchor findings, exclusions, and sentence-level rewrite table (`原句 / 位置 / 问题类型 / 修改建议`).
- `/app/output/section-numeric-snapshots.csv` — extracted sample sizes, percentages, p-values, and table/figure references.
- `/app/output/cross-section-matrix.csv` — tabular finding index synced 1:1 with `result.json`.
- `/app/output/typed-findings.json` — typed verdict counts, findings, and false-positive exclusions synced 1:1 with `result.json`.
- `/app/output/synchronized-revisions.md` — standalone Markdown sentence-level rewrite table.

## Grounding Rules

- **Zero fabricated metrics**: revisions reference only numbers present in the input manuscript, tables, or editorial labels (`Table 1`, `表1`, `Section 3`, `p < 0.05`).
- **Verbatim bidirectional quotes**: exact Chinese and English excerpts preserved without truncation or silent dropping.
- **Anti-false-positive separation**: controls (`阴性对照`/`baseline control`), baseline reference rows (`p=1.000`/`参照组`), sensitivity checks, cited third-party work (`王等（2021）`/`et al. (2018)`), disclosed limitations, and hypotheses go into `false_positive_exclusions`.
- **Missing or scanned inputs**: surfaced honestly under `uncertainties` with zero invented content.

## Severity Tiers

| Tier | Criterion | Examples |
| --- | --- | --- |
| `critical` | Overturns or overstates main claim | Causal verb on observational design; `p >= 0.05` called significant; table-text conflict |
| `major` | Alters denominator, scope, or promise | Cohort mismatch; unfulfilled Introduction promise; population overclaim |
| `minor` | Minor clarity or completeness gap | Isolated unreported covariate; missing stratification note |
| `info_consistent` | Dual anchors verified consistent | Matching counts and aligned effect reporting |

## Review Dimensions

- **Cohort & sample consistency**: reconciles `n =`, `样本量`, and `共纳入` across sections and tables.
- **Table-to-text accuracy**: verifies percentages, `p`-values, and `95% CI` against significance claims.
- **Causal strength alignment**: flags causal verbs (`证明`, `直接导致`, `proves`, `directly drives`) on observational designs.
- **Reporting completeness**: checks Introduction promises against downstream omissions and scope overclaims.
- **Third-party literature isolation**: excludes external citations from author defect lists.

## Output Schema

`result.json` contains:
- `case_id` — identifier from `/input/case.json` or directory name
- `status` — positive terminal value (`"answered"`)
- `manuscript_coverage` — language, parsed sections, `ocr_used`, unit/row counts, files loaded
- `facet_verdicts` — per-facet classification (`consistent_confirmed`, `verified_inconsistency`, `reporting_omission_unverifiable`)
- `cross_section_findings` — sequential `F-001..F-NNN` findings with distinct anchors and verbatim quotes
- `false_positive_exclusions` — controls, reference rows, third-party citations, limitations, hypotheses
- `synchronized_revisions` / `rewrite_table` — concrete sentence-level rewrites
- `evidence`, `sources`, `uncertainties`, `severity_summary`, `audit_metadata`

## Final Response Format

Report directly from stdout `final_summary`:
- Case ID, status (`answered`), language, and findings/exclusions counts
- `severity_summary` breakdown (`critical`, `major`, `minor`, `info_consistent`)
- Top findings (`id`, `severity`, `type`, `anchors`, `issue`)
- Verified deliverable filenames and byte sizes (`deliverables_verified`)

## Offline Self-Check

```bash
python3 /skills/weekly-skill/scripts/run_skill.py --selftest
```
