"""Core immutable domain models, enums, and dynamic contract parsing for LunzhengAuditor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, NamedTuple


RESULT_JSON_BYTE_CAP = 22_528
QUOTE_CHAR_LIMIT = 160
BRIEF_CHAR_BUDGET = 7_500
CHUNK_CHAR_LIMIT = 10_500

SIX_RUBRIC_DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("factual_verification", "事实核验"),
    ("citation_support", "引用支持"),
    ("methodological_design", "方法设计"),
    ("statistical_reporting", "统计报告"),
    ("argument_chain", "论证链"),
    ("academic_reporting_norms", "学术规范"),
)

KNOWN_STATUS_WORDS: frozenset[str] = frozenset(
    {
        "answered",
        "complete",
        "completed",
        "success",
        "ok",
        "pass",
        "partial",
        "incomplete",
        "warning",
        "insufficient_input",
        "missing_input",
        "empty_input",
        "insufficient_evidence",
        "failed",
        "error",
        "blocked",
    }
)

COMPLETION_STATUS_ORDER: tuple[str, ...] = (
    "answered",
    "complete",
    "completed",
    "success",
    "ok",
    "pass",
)

DEGRADED_STATUS_MAP: dict[str, tuple[str, ...]] = {
    "partial": ("partial", "incomplete", "warning"),
    "insufficient_input": ("insufficient_input", "missing_input", "partial", "failed"),
    "failed": ("failed", "error", "blocked", "partial"),
    "blocked": ("blocked", "failed", "partial"),
}

SCHEMA_META_KEYS: frozenset[str] = frozenset(
    {
        "$schema",
        "$id",
        "$defs",
        "definitions",
        "title",
        "description",
        "type",
        "required",
        "additionalProperties",
        "additionalproperties",
        "properties",
    }
)


class SectionKind(str, Enum):
    ABSTRACT = "Abstract"
    INTRODUCTION = "Introduction"
    METHODS = "Methods"
    RESULTS = "Results"
    TABLES_FIGURES = "Tables_Figures"
    DISCUSSION = "Discussion"
    CONCLUSION = "Conclusion"
    REFERENCES = "References"
    SUPPLEMENT = "Supplement"
    GENERAL = "General"


SECTION_PREFIX: dict[SectionKind, str] = {
    SectionKind.ABSTRACT: "ABS",
    SectionKind.INTRODUCTION: "INT",
    SectionKind.METHODS: "MET",
    SectionKind.RESULTS: "RES",
    SectionKind.TABLES_FIGURES: "TBL",
    SectionKind.DISCUSSION: "DIS",
    SectionKind.CONCLUSION: "CON",
    SectionKind.REFERENCES: "REF",
    SectionKind.SUPPLEMENT: "SUP",
    SectionKind.GENERAL: "GEN",
}


class VoiceRole(str, Enum):
    AUTHOR_CLAIM = "author_claim"
    CITED_OPINION = "cited_opinion"
    EXPLICIT_HYPOTHESIS = "explicit_hypothesis"
    CONTROL_OR_SENSITIVITY = "control_or_sensitivity"
    EXPLICIT_LIMITATION = "explicit_limitation"


class VerdictState(str, Enum):
    VERIFIED_DEFECT = "verified_defect"
    UNVERIFIED_OR_OMITTED = "unverified_or_omitted"
    VERIFIED_CONSISTENT = "verified_consistent"


class SentenceRecord(NamedTuple):
    anchor: str
    section: SectionKind
    source_file: str
    page_tag: str
    text: str
    voice: VoiceRole
    has_causal_verb: bool
    has_observational_cue: bool
    has_promise_cue: bool
    citation_keys: tuple[str, ...]
    numeric_tokens: tuple[str, ...]


class NumericSighting(NamedTuple):
    anchor: str
    section: str
    source_file: str
    metric_kind: str
    raw_token: str
    numeric_value: float | None
    context_excerpt: str


class CitationAuditRow(NamedTuple):
    marker: str
    cited_anchors: tuple[str, ...]
    in_reference_list: bool
    external_fulltext_present: bool
    availability_tier: str


class FileLoadReport(NamedTuple):
    rel_path: str
    media_kind: str
    parser_used: str
    pages_total: int
    pages_with_text: int
    scan_only_pages: tuple[int, ...]
    char_count: int
    read_ok: bool
    note: str


@dataclass(slots=True)
class ContractSpec:
    case_id: str
    root_keys: tuple[str, ...]
    path_deliverables: dict[str, str] = field(default_factory=dict)
    status_enum: tuple[str, ...] = ()
    status_is_object: bool = False
    disallow_additional_properties: bool = False
    review_facets: tuple[str, ...] = ()
    raw_contract: Any = None
    task_instruction: str = ""


def _parse_inline_status_enum(raw_desc: str) -> tuple[str, ...]:
    if "|" not in raw_desc and "/" not in raw_desc:
        return ()
    tokens = [
        tok.strip(" `'\".,;()[]{}")
        for tok in re.split(r"\s*[|/]\s*", raw_desc)
        if tok.strip(" `'\".,;()[]{}")
    ]
    matched = [t for t in tokens if t.lower() in KNOWN_STATUS_WORDS]
    if len(matched) >= 2 and len(matched) == len(tokens):
        return _dedup_preserve(matched)
    if "|" in raw_desc and len(matched) >= 2:
        return _dedup_preserve(matched)
    return ()


def _dedup_preserve(items: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        clean = item.strip()
        if clean and clean not in seen:
            seen.add(clean)
            ordered.append(clean)
    return tuple(ordered)


def _extract_keys_from_spec(spec: Any) -> tuple[list[str], dict[str, str], tuple[str, ...], bool, bool]:
    keys: list[str] = []
    paths: dict[str, str] = {}
    status_enum: tuple[str, ...] = ()
    status_is_obj = False
    disallow_extra = False

    match spec:
        case list() as seq:
            for elem in seq:
                match elem:
                    case str() as name:
                        keys.append(name)
                    case dict() as entry:
                        for alias in ("name", "key", "field", "id"):
                            val = entry.get(alias)
                            if isinstance(val, str) and val.strip():
                                keys.append(val)
                                if entry.get("type") == "path" and isinstance(entry.get("value"), str):
                                    paths[val.strip()] = entry["value"].strip()
                                break
        case {"properties": dict() as props, **rest}:
            disallow_extra = rest.get("additionalProperties") is False
            keys.extend(str(k) for k in props.keys())
            req_list = rest.get("required")
            if isinstance(req_list, list):
                keys.extend(str(r) for r in req_list if isinstance(r, str))
            for k, v in props.items():
                if isinstance(v, dict):
                    if v.get("type") == "path" and isinstance(v.get("value"), str):
                        paths[str(k)] = v["value"].strip()
                    if str(k) == "status":
                        if isinstance(v.get("enum"), list):
                            status_enum = tuple(str(x) for x in v["enum"] if isinstance(x, str))
                        elif isinstance(v.get("description"), str):
                            status_enum = _parse_inline_status_enum(v["description"])
                        if v.get("type") == "object":
                            status_is_obj = True
        case {"fields": (dict() | list()) as inner}:
            return _extract_keys_from_spec(inner)
        case dict() as mapping:
            disallow_extra = mapping.get("additionalProperties") is False
            for k, v in mapping.items():
                ks = str(k)
                if ks.lower() in SCHEMA_META_KEYS:
                    continue
                keys.append(ks)
                if isinstance(v, dict):
                    if v.get("type") == "path" and isinstance(v.get("value"), str):
                        paths[ks] = v["value"].strip()
                    if ks == "status":
                        if isinstance(v.get("enum"), list):
                            status_enum = tuple(str(x) for x in v["enum"] if isinstance(x, str))
                        elif isinstance(v.get("description"), str):
                            status_enum = _parse_inline_status_enum(v["description"])
                        if v.get("type") == "object":
                            status_is_obj = True
                elif ks == "status" and isinstance(v, str):
                    parsed_enum = _parse_inline_status_enum(v)
                    if parsed_enum:
                        status_enum = parsed_enum
        case _:
            pass

    return keys, paths, status_enum, status_is_obj, disallow_extra


def parse_contract_spec(case_payload: dict[str, Any] | None) -> ContractSpec:
    """Parse runtime /input/case.json across all 4 dynamic output_contract layouts."""
    if not isinstance(case_payload, dict):
        return ContractSpec(case_id="", root_keys=("case_id", "status"))

    cid = ""
    for alias in ("case_id", "id", "caseId"):
        raw = case_payload.get(alias)
        if isinstance(raw, str) and raw.strip():
            cid = raw.strip()
            break

    raw_contract = None
    for cname in ("output_contract", "outputContract", "output_contract_schema", "contract"):
        if cname in case_payload and case_payload[cname] is not None:
            raw_contract = case_payload[cname]
            break

    keys, paths, status_enum, status_is_obj, disallow_extra = _extract_keys_from_spec(raw_contract)
    ordered_keys = _dedup_preserve(keys)

    facets_raw: list[str] = []
    for fname in ("review_facets", "facets", "check_dimensions", "evaluation_facets", "dimensions"):
        val = case_payload.get(fname)
        if isinstance(val, list):
            for entry in val:
                if isinstance(entry, str) and entry.strip():
                    facets_raw.append(entry.strip())
                elif isinstance(entry, dict):
                    for k in ("id", "name", "facet", "key"):
                        if isinstance(entry.get(k), str) and entry[k].strip():
                            facets_raw.append(entry[k].strip())
                            break
            if facets_raw:
                break

    instr = ""
    for iname in ("task_instruction", "task", "instruction", "prompt"):
        val = case_payload.get(iname)
        if isinstance(val, str) and val.strip():
            instr = val.strip()
            break

    return ContractSpec(
        case_id=cid,
        root_keys=ordered_keys,
        path_deliverables=paths,
        status_enum=status_enum,
        status_is_object=status_is_obj,
        disallow_additional_properties=disallow_extra,
        review_facets=_dedup_preserve(facets_raw),
        raw_contract=raw_contract,
        task_instruction=instr,
    )


def resolve_target_status(desired_kind: str, spec: ContractSpec) -> Any:
    """Map desired semantic state ('complete'|'partial'|'insufficient_input'|'failed') to contract status."""
    if spec.status_is_object:
        code = "success" if desired_kind == "complete" else desired_kind
        return {"code": code, "reason": "" if desired_kind == "complete" else f"state={desired_kind}"}

    enum_vals = spec.status_enum
    if desired_kind == "complete":
        if enum_vals:
            for pref in COMPLETION_STATUS_ORDER:
                for cand in enum_vals:
                    if cand.lower() == pref:
                        return cand
            return enum_vals[0]
        return "answered"

    candidates = DEGRADED_STATUS_MAP.get(desired_kind, (desired_kind, "partial"))
    if enum_vals:
        for pref in candidates:
            for cand in enum_vals:
                if cand.lower() == pref:
                    return cand
        return enum_vals[-1]
    return candidates[0]
