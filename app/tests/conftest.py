"""Pytest fixtures for the application."""

from __future__ import annotations

from typing import Generator

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.session import get_db


@pytest.fixture(name="client")
def client_fixture() -> Generator[TestClient, None, None]:
    """Yield a FastAPI test client with the database dependency overridden."""

    def _override_get_db() -> Generator[None, None, None]:
        yield None

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
