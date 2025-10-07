"""Streamlit page for uploading commute survey CSV files."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Dict, List

import pandas as pd
import streamlit as st

from components.ui_helpers import api_request, render_metrics, render_warnings

st.title("Upload Commute Survey Data")
st.markdown(
    "Upload a CSV export of commute survey responses. The request is forwarded to the "
    "FastAPI service for validation and ingestion."
)

if "upload_summary" not in st.session_state:
    st.session_state.upload_summary = None

with st.form("survey-upload-form", clear_on_submit=False):
    uploaded_file = st.file_uploader("CSV file", type=["csv"], accept_multiple_files=False)
    client = st.text_input("Client (optional)")
    project = st.text_input("Project (optional)")
    survey_date = st.date_input("Survey date (optional)", value=None, format="YYYY-MM-DD")
    submit_button = st.form_submit_button("Upload and Process", use_container_width=True)

    if submit_button:
        if uploaded_file is None:
            st.warning("Please select a CSV file before submitting.")
        else:
            metadata: Dict[str, str] = {}
            if client:
                metadata["client"] = client
            if project:
                metadata["project"] = project
            if isinstance(survey_date, date):
                metadata["survey_date"] = survey_date.isoformat()

            file_bytes = uploaded_file.getvalue()
            files = {"file": (uploaded_file.name, file_bytes, uploaded_file.type or "text/csv")}
            response = api_request(
                "POST",
                "survey/upload-csv",
                data=metadata,
                files=files,
                expected_status=(202,),
            )

            if response is not None:
                st.session_state.upload_summary = response

summary: Dict[str, int | List[str]] | None = st.session_state.get("upload_summary")

if summary is None:
    st.info("No uploads processed yet. Submit a CSV file to view results.")
else:
    st.success("Upload processed by API. Review the summary below.")

    metrics = {
        "Inserted": summary.get("inserted", 0),
        "Updated": summary.get("updated", 0),
        "Invalid": summary.get("invalid", 0),
    }
    render_metrics(metrics)

    warnings = summary.get("warnings", []) or []
    render_warnings(warnings)

    invalid_rows = summary.get("invalid_rows_sample")
    if invalid_rows:
        invalid_df = pd.DataFrame(invalid_rows)
        st.subheader("Sample invalid rows")
        st.dataframe(invalid_df, use_container_width=True)

        download_buffer = BytesIO()
        invalid_df.to_csv(download_buffer, index=False)
        st.download_button(
            label="Download sample invalid rows",
            data=download_buffer.getvalue(),
            file_name="invalid_rows_sample.csv",
            mime="text/csv",
        )
    else:
        st.caption("No invalid rows were reported by the API.")
