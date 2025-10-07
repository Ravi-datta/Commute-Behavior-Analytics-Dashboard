"""Distance calculation helpers for commute analytics ETL."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ZipCentroid


@dataclass
class DistanceResult:
    """Output of a distance computation attempt."""

    distance_miles: Optional[float]
    flags: Dict[str, bool]


class DistanceService:
    """Provide distance calculations using ZIP centroid metadata."""

    def __init__(self, centroids: Mapping[str, Tuple[float, float]]) -> None:
        self._centroids: Dict[str, Tuple[float, float]] = {
            self._normalise_zip(key): value for key, value in centroids.items()
        }

    @classmethod
    def from_session(cls, session: Session) -> "DistanceService":
        """Load centroids from the database for fast lookup."""

        records = session.execute(select(ZipCentroid)).scalars()
        centroids = {
            record.zip_code: (float(record.lat), float(record.lon))
            for record in records
        }
        return cls(centroids)

    def compute_distance(
        self,
        home_zip: Optional[str],
        work_zip: Optional[str],
        current_distance: Optional[float],
    ) -> DistanceResult:
        """Compute a one-way distance in miles between two ZIP codes.

        Falls back to existing values when available and records flags describing
        any missing data scenarios encountered during the computation.
        """

        flags: Dict[str, bool] = {}
        if current_distance is not None and current_distance > 0:
            return DistanceResult(distance_miles=current_distance, flags=flags)

        home_key = self._normalise_zip(home_zip)
        work_key = self._normalise_zip(work_zip)

        if home_key is None:
            flags["missing_home_zip"] = True
            return DistanceResult(distance_miles=current_distance, flags=flags)

        if home_key not in self._centroids:
            flags["missing_home_centroid"] = True
            return DistanceResult(distance_miles=current_distance, flags=flags)

        if not work_key:
            flags["incomplete_work_zip"] = True
            return DistanceResult(distance_miles=0.0 if current_distance is None else current_distance, flags=flags)

        if work_key not in self._centroids:
            flags["missing_work_centroid"] = True
            return DistanceResult(distance_miles=current_distance, flags=flags)

        if home_key == work_key:
            return DistanceResult(distance_miles=0.0, flags=flags)

        home_lat, home_lon = self._centroids[home_key]
        work_lat, work_lon = self._centroids[work_key]
        computed = _haversine_miles(home_lat, home_lon, work_lat, work_lon)
        return DistanceResult(distance_miles=computed, flags=flags)

    @staticmethod
    def _normalise_zip(zip_code: Optional[str]) -> Optional[str]:
        if zip_code is None:
            return None
        z = str(zip_code).strip()
        return z or None


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute the great-circle distance between two points in miles."""

    radius_km = 6371.0
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)

    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    distance_km = radius_km * c
    distance_miles = distance_km * 0.621371
    return round(distance_miles, 2)

