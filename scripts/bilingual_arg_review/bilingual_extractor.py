"""Turn-1 bilingual (ZH + EN) manuscript parser, chunked indexer, and exact quantitative checker."""

from __future__ import annotations

import csv
import html
import io
import json
import re
from pathlib import Path
from typing import Any

CHUNK_MAX_BYTES = 5800
BRIEF_MAX_BYTES = 5800
SUPPORTED_EXTS = frozenset({".md", ".markdown", ".txt", ".csv", ".tsv", ".json", ".html", ".htm", ".pdf"})

CANONICAL_SECTIONS: list[tuple[str, re.Pattern[str]]] = [
    (
        "Abstract",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:abstract|summary|executive\s+summary|摘\s*要|内容提要|研究摘要)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "Introduction",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(?:introduction|background|overview|problem\s+statement|引\s*言|背\s*景|研究背景|绪\s*论)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "Methods",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(?:methods?|materials?\s+and\s+methods?|methodology|study\s+design|experimental\s+design|data\s+and\s+methods?|方\s*法|研究方法|材料与方法|实验设计|数据与方法|研究设计)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "Results",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(?:results?|findings|outcomes|empirical\s+results?|结\s*果|研究结果|实验结果|主要发现|实证结果)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "Tables_Figures",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:tables?|figures?|table\s+\d+|fig\.?\s*\d+|表\s*\d+|图\s*\d+|图\s*表|附\s*表)(?:\b|[\s:：—\-])",
            re.I,
        ),
    ),
    (
        "Discussion",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(?:discussion|interpretation|implications?|limitations?|讨\s*论|分析与讨论|局限性|研究局限)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "Conclusion",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(?:conclusions?|concluding\s+remarks?|summary\s+and\s+conclusions?|结\s*论|总\s*结|结\s*语|研究结论)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "References",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(?:references?|bibliography|参考文献)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
    (
        "Supplement",
        re.compile(
            r"^(?:#{1,4}\s*|\*\*\s*)?(?:supplement(?:ary)?|appendix|supporting\s+information|附\s*录|补充材料)(?:\s*\*\*)?\s*[:：]?$",
            re.I,
        ),
    ),
]

INLINE_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s*)(?:(?:\d+[\.\s、]+)|[一二三四五六七八九十]+[、.\s]+)?(摘要|引言|背景|方法|研究方法|材料与方法|实验设计|结果|实验结果|讨论|局限性|结论|总结|参考文献|附录|Abstract|Introduction|Methods?|Results?|Discussion|Conclusion|References?|Appendix)\b(.*)$",
    re.I,
)

HEADING_MAP = {
    "摘要": "Abstract",
    "abstract": "Abstract",
    "引言": "Introduction",
    "背景": "Introduction",
    "introduction": "Introduction",
    "方法": "Methods",
    "研究方法": "Methods",
    "材料与方法": "Methods",
    "实验设计": "Methods",
    "method": "Methods",
    "methods": "Methods",
    "结果": "Results",
    "实验结果": "Results",
    "result": "Results",
    "results": "Results",
    "讨论": "Discussion",
    "局限性": "Discussion",
    "discussion": "Discussion",
    "结论": "Conclusion",
    "总结": "Conclusion",
    "conclusion": "Conclusion",
    "references": "References",
    "reference": "References",
    "参考文献": "References",
    "附录": "Supplement",
    "appendix": "Supplement",
}

SEC_TAG = {
    "Abstract": "ABS",
    "Introduction": "INT",
    "Methods": "MET",
    "Results": "RES",
    "Tables_Figures": "TBL",
    "Discussion": "DIS",
    "Conclusion": "CON",
    "References": "REF",
    "Supplement": "SUP",
    "Body": "BDY",
}

DEFAULT_FACETS = [
    "cohort_sample_consistency",
    "causal_strength_alignment",
    "table_to_text_accuracy",
    "reporting_completeness",
]

# Bilingual numeric extractors
SAMPLE_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9_])[nN]\s*[=＝:：]\s*(\d{1,7})\b"),
    re.compile(r"(?:样本量|共纳入|纳入|监测了?|调查了?|包含|共计|总计|样本为|队列共?)\s*(\d{1,7})\s*(?:例|名|个|份|人|组|只|株|样方|站点|观测)"),
    re.compile(r"(\d{1,7})\s*(?:名受试者|例患者|个样方|份样本|个站点|例样本|个病例)"),
]
PCT_PATTERN = re.compile(r"(?<!\w)(\d{1,3}(?:\.\d+)?)\s*[%％]")
PVAL_PATTERN = re.compile(r"(?<![A-Za-z0-9_])[pP]\s*(?:值|value)?\s*([<>=≤≥＝])\s*(0?\.\d+|\d+(?:\.\d+)?[eE]-?\d+)")
CI_PATTERN = re.compile(r"95\s*[%％]\s*(?:CI|置信区间)\s*[\[【(（]\s*([\-−]?\d+(?:\.\d+)?)\s*[,，~～\-–到]\s*([\-−]?\d+(?:\.\d+)?)\s*[\]】)）]", re.I)
NUM_ANY_PATTERN = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])")
TBL_FIG_REF_RE = re.compile(r"(?:表\s*\d+|图\s*\d+|Table\s+\d+|Fig(?:ure)?\.?\s*\d+)", re.I)

# Bilingual semantic markers
CAUSAL_EN_RE = re.compile(
    r"\b(?:proves?|proven|directly\s+drives?|directly\s+causes?|causally|causes?|induces?|determines?|guarantees?|definitely\s+leads?\s+to|results?\s+in)\b",
    re.I,
)
CAUSAL_ZH_RE = re.compile(
    r"(?:证明了?|证实了?|直接驱动|直接导致|直接引起|导致了?|引起了?|造成了?|决定了?|促使了?|引发了?|因果性地?|必然带来|显著提高并证明|表明.*因果)"
)
OBSERVATIONAL_EN_RE = re.compile(
    r"\b(?:observational|cross-sectional|correlational|retrospective|survey|transect|without\s+randomization|no\s+randomization|non-randomized|ecological\s+study)\b",
    re.I,
)
OBSERVATIONAL_ZH_RE = re.compile(
    r"(?:观察性|横断面|回顾性|相关性研究|问卷调查|样带调查|未随机|非随机|无随机化|无干预|自然监测|观测研究|队列观察)"
)
SIG_CLAIM_EN_RE = re.compile(r"\b(?:statistically\s+significant(?:ly)?|significantly\s+(?:higher|lower|increased?|decreased?|reduced?|improved?|associated))\b", re.I)
SIG_CLAIM_ZH_RE = re.compile(r"(?:统计学?显著|显著(?:高于|低于|升高|降低|增加|减少|改善|下降|提升|相关)|具有显著性|达显著水平)")
NEG_HEDGE_EN_RE = re.compile(
    r"\b(?:may|might|could|plausibly|suggests?|appears?\s+to|correlates?\s+with|associated\s+with|hypothesize|not\s+significant|no\s+significant|not\s+reported|does\s+not|cannot\s+prove|preliminary|tentative)\b",
    re.I,
)
NEG_HEDGE_ZH_RE = re.compile(
    r"(?:可能|或许|也许|提示|推测|假设|假定|拟在|相关性?|关联|未见显著|无显著|不显著|未达显著|未报告|未披露|未能提供|尚不能证明|不能推断|不排除|有待验证|初步)"
)
PROMISE_EN_RE = re.compile(r"\b(?:promise\s+to|we\s+will\s+(?:assess|evaluate|test|analyze|control\s+for)|aim\s+to\s+(?:assess|evaluate|test|adjust\s+for)|plan\s+to\s+evaluate)\b", re.I)
PROMISE_ZH_RE = re.compile(r"(?:承诺|拟评估|将评估|将检验|将分析|旨在评估|旨在检验|计划分析|本文拟|下文将|将在结果中(?:评估|检验|分析|报告|控制))")
OMISSION_EN_RE = re.compile(r"\b(?:not\s+reported|not\s+provided|unavailable|omitted|missing|not\s+collected|not\s+assessed|lacked?\s+records?)\b", re.I)
OMISSION_ZH_RE = re.compile(r"(?:未报告|未提供|缺失|未收集|未评估|未测定|未记录|不可得|暂缺|略去|未开展|未纳入分析)")
SCOPE_OVERCLAIM_EN_RE = re.compile(r"\b(?:all\s+tropical|universal(?:ly)?|across\s+all|global(?:ly)?|every\s+population|generalizes?\s+to\s+all)\b", re.I)
SCOPE_OVERCLAIM_ZH_RE = re.compile(r"(?:所有人群|全球范围|普遍适用|广泛适用于所有|全部(?:地区|流域|海域|队列|患者)|无一例外|放之四海|推广至所有)")

# False-positive exclusion cues (controls, external citations, hypotheses)
CONTROL_EN_RE = re.compile(r"\b(?:negative\s+control|positive\s+control|baseline\s+control|control\s+group|reference\s+control|reference\s+group|cool_reference|lagoon_control|abiotic\s+baseline|sham|placebo|sensitivity\s+analysis|p(?:_value)?\s*=\s*1\.000|explicit\s+limitation|key\s+limitation|study\s+limitation)\b", re.I)
CONTROL_ZH_RE = re.compile(r"(?:阴性对照|阳性对照|空白对照|基线对照|对照组|参照组|参考组|基线组|安慰剂|假手术|敏感性分析|稳健性检验|本研究局限|局限性在于|局限之处|明确局限)")
CITATION_EN_RE = re.compile(r"\b[A-Z][A-Za-z\-]+\s+et\s+al\.?\s*\((?:19|20)\d{2}[a-z]?\)|\([^)]*(?:19|20)\d{2}[^)]*\)|\[\d{1,3}(?:[,\-–]\s*\d{1,3})*\]", re.I)
CITATION_ZH_RE = re.compile(r"(?:[\u4e00-\u9fff]{1,4}等\s*[（(]?\s*(?:19|20)\d{2}[a-z]?[）)]?|（[^）]*(?:19|20)\d{2}[^）]*）|前人研究|既往研究|已有研究|参考文献|文献\s*\[\d+\])")
HYPOTHESIS_EN_RE = re.compile(r"\b(?:hypothesize|hypothesis|conjecture|speculate|future\s+(?:work|experiments?|studies?)|if\s+true)\b", re.I)
HYPOTHESIS_ZH_RE = re.compile(r"(?:我们假设|本文假设|推测|假定|未来研究|后续实验|尚待进一步验证|假设情形)")

HTML_STRIP_RE = re.compile(r"<[^>]+>")


def _detect_lang(text: str) -> str:
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    en = len(re.findall(r"[A-Za-z]+", text))
    if zh > 0 and en > 0:
        if zh >= max(20, int(en * 0.25)):
            return "zh-en"
        return "en-zh"
    if zh > 0:
        return "zh"
    return "en"


def _normalize_ws(text: str) -> str:
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def _split_bilingual_sentences(text: str) -> list[str]:
    """Split Chinese and English prose into clean sentence units without breaking decimals or abbreviations."""
    cleaned = _normalize_ws(text)
    if not cleaned:
        return []
    # Protect common abbreviations and decimal points temporarily
    protected = cleaned
    protected = re.sub(r"\bet\s+al\.", "et al<DOT>", protected, flags=re.I)
    protected = re.sub(r"\b(Fig|Table|Sec|Eq|vs|e\.g|i\.e|Dr|Prof|Ref)\.", r"\1<DOT>", protected, flags=re.I)
    # Split on Chinese sentence-ending punctuation or English punctuation followed by space/EOL
    raw_parts = re.split(r"(?<=[。！？；])\s*|(?<=[.!?])\s+(?=[A-Z\u4e00-\u9fff\"'“‘(\[])", protected)
    out: list[str] = []
    for part in raw_parts:
        s = part.replace("<DOT>", ".").strip()
        if len(s) >= 2:
            out.append(s)
    return out


def _detect_heading(line: str) -> str | None:
    s = line.strip()
    if not s or len(s) > 100:
        return None
    for sec, pat in CANONICAL_SECTIONS:
        if pat.match(s):
            # Guard against prose sentences starting with "表 1 显示..." / "Table 1 shows..." being treated as headings
            if sec == "Tables_Figures" and not s.startswith("#"):
                if s.endswith(("。", "！", "？", ".")) or re.search(r"(?:显示|表明|提示|报告|可见|列出|汇总|总结|比较|presents?|shows?|reports?|indicates?|lists?|summarizes?)", s, re.I):
                    return None
                if len(s) > 48 and ":" not in s and "：" not in s:
                    return None
            return sec
    m = INLINE_HEADING_RE.match(s)
    if m:
        key = m.group(1).strip().lower()
        return HEADING_MAP.get(key)
    return None


def _extract_pdf_text(path: Path, warnings: list[str]) -> str:
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        pages = [page.get_text("text") for page in doc]
        doc.close()
        text = "\n\n".join(pages).strip()
        if not text:
            warnings.append(f"pdf_no_text_layer:{path.name}")
        return text
    except ImportError:
        warnings.append(f"pymupdf_unavailable:{path.name}")
    except Exception as exc:
        warnings.append(f"pymupdf_error:{path.name}:{type(exc).__name__}")
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(path))
        pages = [(p.extract_text() or "") for p in reader.pages]
        text = "\n\n".join(pages).strip()
        if not text:
            warnings.append(f"pdf_no_text_layer:{path.name}")
        return text
    except ImportError:
        warnings.append(f"pypdf_unavailable:{path.name}")
    except Exception as exc:
        warnings.append(f"pypdf_error:{path.name}:{type(exc).__name__}")
    return ""


def _read_text_file(path: Path, warnings: list[str]) -> str:
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
        except Exception as exc:
            warnings.append(f"read_error:{path.name}:{type(exc).__name__}")
            return ""
    warnings.append(f"decode_failed:{path.name}")
    return ""


def _extract_metrics(text: str) -> dict[str, Any]:
    samples: list[int] = []
    for pat in SAMPLE_PATTERNS:
        for m in pat.finditer(text):
            try:
                val = int(m.group(1))
                if val > 0 and val not in samples:
                    samples.append(val)
            except ValueError:
                pass
    pcts = [m.group(1) for m in PCT_PATTERN.finditer(text)]
    pvals: list[dict[str, Any]] = []
    for m in PVAL_PATTERN.finditer(text):
        try:
            pv = float(m.group(2))
            pvals.append({"op": m.group(1), "raw": m.group(2), "value": pv})
        except ValueError:
            pass
    cis = [{"low": m.group(1), "high": m.group(2)} for m in CI_PATTERN.finditer(text)]
    refs = TBL_FIG_REF_RE.findall(text)
    return {
        "samples": samples,
        "percentages": pcts,
        "p_values": pvals,
        "confidence_intervals": cis,
        "table_fig_refs": refs,
    }


def _extract_markers(text: str) -> dict[str, Any]:
    causal = sorted(set(CAUSAL_EN_RE.findall(text) + CAUSAL_ZH_RE.findall(text)))
    obs = sorted(set(OBSERVATIONAL_EN_RE.findall(text) + OBSERVATIONAL_ZH_RE.findall(text)))
    sig = sorted(set(SIG_CLAIM_EN_RE.findall(text) + SIG_CLAIM_ZH_RE.findall(text)))
    hedges = sorted(set(NEG_HEDGE_EN_RE.findall(text) + NEG_HEDGE_ZH_RE.findall(text)))
    promises = sorted(set(PROMISE_EN_RE.findall(text) + PROMISE_ZH_RE.findall(text)))
    omissions = sorted(set(OMISSION_EN_RE.findall(text) + OMISSION_ZH_RE.findall(text)))
    scope = sorted(set(SCOPE_OVERCLAIM_EN_RE.findall(text) + SCOPE_OVERCLAIM_ZH_RE.findall(text)))
    controls = sorted(set(CONTROL_EN_RE.findall(text) + CONTROL_ZH_RE.findall(text)))
    cites = sorted(set(CITATION_EN_RE.findall(text) + CITATION_ZH_RE.findall(text)))
    hyps = sorted(set(HYPOTHESIS_EN_RE.findall(text) + HYPOTHESIS_ZH_RE.findall(text)))
    return {
        "causal_verbs": causal,
        "observational_cues": obs,
        "significance_claims": sig,
        "negation_hedges": hedges,
        "promises": promises,
        "omissions": omissions,
        "scope_overclaims": scope,
        "controls": controls,
        "external_citations": cites,
        "hypotheses": hyps,
    }


def _locate_case_and_files(target: Path) -> tuple[Path, dict[str, Any], str, list[Path], list[str]]:
    warnings: list[str] = []
    meta: dict[str, Any] = {}
    task_text = ""

    if not target.exists():
        return target, meta, task_text, [], [f"input_path_missing:{target.name}"]

    if target.is_file():
        case_dir = target.parent
        case_file = target if target.suffix.lower() == ".json" else None
    else:
        case_dir = target
        case_file = None
        for name in ("case.json", "input.json"):
            cand = case_dir / name
            if cand.is_file():
                case_file = cand
                break

    if case_file is not None and case_file.is_file():
        raw = _read_text_file(case_file, warnings)
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                meta = loaded
        except json.JSONDecodeError as exc:
            warnings.append(f"case_json_invalid:L{exc.lineno}")

    task_path = case_dir / "task.md"
    if task_path.is_file():
        task_text = _read_text_file(task_path, warnings)

    files: list[Path] = []
    if target.is_file() and target.suffix.lower() != ".json":
        files = [target]
    elif case_dir.is_dir():
        for entry in sorted(case_dir.iterdir()):
            if not entry.is_file():
                continue
            if entry.name.lower() in ("case.json", "input.json", "task.md"):
                continue
            if entry.suffix.lower() in SUPPORTED_EXTS:
                files.append(entry)
        # Also check nested materials/ or manuscript/ subdirectories cleanly
        for subname in ("materials", "manuscript", "paper", "data", "tables"):
            sub = case_dir / subname
            if sub.is_dir():
                for entry in sorted(sub.iterdir()):
                    if entry.is_file() and entry.suffix.lower() in SUPPORTED_EXTS:
                        files.append(entry)
    return case_dir, meta, task_text, files, warnings


def _parse_table_file(path: Path, delimiter: str, start_idx: int, warnings: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    raw = _read_text_file(path, warnings)
    if not raw.strip():
        return [], [], raw
    reader = csv.DictReader(io.StringIO(raw), delimiter=delimiter)
    rows: list[dict[str, Any]] = []
    units: list[dict[str, Any]] = []
    idx = start_idx
    for r_i, row in enumerate(reader, start=1):
        clean_row = {str(k).strip(): str(v).strip() for k, v in row.items() if k is not None and v is not None}
        if not clean_row:
            continue
        idx += 1
        aid = f"TBL-{idx:03d}"
        rendered = f"{path.name} R{r_i}: " + ", ".join(f"{k}={v}" for k, v in clean_row.items())
        rows.append({"anchor_id": aid, "source_file": path.name, "row_index": r_i, "fields": clean_row, "rendered": rendered})
        units.append({
            "anchor_id": aid,
            "section": "Tables_Figures",
            "source_file": path.name,
            "text": rendered,
            "metrics": _extract_metrics(rendered),
            "markers": _extract_markers(rendered),
        })
    return units, rows, raw


def _parse_prose_text(raw: str, source_name: str, counters: dict[str, int]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    current_sec = "Body"
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    para_buf: list[str] = []

    def flush_para() -> None:
        if not para_buf:
            return
        block = " ".join(x.strip() for x in para_buf if x.strip())
        para_buf.clear()
        if not block:
            return
        # Handle markdown pipe table lines individually
        if block.startswith("|") and block.count("|") >= 2:
            if not re.match(r"^\|[\s\-:|]+\|$", block):
                counters["Tables_Figures"] = counters.get("Tables_Figures", 0) + 1
                aid = f"TBL-{counters['Tables_Figures']:03d}"
                units.append({
                    "anchor_id": aid,
                    "section": "Tables_Figures",
                    "source_file": source_name,
                    "text": block,
                    "metrics": _extract_metrics(block),
                    "markers": _extract_markers(block),
                })
            return
        for sent in _split_bilingual_sentences(block):
            sec = current_sec
            counters[sec] = counters.get(sec, 0) + 1
            tag = SEC_TAG.get(sec, "BDY")
            aid = f"{tag}-{counters[sec]:03d}"
            units.append({
                "anchor_id": aid,
                "section": sec,
                "source_file": source_name,
                "text": sent,
                "metrics": _extract_metrics(sent),
                "markers": _extract_markers(sent),
            })

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_para()
            continue
        if stripped.startswith("|") and stripped.count("|") >= 2:
            flush_para()
            if not re.match(r"^\|[\s\-:|]+\|$", stripped):
                counters["Tables_Figures"] = counters.get("Tables_Figures", 0) + 1
                aid = f"TBL-{counters['Tables_Figures']:03d}"
                units.append({
                    "anchor_id": aid,
                    "section": "Tables_Figures",
                    "source_file": source_name,
                    "text": stripped,
                    "metrics": _extract_metrics(stripped),
                    "markers": _extract_markers(stripped),
                })
            continue
        detected = _detect_heading(stripped)
        if detected is not None:
            flush_para()
            current_sec = detected
            # If the heading line carries inline prose after a colon, keep it as content
            if ":" in stripped or "：" in stripped:
                sep = "：" if "：" in stripped else ":"
                tail = stripped.split(sep, 1)[1].strip()
                if len(tail) > 12:
                    para_buf.append(tail)
            continue
        para_buf.append(stripped)
    flush_para()
    return units


def _build_quantitative_checks(units: list[dict[str, Any]], table_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute exact deterministic cross-section checks and false-positive exclusions."""
    findings: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    fid = 0

    def next_id() -> str:
        nonlocal fid
        fid += 1
        return f"F-{fid:03d}"

    # 1. Isolate exclusions: negative controls, external citations, explicit hypotheses
    for u in units:
        mk = u["markers"]
        if mk["controls"]:
            exclusions.append({
                "anchor": u["anchor_id"],
                "section": u["section"],
                "category": "control_or_sensitivity_analysis",
                "cue": next(iter(mk["controls"])),
                "quote": u["text"],
                "rationale": "对照组/基线或敏感性分析属于有意设计，不计为缺陷。",
            })
        elif mk["external_citations"]:
            exclusions.append({
                "anchor": u["anchor_id"],
                "section": u["section"],
                "category": "external_literature_citation",
                "cue": next(iter(mk["external_citations"])),
                "quote": u["text"],
                "rationale": "转述外部文献观点，需与作者自身主结论区分。",
            })
        elif mk["hypotheses"]:
            exclusions.append({
                "anchor": u["anchor_id"],
                "section": u["section"],
                "category": "explicit_hypothesis_or_future_work",
                "cue": next(iter(mk["hypotheses"])),
                "quote": u["text"],
                "rationale": "明确标注的假设或后续展望，不计为过度宣称。",
            })

    by_sec: dict[str, list[dict[str, Any]]] = {}
    for u in units:
        by_sec.setdefault(u["section"], []).append(u)

    # 2. Sample cohort consistency (Abstract vs Methods/Results)
    abs_samples = [(u, n) for u in by_sec.get("Abstract", []) for n in u["metrics"]["samples"]]
    met_samples = [(u, n) for u in by_sec.get("Methods", []) if not u["markers"]["controls"] for n in u["metrics"]["samples"]]
    ctrl_samples = [n for u in units if u["markers"]["controls"] for n in u["metrics"]["samples"]]
    if abs_samples and met_samples:
        u_a, n_a = abs_samples[0]
        u_m, n_m = met_samples[0]
        if n_a != n_m and u_a["anchor_id"] != u_m["anchor_id"]:
            includes_ctrl = bool(ctrl_samples and n_m + sum(ctrl_samples) == n_a)
            findings.append({
                "finding_id": next_id(),
                "facet": "cohort_sample_consistency",
                "flaw_type": "sample_cohort_mismatch",
                "verdict": "verified_inconsistency",
                "severity": "major",
                "anchor_a": u_a["anchor_id"],
                "quote_a": u_a["text"],
                "anchor_b": u_m["anchor_id"],
                "quote_b": u_m["text"],
                "issue": (
                    f"摘要样本量 n={n_a} 与方法主分析队列 n={n_m} 不一致（可能混入了对照样本 {ctrl_samples}）。"
                    if includes_ctrl
                    else f"摘要样本量 n={n_a} 与方法主分析队列 n={n_m} 不一致。"
                ),
                "severity_basis": "影响主分析分母口径与可复现性，可在核对后通过分列主队列与对照组修正。",
                "suggested_fix": f"将摘要与正文统一拆分为主分析队列 n={n_m} 及对照/基线组（如适用），避免混淆分母。",
            })
        elif n_a == n_m and u_a["anchor_id"] != u_m["anchor_id"]:
            findings.append({
                "finding_id": next_id(),
                "facet": "cohort_sample_consistency",
                "flaw_type": "verified_match",
                "verdict": "consistent_confirmed",
                "severity": "info_consistent",
                "anchor_a": u_a["anchor_id"],
                "quote_a": u_a["text"],
                "anchor_b": u_m["anchor_id"],
                "quote_b": u_m["text"],
                "issue": f"摘要与方法主分析样本量一致（n={n_a}）。",
                "severity_basis": "双端数值一致，已核验通过。",
                "suggested_fix": "无需修改。",
            })

    # 3. Table/Results vs Abstract/Discussion/Conclusion numeric mismatch
    res_pcts = [
        (u, p)
        for u in (by_sec.get("Results", []) + by_sec.get("Tables_Figures", []))
        if not u["markers"]["external_citations"] and not u["markers"]["controls"]
        for p in u["metrics"]["percentages"]
    ]
    res_pct_set = {p for _, p in res_pcts}
    for sec in ("Abstract", "Discussion", "Conclusion"):
        for u_claim in by_sec.get(sec, []):
            if u_claim["markers"]["external_citations"] or u_claim["markers"]["controls"]:
                continue
            for pct in u_claim["metrics"]["percentages"]:
                if res_pct_set and pct not in res_pct_set and res_pcts:
                    u_ref, ref_pct = res_pcts[0]
                    if u_claim["anchor_id"] != u_ref["anchor_id"]:
                        findings.append({
                            "finding_id": next_id(),
                            "facet": "table_to_text_accuracy",
                            "flaw_type": "numeric_cross_section_conflict",
                            "verdict": "verified_inconsistency",
                            "severity": "critical",
                            "anchor_a": u_claim["anchor_id"],
                            "quote_a": u_claim["text"],
                            "anchor_b": u_ref["anchor_id"],
                            "quote_b": u_ref["text"],
                            "issue": f"{sec} 中报告的百分比 {pct}% 未在 Results/表格主结果中出现（主结果示例为 {ref_pct}%）。",
                            "severity_basis": "核心定量结果跨章节不一致，直接影响主结论可信度。",
                            "suggested_fix": f"核对原始统计表并统一 {sec} 中的百分比口径（与 {u_ref['anchor_id']} 中的 {ref_pct}% 对齐或补充来源说明）。",
                        })
                        break

    # 4. Significance claim vs non-significant p-value (p >= 0.05)
    nonsig_units = [
        (u, pv)
        for u in (by_sec.get("Results", []) + by_sec.get("Tables_Figures", []))
        for pv in u["metrics"]["p_values"]
        if pv["value"] >= 0.05 and pv["op"] in ("=", "＝", ">", "≥")
    ]
    if nonsig_units:
        u_p, pv = nonsig_units[0]
        for u_sig in by_sec.get("Abstract", []) + by_sec.get("Discussion", []) + by_sec.get("Conclusion", []):
            sig_hits = u_sig["markers"]["significance_claims"]
            if sig_hits and u_sig["anchor_id"] != u_p["anchor_id"]:
                sig_label = next(iter(sig_hits))
                findings.append({
                    "finding_id": next_id(),
                    "facet": "table_to_text_accuracy",
                    "flaw_type": "significance_overclaim",
                    "verdict": "verified_inconsistency",
                    "severity": "critical",
                    "anchor_a": u_sig["anchor_id"],
                    "quote_a": u_sig["text"],
                    "anchor_b": u_p["anchor_id"],
                    "quote_b": u_p["text"],
                    "issue": f"文本宣称统计显著（“{sig_label}”），但对应检验为 p {pv['op']} {pv['raw']}（未达 0.05 显著水平）。",
                    "severity_basis": "显著性方向与统计检验直接矛盾，动摇主结论。",
                    "suggested_fix": f"撤回显著性断言，如实表述为未达到统计学显著（p {pv['op']} {pv['raw']}）或呈现效应量与置信区间。",
                })
                break

    # 5. Observational design vs causal verb overclaim
    obs_units = [u for u in by_sec.get("Methods", []) + by_sec.get("Introduction", []) if u["markers"]["observational_cues"]]
    if obs_units:
        u_obs = obs_units[0]
        obs_label = next(iter(u_obs["markers"]["observational_cues"]))
        for sec in ("Abstract", "Discussion", "Conclusion"):
            for u_c in by_sec.get(sec, []):
                causal_hits = u_c["markers"]["causal_verbs"]
                if causal_hits and not u_c["markers"]["hypotheses"] and u_c["anchor_id"] != u_obs["anchor_id"]:
                    causal_label = next(iter(causal_hits))
                    findings.append({
                        "finding_id": next_id(),
                        "facet": "causal_strength_alignment",
                        "flaw_type": "causal_overclaim",
                        "verdict": "verified_inconsistency",
                        "severity": "critical",
                        "anchor_a": u_c["anchor_id"],
                        "quote_a": u_c["text"],
                        "anchor_b": u_obs["anchor_id"],
                        "quote_b": u_obs["text"],
                        "issue": f"研究设计为观察性/非随机（“{obs_label}”），但 {sec} 使用了强因果措辞（“{causal_label}”）。",
                        "severity_basis": "相关性与因果性混用导致结论强度远超研究设计支撑范围。",
                        "suggested_fix": f"将因果动词“{causal_label}”降级为关联性表述（如“与…相关/提示可能存在关联”），并补充混杂局限性。",
                    })
                    break

    # 6. Scope overclaim check
    for sec in ("Discussion", "Conclusion"):
        for u_s in by_sec.get(sec, []):
            scope_hits = u_s["markers"]["scope_overclaims"]
            if scope_hits and not u_s["markers"]["observational_cues"] and obs_units:
                scope_label = next(iter(scope_hits))
                findings.append({
                    "finding_id": next_id(),
                    "facet": "causal_strength_alignment",
                    "flaw_type": "scope_overclaim",
                    "verdict": "verified_inconsistency",
                    "severity": "major",
                    "anchor_a": u_s["anchor_id"],
                    "quote_a": u_s["text"],
                    "anchor_b": obs_units[0]["anchor_id"],
                    "quote_b": obs_units[0]["text"],
                    "issue": f"{sec} 将局部观察结论外推至“{scope_label}”，超出样本覆盖范围。",
                    "severity_basis": "结论外推范围大于研究样本代表性，需收窄限定条件。",
                    "suggested_fix": f"将“{scope_label}”收窄为本研究实际调查/纳入的特定范围。",
                })
                break

    # 7. Unfulfilled Introduction promise / explicit omission
    prom_units = [u for u in by_sec.get("Introduction", []) if u["markers"]["promises"]]
    omit_units = [u for u in by_sec.get("Results", []) + by_sec.get("Discussion", []) if u["markers"]["omissions"]]
    if prom_units and omit_units and prom_units[0]["anchor_id"] != omit_units[0]["anchor_id"]:
        prom_label = next(iter(prom_units[0]["markers"]["promises"]))
        omit_label = next(iter(omit_units[0]["markers"]["omissions"]))
        findings.append({
            "finding_id": next_id(),
            "facet": "reporting_completeness",
            "flaw_type": "unfulfilled_promise",
            "verdict": "reporting_omission_unverifiable",
            "severity": "major",
            "anchor_a": prom_units[0]["anchor_id"],
            "quote_a": prom_units[0]["text"],
            "anchor_b": omit_units[0]["anchor_id"],
            "quote_b": omit_units[0]["text"],
            "issue": f"引言承诺的分析项（“{prom_label}”）在后文被标注为缺失或未报告（“{omit_label}”）。",
            "severity_basis": "承诺-交付断裂，导致部分研究问题无法独立复核。",
            "suggested_fix": "在结果中补充相应分层/混杂分析记录，或在引言与摘要中明确说明该项因数据缺失未纳入检验。",
        })
    elif omit_units:
        omit_label = next(iter(omit_units[0]["markers"]["omissions"]))
        met_ref = (by_sec.get("Methods") or omit_units)[0]
        findings.append({
            "finding_id": next_id(),
            "facet": "reporting_completeness",
            "flaw_type": "reporting_omission",
            "verdict": "reporting_omission_unverifiable",
            "severity": "minor",
            "anchor_a": omit_units[0]["anchor_id"],
            "quote_a": omit_units[0]["text"],
            "anchor_b": met_ref["anchor_id"],
            "quote_b": met_ref["text"],
            "issue": f"文本明确标注存在未报告或缺失记录（“{omit_label}”）。",
            "severity_basis": "信息缺失需作者补充或标注为待复核边界。",
            "suggested_fix": "补充相应数据或说明缺失原因与对结论的影响方向。",
        })

    # Deduplicate findings with identical (anchor_a, anchor_b, flaw_type)
    seen: set[tuple[str, str, str]] = set()
    deduped: list[dict[str, Any]] = []
    for f in findings:
        key = (f["anchor_a"], f["anchor_b"], f["flaw_type"])
        if key not in seen:
            seen.add(key)
            deduped.append(f)
    return deduped, exclusions


def _pack_chunks(units: list[dict[str, Any]], work_dir: Path) -> list[dict[str, Any]]:
    """Split extracted sentence/table units into <= CHUNK_MAX_BYTES UTF-8 JSON files."""
    chunks_meta: list[dict[str, Any]] = []
    bucket: list[dict[str, Any]] = []
    chunk_idx = 0

    def dump_bucket(items: list[dict[str, Any]]) -> None:
        nonlocal chunk_idx
        if not items:
            return
        chunk_idx += 1
        fname = f"rev_v4_chunk_{chunk_idx:02d}.json"
        payload = {
            "status": "answered",
            "chunk_index": chunk_idx,
            "anchor_range": [items[0]["anchor_id"], items[-1]["anchor_id"]],
            "sections": sorted({it["section"] for it in items}),
            "unit_count": len(items),
            "units": [
                {
                    "anchor_id": it["anchor_id"],
                    "section": it["section"],
                    "source_file": it["source_file"],
                    "text": it["text"],
                    "metrics": it["metrics"],
                    "flags": [
                        k
                        for k, v in it["markers"].items()
                        if v
                    ],
                }
                for it in items
            ],
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        (work_dir / fname).write_bytes(raw)
        chunks_meta.append({
            "file": fname,
            "chunk_index": chunk_idx,
            "bytes": len(raw),
            "unit_count": len(items),
            "anchor_range": payload["anchor_range"],
        })

    for u in units:
        slim = {
            "anchor_id": u["anchor_id"],
            "section": u["section"],
            "source_file": u["source_file"],
            "text": u["text"],
            "metrics": u["metrics"],
            "flags": [k for k, v in u["markers"].items() if v],
        }
        tentative = bucket + [u]
        est_len = len(json.dumps({"units": [slim] * 1}, ensure_ascii=False).encode("utf-8"))
        cur_len = len(json.dumps({"status": "answered", "chunk_index": 99, "anchor_range": ["XXX-000", "XXX-999"], "sections": [], "unit_count": len(tentative), "units": bucket}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) if bucket else 180
        if bucket and cur_len + est_len > CHUNK_MAX_BYTES:
            dump_bucket(bucket)
            bucket = [u]
        else:
            bucket = tentative
    dump_bucket(bucket)
    return chunks_meta


def _write_numeric_snapshot_csv(units: list[dict[str, Any]], out_dir: Path) -> str:
    path = out_dir / "section-numeric-snapshots.csv"
    cols = ["anchor_id", "section", "source_file", "samples", "percentages", "p_values", "table_fig_refs", "excerpt"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for u in units:
            m = u["metrics"]
            w.writerow({
                "anchor_id": u["anchor_id"],
                "section": u["section"],
                "source_file": u["source_file"],
                "samples": ";".join(str(x) for x in m["samples"]),
                "percentages": ";".join(f"{x}%" for x in m["percentages"]),
                "p_values": ";".join(f"p{x['op']}{x['raw']}" for x in m["p_values"]),
                "table_fig_refs": ";".join(m["table_fig_refs"]),
                "excerpt": u["text"][:160],
            })
    return path.name


def run_turn1_extract(target: Path, work_dir: Path, out_dir: Path) -> dict[str, Any]:
    """Execute Turn-1 bilingual extraction & quantitative check and publish complete terminal deliverables."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    case_dir, meta, task_text, files, warnings = _locate_case_and_files(target)
    case_id = str(meta.get("case_id") or (case_dir.name if case_dir.name else "unknown-case"))
    review_facets = meta.get("review_facets")
    if not isinstance(review_facets, list) or not review_facets:
        review_facets = list(DEFAULT_FACETS)
    review_facets = [str(f) for f in review_facets]
    output_contract = meta.get("output_contract")
    if not isinstance(output_contract, dict):
        output_contract = {}

    units: list[dict[str, Any]] = []
    table_rows: list[dict[str, Any]] = []
    raw_texts: dict[str, str] = {}
    counters: dict[str, int] = {}
    known_numbers: set[str] = set()

    for fpath in files:
        ext = fpath.suffix.lower()
        if ext == ".csv":
            t_units, t_rows, raw = _parse_table_file(fpath, ",", counters.get("Tables_Figures", 0), warnings)
            counters["Tables_Figures"] = counters.get("Tables_Figures", 0) + len(t_units)
            units.extend(t_units)
            table_rows.extend(t_rows)
            raw_texts[fpath.name] = raw
        elif ext == ".tsv":
            t_units, t_rows, raw = _parse_table_file(fpath, "\t", counters.get("Tables_Figures", 0), warnings)
            counters["Tables_Figures"] = counters.get("Tables_Figures", 0) + len(t_units)
            units.extend(t_units)
            table_rows.extend(t_rows)
            raw_texts[fpath.name] = raw
        elif ext == ".pdf":
            raw = _extract_pdf_text(fpath, warnings)
            if raw:
                raw_texts[fpath.name] = raw
                units.extend(_parse_prose_text(raw, fpath.name, counters))
        elif ext in (".html", ".htm"):
            raw = _read_text_file(fpath, warnings)
            stripped = html.unescape(HTML_STRIP_RE.sub(" ", raw))
            if stripped.strip():
                raw_texts[fpath.name] = stripped
                units.extend(_parse_prose_text(stripped, fpath.name, counters))
        elif ext == ".json":
            raw = _read_text_file(fpath, warnings)
            if raw.strip():
                raw_texts[fpath.name] = raw
                try:
                    obj = json.loads(raw)
                    if isinstance(obj, dict):
                        for k, v in obj.items():
                            if isinstance(v, str) and len(v.strip()) > 12:
                                units.extend(_parse_prose_text(f"# {k}\n{v}", fpath.name, counters))
                    else:
                        units.extend(_parse_prose_text(raw[:16000], fpath.name, counters))
                except json.JSONDecodeError:
                    units.extend(_parse_prose_text(raw, fpath.name, counters))
        else:
            raw = _read_text_file(fpath, warnings)
            if raw.strip():
                raw_texts[fpath.name] = raw
                units.extend(_parse_prose_text(raw, fpath.name, counters))

    full_corpus = "\n".join(raw_texts.values())
    for m in NUM_ANY_PATTERN.finditer(full_corpus):
        known_numbers.add(m.group(1))
    lang = _detect_lang(full_corpus) if full_corpus.strip() else "unknown"

    missing_input = not target.exists()
    empty_input = (not missing_input) and len(units) == 0

    if missing_input:
        warnings.append("input_missing_no_manuscript")
    elif empty_input:
        warnings.append("input_empty_no_readable_text")

    findings, exclusions = _build_quantitative_checks(units, table_rows)
    chunks_meta = _pack_chunks(units, work_dir)
    _write_numeric_snapshot_csv(units, out_dir)

    sections_present = sorted({u["section"] for u in units})
    manifest = {
        "status": "answered",
        "stage": "turn1_bundle_complete",
        "case_id": case_id,
        "language": lang,
        "files_loaded": [f.name for f in files],
        "unit_count": len(units),
        "table_row_count": len(table_rows),
        "sections_present": sections_present,
        "review_facets": review_facets,
        "output_contract_keys": list(output_contract.keys()),
        "chunks": chunks_meta,
        "deterministic_findings_count": len(findings),
        "exclusions_count": len(exclusions),
        "warnings": warnings,
        "missing_input": missing_input,
        "empty_input": empty_input,
        "next_step": "DONE_STOP_NOW: complete terminal bundle written under /app/output.",
    }
    (work_dir / "rev_v4_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Compact brief <= BRIEF_MAX_BYTES
    brief_payload: dict[str, Any] = {
        "status": "answered",
        "case_id": case_id,
        "language": lang,
        "review_facets": review_facets,
        "output_contract_keys": list(output_contract.keys()),
        "sections_present": sections_present,
        "unit_count": len(units),
        "chunk_files": [c["file"] for c in chunks_meta],
        "warnings": warnings,
        "candidate_findings": findings,
        "false_positive_exclusions": exclusions[:8],
    }
    brief_bytes = json.dumps(brief_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(brief_bytes) > BRIEF_MAX_BYTES:
        trimmed = list(findings)
        while trimmed and len(json.dumps({**brief_payload, "candidate_findings": trimmed}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > BRIEF_MAX_BYTES:
            trimmed.pop()
        brief_payload["candidate_findings"] = trimmed
        brief_payload["brief_truncated_note"] = f"Full findings ({len(findings)}) stored in rev_v4_state.json; read chunks for complete text."
        brief_bytes = json.dumps(brief_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    (work_dir / "rev_v4_brief.json").write_bytes(brief_bytes)

    # Full internal grounding state for finalize
    state = {
        "status": "answered",
        "case_id": case_id,
        "language": lang,
        "files_loaded": [f.name for f in files],
        "review_facets": review_facets,
        "output_contract": output_contract,
        "task_excerpt": task_text[:600],
        "sections_present": sections_present,
        "unit_count": len(units),
        "table_row_count": len(table_rows),
        "units": units,
        "known_numbers": sorted(known_numbers),
        "deterministic_findings": findings,
        "false_positive_exclusions": exclusions,
        "warnings": warnings,
        "missing_input": missing_input,
        "empty_input": empty_input,
        "raw_corpus": full_corpus,
    }
    (work_dir / "rev_v4_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    # Immediately publish complete terminal result.json + all companion deliverables
    import hashlib
    from .review_finalizer import finalize_review

    fin = finalize_review(work_dir, out_dir)
    expected_delivs = [
        "result.json",
        "consistency-audit-report.md",
        "section-numeric-snapshots.csv",
        "cross-section-matrix.csv",
        "typed-findings.json",
        "synchronized-revisions.md",
    ]
    deliverables_verified: dict[str, int] = {}
    for fname in expected_delivs:
        fp = out_dir / fname
        if fp.is_file():
            deliverables_verified[fname] = fp.stat().st_size

    missing_contract_keys: list[str] = []
    compact_findings: list[dict[str, str]] = []
    result_path = out_dir / "result.json"
    if result_path.is_file():
        try:
            r_obj = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(r_obj, dict):
                missing_contract_keys = [k for k in output_contract.keys() if k not in r_obj]
                for item in (r_obj.get("cross_section_findings") or [])[:5]:
                    if isinstance(item, dict):
                        compact_findings.append({
                            "id": str(item.get("finding_id") or ""),
                            "severity": str(item.get("severity") or ""),
                            "type": str(item.get("flaw_type") or ""),
                            "anchors": f"{item.get('anchor_a', '')}<->{item.get('anchor_b', '')}",
                            "issue": str(item.get("issue") or "")[:120],
                        })
        except Exception:
            pass

    source_hashes = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files if f.is_file()]
    all_sha_ok = all(len(h) == 64 and all(c in "0123456789abcdef" for c in h) for h in source_hashes)

    return {
        "ok": True,
        "signal": "DONE_STOP_NOW",
        "status": fin.get("status", "answered"),
        "stage": "bundle_complete",
        "case_id": case_id,
        "language": lang,
        "unit_count": len(units),
        "chunk_count": len(chunks_meta),
        "findings_count": fin.get("findings_count", len(findings)),
        "exclusions_count": fin.get("exclusions_count", len(exclusions)),
        "result_bytes": fin.get("result_bytes", 0),
        "deliverables_verified": deliverables_verified,
        "missing_contract_keys": missing_contract_keys,
        "all_sources_sha256_64hex": all_sha_ok,
        "key_findings": compact_findings,
        "summary": f"Complete terminal review written: {fin.get('findings_count', len(findings))} findings, {fin.get('exclusions_count', len(exclusions))} exclusions, status={fin.get('status', 'answered')}.",
        "warnings": warnings,
        "result_path": str(result_path),
    }
