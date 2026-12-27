import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
from uuid import NAMESPACE_URL, uuid5

import pymupdf
from pydantic import BaseModel

CHUNK_SIZE = 600
CHUNK_OVERLAP = 80
MAX_CHUNKS = 500

HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+|$)(.*)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


class InvalidDocument(ValueError):
    pass


class UnsupportedDocument(InvalidDocument):
    pass


class TooManyChunks(InvalidDocument):
    pass


@dataclass(frozen=True)
class Section:
    text: str
    page: int | None = None
    heading: str | None = None


class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page: int | None
    section: str | None
    text: str


def markdown_sections(text: str) -> list[Section]:
    sections: list[Section] = []
    lines: list[str] = []
    heading: str | None = None
    fence: str | None = None
    for line in text.splitlines():
        marker = FENCE.match(line)
        if marker:
            ticks, suffix = marker.groups()
            if fence is None:
                fence = ticks
            elif ticks.startswith(fence) and not suffix.strip():
                fence = None
        elif fence is None and (title := HEADING.match(line)):
            if lines:
                sections.append(Section("\n".join(lines), heading=heading))
            heading = re.sub(r"[ \t]+#+[ \t]*$", "", title[1]).strip() or None
            lines = []
        lines.append(line)
    if lines:
        sections.append(Section("\n".join(lines), heading=heading))
    return sections


def extract_sections(filename: str, data: bytes) -> list[Section]:
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in {".md", ".txt", ".pdf"}:
        raise UnsupportedDocument("Upload a Markdown, TXT, or PDF file.")
    if not data:
        raise InvalidDocument("The uploaded document is empty.")

    if suffix == ".pdf":
        try:
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if not pdf.is_pdf or pdf.needs_pass:
                    raise InvalidDocument("The PDF could not be read or is password-protected.")
                return [
                    Section(page.get_text("text", sort=True), page=page_number)
                    for page_number, page in enumerate(pdf, start=1)
                ]
        except (pymupdf.FileDataError, RuntimeError) as exc:
            raise InvalidDocument("The PDF could not be read.") from exc

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InvalidDocument("Markdown and TXT files must be UTF-8.") from exc
    return markdown_sections(text) if suffix == ".md" else [Section(text)]


def chunk_document(
    filename: str, data: bytes, *, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("Chunk overlap must be nonnegative and smaller than chunk size.")

    sections = extract_sections(filename, data)
    document_id = sha256(filename.encode("utf-8") + b"\0" + data).hexdigest()
    chunks: list[Chunk] = []
    for section in sections:
        text = section.text.strip()
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            content = text[start:end].strip()
            if content:
                if len(chunks) == MAX_CHUNKS:
                    raise TooManyChunks(f"The document exceeds the limit of {MAX_CHUNKS} chunks.")
                chunk_id = str(uuid5(NAMESPACE_URL, f"{document_id}:{len(chunks)}"))
                chunks.append(
                    Chunk(
                        chunk_id=chunk_id,
                        document_id=document_id,
                        filename=filename,
                        page=section.page,
                        section=section.heading,
                        text=content,
                    )
                )
            if end == len(text):
                break
            start = end - overlap

    if not chunks:
        raise InvalidDocument("The document has no extractable text.")
    return chunks
