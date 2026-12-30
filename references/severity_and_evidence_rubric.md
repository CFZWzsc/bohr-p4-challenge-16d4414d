# Severity Calibration, Evidence Anchoring, 5-Voice Disambiguation & Citation Boundaries

## 1. Typed Finding Taxonomy & Three-Way Verdicts

Every review entry must assign both a clear **category** and an honest **three-way verdict** (`verified_inconsistency` | `consistent_confirmed` | `reporting_omission_unverifiable`), preventing confusion between confirmed contradictions, missing reports, and constructive polish:

| Category Code | Chinese Label | Scope & Evidence Requirement | Default Verdict |
| :--- | :--- | :--- | :--- |
| `factual_error` | 事实错误 | Direct arithmetic contradiction, significance-direction inversion (`p >= 0.05` / null-crossing CI claimed significant), inverted CI (`lo > hi`), PRISMA arithmetic imbalance, RoB 2 floor breach, or dangling citation absent from `References` | `verified_inconsistency` |
| `cross_section_inconsistency` | 跨章节不一致 | Divergent sample sizes (`screened` vs `analytic`), mismatched effect magnitudes/units across Abstract/Results/Tables/Conclusion, or explicit Introduction promise undelivered in Results | `verified_inconsistency` |
| `methodology_evidence_mismatch` | 方法证据失配 | Observational/cross-sectional design paired with direct causal verbs (`proves`, `directly causes`, `causally drives`), or invalid framework misuse (e.g., RoB 2 sum score, RCT GRADE upgrade) | `verified_inconsistency` |
| `unsupported_claim` | 证据不足 | Author assertion lacking experimental data, table/figure support, or verifiable backing in supplied text | `verified_inconsistency` or `reporting_omission_unverifiable` |
| `logical_leap` | 逻辑跳跃 | Unjustified premise-to-conclusion jump, hidden assumptions, over-extrapolation beyond sampled domain, or GRADE arithmetic discrepancy | `verified_inconsistency` |
| `advisory_suggestion` | 建议性意见 | SAMPL reporting clarity improvement (replacing bare `NS` / `p > 0.05` with exact `p`-value and 95% CI) without invalidating main claims | `advisory` / `low` |
| `needs_verification` / `not_reported` | 待复核 / 未报告 | Unreported methodological detail, unreadable scan zone, or external citation whose full text is absent from `/input` | `reporting_omission_unverifiable` (`to_verify`) |
| `consistent_confirmed` | 一致确认 | Verified positive alignment (e.g., negative control agreement across Methods/Results/Table 1, matched cohort/effect sizes) | `consistent_confirmed` |

## 2. Three-Factor Explainable Severity Calibration

Avoid collapsing heterogeneous issues onto a single severity tier (such as labeling everything `medium`). Every non-positive finding must supply a three-factor `severity_rationale`:

1. **`impacts_core_conclusion` (`bool`)**: Does the defect reverse, overturn, or materially distort the paper's central outcome or causal claim?
2. **`remediable_by_text_edit` (`bool`)**: Can it be resolved by synchronizing text/tables or softening claim language, or does it require new data/experiments?
3. **`impacts_reproducibility` (`bool`)**: Does it prevent an independent reader from reconstructing cohort size, analytical pipeline, citation provenance, or statistical estimates?

- **`critical` / `high`**: `impacts_core_conclusion=true` — primary numerical/significance reversal (`p >= 0.05` claimed `p < 0.01` / significant), observational-to-causal overclaim on primary conclusion, broken PRISMA conservation, RoB 2 worst-domain breach, or inverted CI.
- **`medium`**: Secondary or localized inconsistency — undisclosed `screened` vs `analytic` sample pooling when attrition is documented in Methods, unfulfilled Introduction sensitivity/subgroup promise, GRADE arithmetic error, or localized logical jump.
- **`low`**: Isolated dangling reference marker (e.g., `[9]` absent from `References`), SAMPL non-exact `p`-value (`NS`), or minor reporting omission (`needs_verification` / `to_verify`). Never inflate `not_reported` items to `high`/`critical`.
- **`info`**: Confirmed consistent cross-section pairs (`consistent_confirmed`) or optional transparency suggestions.

## 3. Five-Voice Framing Disambiguation (Zero False-Positive Guard)

Classify every sentence's discourse voice before flagging contradictions and log excluded sentences in `false_positive_exclusions`:

| Voice Code | Cue Patterns | Adjudication Rule |
| :--- | :--- | :--- |
| `author_claim` | Study findings, Abstract/Conclusion assertions, Methods design declarations, Intro promises | Eligible for full cross-section contradiction and evidence-strength auditing |
| `attributed_citation` | `Author et al. (Year) reported...`, `prior work...`, `another synthesis claimed...`, `前人研究表明` | External author's view — **NEVER flag as internal self-contradiction** against this paper's Results |
| `explicit_hypothesis` | `We hypothesize...`, `Hypothetically...`, `under a hypothetical +4 C scenario`, `假设情形下` | Explicit conditional/future speculation — **NEVER flag as contradicting observed baseline values** |
| `control_or_sensitivity` | `negative control`, `abiotic blank`, `inactive control`, `placebo`, `sham`, `unexposed control`, `对照组` | Expected scientific contrast — verify Methods/Results-to-Table agreement and log positively as `consistent_confirmed` |
| `explicit_limitation` | `remain important limitations`, `we did not perform...`, `cannot establish causality`, `本研究局限在于` | Author-acknowledged boundary — **NEVER accuse authors of hiding it**; instead check whether Abstract/Conclusion downgraded claim strength accordingly |

## 4. Three-Tier Citation Availability Boundary

1. **`dangling_citation`**: An in-text numeric marker (e.g., `[9]`) has no matching entry in `References` -> verifiable internal defect (`verified_inconsistency`, typically `low`).
2. **`reference_entry_only_no_fulltext`**: Entry exists in `References`, but external full text is NOT bundled in `/input` -> **STRICTLY FORBIDDEN** to claim "citation does not support the sentence"; mark `reporting_omission_unverifiable` (`to_verify`) and record in `uncertainty`.
3. **`available_in_input`**: Cited source text IS supplied in `/input` -> compare both texts verbatim with dual anchors before adjudicating support or distortion.

## 5. Bidirectional Quote Grounding, Coordinate Precision & Zero-Fabrication Revisions

- **Exact Coordinates**: Cite exact anchor IDs (`D1.ABS.P01.S01`, `D2.TBL.P01.S01`, page/line/table row) rather than bare section names. Cross-section contradictions MUST specify two distinct anchors (`anchor_a != anchor_b`).
- **Original-Language Verbatim Quotes**: Every `quote` / `quote_a` / `quote_b` must be a contiguous original-language substring from `/input/*` matching its cited anchor (zero paraphrasing, translation, or ellipsis splicing).
- **Sentence-Level Revisions & Zero Numeric Fabrication**: Name the exact target anchor(s), supply concrete replacement wording or evidence requirement, state a verifiable `acceptance_criterion`, and **NEVER invent experimental counts, percentages, or `p`-values absent from `/input/*`**.
