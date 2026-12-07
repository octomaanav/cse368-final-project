"""Turn an uploaded resume or job description (PDF, DOCX, TXT) into plain text.

Any problem raises ExtractError with a message that is safe to show to a user.
"""
import io
import re

from docx import Document
from pypdf import PdfReader
from pypdf.errors import PdfReadError

SUPPORTED_TYPES = ["pdf", "docx", "txt"]
MAX_BYTES = 5 * 1024 * 1024   # resumes are small; refuse anything unreasonably large


class ExtractError(Exception):
    """Raised when a file cannot be turned into usable text."""


def _clean(text: str) -> str:
    """Normalise whitespace: PDF extraction often leaves odd spacing and blank lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _from_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("This PDF is password-protected. Remove the password and try again.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except PdfReadError as e:
        raise ExtractError(f"This PDF could not be read ({e}).")


def _from_docx(data: bytes) -> str:
    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:   # python-docx raises several unrelated types for bad files
        raise ExtractError(f"This DOCX file could not be read ({type(e).__name__}).")
    lines = [p.text for p in doc.paragraphs]
    # Many resume templates put content in tables; read those cells too.
    for table in doc.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                if cell.text.strip() and cell.text not in cells:   # merged cells repeat
                    cells.append(cell.text)
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _from_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def extract_text(filename: str, data: bytes) -> str:
    """Return the readable text of a PDF, DOCX, or TXT file."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in SUPPORTED_TYPES:
        raise ExtractError(f"Unsupported file type '.{ext}'. Use PDF, DOCX, or TXT.")
    if not data:
        raise ExtractError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ExtractError("The file is larger than 5 MB.")

    reader = {"pdf": _from_pdf, "docx": _from_docx, "txt": _from_txt}[ext]
    text = _clean(reader(data))
    if not text:
        if ext == "pdf":
            raise ExtractError("No text found in this PDF. It may be a scanned image; "
                               "paste the text instead.")
        raise ExtractError("No text found in this file.")
    return text
