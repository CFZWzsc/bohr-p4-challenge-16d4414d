#!/usr/bin/env python3
"""Unified CLI for ClaimTrace Peer Review (Turn-1 audit | Turn-4 finalize | --selftest)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_ROOT = Path(__file__).resolve().parent
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))

from claim_trace_verifier import (  # noqa: E402
    finalize_with_overlay,
    load_review_corpus,
    publish_turn1_bundle,
    run_consistency_audit,
)
from claim_trace_verifier.selftest import run_selftest  # noqa: E402


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_skill.py", description="ClaimTrace deterministic peer-review CLI")
    parser.add_argument("mode", nargs="?", default="run", choices=["run", "finalize", "prepare", "verify"])
    parser.add_argument("--input", dest="input_dir", type=Path, default=None, help="Input directory containing case.json/input.json and manuscript files")
    parser.add_argument("--case", dest="case_path", type=Path, default=None, help="Explicit path to a case.json/input.json file or case directory")
    parser.add_argument("--work", dest="work_dir", type=Path, default=Path("/app/work"))
    parser.add_argument("--out", "--output", dest="out_dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--finalize", action="store_true", help="Run Turn-4 overlay merge and validation")
    parser.add_argument("--autofix", action="store_true", help="Snap minor quote drift and enforce <= 18,500 B limit")
    parser.add_argument("--selftest", action="store_true", help="Run offline deterministic self-test matrix")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    ns = _build_parser().parse_args(raw_args)

    if ns.selftest:
        report = run_selftest()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report.get("ok") else 1

    if ns.finalize or ns.mode in ("finalize", "verify"):
        verdict = finalize_with_overlay(ns.work_dir, ns.out_dir, autofix=bool(ns.autofix))
        print(json.dumps(verdict, ensure_ascii=False))
        return 0 if verdict.get("ok") else 1

    target = ns.case_path if ns.case_path is not None else (ns.input_dir if ns.input_dir is not None else Path("/input"))
    corpus = load_review_corpus(target)
    audit_payload = run_consistency_audit(corpus)
    summary = publish_turn1_bundle(audit_payload, corpus, ns.work_dir, ns.out_dir)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
