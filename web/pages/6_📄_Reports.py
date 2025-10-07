"""PDF report generation interface."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import streamlit as st

from components.ui_helpers import api_request

DEFAULT_RANGE_DAYS = 90
REPORTS_DIR = Path(__file__).resolve().parents[2] / "data" / "generated"


st.title("Automated Reports")
st.markdown(
    "Request a PDF report for a given client, project, and date range. Generated files "
    "are stored locally under `data/generated`."
)

if "report_request" not in st.session_state:
    st.session_state.report_request = None

with st.form("report-request-form"):
    client = st.text_input("Client", value="")
    project = st.text_input("Project", value="")
    start_date = st.date_input("From", value=date.today() - timedelta(days=DEFAULT_RANGE_DAYS), format="YYYY-MM-DD")
    end_date = st.date_input("To", value=date.today(), format="YYYY-MM-DD")
    submitted = st.form_submit_button("Generate report", use_container_width=True)

    if submitted:
        if not client or not project:
            st.warning("Please provide both client and project identifiers.")
        else:
            payload = {
                "client": client,
                "project": project,
                "from": start_date.isoformat(),
                "to": end_date.isoformat(),
            }
            response = api_request("POST", "analytics/report", json=payload, expected_status=(200, 202))
            if response is not None:
                st.session_state.report_request = response

if st.session_state.report_request is not None:
    response = st.session_state.report_request
    report_path = response.get("report_path")
    if report_path:
        st.success(f"Report generated at {report_path}.")
    else:
        st.info("Report request acknowledged. Await backend implementation for download links.")

st.subheader("Available PDF reports")
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
report_files = sorted(REPORTS_DIR.glob("*.pdf"))

if not report_files:
    st.info("No reports found in the generated data directory yet.")
else:
    for report_file in report_files:
        with report_file.open("rb") as handle:
            data = handle.read()
        st.download_button(
            label=f"Download {report_file.name}",
            data=data,
            file_name=report_file.name,
            mime="application/pdf",
        )
