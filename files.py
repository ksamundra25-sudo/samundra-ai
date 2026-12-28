"""Gets the text out of an uploaded PDF, .txt or .md file."""

import io
import logging

from pypdf import PdfReader

FILE_TYPES = ["pdf", "txt", "md"]
MAX_CHARS = 100_000  # About 15,000 words. It is sent again with every question.


class FileError(Exception):
    """A problem with the file, with a message that can be shown to the user."""


def extract_text(name: str, data: bytes) -> tuple[str, bool]:
    """Return the text, and whether it was cut because the file is very long."""
    text = _pdf_text(data) if name.lower().endswith(".pdf") else _plain_text(data)
    text = text.strip()
    if not text:
        raise FileError(f"I found no text in {name}. If it is a scan or a photo, I can't read it yet.")
    return text[:MAX_CHARS], len(text) > MAX_CHARS


def _plain_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):  # Notepad's "Unicode" format.
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _pdf_text(data: bytes) -> str:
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
    except Exception as error:  # Damaged PDFs can fail in many different ways.
        logging.warning("Could not read PDF: %r", error)
        raise FileError("I couldn't read this PDF. It may be damaged or locked.") from error
    if locked:
        raise FileError("This PDF is locked with a password. Upload an unlocked copy.")
    return "\n\n".join(pages)
