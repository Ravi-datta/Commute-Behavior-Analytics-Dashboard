"""Carbon impact analytics and what-if modelling."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from components.ui_helpers import api_request, load_sample_dataframe, render_metrics

DEFAULT_RANGE_DAYS = 30
EMISSION_FACTORS = {
    "drive_alone": 0.404,
    "carpool": 0.404 / 2,
    "transit": 0.15,
    "bike": 0.0,
    "walk": 0.0,
    "telework": 0.0,
    "other": 0.25,
}


def _fetch_carbon_payload(start_date: date, end_date: date, client: str, project: str) -> Optional[Dict[str, object]]:
    params: Dict[str, str] = {
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
    }
    if client:
        params["client"] = client
    if project:
        params["project"] = project

    payload = api_request("GET", "analytics/carbon", params=params)
    if payload and payload.get("per_mode"):
        return payload
    return None


def _fallback_carbon_payload(start_date: date, end_date: date) -> Optional[Dict[str, object]]:
    survey_df = load_sample_dataframe("data/samples/commute_survey_sample.csv").copy()
    if survey_df.empty:
        return None

    survey_df["survey_date"] = pd.to_datetime(survey_df["survey_date"], errors="coerce")
    survey_df["one_way_distance_miles"] = pd.to_numeric(survey_df["one_way_distance_miles"], errors="coerce")
    survey_df["days_per_week_on_site"] = pd.to_numeric(survey_df["days_per_week_on_site"], errors="coerce")

    survey_df = survey_df.dropna(subset=["survey_date", "primary_mode"])
    mask = (survey_df["survey_date"].dt.date >= start_date) & (survey_df["survey_date"].dt.date <= end_date)
    survey_df = survey_df.loc[mask]

    if survey_df.empty:
        return None

    aggregation = (
        survey_df.groupby("primary_mode")
        .agg(
            responses=("respondent_id", "count"),
            avg_distance=("one_way_distance_miles", "mean"),
            avg_days=("days_per_week_on_site", "mean"),
        )
        .reset_index()
    )

    aggregation["avg_distance"] = aggregation["avg_distance"].fillna(0)
    aggregation["avg_days"] = aggregation["avg_days"].fillna(0)

    aggregation["weekly_emissions"] = aggregation.apply(
        lambda row: row["responses"]
        * row["avg_distance"]
        * 2
        * row["avg_days"]
        * EMISSION_FACTORS.get(row["primary_mode"], 0.0),
        axis=1,
    )

    total = float(aggregation["weekly_emissions"].sum())
    per_mode = [
        {
            "mode": row["primary_mode"],
            "weekly_emissions": float(row["weekly_emissions"]),
            "responses": int(row["responses"]),
            "avg_distance": float(row["avg_distance"]),
            "avg_days": float(row["avg_days"]),
        }
        for _, row in aggregation.iterrows()
    ]

    return {"total_weekly_emissions": total, "per_mode": per_mode}


def _per_mode_to_dataframe(per_mode_data: list[Dict[str, object]]) -> pd.DataFrame:
    records = []
    for record in per_mode_data:
        mode = str(record.get("mode") or record.get("primary_mode") or "unknown")
        weekly = float(record.get("weekly_emissions") or record.get("weekly_co2_kg") or 0.0)
        responses = float(record.get("responses") or record.get("count") or 0.0)
        avg_distance = float(record.get("avg_distance") or record.get("avg_distance_miles") or 0.0)
        avg_days = float(record.get("avg_days") or record.get("avg_days_on_site") or record.get("avg_days_per_week") or 0.0)
        records.append(
            {
                "mode": mode,
                "weekly_emissions": weekly,
                "responses": responses,
                "avg_distance": avg_distance,
                "avg_days": avg_days,
            }
        )
    df = pd.DataFrame(records)
    if df.empty:
        return df

    df["mode_label"] = df["mode"].str.replace("_", " ").str.title()
    return df


def _apply_carpool_shift(per_mode_df: pd.DataFrame, shift_percent: float) -> pd.DataFrame:
    if per_mode_df.empty or shift_percent <= 0:
        return per_mode_df.copy()

    if "drive_alone" not in per_mode_df["mode"].values or "carpool" not in per_mode_df["mode"].values:
        return per_mode_df.copy()

    scenario = per_mode_df.set_index("mode").copy()
    drive = scenario.loc["drive_alone"]
    carpool = scenario.loc["carpool"]

    shift_count = drive["responses"] * (shift_percent / 100.0)
    scenario.at["drive_alone", "responses"] = max(drive["responses"] - shift_count, 0)
    scenario.at["carpool", "responses"] = carpool["responses"] + shift_count

    for mode in ("drive_alone", "carpool"):
        avg_distance = scenario.at[mode, "avg_distance"] or 0.0
        avg_days = scenario.at[mode, "avg_days"] or 0.0
        factor = EMISSION_FACTORS.get(mode, 0.0)
        scenario.at[mode, "weekly_emissions"] = scenario.at[mode, "responses"] * avg_distance * 2 * avg_days * factor

    scenario.reset_index(inplace=True)
    scenario["mode_label"] = scenario["mode"].str.replace("_", " ").str.title()
    return scenario


st.title("Carbon Impact")
st.markdown(
    "Review estimated weekly carbon emissions and model the effect of shifting a portion "
    "of drive-alone commuters to carpools."
)

if "carbon_filters" not in st.session_state:
    st.session_state.carbon_filters = {
        "client": "",
        "project": "",
        "start": date.today() - timedelta(days=DEFAULT_RANGE_DAYS),
        "end": date.today(),
    }

with st.form("carbon_filters"):
    col_a, col_b = st.columns(2)
    with col_a:
        client_val = st.text_input("Client (optional)", value=st.session_state.carbon_filters["client"])
    with col_b:
        project_val = st.text_input("Project (optional)", value=st.session_state.carbon_filters["project"])

    start_val = st.date_input("From", value=st.session_state.carbon_filters["start"], format="YYYY-MM-DD")
    end_val = st.date_input("To", value=st.session_state.carbon_filters["end"], format="YYYY-MM-DD")

    filters_submitted = st.form_submit_button("Update Analysis", use_container_width=True)

if filters_submitted:
    st.session_state.carbon_filters = {
        "client": client_val,
        "project": project_val,
        "start": start_val,
        "end": end_val,
    }

filters = st.session_state.carbon_filters

payload = _fetch_carbon_payload(filters["start"], filters["end"], filters["client"], filters["project"])
source_label = "API"

if payload is None:
    payload = _fallback_carbon_payload(filters["start"], filters["end"])
    source_label = "sample data"

if payload is None:
    st.info("No carbon data available for the selected parameters.")
    st.stop()

if source_label != "API":
    st.caption(f"Estimations generated from {source_label}.")

per_mode_df = _per_mode_to_dataframe(payload.get("per_mode", []))
if per_mode_df.empty:
    st.info("Per-mode breakdown is unavailable.")
    st.stop()

baseline_total = float(payload.get("total_weekly_emissions") or per_mode_df["weekly_emissions"].sum())
metrics = {
    "Weekly CO₂ (kg)": round(baseline_total, 2),
    "Tracked modes": per_mode_df.shape[0],
}
render_metrics(metrics)

carpool_shift = st.slider(
    "Increase carpool adoption (percentage of drive-alone commuters)",
    min_value=0,
    max_value=20,
    value=5,
    step=1,
)

scenario_df = _apply_carpool_shift(per_mode_df, float(carpool_shift))
scenario_total = float(scenario_df["weekly_emissions"].sum())

st.metric("Projected weekly CO₂ (kg)", round(scenario_total, 2), delta=round(scenario_total - baseline_total, 2))

comparison_df = per_mode_df.merge(
    scenario_df[["mode", "weekly_emissions"]],
    on="mode",
    how="left",
    suffixes=("_baseline", "_scenario"),
)
comparison_df["delta"] = comparison_df["weekly_emissions_scenario"] - comparison_df["weekly_emissions_baseline"]

bar_chart = px.bar(
    comparison_df,
    x="mode_label",
    y=["weekly_emissions_baseline", "weekly_emissions_scenario"],
    barmode="group",
    labels={"value": "Weekly CO₂ (kg)", "mode_label": "Mode"},
    title="Baseline vs scenario emissions",
)
st.plotly_chart(bar_chart, use_container_width=True)

st.subheader("Per-mode details")
formatted = comparison_df[[
    "mode_label",
    "responses",
    "weekly_emissions_baseline",
    "weekly_emissions_scenario",
    "delta",
]].rename(
    columns={
        "mode_label": "Mode",
        "responses": "Responses",
        "weekly_emissions_baseline": "Weekly CO₂ (baseline)",
        "weekly_emissions_scenario": "Weekly CO₂ (scenario)",
        "delta": "Delta",
    }
)
formatted[["Weekly CO₂ (baseline)", "Weekly CO₂ (scenario)", "Delta"]] = formatted[[
    "Weekly CO₂ (baseline)",
    "Weekly CO₂ (scenario)",
    "Delta",
]].applymap(lambda value: round(float(value), 2))
st.dataframe(formatted, use_container_width=True)
