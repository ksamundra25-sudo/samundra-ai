import io

import pytest
from pypdf import PdfWriter

from files import MAX_CHARS, FileError, extract_text


def blank_pdf(password=None):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_text_encodings(encoding):
    assert extract_text("a.txt", "héllo".encode(encoding)) == ("héllo", False)


def test_long_files_are_cut():
    text, was_cut = extract_text("a.md", b"x" * (MAX_CHARS + 1))
    assert len(text) == MAX_CHARS and was_cut


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (blank_pdf(), "no text"),
        (blank_pdf("secret"), "locked"),
        (b"%PDF-1.4 rubbish", "couldn't read"),
    ],
)
def test_unreadable_pdfs(data, message):
    with pytest.raises(FileError, match=message):
        extract_text("a.pdf", data)
