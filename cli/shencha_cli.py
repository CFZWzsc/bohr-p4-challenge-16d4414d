#!/usr/bin/env python3
"""Unified CLI driver for LunzhengAuditor (scan | finalize --autofix | --selftest)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from shencha_engine import (  # noqa: E402
    execute_selfcheck_suite,
    run_finalize_stage,
    run_scan_stage,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shencha_cli.py",
        description="Deterministic manuscript scanner and non-blocking contract finalizer.",
    )
    parser.add_argument("--selftest", action="store_true", help="Execute 10-scenario offline verification suite")
    sub = parser.add_subparsers(dest="stage")

    p_scan = sub.add_parser("scan", help="Stage-1 deterministic extraction, anchoring, and brief generation")
    p_scan.add_argument("--input", type=Path, default=Path("/input"))
    p_scan.add_argument("--work", type=Path, default=Path("/app/work"))
    p_scan.add_argument("--out", "--output", dest="out", type=Path, default=Path("/app/output"))

    p_fin = sub.add_parser("finalize", help="Stage-3 non-blocking contract check, quote snap, 22 KiB compaction")
    p_fin.add_argument("--input", type=Path, default=Path("/input"))
    p_fin.add_argument("--work", type=Path, default=Path("/app/work"))
    p_fin.add_argument("--out", "--output", dest="out", type=Path, default=Path("/app/output"))
    p_fin.add_argument("--autofix", action="store_true", help="Apply non-destructive schema/quote/size fixes")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.selftest:
        report = execute_selfcheck_suite()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report.get("ok") else 1

    match args.stage:
        case "scan":
            summary = run_scan_stage(args.input, args.work, args.out)
            print(json.dumps(summary, ensure_ascii=False))
            return 0
        case "finalize":
            summary = run_finalize_stage(args.input, args.work, args.out, autofix=args.autofix)
            print(json.dumps(summary, ensure_ascii=False))
            return 0
        case _:
            print(json.dumps({"ok": False, "usage": "shencha_cli.py {scan|finalize|--selftest}"}, ensure_ascii=False))
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
