# Bilingual Argument & Cross-Section Review v4 (R0034 Submission)

## 好任务（Real Problem Value）

Research manuscripts written in Chinese or English frequently appear polished while masking fragile logical links: observational studies described with direct causal verbs, denominators drifting between abstracts and primary methods cohorts, headline percentages diverging from table cells, non-significant p-values phrased as significant, or promised confounding analyses missing downstream. Generic summaries and vague advice fail both editors and authors who need exact sentence anchors, honest severity calibration, and concrete rewrites.

## 好作品（Architecture & Split-Turn Workflow）

`bilingual-arg-review-v4` delivers a clean-room, offline Paradigm-1 split-turn review package tailored for both Chinese and English scientific texts:

- **Turn 1 (`extract`)**: parses Markdown, TXT, CSV, TSV, JSON, HTML, and text-layer PDFs with bilingual heading, table, numeric, causal-verb, negation, and hedge recognition. Emits chunked anchors (`<= 6 KB` each) and `/app/work/rev_v4_brief.json` with honest `status: "partial"` plus pre-computed `section-numeric-snapshots.csv`.
- **Turn 2 (`read_file`)**: inspects the compact brief and chunked source units directly without flooding context.
- **Turn 3A (`write_file`)**: authors `/app/work/rev_v4_synthesis.json` (`<= 10.5 KB`) capturing causal-vs-correlation swaps, table-text mismatches, scope overclaims, reporting omissions, exclusions, and severity calibration.
- **Turn 3B (`write_file`)**: authors `/app/work/rev_v4_report.md` (`<= 10.5 KB`) — a deep Chinese peer-review report featuring a sentence-level actionable rewrite table (`原句 / 位置 / 问题类型 / 修改建议`).
- **Turn 4 (`finalize`)**: non-destructively merges deterministic extraction with agent synthesis, verifies Chinese and English quotes verbatim without silently dropping any quote, checks revision numbers against source data, upgrades status cleanly to `"answered"` with zero `"partial"` residue, enforces `result.json` within `100..20,500 B`, publishes companion deliverables, and outputs `{"ok": true, "signal": "DONE_STOP_NOW"}`.

All CLI entrypoints wrap execution in top-level `try/except` recovery so unexpected runtime errors degrade honestly with exit code `0`.

## 好效果（Verification Readiness）

- Built-in `--selftest` verifies 5 scenarios offline: Chinese 4-turn pipeline (with causal swap, cohort mismatch, table conflict, omission, exclusions, and rewrite table), English 4-turn pipeline, clean manuscript with zero forced defects, missing input directory, and empty directory.
- Zero external network dependencies (Python standard library only, optional `pymupdf`/`pypdf` for PDFs).
- External benchmark scoring is reserved strictly for the Harbor evaluator; no synthetic scores are claimed.
