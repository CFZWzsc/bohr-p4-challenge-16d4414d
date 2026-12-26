#!/usr/bin/env python3
"""Three-state offline safe wrapper (normal / missing / empty -> always exit 0 with valid JSON)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PKG_DIR = Path(__file__).resolve().parents[1]
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from shencha_engine import (  # noqa: E402
    execute_selfcheck_suite,
    run_scan_stage,
    write_graceful_fallback_json,
)
from shencha_engine.doc_loader import decode_bytes_resilient  # noqa: E402


def _read_case_json(case_path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not case_path.is_file():
        return None, f"Case file not found: {case_path.name}"
    try:
        loaded = json.loads(decode_bytes_resilient(case_path.read_bytes()))
    except Exception as exc:
        return None, f"Case JSON unreadable: {type(exc).__name__}"
    if not isinstance(loaded, dict):
        return None, "Case JSON root is not an object"
    if not loaded:
        return {}, "Case JSON is an empty object {}"
    return loaded, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="run_skill_safe.py", description="Safe 3-state wrapper for LunzhengAuditor")
    ap.add_argument("--case", type=Path, default=None, help="Path to input case.json")
    ap.add_argument("--output", "--out", dest="output", type=Path, default=None, help="Output result.json path or directory")
    ap.add_argument("--selftest", action="store_true", help="Run built-in 10-scenario self-check suite")
    ns = ap.parse_args(argv)

    if ns.selftest:
        rep = execute_selfcheck_suite()
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep.get("ok") else 1

    case_path = ns.case or Path("/input/case.json")
    out_target = ns.output or Path("/app/output/result.json")
    out_json = (out_target / "result.json") if out_target.is_dir() else out_target
    out_dir = out_json.parent
    work_dir = out_dir.parent / "work"

    case_obj, err = _read_case_json(case_path)
    if err is not None:
        reason = "failed" if "unreadable" in err.lower() else "insufficient_input"
        payload = write_graceful_fallback_json(case_obj, out_json, reason, [err])
        print(json.dumps({"ok": True, "case_id": payload.get("case_id"), "status": payload.get("status")}, ensure_ascii=False))
        return 0

    # If sibling manuscript files exist alongside case.json, execute Stage-1 scan into work_dir
    scan_meta = run_scan_stage(case_path.parent, work_dir, out_dir)
    if not out_json.is_file():
        payload = write_graceful_fallback_json(
            case_obj,
            out_json,
            "partial",
            ["Stage-1 extraction finished; semantic review stage pending Agent authoring."],
        )
    else:
        payload = json.loads(decode_bytes_resilient(out_json.read_bytes()))

    print(
        json.dumps(
            {
                "ok": True,
                "case_id": payload.get("case_id"),
                "status": payload.get("status"),
                "sentences_anchored": scan_meta.get("sentences_anchored", 0),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
