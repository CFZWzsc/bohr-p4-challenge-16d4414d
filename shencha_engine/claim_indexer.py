"""Stage-1 deterministic section anchor indexer, cross-section probe, and brief generator."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterator

from .doc_loader import ingest_input_directory
from .models import (
    BRIEF_CHAR_BUDGET,
    CHUNK_CHAR_LIMIT,
    SECTION_PREFIX,
    SIX_RUBRIC_DIMENSIONS,
    CitationAuditRow,
    ContractSpec,
    FileLoadReport,
    NumericSighting,
    SectionKind,
    SentenceRecord,
    VoiceRole,
    parse_contract_spec,
    resolve_target_status,
)

HEADING_RULES: tuple[tuple[SectionKind, re.Pattern[str]], ...] = (
    (SectionKind.ABSTRACT, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:abstract|summary|摘要)\b", re.I)),
    (SectionKind.INTRODUCTION, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:introduction|background|引言|背景)\b", re.I)),
    (SectionKind.METHODS, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:methods?|materials?\s+and\s+methods?|methodology|study\s+design|experimental|方法|研究设计|材料与方法)\b", re.I)),
    (SectionKind.RESULTS, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:results?|findings?|experimental\s+results?|结果|实验结果)\b", re.I)),
    (SectionKind.TABLES_FIGURES, re.compile(r"^(?:#+\s*)?(?:table|fig(?:ure)?|表|图)\s*\d*\b", re.I)),
    (SectionKind.DISCUSSION, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:discussion|limitations?|讨论|局限)\b", re.I)),
    (SectionKind.CONCLUSION, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:conclusions?|concluding\s+remarks?|结论|总结)\b", re.I)),
    (SectionKind.REFERENCES, re.compile(r"^(?:#+\s*)?(?:\d+\.?\s*)?(?:references?|bibliography|参考文献)\b", re.I)),
    (SectionKind.SUPPLEMENT, re.compile(r"^(?:#+\s*)?(?:supplement(?:ary|al)?|appendix|supporting\s+information|补充材料|附录)\b", re.I)),
)

CAUSAL_CUE_RE = re.compile(
    r"\b(?:proves?|proved|directly\s+causes?|causally\s+(?:drives?|increases?|reduces?|improves?)|"
    r"causal\s+(?:effect|reduction|mechanism|gain)|demonstrates?\s+causality|establishes?\s+causality)\b|"
    r"(?:直接导致|因果驱动|证明了因果|确立了因果)",
    re.I,
)
OBSERVATIONAL_CUE_RE = re.compile(
    r"\b(?:observational|cross-sectional|retrospective|without\s+randomization|non-randomized|"
    r"no\s+experimental\s+(?:intervention|manipulation|perturbation)|correlational\s+survey)\b|"
    r"(?:观察性|横断面|回顾性|无随机|非随机|未进行干预)",
    re.I,
)
HYPOTHESIS_CUE_RE = re.compile(
    r"\b(?:hypothetically|if\s+future\s+(?:trials?|studies?|experiments?)|we\s+hypothesize\s+that|"
    r"could\s+plausibly|in\s+a\s+counterfactual|under\s+an\s+idealized\s+scenario)\b|"
    r"(?:假设在|反事实|若未来试验|假定在理想条件)",
    re.I,
)
CONTROL_CUE_RE = re.compile(
    r"\b(?:negative\s+control|positive\s+control|placebo|sham\s+group|abiotic\s+control|"
    r"pre-specified\s+control|sensitivity\s+analysis|blank\s+control|inert\s+control)\b|"
    r"(?:阴性对照|阳性对照|空白对照|敏感性分析|安慰剂对照)",
    re.I,
)
LIMITATION_CUE_RE = re.compile(
    r"\b(?:limitation(?:s)?\s+(?:of|is|are|include|remain)|cannot\s+establish\s+causality|"
    r"unmeasured\s+confound|caveat(?:s)?|we\s+did\s+not\s+(?:perform|measure|collect))\b|"
    r"(?:本研究局限|局限在于|未测量混杂|未能开展)",
    re.I,
)
CITED_VOICE_RE = re.compile(
    r"(?:\b(?:prior\s+work|previous\s+stud(?:y|ies)|earlier\s+reports?|recent\s+synthesis)\b|"
    r"\b[A-Z][a-z]+\s+et\s+al\.?\s*\(\d{4}\)\s+(?:reported|argued|estimated|demonstrated|found|showed|noted)|"
    r"(?:前人研究|既往研究|已有文献))",
    re.I,
)
PROMISE_CUE_RE = re.compile(
    r"\b(?:we\s+(?:specifically\s+|further\s+)?(?:promise|commit|aim|plan|seek)\s+to|"
    r"here\s+we\s+(?:test|evaluate|examine|assess)\s+whether|"
    r"(?:second|third)\s+(?:objective|aim)\s+is\s+to|"
    r"will\s+(?:evaluate|deliver|perform|test|stratify)|"
    r"stratified\s+(?:subgroup|sensitivity)\s+analysis\s+in\s+the\s+results)\b|"
    r"(?:承诺在结果|将在结果中|拟在结果部分|本文旨在检验|进一步分层检验)",
    re.I,
)
SIG_CLAIM_RE = re.compile(
    r"\b(?:statistically\s+significant|significantly\s+(?:higher|lower|increased|decreased|greater|reduced))\b|"
    r"(?:统计显著|显著提高|显著增加|显著降低|显著高于|显著低于)",
    re.I,
)

BRACKET_CIT_RE = re.compile(r"\[(\d{1,3}(?:\s*[,;\-–]\s*\d{1,3})*)\]")
AUTHOR_YEAR_CIT_RE = re.compile(r"\b([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?\s*\((?:19|20)\d{2}[a-z]?\))")
REF_ENTRY_NUM_RE = re.compile(r"^\s*(?:\[(\d{1,3})\][\.\):]?\s+|(\d{1,3})[\.\)]\s+)(.+)$")

SAMPLE_SIZE_RE = re.compile(r"\b[nN]\s*=\s*(\d{1,6})\b")
PERCENT_RE = re.compile(r"([+\-]?\d+(?:\.\d+)?)\s*%")
PVAL_RE = re.compile(r"\bp\s*([<=>≤≥])\s*(0?\.\d+|\d+\.\d+(?:e[+\-]?\d+)?)", re.I)
CI_RE = re.compile(r"(?:95%\s*CI|CI\s*95%?)\s*[:=]?\s*[\[\(]\s*([+\-]?\d+(?:\.\d+)?)\s*[,;to–\-]+\s*([+\-]?\d+(?:\.\d+)?)\s*[\]\)]", re.I)
EFFECT_RATIO_RE = re.compile(r"\b(OR|HR|RR|beta|β|r|R2|R\^2)\s*=\s*([+\-]?\d+(?:\.\d+)?)", re.I)


def _classify_heading(line: str) -> SectionKind | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 95:
        return None
    if stripped.endswith(".") and not stripped.startswith("#"):
        return None
    for kind, pat in HEADING_RULES:
        if pat.match(stripped):
            return kind
    return None


def _split_sentences(block: str) -> Iterator[str]:
    clean = re.sub(r"[ \t]+", " ", block).strip()
    if not clean:
        return
    if clean.startswith(("Row ", "Columns:", "# Table")):
        for line in clean.splitlines():
            s = line.strip()
            if s:
                yield s
        return
    # Protect common scientific abbreviations before splitting
    protected = re.sub(r"\b(et\s+al|Fig|Eq|Ref|vs|Dr|Prof|No|e\.g|i\.e)\.", r"\1<DOT>", clean)
    for part in re.split(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\[(\"'\u4e00-\u9fff])|(?<=[。！？])", protected):
        restored = part.replace("<DOT>", ".").strip()
        if restored:
            yield restored


def _classify_voice(sentence: str, section: SectionKind) -> VoiceRole:
    if section == SectionKind.REFERENCES:
        return VoiceRole.CITED_OPINION
    if CONTROL_CUE_RE.search(sentence):
        return VoiceRole.CONTROL_OR_SENSITIVITY
    if HYPOTHESIS_CUE_RE.search(sentence):
        return VoiceRole.EXPLICIT_HYPOTHESIS
    if LIMITATION_CUE_RE.search(sentence):
        return VoiceRole.EXPLICIT_LIMITATION
    if CITED_VOICE_RE.search(sentence):
        return VoiceRole.CITED_OPINION
    return VoiceRole.AUTHOR_CLAIM


def _expand_bracket_citations(text: str) -> list[str]:
    markers: list[str] = []
    for grp in BRACKET_CIT_RE.findall(text):
        for piece in re.split(r"[,;]", grp):
            piece = piece.strip()
            if "-" in piece or "–" in piece:
                bounds = re.split(r"[\-–]", piece)
                if len(bounds) == 2 and bounds[0].strip().isdigit() and bounds[1].strip().isdigit():
                    lo, hi = int(bounds[0].strip()), int(bounds[1].strip())
                    if 0 < hi - lo <= 20:
                        markers.extend(f"[{n}]" for n in range(lo, hi + 1))
                        continue
            if piece.isdigit():
                markers.append(f"[{int(piece)}]")
    return markers


def _extract_numeric_sightings(rec_anchor: str, sec_name: str, src_file: str, sentence: str) -> tuple[list[NumericSighting], list[str]]:
    sightings: list[NumericSighting] = []
    raw_tokens: list[str] = []
    snippet = sentence[:140]

    for m in SAMPLE_SIZE_RE.finditer(sentence):
        tok = f"n={m.group(1)}"
        raw_tokens.append(tok)
        sightings.append(NumericSighting(rec_anchor, sec_name, src_file, "sample_size", tok, float(m.group(1)), snippet))

    for m in PERCENT_RE.finditer(sentence):
        tok = f"{m.group(1)}%"
        raw_tokens.append(tok)
        sightings.append(NumericSighting(rec_anchor, sec_name, src_file, "percent", tok, float(m.group(1)), snippet))

    for m in PVAL_RE.finditer(sentence):
        tok = f"p{m.group(1)}{m.group(2)}"
        raw_tokens.append(tok)
        try:
            pval = float(m.group(2))
        except ValueError:
            pval = None
        sightings.append(NumericSighting(rec_anchor, sec_name, src_file, "p_value", tok, pval, snippet))

    for m in CI_RE.finditer(sentence):
        tok = f"95%CI[{m.group(1)},{m.group(2)}]"
        raw_tokens.append(tok)
        sightings.append(NumericSighting(rec_anchor, sec_name, src_file, "confidence_interval", tok, None, snippet))

    for m in EFFECT_RATIO_RE.finditer(sentence):
        tok = f"{m.group(1)}={m.group(2)}"
        raw_tokens.append(tok)
        sightings.append(NumericSighting(rec_anchor, sec_name, src_file, "effect_stat", tok, float(m.group(2)), snippet))

    return sightings, raw_tokens


def index_manuscript_carriers(
    carriers: list[tuple[str, list[tuple[str, str]]]],
) -> tuple[list[SentenceRecord], list[NumericSighting], list[CitationAuditRow], dict[str, str]]:
    """Segment all loaded carriers into stable anchored sentences, numeric ledger, and citation links."""
    records: list[SentenceRecord] = []
    sightings: list[NumericSighting] = []
    section_counters: Counter[SectionKind] = Counter()
    ref_definitions: dict[str, str] = {}
    ref_raw_lines: list[str] = []
    cited_map: dict[str, list[str]] = defaultdict(list)
    ay_cited_map: dict[str, list[str]] = defaultdict(list)

    # Identify external reference files present in input directory
    ref_file_names = {
        rel.lower()
        for rel, _ in carriers
        if any(tok in rel.lower() for tok in ("ref", "cited", "literature", "supplement_paper"))
    }

    for rel, page_chunks in carriers:
        is_table_file = rel.lower().endswith((".csv", ".tsv", ".xlsx"))
        current_sec = SectionKind.TABLES_FIGURES if is_table_file else SectionKind.GENERAL

        for page_tag, page_text in page_chunks:
            if not page_text.strip():
                continue
            for raw_block in re.split(r"\n\s*\n", page_text):
                lines = [ln.strip() for ln in raw_block.splitlines() if ln.strip()]
                if not lines:
                    continue
                first_sec = _classify_heading(lines[0])
                if first_sec is not None and not is_table_file:
                    current_sec = first_sec
                    lines = lines[1:]
                    if not lines:
                        continue

                if current_sec == SectionKind.REFERENCES:
                    for ref_line in lines:
                        ref_raw_lines.append(ref_line)
                        m_ref = REF_ENTRY_NUM_RE.match(ref_line)
                        if m_ref:
                            ref_num = m_ref.group(1) or m_ref.group(2)
                            ref_definitions[f"[{int(ref_num)}]"] = m_ref.group(3).strip()
                        section_counters[current_sec] += 1
                        anchor = f"[{SECTION_PREFIX[current_sec]}-{section_counters[current_sec]:02d}]"
                        records.append(
                            SentenceRecord(
                                anchor=anchor,
                                section=current_sec,
                                source_file=rel,
                                page_tag=page_tag,
                                text=ref_line,
                                voice=VoiceRole.CITED_OPINION,
                                has_causal_verb=False,
                                has_observational_cue=False,
                                has_promise_cue=False,
                                citation_keys=(),
                                numeric_tokens=(),
                            )
                        )
                    continue

                body_text = "\n".join(lines) if is_table_file else " ".join(lines)
                for sent in _split_sentences(body_text):
                    if len(sent) < 4:
                        continue
                    section_counters[current_sec] += 1
                    anchor = f"[{SECTION_PREFIX[current_sec]}-{section_counters[current_sec]:02d}]"
                    voice = _classify_voice(sent, current_sec)
                    cits = _expand_bracket_citations(sent)
                    ay_cits = AUTHOR_YEAR_CIT_RE.findall(sent)
                    all_cits = tuple(dict.fromkeys(cits + ay_cits))
                    for ck in cits:
                        cited_map[ck].append(anchor)
                    for ay in ay_cits:
                        ay_cited_map[ay].append(anchor)
                    sent_sightings, raw_nums = _extract_numeric_sightings(anchor, current_sec.value, rel, sent)
                    sightings.extend(sent_sightings)
                    records.append(
                        SentenceRecord(
                            anchor=anchor,
                            section=current_sec,
                            source_file=rel,
                            page_tag=page_tag,
                            text=sent,
                            voice=voice,
                            has_causal_verb=bool(CAUSAL_CUE_RE.search(sent)),
                            has_observational_cue=bool(OBSERVATIONAL_CUE_RE.search(sent)),
                            has_promise_cue=bool(PROMISE_CUE_RE.search(sent)),
                            citation_keys=all_cits,
                            numeric_tokens=tuple(raw_nums),
                        )
                    )

    citation_rows: list[CitationAuditRow] = []
    for marker in sorted(cited_map.keys(), key=lambda x: int(x.strip("[]")) if x.strip("[]").isdigit() else 9999):
        in_refs = marker in ref_definitions
        ext_present = bool(ref_file_names)
        if not in_refs:
            tier = "dangling_citation"
        elif ext_present:
            tier = "external_file_check_required"
        else:
            tier = "reference_entry_only_no_fulltext"
        citation_rows.append(
            CitationAuditRow(
                marker=marker,
                cited_anchors=tuple(dict.fromkeys(cited_map[marker])),
                in_reference_list=in_refs,
                external_fulltext_present=ext_present,
                availability_tier=tier,
            )
        )

    for ay_marker in sorted(ay_cited_map.keys()):
        if ay_marker in {c.marker for c in citation_rows}:
            continue
        m_ay = re.match(r"^([A-Z][A-Za-z\-]+).*?\(((?:19|20)\d{2}[a-z]?)\)", ay_marker)
        in_refs = True
        if m_ay and ref_raw_lines:
            surname_low = m_ay.group(1).lower()
            yr = m_ay.group(2)
            in_refs = any((surname_low in rl.lower() and yr[:4] in rl) for rl in ref_raw_lines)
        elif not ref_raw_lines and not ref_definitions:
            in_refs = False
        ext_present = bool(ref_file_names)
        if not in_refs and (ref_raw_lines or ref_definitions):
            tier = "dangling_citation"
        elif ext_present:
            tier = "external_file_check_required"
        else:
            tier = "reference_entry_only_no_fulltext"
        citation_rows.append(
            CitationAuditRow(
                marker=ay_marker,
                cited_anchors=tuple(dict.fromkeys(ay_cited_map[ay_marker])),
                in_reference_list=in_refs,
                external_fulltext_present=ext_present,
                availability_tier=tier,
            )
        )

    return records, sightings, citation_rows, ref_definitions


def _probe_cross_section_leads(
    records: list[SentenceRecord],
    sightings: list[NumericSighting],
    citations: list[CitationAuditRow],
) -> dict[str, list[str]]:
    """Generate deterministic candidate clues (never verdicts) to guide Agent semantic audit."""
    leads: dict[str, list[str]] = {
        "sample_size_spread": [],
        "percent_or_pvalue_spread": [],
        "causal_vs_design_tension": [],
        "intro_promises": [],
        "citation_boundaries": [],
        "anti_false_positive_guards": [],
    }

    # 1. Sample size discrepancies across sections
    n_by_sec: dict[str, set[str]] = defaultdict(set)
    for s in sightings:
        if s.metric_kind == "sample_size":
            n_by_sec[s.section].add(f"{s.raw_token}@{s.anchor}")
    distinct_n = {s.numeric_value for s in sightings if s.metric_kind == "sample_size" and s.numeric_value is not None}
    if len(distinct_n) >= 2:
        summary = "; ".join(f"{sec}: {', '.join(sorted(vals)[:4])}" for sec, vals in n_by_sec.items())
        leads["sample_size_spread"].append(f"多章节样本量差异需核对筛选/分析口径 -> {summary}")

    # 2. Percentages & p-values across Abstract/Results/Tables/Conclusion
    pct_items = [s for s in sightings if s.metric_kind == "percent"]
    pval_items = [s for s in sightings if s.metric_kind == "p_value"]
    if pct_items:
        leads["percent_or_pvalue_spread"].append(
            "百分比数值分布: " + "; ".join(f"{s.raw_token}({s.anchor}/{s.section})" for s in pct_items[:10])
        )
    if pval_items:
        sig_tags = [f"{s.raw_token}({s.anchor}/{s.section})" for s in pval_items[:10]]
        leads["percent_or_pvalue_spread"].append("p值分布: " + "; ".join(sig_tags))
        nonsig_anchors = [
            f"{s.raw_token}@{s.anchor}"
            for s in pval_items
            if s.numeric_value is not None and s.numeric_value >= 0.05 and "=" in s.raw_token
        ]
        sig_claim_anchors = [
            r.anchor
            for r in records
            if r.voice == VoiceRole.AUTHOR_CLAIM
            and r.section in (SectionKind.ABSTRACT, SectionKind.DISCUSSION, SectionKind.CONCLUSION)
            and SIG_CLAIM_RE.search(r.text)
        ]
        if nonsig_anchors and sig_claim_anchors:
            leads["percent_or_pvalue_spread"].append(
                f"SAMPL显著性极性预警: 非显著检验 {nonsig_anchors[:4]} 与显著性宣称 {sig_claim_anchors[:4]} 共存，请逐句核对结局指标是否同一"
            )

    # 3. Observational design vs strong causal assertions
    obs_anchors = [r.anchor for r in records if r.has_observational_cue and r.voice == VoiceRole.AUTHOR_CLAIM]
    causal_anchors = [r.anchor for r in records if r.has_causal_verb and r.voice == VoiceRole.AUTHOR_CLAIM]
    if obs_anchors and causal_anchors:
        leads["causal_vs_design_tension"].append(
            f"观察性设计声明 {obs_anchors[:4]} 与强因果措辞 {causal_anchors[:6]} 并存，需核验结论强度是否越界"
        )

    # 4. Introduction promises
    for r in records:
        if r.section == SectionKind.INTRODUCTION and r.has_promise_cue:
            leads["intro_promises"].append(f"{r.anchor}: {r.text[:140]}")

    # 5. Citation availability tiers
    for c in citations:
        if c.availability_tier == "dangling_citation":
            leads["citation_boundaries"].append(f"悬空引用 {c.marker} 出现在 {list(c.cited_anchors)}，文末 References 无对应条目")
        elif c.availability_tier == "reference_entry_only_no_fulltext":
            leads["citation_boundaries"].append(
                f"仅参考文献条目 {c.marker} ({list(c.cited_anchors)})，/input 未附被引原文 -> 禁判引用不支持，仅可标待复核"
            )

    # 6. Anti-false-positive guards
    for r in records:
        if r.voice in (VoiceRole.CONTROL_OR_SENSITIVITY, VoiceRole.EXPLICIT_HYPOTHESIS, VoiceRole.CITED_OPINION, VoiceRole.EXPLICIT_LIMITATION):
            if r.section != SectionKind.REFERENCES:
                leads["anti_false_positive_guards"].append(f"{r.anchor} [{r.voice.value}]: {r.text[:110]}")

    return leads


def _write_indexed_manuscript(records: list[SentenceRecord], work_dir: Path, case_id: str) -> list[str]:
    """Write full anchored manuscript text; auto-chunk if > CHUNK_CHAR_LIMIT to prevent silent truncation."""
    grouped: dict[SectionKind, list[SentenceRecord]] = defaultdict(list)
    for r in records:
        grouped[r.section].append(r)

    lines: list[str] = [f"# Anchored Full Manuscript Index ({case_id or 'unnamed'})", ""]
    for sec in SectionKind:
        sec_recs = grouped.get(sec)
        if not sec_recs:
            continue
        lines.append(f"## {sec.value}")
        for r in sec_recs:
            tag = f" [voice={r.voice.value}]" if r.voice != VoiceRole.AUTHOR_CLAIM else ""
            lines.append(f"{r.anchor} ({r.source_file}:{r.page_tag}){tag} {r.text}")
        lines.append("")

    full_text = "\n".join(lines).strip() + "\n"
    main_path = work_dir / "indexed_manuscript.txt"
    main_path.write_text(full_text, encoding="utf-8", newline="\n")

    if len(full_text) <= CHUNK_CHAR_LIMIT:
        return ["/app/work/indexed_manuscript.txt"]

    # Partition by section lines into clean chunks <= CHUNK_CHAR_LIMIT
    chunk_paths: list[str] = []
    buf: list[str] = []
    buf_len = 0
    chunk_idx = 1
    for ln in full_text.splitlines():
        if buf and buf_len + len(ln) + 1 > CHUNK_CHAR_LIMIT:
            cp = work_dir / f"manuscript_chunk_{chunk_idx:02d}.txt"
            cp.write_text("\n".join(buf) + "\n", encoding="utf-8", newline="\n")
            chunk_paths.append(f"/app/work/{cp.name}")
            chunk_idx += 1
            buf = [ln]
            buf_len = len(ln)
        else:
            buf.append(ln)
            buf_len += len(ln) + 1
    if buf:
        cp = work_dir / f"manuscript_chunk_{chunk_idx:02d}.txt"
        cp.write_text("\n".join(buf) + "\n", encoding="utf-8", newline="\n")
        chunk_paths.append(f"/app/work/{cp.name}")
    return chunk_paths


def _write_metrics_ledger(sightings: list[NumericSighting], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "section_metrics_ledger.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["anchor", "section", "source_file", "metric_kind", "raw_token", "numeric_value", "context_excerpt"])
        for s in sightings:
            writer.writerow([s.anchor, s.section, s.source_file, s.metric_kind, s.raw_token, "" if s.numeric_value is None else s.numeric_value, s.context_excerpt])
    return csv_path


def _write_audit_brief(
    spec: ContractSpec,
    reports: list[FileLoadReport],
    records: list[SentenceRecord],
    leads: dict[str, list[str]],
    read_targets: list[str],
    work_dir: Path,
) -> Path:
    sections_present = sorted({r.section.value for r in records})
    scan_only = [f"{r.rel_path}:pages{list(r.scan_only_pages)}" for r in reports if r.scan_only_pages]
    target_status = resolve_target_status("complete", spec)
    buf: list[str] = [
        f"# 论文论证审查简报 (`{spec.case_id or 'unknown'}`)",
        "",
        "## 1. 运行时契约与交付要求",
        f"- `case_id`: `{spec.case_id}`",
        f"- 推荐完成态 `status`: `{json.dumps(target_status, ensure_ascii=False)}`",
        f"- 必须位于 `result.json` 根层的契约键 ({len(spec.root_keys)}): `{list(spec.root_keys)}`",
    ]
    if spec.path_deliverables:
        buf.append(f"- 契约声明路径产物: `{json.dumps(spec.path_deliverables, ensure_ascii=False)}`")
    if spec.review_facets:
        buf.append(f"- 案例声明 `review_facets` ({len(spec.review_facets)}): `{list(spec.review_facets)}`")
    buf.append("- 六类基础审查面: " + "、".join(f"{zh}(`{en}`)" for en, zh in SIX_RUBRIC_DIMENSIONS))
    buf.append("- 原始 `output_contract`:")
    buf.append("```json")
    buf.append(json.dumps(spec.raw_contract, ensure_ascii=False, indent=2)[:1800])
    buf.append("```")
    buf.extend(
        [
            "",
            "## 2. 全文覆盖与防截断清单",
            f"- 待读全文文件（本轮一次并行读完）: `{read_targets}`",
            f"- 解析文件 ({len(reports)}): " + "; ".join(f"{r.rel_path}({r.parser_used}, {r.pages_with_text}/{r.pages_total}p, {r.char_count}c)" for r in reports),
            f"- 命中规范章节 ({len(sections_present)}): `{sections_present}` | 总句级锚点: `{len(records)}`",
            f"- 纯扫描/空白页告警: `{scan_only or 'none'}`",
            "",
            "## 3. 确定性跨章节线索（供语义复核，非预制裁决；无真实问题时诚实留空数组 `[]`）",
        ]
    )
    for label, title in (
        ("sample_size_spread", "样本量口径线索"),
        ("percent_or_pvalue_spread", "数值与显著性分布"),
        ("causal_vs_design_tension", "因果强度与研究设计张力"),
        ("intro_promises", "引言承诺条目"),
        ("citation_boundaries", "引用可得性与悬空检查"),
        ("anti_false_positive_guards", "反误报隔离线索（对照/假设/他引/局限）"),
    ):
        items = leads.get(label) or []
        if items:
            buf.append(f"### {title}")
            for it in items[:8]:
                buf.append(f"- {it}")

    text = "\n".join(buf).strip() + "\n"
    if len(text) > BRIEF_CHAR_BUDGET:
        text = text[: BRIEF_CHAR_BUDGET - 48].rstrip() + "\n\n[Brief trimmed; full text in indexed_manuscript.txt]\n"
    brief_path = work_dir / "audit_brief.md"
    brief_path.write_text(text, encoding="utf-8", newline="\n")
    return brief_path


def write_graceful_fallback_json(
    case_obj: dict[str, Any] | None,
    out_json: Path,
    reason_code: str,
    missing_items: list[str],
    load_reports: list[FileLoadReport] | None = None,
) -> dict[str, Any]:
    """Emit a contract-complete honest degraded result.json (missing/empty/scanned input) without fabricating data."""
    spec = parse_contract_spec(case_obj)
    status_val = resolve_target_status(reason_code, spec)
    payload: dict[str, Any] = {
        "case_id": spec.case_id,
        "status": status_val,
    }
    default_unc = [
        {
            "kind": reason_code,
            "item": "input_materials",
            "detail": "; ".join(missing_items) if missing_items else "No readable manuscript material supplied.",
            "resolution": "Provide readable case.json and manuscript files under /input and rerun.",
        }
    ]
    for key in spec.root_keys:
        if key in payload:
            continue
        low = key.lower()
        if "missing" in low:
            payload[key] = list(missing_items)
        elif "uncertaint" in low:
            payload[key] = list(default_unc)
        elif any(tok in low for tok in ("findings", "checks", "exclusions", "revisions", "evidence", "sources", "map", "verdicts")) and "coverage" not in low:
            payload[key] = []
        elif any(tok in low for tok in ("coverage", "verification", "meta")):
            payload[key] = {
                "files_read": [r.rel_path for r in (load_reports or []) if r.read_ok],
                "not_checked": list(missing_items),
                "complete_manuscript_available": False,
            }
        elif any(tok in low for tok in ("report", "summary")):
            payload[key] = f"输入材料不足或无法解析（状态：{status_val}），未编造任何审稿结论。原因：{'；'.join(missing_items)}"
        else:
            payload[key] = None

    payload.setdefault("missing_information", list(missing_items))
    payload.setdefault("uncertainty", default_unc)
    payload.setdefault("change_log", [{"stage": "fallback", "action": "graceful_degradation", "reason": reason_code}])
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return payload


def run_scan_stage(input_dir: Path, work_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Stage-1 deterministic scan: extract, anchor, probe leads, write brief & metrics CSV (no empty stub result.json on normal cases)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    case_obj, task_text, carriers, reports, load_errors = ingest_input_directory(input_dir)
    spec = parse_contract_spec(case_obj)

    readable_carriers = [c for c in carriers if any(txt.strip() for _, txt in c[1])]
    if not readable_carriers:
        missing_reasons = list(load_errors)
        if not missing_reasons:
            scan_pdfs = [r.rel_path for r in reports if r.media_kind == "pdf" and not r.read_ok]
            if scan_pdfs:
                missing_reasons.append(f"PDF has no extractable text layer (scanned/blank): {', '.join(scan_pdfs)}")
            else:
                missing_reasons.append("No readable manuscript or supplementary files found in input directory")
        reason_code = "failed" if (load_errors and "parse error" in " ".join(load_errors)) else "insufficient_input"
        fb = write_graceful_fallback_json(case_obj, out_dir / "result.json", reason_code, missing_reasons, reports)
        # Also write minimal manifest so Stage-3 finalize stays consistent if called
        manifest = {
            "case_id": spec.case_id,
            "readable": False,
            "reason_code": reason_code,
            "missing_reasons": missing_reasons,
            "contract_keys": list(spec.root_keys),
            "review_facets": list(spec.review_facets),
            "status_enum": list(spec.status_enum),
            "status_is_object": spec.status_is_object,
            "disallow_additional_properties": spec.disallow_additional_properties,
            "path_deliverables": spec.path_deliverables,
            "load_reports": [r._asdict() for r in reports],
            "anchors": {},
            "sentences": [],
            "citations": [],
            "full_corpus_text": "",
        }
        (work_dir / "extracted_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        return {
            "ok": True,
            "stage": "scan",
            "degraded_fallback_written": True,
            "case_id": spec.case_id,
            "status": fb.get("status"),
            "missing_reasons": missing_reasons,
        }

    records, sightings, citations, ref_defs = index_manuscript_carriers(readable_carriers)
    leads = _probe_cross_section_leads(records, sightings, citations)
    read_targets = _write_indexed_manuscript(records, work_dir, spec.case_id)
    metrics_csv = _write_metrics_ledger(sightings, out_dir)
    brief_path = _write_audit_brief(spec, reports, records, leads, read_targets, work_dir)

    full_corpus = "\n".join(r.text for r in records)
    manifest = {
        "case_id": spec.case_id,
        "readable": True,
        "task_text_present": bool(task_text),
        "contract_keys": list(spec.root_keys),
        "review_facets": list(spec.review_facets),
        "status_enum": list(spec.status_enum),
        "status_is_object": spec.status_is_object,
        "path_deliverables": spec.path_deliverables,
        "load_reports": [r._asdict() for r in reports],
        "sections_present": sorted({r.section.value for r in records}),
        "anchors": {r.anchor: {"section": r.section.value, "source": r.source_file, "page": r.page_tag, "voice": r.voice.value, "text": r.text} for r in records},
        "sentences": [r._asdict() for r in records],
        "sightings": [s._asdict() for s in sightings],
        "citations": [c._asdict() for c in citations],
        "reference_entries": ref_defs,
        "read_targets": read_targets,
        "full_corpus_text": full_corpus,
    }
    (work_dir / "extracted_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    return {
        "ok": True,
        "stage": "scan",
        "degraded_fallback_written": False,
        "case_id": spec.case_id,
        "files_parsed": len(reports),
        "pages_with_text": sum(r.pages_with_text for r in reports),
        "scan_only_pages": sum(len(r.scan_only_pages) for r in reports),
        "sections_present": manifest["sections_present"],
        "sentences_anchored": len(records),
        "numeric_sightings": len(sightings),
        "citations_tracked": len(citations),
        "dangling_citations": [c.marker for c in citations if c.availability_tier == "dangling_citation"],
        "brief_path": f"/app/work/{brief_path.name}",
        "read_targets": read_targets,
        "metrics_csv": f"/app/output/{metrics_csv.name}",
    }
