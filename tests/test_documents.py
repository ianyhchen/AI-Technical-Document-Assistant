import pymupdf
import pytest

from backend.documents import InvalidDocument, TooManyChunks, UnsupportedDocument, chunk_document


def test_chunk_windows_overlap_and_stay_inside_the_section() -> None:
    data = b"## Alpha\nabcdefghijklmno\n## Beta\npqrstuvwxyz"
    chunks = chunk_document("manual.md", data, size=10, overlap=3)
    alpha = [chunk for chunk in chunks if chunk.section == "Alpha"]
    beta = [chunk for chunk in chunks if chunk.section == "Beta"]
    assert all(len(chunk.text) <= 10 for chunk in chunks)
    assert alpha[-2].text[-3:] == alpha[-1].text[:3]
    assert "pqrst" not in "".join(chunk.text for chunk in alpha)
    assert all(chunk.page is None for chunk in beta)
    assert [chunk.chunk_id for chunk in chunks] == [
        chunk.chunk_id for chunk in chunk_document("manual.md", data, size=10, overlap=3)
    ]


def test_markdown_headings_inside_code_are_part_of_the_current_section() -> None:
    data = "開頭\n## 啟動 ###\n```sh\n# comment\n```\n## 備份\n備份檔案".encode()
    chunks = chunk_document("手冊.md", data)
    assert [chunk.section for chunk in chunks] == [None, "啟動", "備份"]
    assert "# comment" in chunks[1].text
    assert chunks[2].filename == "手冊.md"


def test_pdf_retains_original_page_numbers_and_skips_blank_pages() -> None:
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Start the service.")
        pdf.new_page()
        pdf.new_page().insert_text((72, 72), "Recover a snapshot.")
        data = pdf.tobytes()

    chunks = chunk_document("manual.pdf", data)
    assert [(chunk.page, chunk.text) for chunk in chunks] == [
        (1, "Start the service."),
        (3, "Recover a snapshot."),
    ]
    assert all(chunk.section is None for chunk in chunks)


def test_txt_accepts_utf8_bom_and_keeps_source_metadata() -> None:
    (chunk,) = chunk_document("notes.TXT", "備份保留七天".encode("utf-8-sig"))
    assert chunk.text == "備份保留七天"
    assert (chunk.filename, chunk.section, chunk.page) == ("notes.TXT", None, None)


@pytest.mark.parametrize("filename,data", [("x.txt", b" "), ("x.md", b"\xff"), ("x.pdf", b"oops")])
def test_invalid_documents_are_rejected(filename: str, data: bytes) -> None:
    with pytest.raises(InvalidDocument):
        chunk_document(filename, data)


def test_chunk_limits_and_file_types_are_checked() -> None:
    with pytest.raises(UnsupportedDocument):
        chunk_document("unknown.docx", b"document")
    with pytest.raises(TooManyChunks):
        chunk_document("long.txt", b"x" * 501, size=1, overlap=0)
    with pytest.raises(ValueError, match="overlap"):
        chunk_document("short.txt", b"document", size=5, overlap=5)
