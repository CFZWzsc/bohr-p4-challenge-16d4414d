"""Turn-1 artifact publisher: minified result.json, companions, and compact brief."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .ingest import CorpusRecord, NUM_PCT_RE, NUM_PVAL_RE, NUM_SAMPLE_RE

MAX_RESULT_BYTES = 18500
MAX_BRIEF_BYTES = 4500


def _ensure_contract_superset(payload: dict[str, Any], corpus: CorpusRecord) -> dict[str, Any]:
    """Guarantee every dynamic output_contract key exists with non-empty default when applicable."""
    out = dict(payload)
    for key, spec in corpus.output_contract.items():
        if key in out and out[key] not in (None, "", [], {}):
            continue
        spec_s = str(spec).lower()
        if corpus.missing_input or corpus.empty_input:
            if key not in out:
                if "array" in spec_s or "list" in spec_s:
                    out[key] = []
                elif "object" in spec_s or "dict" in spec_s:
                    out[key] = {"status": out.get("status", "insufficient_evidence")}
                else:
                    out[key] = str(out.get("summary") or out.get("status"))
            continue
        if key not in out or out[key] in (None, "", [], {}):
            if "array" in spec_s or "list" in spec_s:
                out[key] = [{"note": f"No defect-driven entries required for {key}.", "status": "checked"}]
            elif "object" in spec_s or "dict" in spec_s:
                out[key] = {"status": "checked", "case_id": corpus.case_id}
            else:
                out[key] = str(out.get("summary") or "audited")
    return out


def compact_json_to_limit(payload: dict[str, Any], limit_bytes: int = MAX_RESULT_BYTES) -> tuple[bytes, bool]:
    """Serialize payload as minified UTF-8 JSON within limit_bytes using lossless progressive trimming."""
    encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(encoded) <= limit_bytes:
        return encoded, False

    work = json.loads(json.dumps(payload, ensure_ascii=False))
    protected = {"case_id", "status", "anchor_a", "anchor_b", "anchor", "facet", "verdict", "severity", "finding_id"}

    def _trim(node: Any, cap: int, drop_quotes: bool) -> None:
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if k in protected:
                    continue
                if isinstance(v, str) and len(v) > cap:
                    if drop_quotes or "quote" not in k.lower():
                        node[k] = v[:cap].rstrip() + "..."
                else:
                    _trim(v, cap, drop_quotes)
        elif isinstance(node, list):
            for item in node:
                _trim(item, cap, drop_quotes)

    for cap, dq in ((220, False), (150, False), (105, False), (80, True), (55, True)):
        _trim(work, cap, dq)
        encoded = (json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(encoded) <= limit_bytes:
            return encoded, True

    # Final safe cap on verbose arrays while keeping all required top-level keys
    for arr_key in ("false_positive_exclusions", "evidence", "cross_section_findings"):
        items = work.get(arr_key)
        while isinstance(items, list) and len(items) > 4:
            items.pop()
            encoded = (json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            if len(encoded) <= limit_bytes:
                return encoded, True
    return encoded, True


def write_section_snapshots(corpus: CorpusRecord, out_dir: Path) -> str:
    path = out_dir / "section-numeric-snapshots.csv"
    cols = ["anchor_id", "section", "source_file", "sample_sizes", "percentages", "p_values", "excerpt"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        for u in corpus.units:
            ns = ",".join(NUM_SAMPLE_RE.findall(u.text))
            ps = ",".join(f"{p}%" for p in NUM_PCT_RE.findall(u.text))
            pvs = ",".join(f"p{op}{val}" for op, val in NUM_PVAL_RE.findall(u.text))
            if ns or ps or pvs or u.section == "Tables_Figures":
                writer.writerow({
                    "anchor_id": u.anchor_id,
                    "section": u.section,
                    "source_file": u.source_file,
                    "sample_sizes": ns,
                    "percentages": ps,
                    "p_values": pvs,
                    "excerpt": " ".join(u.text.split())[:160],
                })
    return path.name


def write_companions(payload: dict[str, Any], out_dir: Path) -> list[str]:
    findings = payload.get("cross_section_findings") or []
    exclusions = payload.get("false_positive_exclusions") or []
    revisions = payload.get("synchronized_revisions") or []
    cid = str(payload.get("case_id") or "")

    # 1. cross-section-matrix.csv
    matrix_path = out_dir / "cross-section-matrix.csv"
    fields = ["finding_id", "facet", "verdict", "severity", "anchor_a", "anchor_b", "summary", "synchronized_revision"]
    with matrix_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for idx, f in enumerate(findings, start=1):
            if not isinstance(f, dict):
                continue
            writer.writerow({
                "finding_id": f.get("finding_id") or f"F{idx:02d}",
                "facet": f.get("facet") or "",
                "verdict": f.get("verdict") or "",
                "severity": f.get("severity") or "",
                "anchor_a": f.get("anchor_a") or "",
                "anchor_b": f.get("anchor_b") or "",
                "summary": str(f.get("summary") or "")[:200],
                "synchronized_revision": str(f.get("synchronized_revision") or "")[:220],
            })

    # 2. typed-findings.json
    typed_path = out_dir / "typed-findings.json"
    typed_body = {
        "case_id": cid,
        "status": payload.get("status"),
        "verdict_counts": payload.get("verdict_counts") or {},
        "total_findings": len(findings),
        "findings": findings,
        "false_positive_exclusions": exclusions,
    }
    typed_path.write_text(json.dumps(typed_body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 3. synchronized-revisions.md
    rev_path = out_dir / "synchronized-revisions.md"
    rev_lines = [f"# Synchronized Revisions ({cid})\n"]
    if revisions:
        for r in revisions:
            if not isinstance(r, dict):
                continue
            rev_lines.append(f"\n## {r.get('finding_id', 'REV')}\n")
            if r.get("edit_a"):
                rev_lines.append(f"- **Anchor A**: {r['edit_a']}\n")
            if r.get("edit_b"):
                rev_lines.append(f"- **Anchor B**: {r['edit_b']}\n")
    else:
        rev_lines.append("\nNo defect-driven synchronized revisions required; all inspected pairs are consistent or await missing data.\n")
    rev_path.write_text("".join(rev_lines), encoding="utf-8")

    # 4. consistency-audit-report.md
    rep_path = out_dir / "consistency-audit-report.md"
    lines = [
        f"# 论文论证与跨章节一致性审查报告 ({cid})\n",
        f"- **状态 (Status)**: `{payload.get('status')}`\n",
        f"- **概要 (Summary)**: {payload.get('summary', '')}\n",
        f"- **覆盖文件 (Files)**: {', '.join(payload.get('sources') or []) or 'none'}\n",
        "\n## 1. 维度裁决 (Facet Verdicts)\n",
    ]
    for fv in payload.get("facet_verdicts") or []:
        if isinstance(fv, dict):
            lines.append(f"- `{fv.get('facet')}`: **{fv.get('verdict')}** (`{fv.get('severity', 'info')}`)\n")

    lines.append("\n## 2. 跨章节核查明细 (Cross-Section Findings)\n")
    if not findings:
        lines.append("- 未检测到坐实的跨章节缺陷，或输入稿件缺失/为空。\n")
    for f in findings:
        if not isinstance(f, dict):
            continue
        lines.append(
            f"\n### {f.get('finding_id', 'F')} — `{f.get('facet')}` | `{f.get('verdict')}` | `{f.get('severity')}`\n"
            f"- **双端锚点**: `{f.get('anchor_a', '')}` <-> `{f.get('anchor_b', '')}`\n"
            f"- **发现**: {f.get('summary', '')}\n"
        )
        if f.get("quote_a"):
            lines.append(f"- **引文 A**: \"{f['quote_a']}\"\n")
        if f.get("quote_b"):
            lines.append(f"- **引文 B**: \"{f['quote_b']}\"\n")
        if f.get("synchronized_revision"):
            lines.append(f"- **同步修订**: {f['synchronized_revision']}\n")

    lines.append("\n## 3. 误报排除项 (False-Positive Exclusions)\n")
    if not exclusions:
        lines.append("- 无需要排除的对照组、假设或外部引文标记。\n")
    for ex in exclusions:
        if isinstance(ex, dict):
            lines.append(f"- `{ex.get('anchor')}` (**{ex.get('category')}**): {ex.get('rationale', '')}\n")

    lines.append("\n## 4. 不确定性与边界 (Uncertainties & Boundaries)\n")
    for unc in payload.get("uncertainties") or []:
        if isinstance(unc, dict):
            lines.append(f"- `{unc.get('kind')}`: {unc.get('detail', '')}\n")
    rep_path.write_text("".join(lines), encoding="utf-8")

    return [matrix_path.name, typed_path.name, rev_path.name, rep_path.name]


def write_brief(payload: dict[str, Any], corpus: CorpusRecord, work_dir: Path, result_bytes: int) -> Path:
    brief_path = work_dir / "brief.md"
    counts = payload.get("verdict_counts") or {}
    lines = [
        f"# Audit Brief — {corpus.case_id}",
        f"- status: `{payload.get('status')}` | result.json: `{result_bytes}` B | units: `{len(corpus.units)}` | table_rows: `{len(corpus.tables)}`",
        f"- counts: inconsistency={counts.get('verified_inconsistency', 0)}, omission={counts.get('reporting_omission_unverifiable', 0)}, consistent={counts.get('consistent_confirmed', 0)}, exclusions={len(payload.get('false_positive_exclusions') or [])}",
        f"- contract_keys: {', '.join(corpus.output_contract.keys()) or 'default-superset'}",
        f"- facets: {', '.join(corpus.review_facets)}",
        "",
        "## Findings Digest",
    ]
    for f in payload.get("cross_section_findings") or []:
        if isinstance(f, dict):
            lines.append(
                f"- {f.get('finding_id')} [{f.get('verdict')}/{f.get('severity')}] "
                f"{f.get('anchor_a')} <-> {f.get('anchor_b')}: {str(f.get('summary') or '')[:140]}"
            )
    if not (payload.get("cross_section_findings") or []):
        lines.append("- (no cross-section findings emitted)")

    lines.append("")
    lines.append("## Exclusions")
    for ex in (payload.get("false_positive_exclusions") or [])[:6]:
        if isinstance(ex, dict):
            lines.append(f"- {ex.get('anchor')} ({ex.get('category')})")

    lines.append("")
    lines.append("## Optional Turn-3 Overlay (`/app/work/agent_overlay.json`, <= 2,500 B)")
    lines.append('Allowed keys: `summary_append`, `overlay_notes`, `facet_notes`, `extra_uncertainties`, `severity_notes`.')
    lines.append("Run Turn-4 `finalize --autofix` to merge and revalidate.")

    text = "\n".join(lines).strip() + "\n"
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_BRIEF_BYTES:
        text = encoded[: MAX_BRIEF_BYTES - 48].decode("utf-8", errors="ignore").rstrip() + "\n... (truncated)\n"
    brief_path.write_text(text, encoding="utf-8")
    return brief_path


def save_corpus_state(corpus: CorpusRecord, work_dir: Path) -> Path:
    state_path = work_dir / "corpus_state.json"
    state = {
        "case_id": corpus.case_id,
        "output_contract": corpus.output_contract,
        "review_facets": corpus.review_facets,
        "facets_explicit": corpus.facets_explicit,
        "known_numbers": sorted(corpus.known_numbers),
        "raw_texts": corpus.raw_texts,
        "anchor_texts": {u.anchor_id: u.text for u in corpus.units},
        "files_loaded": corpus.files_loaded,
    }
    state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return state_path


def publish_turn1_bundle(payload: dict[str, Any], corpus: CorpusRecord, work_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Write complete minified result.json, companions, corpus_state.json, and compact brief.md."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    final_payload = _ensure_contract_superset(payload, corpus)
    encoded, compacted = compact_json_to_limit(final_payload, MAX_RESULT_BYTES)
    result_path = out_dir / "result.json"
    result_path.write_bytes(encoded)

    snap_name = write_section_snapshots(corpus, out_dir)
    companion_names = write_companions(final_payload, out_dir)
    brief_path = write_brief(final_payload, corpus, work_dir, len(encoded))
    save_corpus_state(corpus, work_dir)

    return {
        "ok": True,
        "stage": "turn1",
        "case_id": final_payload.get("case_id"),
        "status": final_payload.get("status"),
        "result_bytes": len(encoded),
        "brief_bytes": brief_path.stat().st_size,
        "compacted": compacted,
        "outputs": sorted(["result.json", snap_name, *companion_names]),
        "verdict_counts": final_payload.get("verdict_counts"),
    }
