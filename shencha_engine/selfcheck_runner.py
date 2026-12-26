"""Offline 8-scenario deterministic self-verification suite for LunzhengAuditor."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .claim_indexer import run_scan_stage
from .models import RESULT_JSON_BYTE_CAP
from .report_finalizer import run_finalize_stage


def _sample_case_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "samples" / "seagrass_sediment_case"


def _case_1_seagrass_full_pipeline(root: Path) -> tuple[bool, str]:
    inp = root / "c1_in"
    wrk = root / "c1_work"
    out = root / "c1_out"
    shutil.copytree(_sample_case_dir(), inp)
    scan_res = run_scan_stage(inp, wrk, out)
    if not scan_res.get("ok") or (out / "result.json").exists():
        return False, "Stage-1 must succeed without pre-writing empty stub result.json"
    if scan_res.get("dangling_citations") != ["[9]"]:
        return False, f"Expected only [9] dangling, got {scan_res.get('dangling_citations')}"

    (out / "argument-review-report.md").write_text(
        "# 审查报告\n覆盖 sample_and_numeric_consistency、causal_vs_design_alignment、intro_promise_delivery、citation_evidence_boundary、false_positive_discipline。\n",
        encoding="utf-8",
    )
    sample_res = {
        "case_id": "seagrass-bluecarbon-audit-01",
        "status": "answered",
        "review_report": "已核查完整手稿与表1，详见 /app/output/argument-review-report.md。",
        "argument_map": [
            {
                "claim_id": "C01",
                "anchor": "[ABS-01]",
                "voice": "author_claim",
                "verbatim_quote": "dense seagrass meadows directly cause a 31.8% statistically significant increase in organic carbon burial",
            }
        ],
        "findings": [
            {
                "id": "F01",
                "facet": "sample_and_numeric_consistency",
                "verdict_class": "verified_defect",
                "severity": "high",
                "anchor_a": "[ABS-01]",
                "anchor_b": "[RES-01]",
                "quote_a": "31.8% statistically significant increase in organic carbon burial (p < 0.01)",
                "quote_b": "organic carbon burial was 14.6% higher in dense seagrass meadows than in sparse beds, which was not statistically significant",
                "suggested_fix": "将 [ABS-01] 与 [CON-01] 同步修改为表1实测值 14.6%（mean diff = +18.2 g C m-2 yr-1, 95% CI [-3.4, +39.8], p = 0.098），不再宣称统计显著。",
            }
        ],
        "cross_section_checks": [
            {
                "axis": "abstract_vs_results",
                "anchor_a": "[ABS-01]",
                "anchor_b": "[MET-02]",
                "verdict_class": "verified_defect",
                "summary": "摘要使用筛选样本 n=156，而方法与结果最终分析样本为 n=132。",
            }
        ],
        "citation_checks": [
            {"marker": "[9]", "verdict_class": "verified_defect", "detail": "悬空引用，文末无对应条目。"},
            {"marker": "[3]", "verdict_class": "unverified_or_omitted", "detail": "输入未附原文，标待复核。"},
        ],
        "false_positive_exclusions": [
            {
                "anchor": "[RES-03]",
                "voice": "control_or_sensitivity",
                "verbatim_quote": "Inert quartz median grain size (D50) served as a negative control and did not differ across canopy groups",
                "reason": "预设阴性对照，正文与表1一致，不构成缺陷。",
            }
        ],
        "coverage_map": {
            "files_read": ["manuscript_fulltext.md", "table1_estuary_metrics.csv"],
            "facets": ["factual_verification", "citation_support", "methodological_design", "statistical_reporting", "argument_chain", "academic_reporting_norms"],
        },
        "uncertainty": [
            {"kind": "external_fulltext_absent", "item": "[3]", "detail": "未附被引全文", "resolution": "待作者核对或补传原文"}
        ],
    }
    (out / "result.json").write_text(json.dumps(sample_res, ensure_ascii=False, indent=2), encoding="utf-8")
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    ok = (
        fin.get("ok") is True
        and fin.get("within_22kb_cap") is True
        and fin.get("quotes_verified") == fin.get("quotes_total")
        and len(fin.get("companions_synced") or []) >= 4
        and (out / "logic-review.md").is_file()
        and fin.get("status") == "answered"
    )
    return ok, f"quotes={fin.get('quotes_verified')}/{fin.get('quotes_total')} bytes={fin.get('result_json_bytes')}"


def _case_2_zero_defect_honest_empty_arrays(root: Path) -> tuple[bool, str]:
    inp = root / "c2_in"
    wrk = root / "c2_work"
    out = root / "c2_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(
        json.dumps(
            {
                "case_id": "clean-zero-defect-02",
                "review_facets": ["numeric_consistency", "causal_calibration"],
                "output_contract": {
                    "case_id": "string",
                    "status": {"type": "string", "enum": ["complete", "partial", "insufficient_input"]},
                    "review_report": "string",
                    "findings": "array",
                    "coverage_map": "object",
                    "uncertainty": "array",
                },
            }
        ),
        encoding="utf-8",
    )
    (inp / "paper.md").write_text(
        "# Abstract\nIn an observational survey of n = 80 plots, soil moisture was associated with 12.0% higher moss cover (p = 0.032).\n\n"
        "# Methods\nWe surveyed n = 80 plots observationally without experimental watering.\n\n"
        "# Results\nAcross n = 80 plots, moss cover was associated with a 12.0% increase (p = 0.032).\n",
        encoding="utf-8",
    )
    run_scan_stage(inp, wrk, out)
    (out / "argument-review-report.md").write_text("# 无缺陷一致性核验报告\nnumeric_consistency 与 causal_calibration 均一致。\n", encoding="utf-8")
    (out / "result.json").write_text(
        json.dumps(
            {
                "case_id": "clean-zero-defect-02",
                "status": "answered",
                "review_report": "全文一致，未发现真实缺陷。",
                "findings": [],
                "coverage_map": {"sections_checked": ["Abstract", "Methods", "Results"], "verified_consistent_count": 2},
                "uncertainty": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = (
        fin.get("ok") is True
        and persisted.get("status") == "complete"
        and persisted.get("findings") == []
        and persisted.get("uncertainty") == []
    )
    return ok, f"status={persisted.get('status')} findings={persisted.get('findings')}"


def _case_3_nested_hoist_and_quote_snap(root: Path) -> tuple[bool, str]:
    inp = root / "c3_in"
    wrk = root / "c3_work"
    out = root / "c3_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(
        json.dumps({"case_id": "hoist-snap-03", "output_contract": ["case_id", "status", "findings", "summary"]}),
        encoding="utf-8",
    )
    (inp / "paper.md").write_text(
        "# Results\nMean nitrate concentration reached 4.75 mg/L in summer runoff across n = 40 streams.\n",
        encoding="utf-8",
    )
    run_scan_stage(inp, wrk, out)
    # Misplace `summary` inside deliverables and introduce slight punctuation/spacing drift in quote
    (out / "result.json").write_text(
        json.dumps(
            {
                "case_id": "wrong-id",
                "status": "answered",
                "deliverables": {"summary": "嵌套摘要已提升至根层。"},
                "findings": [
                    {
                        "id": "F1",
                        "verbatim_quote": "Mean nitrate  concentration reached 4.75 mg/L in summer runoff across n = 40 stream",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = (
        persisted.get("case_id") == "hoist-snap-03"
        and "summary" in persisted
        and fin.get("quotes_verified") == 1
        and fin.get("quotes_snapped") == 1
    )
    return ok, f"hoisted={'summary' in persisted} snapped={fin.get('quotes_snapped')}"


def _case_4_same_anchor_and_fabricated_number_detection(root: Path) -> tuple[bool, str]:
    inp = root / "c4_in"
    wrk = root / "c4_work"
    out = root / "c4_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(
        json.dumps({"case_id": "guard-detect-04", "output_contract": {"case_id": "string", "status": "string", "findings": "array"}}),
        encoding="utf-8",
    )
    (inp / "paper.md").write_text("# Results\nObserved flow velocity was 1.8 m/s across 22 gauges.\n", encoding="utf-8")
    run_scan_stage(inp, wrk, out)
    (out / "result.json").write_text(
        json.dumps(
            {
                "case_id": "guard-detect-04",
                "status": "answered",
                "findings": [
                    {
                        "anchor_a": "[RES-01]",
                        "anchor_b": "[RES-01]",
                        "suggested_fix": "建议将流速改为 9.42 m/s 并补充样本 777 例。",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    warns = " | ".join(fin.get("warnings") or [])
    ok = ("same_anchor_pairs" in warns) and ("ungrounded_revision_numbers" in warns) and fin.get("non_blocking_exit_zero") is True
    return ok, f"warnings={fin.get('warnings')}"


def _case_5_compaction_over_22kb(root: Path) -> tuple[bool, str]:
    inp = root / "c5_in"
    wrk = root / "c5_work"
    out = root / "c5_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(
        json.dumps({"case_id": "compact-22kb-05", "output_contract": {"case_id": "string", "status": "string", "review_report": "string", "findings": "array"}}),
        encoding="utf-8",
    )
    (inp / "paper.md").write_text("# Results\nTotal dissolved phosphorus remained 0.42 mg/L.\n", encoding="utf-8")
    run_scan_stage(inp, wrk, out)
    bloated = {
        "case_id": "compact-22kb-05",
        "status": "answered",
        "review_report": "详尽中文审稿正文分析。" * 200,
        "findings": [
            {
                "id": f"F{i:02d}",
                "verbatim_quote": "Total dissolved phosphorus remained 0.42 mg/L.",
                "analysis": "冗长重复阐述段落用于触发无损压紧。" * 45,
            }
            for i in range(1, 22)
        ],
    }
    (out / "result.json").write_text(json.dumps(bloated, ensure_ascii=False, indent=2), encoding="utf-8")
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    final_sz = (out / "result.json").stat().st_size
    ok = final_sz <= RESULT_JSON_BYTE_CAP and (out / "extended-audit-appendix.json").is_file()
    return ok, f"final_bytes={final_sz} <= {RESULT_JSON_BYTE_CAP}"


def _case_6_missing_input_graceful(root: Path) -> tuple[bool, str]:
    wrk = root / "c6_work"
    out = root / "c6_out"
    res = run_scan_stage(root / "nonexistent_dir", wrk, out)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = (
        res.get("degraded_fallback_written") is True
        and persisted.get("status") == "insufficient_input"
        and len(persisted.get("missing_information") or []) >= 1
    )
    return ok, f"status={persisted.get('status')}"


def _case_7_empty_and_corrupt_case_json(root: Path) -> tuple[bool, str]:
    inp = root / "c7_in"
    wrk = root / "c7_work"
    out = root / "c7_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text("{corrupt json", encoding="utf-8")
    res = run_scan_stage(inp, wrk, out)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = res.get("degraded_fallback_written") is True and persisted.get("status") == "failed"
    return ok, f"status={persisted.get('status')}"


def _case_8_scanned_blank_pdf_detection(root: Path) -> tuple[bool, str]:
    inp = root / "c8_in"
    wrk = root / "c8_work"
    out = root / "c8_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(json.dumps({"case_id": "scan-pdf-08", "output_contract": {"case_id": "string", "status": "string", "missing_information": "array"}}), encoding="utf-8")
    # Minimal valid-header PDF shell containing zero text operators (simulating scan-only PDF)
    (inp / "scanned_paper.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF\n")
    res = run_scan_stage(inp, wrk, out)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = (
        res.get("degraded_fallback_written") is True
        and persisted.get("status") == "insufficient_input"
        and len(persisted.get("missing_information") or []) >= 1
    )
    return ok, f"status={persisted.get('status')} missing={persisted.get('missing_information')}"


def _case_9_slash_status_enum_and_author_year_citation(root: Path) -> tuple[bool, str]:
    inp = root / "c9_in"
    wrk = root / "c9_work"
    out = root / "c9_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(
        json.dumps(
            {
                "case_id": "slash-enum-ay-09",
                "output_contract": {
                    "case_id": "string",
                    "status": "complete / partial / failed / blocked / insufficient_input",
                    "review_report": "string",
                    "findings": "array",
                },
            }
        ),
        encoding="utf-8",
    )
    (inp / "paper.md").write_text(
        "# Introduction\nLin et al. (2022) reported rapid alpine permafrost thaw. Ghostson et al. (2021) claimed complete methane oxidation.\n\n"
        "# Results\nThaw depth averaged 1.42 m across n = 30 transects. Active layer thickness correlated with summer degree-days.\n\n"
        "# References\nLin H, Zhao Q (2022) Alpine permafrost dynamics across high plateaus. Cryosphere Res 14:11-23.\n",
        encoding="utf-8",
    )
    scan_res = run_scan_stage(inp, wrk, out)
    (out / "result.json").write_text(
        json.dumps(
            {
                "case_id": "slash-enum-ay-09",
                "status": "answered",
                "review_report": "已完成审查。",
                "findings": [
                    {
                        "id": "F1",
                        "problem_category": "normative_issue",
                        "verdict_class": "verified_defect",
                        "verbatim_quote": "Thaw depth averaged 1.42 m across n = 30 transects. Active layer thickness correlated with summer degree-days.",
                        "suggested_fix": "补齐 Ghostson et al. (2021) 的参考文献条目或删除孤立引文。",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ok = (
        "Ghostson et al. (2021)" in (scan_res.get("dangling_citations") or [])
        and persisted.get("status") == "complete"
        and fin.get("quotes_verified") == 1
        and "sources" in persisted
        and "change_log" in persisted
    )
    return ok, f"dangling={scan_res.get('dangling_citations')} status={persisted.get('status')}"


def _case_10_smart_compaction_preserves_revisions_and_paths(root: Path) -> tuple[bool, str]:
    inp = root / "c10_in"
    wrk = root / "c10_work"
    out = root / "c10_out"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(
        json.dumps(
            {
                "case_id": "smart-compact-10",
                "output_contract": {
                    "case_id": "string",
                    "status": "string",
                    "review_report": "string",
                    "report_file": {"type": "path", "value": "custom-audit-report.md"},
                    "findings": "array",
                },
            }
        ),
        encoding="utf-8",
    )
    (inp / "paper.md").write_text("# Results\nObserved leaf nitrogen was 2.15% across n = 48 saplings.\n", encoding="utf-8")
    run_scan_stage(inp, wrk, out)
    target_fix = "将摘要与结论中的叶片氮含量统一修改为结果节实测值 2.15%（n = 48），并将因果断言降级为相关性描述，确保两端数值与推论力度严格对齐。"
    (out / "argument-review-report.md").write_text("# 评审长文\n完整审稿说明。\n", encoding="utf-8")
    (out / "result.json").write_text(
        json.dumps(
            {
                "case_id": "smart-compact-10",
                "status": "answered",
                "review_report": "超长重复评审报告正文副本。" * 1200,
                "report_file": "custom-audit-report.md",
                "findings": [
                    {
                        "id": "F01",
                        "verbatim_quote": "Observed leaf nitrogen was 2.15% across n = 48 saplings.",
                        "suggested_fix": target_fix,
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    fin = run_finalize_stage(inp, wrk, out, autofix=True)
    persisted = json.loads((out / "result.json").read_text(encoding="utf-8"))
    preserved_fix = persisted["findings"][0]["suggested_fix"] == target_fix
    ok = (
        fin.get("within_22kb_cap") is True
        and preserved_fix
        and (out / "custom-audit-report.md").is_file()
        and (out / "logic-review.md").is_file()
    )
    return ok, f"bytes={fin.get('result_json_bytes')} fix_intact={preserved_fix}"


def execute_selfcheck_suite() -> dict[str, Any]:
    """Run all 10 offline adversarial & contract-compliance checks in an isolated temp dir."""
    tests = [
        ("T1_seagrass_full_pipeline", _case_1_seagrass_full_pipeline),
        ("T2_zero_defect_honest_empty_arrays", _case_2_zero_defect_honest_empty_arrays),
        ("T3_nested_hoist_and_quote_snap", _case_3_nested_hoist_and_quote_snap),
        ("T4_same_anchor_and_fabricated_num", _case_4_same_anchor_and_fabricated_number_detection),
        ("T5_compaction_under_22kb", _case_5_compaction_over_22kb),
        ("T6_missing_input_graceful", _case_6_missing_input_graceful),
        ("T7_corrupt_case_json_graceful", _case_7_empty_and_corrupt_case_json),
        ("T8_scanned_pdf_detection", _case_8_scanned_blank_pdf_detection),
        ("T9_slash_enum_and_author_year_cit", _case_9_slash_status_enum_and_author_year_citation),
        ("T10_smart_compact_and_path_sync", _case_10_smart_compaction_preserves_revisions_and_paths),
    ]
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="lunzheng_selftest_") as td:
        root = Path(td)
        for name, fn in tests:
            try:
                passed, detail = fn(root)
            except Exception as exc:
                passed, detail = False, f"{type(exc).__name__}: {exc}"
            results.append({"name": name, "pass": passed, "detail": detail})
    passed_count = sum(1 for r in results if r["pass"])
    return {
        "ok": passed_count == len(results),
        "passed": passed_count,
        "total": len(results),
        "tests": results,
    }
