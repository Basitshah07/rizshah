"""Document text extraction (Phase 8).

Stdlib-real formats: TXT/MD/CSV/JSON and common code/text files.
Office formats: optional libraries first (python-docx / openpyxl /
python-pptx) with a tested stdlib ZIP+XML fallback, so DOCX/XLSX/PPTX
work with zero installs. PDF needs PyMuPDF (fitz); without it the error
says exactly that instead of pretending.

Extracted text is untrusted data: callers scan it with the injection
guard and never execute instructions found inside a document.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

MAX_BYTES = 20_000_000
MAX_CHARS = 200_000

_TEXT_EXTS = {".txt", ".md", ".markdown", ".py", ".js", ".ts", ".html",
              ".css", ".java", ".cpp", ".c", ".log", ".ini", ".toml",
              ".yaml", ".yml", ".xml"}


class DocumentError(RuntimeError):
    pass


class DocumentUnavailableError(DocumentError):
    """A needed optional dependency is missing (honest, named)."""


def _cap(text: str) -> str:
    return (text or "")[:MAX_CHARS]


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_csv(path: Path) -> str:
    rows = []
    with path.open(newline="", encoding="utf-8", errors="replace") as fh:
        for i, row in enumerate(csv.reader(fh)):
            if i >= 1000:
                rows.append("... (truncated at 1000 rows)")
                break
            rows.append(" | ".join(cell.strip() for cell in row))
    return "\n".join(rows)


def _extract_json(path: Path) -> str:
    try:
        data = json.loads(_read_text(path))
    except json.JSONDecodeError as exc:
        raise DocumentError(f"Invalid JSON in {path.name}: {exc}") from exc
    return json.dumps(data, indent=2, ensure_ascii=False)


# -- stdlib Office (ZIP + XML) fallbacks ------------------------------------
_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
       "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
       "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _xml_from_zip(zf: zipfile.ZipFile, name: str):
    try:
        return ElementTree.fromstring(zf.read(name))
    except KeyError:
        return None


def _docx_stdlib(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        root = _xml_from_zip(zf, "word/document.xml")
        if root is None:
            raise DocumentError(f"{path.name} is not a valid DOCX file.")
        paragraphs = []
        for para in root.iter(f"{{{_NS['w']}}}p"):
            text = "".join(node.text or ""
                           for node in para.iter(f"{{{_NS['w']}}}t"))
            if text.strip():
                paragraphs.append(text.strip())
        return "\n".join(paragraphs)


def _xlsx_stdlib(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        sroot = _xml_from_zip(zf, "xl/sharedStrings.xml")
        if sroot is not None:
            for item in sroot.iter(f"{{{_NS['s']}}}si"):
                shared.append("".join(
                    node.text or ""
                    for node in item.iter(f"{{{_NS['s']}}}t")))
        sheets = sorted(n for n in zf.namelist()
                        if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        if not sheets:
            raise DocumentError(f"{path.name} is not a valid XLSX file.")
        out = []
        for sheet_name in sheets:
            root = _xml_from_zip(zf, sheet_name)
            out.append(f"[{sheet_name}]")
            for row in root.iter(f"{{{_NS['s']}}}row"):
                cells = []
                for cell in row.iter(f"{{{_NS['s']}}}c"):
                    value_node = cell.find(f"{{{_NS['s']}}}v")
                    inline = cell.find(f"{{{_NS['s']}}}is")
                    if inline is not None:
                        cells.append("".join(
                            n.text or ""
                            for n in inline.iter(f"{{{_NS['s']}}}t")))
                    elif value_node is not None and value_node.text is not None:
                        if cell.get("t") == "s":
                            idx = int(value_node.text)
                            cells.append(shared[idx]
                                         if 0 <= idx < len(shared) else "")
                        else:
                            cells.append(value_node.text)
                    else:
                        cells.append("")
                if any(c.strip() for c in cells):
                    out.append(" | ".join(cells))
        return "\n".join(out)


def _pptx_stdlib(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        slides = sorted(
            (n for n in zf.namelist()
             if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda n: int(re.search(r"(\d+)", n).group(1)))
        if not slides:
            raise DocumentError(f"{path.name} is not a valid PPTX file.")
        out = []
        for i, slide_name in enumerate(slides, 1):
            root = _xml_from_zip(zf, slide_name)
            texts = [node.text.strip() for node in
                     root.iter(f"{{{_NS['a']}}}t")
                     if node.text and node.text.strip()]
            out.append(f"[Slide {i}] " + " ".join(texts))
        return "\n".join(out)


# -- optional-library paths ---------------------------------------------------
def _pdf_text(path: Path) -> str:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise DocumentUnavailableError(
            "PDF reading needs the optional PyMuPDF package "
            "(pip install PyMuPDF). RIZSHAH will not pretend to read "
            "this PDF without it.") from exc
    pages = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc, 1):
            pages.append(f"[Page {i}]\n{page.get_text()}")
    return "\n".join(pages)


def _docx_text(path: Path) -> tuple[str, str]:
    try:
        import docx
    except ImportError:
        return _docx_stdlib(path), "stdlib_zip_xml"
    try:
        document = docx.Document(str(path))
        lines = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                lines.append(" | ".join(c.text.strip()
                                        for c in row.cells))
        return "\n".join(lines), "python-docx"
    except Exception:
        # A minimal/odd DOCX the library rejects may still be readable
        # by the stdlib ZIP+XML path; if that fails too it raises
        # DocumentError honestly.
        return _docx_stdlib(path), "stdlib_zip_xml"


def _xlsx_text(path: Path) -> tuple[str, str]:
    try:
        import openpyxl
    except ImportError:
        return _xlsx_stdlib(path), "stdlib_zip_xml"
    try:
        return _xlsx_openpyxl(path)
    except Exception:
        return _xlsx_stdlib(path), "stdlib_zip_xml"


def _xlsx_openpyxl(path: Path) -> tuple[str, str]:
    import openpyxl
    workbook = openpyxl.load_workbook(str(path), read_only=True,
                                      data_only=True)
    out = []
    for sheet in workbook.worksheets:
        out.append(f"[{sheet.title}]")
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if c is None else str(c) for c in row]
            if any(c.strip() for c in cells):
                out.append(" | ".join(cells))
    workbook.close()
    return "\n".join(out), "openpyxl"


def _pptx_text(path: Path) -> tuple[str, str]:
    try:
        import pptx
    except ImportError:
        return _pptx_stdlib(path), "stdlib_zip_xml"
    try:
        presentation = pptx.Presentation(str(path))
    except Exception:
        return _pptx_stdlib(path), "stdlib_zip_xml"
    out = []
    for i, slide in enumerate(presentation.slides, 1):
        texts = [shape.text.strip() for shape in slide.shapes
                 if getattr(shape, "has_text_frame", False)
                 and shape.text.strip()]
        out.append(f"[Slide {i}] " + " ".join(texts))
    return "\n".join(out), "python-pptx"


def extract_document(path) -> dict:
    """Extract text from a document. Returns text + how it was read."""
    p = Path(path)
    if not p.is_file():
        raise DocumentError(f"File not found: {p}")
    if p.stat().st_size > MAX_BYTES:
        raise DocumentError(
            f"{p.name} is larger than {MAX_BYTES // 1_000_000} MB; "
            "refusing to load it whole.")
    ext = p.suffix.lower()
    try:
        if ext in _TEXT_EXTS:
            text, method = _read_text(p), "stdlib_text"
        elif ext == ".csv":
            text, method = _extract_csv(p), "stdlib_csv"
        elif ext == ".json":
            text, method = _extract_json(p), "stdlib_json"
        elif ext == ".pdf":
            text, method = _pdf_text(p), "pymupdf"
        elif ext == ".docx":
            text, method = _docx_text(p)
        elif ext == ".xlsx":
            text, method = _xlsx_text(p)
        elif ext == ".pptx":
            text, method = _pptx_text(p)
        else:
            raise DocumentError(
                f"Unsupported document type '{ext or '(none)'}'. "
                "Supported: txt, md, csv, json, pdf (PyMuPDF), "
                "docx, xlsx, pptx and common code/text files.")
    except DocumentError:
        raise
    except (OSError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise DocumentError(f"Could not read {p.name}: {exc}") from exc
    text = _cap(text)
    return {"path": str(p), "name": p.name, "extension": ext,
            "method": method, "text": text,
            "characters": len(text),
            "words": len(text.split()),
            "trust": "untrusted_document_content"}
