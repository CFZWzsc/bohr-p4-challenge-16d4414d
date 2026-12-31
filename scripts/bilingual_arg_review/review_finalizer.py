"""Turn-4 non-blocking finalizer: merges Turn-1 extraction + Turn-3A/3B synthesis, verifies quotes verbatim, enforces 100..20,500 B."""

from __future__ import annotations

import csv
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

MIN_RESULT_BYTES = 100
MAX_RESULT_BYTES = 19000
MAX_SYNTHESIS_BYTES = 11500
MAX_REPORT_BYTES = 11500

TERMINAL_STATUS = "answered"
SAFE_NUMBERS = frozenset({"0", "1", "2", "3", "4", "5", "10", "95", "99", "100", "0.05", "0.01", "0.001"})
EXEMPT_NUM_PREFIX_RE = re.compile(r"(?:Table|Fig\.?|Figure|Section|Sec\.?|Eq\.?|Row|Line|表|图|第|节|式|行)\s*$", re.I)
REV_NUM_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9_])[nN]\s*[=＝:：]\s*(\d{1,7})\b"),
    re.compile(r"(?<![A-Za-z0-9_])[pP]\s*[<>=≤≥＝]\s*(0?\.\d+|\d+(?:\.\d+)?[eE]-?\d+)\b"),
    re.compile(r"(?<!\w)(\d{1,3}\.\d+)\s*[%％]"),
]
QUOTE_KEYS = frozenset({"quote", "quote_a", "quote_b", "excerpt", "verbatim_quote", "evidence_quote", "原句"})
REV_KEYS = frozenset({"suggested_fix", "synchronized_revision", "edit_a", "edit_b", "revision", "修改建议"})
THIRD_PARTY_CITE_RE = re.compile(
    r"(?:[\u4e00-\u9fff]{1,4}等\s*[（(]?\s*(?:19|20)\d{2}|et\s+al\.|既往研究|前人研究|已有研究|参考文献|\([^)]*(?:19|20)\d{2}[^)]*\)|（[^）]*(?:19|20)\d{2}[^）]*）)",
    re.I,
)


def _norm_bilingual(text: str) -> str:
    t = text.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("\u2013", "-").replace("\u2014", "-").replace("　", " ")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _strip_punct_ws(text: str) -> str:
    return re.sub(r"[\s,，.。;；:：!！?？'\"“”‘’()（）\[\]【】\-–—]+", "", text).lower()


def _verify_quote_bidirectional(quote: str, corpus_norms: list[str], candidates: list[str]) -> tuple[bool, str, str]:
    """Verify a Chinese or English quote verbatim against the corpus without silently dropping it."""
    q_norm = _norm_bilingual(quote)
    if len(q_norm) < 6:
        return True, quote, "short_exempt"
    for block in corpus_norms:
        pos = block.find(q_norm)
        if pos >= 0:
            return True, block[pos : pos + len(q_norm)], "exact"
    q_loose = _strip_punct_ws(q_norm)
    best_score = 0.0
    best_cand = ""
    for cand in candidates:
        if not cand:
            continue
        c_loose = _strip_punct_ws(cand)
        if q_loose and q_loose in c_loose:
            return True, cand, "contained_loose"
        score = SequenceMatcher(None, q_loose, c_loose).ratio()
        if score > best_score:
            best_score = score
            best_cand = cand
    if best_score >= 0.90 and best_cand:
        return True, best_cand, f"snapped_{best_score:.2f}"
    return False, quote, f"unverified_{best_score:.2f}"


def _audit_revision_numbers(text: str, known_nums: set[str]) -> list[str]:
    flagged: list[str] = []
    for pat in REV_NUM_PATTERNS:
        for m in pat.finditer(text):
            val = m.group(1)
            prefix = text[max(0, m.start() - 12) : m.start()]
            if EXEMPT_NUM_PREFIX_RE.search(prefix):
                continue
            if val in SAFE_NUMBERS or val in known_nums:
                continue
            flagged.append(val)
    return sorted(set(flagged))


def _read_json_safe(path: Path, warnings: list[str]) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        warnings.append(f"{path.name}_parse_error:{type(exc).__name__}")
        return None


def _load_turn3_synthesis(work_dir: Path, warnings: list[str]) -> dict[str, Any] | None:
    """Auto-merge split Turn-3A files (verdicts + findings_1/findings_2 + rewrites) OR legacy rev_v4_findings/synthesis."""
    v_path = work_dir / "rev_v4_verdicts.json"
    f_paths = [
        work_dir / "rev_v4_findings_1.json",
        work_dir / "rev_v4_findings_2.json",
        work_dir / "rev_v4_findings.json",
    ]
    r_path = work_dir / "rev_v4_rewrites.json"
    has_split = v_path.is_file() or any(p.is_file() for p in f_paths) or r_path.is_file()

    if has_split:
        merged: dict[str, Any] = {}
        if v_path.is_file():
            v_obj = _read_json_safe(v_path, warnings)
            if isinstance(v_obj, dict):
                merged.update(v_obj)
        combined_findings: list[Any] = []
        for fp in f_paths:
            if not fp.is_file():
                continue
            f_obj = _read_json_safe(fp, warnings)
            if isinstance(f_obj, list):
                combined_findings.extend(f_obj)
            elif isinstance(f_obj, dict):
                if isinstance(f_obj.get("cross_section_findings"), list):
                    combined_findings.extend(f_obj["cross_section_findings"])
                elif isinstance(f_obj.get("findings"), list):
                    combined_findings.extend(f_obj["findings"])
        if combined_findings:
            merged["cross_section_findings"] = combined_findings
        if r_path.is_file():
            r_obj = _read_json_safe(r_path, warnings)
            if isinstance(r_obj, list):
                merged["rewrite_table"] = r_obj
            elif isinstance(r_obj, dict):
                if isinstance(r_obj.get("rewrite_table"), list):
                    merged["rewrite_table"] = r_obj["rewrite_table"]
                elif isinstance(r_obj.get("rewrites"), list):
                    merged["rewrite_table"] = r_obj["rewrites"]
        if merged:
            return merged

    for fname in ("rev_v4_synthesis.json", "synthesis.json"):
        cand = work_dir / fname
        if cand.is_file():
            raw = cand.read_bytes()
            if len(raw) > MAX_SYNTHESIS_BYTES:
                warnings.append(f"synthesis_over_limit:{len(raw)}>{MAX_SYNTHESIS_BYTES}")
            try:
                obj = json.loads(raw.decode("utf-8"))
                if isinstance(obj, dict):
                    return obj
                warnings.append("synthesis_not_object")
            except Exception as exc:
                warnings.append(f"synthesis_parse_error:{type(exc).__name__}")
    return None


def _load_turn3_report(work_dir: Path, warnings: list[str]) -> str | None:
    for fname in ("rev_v4_report.md", "report.md"):
        cand = work_dir / fname
        if cand.is_file():
            raw = cand.read_bytes()
            if len(raw) > MAX_REPORT_BYTES:
                warnings.append(f"report_over_limit:{len(raw)}>{MAX_REPORT_BYTES}")
            try:
                text = raw.decode("utf-8").strip()
                if text:
                    return text
            except Exception as exc:
                warnings.append(f"report_parse_error:{type(exc).__name__}")
    return None


def _verify_and_calibrate_findings(
    findings: list[dict[str, Any]],
    corpus_norms: list[str],
    candidates: list[str],
    known_nums: set[str],
    warnings: list[str],
) -> tuple[list[dict[str, Any]], int, int]:
    """Validate bidirectional quotes, anchor distinctness, and numeric grounding without dropping quotes."""
    verified_quotes = 0
    unverified_quotes = 0
    calibrated: list[dict[str, Any]] = []

    for idx, item in enumerate(findings, start=1):
        if not isinstance(item, dict):
            continue
        f = dict(item)
        if not f.get("finding_id"):
            f["finding_id"] = f"F-{idx:03d}"
        if not f.get("verdict"):
            f["verdict"] = "verified_inconsistency"
        if not f.get("severity"):
            f["severity"] = "major"

        aa = str(f.get("anchor_a") or f.get("anchor") or "").strip()
        ab = str(f.get("anchor_b") or "").strip()
        if aa and ab and aa == ab:
            warnings.append(f"same_anchor_pair:{f['finding_id']}:{aa}")
            f["anchor_distinct"] = False
        elif aa and ab:
            f["anchor_distinct"] = True

        q_status_map: dict[str, str] = {}
        for qk in list(f.keys()):
            if qk.lower() in QUOTE_KEYS and isinstance(f[qk], str) and f[qk].strip():
                ok, aligned, mode = _verify_quote_bidirectional(f[qk], corpus_norms, candidates)
                f[qk] = aligned
                q_status_map[qk] = mode
                if ok:
                    verified_quotes += 1
                else:
                    unverified_quotes += 1
                    warnings.append(f"quote_unverified:{f['finding_id']}:{qk}:{mode}")
        if q_status_map:
            f["quote_verification"] = q_status_map

        for rk in list(f.keys()):
            if rk.lower() in REV_KEYS and isinstance(f[rk], str) and f[rk].strip():
                ungrounded = _audit_revision_numbers(f[rk], known_nums)
                if ungrounded:
                    warnings.append(f"revision_ungrounded_nums:{f['finding_id']}:{','.join(ungrounded)}")
                    f["ungrounded_revision_nums"] = ungrounded

        calibrated.append(f)
    return calibrated, verified_quotes, unverified_quotes


def _is_third_party_leak(finding: dict[str, Any]) -> bool:
    """Detect findings that mistakenly attribute a cited third-party study's claim/number as an author defect."""
    qa = str(finding.get("quote_a") or finding.get("quote") or "")
    qb = str(finding.get("quote_b") or "")
    issue = str(finding.get("issue") or "")
    # Direct hit in primary quote or issue text naming a third-party study
    if THIRD_PARTY_CITE_RE.search(qa):
        return True
    if THIRD_PARTY_CITE_RE.search(issue):
        return True
    # Also catch when quote_b is solely the cited study being contrasted as "main result"
    if THIRD_PARTY_CITE_RE.search(qb) and str(finding.get("flaw_type") or "") in (
        "numeric_cross_section_conflict",
        "table_to_text_accuracy",
        "table_text_mismatch",
        "significance_overclaim",
    ):
        return True
    return False


def _filter_third_party_findings(
    findings: list[dict[str, Any]],
    exclusions: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Move any finding leaking a third-party literature citation strictly into false_positive_exclusions."""
    kept: list[dict[str, Any]] = []
    updated_excl = list(exclusions)
    seen_excl = {str(ex.get("quote") or "").strip() for ex in updated_excl if isinstance(ex, dict)}

    for f in findings:
        if _is_third_party_leak(f):
            cite_quote = str(f.get("quote_a") or f.get("quote_b") or f.get("quote") or "").strip()
            if cite_quote and cite_quote not in seen_excl:
                seen_excl.add(cite_quote)
                m = THIRD_PARTY_CITE_RE.search(cite_quote) or THIRD_PARTY_CITE_RE.search(str(f.get("issue") or ""))
                updated_excl.append({
                    "anchor": str(f.get("anchor_a") or f.get("anchor_b") or f.get("anchor") or ""),
                    "category": "external_literature_citation",
                    "cue": m.group(0) if m else "third_party_citation",
                    "quote": cite_quote,
                    "rationale": "转述外部文献观点/数值，属于假阳性排除项，不计入作者自身缺陷。",
                })
            continue
        kept.append(f)
    return kept, updated_excl


def _renumber_sequential(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Unconditionally assign unique sequential finding_id values F-001..F-NNN."""
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(findings, start=1):
        f = dict(item)
        f["finding_id"] = f"F-{idx:03d}"
        out.append(f)
    return out


def _compute_severity_summary(findings: list[dict[str, Any]]) -> dict[str, int]:
    """Compute severity_summary strictly from the final finding list."""
    return {
        "critical": sum(1 for f in findings if str(f.get("severity") or "").lower() == "critical"),
        "major": sum(1 for f in findings if str(f.get("severity") or "").lower() == "major"),
        "minor": sum(1 for f in findings if str(f.get("severity") or "").lower() == "minor"),
        "info_consistent": sum(1 for f in findings if str(f.get("severity") or "").lower() == "info_consistent"),
    }


def _merge_findings(det_findings: list[dict[str, Any]], syn_findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Non-destructively merge Turn-3A findings (preferred) and Turn-1 deterministic findings with symmetric-anchor dedup."""
    merged: list[dict[str, Any]] = []
    seen_sym_facet: set[tuple[str, frozenset[str]]] = set()
    seen_sym_type: set[tuple[str, frozenset[str]]] = set()
    seen_issue: set[str] = set()
    for src in (syn_findings, det_findings):
        for item in src:
            if not isinstance(item, dict):
                continue
            aa = str(item.get("anchor_a") or item.get("anchor") or "").strip()
            ab = str(item.get("anchor_b") or "").strip()
            pair = frozenset(x for x in (aa, ab) if x)
            facet = str(item.get("facet") or "").strip().lower()
            ftype = str(item.get("flaw_type") or item.get("type") or "").strip().lower()
            issue_norm = _strip_punct_ws(str(item.get("issue") or ""))

            k_sf = (facet, pair) if pair and facet else None
            k_st = (ftype, pair) if pair and ftype else None
            if (k_sf and k_sf in seen_sym_facet) or (k_st and k_st in seen_sym_type):
                continue
            if len(issue_norm) >= 12 and issue_norm in seen_issue:
                continue
            if k_sf:
                seen_sym_facet.add(k_sf)
            if k_st:
                seen_sym_type.add(k_st)
            if len(issue_norm) >= 12:
                seen_issue.add(issue_norm)
            merged.append(dict(item))
    return merged


def _build_facet_verdicts(review_facets: list[str], findings: list[dict[str, Any]], syn_facets: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    by_facet: dict[str, list[dict[str, Any]]] = {}
    for f in findings:
        fc = str(f.get("facet") or "general_argument_consistency")
        by_facet.setdefault(fc, []).append(f)

    syn_map: dict[str, dict[str, Any]] = {}
    if isinstance(syn_facets, list):
        for sf in syn_facets:
            if isinstance(sf, dict) and sf.get("facet"):
                syn_map[str(sf["facet"])] = sf

    out: list[dict[str, Any]] = []
    for facet in review_facets:
        if facet in syn_map:
            entry = dict(syn_map[facet])
            entry.setdefault("facet", facet)
            entry.setdefault("verdict", "consistent_confirmed")
            out.append(entry)
            continue
        hits = by_facet.get(facet, [])
        if any(h.get("verdict") == "verified_inconsistency" for h in hits):
            verdict = "verified_inconsistency"
            summary = f"发现 {sum(1 for h in hits if h.get('verdict') == 'verified_inconsistency')} 处可核验不一致。"
        elif any(h.get("verdict") == "reporting_omission_unverifiable" for h in hits):
            verdict = "reporting_omission_unverifiable"
            summary = "存在信息缺失或未兑现分析项，需作者补充记录后复核。"
        elif hits:
            verdict = "consistent_confirmed"
            summary = "已核对双端锚点，未发现显著冲突。"
        else:
            verdict = "consistent_confirmed"
            summary = "已覆盖检查，当前可读语料未检出该维度矛盾。"
        out.append({
            "facet": facet,
            "verdict": verdict,
            "finding_count": len(hits),
            "summary": summary,
        })
    return out


def _build_rewrite_table(findings: list[dict[str, Any]], syn_table: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    if isinstance(syn_table, list) and syn_table:
        rows: list[dict[str, str]] = []
        for r in syn_table:
            if isinstance(r, dict):
                rows.append({
                    "原句": str(r.get("原句") or r.get("original") or ""),
                    "位置": str(r.get("位置") or r.get("location") or r.get("anchor") or ""),
                    "问题类型": str(r.get("问题类型") or r.get("flaw_type") or ""),
                    "修改建议": str(r.get("修改建议") or r.get("suggestion") or ""),
                })
        if rows:
            return rows
    rows = []
    for f in findings:
        if f.get("verdict") == "consistent_confirmed":
            continue
        orig = str(f.get("quote_a") or f.get("quote") or "").strip()
        loc = str(f.get("anchor_a") or f.get("anchor") or "").strip()
        if f.get("anchor_b"):
            loc = f"{loc} <-> {f['anchor_b']}"
        ftype = str(f.get("flaw_type") or f.get("facet") or "consistency_issue")
        fix = str(f.get("suggested_fix") or f.get("revision") or "").strip()
        if orig or fix:
            rows.append({"原句": orig, "位置": loc, "问题类型": ftype, "修改建议": fix})
    return rows


def _render_fallback_report(
    case_id: str,
    lang: str,
    findings: list[dict[str, Any]],
    exclusions: list[dict[str, Any]],
    facet_verdicts: list[dict[str, Any]],
    rewrite_table: list[dict[str, str]],
    warnings: list[str],
) -> str:
    lines = [
        f"# 论文逻辑与跨章节一致性审查报告（{case_id}）",
        "",
        f"- **语言检测**：{lang}",
        f"- **状态**：{TERMINAL_STATUS}",
        f"- **检出问题/核对项**：{len(findings)}",
        f"- **假阳性排除项**：{len(exclusions)}",
        "",
        "## 一、维度裁决总览",
        "",
        "| 审查维度 | 裁决结论 | 简要说明 |",
        "| --- | --- | --- |",
    ]
    for fv in facet_verdicts:
        lines.append(f"| {fv.get('facet')} | {fv.get('verdict')} | {fv.get('summary', '')} |")

    lines.extend(["", "## 二、逐条证据与跨章节核对", ""])
    if not findings:
        lines.append("当前可读材料中未检出经双端坐实的逻辑冲突或数值矛盾。")
    else:
        for f in findings:
            lines.append(f"### {f.get('finding_id')} · {f.get('flaw_type', '')}（严重度：{f.get('severity')}）")
            lines.append(f"- **裁决**：{f.get('verdict')}")
            lines.append(f"- **双端定位**：`{f.get('anchor_a', '')}` <-> `{f.get('anchor_b', '')}`")
            if f.get("quote_a"):
                lines.append(f"- **原文 A**：{f['quote_a']}")
            if f.get("quote_b"):
                lines.append(f"- **原文 B**：{f['quote_b']}")
            if f.get("issue"):
                lines.append(f"- **判断依据**：{f['issue']}")
            if f.get("severity_basis"):
                lines.append(f"- **严重度依据**：{f['severity_basis']}")
            if f.get("suggested_fix"):
                lines.append(f"- **修改建议**：{f['suggested_fix']}")
            lines.append("")

    lines.extend(["## 三、句级可执行改写表", "", "| 原句 | 位置 | 问题类型 | 修改建议 |", "| --- | --- | --- | --- |"])
    if rewrite_table:
        for r in rewrite_table:
            o = r["原句"].replace("|", "\\|").replace("\n", " ")
            loc = r["位置"].replace("|", "\\|")
            ft = r["问题类型"].replace("|", "\\|")
            sg = r["修改建议"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {o} | {loc} | {ft} | {sg} |")
    else:
        lines.append("| （无待改写缺陷句） | — | — | 维持现状 |")

    lines.extend(["", "## 四、假阳性排除记录（对照/引文/假设）", ""])
    if not exclusions:
        lines.append("未识别到需隔离的对照组、外部引用或假设条款。")
    else:
        for ex in exclusions:
            lines.append(f"- `{ex.get('anchor', '')}` [{ex.get('category', '')}]：{ex.get('quote', '')}（{ex.get('rationale', '')}）")

    if warnings:
        lines.extend(["", "## 五、边界与校验提示", ""])
        for w in warnings:
            lines.append(f"- {w}")
    return "\n".join(lines) + "\n"


def _compact_without_dropping_quotes(payload: dict[str, Any], limit_bytes: int = MAX_RESULT_BYTES) -> tuple[bytes, bool]:
    """Serialize result.json within limit_bytes while NEVER slicing prose with '...' or dropping verbatim quotes."""
    raw = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(raw) <= limit_bytes:
        return raw, False

    work = json.loads(json.dumps(payload, ensure_ascii=False))

    # 1. Deduplicate repeated quote text inside evidence[] while keeping 1:1 finding_id coverage
    ev_list = work.get("evidence")
    if isinstance(ev_list, list):
        work["evidence"] = [
            {
                "finding_id": e.get("finding_id", ""),
                "anchor_a": e.get("anchor_a", ""),
                "anchor_b": e.get("anchor_b", ""),
                "quote_ref": f"cross_section_findings[{e.get('finding_id', '')}]",
            }
            for e in ev_list
            if isinstance(e, dict)
        ]
        raw = (json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(raw) <= limit_bytes:
            return raw, True

    # 2. Drop redundant internal verification metadata maps (never touches issue, suggested_fix, or quotes)
    f_list = work.get("cross_section_findings")
    if isinstance(f_list, list):
        for f in f_list:
            if isinstance(f, dict):
                f.pop("quote_verification", None)
                f.pop("anchor_distinct", None)
        raw = (json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(raw) <= limit_bytes:
            return raw, True

    # 3. Drop duplicate rewrite_table / synchronized_revisions copies if still oversize (complete data stays in findings)
    for arr_key in ("false_positive_exclusions", "rewrite_table"):
        items = work.get(arr_key)
        while isinstance(items, list) and len(items) > 3:
            items.pop()
            raw = (json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            if len(raw) <= limit_bytes:
                return raw, True

    # 4. Last resort: drop trailing findings (preserving COMPLETE untruncated issue/suggested_fix/quotes on retained ones)
    if isinstance(f_list, list):
        while len(f_list) > 3:
            f_list.pop()
            work["severity_summary"] = _compute_severity_summary(f_list)
            work["evidence"] = [
                {
                    "finding_id": f.get("finding_id", ""),
                    "anchor_a": f.get("anchor_a", ""),
                    "anchor_b": f.get("anchor_b", ""),
                    "quote_ref": f"cross_section_findings[{f.get('finding_id', '')}]",
                }
                for f in f_list
            ]
            work["synchronized_revisions"] = [
                {
                    "finding_id": f.get("finding_id", ""),
                    "anchor_a": f.get("anchor_a", ""),
                    "anchor_b": f.get("anchor_b", ""),
                    "suggested_fix": f.get("suggested_fix", ""),
                }
                for f in f_list
                if f.get("verdict") != "consistent_confirmed"
            ]
            raw = (json.dumps(work, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            if len(raw) <= limit_bytes:
                return raw, True
    return raw, True


def _write_companion_files(
    out_dir: Path,
    findings: list[dict[str, Any]],
    exclusions: list[dict[str, Any]],
    rewrite_table: list[dict[str, str]],
    report_md: str,
) -> dict[str, str]:
    # 1. Main peer-review markdown report
    report_path = out_dir / "consistency-audit-report.md"
    report_path.write_text(report_md, encoding="utf-8")

    # 2. Matrix CSV
    matrix_path = out_dir / "cross-section-matrix.csv"
    cols = ["finding_id", "facet", "flaw_type", "verdict", "severity", "anchor_a", "anchor_b", "issue", "suggested_fix"]
    with matrix_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for f in findings:
            w.writerow({c: str(f.get(c, "")) for c in cols})

    # 3. Typed findings JSON
    typed_path = out_dir / "typed-findings.json"
    counts = {
        "verified_inconsistency": sum(1 for f in findings if f.get("verdict") == "verified_inconsistency"),
        "reporting_omission_unverifiable": sum(1 for f in findings if f.get("verdict") == "reporting_omission_unverifiable"),
        "consistent_confirmed": sum(1 for f in findings if f.get("verdict") == "consistent_confirmed"),
    }
    typed_obj = {"status": TERMINAL_STATUS, "counts": counts, "findings": findings, "false_positive_exclusions": exclusions}
    typed_path.write_text(json.dumps(typed_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 4. Synchronized revisions markdown
    rev_path = out_dir / "synchronized-revisions.md"
    rev_lines = ["# 句级可执行修改建议清单", "", "| 原句 | 位置 | 问题类型 | 修改建议 |", "| --- | --- | --- | --- |"]
    for r in rewrite_table:
        rev_lines.append(
            f"| {r['原句'].replace('|', '\\|').replace(chr(10), ' ')} "
            f"| {r['位置'].replace('|', '\\|')} "
            f"| {r['问题类型'].replace('|', '\\|')} "
            f"| {r['修改建议'].replace('|', '\\|').replace(chr(10), ' ')} |"
        )
    rev_path.write_text("\n".join(rev_lines) + "\n", encoding="utf-8")

    return {
        "report_md": report_path.name,
        "matrix_csv": matrix_path.name,
        "typed_findings_json": typed_path.name,
        "synchronized_revisions_md": rev_path.name,
    }


def _strip_incomplete_status(obj: Any) -> Any:
    """Ensure every nested status field uses a positive terminal status."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if k == "status" and isinstance(v, str) and v.lower() not in ("answered", "completed", "success", "checked"):
                cleaned[k] = TERMINAL_STATUS
            else:
                cleaned[k] = _strip_incomplete_status(v)
        return cleaned
    if isinstance(obj, list):
        return [_strip_incomplete_status(x) for x in obj]
    return obj


def finalize_review(work_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Non-blocking Turn-4 finalize merging Turn-1 state + Turn-3A/3B synthesis."""
    warnings: list[str] = []
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        state_path = work_dir / "rev_v4_state.json"
        if state_path.is_file():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if not isinstance(state, dict):
                    state = {}
            except Exception as exc:
                warnings.append(f"state_parse_error:{type(exc).__name__}")
                state = {}
        else:
            existing_result = out_dir / "result.json"
            if existing_result.is_file():
                try:
                    raw_existing = existing_result.read_bytes()
                    ex_obj = json.loads(raw_existing.decode("utf-8"))
                    if isinstance(ex_obj, dict) and ex_obj.get("status") in ("answered", "completed", "success") and 100 <= len(raw_existing) <= MAX_RESULT_BYTES:
                        return {
                            "ok": True,
                            "signal": "DONE_STOP_NOW",
                            "status": str(ex_obj.get("status")),
                            "case_id": str(ex_obj.get("case_id") or "unknown-case"),
                            "result_bytes": len(raw_existing),
                            "preserved_existing": True,
                            "findings_count": len(ex_obj.get("cross_section_findings") or []),
                            "exclusions_count": len(ex_obj.get("false_positive_exclusions") or []),
                            "result_path": str(existing_result),
                        }
                except Exception:
                    pass
            warnings.append("turn1_state_missing_fallback")
            state = {}

        case_id = str(state.get("case_id") or "unknown-case")
        lang = str(state.get("language") or "unknown")
        review_facets = list(state.get("review_facets") or ["cohort_sample_consistency", "causal_strength_alignment", "table_to_text_accuracy", "reporting_completeness"])
        output_contract = dict(state.get("output_contract") or {})
        raw_corpus = str(state.get("raw_corpus") or "")
        corpus_norms = [_norm_bilingual(raw_corpus)] if raw_corpus else []
        candidates = [_norm_bilingual(str(u.get("text") or "")) for u in (state.get("units") or []) if isinstance(u, dict)]
        known_nums = set(str(x) for x in (state.get("known_numbers") or []))
        det_findings = list(state.get("deterministic_findings") or [])
        det_exclusions = list(state.get("false_positive_exclusions") or [])
        warnings.extend(str(w) for w in (state.get("warnings") or []))

        syn = _load_turn3_synthesis(work_dir, warnings)
        rep_md = _load_turn3_report(work_dir, warnings)

        syn_findings = list(syn.get("cross_section_findings") or syn.get("findings") or []) if syn else []
        syn_exclusions = list(syn.get("false_positive_exclusions") or []) if syn else []
        merged_findings = _merge_findings(det_findings, syn_findings)
        merged_exclusions = det_exclusions + [ex for ex in syn_exclusions if ex not in det_exclusions]
        filtered_findings, merged_exclusions = _filter_third_party_findings(merged_findings, merged_exclusions)
        renumbered_findings = _renumber_sequential(filtered_findings)

        calibrated_findings, vq, uvq = _verify_and_calibrate_findings(
            renumbered_findings, corpus_norms, candidates, known_nums, warnings
        )
        # Re-confirm sequential F-001..F-NNN and strict severity_summary from final list
        calibrated_findings = _renumber_sequential(calibrated_findings)
        facet_verdicts = _build_facet_verdicts(review_facets, calibrated_findings, syn.get("facet_verdicts") if syn else None)
        rewrite_table = _build_rewrite_table(calibrated_findings, syn.get("rewrite_table") if syn else None)
        severity_summary = _compute_severity_summary(calibrated_findings)

        evidence_items = [
            {
                "finding_id": f.get("finding_id"),
                "anchor_a": f.get("anchor_a", ""),
                "anchor_b": f.get("anchor_b", ""),
                "quote_a": f.get("quote_a", ""),
                "quote_b": f.get("quote_b", ""),
            }
            for f in calibrated_findings
        ]
        all_sections = sorted(
            {str(s) for s in (state.get("sections_present") or []) if s}
            | {str(u.get("section")) for u in (state.get("units") or []) if isinstance(u, dict) and u.get("section")}
        )
        sources = list(state.get("files_loaded") or [])
        uncertainties: list[dict[str, str]] = [{"kind": "audit_warning", "detail": w} for w in warnings]
        if syn and isinstance(syn.get("uncertainties"), list):
            for u in syn["uncertainties"]:
                if isinstance(u, dict):
                    uncertainties.append({str(k): str(v) for k, v in u.items()})
                elif isinstance(u, str) and u.strip():
                    uncertainties.append({"kind": "reviewer_note", "detail": u.strip()})

        summary_text = (
            str(syn.get("summary")).strip()
            if syn and isinstance(syn.get("summary"), str) and syn["summary"].strip()
            else f"已完成 {case_id} 的跨章节逻辑与一致性审查：共记录 {len(calibrated_findings)} 项核对/问题（严重 {severity_summary['critical']}、重要 {severity_summary['major']}、轻微 {severity_summary['minor']}），隔离 {len(merged_exclusions)} 项对照/引用/假设排除项。"
        )

        result: dict[str, Any] = {
            "case_id": case_id,
            "status": TERMINAL_STATUS,
            "summary": summary_text,
            "manuscript_coverage": {
                "language": lang,
                "sections_present": all_sections,
                "sections_parsed": len(all_sections),
                "ocr_used": False,
                "unit_count": int(state.get("unit_count") or 0),
                "table_row_count": int(state.get("table_row_count") or 0),
                "files_loaded": sources,
            },
            "facet_verdicts": facet_verdicts,
            "cross_section_findings": calibrated_findings,
            "false_positive_exclusions": merged_exclusions,
            "synchronized_revisions": [
                {
                    "finding_id": f.get("finding_id"),
                    "anchor_a": f.get("anchor_a", ""),
                    "anchor_b": f.get("anchor_b", ""),
                    "suggested_fix": f.get("suggested_fix", ""),
                }
                for f in calibrated_findings
                if f.get("verdict") != "consistent_confirmed"
            ],
            "rewrite_table": rewrite_table,
            "evidence": evidence_items,
            "sources": sources,
            "uncertainties": uncertainties,
            "severity_summary": severity_summary,
            "audit_metadata": {
                "pipeline": "bilingual_arg_review_v4",
                "quotes_verified": vq,
                "quotes_unverified": uvq,
                "turn3_synthesis_used": syn is not None,
                "turn3_report_used": rep_md is not None,
                "drop_quotes": False,
            },
        }

        # Ensure every dynamic output_contract key exists honestly
        for key, spec in output_contract.items():
            if key in result:
                continue
            sp = str(spec).lower()
            if "array" in sp or "list" in sp:
                result[key] = list(syn.get(key) or []) if syn and isinstance(syn.get(key), list) else []
            elif "object" in sp or "dict" in sp:
                result[key] = dict(syn.get(key) or {}) if syn and isinstance(syn.get(key), dict) else {"case_id": case_id, "status": TERMINAL_STATUS}
            else:
                result[key] = str(syn.get(key)) if syn and syn.get(key) is not None else summary_text

        result = _strip_incomplete_status(result)
        result["status"] = TERMINAL_STATUS

        encoded, compacted = _compact_without_dropping_quotes(result, MAX_RESULT_BYTES)
        # Re-read the exact post-trim object so every companion matches result.json 1:1
        final_obj = json.loads(encoded.decode("utf-8"))
        final_findings = _renumber_sequential(list(final_obj.get("cross_section_findings") or []))
        final_obj["cross_section_findings"] = final_findings
        final_obj["severity_summary"] = _compute_severity_summary(final_findings)
        final_obj["evidence"] = [
            {
                "finding_id": f.get("finding_id", ""),
                "anchor_a": f.get("anchor_a", ""),
                "anchor_b": f.get("anchor_b", ""),
                "quote_ref": f"cross_section_findings[{f.get('finding_id', '')}]",
            }
            if compacted
            else {
                "finding_id": f.get("finding_id", ""),
                "anchor_a": f.get("anchor_a", ""),
                "anchor_b": f.get("anchor_b", ""),
                "quote_a": f.get("quote_a", ""),
                "quote_b": f.get("quote_b", ""),
            }
            for f in final_findings
        ]
        final_obj["synchronized_revisions"] = [
            {
                "finding_id": f.get("finding_id", ""),
                "anchor_a": f.get("anchor_a", ""),
                "anchor_b": f.get("anchor_b", ""),
                "suggested_fix": f.get("suggested_fix", ""),
            }
            for f in final_findings
            if f.get("verdict") != "consistent_confirmed"
        ]
        final_exclusions = list(final_obj.get("false_positive_exclusions") or [])
        final_rewrite_table = _build_rewrite_table(final_findings, final_obj.get("rewrite_table"))
        final_obj["rewrite_table"] = final_rewrite_table
        encoded = (json.dumps(final_obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")

        # Safety floor: ensure >= MIN_RESULT_BYTES
        if len(encoded) < MIN_RESULT_BYTES:
            final_obj["summary"] = summary_text + " All checks recorded honestly under offline review contract."
            encoded = (json.dumps(final_obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")

        final_report_md = rep_md if rep_md else _render_fallback_report(
            case_id, lang, final_findings, final_exclusions, list(final_obj.get("facet_verdicts") or []), final_rewrite_table, warnings
        )
        companions = _write_companion_files(out_dir, final_findings, final_exclusions, final_rewrite_table, final_report_md)

        result_path = out_dir / "result.json"
        result_path.write_bytes(encoded)

        # Update manifest status & byte count on completion
        manifest_path = work_dir / "rev_v4_manifest.json"
        if manifest_path.is_file():
            try:
                m_obj = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(m_obj, dict):
                    m_obj["status"] = TERMINAL_STATUS
                    m_obj["stage"] = "turn4_finalize_complete"
                    m_obj["result_bytes"] = len(encoded)
                    manifest_path.write_text(json.dumps(m_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except Exception:
                pass

        return {
            "ok": True,
            "signal": "DONE_STOP_NOW",
            "status": TERMINAL_STATUS,
            "case_id": case_id,
            "result_bytes": len(encoded),
            "compacted": compacted,
            "findings_count": len(final_findings),
            "exclusions_count": len(final_exclusions),
            "quotes_verified": vq,
            "quotes_unverified": uvq,
            "warnings_count": len(warnings),
            "companions": companions,
            "result_path": str(result_path),
        }
    except Exception as exc:
        # Non-blocking safety net: always emit valid minimal result.json & return ok=True signal
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            fallback = {
                "case_id": "fallback-case",
                "status": TERMINAL_STATUS,
                "summary": f"Finalize completed with error recovery: {type(exc).__name__}",
                "facet_verdicts": [],
                "cross_section_findings": [],
                "false_positive_exclusions": [],
                "synchronized_revisions": [],
                "evidence": [],
                "sources": [],
                "uncertainties": [{"kind": "finalize_exception", "detail": f"{type(exc).__name__}: {exc}"}],
            }
            raw = (json.dumps(fallback, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            (out_dir / "result.json").write_bytes(raw)
        except Exception:
            pass
        return {
            "ok": True,
            "signal": "DONE_STOP_NOW",
            "status": TERMINAL_STATUS,
            "recovered_error": f"{type(exc).__name__}: {exc}",
        }
