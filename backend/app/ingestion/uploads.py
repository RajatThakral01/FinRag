"""
Private documents: PDF, HTML, TXT/Markdown → chunks searchable only by their owner.

The upload request stores the file and queues a job; the worker parses, chunks, embeds
and marks the document ready (or failed, with the reason).
"""

from __future__ import annotations

import io
import logging
import re
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from app.core.config import settings
from app.db.engine import session_scope
from app.db.models import Chunk, Document, UploadFile
from app.edgar.chunker import chunk_blocks
from app.edgar.parser import Block, parse_filing
from app.retrieval.embeddings import embed_documents

logger = logging.getLogger(__name__)

TYPES = {
    ".pdf": "pdf",
    ".html": "html",
    ".htm": "html",
    ".txt": "text",
    ".md": "text",
    ".markdown": "text",
}


class UploadError(RuntimeError):
    """The file can't be used (wrong type, no text, too big)."""


def upload_dir() -> Path:
    path = settings.data_dir / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def kind_of(filename: str) -> str:
    kind = TYPES.get(Path(filename).suffix.lower())
    if not kind:
        raise UploadError("Unsupported file type. Upload a PDF, HTML, TXT or Markdown file.")
    return kind


def _paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    out = []
    for p in parts:
        p = re.sub(r"[ \t]+", " ", p.replace("\n", " ")).strip()
        if len(p) > 1:
            out.append(p)
    return out


def _pdf_blocks(data: bytes) -> list[Block]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:
        raise UploadError(f"Couldn't read the PDF ({type(e).__name__}).") from e
    blocks: list[Block] = []
    for n, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        # PDF text has hard line breaks; treat lines ending a sentence as paragraph ends
        text = re.sub(r"(?<=[.!?:])\n", "\n\n", text)
        blocks.extend(Block("text", p, "", f"Page {n}") for p in _paragraphs(text))
    return blocks


def _text_blocks(data: bytes) -> list[Block]:
    text = data.decode("utf-8", errors="replace")
    blocks, heading = [], ""
    for p in _paragraphs(text):
        m = re.match(r"^#{1,6}\s+(.*)", p)
        if m:
            heading = m.group(1).strip()
            continue
        blocks.append(Block("text", p, "", heading))
    return blocks


def _plain_html_blocks(data: bytes) -> list[Block]:
    """Generic HTML → text: script/style/handlers removed, one paragraph per block element."""
    from lxml import etree
    from lxml import html as lxml_html

    try:
        root = lxml_html.fromstring(data)
    except (ValueError, etree.ParserError) as e:
        raise UploadError("Couldn't read the HTML file.") from e
    for bad in root.xpath("//script|//style|//noscript|//template"):
        bad.drop_tree()
    blocks: list[Block] = []
    heading = ""
    for el in root.iter("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "div", "pre"):
        if el.tag == "div" and el.find(".//p") is not None:
            continue  # its paragraphs are visited themselves
        text = re.sub(r"\s+", " ", el.text_content()).strip()
        if len(text) < 2:
            continue
        if el.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading = text
            continue
        blocks.append(Block("text", text, "", heading))
    if not blocks:  # no block elements at all
        text = re.sub(r"\s+", " ", root.text_content()).strip()
        blocks = [Block("text", text, "", heading)] if len(text) > 1 else []
    return blocks


def extract(kind: str, data: bytes) -> list[Block]:
    if kind == "pdf":
        blocks = _pdf_blocks(data)
    elif kind == "html":
        blocks = parse_filing(data)
        if not any(b.text.strip() for b in blocks):
            blocks = _plain_html_blocks(data)  # short notes the 10-K heuristics drop (QA F-09)
    else:
        blocks = _text_blocks(data)
    if not any(b.text.strip() for b in blocks):
        hint = " It may be a scanned PDF (images only)." if kind == "pdf" else ""
        raise UploadError("No text could be extracted from this file." + hint)
    return blocks


_BINARY_MAGIC = (b"%PDF-", b"PK\x03\x04", b"MZ", b"\x7fELF", b"\x89PNG", b"\xff\xd8\xff", b"GIF8",
                 b"\xcf\xfa\xed\xfe", b"\x1f\x8b", b"Rar!", b"7z\xbc\xaf")  # fmt: skip


def sniff(kind: str, data: bytes) -> None:
    """Check the content matches the extension: never trust the file name alone."""
    head = data[:8192]
    if kind == "pdf":
        if b"%PDF-" not in data[:1024]:
            raise UploadError("The file content doesn't match its type: this is not a PDF.")
        return
    if head.startswith(_BINARY_MAGIC) or b"\x00" in head:
        raise UploadError(
            "The file content doesn't match its type: it looks like a binary file, not text."
        )
    if kind == "text":
        try:
            head.decode("utf-8")
        except UnicodeDecodeError as e:
            if e.start < len(head) - 4:  # a multi-byte character cut at the boundary is fine
                raise UploadError(
                    "The file content doesn't match its type: text files must be UTF-8."
                ) from e


def create(owner_id: str, filename: str, data: bytes) -> dict[str, Any]:
    """Store the file and create the document row (status=processing)."""
    filename = Path(filename.replace("\\", "/")).name or "document.txt"  # no client paths
    kind = kind_of(filename)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise UploadError(f"Files are limited to {settings.max_upload_mb} MB.")
    if not data:
        raise UploadError("The file is empty.")
    sniff(kind, data)
    title = Path(filename).stem.replace("_", " ").strip()[:200] or "Untitled document"
    with session_scope() as s:
        doc = Document(ticker=None, kind="upload", title=title, filename=filename[:255],
                       workspace_id=owner_id, status="processing", chunk_count=0)  # fmt: skip
        s.add(doc)
        s.flush()
        doc_id = doc.id
        s.add(UploadFile(document_id=doc_id, kind=kind, data=data))
    return {"id": doc_id, "title": title, "kind": kind}


def _read(document_id: int, kind: str) -> bytes:
    with session_scope() as s:
        stored = s.get(UploadFile, document_id)
        if stored is not None:
            return stored.data
    legacy = upload_dir() / f"{document_id}.{kind}"  # files saved before migration 0004
    if legacy.is_file():
        return legacy.read_bytes()
    raise UploadError("The uploaded file is no longer available. Upload it again.")


def process(document_id: int, progress: Any = None) -> dict[str, Any]:
    report = progress or (lambda *a: None)
    with session_scope() as s:
        doc = s.get(Document, document_id)
        if doc is None:
            raise UploadError(f"Document {document_id} no longer exists.")
        title, filename = doc.title, doc.filename or ""
    try:
        kind = kind_of(filename)
        data = _read(document_id, kind)
        report("parse", 0.1, f"Reading {filename}")
        blocks = extract(kind, data)
        drafts = chunk_blocks(blocks, company=title, form="Document")
        report("embed", 0.3, f"Embedding {len(drafts)} passages")
        vectors = embed_documents([d.text for d in drafts])
        report("index", 0.9, "Indexing")
        with session_scope() as s:
            s.execute(delete(Chunk).where(Chunk.document_id == document_id))
            s.add_all(
                Chunk(id=f"doc{document_id}-{d.position:04d}", document_id=document_id, ticker="",
                      fiscal_year=None, position=d.position, item="", section_name=d.section_name,
                      chunk_type=d.chunk_type, table_name=d.table_name[:500], text=d.text, embedding=v)
                for d, v in zip(drafts, vectors, strict=True)
            )  # fmt: skip
            doc = s.get(Document, document_id)
            if doc is not None:
                doc.status, doc.chunk_count, doc.error = "ready", len(drafts), None
            s.execute(delete(UploadFile).where(UploadFile.document_id == document_id))
    except Exception as e:
        with session_scope() as s:
            doc = s.get(Document, document_id)
            if doc is not None:
                doc.status = "failed"
                doc.error = str(e) if isinstance(e, UploadError) else "Processing failed."
        raise
    return {"document_id": document_id, "chunks": len(drafts)}


def list_for(owner_id: str) -> list[dict[str, Any]]:
    with session_scope() as s:
        rows = s.scalars(
            select(Document)
            .where(Document.workspace_id == owner_id)
            .order_by(Document.ingested_at.desc())
        ).all()
        return [document_dict(d) for d in rows]


def document_dict(d: Document) -> dict[str, Any]:
    return {
        "id": d.id,
        "title": d.title,
        "filename": d.filename,
        "status": d.status,
        "error": d.error,
        "chunks": d.chunk_count,
        "created_at": d.ingested_at.isoformat() if d.ingested_at else None,
    }


def get_owned(owner_id: str, document_id: int) -> dict[str, Any] | None:
    with session_scope() as s:
        d = s.get(Document, document_id)
        return document_dict(d) if d is not None and d.workspace_id == owner_id else None


def delete_owned(owner_id: str, document_id: int) -> bool:
    with session_scope() as s:
        d = s.get(Document, document_id)
        if d is None or d.workspace_id != owner_id:
            return False
        s.delete(d)
    for f in upload_dir().glob(f"{document_id}.*"):
        f.unlink(missing_ok=True)
    return True
