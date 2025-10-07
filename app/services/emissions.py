"""Emissions calculations for commute analytics."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Mapping

from app.db.models import CommuteMode

DEFAULT_EMISSION_FACTORS: Mapping[CommuteMode, float] = {
    CommuteMode.DRIVE_ALONE: 0.404,  # kg CO2e per mile
    CommuteMode.CARPOOL: 0.404 / 2.0,
    CommuteMode.TRANSIT: 0.15,
    CommuteMode.BIKE: 0.0,
    CommuteMode.WALK: 0.0,
    CommuteMode.TELEWORK: 0.0,
    CommuteMode.OTHER: 0.25,
}


@dataclass
class EmissionResult:
    """Container for computed emission values."""

    weekly_kg: float


class EmissionsCalculator:
    """Calculate commute-related greenhouse gas emissions."""

    def __init__(self, factors: Mapping[CommuteMode, float] | None = None) -> None:
        self._factors: Dict[CommuteMode, float] = dict(DEFAULT_EMISSION_FACTORS)
        if factors:
            self._factors.update(factors)

    def weekly_emissions(
        self,
        mode: CommuteMode,
        *,
        distance_miles: float = 0.0,
        days_per_week_on_site: int = 0,
        telework_days_per_week: int = 0,
    ) -> EmissionResult:
        """Compute weekly CO₂ emissions for a commuter."""

        factor = self._factors.get(mode, self._factors[CommuteMode.OTHER])
        effective_days = max(days_per_week_on_site - telework_days_per_week, 0)
        distance = max(distance_miles, 0.0)
        emissions = distance * 2 * effective_days * factor
        rounded = float(
            Decimal(emissions).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
        return EmissionResult(weekly_kg=rounded)
