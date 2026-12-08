from pathlib import Path

import pymupdf
from docx import Document


def parse_pdf(file_path):
    with pymupdf.open(file_path) as document:
        return "\n".join(
            page.get_text(sort=True) for page in document
        ).strip()


def parse_docx(file_path):
    document = Document(file_path)

    text = [paragraph.text for paragraph in document.paragraphs]

    for table in document.tables:
        for row in table.rows:
            text.extend(cell.text for cell in row.cells)

    return "\n".join(text).strip()


def parse_resume(file_path):
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError("Resume file not found")

    extension = path.suffix.lower()

    if extension == ".pdf":
        text = parse_pdf(path)
    elif extension == ".docx":
        text = parse_docx(path)
    else:
        raise ValueError("Only PDF and DOCX files are supported")

    if not text:
        raise ValueError(
            "No text extracted from resume. OCR may be required."
        )

    return {
        "filename": path.name,
        "file_type": extension,
        "text": text,
        "word_count": len(text.split()),
        "character_count": len(text),
    }
