"""Comprehensive 10-scenario positive and adversarial offline self-test suite."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .claim_alignment_engine import ClaimAlignmentEngine
from .companion_exporter import CompanionArtifactPublisher
from .manuscript_indexer import ManuscriptIndexer
from .review_contract_auditor import COMPACT_TARGET_BYTES, ReviewContractAuditor


def _write_case(root: Path, case_obj: dict[str, Any], manuscript_md: str, csv_text: str | None = None) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "case.json").write_text(json.dumps(case_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "manuscript.md").write_text(manuscript_md, encoding="utf-8")
    if csv_text is not None:
        (root / "table1.csv").write_text(csv_text, encoding="utf-8")


def _test_normal_defects_antifp_and_companions(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t1_in"
    work_dir = base_tmp / "t1_work"
    out_dir = base_tmp / "t1_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    manuscript = """# Alpine Basin Runoff Trends

## Abstract
We analyzed a cross-sectional observational cohort of n = 84 alpine catchments and observed a 34.2% statistically significant reduction in late-summer runoff (p < 0.01). Our findings confirm that snowpack thinning directly causes downstream nitrate depletion.

## Introduction
We aim to evaluate seasonal runoff decline across elevation zones. We additionally promise to evaluate multi-decadal isotopic fractionation signatures in the Results section.

## Methods
This cross-sectional observational study assembled hydrological gauge records from n = 76 alpine catchments monitored between 2005 and 2024 without randomization; 8 discontinuous gauges were excluded prior to analysis. In the unexposed control group, runoff reduction remained 4.1% across the monitoring window.

## Results
Across all n = 76 catchments, mean late-summer runoff reduction was 26.8% (95% CI [-2.4, 31.2], p = 0.089), which was not statistically significant. Keller et al. (2021) reported a 52.0% reduction in maritime coastal basins [1]. Under a hypothetical +4 C warming scenario, runoff reduction could reach 61.0%.

## Discussion
These observational results prove that snowpack thinning directly causes nitrate depletion in mountain rivers, whereas another synthesis reported 70% variance explained [9]. Multi-decadal isotopic fractionation signatures were not reported in this dataset.

## Conclusion
Snowpack thinning causally increases late-summer hydrological stress by 34.2%.

## References
[1] Keller A, Meyer B. Maritime basin runoff dynamics. Hydrology. 2021;12(3):10-22.
"""
    case_obj = {
        "case_id": "selftest-normal-defects",
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "summary": "string",
            "findings": "array",
            "consistent_items": "array",
            "false_positive_exclusions": "array",
            "citation_checks": "array",
        },
        "review_facets": ["cohort_sample_consistency", "causal_strength_alignment", "intro_promise_delivery", "citation_support"],
    }
    _write_case(in_dir, case_obj, manuscript)

    indexer = ManuscriptIndexer()
    corpus = indexer.index_directory(in_dir)
    indexer.write_work_artifacts(corpus, work_dir)
    engine = ClaimAlignmentEngine()
    align = engine.analyze(corpus)
    engine.write_work_artifacts(corpus, align, work_dir)
    CompanionArtifactPublisher.write_numeric_snapshots_csv(align.numeric_snapshots, out_dir)

    alert_types = {a.alert_type for a in align.alerts}
    assert "sample_size_mismatch" in alert_types, f"Missed sample size mismatch: {alert_types}"
    assert "cross_section_numeric_mismatch" in alert_types, f"Missed numeric mismatch: {alert_types}"
    assert "significance_spin_contradiction" in alert_types, f"Missed significance spin: {alert_types}"
    assert "causal_overclaim_on_observational_design" in alert_types, f"Missed causal overclaim: {alert_types}"
    assert "unfulfilled_intro_promise" in alert_types, f"Missed intro promise gap: {alert_types}"
    assert "dangling_citation" in alert_types, f"Missed dangling citation: {alert_types}"

    # Verify ZERO false-positive alerts fired on control (4.1%), cited (52.0%), or hypothetical (61.0%)
    for al in align.alerts:
        joined = al.quote_a + " " + al.quote_b
        assert "52.0%" not in joined, f"False positive on attributed citation: {al}"
        assert "61.0%" not in joined, f"False positive on hypothetical scenario: {al}"
        assert "4.1%" not in joined, f"False positive on control group: {al}"

    auditor = ReviewContractAuditor()
    draft = auditor.build_deterministic_oneshot_result(corpus, align)
    assert draft["status"] == "answered", f"Unexpected status: {draft['status']}"
    draft["findings"][0]["quote"] = draft["findings"][0]["quote"].replace("n = 84", "n=84")
    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")

    audit_rep = auditor.audit_result(corpus, res_path, autofix=True)
    assert audit_rep.ok, f"Audit failed on normal case: {audit_rep.hard_errors}"
    assert audit_rep.quotes_snapped >= 1, f"Expected >=1 snapped quote, got {audit_rep.quotes_snapped}"
    assert audit_rep.compacted_bytes <= COMPACT_TARGET_BYTES
    for fname in ("section-numeric-snapshots.csv", "cross-section-matrix.csv", "typed-findings.json", "synchronized-revisions.md"):
        assert (out_dir / fname).is_file(), f"Missing companion artifact: {fname}"
    return {"passed": True, "alerts": len(align.alerts), "snapped": audit_rep.quotes_snapped, "companions": len(audit_rep.companion_outputs)}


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
    assert draft["findings"] == [] and draft["status"] == "answered"
    res_path = out_dir / "result.json"
    res_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    audit_rep = auditor.audit_result(corpus, res_path, autofix=True)
    assert audit_rep.ok, f"Clean zero-defect audit failed: {audit_rep.hard_errors}"
    return {"passed": True, "findings": 0, "consistent_pairs": len(align.consistent_pairs)}


def _test_empty_required_contract_key_caught(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t3_empty_ck"
    out_dir = base_tmp / "t3_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_case(
        in_dir,
        {
            "case_id": "selftest-empty-ck",
            "output_contract": {"case_id": "string", "status": "string", "manuscript_coverage": "object", "findings": "array"},
        },
        "## Results\nSoil pH averaged 6.4 across n = 20 samples.\n",
    )
    corpus = ManuscriptIndexer().index_directory(in_dir)
    bad = {"case_id": "selftest-empty-ck", "status": "answered", "manuscript_coverage": {}, "findings": []}
    rp = out_dir / "result.json"
    rp.write_text(json.dumps(bad), encoding="utf-8")
    rep = ReviewContractAuditor().audit_result(corpus, rp, autofix=False)
    assert (not rep.ok) and "manuscript_coverage" in rep.empty_required_keys
    return {"passed": True, "caught_empty": rep.empty_required_keys}


def _test_identical_anchor_pair_caught(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t4_pair"
    out_dir = base_tmp / "t4_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_case(
        in_dir,
        {"case_id": "selftest-self-pair", "output_contract": {"case_id": "str", "status": "str", "findings": "array"}},
        "## Results\nMean flux reached 14.2 mmol across n = 24 sites.\n",
    )
    corpus = ManuscriptIndexer().index_directory(in_dir)
    bad = {
        "case_id": "selftest-self-pair",
        "status": "answered",
        "findings": [
            {
                "finding_id": "F1",
                "category": "cross_section_inconsistency",
                "severity": "medium",
                "anchor_a": "D1.RES.P01.S01",
                "anchor_b": "D1.RES.P01.S01",
                "quote": "Mean flux reached 14.2 mmol across n = 24 sites.",
                "severity_rationale": "Self-pair test rationale.",
                "suggested_revision": "Reconcile statement across distinct sections.",
                "acceptance_criterion": "Anchors match.",
            }
        ],
    }
    rp = out_dir / "result.json"
    rp.write_text(json.dumps(bad), encoding="utf-8")
    rep = ReviewContractAuditor().audit_result(corpus, rp, autofix=False)
    assert (not rep.ok) and rep.identical_anchor_pairs == 1
    return {"passed": True, "identical_pairs_blocked": rep.identical_anchor_pairs}


def _test_missing_declared_facet_caught(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t5_facet"
    out_dir = base_tmp / "t5_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_case(
        in_dir,
        {
            "case_id": "selftest-facet",
            "review_facets": ["cohort_sample_consistency", "citation_evidence_boundary"],
            "output_contract": {"case_id": "str", "status": "str", "summary": "str", "findings": "array"},
        },
        "## Results\nMean flux reached 14.2 mmol across n = 24 sites.\n",
    )
    corpus = ManuscriptIndexer().index_directory(in_dir)
    bad = {
        "case_id": "selftest-facet",
        "status": "answered",
        "summary": "Audited cohort_sample_consistency cleanly.",
        "findings": [],
    }
    rp = out_dir / "result.json"
    rp.write_text(json.dumps(bad), encoding="utf-8")
    rep = ReviewContractAuditor().audit_result(corpus, rp, autofix=False)
    assert (not rep.ok) and "citation_evidence_boundary" in rep.missing_facets
    return {"passed": True, "missing_facets_blocked": rep.missing_facets}


def _test_prisma_arithmetic(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t6_prisma"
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
    in_dir = base_tmp / "t7_rob2_grade"
    manuscript = """# Risk of Bias and Certainty Appraisal

## Results
Cochrane RoB 2 assessment for Study Alpha yielded D1: Low, D2: Low, D3: High, D4: Low, D5: Some concerns, with overall RoB 2: Low and a total RoB 2 score = 4/5.
For observational cohort outcomes, GRADE certainty was downgraded by 1 for inconsistency yet rated High overall.
"""
    _write_case(in_dir, {"case_id": "selftest-rob2-grade", "output_contract": {"case_id": "str", "status": "str"}}, manuscript)
    corpus = ManuscriptIndexer().index_directory(in_dir)
    align = ClaimAlignmentEngine().analyze(corpus)
    types = {a.alert_type for a in align.alerts}
    assert "rob2_worst_domain_floor_violation" in types
    assert "rob2_forbidden_sum_scoring" in types
    assert "grade_certainty_arithmetic_mismatch" in types
    return {"passed": True, "domain_alerts": sorted(types)}


def _test_dangling_vs_unverifiable_citations(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t8_cites"
    manuscript = """# Citation Boundary Check

## Introduction
Prior work examined coastal carbon stocks [1], while another review suggested higher turnover [7].

## References
[1] Howard J. Coastal carbon storage. Marine Ecology. 2017;15:42-50.
"""
    _write_case(in_dir, {"case_id": "selftest-cites", "output_contract": {"case_id": "str", "status": "str"}}, manuscript)
    corpus = ManuscriptIndexer().index_directory(in_dir)
    align = ClaimAlignmentEngine().analyze(corpus)
    by_marker = {c.citation_marker: c.availability for c in align.citation_checks}
    assert by_marker.get("[1]") == "reference_entry_only_no_fulltext"
    assert by_marker.get("[7]") == "dangling_citation"
    assert any(a.alert_type == "dangling_citation" and a.severity_hint == "low" for a in align.alerts)
    return {"passed": True, "citation_map": by_marker}


def _test_missing_empty_corrupt(base_tmp: Path) -> dict[str, Any]:
    indexer = ManuscriptIndexer()
    engine = ClaimAlignmentEngine()
    auditor = ReviewContractAuditor()

    c_miss = indexer.index_directory(base_tmp / "does_not_exist")
    assert c_miss.input_state == "missing_input"
    r_miss = auditor.build_deterministic_oneshot_result(c_miss, engine.analyze(c_miss))
    assert r_miss["status"] == "missing_input"

    empty_dir = base_tmp / "t9_empty"
    empty_dir.mkdir(parents=True, exist_ok=True)
    (empty_dir / "case.json").write_text("{}\n", encoding="utf-8")
    c_empty = indexer.index_directory(empty_dir)
    assert c_empty.input_state == "empty_input"
    r_empty = auditor.build_deterministic_oneshot_result(c_empty, engine.analyze(c_empty))
    assert r_empty["status"] == "empty_input"

    corrupt_dir = base_tmp / "t9_corrupt"
    corrupt_dir.mkdir(parents=True, exist_ok=True)
    (corrupt_dir / "case.json").write_text("{broken json", encoding="utf-8")
    c_corrupt = indexer.index_directory(corrupt_dir)
    assert c_corrupt.input_state == "empty_input" and c_corrupt.parse_warnings
    return {"passed": True, "states": [r_miss["status"], r_empty["status"], c_corrupt.input_state]}


def _test_oversized_compaction_and_antifab(base_tmp: Path) -> dict[str, Any]:
    in_dir = base_tmp / "t10_in"
    out_dir = base_tmp / "t10_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    manuscript = "## Results\nMeasured glacier mass loss was 14.6% across n = 32 basins (p = 0.008).\n"
    case_obj = {
        "case_id": "selftest-compact-fab",
        "output_contract": {"case_id": "str", "status": "str", "findings": "array", "summary": "str"},
    }
    _write_case(in_dir, case_obj, manuscript)
    corpus = ManuscriptIndexer().index_directory(in_dir)
    auditor = ReviewContractAuditor()

    # Part A: >28 KB lossless compaction + benign editorial numbers allowed (Table 1, Section 3, p < 0.05)
    oversized = {
        "case_id": "selftest-compact-fab",
        "status": "answered",
        "summary": "Verified glacier mass loss findings.",
        "findings": [
            {
                "finding_id": "F1",
                "category": "advisory_suggestion",
                "severity": "low",
                "severity_rationale": "Minor reporting clarification; does not alter main conclusion; easily fixable.",
                "locator": "D1.RES.P01.S01",
                "quote": "Measured glacier mass loss was 14.6% across n = 32 basins (p = 0.008).",
                "suggested_revision": "In Section 3 and Table 1 (2024), add 95% CI alongside 14.6% mass loss (n = 32, p = 0.008 < 0.05).",
                "acceptance_criterion": "Confidence interval reported alongside point estimate.",
                "background_notes": "Verbose analytical commentary repeated for stress test. " * 60,
            }
        ],
        "extra_debug_trace": ["Repeated diagnostic log entry " + ("x" * 240) for _ in range(90)],
    }
    raw_bytes = len(json.dumps(oversized, ensure_ascii=False, indent=2).encode("utf-8"))
    assert raw_bytes > 25000
    p_big = out_dir / "result.json"
    p_big.write_text(json.dumps(oversized, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_big = auditor.audit_result(corpus, p_big, autofix=True)
    assert rep_big.ok and rep_big.compacted_bytes <= COMPACT_TARGET_BYTES, f"Compaction failed: {rep_big}"
    reloaded = json.loads(p_big.read_text(encoding="utf-8"))
    assert reloaded["findings"][0]["quote"] == "Measured glacier mass loss was 14.6% across n = 32 basins (p = 0.008)."

    # Part A2: Massive dirty 45-finding stress payload (>55 KB) still compacts strictly <= 21,500 B
    stress_findings = [
        {
            "finding_id": f"STRESS-{i:02d}",
            "category": "advisory_suggestion",
            "severity": "low",
            "severity_rationale": {"impacts_core_conclusion": False, "remediable_by_text_edit": True, "impacts_reproducibility": False},
            "locator": "D1.RES.P01.S01",
            "quote": "Measured glacier mass loss was 14.6% across n = 32 basins (p = 0.008).",
            "summary": f"Stress finding #{i} evaluating cross-section glacier runoff narrative clarity and reporting alignment. " * 6,
            "suggested_revision": "Add 95% CI alongside the reported 14.6% glacier mass loss across n = 32 basins.",
            "acceptance_criterion": "Confidence interval reported alongside point estimate.",
        }
        for i in range(1, 46)
    ]
    stress_obj = {
        "case_id": "selftest-compact-fab",
        "status": "answered",
        "summary": "Massive stress payload test.",
        "findings": stress_findings,
    }
    p_stress = out_dir / "stress_result.json"
    p_stress.write_text(json.dumps(stress_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_stress = auditor.audit_result(corpus, p_stress, autofix=True)
    assert rep_stress.ok and rep_stress.compacted_bytes <= COMPACT_TARGET_BYTES, f"Stress compaction failed: {rep_stress}"

    # Part B: Reject ungrounded quote AND fabricated experimental number in revision
    bad = {
        "case_id": "selftest-compact-fab",
        "status": "answered",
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
    assert (not rep_bad.ok) and rep_bad.quotes_ungrounded >= 1 and rep_bad.fabrication_warnings >= 1

    return {
        "passed": True,
        "raw_bytes": raw_bytes,
        "compacted_bytes": rep_big.compacted_bytes,
        "anti_fab_caught": rep_bad.fabrication_warnings,
    }


def run_selftest_suite() -> dict[str, Any]:
    tests = [
        ("normal_defects_antifp_companions", _test_normal_defects_antifp_and_companions),
        ("clean_zero_defect", _test_clean_zero_defect),
        ("empty_required_contract_key", _test_empty_required_contract_key_caught),
        ("identical_anchor_pair", _test_identical_anchor_pair_caught),
        ("missing_declared_facet", _test_missing_declared_facet_caught),
        ("prisma_arithmetic", _test_prisma_arithmetic),
        ("rob2_and_grade", _test_rob2_and_grade),
        ("dangling_vs_unverifiable_cites", _test_dangling_vs_unverifiable_citations),
        ("missing_empty_corrupt_3state", _test_missing_empty_corrupt),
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
