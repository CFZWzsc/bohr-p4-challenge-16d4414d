"""Turn-4 non-destructive overlay merger, grounding validator, and size enforcer."""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .publisher import MAX_RESULT_BYTES, compact_json_to_limit, write_companions

MAX_OVERLAY_BYTES = 2500
VALID_STATUSES = frozenset({
    "answered",
    "success",
    "complete",
    "partial",
    "insufficient_evidence",
    "missing_input",
    "empty_input",
})
QUOTE_FIELDS = frozenset({"quote", "quote_a", "quote_b", "excerpt", "verbatim_quote", "evidence_quote"})
REV_FIELDS = frozenset({"synchronized_revision", "edit_a", "edit_b", "revision", "suggested_fix", "proposed_edit"})
NUM_CHECK_PATTERNS = [
    re.compile(r"\b[nN]\s*=\s*(\d{1,6})\b"),
    re.compile(r"\b[pP]\s*[<>=≤≥]\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)\b"),
    re.compile(r"(?<!\w)(\d{1,3}\.\d+)\s*%"),
]
SAFE_NUMS = frozenset({"0", "1", "2", "3", "4", "5", "10", "95", "99", "100", "0.05", "0.01", "0.001"})
PREFIX_EXEMPT = re.compile(r"(?:Table|Fig\.?|Figure|Section|Sec\.?|Eq\.?|Row|Line)\s*$", re.I)


def _norm(text: str) -> str:
    t = text.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", t).strip()


def _merge_overlay(result_obj: dict[str, Any], overlay_path: Path, warnings: list[str]) -> bool:
    if not overlay_path.is_file():
        return False
    raw = overlay_path.read_bytes()
    if len(raw) > MAX_OVERLAY_BYTES:
        warnings.append(f"overlay_exceeds_limit:{len(raw)}>{MAX_OVERLAY_BYTES}")
        return False
    try:
        overlay = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        warnings.append(f"overlay_invalid_json:L{exc.lineno}")
        return False
    if not isinstance(overlay, dict):
        warnings.append("overlay_not_object")
        return False

    summary_add = overlay.get("summary_append")
    if isinstance(summary_add, str) and summary_add.strip():
        cur = str(result_obj.get("summary") or "").strip()
        addition = summary_add.strip()
        if addition not in cur:
            result_obj["summary"] = (cur + " " + addition).strip()

    if isinstance(overlay.get("overlay_notes"), str) and overlay["overlay_notes"].strip():
        result_obj["overlay_notes"] = overlay["overlay_notes"].strip()

    if isinstance(overlay.get("facet_notes"), dict) and overlay["facet_notes"]:
        existing = result_obj.get("facet_notes")
        merged = dict(existing) if isinstance(existing, dict) else {}
        for k, v in overlay["facet_notes"].items():
            if isinstance(v, str) and v.strip():
                merged[str(k)] = v.strip()
        result_obj["facet_notes"] = merged

    if isinstance(overlay.get("severity_notes"), dict) and overlay["severity_notes"]:
        result_obj["severity_notes"] = {str(k): str(v) for k, v in overlay["severity_notes"].items()}

    extra_unc = overlay.get("extra_uncertainties")
    if isinstance(extra_unc, list):
        uncs = result_obj.get("uncertainties")
        if not isinstance(uncs, list):
            uncs = []
            result_obj["uncertainties"] = uncs
        for item in extra_unc:
            if isinstance(item, dict) and item not in uncs:
                uncs.append(item)
            elif isinstance(item, str) and item.strip():
                entry = {"kind": "agent_note", "detail": item.strip()}
                if entry not in uncs:
                    uncs.append(entry)
    return True


def _verify_quote(quote: str, corpus_norms: list[str], candidates: list[str]) -> tuple[bool, str]:
    q = _norm(quote)
    if len(q) < 12:
        return True, quote
    for block in corpus_norms:
        pos = block.find(q)
        if pos >= 0:
            return True, block[pos : pos + len(q)]
    ql = q.lower()
    best_score = 0.0
    best_hit = ""
    for cand in candidates:
        if not cand:
            continue
        score = SequenceMatcher(None, ql, cand.lower()).ratio()
        if score > best_score:
            best_score, best_hit = score, cand
    if best_score >= 0.90 and best_hit:
        return True, best_hit
    return False, quote


def _walk_validate(
    node: Any,
    corpus_norms: list[str],
    candidates: list[str],
    known_nums: set[str],
    autofix: bool,
    stats: dict[str, int],
    errors: list[str],
    path: str = "",
) -> None:
    if isinstance(node, dict):
        aa = node.get("anchor_a")
        bb = node.get("anchor_b")
        if isinstance(aa, str) and isinstance(bb, str) and aa.strip() and bb.strip():
            stats["pairs"] += 1
            if aa.strip().lower() == bb.strip().lower():
                errors.append(f"identical_anchor_pair:{path}:{aa}")
        for k, v in list(node.items()):
            sub = f"{path}.{k}" if path else k
            kl = k.lower()
            if kl in QUOTE_FIELDS and isinstance(v, str) and len(v.strip()) >= 12:
                stats["quotes_total"] += 1
                ok, snapped = _verify_quote(v, corpus_norms, candidates)
                if ok:
                    stats["quotes_ok"] += 1
                    if autofix and snapped != v:
                        node[k] = snapped
                        stats["quotes_snapped"] += 1
                else:
                    errors.append(f"ungrounded_quote:{sub}")
            elif kl in REV_FIELDS and isinstance(v, str) and v.strip():
                for pat in NUM_CHECK_PATTERNS:
                    for m in pat.finditer(v):
                        num_s = m.group(1)
                        pref = v[max(0, m.start() - 16) : m.start()]
                        if PREFIX_EXEMPT.search(pref) or num_s in SAFE_NUMS:
                            continue
                        try:
                            g_s = f"{float(num_s):g}"
                        except ValueError:
                            g_s = num_s
                        if num_s not in known_nums and g_s not in known_nums:
                            errors.append(f"ungrounded_revision_number:{sub}:{m.group(0)}")
            else:
                _walk_validate(v, corpus_norms, candidates, known_nums, autofix, stats, errors, sub)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _walk_validate(item, corpus_norms, candidates, known_nums, autofix, stats, errors, f"{path}[{i}]")


def finalize_with_overlay(work_dir: Path, out_dir: Path, autofix: bool = True) -> dict[str, Any]:
    """Non-destructively merge agent_overlay.json into result.json and enforce all invariants."""
    errors: list[str] = []
    warnings: list[str] = []

    result_path = out_dir / "result.json"
    if not result_path.is_file():
        return {"ok": False, "hard_errors": ["missing_result_json"], "warnings": warnings}

    try:
        result_obj = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"ok": False, "hard_errors": [f"invalid_result_json:L{exc.lineno}"], "warnings": warnings}

    if not isinstance(result_obj, dict):
        return {"ok": False, "hard_errors": ["result_json_not_object"], "warnings": warnings}

    overlay_merged = _merge_overlay(result_obj, work_dir / "agent_overlay.json", warnings)

    state_path = work_dir / "corpus_state.json"
    state: dict[str, Any] = {}
    if state_path.is_file():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = loaded
        except json.JSONDecodeError:
            warnings.append("corpus_state_parse_error")

    status_val = str(result_obj.get("status") or "").strip().lower()
    if status_val not in VALID_STATUSES:
        errors.append(f"invalid_status:{status_val}")

    contract = state.get("output_contract") or {}
    for ck in contract:
        if ck not in result_obj:
            errors.append(f"missing_contract_key:{ck}")

    corpus_norms = [_norm(str(t)) for t in (state.get("raw_texts") or {}).values() if t]
    candidates = [_norm(str(t)) for t in (state.get("anchor_texts") or {}).values() if t]
    corpus_norms.extend(candidates)
    known_nums = set(state.get("known_numbers") or [])

    stats = {"pairs": 0, "quotes_total": 0, "quotes_ok": 0, "quotes_snapped": 0}
    if corpus_norms:
        _walk_validate(result_obj, corpus_norms, candidates, known_nums, autofix, stats, errors)

    encoded, compacted = compact_json_to_limit(result_obj, MAX_RESULT_BYTES)
    if autofix or overlay_merged or len(encoded) != result_path.stat().st_size:
        result_path.write_bytes(encoded)
        write_companions(result_obj, out_dir)

    if len(encoded) > MAX_RESULT_BYTES:
        errors.append(f"result_json_oversize:{len(encoded)}>{MAX_RESULT_BYTES}")

    return {
        "ok": len(errors) == 0,
        "stage": "finalize",
        "case_id": result_obj.get("case_id"),
        "status": status_val,
        "overlay_merged": overlay_merged,
        "result_bytes": len(encoded),
        "compacted": compacted,
        "quotes_verified": stats["quotes_ok"],
        "quotes_total": stats["quotes_total"],
        "quotes_snapped": stats["quotes_snapped"],
        "anchor_pairs_checked": stats["pairs"],
        "hard_errors": errors,
        "warnings": warnings,
    }
