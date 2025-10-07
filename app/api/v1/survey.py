"""Survey API endpoints."""

from __future__ import annotations

import csv
import io
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db


router = APIRouter(prefix="/survey", tags=["survey"])


class SurveyUploadResponse(BaseModel):
    """Response payload returned after handling a CSV upload."""

    inserted: int
    updated: int
    invalid: int
    warnings: List[str] = []


def _ensure_csv(file: UploadFile) -> None:
    """Ensure the uploaded file appears to be CSV content."""

    if file.content_type not in {"text/csv", "application/vnd.ms-excel", "application/csv", "text/plain"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must be a CSV document.",
        )


def _peek_csv_rows(binary_data: bytes) -> int:
    """Provide a lightweight validation that the payload is readable CSV."""

    try:
        sample = binary_data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to decode CSV as UTF-8.",
        ) from exc

    reader = csv.reader(io.StringIO(sample))
    rows = 0
    try:
        for _ in reader:
            rows += 1
            if rows > 5:
                break
    except csv.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to parse CSV: {exc}",
        ) from exc

    return rows


@router.post("/upload-csv", response_model=SurveyUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_survey_csv(
    file: UploadFile = File(..., description="Commute survey CSV export."),
    _: Session = Depends(get_db),
) -> SurveyUploadResponse:
    """Accept a survey CSV file and enqueue it for ETL processing.

    The full ETL pipeline will be integrated in subsequent iterations. For now the
    endpoint validates the file structure and acknowledges receipt with placeholder
    counters to keep the interface stable for the Streamlit application.
    """

    _ensure_csv(file)
    contents = await file.read()
    if not contents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV file is empty.",
        )

    _peek_csv_rows(contents)

    warning_msg = "Survey ETL pipeline not yet implemented; no database changes made."
    return SurveyUploadResponse(inserted=0, updated=0, invalid=0, warnings=[warning_msg])
