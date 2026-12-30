"""Zero-truncation multi-format manuscript parser, reference indexer, and dynamic contract extractor."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SECTION_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("abstract", (r"^abstract\b", r"^summary\b", r"^摘\s*要", r"^内容提要")),
    ("introduction", (r"^introduc", r"^background\b", r"^引\s*言", r"^前\s*言", r"^背\s*景", r"^绪\s*论")),
    (
        "methods",
        (
            r"^materials?\s+and\s+methods?",
            r"^methods?\b",
            r"^methodology\b",
            r"^study\s+design",
            r"^experimental",
            r"^data\s+and\s+methods?",
            r"^方\s*法",
            r"^材料与方法",
            r"^研究设计",
            r"^实验部分",
            r"^数据与方法",
        ),
    ),
    ("results", (r"^results?\b", r"^findings?\b", r"^experiments?\b", r"^结\s*果", r"^实验结果", r"^主要发现")),
    ("tables_figures", (r"^tables?\b", r"^figures?\b", r"^supplementary\s+table", r"^表\s*\d", r"^图\s*\d")),
    ("discussion", (r"^discussion\b", r"^interpretation\b", r"^讨\s*论", r"^分析与讨论")),
    ("limitations", (r"^limitations?\b", r"^局限性", r"^研究局限")),
    ("conclusion", (r"^conclusions?\b", r"^concluding\s+remarks?", r"^结\s*论", r"^总\s*结")),
    ("references", (r"^references?\b", r"^bibliography\b", r"^参考文献")),
    ("supplement", (r"^supplement", r"^supporting\s+information", r"^extended\s+data", r"^appendix\b", r"^补充材料", r"^附\s*录")),
)

SECTION_CODE_MAP: dict[str, str] = {
    "abstract": "ABS",
    "introduction": "INT",
    "methods": "MTH",
    "results": "RES",
    "tables_figures": "TBL",
    "discussion": "DSC",
    "limitations": "LIM",
    "conclusion": "CON",
    "references": "REF",
    "supplement": "SUP",
    "body": "BDY",
}

ABBREV_GUARD = re.compile(
    r"\b(?:Fig|Figs|Tab|Eq|Eqs|Ref|Refs|Dr|Prof|Mr|Ms|No|Vol|vs|et\s+al|e\.g|i\.e|cf|approx|Suppl)\.",
    re.IGNORECASE,
)
FIGURE_CAPTION_RE = re.compile(r"^\s*(?:Figure|Fig\.?|图)\s*([S]?\d+[A-Za-z]?)\s*[:：.\-—]\s*(.+)$", re.IGNORECASE)
TABLE_CAPTION_RE = re.compile(r"^\s*(?:Table|Tab\.?|表)\s*([S]?\d+[A-Za-z]?)\s*[:：.\-—]\s*(.+)$", re.IGNORECASE)
HEADING_NUM_PREFIX_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+|[IVXLC]+\.\s+|第[一二三四五六七八九十\d]+[章节部分]\s*|[一二三四五六七八九十]+、\s*)"
)
REF_ENTRY_NUM_RE = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})[.)])\s+(.+)$")
SUPPORTED_MATERIAL_EXTS = {
    ".pdf", ".md", ".markdown", ".txt", ".rst", ".docx", ".csv", ".tsv", ".xlsx", ".json", ".yaml", ".yml", ".tex", ".html", ".htm",
}
SKIP_FILENAMES = {"case.json", "input.json", "task.md", "rubric.json", "metadata.json"}
SCHEMA_META_KEYS = {
    "$schema", "$id", "type", "title", "description", "additionalProperties",
    "properties", "required", "definitions", "$defs", "fields", "items",
}
CHUNK_BYTE_THRESHOLD = 45000
CHUNK_TARGET_BYTES = 34000


def _lazy_import(module_name: str) -> Any:
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return __import__(module_name)
    except ImportError:
        return None
    except Exception:
        return None


@dataclass
class SentenceSpan:
    anchor_id: str
    doc_id: str
    source_file: str
    section_key: str
    section_title: str
    page_num: int | None
    line_start: int
    line_end: int
    char_start: int
    char_end: int
    paragraph_idx: int
    sentence_idx: int
    text: str


@dataclass
class TableRecord:
    table_id: str
    source_file: str
    caption: str
    headers: list[str]
    rows: list[list[str]]
    anchor_id: str
    line_start: int


@dataclass
class FigureRecord:
    figure_id: str
    source_file: str
    caption: str
    anchor_id: str
    page_num: int | None
    line_start: int


@dataclass
class DocumentQuality:
    source_file: str
    file_kind: str
    extractor: str
    byte_size: int
    char_count: int
    page_count: int
    empty_pages: list[int] = field(default_factory=list)
    likely_scanned: bool = False
    likely_truncated: bool = False
    readable: bool = True
    notes: list[str] = field(default_factory=list)


@dataclass
class ContractSpec:
    keys: list[str] = field(default_factory=list)
    key_types: dict[str, str] = field(default_factory=dict)
    status_enum: list[str] = field(default_factory=list)
    status_is_object: bool = False
    declared_paths: dict[str, str] = field(default_factory=dict)
    recommended_complete_status: str = "answered"


@dataclass
class IndexedCorpus:
    case_id: str
    case_meta: dict[str, Any]
    output_contract: Any
    contract_keys: list[str]
    review_facets: list[str]
    task_text: str
    input_state: str
    contract_spec: ContractSpec = field(default_factory=ContractSpec)
    explicit_facets_declared: bool = False
    typed_finding_labels: list[str] = field(default_factory=list)
    documents: list[DocumentQuality] = field(default_factory=list)
    sections: dict[str, list[SentenceSpan]] = field(default_factory=dict)
    all_sentences: list[SentenceSpan] = field(default_factory=list)
    tables: list[TableRecord] = field(default_factory=list)
    figures: list[FigureRecord] = field(default_factory=list)
    reference_entries: dict[str, str] = field(default_factory=dict)
    full_clean_text: str = ""
    raw_texts: dict[str, str] = field(default_factory=dict)
    read_targets: list[str] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    unreadable_files: list[str] = field(default_factory=list)

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "input_state": self.input_state,
            "contract_keys": self.contract_keys,
            "contract_spec": asdict(self.contract_spec),
            "review_facets": self.review_facets,
            "explicit_facets_declared": self.explicit_facets_declared,
            "typed_finding_labels": self.typed_finding_labels,
            "document_count": len(self.documents),
            "sentence_count": len(self.all_sentences),
            "table_count": len(self.tables),
            "figure_count": len(self.figures),
            "reference_entry_count": len(self.reference_entries),
            "section_counts": {k: len(v) for k, v in self.sections.items()},
            "read_targets": self.read_targets,
            "parse_warnings": self.parse_warnings,
            "unreadable_files": self.unreadable_files,
            "documents": [asdict(d) for d in self.documents],
            "tables": [asdict(t) for t in self.tables],
            "figures": [asdict(f) for f in self.figures],
            "reference_entries": self.reference_entries,
            "sentences": [asdict(s) for s in self.all_sentences],
        }


class ContractExtractor:
    """Resolve dynamic output_contract shapes (dict, list, JSON Schema, nested fields) without hardcoding."""

    @classmethod
    def extract_spec(cls, contract: Any) -> ContractSpec:
        spec = ContractSpec()
        if isinstance(contract, dict):
            if isinstance(contract.get("properties"), dict):
                cls._ingest_mapping(contract["properties"], spec)
                for req in contract.get("required") or []:
                    if isinstance(req, str) and req not in spec.keys:
                        spec.keys.append(req)
            elif isinstance(contract.get("fields"), list):
                cls._ingest_list(contract["fields"], spec)
            elif isinstance(contract.get("fields"), dict):
                cls._ingest_mapping(contract["fields"], spec)
            else:
                cls._ingest_mapping(contract, spec)
        elif isinstance(contract, list):
            cls._ingest_list(contract, spec)

        spec.recommended_complete_status = cls._choose_complete_status(spec)
        return spec

    @classmethod
    def extract_keys(cls, contract: Any) -> list[str]:
        return cls.extract_spec(contract).keys

    @classmethod
    def _ingest_mapping(cls, mapping: dict[str, Any], spec: ContractSpec) -> None:
        for k, val in mapping.items():
            if not isinstance(k, str) or k in SCHEMA_META_KEYS:
                continue
            if k not in spec.keys:
                spec.keys.append(k)
            spec.key_types[k] = cls._infer_type(k, val)
            if k.lower() == "status":
                cls._inspect_status_descriptor(val, spec)
            path_hint = cls._extract_path_hint(val)
            if path_hint:
                spec.declared_paths[k] = path_hint

    @classmethod
    def _ingest_list(cls, items: list[Any], spec: ContractSpec) -> None:
        for item in items:
            if isinstance(item, str) and item.strip():
                key = item.strip()
                if key not in spec.keys:
                    spec.keys.append(key)
                    spec.key_types[key] = cls._infer_type(key, "")
            elif isinstance(item, dict):
                cand = item.get("name") or item.get("key") or item.get("field") or item.get("id")
                if isinstance(cand, str) and cand.strip():
                    key = cand.strip()
                    if key not in spec.keys:
                        spec.keys.append(key)
                    spec.key_types[key] = cls._infer_type(key, item)
                    if key.lower() == "status":
                        cls._inspect_status_descriptor(item, spec)
                    path_hint = cls._extract_path_hint(item)
                    if path_hint:
                        spec.declared_paths[key] = path_hint

    @staticmethod
    def _infer_type(key: str, val: Any) -> str:
        if isinstance(val, dict):
            t = str(val.get("type") or "").strip().lower()
            if t in {"array", "list", "object", "dict", "string", "str", "boolean", "bool", "number", "integer", "path"}:
                return "array" if t == "list" else ("object" if t == "dict" else ("string" if t == "str" else t))
            if "properties" in val:
                return "object"
            if "items" in val:
                return "array"
        if isinstance(val, list):
            return "array"
        if isinstance(val, str):
            low = val.strip().lower()
            if low in {"array", "list"} or low.startswith(("list of", "array of")):
                return "array"
            if low in {"object", "dict"} or low.startswith(("object ", "dict ", "structured ", "mapping ")):
                return "object"
            if low in {"boolean", "bool"}:
                return "boolean"
            if low in {"number", "float", "integer", "int"}:
                return "number"
            if low == "path":
                return "path"
            if low in {"string", "str"} or "string" in low or "concise" in low:
                return "string"
        klow = key.lower()
        if any(klow.endswith(suf) for suf in ("findings", "items", "checks", "verdicts", "revisions", "exclusions", "sources", "uncertainties", "evidence", "issues", "defects", "warnings")):
            return "array"
        if any(tok in klow for tok in ("coverage", "verification", "metrics", "breakdown", "map")) and klow != "argument_map":
            return "object"
        return "string"

    @staticmethod
    def _inspect_status_descriptor(val: Any, spec: ContractSpec) -> None:
        if isinstance(val, dict):
            if str(val.get("type") or "").strip().lower() == "object":
                spec.status_is_object = True
            enum_vals = val.get("enum")
            if isinstance(enum_vals, list):
                spec.status_enum = [str(x).strip() for x in enum_vals if str(x).strip()]
            desc = str(val.get("description") or "")
        elif isinstance(val, str):
            desc = val
        else:
            desc = ""
        if not spec.status_enum and "|" in desc:
            tail = desc.split(":", 1)[-1] if ":" in desc else desc
            parts = [re.sub(r"[^a-zA-Z0-9_]", "", p.strip()) for p in tail.split("|")]
            cleaned = [p for p in parts if p]
            if len(cleaned) >= 2:
                spec.status_enum = cleaned

    @staticmethod
    def _extract_path_hint(val: Any) -> str:
        if isinstance(val, dict):
            if str(val.get("type") or "").lower() == "path":
                for pk in ("path", "default", "filename", "target"):
                    pv = val.get(pk)
                    if isinstance(pv, str) and pv.strip():
                        return pv.strip()
        elif isinstance(val, str):
            m = re.search(r"(/app/output/[A-Za-z0-9_.\-/]+\.(?:md|csv|json|txt))", val)
            if m:
                return m.group(1)
        return ""

    @staticmethod
    def _choose_complete_status(spec: ContractSpec) -> str:
        if spec.status_enum:
            low_map = {e.lower(): e for e in spec.status_enum}
            for pref in ("answered", "completed", "complete", "success", "ok", "done"):
                if pref in low_map:
                    return low_map[pref]
        return "answered"

    @staticmethod
    def extract_facets(case_meta: dict[str, Any], task_text: str) -> tuple[list[str], bool]:
        facets: list[str] = []
        explicit = False
        for key in (
            "review_facets", "facets", "audit_facets", "check_items",
            "checklist", "audit_dimensions", "evaluation_dimensions", "rubric_items", "review_dimensions",
        ):
            val = case_meta.get(key)
            if isinstance(val, list) and val:
                explicit = True
                for entry in val:
                    if isinstance(entry, str) and entry.strip():
                        if entry.strip() not in facets:
                            facets.append(entry.strip())
                    elif isinstance(entry, dict):
                        label = entry.get("facet_id") or entry.get("name") or entry.get("facet") or entry.get("id") or entry.get("title")
                        if isinstance(label, str) and label.strip() and label.strip() not in facets:
                            facets.append(label.strip())
            elif isinstance(val, dict) and val:
                explicit = True
                for k in val.keys():
                    if isinstance(k, str) and k.strip() and k.strip() not in facets:
                        facets.append(k.strip())
        if not facets and task_text:
            for m in re.finditer(r"(?m)^\s*(?:\d+[\.\)、]|[-*])\s*\*{0,2}([^:\n：]{3,42})\*{0,2}\s*[:：]", task_text):
                cand = m.group(1).strip()
                if cand and cand not in facets:
                    facets.append(cand)
        return facets[:24], explicit

    @staticmethod
    def extract_typed_labels(case_meta: dict[str, Any]) -> list[str]:
        out: list[str] = []
        for tk in ("typed_findings", "finding_types", "defect_types", "verdict_types", "categories"):
            val = case_meta.get(tk)
            if isinstance(val, list):
                for item in val:
                    if isinstance(item, str) and item.strip() and item.strip() not in out:
                        out.append(item.strip())
        return out


class ManuscriptIndexer:
    """Ingests heterogeneous research inputs and emits a zero-truncation indexed representation."""

    def __init__(self, max_table_rows_in_md: int = 80) -> None:
        self.max_table_rows_in_md = max_table_rows_in_md

    def index_directory(self, input_dir: Path, case_path: Path | None = None) -> IndexedCorpus:
        if case_path is not None and not case_path.is_file():
            return IndexedCorpus(
                case_id="unknown",
                case_meta={},
                output_contract={},
                contract_keys=[],
                review_facets=[],
                task_text="",
                input_state="missing_input",
                parse_warnings=[f"Requested case file does not exist: {case_path.name}"],
            )
        if not input_dir.exists() or not input_dir.is_dir():
            return IndexedCorpus(
                case_id="unknown",
                case_meta={},
                output_contract={},
                contract_keys=[],
                review_facets=[],
                task_text="",
                input_state="missing_input",
                parse_warnings=[f"Input directory does not exist: {input_dir.name}"],
            )

        resolved_case = case_path if case_path is not None else self._find_case_file(input_dir)
        case_meta, case_err = self._load_case_json(resolved_case)
        task_text = self._load_task_md(input_dir)
        case_id = str(
            case_meta.get("case_id") or case_meta.get("id") or case_meta.get("task_id") or "unknown"
        ).strip() or "unknown"
        output_contract = (
            case_meta.get("output_contract")
            or case_meta.get("output_schema")
            or case_meta.get("expected_output")
            or case_meta.get("schema")
            or case_meta.get("contract")
            or {}
        )
        contract_spec = ContractExtractor.extract_spec(output_contract)
        review_facets, explicit_facets = ContractExtractor.extract_facets(case_meta, task_text)
        typed_labels = ContractExtractor.extract_typed_labels(case_meta)

        corpus = IndexedCorpus(
            case_id=case_id,
            case_meta=case_meta,
            output_contract=output_contract,
            contract_keys=contract_spec.keys,
            contract_spec=contract_spec,
            review_facets=review_facets,
            explicit_facets_declared=explicit_facets,
            typed_finding_labels=typed_labels,
            task_text=task_text,
            input_state="ok",
        )
        if case_err:
            corpus.parse_warnings.append(case_err)

        material_files = self._discover_material_files(input_dir, resolved_case)
        embedded_text = self._extract_embedded_case_manuscript(case_meta)

        if not material_files and not embedded_text and not case_meta:
            corpus.input_state = "empty_input"
            corpus.parse_warnings.append("No manuscript materials or populated case metadata found.")
            return corpus

        doc_counter = 0
        text_chunks: list[str] = []

        if embedded_text:
            doc_counter += 1
            doc_id = f"D{doc_counter}"
            qual = DocumentQuality(
                source_file="case.json#embedded_manuscript",
                file_kind="embedded_text",
                extractor="json_inline",
                byte_size=len(embedded_text.encode("utf-8")),
                char_count=len(embedded_text),
                page_count=1,
            )
            corpus.documents.append(qual)
            corpus.raw_texts[qual.source_file] = embedded_text
            self._segment_pages(corpus, doc_id, qual.source_file, [(1, embedded_text)])
            text_chunks.append(embedded_text)

        for fpath in material_files:
            doc_counter += 1
            doc_id = f"D{doc_counter}"
            rel = self._safe_rel(fpath, input_dir)
            pages, qual, extra_tables, raw_doc_text = self._extract_file(fpath, rel, doc_id)
            corpus.documents.append(qual)
            if raw_doc_text:
                corpus.raw_texts[rel] = raw_doc_text
            if not qual.readable:
                corpus.unreadable_files.append(rel)
                corpus.parse_warnings.extend(qual.notes)
                continue
            if qual.likely_scanned:
                corpus.parse_warnings.append(f"Possible scanned/image-only document detected: {rel}")
            if qual.likely_truncated:
                corpus.parse_warnings.append(f"Possible truncation marker or abrupt ending detected: {rel}")
            for tbl in extra_tables:
                corpus.tables.append(tbl)
            if pages:
                self._segment_pages(corpus, doc_id, rel, pages)
                text_chunks.append("\n".join(txt for _, txt in pages))

        corpus.full_clean_text = "\n\n".join(ch for ch in text_chunks if ch.strip())
        self._index_reference_entries(corpus)

        if not corpus.all_sentences and not corpus.tables:
            if corpus.unreadable_files or any(d.likely_scanned for d in corpus.documents):
                corpus.input_state = "partial_unreadable"
            else:
                corpus.input_state = "empty_input"
                corpus.parse_warnings.append("Input materials yielded zero readable text or table rows.")
        elif corpus.unreadable_files or any(d.likely_scanned or d.likely_truncated for d in corpus.documents):
            corpus.input_state = "partial_unreadable"
        return corpus

    def write_work_artifacts(self, corpus: IndexedCorpus, work_dir: Path) -> dict[str, str]:
        work_dir.mkdir(parents=True, exist_ok=True)
        md_text = self.render_indexed_markdown(corpus)
        md_path = work_dir / "indexed_manuscript.md"
        md_path.write_text(md_text, encoding="utf-8")

        read_targets = [md_path.name]
        if len(md_text.encode("utf-8")) > CHUNK_BYTE_THRESHOLD:
            read_targets = self._write_chunks(md_text, work_dir)
        corpus.read_targets = read_targets

        manifest_path = work_dir / "index_manifest.json"
        manifest_path.write_text(
            json.dumps(corpus.to_manifest_dict(), ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        return {
            "indexed_manuscript_md": str(md_path),
            "index_manifest_json": str(manifest_path),
            "read_targets": ",".join(read_targets),
        }

    @staticmethod
    def _write_chunks(full_md: str, work_dir: Path) -> list[str]:
        targets: list[str] = []
        lines = full_md.splitlines(keepends=True)
        buf: list[str] = []
        cur_bytes = 0
        chunk_idx = 0

        def _flush() -> None:
            nonlocal chunk_idx, cur_bytes
            if not buf:
                return
            chunk_idx += 1
            cname = f"manuscript_chunk_{chunk_idx:02d}.md"
            (work_dir / cname).write_text("".join(buf), encoding="utf-8")
            targets.append(cname)
            buf.clear()
            cur_bytes = 0

        for ln in lines:
            lb = len(ln.encode("utf-8"))
            if cur_bytes + lb > CHUNK_TARGET_BYTES and buf:
                _flush()
            buf.append(ln)
            cur_bytes += lb
        _flush()
        return targets

    def render_indexed_markdown(self, corpus: IndexedCorpus) -> str:
        lines: list[str] = [
            f"# Indexed Manuscript Corpus (case_id: {corpus.case_id})",
            "",
            f"- input_state: `{corpus.input_state}`",
            f"- documents: `{len(corpus.documents)}` | sentences: `{len(corpus.all_sentences)}` | tables: `{len(corpus.tables)}` | figures: `{len(corpus.figures)}` | references: `{len(corpus.reference_entries)}`",
        ]
        if corpus.parse_warnings:
            lines.append("- parse_warnings:")
            for w in corpus.parse_warnings:
                lines.append(f"  - {w}")
        lines.append("")
        lines.append("## Document Inventory")
        for doc in corpus.documents:
            flags = []
            if doc.likely_scanned:
                flags.append("SCANNED_RISK")
            if doc.likely_truncated:
                flags.append("TRUNCATED_RISK")
            if not doc.readable:
                flags.append("UNREADABLE")
            flag_str = ",".join(flags) if flags else "OK"
            lines.append(
                f"- `{doc.source_file}` ({doc.file_kind}, extractor={doc.extractor}, pages={doc.page_count}, chars={doc.char_count}, status={flag_str})"
            )

        current_section = None
        lines.append("")
        lines.append("## Full Anchored Text")
        for sp in corpus.all_sentences:
            sec_header = f"{sp.section_key} :: {sp.section_title}"
            if sec_header != current_section:
                current_section = sec_header
                lines.append("")
                lines.append(f"### [{sp.section_key.upper()}] {sp.section_title}")
            pg = f"p.{sp.page_num}" if sp.page_num is not None else "p.-"
            lines.append(f"[{sp.anchor_id} | {sp.source_file} | {pg} | L{sp.line_start}] {sp.text}")

        if corpus.tables:
            lines.append("")
            lines.append("## Extracted Tables")
            for tbl in corpus.tables:
                lines.append("")
                lines.append(f"### [{tbl.anchor_id}] {tbl.caption} ({tbl.source_file}, L{tbl.line_start})")
                if tbl.headers:
                    lines.append("| " + " | ".join(self._esc_cell(h) for h in tbl.headers) + " |")
                    lines.append("| " + " | ".join("---" for _ in tbl.headers) + " |")
                shown_rows = tbl.rows[: self.max_table_rows_in_md]
                for row in shown_rows:
                    padded = row + [""] * max(0, len(tbl.headers) - len(row))
                    lines.append("| " + " | ".join(self._esc_cell(c) for c in padded[: max(len(tbl.headers), len(row))]) + " |")
                if len(tbl.rows) > len(shown_rows):
                    lines.append(f"*(remaining {len(tbl.rows) - len(shown_rows)} rows preserved in index_manifest.json)*")

        if corpus.figures:
            lines.append("")
            lines.append("## Detected Figure Captions")
            for fig in corpus.figures:
                pg = f"p.{fig.page_num}" if fig.page_num is not None else "p.-"
                lines.append(f"- [{fig.anchor_id} | {fig.source_file} | {pg} | L{fig.line_start}] {fig.figure_id}: {fig.caption}")

        return "\n".join(lines) + "\n"

    @staticmethod
    def _esc_cell(val: str) -> str:
        return str(val).replace("|", "\\|").replace("\n", " ").strip()

    @staticmethod
    def _safe_rel(path: Path, root: Path) -> str:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return path.name

    @staticmethod
    def _find_case_file(input_dir: Path) -> Path:
        for name in ("case.json", "input.json"):
            cand = input_dir / name
            if cand.is_file():
                return cand
        return input_dir / "case.json"

    @staticmethod
    def _load_case_json(path: Path) -> tuple[dict[str, Any], str | None]:
        if not path.is_file():
            return {}, "case.json not found in input directory"
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
        if not raw:
            return {}, "case.json is empty"
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            return {}, f"case.json JSON parse error: {exc.msg}"
        if not isinstance(data, dict):
            return {}, "case.json root must be a JSON object"
        return data, None

    @staticmethod
    def _load_task_md(input_dir: Path) -> str:
        tpath = input_dir / "task.md"
        if tpath.is_file():
            return tpath.read_text(encoding="utf-8", errors="replace")
        return ""

    @staticmethod
    def _extract_embedded_case_manuscript(case_meta: dict[str, Any]) -> str:
        chunks: list[str] = []
        if isinstance(case_meta.get("sections"), dict):
            for sec_name, sec_body in case_meta["sections"].items():
                if isinstance(sec_body, str) and len(sec_body.strip()) >= 14:
                    chunks.append(f"## {sec_name}\n{sec_body.strip()}")
        for k in ("manuscript_text", "paper_text", "full_text", "source_text", "excerpt", "document_text", "article_text"):
            v = case_meta.get(k)
            if isinstance(v, str) and len(v.strip()) > 30:
                chunks.append(v.strip())
        return "\n\n".join(chunks)

    def _discover_material_files(self, input_dir: Path, case_path: Path) -> list[Path]:
        found: list[Path] = []
        case_res = case_path.resolve() if case_path.exists() else None
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            if case_res and p.resolve() == case_res:
                continue
            if p.name.lower() in SKIP_FILENAMES and p.parent.resolve() == input_dir.resolve():
                continue
            if p.name.startswith("."):
                continue
            if p.suffix.lower() in SUPPORTED_MATERIAL_EXTS:
                found.append(p)
        return found

    def _extract_file(
        self, fpath: Path, rel: str, doc_id: str
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        ext = fpath.suffix.lower()
        size = fpath.stat().st_size
        if size == 0:
            qual = DocumentQuality(rel, ext.lstrip("."), "none", 0, 0, 0, readable=False, notes=[f"Zero-byte file: {rel}"])
            return [], qual, [], ""

        if ext == ".pdf":
            return self._extract_pdf(fpath, rel, doc_id, size)
        if ext == ".docx":
            return self._extract_docx(fpath, rel, doc_id, size)
        if ext == ".xlsx":
            return self._extract_xlsx(fpath, rel, doc_id, size)
        if ext in {".csv", ".tsv"}:
            return self._extract_delimited(fpath, rel, doc_id, size, delimiter="\t" if ext == ".tsv" else ",")
        if ext == ".json":
            return self._extract_json_material(fpath, rel, doc_id, size)
        if ext in {".yaml", ".yml"}:
            return self._extract_yaml_material(fpath, rel, doc_id, size)
        return self._extract_text_file(fpath, rel, doc_id, size, is_html=ext in {".html", ".htm"})

    def _extract_pdf(
        self, fpath: Path, rel: str, doc_id: str, size: int
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        pages: list[tuple[int | None, str]] = []
        tables: list[TableRecord] = []
        extractor = "none"
        notes: list[str] = []

        fitz_mod = _lazy_import("fitz")
        if fitz_mod is not None:
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    try:
                        fitz_mod.TOOLS.mupdf_display_errors(False)
                        fitz_mod.TOOLS.mupdf_display_warnings(False)
                    except Exception:
                        pass
                    with fitz_mod.open(str(fpath)) as doc:
                        extractor = "pymupdf"
                        for idx, page in enumerate(doc, start=1):
                            pages.append((idx, page.get_text("text") or ""))
            except Exception as exc:
                notes.append(f"pymupdf failed on {rel}: {type(exc).__name__}")
                pages = []

        if not pages:
            pdfplumber_mod = _lazy_import("pdfplumber")
            if pdfplumber_mod is not None:
                try:
                    with contextlib.redirect_stderr(io.StringIO()):
                        with pdfplumber_mod.open(str(fpath)) as doc:
                            extractor = "pdfplumber"
                            for idx, page in enumerate(doc.pages, start=1):
                                pages.append((idx, page.extract_text() or ""))
                                for t_idx, raw_tbl in enumerate(page.extract_tables() or [], start=1):
                                    clean_rows = [[str(c or "").strip() for c in r] for r in raw_tbl if r]
                                    if len(clean_rows) >= 2:
                                        tables.append(
                                            TableRecord(
                                                table_id=f"{doc_id}.P{idx}.T{t_idx}",
                                                source_file=rel,
                                                caption=f"PDF Page {idx} Table {t_idx}",
                                                headers=clean_rows[0],
                                                rows=clean_rows[1:],
                                                anchor_id=f"{doc_id}.TBL.P{idx}.{t_idx}",
                                                line_start=idx,
                                            )
                                        )
                except Exception as exc:
                    notes.append(f"pdfplumber failed on {rel}: {type(exc).__name__}")
                    pages = []

        if not pages:
            pypdf_mod = _lazy_import("pypdf")
            if pypdf_mod is not None:
                try:
                    with contextlib.redirect_stderr(io.StringIO()):
                        reader = pypdf_mod.PdfReader(str(fpath))
                        extractor = "pypdf"
                        for idx, page in enumerate(reader.pages, start=1):
                            pages.append((idx, page.extract_text() or ""))
                except Exception as exc:
                    notes.append(f"pypdf failed on {rel}: {type(exc).__name__}")
                    pages = []

        if not pages and shutil.which("pdftotext"):
            try:
                proc = subprocess.run(
                    ["pdftotext", "-layout", str(fpath), "-"],
                    capture_output=True,
                    text=True,
                    timeout=25,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    extractor = "pdftotext"
                    for idx, chunk in enumerate(proc.stdout.split("\x0c"), start=1):
                        if chunk.strip() or idx == 1:
                            pages.append((idx, chunk))
            except Exception as exc:
                notes.append(f"pdftotext failed on {rel}: {type(exc).__name__}")

        if not pages:
            extractor = "stdlib_pdf_fallback"
            raw_text = self._stdlib_pdf_extract(fpath.read_bytes())
            if raw_text.strip():
                pages.append((1, raw_text))
                notes.append("Extracted using stdlib PDF text-stream fallback; verify layout fidelity.")
            else:
                notes.append(f"Unable to extract text layer from PDF {rel} (possibly scanned/encrypted).")

        total_chars = sum(len(t.strip()) for _, t in pages)
        empty_pages = [p for p, t in pages if p is not None and len(t.strip()) < 25]
        page_count = len(pages)
        avg_chars = (total_chars / page_count) if page_count else 0.0
        likely_scanned = (page_count == 0) or (total_chars < 60) or (avg_chars < 45 and len(empty_pages) >= max(1, page_count // 2))
        combined = "\n".join(t for _, t in pages)
        likely_truncated = self._detect_truncation(combined, page_count, empty_pages)
        qual = DocumentQuality(
            source_file=rel,
            file_kind="pdf",
            extractor=extractor,
            byte_size=size,
            char_count=total_chars,
            page_count=page_count,
            empty_pages=empty_pages,
            likely_scanned=likely_scanned,
            likely_truncated=likely_truncated,
            readable=total_chars > 0,
            notes=notes,
        )
        return pages, qual, tables, combined

    @staticmethod
    def _stdlib_pdf_extract(raw: bytes) -> str:
        parts: list[str] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
            blob = m.group(1)
            decoded = blob
            try:
                decoded = zlib.decompress(blob)
            except Exception:
                pass
            for tm in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", decoded):
                s = tm.group(1).decode("latin-1", errors="ignore")
                s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\n", "\n")
                if any(ch.isalnum() for ch in s):
                    parts.append(s)
        if not parts:
            for m in re.finditer(rb"\(([\x20-\x7e]{8,})\)", raw):
                parts.append(m.group(1).decode("ascii", errors="ignore"))
        return "\n".join(parts)

    def _extract_docx(
        self, fpath: Path, rel: str, doc_id: str, size: int
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        paragraphs: list[str] = []
        tables: list[TableRecord] = []
        extractor = "none"
        notes: list[str] = []

        docx_mod = _lazy_import("docx")
        if docx_mod is not None:
            try:
                document = docx_mod.Document(str(fpath))
                extractor = "python-docx"
                for p in document.paragraphs:
                    if p.text.strip():
                        paragraphs.append(p.text.strip())
                for t_idx, tbl in enumerate(document.tables, start=1):
                    rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
                    if rows:
                        tables.append(
                            TableRecord(
                                table_id=f"{doc_id}.T{t_idx}",
                                source_file=rel,
                                caption=f"DOCX Table {t_idx}",
                                headers=rows[0],
                                rows=rows[1:],
                                anchor_id=f"{doc_id}.TBL.{t_idx:02d}",
                                line_start=t_idx,
                            )
                        )
            except Exception as exc:
                notes.append(f"python-docx failed on {rel}: {type(exc).__name__}")
                paragraphs = []

        if not paragraphs:
            try:
                with zipfile.ZipFile(fpath, "r") as zf:
                    xml_bytes = zf.read("word/document.xml")
                root = ET.fromstring(xml_bytes)
                ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                extractor = "stdlib_docx_xml"
                for p_el in root.findall(".//w:body/w:p", ns):
                    txt = "".join(t.text or "" for t in p_el.findall(".//w:t", ns)).strip()
                    if txt:
                        paragraphs.append(txt)
                for t_idx, tbl_el in enumerate(root.findall(".//w:body/w:tbl", ns), start=1):
                    rows = []
                    for tr in tbl_el.findall("./w:tr", ns):
                        cells = ["".join(t.text or "" for t in tc.findall(".//w:t", ns)).strip() for tc in tr.findall("./w:tc", ns)]
                        if any(cells):
                            rows.append(cells)
                    if rows:
                        tables.append(
                            TableRecord(
                                table_id=f"{doc_id}.T{t_idx}",
                                source_file=rel,
                                caption=f"DOCX Table {t_idx}",
                                headers=rows[0],
                                rows=rows[1:],
                                anchor_id=f"{doc_id}.TBL.{t_idx:02d}",
                                line_start=t_idx,
                            )
                        )
            except Exception as exc:
                notes.append(f"stdlib docx XML parse failed on {rel}: {type(exc).__name__}")

        joined = "\n\n".join(paragraphs)
        qual = DocumentQuality(
            source_file=rel,
            file_kind="docx",
            extractor=extractor,
            byte_size=size,
            char_count=len(joined),
            page_count=1 if joined else 0,
            likely_truncated=self._detect_truncation(joined, 1, []),
            readable=bool(joined or tables),
            notes=notes,
        )
        return ([(1, joined)] if joined else []), qual, tables, joined

    def _extract_xlsx(
        self, fpath: Path, rel: str, doc_id: str, size: int
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        tables: list[TableRecord] = []
        prose_rows: list[str] = []
        extractor = "none"
        notes: list[str] = []

        openpyxl_mod = _lazy_import("openpyxl")
        if openpyxl_mod is not None:
            try:
                wb = openpyxl_mod.load_workbook(str(fpath), data_only=True, read_only=True)
                extractor = "openpyxl"
                for s_idx, sheet_name in enumerate(wb.sheetnames, start=1):
                    ws = wb[sheet_name]
                    rows = [["" if c is None else str(c).strip() for c in r] for r in ws.iter_rows(values_only=True)]
                    rows = [r for r in rows if any(r)]
                    if rows:
                        tables.append(
                            TableRecord(
                                table_id=f"{doc_id}.S{s_idx}",
                                source_file=rel,
                                caption=f"Sheet {sheet_name}",
                                headers=rows[0],
                                rows=rows[1:],
                                anchor_id=f"{doc_id}.TBL.{s_idx:02d}",
                                line_start=1,
                            )
                        )
                        prose_rows.extend(self._table_rows_to_lines(f"Table ({sheet_name})", rows[0], rows[1:]))
                wb.close()
            except Exception as exc:
                notes.append(f"openpyxl failed on {rel}: {type(exc).__name__}")

        if not tables:
            try:
                extractor = "stdlib_xlsx_xml"
                with zipfile.ZipFile(fpath, "r") as zf:
                    shared: list[str] = []
                    if "xl/sharedStrings.xml" in zf.namelist():
                        sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                        for si in sroot:
                            shared.append("".join(el.text or "" for el in si.iter() if el.tag.endswith("}t") or el.tag == "t"))
                    sheets = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
                    for s_idx, sname in enumerate(sheets, start=1):
                        root = ET.fromstring(zf.read(sname))
                        rows = []
                        for row_el in root.iter():
                            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                                continue
                            cells = []
                            for c_el in row_el:
                                ctype = c_el.attrib.get("t", "")
                                v_text = ""
                                for sub in c_el.iter():
                                    if sub.tag.endswith("}v") or sub.tag == "v" or sub.tag.endswith("}t") or sub.tag == "t":
                                        v_text = (sub.text or "").strip()
                                if ctype == "s" and v_text.isdigit() and int(v_text) < len(shared):
                                    v_text = shared[int(v_text)]
                                cells.append(v_text)
                            if any(cells):
                                rows.append(cells)
                        if rows:
                            tables.append(
                                TableRecord(
                                    table_id=f"{doc_id}.S{s_idx}",
                                    source_file=rel,
                                    caption=Path(sname).stem,
                                    headers=rows[0],
                                    rows=rows[1:],
                                    anchor_id=f"{doc_id}.TBL.{s_idx:02d}",
                                    line_start=1,
                                )
                            )
                            prose_rows.extend(self._table_rows_to_lines(Path(sname).stem, rows[0], rows[1:]))
            except Exception as exc:
                notes.append(f"stdlib xlsx XML parse failed on {rel}: {type(exc).__name__}")

        joined = "\n".join(prose_rows)
        qual = DocumentQuality(
            source_file=rel,
            file_kind="xlsx",
            extractor=extractor,
            byte_size=size,
            char_count=len(joined),
            page_count=len(tables),
            readable=bool(tables),
            notes=notes,
        )
        return ([(1, "## Tables\n" + joined)] if joined else []), qual, tables, joined

    def _extract_delimited(
        self, fpath: Path, rel: str, doc_id: str, size: int, delimiter: str
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        raw = self._read_text_with_fallback(fpath)
        rows = [row for row in csv.reader(io.StringIO(raw), delimiter=delimiter) if any(c.strip() for c in row)]
        if not rows:
            qual = DocumentQuality(rel, "csv", "stdlib_csv", size, 0, 0, readable=False, notes=[f"Empty table file: {rel}"])
            return [], qual, [], ""
        headers = [c.strip() for c in rows[0]]
        body = [[c.strip() for c in r] for r in rows[1:]]
        tbl = TableRecord(
            table_id=f"{doc_id}.T1",
            source_file=rel,
            caption=f"Table from {rel}",
            headers=headers,
            rows=body,
            anchor_id=f"{doc_id}.TBL.01",
            line_start=1,
        )
        prose = "## Tables\n" + "\n\n".join(self._table_rows_to_lines(rel, headers, body))
        qual = DocumentQuality(
            source_file=rel,
            file_kind="csv",
            extractor="stdlib_csv",
            byte_size=size,
            char_count=len(raw),
            page_count=1,
            readable=True,
        )
        return [(1, prose)], qual, [tbl], raw + "\n" + prose

    def _extract_json_material(
        self, fpath: Path, rel: str, doc_id: str, size: int
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        raw = self._read_text_with_fallback(fpath)
        notes: list[str] = []
        try:
            obj = json.loads(raw)
            flattened = self._flatten_structured(obj)
        except json.JSONDecodeError as exc:
            notes.append(f"JSON decode warning on {rel}: {exc.msg}")
            flattened = raw
        qual = DocumentQuality(
            source_file=rel,
            file_kind="json",
            extractor="stdlib_json",
            byte_size=size,
            char_count=len(flattened),
            page_count=1,
            readable=bool(flattened.strip()),
            notes=notes,
        )
        return ([(1, flattened)] if flattened.strip() else []), qual, [], raw

    def _extract_yaml_material(
        self, fpath: Path, rel: str, doc_id: str, size: int
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        raw = self._read_text_with_fallback(fpath)
        extractor = "stdlib_text"
        text = raw
        yaml_mod = _lazy_import("yaml")
        if yaml_mod is not None:
            try:
                loaded = yaml_mod.safe_load(raw)
                if loaded is not None:
                    text = self._flatten_structured(loaded)
                    extractor = "pyyaml"
            except Exception:
                pass
        qual = DocumentQuality(
            source_file=rel,
            file_kind="yaml",
            extractor=extractor,
            byte_size=size,
            char_count=len(text),
            page_count=1,
            readable=bool(text.strip()),
        )
        return ([(1, text)] if text.strip() else []), qual, [], raw

    def _extract_text_file(
        self, fpath: Path, rel: str, doc_id: str, size: int, is_html: bool = False
    ) -> tuple[list[tuple[int | None, str]], DocumentQuality, list[TableRecord], str]:
        raw = self._read_text_with_fallback(fpath)
        if is_html:
            raw = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
            raw = re.sub(r"(?s)<[^>]+>", "\n", raw)
        tables = self._extract_markdown_tables(raw, rel, doc_id)
        likely_truncated = self._detect_truncation(raw, 1, [])
        qual = DocumentQuality(
            source_file=rel,
            file_kind=fpath.suffix.lstrip(".") or "txt",
            extractor="stdlib_text",
            byte_size=size,
            char_count=len(raw),
            page_count=1,
            likely_truncated=likely_truncated,
            readable=bool(raw.strip()),
        )
        return ([(1, raw)] if raw.strip() else []), qual, tables, raw

    @staticmethod
    def _read_text_with_fallback(path: Path) -> str:
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    @staticmethod
    def _table_rows_to_lines(label: str, headers: list[str], rows: list[list[str]]) -> list[str]:
        out: list[str] = []
        for idx, row in enumerate(rows, start=1):
            pairs = []
            for h, v in zip(headers, row):
                if h or v:
                    pairs.append(f"{h}: {v}")
            if pairs:
                out.append(f"{label} row {idx} | " + "; ".join(pairs))
        return out

    @classmethod
    def _flatten_structured(cls, obj: Any, prefix: str = "") -> str:
        lines: list[str] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = f"{prefix}.{k}" if prefix else str(k)
                if isinstance(v, (dict, list)):
                    lines.append(cls._flatten_structured(v, key))
                else:
                    lines.append(f"{key}: {v}")
        elif isinstance(obj, list):
            for idx, item in enumerate(obj, start=1):
                key = f"{prefix}[{idx}]"
                if isinstance(item, (dict, list)):
                    lines.append(cls._flatten_structured(item, key))
                else:
                    lines.append(f"{key}: {item}")
        else:
            lines.append(f"{prefix}: {obj}" if prefix else str(obj))
        return "\n".join(ln for ln in lines if ln.strip())

    @staticmethod
    def _extract_markdown_tables(text: str, rel: str, doc_id: str) -> list[TableRecord]:
        lines = text.splitlines()
        tables: list[TableRecord] = []
        i = 0
        t_idx = 0
        while i < len(lines) - 1:
            if "|" in lines[i] and re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$", lines[i + 1]):
                header = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                caption = f"Markdown Table {t_idx + 1}"
                if i > 0 and lines[i - 1].strip():
                    prev = lines[i - 1].strip().lstrip("#").strip()
                    if len(prev) <= 180:
                        caption = prev
                rows: list[list[str]] = []
                start_ln = i + 1
                j = i + 2
                while j < len(lines) and "|" in lines[j] and lines[j].strip():
                    rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
                    j += 1
                if header and rows:
                    t_idx += 1
                    tables.append(
                        TableRecord(
                            table_id=f"{doc_id}.MDT{t_idx}",
                            source_file=rel,
                            caption=caption,
                            headers=header,
                            rows=rows,
                            anchor_id=f"{doc_id}.TBL.{t_idx:02d}",
                            line_start=start_ln,
                        )
                    )
                i = j
            else:
                i += 1
        return tables

    @staticmethod
    def _detect_truncation(text: str, page_count: int, empty_pages: list[int]) -> bool:
        stripped = text.strip()
        if not stripped:
            return False
        if re.search(r"\[(?:TRUNCATED|EXCERPT\s+CUT|CONTENT\s+TRUNCATED)\]|<\s*truncated\s*>", stripped, re.IGNORECASE):
            return True
        if page_count >= 6 and len(empty_pages) / max(page_count, 1) > 0.35:
            return True
        tail = stripped[-40:]
        if len(stripped) > 1500 and re.search(r"[A-Za-z]{2,}\s*$", tail) and not re.search(r"[\.\?\!。？！\)\]\"”'0-9]$", tail):
            last_line = stripped.splitlines()[-1].strip()
            if len(last_line) > 85 and not last_line.startswith(("#", "|", "-")):
                return True
        return False

    @staticmethod
    def _index_reference_entries(corpus: IndexedCorpus) -> None:
        ref_spans = corpus.sections.get("references", [])
        if not ref_spans:
            return
        for sp in ref_spans:
            m = REF_ENTRY_NUM_RE.match(sp.text)
            if m:
                idx = m.group(1) or m.group(2)
                if idx:
                    corpus.reference_entries[idx] = sp.text[:220]
            else:
                # Also index lines separated inside a single reference paragraph
                for sub_ln in re.split(r"(?=\[\d{1,3}\]\s+)", sp.text):
                    m2 = REF_ENTRY_NUM_RE.match(sub_ln.strip())
                    if m2:
                        idx2 = m2.group(1) or m2.group(2)
                        if idx2:
                            corpus.reference_entries[idx2] = sub_ln.strip()[:220]

    def _segment_pages(
        self,
        corpus: IndexedCorpus,
        doc_id: str,
        source_file: str,
        pages: list[tuple[int | None, str]],
    ) -> None:
        current_sec_key = "body"
        current_sec_title = "Main Text"
        para_counters: dict[str, int] = {}
        char_cursor = len(corpus.full_clean_text)
        global_line = 0

        for page_num, raw_text in pages:
            lines = raw_text.splitlines()
            para_buf: list[tuple[int, str]] = []

            def flush_paragraph() -> None:
                nonlocal char_cursor
                if not para_buf:
                    return
                l_start = para_buf[0][0]
                l_end = para_buf[-1][0]
                # Unwrap hyphenated line-endings cleanly for PDF prose
                joined_parts: list[str] = []
                for _, part in para_buf:
                    p_str = part.strip()
                    if not p_str:
                        continue
                    if joined_parts and joined_parts[-1].endswith("-") and re.match(r"^[a-z]", p_str):
                        joined_parts[-1] = joined_parts[-1][:-1] + p_str
                    else:
                        joined_parts.append(p_str)
                block = re.sub(r"\s{2,}", " ", " ".join(joined_parts)).strip()
                para_buf.clear()
                if not block:
                    return

                m_fig = FIGURE_CAPTION_RE.match(block)
                if m_fig:
                    fig_id = f"Fig.{m_fig.group(1)}"
                    f_anchor = f"{doc_id}.FIG.{len(corpus.figures) + 1:02d}"
                    corpus.figures.append(
                        FigureRecord(
                            figure_id=fig_id,
                            source_file=source_file,
                            caption=block,
                            anchor_id=f_anchor,
                            page_num=page_num,
                            line_start=l_start,
                        )
                    )

                sec_code = SECTION_CODE_MAP.get(current_sec_key, "BDY")
                para_counters[current_sec_key] = para_counters.get(current_sec_key, 0) + 1
                p_idx = para_counters[current_sec_key]
                sentences = [block] if current_sec_key in {"references", "tables_figures"} else self._split_sentences(block)
                for s_idx, sent in enumerate(sentences, start=1):
                    c_start = char_cursor
                    c_end = c_start + len(sent)
                    char_cursor = c_end + 1
                    anchor_id = f"{doc_id}.{sec_code}.P{p_idx:02d}.S{s_idx:02d}"
                    span = SentenceSpan(
                        anchor_id=anchor_id,
                        doc_id=doc_id,
                        source_file=source_file,
                        section_key=current_sec_key,
                        section_title=current_sec_title,
                        page_num=page_num,
                        line_start=l_start,
                        line_end=l_end,
                        char_start=c_start,
                        char_end=c_end,
                        paragraph_idx=p_idx,
                        sentence_idx=s_idx,
                        text=sent,
                    )
                    corpus.all_sentences.append(span)
                    corpus.sections.setdefault(current_sec_key, []).append(span)

            for raw_ln in lines:
                global_line += 1
                stripped = raw_ln.strip()
                if not stripped:
                    flush_paragraph()
                    continue
                if re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$", stripped):
                    flush_paragraph()
                    continue

                heading_match = self._detect_heading(stripped)
                if heading_match is not None:
                    flush_paragraph()
                    current_sec_key, current_sec_title = heading_match
                    continue

                if current_sec_key == "references" and REF_ENTRY_NUM_RE.match(stripped):
                    flush_paragraph()
                    para_buf.append((global_line, stripped))
                    flush_paragraph()
                    continue

                if TABLE_CAPTION_RE.match(stripped):
                    flush_paragraph()
                    para_buf.append((global_line, stripped))
                    flush_paragraph()
                    continue

                para_buf.append((global_line, stripped))
            flush_paragraph()

    @classmethod
    def _detect_heading(cls, line: str) -> tuple[str, str] | None:
        if len(line) > 110:
            return None
        is_md_heading = line.startswith("#")
        is_num_heading = bool(HEADING_NUM_PREFIX_RE.match(line))
        clean = line.lstrip("#").strip().strip("*").strip()
        if not clean:
            return None
        if not is_md_heading and not is_num_heading and clean.endswith((".", ",", ";", "。", "，", "；")):
            return None
        norm = HEADING_NUM_PREFIX_RE.sub("", clean).strip()
        norm_lower = norm.lower()

        for sec_key, patterns in SECTION_PATTERNS:
            for pat in patterns:
                if re.search(pat, norm_lower):
                    if is_md_heading or (len(clean) <= 58 and len(clean.split()) <= 5 and not re.search(r"[,;。，]\s*\S{12,}", clean)):
                        return sec_key, clean
        if is_md_heading:
            return "body", clean
        return None

    @staticmethod
    def _split_sentences(block: str) -> list[str]:
        if len(block) <= 180 and block.count(".") <= 1 and block.count("。") <= 1:
            return [block]
        placeholders: list[tuple[str, str]] = []

        def _mask(m: re.Match[str]) -> str:
            tok = f"__ABBR{len(placeholders)}__"
            placeholders.append((tok, m.group(0)))
            return tok

        masked = ABBREV_GUARD.sub(_mask, block)
        masked = re.sub(r"(\d)\.(\d)", r"\1__DEC__\2", masked)
        raw_parts = re.split(r"(?<=[。！？?!])|(?<=\.)\s+(?=[A-Z0-9\u4e00-\u9fff\[(\"])", masked)
        out: list[str] = []
        for part in raw_parts:
            restored = part.replace("__DEC__", ".")
            for tok, orig in placeholders:
                restored = restored.replace(tok, orig)
            restored = restored.strip()
            if restored:
                out.append(restored)
        return out or [block]
