"""Reusable helper utilities for Streamlit components."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import pandas as pd
import requests
import streamlit as st
from requests import Response

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_API_BASE = os.getenv("COMMUTE_API_URL", "http://localhost:8000/api/v1").rstrip("/")
SESSION_API_BASE_KEY = "api_base_url"


def get_api_base_url() -> str:
    """Return the cached API base URL, initialising from environment if needed."""

    if SESSION_API_BASE_KEY not in st.session_state:
        st.session_state[SESSION_API_BASE_KEY] = DEFAULT_API_BASE
    return st.session_state[SESSION_API_BASE_KEY]


def set_api_base_url(url: str) -> None:
    """Allow runtime updates to the API base URL."""

    st.session_state[SESSION_API_BASE_KEY] = url.rstrip("/")


def api_request(
    method: str,
    endpoint: str,
    *,
    expected_status: Iterable[int] | None = None,
    **kwargs: Any,
) -> Optional[Any]:
    """Send an HTTP request to the FastAPI service and return parsed content.

    Any errors are surfaced to the Streamlit UI and ``None`` is returned so that
    callers can handle fallbacks without crashing the page.
    """

    allowed_status = tuple(expected_status or (200, 201, 202))
    base_url = get_api_base_url()
    url = f"{base_url}/{endpoint.lstrip('/')}"

    try:
        response = requests.request(method=method.upper(), url=url, timeout=30, **kwargs)
    except requests.RequestException as exc:  # pragma: no cover - UI feedback
        st.error(f"Unable to reach API at {url}: {exc}")
        return None

    if response.status_code not in allowed_status:
        detail = _extract_error_detail(response)
        st.error(f"API request failed ({response.status_code}): {detail}")
        return None

    content_type = response.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            return response.json()
        except ValueError:
            st.error("API returned malformed JSON data.")
            return None

    return response.content


def _extract_error_detail(response: Response) -> str:
    """Best-effort extraction of detail information from an HTTP response."""

    try:
        payload = response.json()
    except ValueError:
        return response.text

    detail = payload.get("detail")
    if isinstance(detail, list):
        return "; ".join(str(item) for item in detail)
    if isinstance(detail, dict):
        return json.dumps(detail)
    if detail:
        return str(detail)
    return json.dumps(payload)


@st.cache_data(show_spinner=False)
def load_sample_dataframe(relative_path: str) -> pd.DataFrame:
    """Load a CSV relative to the repository root for fallback visualisations."""

    csv_path = (ROOT_DIR / relative_path).resolve()
    if not csv_path.exists():
        st.warning(f"Sample data not found: {csv_path}")  # pragma: no cover - UI feedback
        return pd.DataFrame()

    try:
        return pd.read_csv(csv_path)
    except Exception as exc:  # pragma: no cover - UI feedback
        st.error(f"Unable to read sample data {csv_path}: {exc}")
        return pd.DataFrame()


def render_warnings(messages: Iterable[str]) -> None:
    """Display warning messages in the Streamlit UI."""

    for message in messages:
        if message:
            st.warning(message)


def render_metrics(metrics: Dict[str, Any]) -> None:
    """Render a dictionary of metrics using Streamlit columns."""

    if not metrics:
        return

    columns = st.columns(len(metrics))
    for column, (label, value) in zip(columns, metrics.items()):
        with column:
            st.metric(label=label, value=value)
