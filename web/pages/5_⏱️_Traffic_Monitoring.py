"""Traffic monitoring ingestion and correlation visualisations."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from components.ui_helpers import api_request, load_sample_dataframe, render_metrics

DEFAULT_RANGE_DAYS = 14
CORRELATION_WINDOW_DAYS = 7


def _prepare_sample_traffic() -> pd.DataFrame:
    df = load_sample_dataframe("data/samples/traffic_monitoring_sample.csv").copy()
    if df.empty:
        return df

    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    df["avg_speed_mph"] = pd.to_numeric(df.get("avg_speed_mph"), errors="coerce")
    df = df.dropna(subset=["timestamp", "volume", "corridor"])
    return df


def _fallback_peak_analysis(corridor: str, start_date: date, end_date: date) -> Optional[Dict[str, object]]:
    df = _prepare_sample_traffic()
    if df.empty:
        return None

    df = df[(df["corridor"] == corridor) & (df["timestamp"].dt.date >= start_date) & (df["timestamp"].dt.date <= end_date)]
    if df.empty:
        return None

    am_peak_df = df[(df["timestamp"].dt.hour >= 6) & (df["timestamp"].dt.hour <= 10)]
    pm_peak_df = df[(df["timestamp"].dt.hour >= 15) & (df["timestamp"].dt.hour <= 19)]

    def _peak_row(frame: pd.DataFrame) -> Dict[str, object]:
        if frame.empty:
            return {"timestamp": None, "volume": None, "avg_speed_mph": None}
        peak_row = frame.loc[frame["volume"].idxmax()]
        return {
            "timestamp": peak_row["timestamp"].isoformat(),
            "volume": int(peak_row["volume"]),
            "avg_speed_mph": float(peak_row.get("avg_speed_mph") or 0),
        }

    return {
        "corridor": corridor,
        "am_peak": _peak_row(am_peak_df),
        "pm_peak": _peak_row(pm_peak_df),
        "p85_speed": float(df["avg_speed_mph"].dropna().quantile(0.85)) if df["avg_speed_mph"].notna().any() else None,
        "average_volume": float(df["volume"].mean()),
        "timeseries": df.sort_values("timestamp").to_dict(orient="records"),
    }


def _fallback_correlation(corridor: str, window_days: int) -> Optional[Dict[str, object]]:
    traffic_df = _prepare_sample_traffic()
    survey_df = load_sample_dataframe("data/samples/commute_survey_sample.csv").copy()

    if traffic_df.empty or survey_df.empty:
        return None

    traffic_df = traffic_df[traffic_df["corridor"] == corridor]
    if traffic_df.empty:
        return None

    traffic_df["date"] = traffic_df["timestamp"].dt.date
    traffic_daily = traffic_df.groupby("date")["volume"].mean().reset_index()

    survey_df["survey_date"] = pd.to_datetime(survey_df["survey_date"], errors="coerce")
    survey_df = survey_df.dropna(subset=["survey_date", "primary_mode"])
    survey_df["survey_date"] = survey_df["survey_date"].dt.date

    drive_share = (
        survey_df.assign(is_drive=lambda frame: frame["primary_mode"].eq("drive_alone"))
        .groupby("survey_date")
        .agg(responses=("respondent_id", "count"), drive_count=("is_drive", "sum"))
        .reset_index()
    )
    drive_share["drive_alone_share"] = drive_share.apply(
        lambda row: (row["drive_count"] / row["responses"]) if row["responses"] else 0,
        axis=1,
    )

    merged = traffic_daily.merge(drive_share[["survey_date", "drive_alone_share"]], left_on="date", right_on="survey_date", how="inner")
    if merged.empty:
        return None

    merged["date"] = pd.to_datetime(merged["date"])
    cutoff = merged["date"].max() - timedelta(days=window_days - 1)
    merged = merged[merged["date"] >= cutoff]

    if len(merged) < 2:
        return None

    pearson = merged["volume"].corr(merged["drive_alone_share"], method="pearson")
    spearman = merged["volume"].corr(merged["drive_alone_share"], method="spearman")

    return {
        "corridor": corridor,
        "pearson": float(pearson) if pd.notna(pearson) else None,
        "spearman": float(spearman) if pd.notna(spearman) else None,
        "records": [
            {
                "date": record["date"].date().isoformat(),
                "volume": float(record["volume"]),
                "drive_alone_share": float(record["drive_alone_share"]),
            }
            for _, record in merged.iterrows()
        ],
    }


def _fetch_peak_analysis(corridor: str, start_date: date, end_date: date) -> Optional[Dict[str, object]]:
    params = {
        "corridor": corridor,
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
    }
    payload = api_request("GET", "traffic/peaks", params=params)
    if payload and payload.get("corridor"):
        return payload
    return None


def _fetch_correlation(corridor: str) -> Optional[Dict[str, object]]:
    params = {
        "corridor": corridor,
        "window": f"{CORRELATION_WINDOW_DAYS}d",
    }
    payload = api_request("GET", "correlate/traffic-vs-mode", params=params)
    if payload and payload.get("corridor"):
        return payload
    return None


st.title("Traffic Monitoring")
st.markdown("Upload traffic sensor data and explore peak hour trends.")

if "traffic_upload_summary" not in st.session_state:
    st.session_state.traffic_upload_summary = None

st.subheader("Upload traffic CSV")
with st.form("traffic-upload-form", clear_on_submit=False):
    traffic_file = st.file_uploader("CSV file", type=["csv"], accept_multiple_files=False)
    upload_submitted = st.form_submit_button("Upload", use_container_width=True)

    if upload_submitted:
        if traffic_file is None:
            st.warning("Please select a CSV file before uploading.")
        else:
            files = {"file": (traffic_file.name, traffic_file.getvalue(), traffic_file.type or "text/csv")}
            response = api_request(
                "POST",
                "traffic/upload-csv",
                files=files,
                expected_status=(202,),
            )
            if response is not None:
                st.session_state.traffic_upload_summary = response

summary = st.session_state.traffic_upload_summary
if summary is not None:
    st.success("Traffic dataset submitted to the API.")
    metrics = {
        "Inserted": summary.get("inserted", 0),
        "Updated": summary.get("updated", 0),
        "Invalid": summary.get("invalid", 0),
    }
    render_metrics(metrics)

st.subheader("Peak analysis")

if "traffic_filters" not in st.session_state:
    sample_df = _prepare_sample_traffic()
    default_corridor = sample_df["corridor"].iloc[0] if not sample_df.empty else ""
    st.session_state.traffic_filters = {
        "corridor": default_corridor,
        "start": date.today() - timedelta(days=DEFAULT_RANGE_DAYS),
        "end": date.today(),
    }

sample_df = _prepare_sample_traffic()
sample_corridors = sorted(sample_df["corridor"].unique()) if not sample_df.empty else []

with st.form("traffic-filters"):
    corridor_value = st.selectbox(
        "Corridor",
        options=sample_corridors or [st.session_state.traffic_filters["corridor"]],
    )
    start_value = st.date_input("From", value=st.session_state.traffic_filters["start"], format="YYYY-MM-DD")
    end_value = st.date_input("To", value=st.session_state.traffic_filters["end"], format="YYYY-MM-DD")
    filter_submitted = st.form_submit_button("Analyze", use_container_width=True)

if filter_submitted:
    st.session_state.traffic_filters = {
        "corridor": corridor_value,
        "start": start_value,
        "end": end_value,
    }

filters = st.session_state.traffic_filters
analysis = _fetch_peak_analysis(filters["corridor"], filters["start"], filters["end"])
source_label = "API"

if analysis is None:
    analysis = _fallback_peak_analysis(filters["corridor"], filters["start"], filters["end"])
    source_label = "sample data"

if analysis is None:
    st.info("No traffic data available for the selected parameters.")
    st.stop()

if source_label != "API":
    st.caption(f"Analysis generated from {source_label}.")

metrics = {
    "Average volume": round(float(analysis.get("average_volume", 0)), 2),
}
if analysis.get("p85_speed") is not None:
    metrics["85th percentile speed (mph)"] = round(float(analysis["p85_speed"]), 2)
render_metrics(metrics)

peaks = analysis.get("am_peak"), analysis.get("pm_peak")
columns = st.columns(2)
for column, peak, label in zip(columns, peaks, ["AM peak", "PM peak"]):
    with column:
        if peak and peak.get("timestamp"):
            st.metric(label, f"{peak.get('volume', 'N/A')} veh", delta=f"Speed {peak.get('avg_speed_mph', 'N/A')} mph")
        else:
            st.caption(f"No {label.lower()} identified in the selected window.")

series = analysis.get("timeseries", [])
if series:
    ts_df = pd.DataFrame(series)
    ts_df["timestamp"] = pd.to_datetime(ts_df["timestamp"], errors="coerce")
    ts_df = ts_df.dropna(subset=["timestamp"])
    volume_chart = px.line(ts_df, x="timestamp", y="volume", title="Traffic volume over time")
    st.plotly_chart(volume_chart, use_container_width=True)
    if "avg_speed_mph" in ts_df.columns:
        speed_chart = px.line(ts_df, x="timestamp", y="avg_speed_mph", title="Average speed over time")
        st.plotly_chart(speed_chart, use_container_width=True)
    st.dataframe(ts_df, use_container_width=True)
else:
    st.caption("Timeseries data unavailable for visualisation.")

st.subheader("Drive-alone correlation")
correlation = _fetch_correlation(filters["corridor"])
correlation_source = "API"

if correlation is None:
    correlation = _fallback_correlation(filters["corridor"], CORRELATION_WINDOW_DAYS)
    correlation_source = "sample data"

if correlation is None:
    st.caption("Correlation metrics will appear once overlapping survey data is available.")
else:
    if correlation_source != "API":
        st.caption(f"Correlation derived from {correlation_source}.")
    metrics = {
        "Pearson": round(correlation.get("pearson", 0), 3) if correlation.get("pearson") is not None else "N/A",
        "Spearman": round(correlation.get("spearman", 0), 3) if correlation.get("spearman") is not None else "N/A",
    }
    render_metrics(metrics)

    records = correlation.get("records", [])
    if records:
        corr_df = pd.DataFrame(records)
        corr_df["date"] = pd.to_datetime(corr_df["date"])
        combined_chart = px.scatter(
            corr_df,
            x="volume",
            y="drive_alone_share",
            hover_data={"date": True},
            title="Volume vs drive-alone share",
        )
        st.plotly_chart(combined_chart, use_container_width=True)
        corr_df["drive_alone_share"] = corr_df["drive_alone_share"] * 100
        st.dataframe(
            corr_df.rename(columns={"date": "Date", "volume": "Volume", "drive_alone_share": "Drive-alone share (%)"}),
            use_container_width=True,
        )
    else:
        st.caption("Not enough overlapping days to plot correlation details.")
