#!/usr/bin/env python3
"""Thin CLI entrypoint for manuscript-argument-consistency-reviewer (index | audit | oneshot | --selftest)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from arg_consistency_review import (  # noqa: E402
    ClaimAlignmentEngine,
    CompanionArtifactPublisher,
    ManuscriptIndexer,
    ReviewContractAuditor,
    run_selftest_suite,
)

STDOUT_BYTE_CAP = 2048


def _emit_compact_json(payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode("utf-8")) > STDOUT_BYTE_CAP - 4:
        slim = {
            "ok": payload.get("ok"),
            "mode": payload.get("mode"),
            "case_id": payload.get("case_id"),
            "status": payload.get("status"),
            "bytes": payload.get("compacted_bytes") or payload.get("result_bytes"),
            "alerts": payload.get("alert_count"),
            "passed": payload.get("tests_passed"),
            "total": payload.get("tests_total"),
            "hard_errors": (payload.get("hard_errors") or [])[:3],
            "warnings": (payload.get("warnings") or [])[:3],
        }
        text = json.dumps(slim, ensure_ascii=False, separators=(",", ":"))
        if len(text.encode("utf-8")) > STDOUT_BYTE_CAP - 4:
            text = text[:1800]
    sys.stdout.write(text + "\n")


def _resolve_paths(
    input_arg: str | None,
    case_arg: str | None,
    work_arg: str | None,
    output_arg: str | None,
) -> tuple[Path, Path | None, Path, Path]:
    case_path = Path(case_arg).resolve() if case_arg else None
    if input_arg:
        input_dir = Path(input_arg).resolve()
    elif case_path is not None:
        input_dir = case_path.parent
    else:
        input_dir = Path("/input")

    if output_arg:
        out_p = Path(output_arg).resolve()
        if out_p.suffix.lower() == ".json":
            result_path = out_p
            out_dir = out_p.parent
        else:
            out_dir = out_p
            result_path = out_dir / "result.json"
    else:
        out_dir = Path("/app/output")
        result_path = out_dir / "result.json"

    work_dir = Path(work_arg).resolve() if work_arg else (out_dir.parent / "work")
    return input_dir, case_path, work_dir, result_path


def _cmd_index(input_dir: Path, case_path: Path | None, work_dir: Path, result_path: Path) -> int:
    out_dir = result_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    indexer = ManuscriptIndexer()
    corpus = indexer.index_directory(input_dir, case_path=case_path)
    idx_files = indexer.write_work_artifacts(corpus, work_dir)
    engine = ClaimAlignmentEngine()
    align = engine.analyze(corpus)
    al_files = engine.write_work_artifacts(corpus, align, work_dir)
    snap_path = CompanionArtifactPublisher.write_numeric_snapshots_csv(align.numeric_snapshots, out_dir)

    fallback_written = False
    if corpus.input_state in {"missing_input", "empty_input"}:
        auditor = ReviewContractAuditor()
        fb_obj = auditor.build_deterministic_oneshot_result(corpus, align)
        result_path.write_text(json.dumps(fb_obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        CompanionArtifactPublisher.write_fallback_report_md(corpus, align, fb_obj, out_dir)
        fallback_written = True

    _emit_compact_json(
        {
            "ok": True,
            "mode": "index",
            "case_id": corpus.case_id,
            "input_state": corpus.input_state,
            "recommended_status": corpus.contract_spec.recommended_complete_status,
            "documents": len(corpus.documents),
            "sentences": len(corpus.all_sentences),
            "tables": len(corpus.tables),
            "references": len(corpus.reference_entries),
            "snapshots": len(align.numeric_snapshots),
            "contract_keys": corpus.contract_keys,
            "alert_count": len(align.alerts),
            "consistent_pairs": len(align.consistent_pairs),
            "framing": align.framing_counts,
            "read_targets": corpus.read_targets,
            "fallback_written": fallback_written,
            "pre_rendered": [snap_path.name],
            "work_files": {
                "indexed_manuscript": Path(idx_files["indexed_manuscript_md"]).name,
                "audit_brief": Path(al_files["audit_brief_md"]).name,
            },
            "parse_warnings": corpus.parse_warnings[:3],
        }
    )
    return 0


def _cmd_audit(input_dir: Path, case_path: Path | None, work_dir: Path, result_path: Path, autofix: bool) -> int:
    indexer = ManuscriptIndexer()
    corpus = indexer.index_directory(input_dir, case_path=case_path)
    auditor = ReviewContractAuditor()
    rep = auditor.audit_result(corpus, result_path, autofix=autofix)
    summary = rep.to_compact_dict()
    summary["mode"] = "audit"
    summary["case_id"] = corpus.case_id
    summary["hard_errors"] = rep.hard_errors[:4]
    summary["warnings"] = rep.warnings[:4]
    summary["quote_snaps"] = rep.quote_snaps[:4]
    _emit_compact_json(summary)
    return 0


def _cmd_oneshot(input_dir: Path, case_path: Path | None, work_dir: Path, result_path: Path) -> int:
    out_dir = result_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    indexer = ManuscriptIndexer()
    corpus = indexer.index_directory(input_dir, case_path=case_path)
    if corpus.input_state not in {"missing_input", "empty_input"}:
        indexer.write_work_artifacts(corpus, work_dir)
    engine = ClaimAlignmentEngine()
    align = engine.analyze(corpus)
    if corpus.input_state not in {"missing_input", "empty_input"}:
        engine.write_work_artifacts(corpus, align, work_dir)
        CompanionArtifactPublisher.write_numeric_snapshots_csv(align.numeric_snapshots, out_dir)
    auditor = ReviewContractAuditor()
    draft = auditor.build_deterministic_oneshot_result(corpus, align)
    result_path.write_text(json.dumps(draft, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    CompanionArtifactPublisher.write_fallback_report_md(corpus, align, draft, out_dir)
    rep = auditor.audit_result(corpus, result_path, autofix=True)
    _emit_compact_json(
        {
            "ok": rep.ok,
            "mode": "oneshot",
            "case_id": corpus.case_id,
            "status": draft.get("status"),
            "findings": len(draft.get("findings") or draft.get("cross_section_findings") or []),
            "consistent_pairs": len(align.consistent_pairs),
            "result_bytes": rep.compacted_bytes,
            "companions": rep.companion_outputs,
            "hard_errors": rep.hard_errors[:3],
            "warnings": rep.warnings[:3],
        }
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Manuscript argument and cross-section consistency review CLI")
    ap.add_argument("command", nargs="?", choices=["index", "prepare", "audit", "verify", "oneshot"], default=None)
    ap.add_argument("--selftest", action="store_true", help="Run 10-scenario adversarial offline self-test suite")
    ap.add_argument("--input", dest="input_dir", default=None, help="Input directory containing case.json and manuscript")
    ap.add_argument("--case", dest="case_file", default=None, help="Direct path to case.json")
    ap.add_argument("--work", dest="work_dir", default=None, help="Working directory for indexed_manuscript.md and briefs")
    ap.add_argument("--output", "--out", dest="output_path", default=None, help="Output directory or result.json path")
    ap.add_argument("--autofix", action="store_true", help="Enable quote snapping (>=0.90), companion sync, and <=21.5KB compaction")
    return ap


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.selftest:
        report = run_selftest_suite()
        report["mode"] = "selftest"
        _emit_compact_json(report)
        return 0 if report.get("ok") else 1

    input_dir, case_path, work_dir, result_path = _resolve_paths(
        args.input_dir, args.case_file, args.work_dir, args.output_path
    )
    cmd = args.command or "oneshot"

    try:
        if cmd in {"index", "prepare"}:
            return _cmd_index(input_dir, case_path, work_dir, result_path)
        if cmd in {"audit", "verify"}:
            return _cmd_audit(input_dir, case_path, work_dir, result_path, autofix=args.autofix)
        return _cmd_oneshot(input_dir, case_path, work_dir, result_path)
    except Exception as exc:
        result_path.parent.mkdir(parents=True, exist_ok=True)
        fallback = {
            "case_id": "unknown",
            "status": "failed",
            "summary": f"Unhandled runtime exception: {type(exc).__name__}",
            "findings": [],
            "missing_information": [str(exc)],
            "uncertainty": [{"item": "runtime_error", "detail": str(exc)}],
        }
        result_path.write_text(json.dumps(fallback, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        _emit_compact_json({"ok": False, "mode": cmd, "status": "failed", "error": type(exc).__name__})
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
