"""One-off ETL runner for commute survey CSV files."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SurveyResponse
from app.db.session import session_scope
from app.services.distance import DistanceResult, DistanceService
from app.services.emissions import EmissionResult, EmissionsCalculator
from app.services.validation import SurveyRow, SurveyValidator, ValidationResult

FLAG_MESSAGES = {
    "missing_home_zip": "One or more rows missing home ZIP; distance left unchanged.",
    "missing_home_centroid": "Home ZIP centroid unavailable for some rows; distance left unchanged.",
    "incomplete_work_zip": "Rows without work ZIP defaulted to zero distance.",
    "missing_work_centroid": "Work ZIP centroid unavailable; distance left unchanged.",
}

logger = logging.getLogger(__name__)


@dataclass
class ETLConfig:
    """Configuration overrides supplied via CLI."""

    client: Optional[str] = None
    project: Optional[str] = None
    survey_date_override: Optional[date] = None


class SummaryCollector:
    """Accumulates ETL processing statistics."""

    def __init__(self, invalid_sample_size: int = 10) -> None:
        self.rows_total = 0
        self.inserted = 0
        self.updated = 0
        self.invalid = 0
        self._warnings: set[str] = set()
        self._flag_counts: Counter[str] = Counter()
        self._invalid_samples: List[Dict[str, Any]] = []
        self._invalid_sample_size = invalid_sample_size

    def register_invalid(self, row_number: int, result: ValidationResult) -> None:
        self.invalid += 1
        if len(self._invalid_samples) < self._invalid_sample_size:
            self._invalid_samples.append(
                {
                    "row_number": row_number,
                    "errors": result.errors,
                    "row": {key: _serialise_value(value) for key, value in result.raw.items()},
                }
            )

    def register_insert(self) -> None:
        self.inserted += 1

    def register_update(self) -> None:
        self.updated += 1

    def add_warnings(self, warnings: Iterable[str]) -> None:
        for warning in warnings:
            if warning:
                self._warnings.add(warning)

    def register_flags(self, flags: Dict[str, bool]) -> None:
        for flag, active in flags.items():
            if not active:
                continue
            self._flag_counts[flag] += 1
            message = FLAG_MESSAGES.get(flag)
            if message:
                self._warnings.add(message)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rows_total": self.rows_total,
            "rows_valid": self.inserted + self.updated,
            "inserted": self.inserted,
            "updated": self.updated,
            "invalid": self.invalid,
            "warnings": sorted(self._warnings),
            "flag_counts": dict(self._flag_counts),
            "invalid_rows_sample": self._invalid_samples,
        }


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the commute survey ETL for a single CSV export.")
    parser.add_argument("file", help="Path to the commute survey CSV file to process.")
    parser.add_argument("--client", help="Client identifier for contextual metadata.")
    parser.add_argument("--project", help="Project identifier for contextual metadata.")
    parser.add_argument(
        "--survey-date",
        dest="survey_date",
        help="Override survey date for all records (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="Logging verbosity.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))

    csv_path = Path(args.file).expanduser().resolve()
    if not csv_path.exists():
        raise SystemExit(f"Survey CSV file not found: {csv_path}")

    survey_date_override = _parse_optional_date(args.survey_date)
    config = ETLConfig(client=args.client, project=args.project, survey_date_override=survey_date_override)

    logger.info("Loading survey CSV from %s", csv_path)

    validator = SurveyValidator()
    summary = SummaryCollector()

    with session_scope() as session:
        distance_service = DistanceService.from_session(session)
        emissions = EmissionsCalculator()

        for row_number, raw_row in enumerate(_iter_csv(csv_path), start=1):
            summary.rows_total += 1
            validation = validator.validate(raw_row)
            if validation.errors:
                logger.debug("Row %s invalid: %s", row_number, validation.errors)
                summary.register_invalid(row_number, validation)
                summary.add_warnings(validation.warnings)
                continue

            summary.add_warnings(validation.warnings)
            survey_row = validation.row
            if survey_row is None:  # pragma: no cover - guarded by errors branch
                continue

            if config.survey_date_override is not None:
                summary.add_warnings(["Survey date override applied to all rows."])
                survey_row.survey_date = config.survey_date_override

            distance_result = distance_service.compute_distance(
                home_zip=survey_row.home_zip,
                work_zip=survey_row.work_zip,
                current_distance=survey_row.one_way_distance_miles,
            )
            summary.register_flags(distance_result.flags)

            distance_value = survey_row.one_way_distance_miles
            if distance_result.distance_miles is not None:
                distance_value = distance_result.distance_miles
                survey_row.one_way_distance_miles = distance_value

            emission_result = emissions.weekly_emissions(
                survey_row.primary_mode,
                distance_miles=distance_value or 0.0,
                days_per_week_on_site=survey_row.days_per_week_on_site,
                telework_days_per_week=survey_row.telework_days_per_week,
            )

            existing = _fetch_existing(session, survey_row)
            raw_payload = _build_raw_payload(
                raw_row=raw_row,
                validation=validation,
                flags=distance_result,
                config=config,
                source_path=csv_path,
            )

            if existing:
                _apply_update(existing, survey_row, distance_value, emission_result, raw_payload)
                summary.register_update()
            else:
                record = _build_record(survey_row, distance_value, emission_result, raw_payload)
                session.add(record)
                summary.register_insert()

        logger.info(
            "ETL summary: %s inserted, %s updated, %s invalid", summary.inserted, summary.updated, summary.invalid
        )

    print(json.dumps(summary.to_dict(), indent=2))


def _iter_csv(path: Path) -> Iterable[Dict[str, Any]]:
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SystemExit("CSV file is missing headers.")
        for row in reader:
            yield {key: value for key, value in row.items()}


def _parse_optional_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"Invalid survey date override: {value}") from exc


def _fetch_existing(session: Session, survey_row: SurveyRow) -> Optional[SurveyResponse]:
    if not survey_row.respondent_id:
        return None
    stmt = select(SurveyResponse).where(
        SurveyResponse.respondent_id == survey_row.respondent_id,
        SurveyResponse.survey_date == survey_row.survey_date,
    )
    result = session.execute(stmt)
    return result.scalar_one_or_none()


def _build_record(\n    survey_row: SurveyRow,
    distance_value: Optional[float],
    emission_result: EmissionResult,
    raw_payload: Dict[str, Any],
) -> SurveyResponse:
    record = SurveyResponse(
        respondent_id=survey_row.respondent_id,
        survey_date=survey_row.survey_date,
        home_zip=survey_row.home_zip,
        work_zip=survey_row.work_zip,
        primary_mode=survey_row.primary_mode,
        days_per_week_on_site=survey_row.days_per_week_on_site,
        one_way_distance_miles=_to_decimal(distance_value),
        co2_kg_per_week=_to_decimal(emission_result.weekly_kg),
        telework_days_per_week=survey_row.telework_days_per_week,
        parking_utilization=survey_row.parking_utilization,
        raw_payload=raw_payload,
    )
    return record


def _apply_update(\n    record: SurveyResponse,\n    survey_row: SurveyRow,
    distance_value: Optional[float],
    emission_result: EmissionResult,
    raw_payload: Dict[str, Any],
) -> None:
    record.home_zip = survey_row.home_zip
    record.work_zip = survey_row.work_zip
    record.primary_mode = survey_row.primary_mode
    record.days_per_week_on_site = survey_row.days_per_week_on_site
    record.one_way_distance_miles = _to_decimal(distance_value)
    record.co2_kg_per_week = _to_decimal(emission_result.weekly_kg)
    record.telework_days_per_week = survey_row.telework_days_per_week
    record.parking_utilization = survey_row.parking_utilization
    record.raw_payload = raw_payload


def _build_raw_payload(
    raw_row: Dict[str, Any],
    validation: ValidationResult,
    flags: DistanceResult,
    config: ETLConfig,
    source_path: Path,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "source_row": {key: _serialise_value(value) for key, value in raw_row.items()},
        "validation_warnings": validation.warnings,
        "flags": flags.flags,
        "metadata": {
            "import_path": str(source_path),
        },
    }
    if config.client:
        payload["metadata"]["client"] = config.client
    if config.project:
        payload["metadata"]["project"] = config.project
    if config.survey_date_override:
        payload["metadata"]["survey_date_override"] = config.survey_date_override.isoformat()
    return payload


def _serialise_value(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _to_decimal(value: Optional[float]) -> Optional[Decimal]:
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


if __name__ == "__main__":
    main()

