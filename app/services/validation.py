"""Validation utilities for commute survey ingestion."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pydantic import BaseModel, Field, ValidationError, validator

from app.db.models import CommuteMode


_MODE_ALIASES = {
    CommuteMode.DRIVE_ALONE.value: {
        "drive alone",
        "single occupancy",
        "single occupancy vehicle",
        "sov",
        "drive",
        "solo",
    },
    CommuteMode.CARPOOL.value: {
        "carpool",
        "shared ride",
        "rideshare",
        "vanpool",
        "pool",
    },
    CommuteMode.TRANSIT.value: {
        "transit",
        "bus",
        "metro",
        "subway",
        "rail",
        "train",
        "public transit",
    },
    CommuteMode.BIKE.value: {"bike", "bicycle", "cycling"},
    CommuteMode.WALK.value: {"walk", "walking", "pedestrian"},
    CommuteMode.TELEWORK.value: {"telework", "remote", "telecommute", "wfh", "work from home"},
    CommuteMode.OTHER.value: {"other", "taxi", "ridesourcing", "lyft", "uber", "scooter"},
}

_HEADER_ALIASES = {
    "respondent": "respondent_id",
    "respondentid": "respondent_id",
    "survey_date": "survey_date",
    "date": "survey_date",
    "home_zip": "home_zip",
    "homezip": "home_zip",
    "home_postal": "home_zip",
    "work_zip": "work_zip",
    "workzip": "work_zip",
    "mode": "primary_mode",
    "primary_mode": "primary_mode",
    "mode_choice": "primary_mode",
    "days_per_week_on_site": "days_per_week_on_site",
    "days_on_site": "days_per_week_on_site",
    "onsite_days": "days_per_week_on_site",
    "one_way_distance_miles": "one_way_distance_miles",
    "distance": "one_way_distance_miles",
    "telework_days_per_week": "telework_days_per_week",
    "telework_days": "telework_days_per_week",
    "parking_utilization": "parking_utilization",
    "parking": "parking_utilization",
}

_BOOL_TRUE = {"true", "t", "yes", "y", "1"}
_BOOL_FALSE = {"false", "f", "no", "n", "0"}


@dataclass
class ValidationResult:
    """Container describing the outcome for a single CSV row."""

    row: Optional["SurveyRow"]
    errors: List[str]
    warnings: List[str]
    raw: Dict[str, Any]


class SurveyRow(BaseModel):
    """Validated representation of a survey row."""

    respondent_id: Optional[str] = None
    survey_date: date
    home_zip: str = Field(..., min_length=3, max_length=10)
    work_zip: Optional[str] = Field(default=None, min_length=3, max_length=10)
    primary_mode: CommuteMode
    days_per_week_on_site: int = Field(..., ge=0, le=7)
    one_way_distance_miles: Optional[float] = Field(default=None, ge=0)
    telework_days_per_week: int = Field(default=0, ge=0, le=7)
    parking_utilization: Optional[bool] = None

    class Config:
        anystr_strip_whitespace = True
        allow_mutation = True
        extra = "allow"

    @validator("home_zip", "work_zip", pre=True)
    def _clean_zip(cls, value: Any) -> Optional[str]:  # noqa: D401
        """Normalise ZIP inputs to stripped strings."""

        if value is None:
            return None
        value_str = str(value).strip()
        return value_str or None

    @validator("primary_mode", pre=True)
    def _ensure_mode(cls, value: Any) -> CommuteMode:
        if isinstance(value, CommuteMode):
            return value
        if value is None:
            raise ValueError("Primary mode is required")
        try:
            return CommuteMode(str(value))
        except ValueError as exc:  # pragma: no cover - guarded by normaliser
            raise ValueError(f"Unsupported commute mode '{value}'") from exc

    @validator("one_way_distance_miles", pre=True)
    def _parse_distance(cls, value: Any) -> Optional[float]:
        if value in (None, "", "NA", "na"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Distance must be numeric") from exc

    @validator("parking_utilization", pre=True)
    def _parse_bool(cls, value: Any) -> Optional[bool]:
        if value in (None, "", "NA", "na"):
            return None
        if isinstance(value, bool):
            return value
        value_lower = str(value).strip().lower()
        if value_lower in _BOOL_TRUE:
            return True
        if value_lower in _BOOL_FALSE:
            return False
        raise ValueError("Parking utilisation must be boolean")


class SurveyValidator:
    """Validate and normalise raw CSV input rows."""

    def __init__(self, header_aliases: Optional[Dict[str, str]] = None) -> None:
        self._header_aliases = {**_HEADER_ALIASES, **(header_aliases or {})}

    def validate(self, raw_row: Dict[str, Any]) -> ValidationResult:
        """Validate a raw CSV row, returning structured data and warnings."""

        normalised_row, rewrite_warnings = self._normalise_headers(raw_row)
        warnings: List[str] = list(rewrite_warnings)

        mode_value = normalised_row.get("primary_mode")
        if mode_value is not None:
            canonical_mode, mode_warning = self._normalise_mode(mode_value)
            normalised_row["primary_mode"] = canonical_mode
            if mode_warning:
                warnings.append(mode_warning)

        try:
            parsed = SurveyRow(**normalised_row)
        except ValidationError as exc:
            return ValidationResult(row=None, errors=_flatten_errors(exc.errors()), warnings=warnings, raw=dict(raw_row))

        if parsed.telework_days_per_week > parsed.days_per_week_on_site:
            warnings.append(
                "Telework days exceed on-site days; using on-site days as upper bound for telework.")
            parsed.telework_days_per_week = parsed.days_per_week_on_site

        return ValidationResult(row=parsed, errors=[], warnings=warnings, raw=normalised_row)

    def _normalise_headers(self, raw_row: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
        cleaned: Dict[str, Any] = {}
        warnings: List[str] = []
        for key, value in raw_row.items():
            if key is None:
                continue
            canonical = self._canonical_key(key)
            if canonical is None:
                cleaned[key] = value
                continue
            cleaned[canonical] = value
            if canonical != key:
                warnings.append(f"Column '{key}' mapped to '{canonical}'")

        return cleaned, warnings

    def _canonical_key(self, key: str) -> Optional[str]:
        normalised = key.strip().lower().replace(" ", "_").replace("-", "_")
        return self._header_aliases.get(normalised, normalised if normalised in SurveyRow.__fields__ else normalised)

    def _normalise_mode(self, value: Any) -> Tuple[str, Optional[str]]:
        if value is None:
            return CommuteMode.OTHER.value, "Primary mode missing; defaulting to 'other'."
        candidate = str(value).strip().lower()
        candidate = candidate.replace("-", " ").replace("/", " ").replace("_", " ")
        candidate = " ".join(candidate.split())
        for canonical, aliases in _MODE_ALIASES.items():
            if candidate == canonical or candidate in aliases:
                return canonical, None
        return CommuteMode.OTHER.value, f"Unrecognised mode '{value}' mapped to 'other'."


def _flatten_errors(errors: Iterable[Dict[str, Any]]) -> List[str]:
    messages: List[str] = []
    for error in errors:
        location = " -> ".join(str(item) for item in error.get("loc", []))
        msg = error.get("msg", "Invalid value")
        if location:
            messages.append(f"{location}: {msg}")
        else:
            messages.append(str(msg))
    return messages
