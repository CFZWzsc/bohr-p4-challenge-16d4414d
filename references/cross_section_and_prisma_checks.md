# Cross-Section Consistency & Domain-Standard Invariant Checks

## 1. Cross-Section Alignment Matrix

When reviewing a complete indexed manuscript (`/app/work/indexed_manuscript.md`), systematically cross-check six linkage pairs:

1. **Introduction Promises <-> Methods & Results Delivery**:
   - Extract every explicit research objective, hypothesis, and promised analysis from Introduction.
   - Verify each promised analysis has a corresponding Method specification AND an explicit Results entry; flag silent drops as `cross_section_inconsistency` (`medium` or `high` depending on centrality).
2. **Methods Design <-> Discussion/Conclusion Claim Strength**:
   - Cross-sectional, observational, retrospective, or ecological designs support association/correlation claims only unless a rigorous causal identification strategy (e.g., instrumental variable, randomized intervention) is explicitly executed and validated.
   - Flag causal overclaims (`proves`, `directly causes`, `证明了因果`) on observational designs as `methodology_evidence_mismatch`.
3. **Abstract <-> Results <-> Tables/Figures Numerical Conservation**:
   - Match sample sizes (`n`/`N`), primary percentages, effect sizes (`OR`, `HR`, `RR`, `SMD`, `r`, `R^2`, `AUC`), directions of change, and exact `p`-values across Abstract, Results prose, and Tables.
   - Verify every reported confidence interval satisfies `lower_bound <= point_estimate <= upper_bound`.
4. **Statistical Reporting Hygiene (SAMPL / APA JARS-Quant)**:
   - Check that statistical tests report group sample size `n`, appropriate center/spread (`Mean ± SD` or `Median [IQR]`), test statistic + `df`, exact two-sided `p`-value (avoid bare `NS` or bare `p < 0.05` except `p < 0.001`), standardized effect size with 95% CI, and multiplicity correction when multiple outcomes/hypotheses are tested.
   - Distinguish missing statistical reporting (`not_reported` / `advisory_suggestion`) from confirmed factual contradictions.

## 2. PRISMA 2020 Flow Arithmetic Conservation (Systematic Reviews)

Whenever a manuscript reports systematic review literature screening (text or flow table), verify all four conservation laws:

1. `records_identified - duplicates_removed == records_screened`
2. `records_screened - records_excluded_at_screening == reports_sought_or_assessed`
3. `reports_assessed_for_eligibility - reports_excluded_fulltext == studies_included`
4. `sum(itemized_fulltext_exclusion_reasons) == reports_excluded_fulltext`

Any non-zero residual without an explicit documented explanation (such as unretrieved reports accounted for separately) is a verifiable `factual_error`.

## 3. Cochrane RoB 2 Worst-Domain Floor (Randomized Trials)

Whenever Cochrane RoB 2 is used to appraise risk of bias:
- Assessment must be **outcome-specific** across the five mandatory domains: D1 (Randomization process), D2 (Deviations from intended interventions), D3 (Missing outcome data), D4 (Measurement of the outcome), D5 (Selection of the reported result).
- **Worst-Domain Floor**:
  - Any domain rated `High` -> Overall risk MUST be `High`.
  - No `High` domain, but one or more domains rated `Some concerns` -> Overall risk MUST be at least `Some concerns` (multiple `Some concerns` may elevate to `High` with justification).
  - Overall `Low` is permissible ONLY when all five domains are `Low`.
- **Forbidden Arithmetic Scoring**: Flag any attempt to sum RoB 2 domain ratings into a numeric total score (e.g., `4/5`) as `methodology_evidence_mismatch`.
- **No Information vs Not Done**: Treat `"No information"` as `not_reported`, never assuming an unreported step was omitted in execution.

## 4. GRADE 5-Down / 3-Up Certainty Logic

Whenever GRADE certainty ratings (`High`, `Moderate`, `Low`, `Very low`) appear:
- **Baseline**: Randomized trials start at `High`; observational studies start at `Low`.
- **Five Downgrade Domains**: Risk of bias, Inconsistency (heterogeneity $I^2$), Indirectness, Imprecision (wide CI / small sample), Publication bias.
- **Three Upgrade Domains (Observational ONLY)**: Large magnitude of effect, Dose-response gradient, Plausible residual confounding opposing the observed effect. Upgrading an RCT is invalid.
- Verify that the stated final certainty level reconciles arithmetically with baseline minus downgrades plus valid upgrades, clamped to `[Very low, High]`.
