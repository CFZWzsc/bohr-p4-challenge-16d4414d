# Example Task Specification (Synthetic Demonstration Fixture)

> Note: This directory is a synthetic demonstration fixture illustrating CLI usage and output structure; it is not an official evaluation case.

## Audit Objectives
1. **Cross-Section Numerical Alignment**: Verify sample sizes, discharge reductions, and confidence intervals across Abstract, Methods, Results, Discussion, and `runoff_summary.csv`.
2. **Introduction Promise Delivery**: Check whether all objectives declared in Introduction are executed in Methods and reported in Results.
3. **Method-to-Claim Calibration**: Assess whether causal statements in Discussion and Conclusion match the observational hydrological study design.
4. **Framing Disambiguation**: Confirm that reference control basins, attributed third-party literature citations, and explicit hypothetical warming projections are NOT falsely flagged as self-contradictions.
5. **Statistical Reporting Hygiene**: Note any non-exact `p`-values (`NS` / `p > 0.05`) separately as low-severity reporting suggestions rather than factual errors.

## Example CLI Invocation
```bash
python3 scripts/run_skill.py index --input examples/alpine_glacier_runoff_review --work /tmp/demo_work --output /tmp/demo_out
python3 scripts/run_skill.py oneshot --input examples/alpine_glacier_runoff_review --work /tmp/demo_work --output /tmp/demo_out
```
