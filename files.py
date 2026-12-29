"""Prepares uploaded files: documents become text, and photos become small JPEG pictures."""

import base64
import io
import logging

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

PHOTO_TYPES = ("png", "jpg", "jpeg", "webp")
FILE_TYPES = ["pdf", "txt", "md", *PHOTO_TYPES]
MAX_CHARS = 100_000  # About 15,000 words. It is sent again with every question.
MAX_SCANNED_PAGES = 15
SCAN_CHARS_PER_PAGE = 50  # A PDF with less text than this is treated as a scan.
MAX_PHOTO_PIXELS = 50_000_000
PHOTO_SIZE = 1600  # Longest side in pixels. Enough for reading text in a screenshot.


class FileError(Exception):
    """A problem with the file, with a message that can be shown to the user."""


def read_upload(name: str, data: bytes) -> tuple[dict, bytes | None]:
    """Return the file as it is saved in the chat.

    For a scanned PDF, also return the pages that the model still has to read.
    """
    kind = name.lower().rpartition(".")[2]
    if kind in PHOTO_TYPES:
        return {"name": name, "text": "", "image": _small_photo(data)}, None
    if kind == "pdf":
        text, scan, was_cut = _read_pdf(data)
        if scan:
            note = f" (first {MAX_SCANNED_PAGES} pages only)" if was_cut else ""
            return {"name": name + note, "text": ""}, scan
    else:
        text = _plain_text(data)
    text = text.strip()
    if not text:
        raise FileError(f"I found no text in {name}.")
    note = " (first part only, the file is very long)" if len(text) > MAX_CHARS else ""
    return {"name": name + note, "text": text[:MAX_CHARS]}, None


def _small_photo(data: bytes) -> str:
    """Return a smaller JPEG as base64 text. This also drops hidden details such as the location."""
    try:
        with Image.open(io.BytesIO(data)) as photo:
            if photo.width * photo.height > MAX_PHOTO_PIXELS:
                raise FileError("This picture is too large. Upload a smaller copy.")
            small = photo.convert("RGBA") if photo.mode == "P" else photo
            small.thumbnail((PHOTO_SIZE, PHOTO_SIZE))
            upright = ImageOps.exif_transpose(small).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        logging.warning("Could not read picture: %r", error)
        raise FileError("I couldn't read this picture. It may be damaged.") from error
    page = Image.new("RGB", upright.size, "white")  # JPEG has no see-through parts.
    page.paste(upright, mask=upright)
    output = io.BytesIO()
    page.save(output, "JPEG", quality=80)
    return base64.b64encode(output.getvalue()).decode()


def _plain_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):  # Notepad's "Unicode" format.
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _read_pdf(data: bytes) -> tuple[str, bytes | None, bool]:
    """Return the text, or the first pages of a scan and whether there were more."""
    scan = None
    try:
        reader = PdfReader(io.BytesIO(data))
        locked = reader.is_encrypted and not reader.decrypt("")
        pages = []
        length = 0
        for page in [] if locked else reader.pages:
            pages.append(page.extract_text())
            length += len(pages[-1])
            if length > MAX_CHARS:
                break
        if pages and len("".join(pages).strip()) < SCAN_CHARS_PER_PAGE * len(pages):
            writer = PdfWriter()
            for page in reader.pages[:MAX_SCANNED_PAGES]:
                writer.add_page(page)
            output = io.BytesIO()
            writer.write(output)
            scan = output.getvalue()
    except Exception as error:  # Damaged PDFs can fail in many different ways.
        logging.warning("Could not read PDF: %r", error)
        raise FileError("I couldn't read this PDF. It may be damaged or locked.") from error
    if locked:
        raise FileError("This PDF is locked with a password. Upload an unlocked copy.")
    return "\n\n".join(pages), scan, len(pages) > MAX_SCANNED_PAGES
