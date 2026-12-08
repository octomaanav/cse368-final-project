import io
import re

from docx import Document
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

SUPPORTED_TYPES = ["pdf", "docx", "txt"]
MAX_BYTES = 5 * 1024 * 1024 


#Custom error for bad files
class ExtractError(Exception):
    pass

#Normalise whitespace
def _clean(text: str) -> str:
    
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


#Extract text from a PDF
def _from_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    #pypdf already opens PDFs locked with an empty password, so this is a real password
    except FileNotDecryptedError:
        raise ExtractError("This PDF is password-protected. Remove the password and try again.")
    except PdfReadError as e:
        raise ExtractError(f"This PDF could not be read ({e}).")

#Extract text from a DOCX file
def _from_docx(data: bytes) -> str:
    try:
        doc = Document(io.BytesIO(data))
    except Exception as e: 
        raise ExtractError(f"This DOCX file could not be read ({type(e).__name__}).")
    lines = [p.text for p in doc.paragraphs]

    # Many resume templates put content in tables need to check those too
    for table in doc.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                if cell.text.strip() and cell.text not in cells:   # merged cells repeat
                    cells.append(cell.text)
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)

#Extract text from a TXT file
def _from_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")

#Takes file name to determine type and extracts text from PDF, DOCX, or TXT files
#Chose to add file limit to avoid large files being uploaded
def extract_text(filename: str, data: bytes) -> str:

    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in SUPPORTED_TYPES:
        raise ExtractError(f"Unsupported file type '.{ext}'. Use PDF, DOCX, or TXT.")
    if not data:
        raise ExtractError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ExtractError("The file is larger than 5 MB.")

    #Pick correct reader than extract text and clean it
    reader = {"pdf": _from_pdf, "docx": _from_docx, "txt": _from_txt}[ext]
    text = _clean(reader(data))
    if not text:
        #Sometimes pdf are images so need error message for the user
        if ext == "pdf":
            raise ExtractError("No text found in this PDF. It may be a scanned image; "
                               "paste the text instead.")
        raise ExtractError("No text found in this file.")
    return text
