"""Input loader, canonical section segmenter, and numeric inventory builder."""

from __future__ import annotations

import csv
import html
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SECTION_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("Abstract", re.compile(r"^(?:#+\s*)?(?:abstract|summary|摘要)\b", re.I)),
    ("Introduction", re.compile(r"^(?:#+\s*)?(?:\d+[\.\s]+)?(?:introduction|background|overview|引言|背景)\b", re.I)),
    ("Methods", re.compile(r"^(?:#+\s*)?(?:\d+[\.\s]+)?(?:methods?|materials?\s+and\s+methods?|experimental|methodology|design|方法|实验设计)\b", re.I)),
    ("Results", re.compile(r"^(?:#+\s*)?(?:\d+[\.\s]+)?(?:results?|findings|outcomes|结果|实验结果)\b", re.I)),
    ("Tables_Figures", re.compile(r"^(?:#+\s*)?(?:tables?|figures?|table\s+\d+|fig\.?\s*\d+|图表)\b", re.I)),
    ("Discussion", re.compile(r"^(?:#+\s*)?(?:\d+[\.\s]+)?(?:discussion|interpretation|limitations?|讨论|局限)\b", re.I)),
    ("Conclusion", re.compile(r"^(?:#+\s*)?(?:\d+[\.\s]+)?(?:conclusions?|concluding\s+remarks?|结论|总结)\b", re.I)),
    ("Supplement", re.compile(r"^(?:#+\s*)?(?:supplement|appendix|supporting\s+information|附录|补充)\b", re.I)),
]

SECTION_CODES = {
    "Abstract": "ABS",
    "Introduction": "INT",
    "Methods": "MET",
    "Results": "RES",
    "Tables_Figures": "TBL",
    "Discussion": "DIS",
    "Conclusion": "CON",
    "Supplement": "SUP",
    "General": "GEN",
}

DEFAULT_FACETS = [
    "cohort_sample_consistency",
    "causal_strength_alignment",
    "table_to_text_accuracy",
    "reporting_completeness",
]

NUM_SAMPLE_RE = re.compile(r"\b[nN]\s*=\s*(\d{1,6})\b")
NUM_PCT_RE = re.compile(r"(?<!\w)(\d{1,3}(?:\.\d+)?)\s*%")
NUM_PVAL_RE = re.compile(r"\b[pP]\s*([<>=≤≥])\s*(0?\.\d+|\d+(?:\.\d+)?e-?\d+)\b")
NUM_VALUE_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z\u4e00-\u9fff])")
HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class AnchorUnit:
    anchor_id: str
    section: str
    source_file: str
    text: str


@dataclass
class TableEntry:
    source_file: str
    row_index: int
    anchor_id: str
    fields: dict[str, str]
    rendered: str


@dataclass
class CorpusRecord:
    case_id: str
    input_dir: Path
    case_meta: dict[str, Any]
    output_contract: dict[str, Any]
    review_facets: list[str]
    facets_explicit: bool
    files_loaded: list[str] = field(default_factory=list)
    units: list[AnchorUnit] = field(default_factory=list)
    tables: list[TableEntry] = field(default_factory=list)
    raw_texts: dict[str, str] = field(default_factory=dict)
    known_numbers: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    task_text: str = ""
    missing_input: bool = False
    empty_input: bool = False


def _clean_whitespace(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _detect_section(line: str, current: str) -> tuple[str, bool]:
    stripped = line.strip()
    if not stripped or len(stripped) > 96:
        return current, False
    for sec_name, pat in SECTION_RULES:
        if pat.match(stripped):
            return sec_name, True
    return current, False


def _extract_pdf_text(path: Path, warnings: list[str]) -> str:
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        pages = [page.get_text("text") for page in doc]
        doc.close()
        joined = "\n\n".join(pages).strip()
        if not joined:
            warnings.append(f"pdf_no_text_layer:{path.name}")
        return joined
    except ImportError:
        warnings.append(f"pymupdf_unavailable:{path.name}")
    except Exception as exc:
        warnings.append(f"pymupdf_error:{path.name}:{type(exc).__name__}")

    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(path))
        pages = [(p.extract_text() or "") for p in reader.pages]
        joined = "\n\n".join(pages).strip()
        if not joined:
            warnings.append(f"pypdf_no_text_layer:{path.name}")
        return joined
    except ImportError:
        warnings.append(f"pypdf_unavailable:{path.name}")
    except Exception as exc:
        warnings.append(f"pypdf_error:{path.name}:{type(exc).__name__}")
    return ""


def _read_case_file(path: Path, warnings: list[str]) -> dict[str, Any]:
    try:
        parsed = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(parsed, dict):
            return parsed
        warnings.append(f"case_json_not_object:{path.name}")
    except json.JSONDecodeError as exc:
        warnings.append(f"case_json_parse_error:{path.name}:L{exc.lineno}")
    except OSError as exc:
        warnings.append(f"case_json_read_error:{path.name}:{type(exc).__name__}")
    return {}


def _resolve_input_and_case(input_path: Path) -> tuple[Path, Path | None]:
    if input_path.is_file():
        return input_path.parent, input_path
    if not input_path.is_dir():
        return input_path, None
    for candidate in ("case.json", "input.json"):
        p = input_path / candidate
        if p.is_file():
            return input_path, p
    nested = sorted(input_path.glob("*.json"))
    for p in nested:
        if p.name.lower() in ("case.json", "input.json", "task.json"):
            return input_path, p
    return input_path, None


def _collect_numbers(text: str, bucket: set[str]) -> None:
    for m in NUM_VALUE_RE.finditer(text):
        raw = m.group(1)
        bucket.add(raw)
        try:
            bucket.add(f"{float(raw):g}")
        except ValueError:
            continue


def _ingest_text_document(
    source_name: str,
    text: str,
    units: list[AnchorUnit],
    sec_counters: dict[str, int],
) -> None:
    section = "General"
    for block in text.splitlines():
        line = block.strip()
        if not line:
            continue
        new_sec, is_header = _detect_section(line, section)
        section = new_sec
        if is_header:
            continue
        pieces = SENT_SPLIT_RE.split(line)
        for seg in pieces:
            cleaned = _clean_whitespace(seg)
            if len(cleaned) < 10:
                continue
            code = SECTION_CODES.get(section, "GEN")
            sec_counters[code] = sec_counters.get(code, 0) + 1
            aid = f"{code}-{sec_counters[code]:02d}"
            units.append(AnchorUnit(anchor_id=aid, section=section, source_file=source_name, text=cleaned))


def _ingest_table(
    source_name: str,
    raw_text: str,
    delimiter: str,
    tables: list[TableEntry],
    units: list[AnchorUnit],
    sec_counters: dict[str, int],
) -> None:
    reader = csv.DictReader(io.StringIO(raw_text), delimiter=delimiter)
    for row_idx, row in enumerate(reader, start=1):
        clean_row = {str(k).strip(): str(v).strip() for k, v in row.items() if k is not None}
        if not any(clean_row.values()):
            continue
        sec_counters["TBL"] = sec_counters.get("TBL", 0) + 1
        aid = f"TBL-{sec_counters['TBL']:02d}"
        pairs = "; ".join(f"{k}: {v}" for k, v in clean_row.items())
        rendered = f"{source_name} row {row_idx} | {pairs}"
        tables.append(TableEntry(source_file=source_name, row_index=row_idx, anchor_id=aid, fields=clean_row, rendered=rendered))
        units.append(AnchorUnit(anchor_id=aid, section="Tables_Figures", source_file=source_name, text=rendered))


def load_review_corpus(input_path: Path) -> CorpusRecord:
    """Load case metadata, manuscript prose, and structured tables from an input dir or case file."""
    warnings: list[str] = []
    base_dir, case_file = _resolve_input_and_case(input_path)

    if not base_dir.exists():
        return CorpusRecord(
            case_id="missing-input",
            input_dir=base_dir,
            case_meta={},
            output_contract={},
            review_facets=list(DEFAULT_FACETS),
            facets_explicit=False,
            warnings=[f"missing_input_path:{input_path}"],
            missing_input=True,
        )

    case_meta = _read_case_file(case_file, warnings) if case_file else {}
    case_id = str(case_meta.get("case_id") or case_meta.get("id") or base_dir.name or "review-case")

    contract_raw = case_meta.get("output_contract")
    output_contract = dict(contract_raw) if isinstance(contract_raw, dict) else {}

    facets_raw = case_meta.get("review_facets") or case_meta.get("facets") or case_meta.get("check_items")
    if isinstance(facets_raw, list) and facets_raw:
        review_facets = [str(item).strip() for item in facets_raw if str(item).strip()]
        facets_explicit = True
    else:
        review_facets = list(DEFAULT_FACETS)
        facets_explicit = False

    units: list[AnchorUnit] = []
    tables: list[TableEntry] = []
    raw_texts: dict[str, str] = {}
    known_numbers: set[str] = set()
    files_loaded: list[str] = []
    sec_counters: dict[str, int] = {}
    task_text = str(case_meta.get("task_instruction") or case_meta.get("task") or "")

    # Inline manuscript fields inside case.json / input.json if present
    if isinstance(case_meta.get("manuscript_text"), str) and case_meta["manuscript_text"].strip():
        inline_txt = case_meta["manuscript_text"]
        raw_texts["case_inline:manuscript_text"] = inline_txt
        _collect_numbers(inline_txt, known_numbers)
        _ingest_text_document("case_inline", inline_txt, units, sec_counters)
        files_loaded.append(case_file.name if case_file else "case.json")

    if isinstance(case_meta.get("sections"), dict):
        sec_chunks = [f"# {k}\n{v}" for k, v in case_meta["sections"].items() if isinstance(v, str) and v.strip()]
        if sec_chunks:
            inline_sec = "\n\n".join(sec_chunks)
            raw_texts["case_inline:sections"] = inline_sec
            _collect_numbers(inline_sec, known_numbers)
            _ingest_text_document("case_sections", inline_sec, units, sec_counters)
            if case_file and case_file.name not in files_loaded:
                files_loaded.append(case_file.name)

    if isinstance(case_meta.get("tables"), list):
        for idx, tbl in enumerate(case_meta["tables"], start=1):
            if isinstance(tbl, dict):
                sec_counters["TBL"] = sec_counters.get("TBL", 0) + 1
                aid = f"TBL-{sec_counters['TBL']:02d}"
                clean_row = {str(k): str(v) for k, v in tbl.items()}
                rendered = f"inline_table row {idx} | " + "; ".join(f"{k}: {v}" for k, v in clean_row.items())
                tables.append(TableEntry(source_file="inline_table", row_index=idx, anchor_id=aid, fields=clean_row, rendered=rendered))
                units.append(AnchorUnit(anchor_id=aid, section="Tables_Figures", source_file="inline_table", text=rendered))
                _collect_numbers(rendered, known_numbers)

    all_files = sorted(p for p in base_dir.rglob("*") if p.is_file())
    for fp in all_files:
        suffix = fp.suffix.lower()
        name = fp.name
        if case_file and fp.resolve() == case_file.resolve():
            if name not in files_loaded:
                files_loaded.append(name)
            continue
        if name.lower() == "task.md":
            t_raw = fp.read_text(encoding="utf-8", errors="replace")
            task_text = (task_text + "\n" + t_raw).strip()
            files_loaded.append(name)
            continue
        if suffix in (".md", ".txt"):
            txt = fp.read_text(encoding="utf-8", errors="replace")
            raw_texts[name] = txt
            _collect_numbers(txt, known_numbers)
            _ingest_text_document(name, txt, units, sec_counters)
            files_loaded.append(name)
        elif suffix in (".csv", ".tsv"):
            txt = fp.read_text(encoding="utf-8", errors="replace")
            raw_texts[name] = txt
            _collect_numbers(txt, known_numbers)
            delim = "\t" if suffix == ".tsv" else ","
            _ingest_table(name, txt, delim, tables, units, sec_counters)
            files_loaded.append(name)
        elif suffix in (".html", ".htm"):
            raw = fp.read_text(encoding="utf-8", errors="replace")
            stripped = html.unescape(HTML_TAG_RE.sub(" ", raw))
            raw_texts[name] = stripped
            _collect_numbers(stripped, known_numbers)
            _ingest_text_document(name, stripped, units, sec_counters)
            files_loaded.append(name)
        elif suffix == ".pdf":
            txt = _extract_pdf_text(fp, warnings)
            if txt:
                raw_texts[name] = txt
                _collect_numbers(txt, known_numbers)
                _ingest_text_document(name, txt, units, sec_counters)
            files_loaded.append(name)
        elif suffix == ".json":
            try:
                obj = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
                if isinstance(obj, dict) and isinstance(obj.get("manuscript_text"), str):
                    txt = obj["manuscript_text"]
                    raw_texts[name] = txt
                    _collect_numbers(txt, known_numbers)
                    _ingest_text_document(name, txt, units, sec_counters)
                    files_loaded.append(name)
            except json.JSONDecodeError:
                warnings.append(f"aux_json_parse_error:{name}")

    # Preserve canonical corpus lines so quote matching works across tables too
    for te in tables:
        raw_texts[f"{te.source_file}#row{te.row_index}"] = te.rendered

    empty_input = len(units) == 0 and len(tables) == 0
    if empty_input:
        warnings.append("no_manuscript_text_or_tables_found")

    return CorpusRecord(
        case_id=case_id,
        input_dir=base_dir,
        case_meta=case_meta,
        output_contract=output_contract,
        review_facets=review_facets,
        facets_explicit=facets_explicit,
        files_loaded=files_loaded,
        units=units,
        tables=tables,
        raw_texts=raw_texts,
        known_numbers=known_numbers,
        warnings=warnings,
        task_text=task_text,
        missing_input=False,
        empty_input=empty_input,
    )
