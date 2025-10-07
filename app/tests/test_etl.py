"""Unit tests for ETL helper utilities."""

from __future__ import annotations

from datetime import date

from app.db.models import CommuteMode
from app.services.distance import DistanceResult
from app.services.validation import SurveyRow, ValidationResult
from app.services.emissions import EmissionResult

from scripts.run_etl_once import (
    ETLConfig,
    SummaryCollector,
    _build_raw_payload,
    _build_record,
    _serialise_value,
    _to_decimal,
)


def test_summary_collector_registers_invalid_rows():
    """Invalid rows should be collected up to the configured sample size."""

    collector = SummaryCollector(invalid_sample_size=1)
    validation = ValidationResult(row=None, errors=["bad"], warnings=["warn"], raw={"foo": "bar"})

    collector.register_invalid(3, validation)

    summary = collector.to_dict()
    assert summary["invalid"] == 1
    assert len(summary["invalid_rows_sample"]) == 1
    assert summary["invalid_rows_sample"][0]["row_number"] == 3


def test_build_record_converts_distance_and_emissions():
    """Record creation should normalise floats to Decimal precision."""

    survey_row = SurveyRow(
        respondent_id="abc",
        survey_date=date(2024, 1, 1),
        home_zip="20001",
        work_zip="20002",
        primary_mode=CommuteMode.DRIVE_ALONE,
        days_per_week_on_site=3,
        one_way_distance_miles=12.3,
        telework_days_per_week=1,
        parking_utilization=True,
    )
    record = _build_record(
        survey_row=survey_row,
        distance_value=14.567,
        emission_result=EmissionResult(weekly_kg=42.666),
        raw_payload={"flags": {}},
    )

    assert float(record.one_way_distance_miles) == 14.57
    assert float(record.co2_kg_per_week) == 42.67
    assert record.telework_days_per_week == 1
    assert record.parking_utilization is True


def test_build_raw_payload_includes_metadata(tmp_path):
    """Raw payload builder should surface metadata and flags."""

    flags = DistanceResult(distance_miles=10.0, flags={"missing_work_centroid": True})
    validation = ValidationResult(
        row=None,
        errors=[],
        warnings=["mapped"],
        raw={"respondent_id": "001"},
    )
    config = ETLConfig(client="Metro", project="Blue Line", survey_date_override=date(2024, 5, 1))
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("dummy", encoding="utf-8")

    payload = _build_raw_payload(
        raw_row={"respondent_id": "001"},
        validation=validation,
        flags=flags,
        config=config,
        source_path=csv_path,
    )

    assert payload["flags"]["missing_work_centroid"] is True
    assert payload["metadata"]["client"] == "Metro"
    assert payload["metadata"]["survey_date_override"] == "2024-05-01"


def test_serialise_value_handles_dates_and_decimals():
    """Serialisation helper should normalise special types."""

    assert _serialise_value(date(2024, 1, 2)) == "2024-01-02"
    assert _serialise_value(_to_decimal(3.14159)) == 3.14
