import csv
import io
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from openpyxl import load_workbook


HEADER_ALIASES = {
    "full_name": "full_name",
    "fullname": "full_name",
    "name": "full_name",
    "candidate_name": "full_name",
    "email": "email",
    "email_address": "email",
    "phone": "phone",
    "phone_number": "phone",
    "mobile": "phone",
    "resume_url": "resume_url",
    "resume": "resume_url",
    "experience_years": "experience_years",
    "experience": "experience_years",
    "years_of_experience": "experience_years",
    "skills": "skills",
    "notes": "notes",
}


def _normalize_header(header: Any) -> str:
    if header is None:
        return ""
    cleaned = str(header).strip().lower().replace("-", "_").replace(" ", "_")
    return HEADER_ALIASES.get(cleaned, cleaned)


def _clean_cell(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text != "" else None


def parse_skills(raw_skills: Any) -> list[str]:
    if raw_skills is None:
        return []
    if isinstance(raw_skills, list):
        return [str(s).strip() for s in raw_skills if str(s).strip()]
    text = str(raw_skills).strip()
    if not text:
        return []
    separator = ";" if ";" in text else ","
    return [part.strip() for part in text.split(separator) if part.strip()]


def parse_experience_years(raw_value: Any) -> float | None:
    cleaned = _clean_cell(raw_value)
    if cleaned is None:
        return None
    return float(cleaned)


def _build_normalized_row(raw_row: dict[str, Any]) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    for key, val in raw_row.items():
        mapped_key = _normalize_header(key)
        if mapped_key:
            normalized[mapped_key] = val
    return normalized


def parse_candidate_upload(filename: str | None, content: bytes) -> list[tuple[int, dict[str, Any]]]:
    """Parse a CSV or XLSX candidate upload into (row_number, row_dict) pairs."""
    if not content:
        raise HTTPException(
            status_code=422,
            detail="Uploaded file is empty",
        )

    ext = Path(filename or "").suffix.lower()
    if ext == ".csv":
        return _parse_csv(content)
    if ext == ".xlsx":
        return _parse_xlsx(content)

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Unsupported file format. Please upload a .csv or .xlsx file",
    )


def _parse_csv(content: bytes) -> list[tuple[int, dict[str, Any]]]:
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=422,
            detail="CSV file must be UTF-8 encoded",
        )

    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=422,
            detail="CSV file is missing header columns",
        )

    rows: list[tuple[int, dict[str, Any]]] = []
    for row_number, raw_row in enumerate(reader, start=2):
        normalized = _build_normalized_row(raw_row)
        if any(_clean_cell(v) is not None for v in normalized.values()):
            rows.append((row_number, normalized))
    return rows


def _parse_xlsx(content: bytes) -> list[tuple[int, dict[str, Any]]]:
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(
            status_code=422,
            detail="Invalid Excel (.xlsx) file",
        )

    try:
        sheet = workbook.active
        row_iter = sheet.iter_rows(values_only=True)
        header_row = next(row_iter, None)
        if not header_row:
            raise HTTPException(
                status_code=422,
                detail="Excel file is missing header columns",
            )

        headers = [_normalize_header(col) for col in header_row]
        rows: list[tuple[int, dict[str, Any]]] = []
        for row_number, values in enumerate(row_iter, start=2):
            row_dict = {
                headers[idx]: values[idx]
                for idx in range(min(len(headers), len(values)))
                if headers[idx]
            }
            if any(_clean_cell(v) is not None for v in row_dict.values()):
                rows.append((row_number, row_dict))
        return rows
    finally:
        workbook.close()
