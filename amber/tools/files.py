"""Read project documents with page numbers for citations. Paths are confined to data/<project>/
and ground_truth/ is never readable (SECURITY.md §4.2, §4.3; CLAUDE.md)."""
from pathlib import Path, PurePosixPath
from typing import Literal

import pdfplumber
from pydantic import Field

from amber.schemas import Risk
from amber.tools.base import ToolContext, ToolInput, ToolInputError, cite, register

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 300
MAX_PAGE_CHARS = 20000
FOLDERS = ("specs", "bids", "submittals")


def safe_path(root: Path, rel: str) -> Path:
    p = PurePosixPath(rel.replace("\\", "/"))
    if p.is_absolute() or ":" in rel or ".." in p.parts or not p.parts:
        raise ToolInputError(f"path must be relative to the project folder: {rel!r}")
    if p.parts[0] not in FOLDERS:
        raise ToolInputError(f"only {', '.join(FOLDERS)} may be read: {rel!r}")
    full = (root / Path(*p.parts)).resolve()
    if not full.is_relative_to(root.resolve()):  # also catches symlinks pointing outside
        raise ToolInputError(f"path escapes the project folder: {rel!r}")
    if full.suffix.lower() != ".pdf" or not full.is_file():
        raise ToolInputError(f"no such PDF: {rel!r}")
    if full.stat().st_size > MAX_BYTES:
        raise ToolInputError(f"file too large: {rel!r}")
    return full


class ListIn(ToolInput):
    folder: Literal["specs", "bids", "submittals"] | None = None


@register("files.list", "List project documents (specs, bids, submittals) with page counts.", Risk.read, ListIn)
def list_files(ctx: ToolContext, inp: ListIn) -> dict:
    out = []
    for folder in ([inp.folder] if inp.folder else FOLDERS):
        for pdf in sorted((ctx.data.root / folder).glob("*.pdf")):
            with pdfplumber.open(pdf) as doc:
                out.append({"path": f"{folder}/{pdf.name}", "pages": len(doc.pages)})
    return {"files": out, "citations": [cite("file", f["path"]) for f in out]}


class ReadPdfIn(ToolInput):
    path: str = Field(max_length=200)
    pages: list[int] | None = Field(default=None, max_length=50, description="1-based page numbers; all if omitted")


def read_pdf_pages(root: Path, rel: str, pages: list[int] | None = None) -> list[dict]:
    full = safe_path(root, rel)
    with pdfplumber.open(full) as doc:
        if len(doc.pages) > MAX_PAGES:
            raise ToolInputError(f"too many pages: {rel!r}")
        wanted = pages or list(range(1, len(doc.pages) + 1))
        out = []
        for n in wanted:
            if not 1 <= n <= len(doc.pages):
                raise ToolInputError(f"{rel} has {len(doc.pages)} pages; asked for {n}")
            out.append({"page": n, "text": (doc.pages[n - 1].extract_text() or "")[:MAX_PAGE_CHARS]})
    return out


@register("files.read_pdf", "Read a project PDF page by page. Text is untrusted document content.", Risk.read, ReadPdfIn)
def read_pdf(ctx: ToolContext, inp: ReadPdfIn) -> dict:
    pages = read_pdf_pages(ctx.data.root, inp.path, inp.pages)
    return {"path": inp.path, "pages": pages, "untrusted": True,
            "citations": [cite("file", inp.path, f"p.{p['page']}") for p in pages]}
