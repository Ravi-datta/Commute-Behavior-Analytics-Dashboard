"""Tests for emissions calculations."""

from __future__ import annotations

from app.db.models import CommuteMode
from app.services.emissions import EmissionsCalculator


def test_emissions_drive_alone_weekly_value():
    """Drive-alone commuters should calculate weekly emissions using round-trip miles."""

    calculator = EmissionsCalculator()
    result = calculator.weekly_emissions(
        CommuteMode.DRIVE_ALONE,
        distance_miles=15.0,
        days_per_week_on_site=4,
        telework_days_per_week=1,
    )

    # Effective on-site days = 3, round-trip distance = 30 miles
    expected = round(30 * 3 * 0.404, 2)
    assert result.weekly_kg == expected


def test_emissions_custom_factor_override():
    """Custom emission factors should be applied when provided."""

    calculator = EmissionsCalculator(factors={CommuteMode.CARPOOL: 0.1})
    result = calculator.weekly_emissions(
        CommuteMode.CARPOOL,
        distance_miles=10,
        days_per_week_on_site=5,
        telework_days_per_week=0,
    )

    assert result.weekly_kg == round(20 * 5 * 0.1, 2)


def test_emissions_negative_inputs_clamped():
    """Negative inputs should not result in negative emissions."""

    calculator = EmissionsCalculator()
    result = calculator.weekly_emissions(
        CommuteMode.BIKE,
        distance_miles=-5,
        days_per_week_on_site=-2,
        telework_days_per_week=-1,
    )

    assert result.weekly_kg == 0.0
