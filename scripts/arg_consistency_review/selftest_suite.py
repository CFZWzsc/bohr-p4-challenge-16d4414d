"""Adversarial offline self-test suite for manuscript indexing, alignment, and contract auditing."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .claim_alignment_engine import ClaimAlignmentEngine
from .manuscript_indexer import ManuscriptIndexer
from .review_contract_auditor import COMPACT_TARGET_BYTES, ReviewContractAuditor


def _write_case(root: Path, case_obj: dict[str, Any], manuscript_md: str, csv_text: str | None = None) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "manuscript.md").write_text(manuscript_md, encoding="utf-8")
    if csv_text is not None:
        (root / "table1.csv").write_text(csv_text, encoding="utf-8")


def _test_normal_defects_and_antifp(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t1_in"
    work_dir = base_tmp / "t1_work"
    out_dir = base_tmp / "t1_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    manuscript = """# Alpine Basin Runoff Trends

## Abstract
We analyzed a cross-sectional observational cohort of n = 84 alpine catchments and observed a 34.2% reduction in late-summer runoff. Our findings confirm that snowpack thinning directly causes downstream nitrate depletion.

## Introduction
We aim to evaluate seasonal runoff decline across elevation zones. We additionally evaluate multi-decadal isotopic fractionation signatures in basal meltwater.

## Methods
This cross-sectional observational study assembled hydrological gauge records from n = 76 alpine catchments monitored between 2005 and 2024. In the unexposed control group, runoff reduction remained 4.1% across the monitoring window.

## Results
Across all n = 76 catchments, mean late-summer runoff reduction was 26.8% (95% CI [22.4, 31.2], p = 0.002). Keller et al. (2021) reported a 52.0% reduction in maritime coastal basins. Under a hypothetical +4 C warming scenario, runoff reduction could reach 61.0%.

## Discussion
These observational results prove that snowpack thinning directly causes nitrate depletion in mountain rivers.
"""
    case_obj = {
        "case_id": "selftest-normal-defects",
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "summary": "string",
            "findings": "array",
            "consistent_items": "array",
        },
        "review_facets": ["cross_section_consistency", "causal_inference", "promise_delivery"],
    }
    _write_case(in_dir, case_obj, manuscript)

    indexer = ManuscriptIndexer()
    corpus = indexer.index_directory(in_dir)
    indexer.write_work_artifacts(corpus, work_dir)
    engine = ClaimAlignmentEngine()
    align = engine.analyze(corpus)
    engine.write_work_artifacts(corpus, align, work_dir)

    alert_types = {a.alert_type for a in align.alerts}
    assert "sample_size_mismatch" in alert_types, f"Missed sample size mismatch: {alert_types}"
    assert "cross_section_numeric_mismatch" in alert_types, f"Missed numeric mismatch: {alert_types}"
    assert "causal_overclaim_on_observational_design" in alert_types, f"Missed causal overclaim: {alert_types}"
    assert "unfulfilled_intro_promise" in alert_types, f"Missed intro promise gap: {alert_types}"

    # Verify ZERO false-positive alerts fired on control (4.1%), cited (52.0%), or hypothetical (61.0%)
    for al in align.alerts:
        joined = al.quote_a + " " + al.quote_b
        assert "52.0%" not in joined, f"False positive on attributed citation: {al}"
        assert "61.0%" not in joined, f"False positive on hypothetical scenario: {al}"
        assert "4.1%" not in joined, f"False positive on control group: {al}"

    # Simulate Agent-authored result.json with a slight spacing diff in quote to verify >=0.90 auto-snap
    auditor = ReviewContractAuditor()
    draft = auditor.build_deterministic_oneshot_result(corpus, align)
    assert draft["status"] == "completed", f"Unexpected status: {draft['status']}"
    draft["findings"][0]["quote"] = draft["findings"][0]["quote"].replace("n = 84", "n=84")
    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")

    audit_rep = auditor.audit_result(corpus, res_path, autofix=True)
    assert audit_rep.ok, f"Audit failed on normal case: {audit_rep.hard_errors}"
    assert audit_rep.quotes_snapped >= 1, f"Expected >=1 snapped quote, got {audit_rep.quotes_snapped}"
    assert audit_rep.compacted_bytes <= COMPACT_TARGET_BYTES
    return {"passed": True, "alerts": len(align.alerts), "snapped": audit_rep.quotes_snapped}


def _test_clean_zero_defect(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t2_in"
    out_dir = base_tmp / "t2_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    manuscript = """# Clean Soil Carbon Benchmark

## Abstract
In this randomized controlled trial of n = 60 soil plots, biochar amendment was associated with an 18.5% increase in organic carbon (p = 0.004).

## Introduction
We aim to quantify organic carbon increase under standardized biochar amendment across n = 60 plots.

## Methods
We conducted a randomized controlled trial across n = 60 plots with uniform sampling depth.

## Results
Across n = 60 plots, biochar amendment yielded an 18.5% organic carbon increase (95% CI [12.1, 24.9], p = 0.004).

## Conclusion
Biochar amendment yielded an 18.5% increase in soil organic carbon in this trial.
"""
    case_obj = {
        "case_id": "selftest-clean-zero-defect",
        "output_contract": {"case_id": "string", "status": "string", "findings": "array", "consistent_items": "array"},
    }
    _write_case(in_dir, case_obj, manuscript)

    corpus = ManuscriptIndexer().index_directory(in_dir)
    align = ClaimAlignmentEngine().analyze(corpus)
    assert len(align.alerts) == 0, f"Unexpected alerts on clean manuscript: {align.alerts}"

    auditor = ReviewContractAuditor()
    draft = auditor.build_deterministic_oneshot_result(corpus, align)
    assert draft["findings"] == [] and draft["status"] == "completed"
    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    audit_rep = auditor.audit_result(corpus, res_path, autofix=True)
    assert audit_rep.ok, f"Clean zero-defect audit failed: {audit_rep.hard_errors}"
    return {"passed": True, "findings": 0}


def _test_prisma_arithmetic(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t3_in"
    manuscript = """# Systematic Review Screening

## Methods
Following PRISMA 2020 guidelines, records identified through database searching totaled 420. After 85 duplicates were removed, 350 records were screened at title and abstract level.

## Results
Overall, 48 full-text articles were assessed for eligibility, and 32 full-text articles were excluded with reasons (wrong outcome n=12, no control n=9, duplicate cohort n=8), leaving 16 studies included in synthesis.
"""
    _write_case(in_dir, {"case_id": "selftest-prisma", "output_contract": {"case_id": "str", "status": "str"}}, manuscript)
    corpus = ManuscriptIndexer().index_directory(in_dir)
    align = ClaimAlignmentEngine().analyze(corpus)
    types = {a.alert_type for a in align.alerts}
    assert "prisma_flow_arithmetic_error" in types, f"Missed PRISMA flow mismatch: {types}"
    assert "prisma_exclusion_reason_sum_error" in types, f"Missed PRISMA reason sum mismatch: {types}"
    return {"passed": True, "prisma_alerts": len([a for a in align.alerts if a.alert_type.startswith("prisma_")])}


def _test_rob2_and_grade(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t4_in"
    manuscript = """# Risk of Bias and Certainty Appraisal

## Results
Cochrane RoB 2 assessment for Study Alpha yielded D1: Low, D2: Low, D3: High, D4: Low, D5: Some concerns, with overall RoB 2: Low and a total RoB 2 score = 4/5.
For observational cohort outcomes, GRADE certainty was downgraded by 1 for inconsistency yet rated High overall.
"""
    _write_case(in_dir, {"case_id": "selftest-rob2-grade", "output_contract": {"case_id": "str", "status": "str"}}, manuscript)
    corpus = ManuscriptIndexer().index_directory(in_dir)
    align = ClaimAlignmentEngine().analyze(corpus)
    types = {a.alert_type for a in align.alerts}
    assert "rob2_worst_domain_floor_violation" in types, f"Missed RoB 2 worst-domain floor: {types}"
    assert "rob2_forbidden_sum_scoring" in types, f"Missed RoB 2 sum scoring violation: {types}"
    assert "grade_certainty_arithmetic_mismatch" in types, f"Missed GRADE mismatch: {types}"
    return {"passed": True, "domain_alerts": sorted(types)}


def _test_missing_and_empty(base_tmp: Path) -> dict[str, Any]:
    indexer = ManuscriptIndexer()
    engine = ClaimAlignmentEngine()
    auditor = ReviewContractAuditor()

    c_miss = indexer.index_directory(base_tmp / "does_not_exist")
    assert c_miss.input_state == "missing_input"
    r_miss = auditor.build_deterministic_oneshot_result(c_miss, engine.analyze(c_miss))
    assert r_miss["status"] == "missing_input"

    empty_dir = base_tmp / "t5_empty"
    empty_dir.mkdir(parents=True, exist_ok=True)
    (empty_dir / "case.json").write_text("{}\n", encoding="utf-8")
    c_empty = indexer.index_directory(empty_dir)
    assert c_empty.input_state == "empty_input"
    r_empty = auditor.build_deterministic_oneshot_result(c_empty, engine.analyze(c_empty))
    assert r_empty["status"] == "empty_input"
    return {"passed": True, "missing_status": r_miss["status"], "empty_status": r_empty["status"]}


def _test_oversized_compaction_and_antifab(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t6_in"
    out_dir = base_tmp / "t6_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    manuscript = "## Results\nMeasured glacier mass loss was 14.6% across n = 32 basins (p = 0.008).\n"
    case_obj = {
        "case_id": "selftest-compact-fab",
        "output_contract": {"case_id": "str", "status": "str", "findings": "array", "summary": "str"},
    }
    _write_case(in_dir, case_obj, manuscript)
    corpus = ManuscriptIndexer().index_directory(in_dir)
    auditor = ReviewContractAuditor()

    # Part A: >28 KB lossless compaction preserving required keys, quotes, locators, verdicts
    oversized = {
        "case_id": "selftest-compact-fab",
        "status": "completed",
        "summary": "Verified glacier mass loss findings.",
        "findings": [
            {
                "finding_id": "F1",
                "category": "advisory_suggestion",
                "severity": "low",
                "severity_rationale": "Minor reporting clarification; does not alter main conclusion; easily fixable.",
                "locator": "D1.RES.P01.S01",
                "quote": "Measured glacier mass loss was 14.6% across n = 32 basins (p = 0.008).",
                "suggested_revision": "Add 95% CI alongside the reported 14.6% glacier mass loss across n = 32 basins.",
                "acceptance_criterion": "Confidence interval reported alongside point estimate.",
                "background_notes": "Verbose analytical commentary repeated for stress test. " * 60,
            }
        ],
        "extra_debug_trace": ["Repeated diagnostic log entry " + ("x" * 240) for _ in range(90)],
    }
    raw_bytes = len(json.dumps(oversized, ensure_ascii=False, indent=2).encode("utf-8"))
    assert raw_bytes > 25000, f"Expected >25KB test payload, got {raw_bytes}"
    p_big = out_dir / "big_result.json"
    p_big.write_text(json.dumps(oversized, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_big = auditor.audit_result(corpus, p_big, autofix=True)
    assert rep_big.ok and rep_big.compacted_bytes <= COMPACT_TARGET_BYTES, f"Compaction failed: {rep_big}"
    reloaded = json.loads(p_big.read_text(encoding="utf-8"))
    assert reloaded["findings"][0]["quote"] == "Measured glacier mass loss was 14.6% across n = 32 basins (p = 0.008)."
    assert reloaded["findings"][0]["locator"] == "D1.RES.P01.S01"

    # Part B: Reject ungrounded quote AND fabricated numeric value in revision
    bad = {
        "case_id": "selftest-compact-fab",
        "status": "completed",
        "summary": "Fabricated test.",
        "findings": [
            {
                "finding_id": "BAD1",
                "category": "factual_error",
                "severity": "high",
                "severity_rationale": "Affects conclusion.",
                "locator": "D1.RES.P01.S01",
                "quote": "Completely invented sentence never appearing in the paper whatsoever.",
                "suggested_revision": "Change sample size to n = 999 and update p = 0.0017.",
                "acceptance_criterion": "Numbers updated.",
            }
        ],
    }
    p_bad = out_dir / "bad_result.json"
    p_bad.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    rep_bad = auditor.audit_result(corpus, p_bad, autofix=False)
    assert not rep_bad.ok and rep_bad.quotes_ungrounded >= 1 and rep_bad.fabrication_warnings >= 1, f"Anti-fab failed: {rep_bad}"

    return {
        "passed": True,
        "raw_bytes": raw_bytes,
        "compacted_bytes": rep_big.compacted_bytes,
        "anti_fab_caught": rep_bad.fabrication_warnings,
    }


def run_selftest_suite() -> dict[str, Any]:
    tests = [
        ("normal_defects_antifp", _test_normal_defects_and_antifp),
        ("clean_zero_defect", _test_clean_zero_defect),
        ("prisma_arithmetic", _test_prisma_arithmetic),
        ("rob2_and_grade", _test_rob2_and_grade),
        ("missing_and_empty", _test_missing_and_empty),
        ("compaction_and_antifab", _test_oversized_compaction_and_antifab),
    ]
    results: dict[str, Any] = {}
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="arg_rev_selftest_") as td:
        base_tmp = Path(td)
        for name, fn in tests:
            try:
                results[name] = fn(base_tmp)
            except Exception as exc:
                all_ok = False
                results[name] = {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "ok": all_ok,
        "tests_passed": sum(1 for v in results.values() if v.get("passed")),
        "tests_total": len(tests),
        "details": results,
    }
