# Dynamic `output_contract` Schema Aliases, Companion Deliverables & Degradation Protocol

## 1. Supported Input Formats & Schema Alias Normalization

`scripts/run_skill.py` (`scripts/arg_consistency_review/manuscript_indexer.py`) reads `/input` strictly offline with pure-stdlib fallbacks for every optional library (`fitz`, `pypdf`, `pdfplumber`, `python-docx`, `openpyxl`, `pyyaml`):

- **Supported Document & Data Formats**: `.pdf`, `.docx`, `.md`, `.markdown`, `.txt`, `.rst`, `.tex`, `.html`, `.htm`, `.csv`, `.tsv`, `.xlsx`, `.json`, `.yaml`, `.yml`, plus inline `case.json` manuscript fields (`manuscript_text`, `paper_text`, `full_text`, `source_text`, `excerpt`, `document_text`, `article_text`, and structured `sections: {section_name: text}`).
- **Metadata & Contract Aliases**:
  - Case identifier: `case_id` | `id` | `task_id`
  - Contract specification: `output_contract` | `output_schema` | `expected_output` | `schema` | `contract`
  - Declared review dimensions: `review_facets` | `facets` | `audit_facets` | `check_items` | `checklist` | `audit_dimensions` | `evaluation_dimensions` | `rubric_items` | `review_dimensions`
  - Typed finding labels: `typed_findings` | `finding_types` | `defect_types` | `verdict_types` | `categories`

## 2. Four Dynamic `output_contract` Shapes & Root-Key Hoisting

1. **Key-Description Dict**: `{"case_id": "string", "findings": "array", "manuscript_coverage": "object", ...}` -> strips JSON Schema meta keys and enforces every business root key.
2. **Field-Name or Descriptor Array**: `["case_id", "findings"]` or `[{"name": "findings", "type": "array"}, {"name": "report", "type": "path", "path": "/app/output/report.md"}]`.
3. **JSON Schema**: `{"type": "object", "properties": {...}, "required": [...]}` -> extracts all property keys, infers expected types, and honors `properties.status.enum` or `status.type == "object"`.
4. **Nested `fields` Wrapper**: `{"fields": [...]}` or `{"fields": {...}}` -> flattens directly to required root keys.

During `audit --autofix`, any contract key accidentally nested inside `deliverables` / `output` / `report` / `audit_result` is non-destructively hoisted to the root of `/app/output/result.json`.

## 3. Honest `status` Enum Binding & Clean-Manuscript Empty `[]` Guarantee

- **Normal Complete Review**: Follow `recommended_status` printed by `index` (defaults to `"answered"`, or honors contract-declared completion enums such as `"completed"` / `"complete"` / `"success"`). **NEVER emit `"partial"` on a complete readable manuscript.**
- **Clean-Manuscript Zero-Defect Guarantee**: Empty `findings: []` is explicitly valid on internally consistent manuscripts; non-defect structural keys (`manuscript_coverage`, `coverage_map`, `facet_verdicts`, `summary`, `sources`, `evidence`) MUST still be populated richly (never `{}` or `""` stubs).
- **Degraded & Boundary States**:
  - Missing directory/case file -> `"missing_input"` (`rc=0`, graceful fallback JSON + MD report)
  - Empty directory / `{}` / corrupt JSON without text -> `"empty_input"` (`rc=0`, zero fabricated findings)
  - Scanned image-only PDF / unreadable companion file / truncated text -> `"partial"` with exact page/section limits in `missing_information` and `uncertainty`.

## 4. Six Verifiable Deliverables in `/app/output/`

| Deliverable | Producer Stage | Role |
| :--- | :--- | :--- |
| `section-numeric-snapshots.csv` | Stage 1 (`index`, pre-computed) | Deterministic ledger of all extracted sample sizes, percentages, `p`-values, CIs, effect sizes, and unit measurements with voice tags |
| `argument-review-report.md` | Turn 3 (Agent via `write_file`) | Comprehensive Chinese peer-review narrative with dual-anchor analysis, severity rationale, and revision roadmap |
| `result.json` | Turn 4 (Agent via `write_file`) + Turn 5 (`audit --autofix`) | Compact contract-complete JSON (`<= 21,500 B`) preserving 100% of contract keys, coordinates, verbatim quotes, verdicts, and revisions |
| `cross-section-matrix.csv` | Stage 3 (`audit --autofix`, synced) | Flat CSV matrix derived strictly from audited `result.json` for rapid reviewer verification |
| `typed-findings.json` | Stage 3 (`audit --autofix`, synced) | Typed finding ledger with category and severity histograms derived from `result.json` |
| `synchronized-revisions.md` | Stage 3 (`audit --autofix`, synced) | Priority-sorted dual-location revision checklist with acceptance criteria |

## 5. Multi-Stage Lossless Compaction (`<= 21,500 B`) & Chunked Long-Paper Reading

- **Chunked Full-Text Safety**: If `/app/work/indexed_manuscript.md` exceeds `45 KB`, `index` automatically splits it into `/app/work/manuscript_chunk_01.md`, `02.md`, ... and lists all files in `read_targets` inside `audit_brief.md` so zero pages are silently truncated.
- **Compaction Order**: (1) Deduplicate repeated list entries + compact JSON separators; (2) collapse whitespace in non-quote prose and fold redundant embedded `review_report` prose (`>750` chars) with pointer to `/app/output/argument-review-report.md`; (3) drop non-contract debug keys; (4) trim secondary verbose commentary while **strictly protecting** all `output_contract` keys, verbatim quotes, anchors/locators, verdicts, categories, severities, and revisions.
