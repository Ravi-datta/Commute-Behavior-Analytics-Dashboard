"""Tests for distance calculations."""

from __future__ import annotations

from app.services.distance import DistanceService


def test_compute_distance_uses_existing_value():
    """Existing distance should be respected without additional flags."""

    service = DistanceService({})
    result = service.compute_distance("20001", "20500", current_distance=12.5)
    assert result.distance_miles == 12.5
    assert result.flags == {}


def test_compute_distance_missing_work_zip_defaults_zero():
    """Missing work ZIP should yield zero distance and record a flag."""

    service = DistanceService({"20001": (38.9072, -77.0369)})
    result = service.compute_distance("20001", None, current_distance=None)
    assert result.distance_miles == 0.0
    assert result.flags["incomplete_work_zip"] is True


def test_compute_distance_with_centroids():
    """Distances should be calculated with provided centroid coordinates."""

    centroids = {
        "20001": (38.9072, -77.0369),  # Washington, DC
        "94105": (37.7900, -122.3900),  # San Francisco, CA
    }
    service = DistanceService(centroids)
    result = service.compute_distance("20001", "94105", current_distance=None)

    assert result.distance_miles is not None
    # Approximate haversine distance between DC and SF (~2445 miles)
    assert 2400 <= result.distance_miles <= 2500
    assert result.flags == {}
