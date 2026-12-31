"""Offline deterministic self-test matrix covering ZH + EN 4-turn pipelines and edge cases."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .bilingual_extractor import run_turn1_extract
from .review_finalizer import finalize_review


def _write_zh_demo(case_dir: Path) -> None:
    case_dir.mkdir(parents=True, exist_ok=True)
    case_json = {
        "case_id": "selftest-zh-clinical-audit",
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
    (case_dir / "case.json").write_text(json.dumps(case_json, ensure_ascii=False, indent=2), encoding="utf-8")
    paper = """# 摘要
共纳入 60 例患者，结果显示干预组缓解率提高 38.5%，证明新方案直接导致症状显著改善。

# 引言
本研究探讨饮食干预与代谢指标之间的关联，将在结果中评估混杂因素控制情况。

# 研究方法
本研究为回顾性观察性研究，未随机分组，主分析队列共纳入 50 例患者。
另设阴性对照组 10 例作为基线参照，其缓解率为 4.0%。

# 结果
表 1 显示主分析队列 50 例患者中缓解率为 26.0%（p = 0.082，95% CI [-1.5, 14.2]）。
王等（2021）在多中心研究中报告了 35.0% 的缓解率。
我们假设后续前瞻性试验可能进一步验证肠道菌群的潜在中介作用。

# 讨论
上述结果表明该干预措施显著改善并决定了所有人群的代谢结局。
分层混杂因素记录在本数据集中未报告。

# 结论
该饮食干预直接导致缓解率达到 38.5%，具有普遍适用性。
"""
    (case_dir / "manuscript.md").write_text(paper, encoding="utf-8")
    csv_txt = "group,n_cases,remission_pct,p_value\nintervention,25,26.0,0.082\nreference,25,12.0,1.000\ncontrol,10,4.0,1.000\n"
    (case_dir / "table1.csv").write_text(csv_txt, encoding="utf-8")


def _check_terminal(result_path: Path) -> tuple[bool, dict[str, Any]]:
    raw = result_path.read_bytes()
    if not (100 <= len(raw) <= 19000):
        return False, {"error": f"bad_size:{len(raw)}"}
    obj = json.loads(raw.decode("utf-8"))
    if obj.get("status") not in ("answered", "completed", "success"):
        return False, {"error": f"non_terminal_status:{obj.get('status')}"}
    return True, {"bytes": len(raw), "status": obj.get("status"), "findings": len(obj.get("cross_section_findings") or [])}


def run_selfcheck() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="rev_v4_selftest_") as td:
        root = Path(td)

        # Scenario 1: Chinese manuscript full 4-turn pipeline
        zh_in = root / "zh_case"
        zh_work = root / "zh_work"
        zh_out = root / "zh_out"
        _write_zh_demo(zh_in)
        t1 = run_turn1_extract(zh_in, zh_work, zh_out)
        t1_ok_r, _ = _check_terminal(zh_out / "result.json")
        t1_ok = t1.get("status") == "answered" and t1_ok_r and str(t1.get("language", "")).startswith("zh") and t1.get("chunk_count", 0) >= 1
        # Mock split Turn-3A files (verdicts + findings + rewrites)
        verdicts_obj = {
            "summary": "中文临床观察稿件存在样本量口径混用、表文百分比冲突、非显著p值误称显著、观察性设计因果越界及混杂记录缺失。",
            "facet_verdicts": [
                {"facet": "causal_strength_alignment", "verdict": "verified_inconsistency", "summary": "回顾性观察性研究使用了强因果动词。"},
            ],
            "false_positive_exclusions": [],
            "uncertainties": [],
        }
        findings_obj = {
            "cross_section_findings": [
                {
                    "finding_id": "SYN-001",
                    "facet": "causal_strength_alignment",
                    "flaw_type": "causal_vs_correlation_swap",
                    "verdict": "verified_inconsistency",
                    "severity": "critical",
                    "anchor_a": "ABS-001",
                    "quote_a": "共纳入 60 例患者，结果显示干预组缓解率提高 38.5%，证明新方案直接导致症状显著改善。",
                    "anchor_b": "MET-001",
                    "quote_b": "本研究为回顾性观察性研究，未随机分组，主分析队列共纳入 50 例患者。",
                    "issue": "回顾性观察性设计无法确立因果关系。",
                    "severity_basis": "直接影响主结论强度。",
                    "suggested_fix": "将“证明新方案直接导致症状显著改善”修改为“观察到与症状改善趋势存在相关，但受非随机设计限制尚不能确立因果关系”。",
                }
            ],
        }
        rewrites_obj = {
            "rewrite_table": [
                {
                    "原句": "共纳入 60 例患者，结果显示干预组缓解率提高 38.5%，证明新方案直接导致症状显著改善。",
                    "位置": "ABS-001",
                    "问题类型": "样本量混用/表文冲突/因果越界",
                    "修改建议": "改为：主分析队列共纳入 50 例患者（另设阴性对照 10 例），缓解率为 26.0%（p = 0.082），提示可能存在相关趋势但尚无统计学显著因果证据。",
                }
            ],
        }
        (zh_work / "rev_v4_verdicts.json").write_text(json.dumps(verdicts_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        (zh_work / "rev_v4_findings_1.json").write_text(json.dumps(findings_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        # Deliberately include a duplicate ID ("SYN-001") AND a leaked third-party citation ("王等（2021）35.0%")
        findings_2_obj = {
            "cross_section_findings": [
                {
                    "finding_id": "SYN-001",
                    "facet": "table_to_text_accuracy",
                    "flaw_type": "numeric_cross_section_conflict",
                    "verdict": "verified_inconsistency",
                    "severity": "critical",
                    "anchor_a": "RES-002",
                    "quote_a": "王等（2021）在多中心研究中报告了 35.0% 的缓解率。",
                    "anchor_b": "RES-001",
                    "quote_b": "表 1 显示主分析队列 50 例患者中缓解率为 26.0%（p = 0.082，95% CI [-1.5, 14.2]）。",
                    "issue": "王等（2021）报告的 35.0% 与表 1 的 26.0% 不一致。",
                    "severity_basis": "误判外部引用。",
                    "suggested_fix": "核对外部引用。",
                },
                {
                    "finding_id": "SYN-001",
                    "facet": "causal_strength_alignment",
                    "flaw_type": "scope_overclaim",
                    "verdict": "verified_inconsistency",
                    "severity": "major",
                    "anchor_a": "CON-001",
                    "quote_a": "该饮食干预直接导致缓解率达到 38.5%，具有普遍适用性。",
                    "anchor_b": "MET-001",
                    "quote_b": "本研究为回顾性观察性研究，未随机分组，主分析队列共纳入 50 例患者。",
                    "issue": "将单中心观察结果外推至普遍适用范围。",
                    "severity_basis": "外推范围超出样本。",
                    "suggested_fix": "将普遍适用性收窄为本研究 50 例队列观察范围。",
                },
            ]
        }
        (zh_work / "rev_v4_findings_2.json").write_text(json.dumps(findings_2_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        (zh_work / "rev_v4_rewrites.json").write_text(json.dumps(rewrites_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        # Mock Turn-3B Chinese report .md
        rep = (
            "# 深度中文同行评审报告\n\n"
            "## 句级修改建议表\n\n"
            "| 原句 | 位置 | 问题类型 | 修改建议 |\n"
            "| --- | --- | --- | --- |\n"
            "| 共纳入 60 例患者，结果显示干预组缓解率提高 38.5%，证明新方案直接导致症状显著改善。 | ABS-001 | 因果越界与表文冲突 | 改为分列主队列 50 例与对照 10 例，缓解率对齐 26.0% 并降级因果措辞。 |\n"
        )
        (zh_work / "rev_v4_report.md").write_text(rep, encoding="utf-8")
        t4 = finalize_review(zh_work, zh_out)
        ok_r, info_r = _check_terminal(zh_out / "result.json")
        zh_obj = json.loads((zh_out / "result.json").read_text(encoding="utf-8"))
        zh_f = zh_obj.get("cross_section_findings") or []
        f_ids = [f.get("finding_id") for f in zh_f]
        expected_ids = [f"F-{i:03d}" for i in range(1, len(zh_f) + 1)]
        ids_unique_seq = (len(f_ids) == len(set(f_ids))) and (f_ids == expected_ids)
        sev_sum = zh_obj.get("severity_summary") or {}
        expected_sev = {
            "critical": sum(1 for f in zh_f if f.get("severity") == "critical"),
            "major": sum(1 for f in zh_f if f.get("severity") == "major"),
            "minor": sum(1 for f in zh_f if f.get("severity") == "minor"),
            "info_consistent": sum(1 for f in zh_f if f.get("severity") == "info_consistent"),
        }
        sev_exact = (sev_sum == expected_sev)
        no_wang_leak = all("王等" not in json.dumps(f, ensure_ascii=False) for f in zh_f)
        ev_ids = [e.get("finding_id") for e in (zh_obj.get("evidence") or [])]
        ev_complete = (ev_ids == f_ids)
        cov = zh_obj.get("manuscript_coverage") or {}
        cov_ok = ("Results" in (cov.get("sections_present") or [])) and (cov.get("ocr_used") is False)
        # Verify cross-artifact 1:1 sync & zero symmetric-anchor duplicates
        import csv as _csv
        typed_obj = json.loads((zh_out / "typed-findings.json").read_text(encoding="utf-8"))
        typed_f = typed_obj.get("findings") or []
        with (zh_out / "cross-section-matrix.csv").open("r", encoding="utf-8", newline="") as _fh:
            matrix_rows = list(_csv.DictReader(_fh))
        artifacts_synced = (len(zh_f) == len(typed_f) == len(matrix_rows)) and (
            [f.get("finding_id") for f in typed_f] == f_ids
            and [r.get("finding_id") for r in matrix_rows] == f_ids
        )
        sym_keys = [
            (str(f.get("facet") or "").lower(), frozenset(x for x in (str(f.get("anchor_a") or ""), str(f.get("anchor_b") or "")) if x))
            for f in zh_f
        ]
        no_sym_dupes = len(sym_keys) == len(set(sym_keys))
        checks.append({
            "scenario": "zh_four_turn_pipeline",
            "ok": bool(t1_ok and t4.get("ok") and t4.get("signal") == "DONE_STOP_NOW" and ok_r and len(zh_f) >= 3 and ids_unique_seq and sev_exact and no_wang_leak and ev_complete and cov_ok and artifacts_synced and no_sym_dupes),
            "turn1_status": t1.get("status"),
            "turn4_signal": t4.get("signal"),
            "result": info_r,
            "exclusions": t4.get("exclusions_count"),
            "ids_unique_seq": ids_unique_seq,
            "sev_exact": sev_exact,
            "no_wang_leak": no_wang_leak,
            "ev_complete": ev_complete,
            "cov_ok": cov_ok,
            "artifacts_synced": artifacts_synced,
            "no_sym_dupes": no_sym_dupes,
        })

        # Scenario 2: English manuscript full 4-turn pipeline
        en_in = root / "en_case"
        en_work = root / "en_work"
        en_out = root / "en_out"
        en_in.mkdir(parents=True, exist_ok=True)
        (en_in / "case.json").write_text(json.dumps({"case_id": "selftest-en-demo"}, ensure_ascii=False), encoding="utf-8")
        (en_in / "paper.md").write_text(
            "# Abstract\nAcross n = 48 monitored plots, prevalence rose by 27.6% and proves warming directly drives collapse.\n"
            "# Introduction\nWe promise to assess wave exposure in Results.\n"
            "# Methods\nWe performed an observational survey across n = 40 plots without randomization.\n"
            "Negative baseline controls (n = 8) showed 2.5% background bleaching.\n"
            "# Results\nAcross n = 40 plots, prevalence increased by 19.4% (p = 0.091).\n"
            "Hughes et al. (2018) reported 31.0% bleaching.\n"
            "# Discussion\nWave exposure records were not reported.\n"
            "# Conclusion\nWarming significantly increases bleaching across all tropical basins.\n",
            encoding="utf-8",
        )
        t1_e = run_turn1_extract(en_in, en_work, en_out)
        t4_e = finalize_review(en_work, en_out)
        ok_e, info_e = _check_terminal(en_out / "result.json")
        checks.append({
            "scenario": "en_four_turn_pipeline",
            "ok": bool(t1_e.get("status") == "answered" and t4_e.get("ok") and ok_e and t4_e.get("findings_count", 0) >= 3),
            "result": info_e,
        })

        # Scenario 3: Clean manuscript (zero forced defects)
        cl_in = root / "clean_case"
        cl_work = root / "clean_work"
        cl_out = root / "clean_out"
        cl_in.mkdir(parents=True, exist_ok=True)
        (cl_in / "paper.md").write_text(
            "# 摘要\n本研究共纳入 30 例患者，观察到指标上升 12.0%。\n"
            "# 方法\n本研究为观察性队列，共纳入 30 例患者。\n"
            "# 结果\n30 例患者中指标上升 12.0%（p = 0.021）。\n"
            "# 结论\n上述指标与干预存在相关，仍需进一步验证。\n",
            encoding="utf-8",
        )
        run_turn1_extract(cl_in, cl_work, cl_out)
        finalize_review(cl_work, cl_out)
        cl_obj = json.loads((cl_out / "result.json").read_text(encoding="utf-8"))
        incons = [f for f in cl_obj.get("cross_section_findings", []) if f.get("verdict") == "verified_inconsistency"]
        checks.append({"scenario": "clean_manuscript_zero_forced", "ok": len(incons) == 0, "inconsistencies": len(incons)})

        # Scenario 4: Missing input directory
        miss_in = root / "does_not_exist"
        miss_work = root / "miss_work"
        miss_out = root / "miss_out"
        t1_m = run_turn1_extract(miss_in, miss_work, miss_out)
        t4_m = finalize_review(miss_work, miss_out)
        ok_m, _ = _check_terminal(miss_out / "result.json")
        checks.append({"scenario": "missing_input_graceful", "ok": bool(t1_m.get("ok") and t4_m.get("ok") and ok_m)})

        # Scenario 5: Empty directory
        emp_in = root / "empty_case"
        emp_in.mkdir(parents=True, exist_ok=True)
        emp_work = root / "emp_work"
        emp_out = root / "emp_out"
        t1_emp = run_turn1_extract(emp_in, emp_work, emp_out)
        t4_emp = finalize_review(emp_work, emp_out)
        ok_emp, _ = _check_terminal(emp_out / "result.json")
        checks.append({"scenario": "empty_dir_graceful", "ok": bool(t1_emp.get("ok") and t4_emp.get("ok") and ok_emp)})

    all_ok = all(c["ok"] for c in checks)
    return {"ok": all_ok, "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "checks": checks}
