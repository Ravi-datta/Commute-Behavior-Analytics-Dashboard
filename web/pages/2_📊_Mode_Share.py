"""Mode share analytics visualisations."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from components.ui_helpers import api_request, load_sample_dataframe, render_metrics

DEFAULT_RANGE_DAYS = 30


def _compute_fallback_mode_share(start_date: date, end_date: date) -> Optional[Dict[str, object]]:
    """Generate mode share analytics from bundled sample data."""

    df = load_sample_dataframe("data/samples/commute_survey_sample.csv").copy()
    if df.empty:
        return None

    df["survey_date"] = pd.to_datetime(df["survey_date"], errors="coerce")
    df = df.dropna(subset=["survey_date", "primary_mode"])
    mask = (df["survey_date"].dt.date >= start_date) & (df["survey_date"].dt.date <= end_date)
    df = df.loc[mask]
    if df.empty:
        return None

    mode_counts = df["primary_mode"].value_counts()
    mode_share = mode_counts / mode_counts.sum()

    daily_counts = (
        df.groupby([df["survey_date"].dt.date, "primary_mode"])  # type: ignore[arg-type]
        .size()
        .reset_index(name="responses")
    )
    daily_totals = daily_counts.groupby("survey_date")["responses"].transform("sum")
    daily_counts["share"] = (daily_counts["responses"] / daily_totals).fillna(0)

    daily_pivot = daily_counts.pivot(index="survey_date", columns="primary_mode", values="share").fillna(0)
    daily_pivot = daily_pivot.sort_index()

    daily_payload = []
    for current_date, row in daily_pivot.iterrows():
        payload = {"date": date.fromisoformat(str(current_date)).isoformat()}
        payload.update({str(mode): float(value) for mode, value in row.items()})
        daily_payload.append(payload)

    return {
        "daily": daily_payload,
        "summary": {
            "mode_share": mode_share.to_dict(),
            "counts": mode_counts.to_dict(),
            "total_responses": int(mode_counts.sum()),
        },
    }


def _normalise_mode_name(mode: str) -> str:
    return mode.replace("_", " ").title()


st.title("Mode Share Analytics")
st.markdown(
    "Explore daily commute mode share trends and compare shifts over time. "
    "Select a date range along with optional client and project filters."
)

if "mode_share_filters" not in st.session_state:
    st.session_state.mode_share_filters = {
        "client": "",
        "project": "",
        "start": date.today() - timedelta(days=DEFAULT_RANGE_DAYS),
        "end": date.today(),
    }

with st.form("mode-share-filters"):
    col_a, col_b = st.columns(2)
    with col_a:
        client_filter = st.text_input("Client (optional)", value=st.session_state.mode_share_filters["client"])
    with col_b:
        project_filter = st.text_input("Project (optional)", value=st.session_state.mode_share_filters["project"])

    start_default = st.session_state.mode_share_filters["start"]
    end_default = st.session_state.mode_share_filters["end"]
    start_date = st.date_input("From", value=start_default, format="YYYY-MM-DD")
    end_date = st.date_input("To", value=end_default, format="YYYY-MM-DD")

    submitted = st.form_submit_button("Apply Filters", use_container_width=True)

if submitted:
    st.session_state.mode_share_filters = {
        "client": client_filter,
        "project": project_filter,
        "start": start_date,
        "end": end_date,
    }

filters = st.session_state.mode_share_filters
params: Dict[str, str] = {
    "from": filters["start"].isoformat(),
    "to": filters["end"].isoformat(),
}
if filters["client"]:
    params["client"] = filters["client"]
if filters["project"]:
    params["project"] = filters["project"]

api_payload = api_request("GET", "analytics/mode-share", params=params)
source_label = "API"

if not api_payload or not api_payload.get("daily"):
    api_payload = _compute_fallback_mode_share(filters["start"], filters["end"])
    source_label = "sample data"

if not api_payload or not api_payload.get("daily"):
    st.info("No mode share data available for the selected parameters.")
    st.stop()

if source_label != "API":
    st.caption(f"Showing results derived from {source_label}.")

daily_df = pd.DataFrame(api_payload["daily"])
daily_df["date"] = pd.to_datetime(daily_df["date"], errors="coerce")
daily_df = daily_df.dropna(subset=["date"])
value_columns = [column for column in daily_df.columns if column not in {"date", "total_responses"}]

if daily_df.empty or not value_columns:
    st.info("Daily mode share data is empty after filtering.")
    st.stop()

summary = api_payload.get("summary", {})
if summary:
    metrics = {
        "Total responses": summary.get("total_responses", 0),
        "Tracked modes": len(summary.get("mode_share", {})),
    }
    render_metrics(metrics)

long_df = daily_df.melt(id_vars="date", value_vars=value_columns, var_name="mode", value_name="share")
long_df["mode"] = long_df["mode"].astype(str).apply(_normalise_mode_name)

area_chart = px.area(
    long_df,
    x="date",
    y="share",
    color="mode",
    line_group="mode",
    title="Daily mode share",
)
area_chart.update_layout(yaxis_tickformat=".0%")
st.plotly_chart(area_chart, use_container_width=True)

mode_share = summary.get("mode_share") if summary else None
if mode_share:
    pie_df = pd.DataFrame(
        {
            "mode": [_normalise_mode_name(mode) for mode in mode_share.keys()],
            "share_percent": [round(float(value) * 100, 2) for value in mode_share.values()],
            "responses": [int(summary.get("counts", {}).get(mode, 0)) for mode in mode_share.keys()],
        }
    )
    pie_chart = px.pie(pie_df, names="mode", values="share_percent", title="Mode share distribution (% of responses)")
    st.plotly_chart(pie_chart, use_container_width=True)
    st.dataframe(pie_df.rename(columns={"mode": "Mode", "share_percent": "Share (%)", "responses": "Responses"}), use_container_width=True)

if len(daily_df) >= 2:
    latest = daily_df.iloc[-1][value_columns]
    previous = daily_df.iloc[-2][value_columns]
    deltas = (latest - previous) * 100
    delta_df = pd.DataFrame(
        {
            "Mode": [_normalise_mode_name(mode) for mode in deltas.index],
            "Change (percentage points)": deltas.round(2).values,
        }
    ).sort_values(by="Change (percentage points)", ascending=False)
    st.subheader("Change since previous period")
    st.dataframe(delta_df, use_container_width=True)
else:
    st.caption("Not enough data points to calculate period-over-period changes.")

st.subheader("Daily dataset")
st.dataframe(daily_df.set_index("date"), use_container_width=True)
