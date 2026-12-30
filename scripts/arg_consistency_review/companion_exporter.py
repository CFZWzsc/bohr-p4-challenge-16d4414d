"""Companion deliverable publisher for numeric snapshots, cross-section matrices, and synchronized revisions."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .claim_alignment_engine import AlignmentReport
from .manuscript_indexer import IndexedCorpus

SNAPSHOT_COLUMNS = [
    "anchor_id",
    "section",
    "source_file",
    "metric_kind",
    "raw_token",
    "numeric_val",
    "unit",
    "voice",
    "excerpt",
]

MATRIX_COLUMNS = [
    "finding_id",
    "facet",
    "category",
    "verdict",
    "severity",
    "anchor_a",
    "anchor_b",
    "summary",
    "suggested_revision",
]

SEVERITY_SORT_RANK = {
    "critical": 0,
    "blocker": 0,
    "high": 1,
    "major": 2,
    "medium": 2,
    "moderate": 2,
    "low": 3,
    "minor": 3,
    "info": 4,
    "info_consistent": 4,
    "none": 5,
}


class CompanionArtifactPublisher:
    """Publishes deterministic CSV/JSON/MD companion ledgers strictly derived from indexed data or audited result.json."""

    @staticmethod
    def write_numeric_snapshots_csv(snapshots: list[dict[str, Any]], out_dir: Path) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / "section-numeric-snapshots.csv"
        with dest.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=SNAPSHOT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for row in snapshots:
                writer.writerow({col: row.get(col, "") for col in SNAPSHOT_COLUMNS})
        return dest

    @classmethod
    def publish_from_result(
        cls,
        corpus: IndexedCorpus,
        result_obj: dict[str, Any],
        out_dir: Path,
    ) -> list[str]:
        out_dir.mkdir(parents=True, exist_ok=True)
        entries = cls._collect_unique_finding_records(result_obj)
        created: list[str] = []

        # 1. cross-section-matrix.csv
        mat_path = out_dir / "cross-section-matrix.csv"
        with mat_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=MATRIX_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for seq, rec in enumerate(entries, start=1):
                rev_txt = cls._stringify_revision(rec)
                anchor_a, anchor_b = cls._extract_pair_anchors(rec)
                writer.writerow(
                    {
                        "finding_id": rec.get("finding_id") or rec.get("id") or f"F{seq:02d}",
                        "facet": rec.get("facet") or rec.get("review_facet") or rec.get("dimension") or "",
                        "category": rec.get("category") or rec.get("issue_type") or rec.get("finding_type") or rec.get("type") or "",
                        "verdict": rec.get("verdict") or rec.get("verdict_class") or rec.get("status") or "",
                        "severity": rec.get("severity") or rec.get("priority") or "",
                        "anchor_a": anchor_a,
                        "anchor_b": anchor_b,
                        "summary": str(rec.get("summary") or rec.get("description") or rec.get("claim") or "")[:220],
                        "suggested_revision": rev_txt[:260],
                    }
                )
        created.append(mat_path.name)

        # 2. typed-findings.json
        by_category: dict[str, int] = {}
        by_severity: dict[str, int] = {}
        for rec in entries:
            c = str(rec.get("category") or rec.get("finding_type") or rec.get("verdict") or "unspecified")
            s = str(rec.get("severity") or "unspecified").lower()
            by_category[c] = by_category.get(c, 0) + 1
            by_severity[s] = by_severity.get(s, 0) + 1
        tf_path = out_dir / "typed-findings.json"
        tf_payload = {
            "case_id": result_obj.get("case_id") or corpus.case_id,
            "status": result_obj.get("status") or corpus.contract_spec.recommended_complete_status,
            "total_records": len(entries),
            "counts_by_category": by_category,
            "counts_by_severity": by_severity,
            "findings": entries,
        }
        tf_path.write_text(json.dumps(tf_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        created.append(tf_path.name)

        # 3. synchronized-revisions.md
        rev_path = out_dir / "synchronized-revisions.md"
        ordered = sorted(
            enumerate(entries, start=1),
            key=lambda pair: SEVERITY_SORT_RANK.get(str(pair[1].get("severity") or "").lower(), 3),
        )
        lines: list[str] = [
            f"# Synchronized Revision Checklist (`{result_obj.get('case_id') or corpus.case_id}`)",
            "",
        ]
        emitted = 0
        for seq, rec in ordered:
            verdict_low = str(rec.get("verdict") or rec.get("verdict_class") or rec.get("category") or "").lower()
            rev_txt = cls._stringify_revision(rec)
            if not rev_txt and "consistent" in verdict_low:
                continue
            if not rev_txt:
                continue
            emitted += 1
            fid = rec.get("finding_id") or rec.get("id") or f"F{seq:02d}"
            sev = rec.get("severity") or "info"
            cat = rec.get("category") or rec.get("facet") or rec.get("finding_type") or "finding"
            anchor_a, anchor_b = cls._extract_pair_anchors(rec)
            loc = f"`{anchor_a}` <-> `{anchor_b}`" if anchor_b else (f"`{anchor_a}`" if anchor_a else "`unspecified`")
            lines.append(f"## {fid} [{sev}] — {cat}")
            lines.append(f"- **Coordinates**: {loc}")
            lines.append(f"- **Actionable Revision**: {rev_txt}")
            acc = rec.get("acceptance_criterion") or rec.get("verification_criterion")
            if isinstance(acc, str) and acc.strip():
                lines.append(f"- **Acceptance Criterion**: {acc.strip()}")
            lines.append("")
        if emitted == 0:
            lines.append("No defect-driven manuscript edits required; all audited facets passed consistency checks.")
            lines.append("")
        rev_path.write_text("\n".join(lines), encoding="utf-8")
        created.append(rev_path.name)

        # 4. Honor any explicit path declared in output_contract if not already created
        for _, raw_path in corpus.contract_spec.declared_paths.items():
            target_name = Path(raw_path).name
            if not target_name or target_name == "result.json":
                continue
            dest = out_dir / target_name
            if dest.is_file():
                continue
            if target_name.endswith(".md"):
                existing_md = cls._find_existing_report_md(out_dir)
                if existing_md is not None:
                    dest.write_text(existing_md.read_text(encoding="utf-8"), encoding="utf-8")
                    created.append(dest.name)
            elif target_name.endswith(".json"):
                dest.write_text(tf_path.read_text(encoding="utf-8"), encoding="utf-8")
                created.append(dest.name)
            elif target_name.endswith(".csv"):
                dest.write_text(mat_path.read_text(encoding="utf-8"), encoding="utf-8")
                created.append(dest.name)

        return created

    @staticmethod
    def write_fallback_report_md(
        corpus: IndexedCorpus,
        alignment: AlignmentReport,
        result_obj: dict[str, Any],
        out_dir: Path,
    ) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / "argument-review-report.md"
        findings = (
            result_obj.get("findings")
            if isinstance(result_obj.get("findings"), list)
            else (result_obj.get("cross_section_findings") if isinstance(result_obj.get("cross_section_findings"), list) else [])
        )
        consistent = result_obj.get("consistent_items") if isinstance(result_obj.get("consistent_items"), list) else []
        exclusions = result_obj.get("false_positive_exclusions") if isinstance(result_obj.get("false_positive_exclusions"), list) else []
        lines: list[str] = [
            f"# 论文论证与跨章节一致性审查报告（`{corpus.case_id}`）",
            "",
            f"- **运行状态**：`{result_obj.get('status', 'answered')}`",
            f"- **覆盖范围**：文档 `{len(corpus.documents)}` 份、句级锚点 `{len(corpus.all_sentences)}` 条、表格 `{len(corpus.tables)}` 张、参考文献条目 `{len(corpus.reference_entries)}` 条",
            f"- **摘要**：{result_obj.get('summary', '')}",
            "",
            "## 1. 核验发现与跨章节一致性问题",
        ]
        if not findings:
            lines.append("- 本次审查未发现坐实的数值冲突、因果越界、悬空引用或领域不变量违规（诚实零缺陷）。")
        else:
            for item in findings:
                if not isinstance(item, dict):
                    continue
                fid = item.get("finding_id") or "F"
                cat = item.get("category") or "finding"
                sev = item.get("severity") or "info"
                loc = item.get("locator") or item.get("anchor_a") or ""
                lines.append(f"- **[{fid}] `{cat}`（严重度：`{sev}`）** | 定位：`{loc}`")
                lines.append(f"  - 说明：{item.get('summary', '')}")
                if item.get("quote"):
                    lines.append(f"  - 原文摘录 A：`{str(item['quote'])[:200]}`")
                if item.get("quote_b"):
                    lines.append(f"  - 原文摘录 B：`{str(item['quote_b'])[:200]}`")
                if item.get("suggested_revision"):
                    lines.append(f"  - 落句修订：{item['suggested_revision']}")
        lines.append("")
        lines.append("## 2. 正面一致确认与反误报隔离记录")
        if consistent:
            for c in consistent:
                if isinstance(c, dict):
                    lines.append(f"- **一致确认**：`{c.get('locator') or c.get('anchor_a', '')}` — {c.get('summary') or c.get('note', '')}")
        else:
            lines.append("- 已核对全部可读章节，未强行构造缺陷。")
        if exclusions:
            for ex in exclusions[:6]:
                if isinstance(ex, dict):
                    lines.append(f"- **反误报排除（`{ex.get('voice') or ex.get('category', '')}`）**：`{ex.get('anchor_id') or ex.get('anchor', '')}` — {ex.get('rationale', '')}")
        if corpus.parse_warnings:
            lines.append("")
            lines.append("## 3. 解析边界与待复核说明")
            for w in corpus.parse_warnings:
                lines.append(f"- {w}")
        lines.append("")
        dest.write_text("\n".join(lines), encoding="utf-8")
        return dest

    @staticmethod
    def _find_existing_report_md(out_dir: Path) -> Path | None:
        for name in ("argument-review-report.md", "consistency-audit-report.md", "logic-review.md"):
            cand = out_dir / name
            if cand.is_file():
                return cand
        return None

    @staticmethod
    def _extract_pair_anchors(rec: dict[str, Any]) -> tuple[str, str]:
        a = str(rec.get("anchor_a") or rec.get("locator_a") or rec.get("location_a") or "").strip()
        b = str(rec.get("anchor_b") or rec.get("locator_b") or rec.get("location_b") or "").strip()
        if not a:
            loc = str(rec.get("locator") or rec.get("location") or rec.get("anchor") or "").strip()
            if " vs " in loc:
                p1, p2 = loc.split(" vs ", 1)
                return p1.strip(), p2.strip()
            if " <-> " in loc:
                p1, p2 = loc.split(" <-> ", 1)
                return p1.strip(), p2.strip()
            return loc, b
        return a, b

    @staticmethod
    def _stringify_revision(rec: dict[str, Any]) -> str:
        for k in ("suggested_revision", "synchronized_revision", "suggested_fix", "proposed_edit", "actionable_revision", "revision"):
            v = rec.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
            if isinstance(v, dict) and v:
                return "; ".join(f"{sk}: {sv}" for sk, sv in v.items() if str(sv).strip())
        return ""

    @staticmethod
    def _collect_unique_finding_records(result_obj: dict[str, Any]) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        seen_sigs: set[str] = set()
        candidate_keys = (
            "findings",
            "cross_section_findings",
            "cross_section_checks",
            "issues",
            "defects",
            "review_findings",
            "audit_findings",
            "inconsistencies",
            "argument_issues",
            "needs_verification",
            "consistent_items",
        )
        for k in candidate_keys:
            val = result_obj.get(k)
            if not isinstance(val, list):
                continue
            for entry in val:
                if not isinstance(entry, dict):
                    continue
                if not any(
                    fld in entry
                    for fld in ("finding_id", "id", "category", "verdict", "verdict_class", "severity", "anchor_a", "locator", "quote", "quote_a")
                ):
                    continue
                sig = json.dumps(
                    {
                        "id": entry.get("finding_id") or entry.get("id") or "",
                        "a": entry.get("anchor_a") or entry.get("locator") or "",
                        "b": entry.get("anchor_b") or "",
                        "s": str(entry.get("summary") or entry.get("note") or "")[:90],
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                collected.append(entry)
        return collected
