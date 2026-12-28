# Severity Grading, Evidence Grounding, and Anti-False-Positive Rubric

## 1. Typed Finding Taxonomy

Every audit entry MUST be classified into one unambiguous category so reviewers never confuse reporting omissions or style preferences with verified errors:

| Category Code | Chinese Label | Definition | Evidence Burden |
| :--- | :--- | :--- | :--- |
| `factual_error` | 事实错误 | Direct arithmetic, directional, CI-bound, or verifiable numerical contradiction inside the manuscript | Verbatim quote(s) + exact arithmetic/logical proof |
| `cross_section_inconsistency` | 跨章节不一致 | Divergent sample sizes, effect estimates, units, or unfulfilled promises between Abstract, Intro, Methods, Results, Tables, and Conclusions | Dual-anchor quotes (`anchor_a != anchor_b`) whenever two sections conflict |
| `methodology_evidence_mismatch` | 方法证据不匹配 | Claim strength exceeds study design (e.g., causal assertion from cross-sectional data) or protocol violates standard framework (e.g., RoB 2 sum score) | Design declaration quote + overreaching claim quote |
| `unsupported_claim` | 证据不足 | Author assertion lacks supporting data, table/figure correspondence, or cited empirical backing within the supplied text | Claim quote + explicit check of where evidence was searched |
| `logical_leap` | 逻辑跳跃 | Premise-to-conclusion jump omitting necessary assumptions or ignoring obvious alternative explanations | Premise quote + conclusion quote |
| `advisory_suggestion` | 建议性意见 | Constructive reporting clarity or SAMPL hygiene improvement (e.g., adding exact p-value or 95% CI) that does not invalidate main findings | Pinpoint quote + concrete wording upgrade |
| `needs_verification` / `not_reported` | 待复核 / 未报告 | Missing external reference, unreadable scan region, or unreported detail where omission cannot be proven to mean non-execution | Exact scope boundary + what evidence is needed to resolve |
| `consistent_confirmed` | 一致确认 | Positive verification confirming cross-section numerical and logical alignment on a reviewed facet | Anchored quotes confirming agreement |

## 2. Three-Factor Explainable Severity Scale

Avoid assigning identical severity (e.g., all `"medium"`) across heterogeneous issues. Every non-positive finding must explicitly state:
1. **Conclusion Impact**: Does the flaw overturn, invert, or materially weaken the paper's central claim?
2. **Fixability**: Can it be fixed via targeted text/table reconciliation, or does it require new experiments/re-analysis?
3. **Reproducibility Impact**: Does it prevent an independent reader from reconstructing cohort size, analytical pipeline, or reported statistics?

- **`critical` / `high`**: Overturns or materially distorts primary conclusions, introduces arithmetic impossibility (inverted CI, broken PRISMA conservation, RoB 2 floor breach), or blocks cohort/method reproducibility.
- **`medium`**: Affects secondary claims, leaves an Introduction objective undelivered in Results, or creates localized ambiguity without collapsing the core result.
- **`low`**: Reporting hygiene (e.g., bare `NS` instead of exact `p`), minor label ambiguity, or advisory clarity improvements.
- **Uncertain / `not_reported` items**: Assign `"info"` or `"needs_verification"` rather than inflating to `"high"`/`"critical"`.

## 3. Anti-False-Positive Disambiguation Protocol

Before promoting any candidate discrepancy into a confirmed defect, verify framing status:
1. **Attributed Third-Party Citations**: Sentences attributing figures or claims to external authors (`Keller et al. (2021) reported...`, `前人研究表明...`) are NOT contradictions against the authors' own Results.
2. **Intentional Controls, Ablations & Sensitivity Analyses**: Divergent numbers in control, placebo, sham, ablation, or subgroup arms are expected scientific contrasts, not inconsistencies.
3. **Explicit Hypotheticals & Counterfactual Projections**: Conditional projections (`under a hypothetical +4 C scenario`, `假设情景下`) must not be flagged as contradicting observed baseline measurements.
4. **Honest Zero-Defect Verdicts**: Never invent defects to fill a quota. If a facet or entire manuscript passes every check cleanly, return `findings: []` alongside anchored `consistent_items`.

## 4. Sentence-Level Actionable Revision & Anti-Fabrication Rule

Every confirmed defect revision MUST specify:
- The exact target sentence/table cell to modify;
- Whether to reconcile a value to a verified in-manuscript figure, soften claim strength (e.g., causal -> associative), or disclose missing information as unreported;
- A verifiable **acceptance criterion** defining when the revision is complete;
- **Zero Numeric Fabrication**: Suggested rewrites MUST NEVER invent experimental counts, p-values, or effect sizes not present in the indexed manuscript.
