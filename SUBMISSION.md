# ClaimTrace Peer Review — Submission Overview

## 好任务（Why This Problem Matters）

Scientific manuscripts often read fluently while hiding consequential gaps between claims and evidence: unpartitioned denominators spanning active cohorts and controls, percentages drifting between summary prose and tables, non-significant statistics described as significant, observational surveys phrased with causal verbs, or promised confounding checks missing from results. Reviews that only summarize prose or blame every issue on vague severity labels fail authors and editors alike.

## 好作品（How the Skill Works）

`claim-trace-peer-review` packages a deterministic, zero-network four-turn workflow under `/skills/weekly-skill`:

1. **Turn 1 (`run_skill.py --input /input --work /app/work --out /app/output`)**: parses Markdown, TXT, CSV, TSV, JSON, HTML, and text-layer PDF inputs; assigns canonical sentence and table anchor IDs; reconciles cohort counts, table-to-text percentages, p-value phrasing, observational causal language, and Introduction-to-Results promises; separates controls, external citations, and explicit hypotheses into `false_positive_exclusions`; and writes complete minified `result.json` (`<= 18,500` B), `consistency-audit-report.md`, `section-numeric-snapshots.csv`, `cross-section-matrix.csv`, `typed-findings.json`, `synchronized-revisions.md`, and a compact `brief.md` (`<= 4,500` B).
2. **Turn 2 (`read_file /app/work/brief.md`)**: lets the agent inspect facet verdicts, dual-anchor evidence, exclusions, and parse warnings rapidly.
3. **Turn 3 (optional `/app/work/agent_overlay.json`, `<= 2,500` B)**: accepts concise additive commentary without overwriting the full structured JSON.
4. **Turn 4 (`run_skill.py finalize --autofix`)**: non-destructively merges any overlay, checks `anchor_a != anchor_b`, snaps minor quote drift (`>= 0.90`), rejects ungrounded revision numbers, refreshes companions, and enforces the `<= 18,500` B size budget.

The package uses only the Python standard library (plus optional `pymupdf`/`pypdf` for PDFs) and includes a clean-room demo case under `examples/coral_bleaching_audit_demo/`.

## 好效果（Verification Summary）

- Built-in `--selftest` passes 5/5 scenarios: mixed defect manuscript with overlay finalization, `input.json` topology, clean manuscript with zero forced defects, missing input path, and empty directory graceful fallback.
- Turn-1 and Turn-4 run cleanly across `/input/case.json`, `/input/input.json`, `examples/coral_bleaching_audit_demo`, and explicit `--case` invocation, keeping `result.json <= 18,500` B with zero swallowed exceptions and zero fabricated numbers.
- Formal benchmark scoring is left strictly to the external evaluation harness; no synthetic benchmark scores are claimed here.
