# Cross-Section Consistency Matrix, Six Core Dimensions & Domain-Standard Invariants

## 1. Six Cross-Section Alignment Axes

Audit every complete indexed manuscript (`/app/work/indexed_manuscript.md`) across six bidirectional linkage axes, pairing distinct anchors (`anchor_a != anchor_b`) whenever sections diverge:

1. **Abstract <-> Results <-> Tables/Figures Numerical Conservation**:
   - Reconcile primary sample sizes (`screened` vs `excluded` vs `analytic n` vs `control n`), primary percentages, effect sizes (`OR`, `HR`, `RR`, `SMD`, `MD`, `r`, `R^2`, `AUC`), unit measurements, and exact `p`-values across prose and tables.
   - Verify interval arithmetic: `lower_bound <= point_estimate <= upper_bound` and `lower_bound <= upper_bound`.
2. **Statistical Significance & Null-Crossing CI Polarity**:
   - Flag **significance spin** (`high` / `factual_error`) whenever Results or Tables report `p >= 0.05`, a difference/percentage 95% CI spanning `0` (`lo < 0 < hi`), a ratio 95% CI (`OR/HR/RR`) spanning `1` (`lo < 1 < hi`), or explicit `"not statistically significant"`, while Abstract, Discussion, or Conclusion asserts `"statistically significant"` or `p < 0.01` / `p < 0.05`.
3. **Methods Design <-> Discussion/Conclusion Claim Strength**:
   - Observational, cross-sectional, retrospective, case-control, or non-randomized studies support **associational/correlational** claims only unless a validated causal identification design is executed.
   - Flag strong causal assertions (`proves`, `directly causes`, `causally increases/drives`, `直接导致`, `确证因果`) on observational designs as `methodology_evidence_mismatch` (`high`), while respecting negated/hedged phrasing (`cannot prove causality`).
4. **Introduction Promises <-> Methods/Results Delivery (& Discussion Omissions)**:
   - Track every explicit objective, sensitivity analysis, or stratified check promised in Introduction (`promise to`, `commit to delivering`, `additionally evaluate`, `本文旨在`).
   - Confirm explicit delivery in Methods and Results/Tables. If absent from Results and admitted omitted in Discussion (e.g., instrument/logger failure), pair the Introduction anchor (`anchor_a`) with the Discussion admission anchor (`anchor_b`).
5. **Tables/Figures <-> Prose & Control Arm Consistency**:
   - Cross-check control/baseline arms between Methods/Results and summary tables. When negative controls match accurately, record positive `consistent_confirmed` pairs rather than forcing false defects.
6. **Explicit Limitations <-> Conclusion Calibration**:
   - When Discussion/Limitations candidly discloses observational constraints or omitted analyses, verify that Abstract and Conclusion correspondingly temper claim strength rather than contradicting the stated limitations.

## 2. Six Mandatory Core Review Dimensions

Regardless of case-specific `review_facets`, ensure both the Markdown report and structured coverage ledger address all declared `review_facets` PLUS six core dimensions:

1. `factual_verification` (事实核验): Cohort counts, quantitative values, units, table-prose conservation, arithmetic consistency.
2. `citation_support` (引用支持): Reference completeness, dangling citation detection, and strict three-tier availability discipline.
3. `methodological_design` (方法设计): Design-to-claim scope alignment, control-arm role recognition, framework protocol validity.
4. `statistical_reporting` (统计报告): Effect sizes, 95% CIs, exact `p`-values, significance polarity, SAMPL transparency (without re-analyzing raw individual datasets).
5. `argument_chain` (论证链): Claim extraction, 5-voice isolation, inference validity, premise-conclusion links, cross-section coherence.
6. `academic_reporting_norms` (学术规范): Study-type disclosure, honest limitation alignment, verifiable reporting boundaries (excluding grammar copy-editing, plagiarism checks, or journal formatting).

## 3. SAMPL & APA JARS-Quant Reporting Hygiene

- Verify reported tests specify group `n`, appropriate location/dispersion (`Mean ± SD` or `Median [IQR]`), test statistic, exact `p`-value (prefer exact `p = 0.082` over bare `NS` or `p > 0.05`, except `p < 0.001`), and effect size with 95% CI.
- Classify bare `NS` / missing optional details as `advisory_suggestion` (`low`) or `not_reported` (`to_verify`) rather than inflating them to fatal errors.

## 4. PRISMA 2020 Flow Arithmetic Conservation (Systematic Reviews)

When systematic review literature screening counts appear, check all four conservation equations:
1. `records_identified - duplicates_removed == records_screened`
2. `records_screened - records_excluded_screening == reports_assessed`
3. `reports_assessed - reports_excluded_fulltext == studies_included`
4. `sum(itemized_fulltext_exclusion_reasons) == reports_excluded_fulltext`

Unexplained arithmetic residuals are verifiable `factual_error` findings (`high`).

## 5. Cochrane RoB 2 Worst-Domain Floor (Randomized Trials)

- Evaluate outcome-specific ratings across five mandatory domains (D1 Randomization, D2 Deviations, D3 Missing outcome data, D4 Outcome measurement, D5 Selective reporting).
- **Worst-Domain Floor**: Any `High` domain mandates Overall `High`; any `Some concerns` (with no `High`) mandates at least Overall `Some concerns`; Overall `Low` requires all five domains `Low`.
- **Forbidden Total Score**: Summing RoB 2 domains into an arithmetic score (e.g., `4/5`) is a `methodology_evidence_mismatch` (`high`).
- Distinguish `"No information"` (`not_reported`) from confirmed procedural omission.

## 6. GRADE 5-Down / 3-Up Certainty Logic

- **Baseline**: RCTs start at `High`; observational studies start at `Low`.
- **Five Downgrades**: Risk of bias, Inconsistency, Indirectness, Imprecision, Publication bias.
- **Three Upgrades (Observational ONLY)**: Large effect, Dose-response gradient, Opposing plausible residual confounding. Upgrading an RCT is invalid (`methodology_evidence_mismatch`).
- Reconcile stated final certainty arithmetically against `clamp(baseline - downgrades + valid_upgrades, Very low, High)`.
