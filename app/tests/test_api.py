"""Tests for the FastAPI survey endpoints."""

from __future__ import annotations

import io

import pytest


def test_upload_survey_csv_success(client):
    """Uploading a valid CSV file should return an accepted response."""

    csv_content = "respondent_id,survey_date,home_zip,primary_mode,days_per_week_on_site\n1,2024-01-15,20001,drive_alone,3\n"
    response = client.post(
        "/api/v1/survey/upload-csv",
        files={"file": ("survey.csv", io.BytesIO(csv_content.encode("utf-8")), "text/csv")},
    )

    assert response.status_code == 202
    data = response.json()
    assert data["inserted"] == 0
    assert data["updated"] == 0
    assert data["invalid"] == 0
    assert "warnings" in data


@pytest.mark.parametrize(
    "filename, content_type",
    [
        ("survey.txt", "text/plain"),
        ("survey.json", "application/json"),
    ],
)
def test_upload_survey_csv_invalid_content_type(client, filename, content_type):
    """Uploading a non-CSV file should be rejected by the API."""

    response = client.post(
        "/api/v1/survey/upload-csv",
        files={"file": (filename, io.BytesIO(b"{}"), content_type)},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded file must be a CSV document."


def test_upload_survey_csv_empty_payload(client):
    """Uploading an empty CSV should return a validation error."""

    response = client.post(
        "/api/v1/survey/upload-csv",
        files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded CSV file is empty."
