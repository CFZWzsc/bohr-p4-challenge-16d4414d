"""Clean-room self-test matrix covering mixed, clean, missing, and overlay scenarios."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .analyzer import run_consistency_audit
from .finalizer import finalize_with_overlay
from .ingest import load_review_corpus
from .publisher import MAX_BRIEF_BYTES, MAX_RESULT_BYTES, publish_turn1_bundle


def _write_mixed_case(case_dir: Path, filename: str = "case.json") -> None:
    case_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "case_id": "selftest-mixed-review",
        "review_facets": [
            "cohort_sample_consistency",
            "causal_strength_alignment",
            "table_to_text_accuracy",
            "reporting_completeness",
        ],
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "manuscript_coverage": "object",
            "facet_verdicts": "array",
            "cross_section_findings": "array",
            "false_positive_exclusions": "array",
            "synchronized_revisions": "array",
            "evidence": "array",
            "sources": "array",
            "uncertainties": "array",
        },
    }
    (case_dir / filename).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (case_dir / "paper.md").write_text(
        "# Abstract\n"
        "Across n = 48 monitored reef quadrats, coral bleaching rose by 27.6% and proves that warming directly drives symbiont collapse.\n\n"
        "# Introduction\n"
        "We test whether thermal anomalies correlate with bleaching and promise to assess wave-exposure confounding in Results.\n\n"
        "# Methods\n"
        "We performed an observational transect survey across n = 40 living reef quadrats without thermal manipulation or randomization.\n"
        "Reference unheated lagoon quadrats (n = 8) served as negative baseline controls showing 2.5% background bleaching.\n\n"
        "# Results\n"
        "Across n = 40 living reef quadrats in Table 1, bleaching rose by 19.4% (p = 0.091).\n"
        "Earlier field work by Hughes et al. (2018) reported 31.0% severe bleaching.\n"
        "We hypothesize that parrotfish grazing could plausibly buffer recovery in future experiments.\n\n"
        "# Discussion\n"
        "These survey records prove that acute warming directly causes a 27.6% surge in bleaching.\n"
        "Stratified wave-exposure records were not reported in this dataset.\n\n"
        "# Conclusion\n"
        "Elevated temperature significantly and causally increases bleaching by 27.6%.\n",
        encoding="utf-8",
    )
    (case_dir / "rates.csv").write_text(
        "reef_group,n_quadrats,bleaching_pct,diff_pct,p_value\n"
        "warm_anomaly,20,34.2,19.4%,0.091\n"
        "cool_reference,20,14.8,0.0%,1.000\n"
        "lagoon_control,8,2.5,0.0%,1.000\n",
        encoding="utf-8",
    )


def _write_clean_case(case_dir: Path) -> None:
    case_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "case_id": "selftest-clean-review",
        "review_facets": ["cohort_sample_consistency", "causal_strength_alignment", "table_to_text_accuracy"],
        "output_contract": {
            "case_id": "string",
            "status": "string",
            "facet_verdicts": "array",
            "cross_section_findings": "array",
            "evidence": "array",
        },
    }
    (case_dir / "case.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (case_dir / "paper.md").write_text(
        "# Abstract\n"
        "In an observational survey of n = 20 tidal pools, algal cover rose by 12.0% under warmer water (p = 0.008).\n\n"
        "# Methods\n"
        "We ran an observational cross-sectional survey across n = 20 tidal pools without randomization.\n\n"
        "# Results\n"
        "Across n = 20 tidal pools, algal cover rose by 12.0% (p = 0.008).\n\n"
        "# Conclusion\n"
        "Higher water temperature is positively associated with algal cover across the surveyed pools.\n",
        encoding="utf-8",
    )


def run_selftest() -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="ctv_test_") as tmp:
        root = Path(tmp)

        # 1. Mixed defect case via case.json + overlay finalize
        c1, w1, o1 = root / "c1", root / "w1", root / "o1"
        _write_mixed_case(c1, "case.json")
        pub1 = publish_turn1_bundle(run_consistency_audit(load_review_corpus(c1)), load_review_corpus(c1), w1, o1)
        overlay_path = w1 / "agent_overlay.json"
        overlay_path.write_text(
            json.dumps({
                "summary_append": "Verified via Turn-2 brief check.",
                "overlay_notes": "All four facets covered cleanly.",
                "facet_notes": {"causal_strength_alignment": "Downgrade causal verbs to associational phrasing."},
            }),
            encoding="utf-8",
        )
        fin1 = finalize_with_overlay(w1, o1, autofix=True)
        ok1 = (
            pub1["status"] == "answered"
            and pub1["result_bytes"] <= MAX_RESULT_BYTES
            and pub1["brief_bytes"] <= MAX_BRIEF_BYTES
            and pub1["verdict_counts"]["verified_inconsistency"] >= 3
            and fin1["ok"]
            and fin1["overlay_merged"]
            and fin1["result_bytes"] <= MAX_RESULT_BYTES
        )
        results.append({"test": "mixed_case_and_overlay", "pass": bool(ok1), "finalize_ok": fin1["ok"]})

        # 2. input.json topology
        c2, w2, o2 = root / "c2", root / "w2", root / "o2"
        _write_mixed_case(c2, "input.json")
        corpus2 = load_review_corpus(c2)
        pub2 = publish_turn1_bundle(run_consistency_audit(corpus2), corpus2, w2, o2)
        ok2 = pub2["status"] == "answered" and pub2["case_id"] == "selftest-mixed-review"
        results.append({"test": "input_json_topology", "pass": bool(ok2)})

        # 3. Clean consistent manuscript (zero forced defects)
        c3, w3, o3 = root / "c3", root / "w3", root / "o3"
        _write_clean_case(c3)
        corpus3 = load_review_corpus(c3)
        pub3 = publish_turn1_bundle(run_consistency_audit(corpus3), corpus3, w3, o3)
        ok3 = pub3["status"] == "answered" and pub3["verdict_counts"]["verified_inconsistency"] == 0
        results.append({"test": "clean_manuscript_zero_forced_defects", "pass": bool(ok3)})

        # 4. Missing input path graceful handling
        missing = root / "does_not_exist"
        corpus4 = load_review_corpus(missing)
        pub4 = publish_turn1_bundle(run_consistency_audit(corpus4), corpus4, root / "w4", root / "o4")
        ok4 = pub4["ok"] and pub4["status"] == "missing_input"
        results.append({"test": "missing_input_graceful", "pass": bool(ok4)})

        # 5. Empty directory graceful handling
        empty = root / "empty"
        empty.mkdir()
        corpus5 = load_review_corpus(empty)
        pub5 = publish_turn1_bundle(run_consistency_audit(corpus5), corpus5, root / "w5", root / "o5")
        ok5 = pub5["ok"] and pub5["status"] == "insufficient_evidence"
        results.append({"test": "empty_dir_graceful", "pass": bool(ok5)})

    passed = sum(1 for r in results if r["pass"])
    return {"ok": passed == len(results), "passed": passed, "total": len(results), "cases": results}
