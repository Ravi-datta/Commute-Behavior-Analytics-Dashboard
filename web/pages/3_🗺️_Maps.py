"""Geospatial visualisations for commute survey data."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from components.ui_helpers import api_request, load_sample_dataframe

DEFAULT_RANGE_DAYS = 90


def _fetch_zip_breakdown(start_date: date, end_date: date) -> Optional[pd.DataFrame]:
    """Attempt to retrieve aggregated statistics from the API."""

    params = {
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "aggregate": "zip",
    }
    payload = api_request("GET", "analytics/mode-share", params=params)
    if not payload or "zip_breakdown" not in payload:
        return None

    return pd.DataFrame(payload["zip_breakdown"])


def _fallback_zip_breakdown(start_date: date, end_date: date) -> Optional[pd.DataFrame]:
    """Compute ZIP-level statistics using bundled sample data."""

    survey_df = load_sample_dataframe("data/samples/commute_survey_sample.csv").copy()
    centroids_df = load_sample_dataframe("data/samples/zip_centroids.csv").copy()

    if survey_df.empty or centroids_df.empty:
        return None

    survey_df["survey_date"] = pd.to_datetime(survey_df["survey_date"], errors="coerce")
    survey_df["one_way_distance_miles"] = pd.to_numeric(survey_df["one_way_distance_miles"], errors="coerce")

    survey_df = survey_df.dropna(subset=["survey_date", "home_zip"])
    mask = (survey_df["survey_date"].dt.date >= start_date) & (survey_df["survey_date"].dt.date <= end_date)
    survey_df = survey_df.loc[mask]

    if survey_df.empty:
        return None

    aggregation = (
        survey_df.groupby("home_zip")
        .agg(
            responses=("respondent_id", "count"),
            avg_distance=("one_way_distance_miles", "mean"),
        )
        .reset_index()
    )

    centroids_df.rename(columns={"ZIP": "home_zip", "zip": "home_zip"}, inplace=True)  # support either header style
    if "home_zip" not in centroids_df.columns:
        return None

    centroids_df["lat"] = pd.to_numeric(centroids_df.get("lat"), errors="coerce")
    centroids_df["lon"] = pd.to_numeric(centroids_df.get("lon"), errors="coerce")

    merged = aggregation.merge(centroids_df[["home_zip", "lat", "lon"]], on="home_zip", how="left")
    merged = merged.dropna(subset=["lat", "lon"])

    if merged.empty:
        return None

    merged["avg_distance"] = merged["avg_distance"].fillna(0)
    merged.rename(columns={"home_zip": "zip"}, inplace=True)

    return merged


st.title("Commute Geography")
st.markdown("Visualise respondent distribution by home ZIP code and the average commute distance.")

if "maps_filters" not in st.session_state:
    st.session_state.maps_filters = {
        "start": date.today() - timedelta(days=DEFAULT_RANGE_DAYS),
        "end": date.today(),
        "min_responses": 5,
    }

with st.form("map_filters"):
    start_default = st.session_state.maps_filters["start"]
    end_default = st.session_state.maps_filters["end"]
    col_a, col_b = st.columns(2)
    with col_a:
        start_date = st.date_input("From", value=start_default, format="YYYY-MM-DD")
    with col_b:
        end_date = st.date_input("To", value=end_default, format="YYYY-MM-DD")

    min_responses = st.slider("Minimum responses per ZIP", min_value=1, max_value=50, value=st.session_state.maps_filters["min_responses"])
    filters_submitted = st.form_submit_button("Update Map", use_container_width=True)

if filters_submitted:
    st.session_state.maps_filters = {
        "start": start_date,
        "end": end_date,
        "min_responses": min_responses,
    }

filters = st.session_state.maps_filters
zip_df = _fetch_zip_breakdown(filters["start"], filters["end"])
source_label = "API"

if zip_df is None or zip_df.empty:
    zip_df = _fallback_zip_breakdown(filters["start"], filters["end"])
    source_label = "sample data"

if zip_df is None or zip_df.empty:
    st.info("No ZIP-level data available for the selected period.")
    st.stop()

zip_df = zip_df.copy()
if "responses" in zip_df.columns:
    zip_df = zip_df[zip_df["responses"] >= filters["min_responses"]]

if zip_df.empty:
    st.info("No ZIP codes meet the minimum response threshold.")
    st.stop()

if source_label != "API":
    st.caption(f"Map rendered from {source_label}.")

zip_df["avg_distance"] = zip_df["avg_distance"].fillna(0)
zip_df["responses"] = zip_df["responses"].astype(int)
zip_df.sort_values(by="responses", ascending=False, inplace=True)

fig = px.scatter_geo(
    zip_df,
    lat="lat",
    lon="lon",
    size="responses",
    color="avg_distance",
    hover_name="zip",
    hover_data={"responses": True, "avg_distance": ":.2f"},
    color_continuous_scale="Viridis",
    title="Respondent home ZIP distribution",
)
fig.update_layout(geo=dict(scope="north america"))
st.plotly_chart(fig, use_container_width=True)

st.subheader("ZIP breakdown")
st.dataframe(
    zip_df.rename(columns={"zip": "ZIP", "responses": "Responses", "avg_distance": "Avg distance (mi)"}),
    use_container_width=True,
)
