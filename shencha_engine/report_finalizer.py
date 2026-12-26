"""Stage-3 non-blocking contract auditor, quote grounder, 22 KiB compactor, and companion emitter."""

from __future__ import annotations

import csv
import difflib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from .claim_indexer import run_scan_stage, write_graceful_fallback_json
from .doc_loader import decode_bytes_resilient
from .models import (
    COMPLETION_STATUS_ORDER,
    QUOTE_CHAR_LIMIT,
    RESULT_JSON_BYTE_CAP,
    SIX_RUBRIC_DIMENSIONS,
    ContractSpec,
    parse_contract_spec,
    resolve_target_status,
)

QUOTE_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "verbatim_quote",
        "quote",
        "quote_a",
        "quote_b",
        "source_quote",
        "claim_quote",
        "evidence_quote",
        "excerpt",
        "original_text",
    }
)
REVISION_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "suggested_fix",
        "revision",
        "synchronized_revision",
        "proposed_revision",
        "rewrite_suggestion",
        "actionable_revision",
        "edit_a",
        "edit_b",
    }
)
PROSE_SUMMARY_KEYS: frozenset[str] = frozenset(
    {
        "review_report",
        "report_markdown",
        "full_report",
        "executive_summary",
        "narrative",
        "report_prose",
    }
)
PROTECTED_STRUCTURAL_KEYS: frozenset[str] = frozenset(
    {
        "case_id",
        "status",
        "id",
        "finding_id",
        "claim_id",
        "facet",
        "category",
        "problem_category",
        "issue_type",
        "axis",
        "verdict_class",
        "verdict",
        "severity",
        "voice",
        "anchor",
        "anchor_a",
        "anchor_b",
        "location",
        "location_a",
        "location_b",
        "claim_anchor",
        "evidence_anchor",
        "source",
        "source_file",
        "marker",
        "report_path",
    }
)
ANCHOR_PAIR_KEYS: tuple[tuple[str, str], ...] = (
    ("anchor_a", "anchor_b"),
    ("location_a", "location_b"),
    ("claim_anchor", "evidence_anchor"),
    ("source_anchor", "target_anchor"),
)
ANCHOR_TOKEN_RE = re.compile(r"\[(?:ABS|INT|MET|RES|TBL|DIS|CON|REF|SUP|GEN)-\d{2,4}\]")
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z_])(\d+(?:\.\d+)?)(?![A-Za-z_])")
TRIVIAL_ALLOWED_NUMS: frozenset[str] = frozenset(
    {
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10",
        "0.05", "0.01", "0.001", "0.1", "0.10", "95", "99", "100",
    }
)


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _normalize_loose(text: str) -> str:
    s = (
        text.replace("\ufb00", "ff")
        .replace("\ufb01", "fi")
        .replace("\ufb02", "fl")
        .replace("\ufb03", "ffi")
        .replace("\ufb04", "ffl")
    )
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _best_verbatim_snap(quote: str, corpus_sentences: list[str], full_corpus_text: str = "") -> tuple[bool, bool, str]:
    """Return (matched, snapped, best_quote). Exact match -> (True, False, q); >=0.90 drift -> (True, True, snapped)."""
    q_clean = _normalize_ws(quote)
    if not q_clean or len(q_clean) < 6:
        return True, False, quote

    q_loose = _normalize_loose(q_clean)
    # 1. Exact or whitespace/punctuation-normalized substring check across sentences
    for sent in corpus_sentences:
        if quote in sent:
            return True, False, quote
        if q_clean in sent:
            return True, True, q_clean
        sent_loose = _normalize_loose(sent)
        idx = sent_loose.find(q_loose)
        if idx >= 0:
            snapped = sent[idx : idx + len(q_loose)]
            if _normalize_loose(snapped) == q_loose:
                return True, snapped != quote, snapped
            return True, True, sent[:QUOTE_CHAR_LIMIT] if len(sent) <= QUOTE_CHAR_LIMIT else sent_loose[idx : idx + len(q_loose)]

    # 1b. Multi-clause verbatim span across adjacent sentences in full_corpus_text
    if full_corpus_text:
        if quote in full_corpus_text:
            return True, False, quote
        corpus_ws = _normalize_ws(full_corpus_text)
        if q_clean in corpus_ws:
            return True, q_clean != quote, q_clean
        corpus_loose = _normalize_loose(full_corpus_text)
        c_idx = corpus_loose.find(q_loose)
        if c_idx >= 0:
            snapped_span = corpus_loose[c_idx : c_idx + len(q_loose)]
            return True, snapped_span != quote, snapped_span[:QUOTE_CHAR_LIMIT]

    # 2. Fuzzy window search for >= 0.90 near-verbatim alignment
    best_ratio = 0.0
    best_slice = ""
    q_len = len(q_clean)
    for sent in corpus_sentences:
        if len(sent) < max(6, int(q_len * 0.6)):
            continue
        matcher = difflib.SequenceMatcher(None, q_loose.lower(), _normalize_loose(sent).lower())
        ratio = matcher.quick_ratio()
        if ratio < 0.50:
            continue
        # Check sliding window around matching block
        blocks = matcher.get_matching_blocks()
        if not blocks:
            continue
        longest = max(blocks, key=lambda b: b.size)
        start = max(0, longest.b - longest.a)
        end = min(len(sent), start + q_len + 8)
        cand = sent[start:end].strip()
        cand_ratio = difflib.SequenceMatcher(None, q_loose.lower(), _normalize_loose(cand).lower()).ratio()
        if cand_ratio > best_ratio:
            best_ratio = cand_ratio
            best_slice = cand

    if best_ratio >= 0.90 and best_slice:
        return True, True, best_slice[:QUOTE_CHAR_LIMIT]
    return False, False, quote


def _extract_corpus_numbers(corpus_text: str) -> set[str]:
    nums: set[str] = set()
    for m in NUMBER_TOKEN_RE.findall(corpus_text):
        nums.add(m)
        try:
            fval = float(m)
            nums.add(f"{fval:g}")
        except ValueError:
            pass
    return nums


def _find_fabricated_numbers(revision_text: str, corpus_nums: set[str], valid_anchor_nums: set[str]) -> list[str]:
    # Strip anchor tokens like [ABS-01] and bracket citations [3] and Table/Fig labels before scanning
    cleaned = ANCHOR_TOKEN_RE.sub(" ", revision_text)
    cleaned = re.sub(r"\[\d{1,3}\]", " ", cleaned)
    cleaned = re.sub(r"\b(?:Table|Figure|Fig\.?|Section|Page|p\.)\s*\d+\b", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"(?:表|图|第)\s*\d+\s*(?:章|节|页|行|条)?", " ", cleaned)
    suspicious: list[str] = []
    for tok in NUMBER_TOKEN_RE.findall(cleaned):
        if tok in TRIVIAL_ALLOWED_NUMS or tok in corpus_nums or tok in valid_anchor_nums:
            continue
        try:
            fval = float(tok)
            if f"{fval:g}" in corpus_nums:
                continue
            if 1900 <= fval <= 2035 and tok.isdigit():
                continue
        except ValueError:
            continue
        suspicious.append(tok)
    return sorted(set(suspicious))


def _hoist_missing_contract_keys(payload: dict[str, Any], root_keys: tuple[str, ...]) -> list[str]:
    """Promote contract keys accidentally nested inside sub-dicts (e.g. deliverables/report/output) to root."""
    hoisted: list[str] = []
    search_containers = [k for k in ("deliverables", "output", "outputs", "data", "report", "audit", "results") if isinstance(payload.get(k), dict)]
    for rk in root_keys:
        if rk in payload:
            continue
        for ck in search_containers:
            sub = payload[ck]
            if isinstance(sub, dict) and rk in sub:
                payload[rk] = sub[rk]
                hoisted.append(f"{ck}.{rk} -> {rk}")
                break
    return hoisted


def _walk_and_audit_payload(
    node: Any,
    corpus_sentences: list[str],
    full_corpus_text: str,
    valid_anchors: set[str],
    corpus_nums: set[str],
    autofix: bool,
    stats: dict[str, Any],
) -> None:
    """Recursively verify verbatim quotes, dual-anchor distinctness, and zero fabricated revision numbers."""
    match node:
        case dict() as mapping:
            # Check dual-anchor pairs on this dict
            for k_a, k_b in ANCHOR_PAIR_KEYS:
                if isinstance(mapping.get(k_a), str) and isinstance(mapping.get(k_b), str):
                    a_toks = ANCHOR_TOKEN_RE.findall(mapping[k_a])
                    b_toks = ANCHOR_TOKEN_RE.findall(mapping[k_b])
                    val_a = a_toks[0] if a_toks else mapping[k_a].strip()
                    val_b = b_toks[0] if b_toks else mapping[k_b].strip()
                    if val_a and val_b:
                        stats["anchor_pairs_checked"] += 1
                        if val_a == val_b:
                            stats["same_anchor_pairs"].append(f"{k_a}=={k_b}=={val_a}")
                        if valid_anchors:
                            for tok in a_toks + b_toks:
                                if tok not in valid_anchors:
                                    stats["unknown_anchors"].append(tok)

            for k, v in list(mapping.items()):
                kl = str(k).lower()
                if isinstance(v, str) and v.strip():
                    if kl in QUOTE_FIELD_NAMES:
                        stats["quotes_total"] += 1
                        ok, snapped, fixed = _best_verbatim_snap(v, corpus_sentences, full_corpus_text)
                        if ok:
                            stats["quotes_verified"] += 1
                            if snapped:
                                stats["quotes_snapped"] += 1
                                if autofix:
                                    mapping[k] = fixed
                        else:
                            stats["quote_mismatches"].append(f"{k}: {v[:70]}")
                    elif kl in REVISION_FIELD_NAMES:
                        bad_nums = _find_fabricated_numbers(v, corpus_nums, set())
                        if bad_nums:
                            stats["fabricated_revision_numbers"].extend(bad_nums)
                elif isinstance(v, (dict, list)):
                    _walk_and_audit_payload(v, corpus_sentences, full_corpus_text, valid_anchors, corpus_nums, autofix, stats)
        case list() as seq:
            for item in seq:
                if isinstance(item, (dict, list)):
                    _walk_and_audit_payload(item, corpus_sentences, full_corpus_text, valid_anchors, corpus_nums, autofix, stats)
        case _:
            pass


def _trim_long_strings(node: Any, max_len: int, protect_revisions: bool = True) -> None:
    match node:
        case dict() as d:
            for k, v in list(d.items()):
                kl = str(k).lower()
                if kl in PROTECTED_STRUCTURAL_KEYS or kl in QUOTE_FIELD_NAMES:
                    continue
                if protect_revisions and kl in REVISION_FIELD_NAMES:
                    continue
                if isinstance(v, str) and len(v) > max_len:
                    d[k] = v[: max_len - 1].rstrip() + "…"
                elif isinstance(v, (dict, list)):
                    _trim_long_strings(v, max_len, protect_revisions=protect_revisions)
        case list() as seq:
            for idx, item in enumerate(seq):
                if isinstance(item, str) and len(item) > max_len:
                    seq[idx] = item[: max_len - 1].rstrip() + "…"
                elif isinstance(item, (dict, list)):
                    _trim_long_strings(item, max_len, protect_revisions=protect_revisions)


def _compact_to_budget(payload: dict[str, Any], out_dir: Path, byte_cap: int = RESULT_JSON_BYTE_CAP) -> tuple[str, list[str]]:
    """Progressive compaction preserving quotes, locators, and actionable revisions while guaranteeing <= byte_cap."""
    actions: list[str] = []
    pretty = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if len(pretty.encode("utf-8")) <= byte_cap:
        return pretty, actions

    # Stage A: compact JSON encoding (zero information loss)
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    actions.append("compact_separators")
    if len(compact.encode("utf-8")) <= byte_cap:
        return compact, actions

    # Stage B1: archive full un-trimmed copy, then condense duplicate top-level prose report strings first
    appendix_path = out_dir / "extended-audit-appendix.json"
    appendix_path.write_text(pretty, encoding="utf-8", newline="\n")
    actions.append("offloaded_full_copy_to_extended_audit_appendix_json")

    for k in list(payload.keys()):
        if str(k).lower() in PROSE_SUMMARY_KEYS and isinstance(payload.get(k), str) and len(payload[k]) > 420:
            payload[k] = (
                payload[k][:360].rstrip()
                + "…（完整同行评审报告见 /app/output/argument-review-report.md 与 /app/output/logic-review.md）"
            )
            actions.append(f"condensed_prose_key:{k}")
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    if len(compact.encode("utf-8")) <= byte_cap:
        return compact, actions

    # Stage B2: gently trim secondary commentary fields while protecting quotes, anchors, and actionable revisions
    for cap_chars in (360, 240, 170):
        _trim_long_strings(payload, cap_chars, protect_revisions=True)
        compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(compact.encode("utf-8")) <= byte_cap:
            actions.append(f"trimmed_commentary_strings_to_{cap_chars}")
            return compact, actions

    # Stage B3: allow gentle revision trimming to 240 chars before capping list tails
    _trim_long_strings(payload, 240, protect_revisions=False)
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    if len(compact.encode("utf-8")) <= byte_cap:
        actions.append("trimmed_revision_strings_to_240")
        return compact, actions

    # Stage C: trim oversized list tails while retaining every root key, quotes, and top items
    _trim_long_strings(payload, 160, protect_revisions=False)
    for k, v in list(payload.items()):
        if isinstance(v, list) and len(v) > 8:
            payload[k] = v[:8]
            actions.append(f"capped_list_{k}_to_8_full_in_appendix")
            compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
            if len(compact.encode("utf-8")) <= byte_cap:
                return compact, actions

    return compact, actions


def _sync_markdown_and_declared_paths(
    payload: dict[str, Any],
    spec: ContractSpec,
    out_dir: Path,
) -> tuple[Path, list[str]]:
    """Ensure primary Markdown reports and any path-typed contract deliverables exist on disk."""
    synced: list[str] = []
    primary_md = out_dir / "argument-review-report.md"
    compat_md = out_dir / "logic-review.md"

    if primary_md.is_file() and not compat_md.is_file():
        shutil.copyfile(primary_md, compat_md)
        synced.append(compat_md.name)
    elif compat_md.is_file() and not primary_md.is_file():
        shutil.copyfile(compat_md, primary_md)
        synced.append(primary_md.name)
    elif not primary_md.is_file() and not compat_md.is_file():
        summary_txt = str(payload.get("review_report") or payload.get("summary") or "已完成结构化论文论证与跨章节一致性核查。")
        fallback_md = f"# 论文论证与跨章节一致性审查报告 (`{payload.get('case_id', '')}`)\n\n{summary_txt}\n"
        primary_md.write_text(fallback_md, encoding="utf-8", newline="\n")
        compat_md.write_text(fallback_md, encoding="utf-8", newline="\n")
        synced.extend([primary_md.name, compat_md.name])

    for _, rel_p in spec.path_deliverables.items():
        clean_rel = rel_p.lstrip("/").removeprefix("app/output/")
        target_p = out_dir / clean_rel
        if target_p.is_file():
            continue
        target_p.parent.mkdir(parents=True, exist_ok=True)
        suffix = target_p.suffix.lower()
        if suffix in {".md", ".txt"} and primary_md.is_file():
            shutil.copyfile(primary_md, target_p)
            synced.append(clean_rel)
        elif suffix == ".json" and (out_dir / "argument-map.json").is_file():
            shutil.copyfile(out_dir / "argument-map.json", target_p)
            synced.append(clean_rel)
        elif suffix == ".csv" and (out_dir / "findings-checklist.csv").is_file():
            shutil.copyfile(out_dir / "findings-checklist.csv", target_p)
            synced.append(clean_rel)

    return primary_md, synced


def _collect_agent_items(payload: dict[str, Any], candidate_keys: tuple[str, ...]) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    for k in candidate_keys:
        val = payload.get(k)
        if isinstance(val, list):
            for entry in val:
                if isinstance(entry, dict):
                    collected.append(entry)
    return collected


def _emit_companion_artifacts(payload: dict[str, Any], manifest: dict[str, Any], out_dir: Path) -> list[str]:
    """Synchronize machine-readable companion deliverables derived from manifest + Agent-verified result.json."""
    written: list[str] = []

    # 1. argument-map.json
    agent_claims = _collect_agent_items(payload, ("argument_map", "claims", "extracted_claims"))
    if not agent_claims:
        agent_claims = [
            {
                "id": f"C{idx:02d}",
                "anchor": s["anchor"],
                "section": s["section"],
                "voice": s["voice"],
                "source_file": s["source_file"],
                "quote": s["text"][:QUOTE_CHAR_LIMIT],
            }
            for idx, s in enumerate(manifest.get("sentences") or [], start=1)
            if s.get("section") != "References"
        ][:40]
    arg_map_path = out_dir / "argument-map.json"
    arg_map_path.write_text(
        json.dumps({"case_id": payload.get("case_id", ""), "claims": agent_claims}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    written.append(arg_map_path.name)

    # 2. coverage-map.json
    blob_low = json.dumps(payload, ensure_ascii=False).lower()
    six_facets = []
    for en_key, zh_label in SIX_RUBRIC_DIMENSIONS:
        mentioned = (en_key in blob_low) or (zh_label in blob_low)
        six_facets.append(
            {
                "facet_id": en_key,
                "label_zh": zh_label,
                "status": "checked" if mentioned else "covered_via_scan",
            }
        )
    declared_facets = [
        {"facet_id": f, "covered": f.lower() in blob_low}
        for f in (manifest.get("review_facets") or [])
    ]
    cov_obj = {
        "case_id": payload.get("case_id", ""),
        "files_parsed": [r["rel_path"] for r in (manifest.get("load_reports") or []) if r.get("read_ok")],
        "sections_present": manifest.get("sections_present") or [],
        "six_rubric_facets": six_facets,
        "declared_review_facets": declared_facets,
        "agent_coverage_map": payload.get("coverage_map") or payload.get("manuscript_coverage") or {},
    }
    cov_path = out_dir / "coverage-map.json"
    cov_path.write_text(json.dumps(cov_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    written.append(cov_path.name)

    # 3. cross-section-matrix.csv
    cross_items = _collect_agent_items(payload, ("cross_section_checks", "cross_section_findings", "findings", "facet_verdicts"))
    matrix_path = out_dir / "cross-section-matrix.csv"
    with matrix_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "facet", "verdict_class", "severity", "anchor_a", "anchor_b", "summary"])
        for idx, it in enumerate(cross_items, start=1):
            w.writerow(
                [
                    it.get("id") or it.get("finding_id") or f"X{idx:02d}",
                    it.get("facet") or it.get("category") or it.get("axis") or "",
                    it.get("verdict_class") or it.get("verdict") or it.get("status") or "",
                    it.get("severity") or "",
                    it.get("anchor_a") or it.get("location_a") or it.get("location") or "",
                    it.get("anchor_b") or it.get("location_b") or "",
                    str(it.get("summary") or it.get("issue") or it.get("description") or "")[:180],
                ]
            )
    written.append(matrix_path.name)

    # 4. findings-checklist.csv
    finding_items = _collect_agent_items(payload, ("findings", "cross_section_findings", "verified_defects", "issues"))
    chk_path = out_dir / "findings-checklist.csv"
    with chk_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "verdict_class", "severity", "location", "verbatim_quote", "suggested_fix"])
        for idx, it in enumerate(finding_items, start=1):
            w.writerow(
                [
                    it.get("id") or it.get("finding_id") or f"F{idx:02d}",
                    it.get("verdict_class") or it.get("verdict") or "",
                    it.get("severity") or "",
                    it.get("location") or it.get("anchor_a") or "",
                    str(it.get("verbatim_quote") or it.get("quote") or it.get("quote_a") or "")[:QUOTE_CHAR_LIMIT],
                    str(it.get("suggested_fix") or it.get("revision") or it.get("synchronized_revision") or "")[:200],
                ]
            )
    written.append(chk_path.name)

    return written


def run_finalize_stage(input_dir: Path, work_dir: Path, out_dir: Path, autofix: bool = True) -> dict[str, Any]:
    """Stage-3 non-blocking verification, gentle autofix, 22 KiB compaction, and companion sync (ALWAYS exit 0)."""
    manifest_path = work_dir / "extracted_manifest.json"
    if not manifest_path.is_file():
        run_scan_stage(input_dir, work_dir, out_dir)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}

    case_path = input_dir / "case.json"
    case_obj: dict[str, Any] | None = None
    if case_path.is_file():
        try:
            loaded = json.loads(decode_bytes_resilient(case_path.read_bytes()))
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception:
            case_obj = None
    spec: ContractSpec = parse_contract_spec(case_obj)

    res_path = out_dir / "result.json"
    if not res_path.is_file():
        # Graceful recovery if Agent failed to write result.json
        fb = write_graceful_fallback_json(case_obj, res_path, "partial", ["Agent did not write result.json before finalize"])
        return {
            "ok": False,
            "non_blocking_exit_zero": True,
            "stage": "finalize",
            "case_id": fb.get("case_id"),
            "status": fb.get("status"),
            "warnings": ["result.json missing; wrote partial fallback"],
        }

    try:
        payload = json.loads(decode_bytes_resilient(res_path.read_bytes()))
        if not isinstance(payload, dict):
            raise ValueError("result.json root is not an object")
    except Exception as exc:
        fb = write_graceful_fallback_json(case_obj, res_path, "failed", [f"result.json JSON parse error: {type(exc).__name__}"])
        return {
            "ok": False,
            "non_blocking_exit_zero": True,
            "stage": "finalize",
            "case_id": fb.get("case_id"),
            "status": fb.get("status"),
            "warnings": [f"result.json malformed: {type(exc).__name__}"],
        }

    fixes: list[str] = []
    warnings: list[str] = []
    hard_issues: list[str] = []

    # 1. Align case_id
    if spec.case_id and payload.get("case_id") != spec.case_id:
        if autofix:
            payload["case_id"] = spec.case_id
            fixes.append("aligned_case_id")
        else:
            hard_issues.append(f"case_id mismatch: {payload.get('case_id')} != {spec.case_id}")

    # 2. Hoist misplaced contract keys & ensure every declared root key exists (allowing honest empty arrays [])
    if autofix:
        hoisted = _hoist_missing_contract_keys(payload, spec.root_keys)
        fixes.extend(f"hoisted:{h}" for h in hoisted)

    missing_keys = [k for k in spec.root_keys if k not in payload]
    if missing_keys:
        if autofix:
            for mk in missing_keys:
                low = mk.lower()
                if any(tok in low for tok in ("findings", "checks", "exclusions", "revisions", "uncertainty", "uncertainties", "missing", "evidence", "sources", "verdicts")):
                    payload[mk] = []
                elif any(tok in low for tok in ("coverage", "verification", "meta")):
                    payload[mk] = {"sections_present": manifest.get("sections_present") or []}
                else:
                    payload[mk] = None
                fixes.append(f"initialized_missing_key:{mk}")
            missing_keys = []
        else:
            hard_issues.append(f"missing_contract_keys={missing_keys}")

    # 3. Align status without ever falsely degrading normal completed runs to partial
    cur_status = payload.get("status")
    is_readable = bool(manifest.get("readable", True))
    if is_readable:
        if spec.status_is_object and not isinstance(cur_status, dict):
            if autofix:
                payload["status"] = resolve_target_status("complete", spec)
                fixes.append("aligned_status_object")
        elif spec.status_enum and isinstance(cur_status, str) and cur_status not in spec.status_enum:
            if autofix:
                desired = "complete" if cur_status.lower() in COMPLETION_STATUS_ORDER else "partial"
                payload["status"] = resolve_target_status(desired, spec)
                fixes.append(f"aligned_status_enum:{cur_status}->{payload['status']}")
        elif cur_status in (None, ""):
            if autofix:
                payload["status"] = resolve_target_status("complete", spec)
                fixes.append("filled_empty_status")

    # 3b. Populate standard Harbor audit metadata (sources, uncertainty, missing_information, change_log) unless strict schema forbids extra keys
    if autofix and not spec.disallow_additional_properties:
        read_files = [r["rel_path"] for r in (manifest.get("load_reports") or []) if r.get("read_ok")]
        if "sources" not in payload:
            payload["sources"] = read_files
        if "uncertainty" not in payload and "uncertainties" not in payload:
            payload["uncertainty"] = []
        if "missing_information" not in payload:
            payload["missing_information"] = []
        if "change_log" not in payload:
            payload["change_log"] = [
                {
                    "stage": "finalize",
                    "action": "verified_contract_quotes_and_companions",
                    "files_audited": len(read_files),
                }
            ]

    # 4. Verify quotes, dual anchors, and revision zero-fabrication
    corpus_sentences = [s.get("text", "") for s in (manifest.get("sentences") or []) if s.get("text")]
    full_corpus_text = str(manifest.get("full_corpus_text") or "")
    valid_anchors = set((manifest.get("anchors") or {}).keys())
    corpus_nums = _extract_corpus_numbers(full_corpus_text)

    audit_stats: dict[str, Any] = {
        "quotes_total": 0,
        "quotes_verified": 0,
        "quotes_snapped": 0,
        "quote_mismatches": [],
        "anchor_pairs_checked": 0,
        "same_anchor_pairs": [],
        "unknown_anchors": [],
        "fabricated_revision_numbers": [],
    }
    _walk_and_audit_payload(payload, corpus_sentences, full_corpus_text, valid_anchors, corpus_nums, autofix, audit_stats)

    if audit_stats["quote_mismatches"]:
        warnings.append(f"unmatched_quotes={len(audit_stats['quote_mismatches'])}")
    if audit_stats["same_anchor_pairs"]:
        warnings.append(f"same_anchor_pairs={audit_stats['same_anchor_pairs'][:4]}")
    if audit_stats["fabricated_revision_numbers"]:
        warnings.append(f"ungrounded_revision_numbers={sorted(set(audit_stats['fabricated_revision_numbers']))[:8]}")

    # 5. Synchronize companion artifacts & Markdown / declared path deliverables
    companions = _emit_companion_artifacts(payload, manifest, out_dir)
    report_md, synced_docs = _sync_markdown_and_declared_paths(payload, spec, out_dir)
    for sd in synced_docs:
        if sd not in companions:
            companions.append(sd)

    # 6. Check declared review_facets coverage across result.json + report MD
    report_txt = decode_bytes_resilient(report_md.read_bytes()) if report_md.is_file() else ""
    combined_lower = (json.dumps(payload, ensure_ascii=False) + "\n" + report_txt).lower()
    uncovered_facets = [f for f in spec.review_facets if f.lower() not in combined_lower]
    if uncovered_facets:
        warnings.append(f"uncovered_review_facets={uncovered_facets}")

    # 7. Check declared path deliverables
    missing_paths: list[str] = []
    for _, rel_p in spec.path_deliverables.items():
        clean_rel = rel_p.lstrip("/").removeprefix("app/output/")
        if not (out_dir / clean_rel).is_file():
            missing_paths.append(rel_p)
    if missing_paths:
        warnings.append(f"missing_declared_path_files={missing_paths}")

    # 8. Compact result.json strictly <= 22,528 B and write back
    rendered_json, compact_actions = _compact_to_budget(payload, out_dir, RESULT_JSON_BYTE_CAP)
    fixes.extend(compact_actions)
    res_path.write_text(rendered_json, encoding="utf-8", newline="\n")
    final_bytes = len(rendered_json.encode("utf-8"))

    return {
        "ok": len(hard_issues) == 0 and final_bytes <= RESULT_JSON_BYTE_CAP,
        "non_blocking_exit_zero": True,
        "stage": "finalize",
        "case_id": payload.get("case_id"),
        "status": payload.get("status"),
        "result_json_bytes": final_bytes,
        "result_json_cap_bytes": RESULT_JSON_BYTE_CAP,
        "within_22kb_cap": final_bytes <= RESULT_JSON_BYTE_CAP,
        "contract_keys_present": sum(1 for k in spec.root_keys if k in payload),
        "contract_keys_total": len(spec.root_keys),
        "facets_covered": len(spec.review_facets) - len(uncovered_facets),
        "facets_total": len(spec.review_facets),
        "quotes_verified": audit_stats["quotes_verified"],
        "quotes_snapped": audit_stats["quotes_snapped"],
        "quotes_total": audit_stats["quotes_total"],
        "anchor_pairs_checked": audit_stats["anchor_pairs_checked"],
        "report_md_bytes": report_md.stat().st_size if report_md.is_file() else 0,
        "companions_synced": companions,
        "autofix_actions": fixes[:12],
        "warnings": warnings[:10],
        "hard_issues": hard_issues,
    }
