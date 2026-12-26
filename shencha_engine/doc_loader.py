"""Multi-carrier offline document loader with strict Gate-C optional import guards."""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .models import FileLoadReport

IGNORED_FILENAMES: frozenset[str] = frozenset(
    {"case.json", "task.md", "desktop.ini", "thumbs.db", ".ds_store"}
)
SUPPORTED_TEXT_EXTS: frozenset[str] = frozenset(
    {".md", ".markdown", ".txt", ".tex", ".rst", ".bib", ".ris", ".yaml", ".yml"}
)
SUPPORTED_TABLE_EXTS: frozenset[str] = frozenset({".csv", ".tsv"})
SUPPORTED_HTML_EXTS: frozenset[str] = frozenset({".html", ".htm"})
SCAN_PAGE_CHAR_FLOOR = 25
PDF_LIGATURE_TABLE = str.maketrans(
    {
        "\ufb00": "ff",
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\ufb03": "ffi",
        "\ufb04": "ffl",
        "\u00ad": "",
    }
)


def _clean_pdf_page_text(raw_page: str) -> str:
    cleaned = raw_page.translate(PDF_LIGATURE_TABLE)
    # Rejoin end-of-line hyphenated English words produced by two-column PDF typesetting
    cleaned = re.sub(r"([A-Za-z]{2,})-\r?\n[ \t]*([a-z]{2,})", r"\1\2", cleaned)
    return cleaned.strip()


class _PlainHtmlExtractor(HTMLParser):
    """Pure-stdlib HTML-to-text extractor skipping script/style blocks."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if low in {"script", "style", "noscript"}:
            self._skip_depth += 1
        elif low in {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def render(self) -> str:
        joined = "".join(self._chunks)
        return re.sub(r"\n{3,}", "\n\n", joined).strip()


def decode_bytes_resilient(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_pdf_via_fitz(path: Path) -> tuple[list[tuple[str, str]], str] | None:
    try:
        import fitz  # type: ignore
    except ImportError:
        return None
    pages: list[tuple[str, str]] = []
    with fitz.open(str(path)) as doc:
        for idx, page in enumerate(doc, start=1):
            pages.append((f"p{idx:02d}", _clean_pdf_page_text(page.get_text("text") or "")))
    return pages, "pymupdf"


def _extract_pdf_via_pdfplumber(path: Path) -> tuple[list[tuple[str, str]], str] | None:
    try:
        import pdfplumber  # type: ignore
    except ImportError:
        return None
    pages: list[tuple[str, str]] = []
    with pdfplumber.open(str(path)) as pdf:
        for idx, pg in enumerate(pdf.pages, start=1):
            pages.append((f"p{idx:02d}", _clean_pdf_page_text(pg.extract_text() or "")))
    return pages, "pdfplumber"


def _extract_pdf_via_pypdf(path: Path) -> tuple[list[tuple[str, str]], str] | None:
    try:
        import pypdf  # type: ignore
    except ImportError:
        return None
    reader = pypdf.PdfReader(str(path))
    pages = [
        (f"p{idx:02d}", _clean_pdf_page_text(pg.extract_text() or ""))
        for idx, pg in enumerate(reader.pages, start=1)
    ]
    return pages, "pypdf"


def _extract_pdf_via_pdftotext(path: Path) -> tuple[list[tuple[str, str]], str] | None:
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "-enc", "UTF-8", str(path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    raw_pages = proc.stdout.split("\x0c")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages.pop()
    pages = [(f"p{idx:02d}", _clean_pdf_page_text(chunk)) for idx, chunk in enumerate(raw_pages, start=1)]
    return (pages or [("p01", "")]), "pdftotext"


def _extract_pdf_stdlib_streams(path: Path) -> tuple[list[tuple[str, str]], str]:
    """Minimal pure-stdlib fallback scanning literal Tj/TJ strings in PDF content streams."""
    blob = path.read_bytes()
    fragments: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", blob, flags=re.S):
        body = match.group(1)
        try:
            decoded = zlib.decompress(body)
        except zlib.error:
            decoded = body
        text_chunk = decoded.decode("latin-1", errors="ignore")
        for lit in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", text_chunk):
            cleaned = re.sub(r"\\([()\\])", r"\1", lit).strip()
            if cleaned:
                fragments.append(cleaned)
        for arr in re.findall(r"\[(.*?)\]\s*TJ", text_chunk, flags=re.S):
            pieces = [
                re.sub(r"\\([()\\])", r"\1", m)
                for m in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", arr)
            ]
            line = "".join(pieces).strip()
            if line:
                fragments.append(line)
    page_count = max(1, len(re.findall(rb"/Type\s*/Page\b", blob)))
    merged = "\n".join(fragments).strip()
    if page_count == 1:
        return [("p01", merged)], "stdlib_pdf_stream"
    return [(f"p{i:02d}", merged if i == 1 else "") for i in range(1, page_count + 1)], "stdlib_pdf_stream"


def _load_pdf(path: Path, rel: str) -> tuple[list[tuple[str, str]], FileLoadReport]:
    for extractor in (_extract_pdf_via_fitz, _extract_pdf_via_pdfplumber, _extract_pdf_via_pypdf, _extract_pdf_via_pdftotext):
        try:
            res = extractor(path)
        except Exception:
            res = None
        if res is not None:
            pages, engine = res
            break
    else:
        try:
            pages, engine = _extract_pdf_stdlib_streams(path)
        except Exception as exc:
            return [], FileLoadReport(rel, "pdf", "failed", 0, 0, (), 0, False, f"pdf read error: {type(exc).__name__}")

    scan_pages = tuple(idx for idx, (_, txt) in enumerate(pages, start=1) if len(txt.strip()) < SCAN_PAGE_CHAR_FLOOR)
    total_chars = sum(len(txt) for _, txt in pages)
    with_text = len(pages) - len(scan_pages)
    note = "scan_only_or_blank_pdf" if with_text == 0 else (f"sparse_pages={list(scan_pages)}" if scan_pages else "ok")
    rep = FileLoadReport(rel, "pdf", engine, len(pages), with_text, scan_pages, total_chars, with_text > 0, note)
    return pages, rep


def _load_docx(path: Path, rel: str) -> tuple[list[tuple[str, str]], FileLoadReport]:
    try:
        import docx  # type: ignore

        doc = docx.Document(str(path))
        lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                vals = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(vals):
                    lines.append(" | ".join(vals))
        joined = "\n".join(lines)
        return [("doc", joined)], FileLoadReport(rel, "docx", "python-docx", 1, int(bool(joined)), (), len(joined), bool(joined), "ok")
    except ImportError:
        pass
    except Exception:
        pass

    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paragraphs: list[str] = []
        for elem in root.iter():
            if elem.tag.endswith("}p"):
                runs = [t.text for t in elem.iter() if t.tag.endswith("}t") and t.text]
                line = "".join(runs).strip()
                if line:
                    paragraphs.append(line)
        joined = "\n".join(paragraphs)
        return [("doc", joined)], FileLoadReport(rel, "docx", "stdlib_ooxml", 1, int(bool(joined)), (), len(joined), bool(joined), "ok")
    except Exception as exc:
        return [], FileLoadReport(rel, "docx", "failed", 0, 0, (), 0, False, f"docx error: {type(exc).__name__}")


def _load_xlsx(path: Path, rel: str) -> tuple[list[tuple[str, str]], FileLoadReport]:
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        chunks: list[tuple[str, str]] = []
        for sname in wb.sheetnames:
            ws = wb[sname]
            rows_txt: list[str] = [f"# Table Sheet: {sname}"]
            for row in ws.iter_rows(values_only=True):
                cells = ["" if c is None else str(c).strip() for c in row]
                if any(cells):
                    rows_txt.append(" | ".join(cells))
            chunks.append((f"sheet:{sname}", "\n".join(rows_txt)))
        wb.close()
        chars = sum(len(t) for _, t in chunks)
        return chunks, FileLoadReport(rel, "xlsx", "openpyxl", len(chunks), len(chunks), (), chars, chars > 0, "ok")
    except ImportError:
        pass
    except Exception:
        pass

    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter():
                    if si.tag.endswith("}si"):
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
            sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            chunks = []
            for idx, sname in enumerate(sheet_names, start=1):
                sroot = ET.fromstring(zf.read(sname))
                lines = [f"# Table Sheet {idx}"]
                for row in sroot.iter():
                    if not row.tag.endswith("}row"):
                        continue
                    vals: list[str] = []
                    for cell in row:
                        if not cell.tag.endswith("}c"):
                            continue
                        ctype = cell.attrib.get("t", "")
                        vnode = next((c for c in cell if c.tag.endswith("}v")), None)
                        raw_v = vnode.text if vnode is not None and vnode.text else ""
                        if ctype == "s" and raw_v.isdigit() and int(raw_v) < len(shared):
                            vals.append(shared[int(raw_v)])
                        else:
                            vals.append(raw_v)
                    if any(vals):
                        lines.append(" | ".join(vals))
                chunks.append((f"sheet{idx}", "\n".join(lines)))
        chars = sum(len(t) for _, t in chunks)
        return chunks, FileLoadReport(rel, "xlsx", "stdlib_ooxml", len(chunks), len(chunks), (), chars, chars > 0, "ok")
    except Exception as exc:
        return [], FileLoadReport(rel, "xlsx", "failed", 0, 0, (), 0, False, f"xlsx error: {type(exc).__name__}")


def _load_delimited_table(path: Path, rel: str) -> tuple[list[tuple[str, str]], FileLoadReport]:
    raw_txt = decode_bytes_resilient(path.read_bytes())
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.reader(io.StringIO(raw_txt), delimiter=delim)
    rows = [[c.strip() for c in r] for r in reader if any(c.strip() for c in r)]
    if not rows:
        return [], FileLoadReport(rel, "table", "stdlib_csv", 1, 0, (1,), 0, False, "empty_table")
    header = rows[0]
    lines = [f"# Table: {path.name}", "Columns: " + " | ".join(header)]
    for ridx, row in enumerate(rows[1:], start=1):
        paired = [f"{header[i] if i < len(header) else f'col{i+1}'}={val}" for i, val in enumerate(row)]
        lines.append(f"Row {ridx}: " + "; ".join(paired))
    body = "\n".join(lines)
    return [("table", body)], FileLoadReport(rel, "table", "stdlib_csv", 1, 1, (), len(body), True, f"rows={len(rows)-1}")


def _load_json_material(path: Path, rel: str) -> tuple[list[tuple[str, str]], FileLoadReport]:
    raw_txt = decode_bytes_resilient(path.read_bytes())
    try:
        obj = json.loads(raw_txt)
    except Exception as exc:
        return [], FileLoadReport(rel, "json", "stdlib_json", 1, 0, (1,), 0, False, f"invalid_json: {type(exc).__name__}")

    lines: list[str] = []

    def _flatten(node: Any, prefix: str = "") -> None:
        match node:
            case dict() as d:
                for k, v in d.items():
                    nxt = f"{prefix}.{k}" if prefix else str(k)
                    if isinstance(v, (dict, list)):
                        _flatten(v, nxt)
                    elif v is not None and str(v).strip():
                        lines.append(f"{nxt}: {v}")
            case list() as seq:
                for idx, item in enumerate(seq, start=1):
                    _flatten(item, f"{prefix}[{idx}]")
            case _:
                if node is not None and str(node).strip():
                    lines.append(f"{prefix}: {node}" if prefix else str(node))

    _flatten(obj)
    body = "\n".join(lines).strip()
    return [("json", body)], FileLoadReport(rel, "json", "stdlib_json", 1, int(bool(body)), (), len(body), bool(body), "ok")


def load_single_carrier(path: Path, rel: str) -> tuple[list[tuple[str, str]], FileLoadReport]:
    """Dispatch file loading by extension with pure-stdlib fallback guarantee."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _load_pdf(path, rel)
    if ext == ".docx":
        return _load_docx(path, rel)
    if ext == ".xlsx":
        return _load_xlsx(path, rel)
    if ext in SUPPORTED_TABLE_EXTS:
        return _load_delimited_table(path, rel)
    if ext in SUPPORTED_HTML_EXTS:
        parser = _PlainHtmlExtractor()
        parser.feed(decode_bytes_resilient(path.read_bytes()))
        text = parser.render()
        return [("html", text)], FileLoadReport(rel, "html", "stdlib_html", 1, int(bool(text)), (), len(text), bool(text), "ok")
    if ext == ".json":
        return _load_json_material(path, rel)
    if ext in SUPPORTED_TEXT_EXTS:
        text = decode_bytes_resilient(path.read_bytes()).strip()
        return [("text", text)], FileLoadReport(rel, "text", "stdlib_text", 1, int(bool(text)), (), len(text), bool(text), "ok")
    return [], FileLoadReport(rel, ext or "unknown", "skipped", 0, 0, (), 0, False, "unsupported_format")


def ingest_input_directory(input_dir: Path) -> tuple[dict[str, Any] | None, str, list[tuple[str, list[tuple[str, str]]]], list[FileLoadReport], list[str]]:
    """Load case.json, optional task.md, and all manuscript/table/reference carriers under input_dir."""
    errors: list[str] = []
    if not input_dir.is_dir():
        return None, "", [], [], [f"Input directory missing: {input_dir.name}"]

    case_obj: dict[str, Any] | None = None
    case_path = input_dir / "case.json"
    if case_path.is_file():
        try:
            loaded = json.loads(decode_bytes_resilient(case_path.read_bytes()))
            if isinstance(loaded, dict):
                case_obj = loaded
            else:
                errors.append("case.json root is not a JSON object")
        except Exception as exc:
            errors.append(f"case.json parse error: {type(exc).__name__}")
    else:
        errors.append("case.json not found in input directory")

    task_text = ""
    task_path = input_dir / "task.md"
    if task_path.is_file():
        task_text = decode_bytes_resilient(task_path.read_bytes()).strip()

    carriers: list[tuple[str, list[tuple[str, str]]]] = []
    reports: list[FileLoadReport] = []

    for candidate in sorted(input_dir.rglob("*")):
        if not candidate.is_file():
            continue
        if "__pycache__" in candidate.parts:
            continue
        rel = candidate.relative_to(input_dir).as_posix()
        if candidate.name.lower() in IGNORED_FILENAMES and candidate.parent == input_dir:
            continue
        chunks, report = load_single_carrier(candidate, rel)
        reports.append(report)
        if chunks:
            carriers.append((rel, chunks))

    # Support inline manuscript_text or sections embedded inside case.json when no separate file exists
    if not carriers and isinstance(case_obj, dict):
        inline_chunks: list[tuple[str, str]] = []
        if isinstance(case_obj.get("manuscript_text"), str) and case_obj["manuscript_text"].strip():
            inline_chunks.append(("inline", case_obj["manuscript_text"].strip()))
        elif isinstance(case_obj.get("sections"), dict) and case_obj["sections"]:
            parts = [f"## {k}\n{v}" for k, v in case_obj["sections"].items() if isinstance(v, str) and v.strip()]
            if parts:
                inline_chunks.append(("inline", "\n\n".join(parts)))
        if inline_chunks:
            carriers.append(("case.json#inline", inline_chunks))
            tot = sum(len(t) for _, t in inline_chunks)
            reports.append(FileLoadReport("case.json#inline", "inline", "case_json", 1, 1, (), tot, True, "inline_manuscript"))

    return case_obj, task_text, carriers, reports, errors
