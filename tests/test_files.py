import base64
import io

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from files import MAX_CHARS, MAX_SCANNED_PAGES, PHOTO_SIZE, FileError, read_upload


def blank_pdf(password=None, pages=1):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(100, 100)
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_text_encodings(encoding):
    file, scan = read_upload("a.txt", "héllo".encode(encoding))
    assert file == {"name": "a.txt", "text": "héllo"} and scan is None


def test_long_files_are_cut():
    file, _ = read_upload("a.md", b"x" * (MAX_CHARS + 1))
    assert len(file["text"]) == MAX_CHARS and "first part only" in file["name"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (blank_pdf("secret"), "locked"),
        (b"%PDF-1.4 rubbish", "couldn't read"),
    ],
)
def test_unreadable_pdfs(data, message):
    with pytest.raises(FileError, match=message):
        read_upload("a.pdf", data)


def test_scanned_pdf_is_left_for_the_model():
    file, scan = read_upload("a.pdf", blank_pdf())
    assert file == {"name": "a.pdf", "text": ""} and len(PdfReader(io.BytesIO(scan)).pages) == 1
    file, scan = read_upload("a.pdf", blank_pdf(pages=MAX_SCANNED_PAGES + 1))
    assert "pages only" in file["name"]
    assert len(PdfReader(io.BytesIO(scan)).pages) == MAX_SCANNED_PAGES


def photo(kind, mode="RGB", size=(3000, 1000), **options):
    output = io.BytesIO()
    Image.new(mode, size).save(output, kind, **options)
    return output.getvalue()


@pytest.mark.parametrize(
    "data", [photo("JPEG"), photo("PNG", "RGBA"), photo("PNG", "P"), photo("WEBP"), photo("PNG", "L")]
)
def test_photos_become_small_jpegs(data):
    file, scan = read_upload("a.PNG", data)
    picture = Image.open(io.BytesIO(base64.b64decode(file["image"])))
    assert picture.format == "JPEG" and max(picture.size) == PHOTO_SIZE and scan is None


def test_photos_are_upright_and_lose_hidden_details():
    exif = Image.Exif()
    exif[0x0112] = 6  # Turned a quarter.
    file, _ = read_upload("a.jpg", photo("JPEG", exif=exif))
    picture = Image.open(io.BytesIO(base64.b64decode(file["image"])))
    assert picture.height > picture.width and not picture.getexif()


def test_bad_photos_are_refused():
    with pytest.raises(FileError, match="damaged"):
        read_upload("a.jpg", b"not a picture")
    with pytest.raises(FileError, match="too large"):
        read_upload("a.png", photo("PNG", "1", (10_000, 6_000)))
