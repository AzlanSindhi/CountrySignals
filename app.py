"""Montgomery County Crime Insights — live open-data portfolio dashboard.

The dashboard queries aggregate results from Montgomery County's public Socrata
API. It intentionally avoids showing incident identifiers, exact addresses, or
individual-level location coordinates.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd
import plotly.express as px
import requests
import streamlit as st


# -----------------------------------------------------------------------------
# Application configuration
# -----------------------------------------------------------------------------

DATASET_ID = "icn6-v9z3"
DATASET_URL = f"https://data.montgomerycountymd.gov/resource/{DATASET_ID}.json"
METADATA_URL = f"https://data.montgomerycountymd.gov/api/views/{DATASET_ID}.json"
DATA_PORTAL_URL = "https://data.montgomerycountymd.gov/d/icn6-v9z3"
CACHE_TTL_SECONDS = 15 * 60

st.set_page_config(
    page_title="Montgomery County Crime Insights",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# -----------------------------------------------------------------------------
# Visual styling
# -----------------------------------------------------------------------------

st.markdown(
    """
    <style>
      :root {
        --ink: #14213d;
        --muted: #65758b;
        --paper: #f5f7fb;
        --panel: #ffffff;
        --accent: #087e8b;
        --accent-soft: #e7f4f3;
        --line: #e4eaf1;
      }
      .stApp { background: var(--paper); color: var(--ink); }
      [data-testid="stHeader"] { background: rgba(245,247,251,0.92); }
      .block-container { padding-top: 1.8rem; padding-bottom: 3rem; max-width: 1450px; }
      .hero {
        background: linear-gradient(115deg, #10213d 0%, #164e63 65%, #087e8b 100%);
        color: #fff; padding: 2rem 2.2rem; border-radius: 18px; margin-bottom: 1rem;
      }
      .hero h1 { color: #fff; font-size: 2.15rem; margin: 0 0 .4rem 0; }
      .hero p { color: #e4f1f5; margin: 0; max-width: 850px; font-size: 1.02rem; }
      .eyebrow { color: #a8e1dc; font-size: .76rem; text-transform: uppercase; letter-spacing: .12em; font-weight: 700; }
      .metric-card {
        border: 1px solid var(--line); background: var(--panel); padding: 1rem 1.1rem;
        border-radius: 14px; min-height: 112px;
      }
      .metric-label { color: var(--muted); font-size: .83rem; font-weight: 600; }
      .metric-value { color: var(--ink); font-size: 1.7rem; font-weight: 750; margin-top: .15rem; }
      .metric-help { color: var(--muted); font-size: .75rem; margin-top: .15rem; }
      .section-kicker { color: var(--accent); font-weight: 750; font-size: .76rem; letter-spacing: .1em; text-transform: uppercase; }
      .note-box {
        background: var(--accent-soft); border-left: 4px solid var(--accent);
        padding: .85rem 1rem; border-radius: 8px; color: #23424a; margin: .6rem 0 1rem 0;
      }
      .finding-card {
        background: #fff; border: 1px solid var(--line); border-radius: 14px;
        padding: 1rem 1.1rem; margin-bottom: .7rem; min-height: 150px;
      }
      .finding-card h4 { color: var(--ink); margin: .2rem 0 .45rem 0; }
      .finding-card p { color: #475569; font-size: .92rem; margin-bottom: 0; }
      .small-muted { color: var(--muted); font-size: .82rem; }
      footer { visibility: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)


# -----------------------------------------------------------------------------
# Socrata API helpers
# -----------------------------------------------------------------------------

def _app_token() -> str | None:
    """Read an optional Socrata app token from Streamlit secrets or env vars."""
    token = os.getenv("SOCRATA_APP_TOKEN")
    try:
        token = st.secrets.get("SOCRATA_APP_TOKEN", token)
    except Exception:
        # Streamlit raises when no secrets file exists in a local environment.
        pass
    return str(token).strip() if token else None


def _request_headers() -> dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "MontgomeryCrimeInsights/1.0"}
    token = _app_token()
    if token:
        headers["X-App-Token"] = token
    return headers


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def fetch_metadata() -> dict[str, Any]:
    """Fetch the dataset metadata, including the portal's update timestamp."""
    response = requests.get(METADATA_URL, headers=_request_headers(), timeout=20)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("The data portal returned an unexpected metadata response.")
    return payload


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def run_socrata_query(params: dict[str, str]) -> pd.DataFrame:
    """Run a small SoQL query; aggregations are calculated by the data portal."""
    response = requests.get(
        DATASET_URL,
        params=params,
        headers=_request_headers(),
        timeout=35,
    )
    if response.status_code == 429:
        raise RuntimeError(
            "The open-data service is rate-limiting this request. Add a Socrata app token "
            "to the Streamlit secrets to increase the available request quota."
        )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("The data portal returned an unexpected query response.")
    return pd.DataFrame(payload)


def query_params(
    select: str,
    *,
    where: str | None = None,
    group: str | None = None,
    order: str | None = None,
    limit: int = 1000,
) -> dict[str, str]:
    """Build a parameter dictionary for the SODA 2.x resource endpoint."""
    params = {"$select": select, "$limit": str(limit)}
    if where:
        params["$where"] = where
    if group:
        params["$group"] = group
    if order:
        params["$order"] = order
    return params


def _soql_string(value: str) -> str:
    """Escape a string used as a SoQL literal."""
    return "'" + value.replace("'", "''") + "'"


def make_where_clause(
    start_date: date,
    end_date: date,
    district: str,
    crime_category: str,
) -> str:
    """Create safe, reproducible filters for the API query."""
    end_exclusive = (pd.Timestamp(end_date) + pd.Timedelta(days=1)).date()
    clauses = [
        f"start_date >= '{start_date.isoformat()}T00:00:00'",
        f"start_date < '{end_exclusive.isoformat()}T00:00:00'",
    ]
    if district != "All districts":
        clauses.append(f"district = {_soql_string(district)}")
    if crime_category != "All crime categories":
        clauses.append(f"crimename2 = {_soql_string(crime_category)}")
    return " AND ".join(clauses)


def _normalise_count_column(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    if "total_records" not in frame.columns:
        # Defensive fallback in case the API aliases aggregate fields differently.
        candidates = [c for c in frame.columns if c.lower() not in {"district", "crimename1", "crimename2", "month", "day"}]
        if candidates:
            frame = frame.rename(columns={candidates[-1]: "total_records"})
    if "total_records" in frame.columns:
        frame["total_records"] = pd.to_numeric(frame["total_records"], errors="coerce").fillna(0)
    return frame


def get_dimensions() -> tuple[list[str], list[str]]:
    """Return district and crime labels for the interactive sidebar filters."""
    districts = run_socrata_query(
        query_params("district, count(*) AS total_records", group="district", order="district ASC", limit=100)
    )
    crimes = run_socrata_query(
        query_params("crimename2, count(*) AS total_records", group="crimename2", order="crimename2 ASC", limit=100)
    )
    district_values = sorted(
        str(v) for v in districts.get("district", pd.Series(dtype=str)).dropna().unique() if str(v).strip()
    )
    crime_values = sorted(
        str(v) for v in crimes.get("crimename2", pd.Series(dtype=str)).dropna().unique() if str(v).strip()
    )
    return district_values, crime_values


def get_dashboard_data(where: str) -> dict[str, pd.DataFrame]:
    """Retrieve grouped data for the selected filter combination."""
    outputs: dict[str, pd.DataFrame] = {}

    outputs["kpi"] = run_socrata_query(
        query_params("count(*) AS total_records", where=where, limit=1)
    )
    outputs["monthly"] = run_socrata_query(
        query_params(
            "date_trunc_ym(start_date) AS month, count(*) AS total_records",
            where=where,
            group="month",
            order="month ASC",
            limit=1000,
        )
    )
    outputs["daily"] = run_socrata_query(
        query_params(
            "date_trunc_ymd(start_date) AS day, count(*) AS total_records",
            where=where,
            group="day",
            order="day ASC",
            limit=10000,
        )
    )
    outputs["district"] = run_socrata_query(
        query_params(
            "district, count(*) AS total_records",
            where=where,
            group="district",
            order="total_records DESC",
            limit=100,
        )
    )
    outputs["crime"] = run_socrata_query(
        query_params(
            "crimename2, count(*) AS total_records",
            where=where,
            group="crimename2",
            order="total_records DESC",
            limit=20,
        )
    )
    outputs["main_crime"] = run_socrata_query(
        query_params(
            "crimename1, count(*) AS total_records",
            where=where,
            group="crimename1",
            order="total_records DESC",
            limit=20,
        )
    )
    return {name: _normalise_count_column(frame) for name, frame in outputs.items()}


def format_number(value: Any) -> str:
    try:
        return f"{int(float(value)):,}"
    except (TypeError, ValueError):
        return "—"


def portal_update_label(metadata: dict[str, Any]) -> str:
    """Format the portal's metadata timestamp without assuming its unit."""
    for key in ("dataUpdatedAt", "rowsUpdatedAt"):
        raw = metadata.get(key)
        if raw in (None, ""):
            continue
        try:
            if isinstance(raw, (int, float)) or str(raw).isdigit():
                # Socrata metadata fields can be represented in seconds or milliseconds.
                numeric_timestamp = float(raw)
                if numeric_timestamp > 10_000_000_000:
                    numeric_timestamp /= 1000
                timestamp = datetime.fromtimestamp(numeric_timestamp, tz=timezone.utc)
            else:
                timestamp = pd.to_datetime(raw, utc=True).to_pydatetime()
            return timestamp.strftime("%d %b %Y, %H:%M UTC")
        except (ValueError, TypeError, OSError, OverflowError):
            continue
    return "Not supplied by portal metadata"


def add_metric_card(column: Any, label: str, value: str, help_text: str = "") -> None:
    column.markdown(
        f"""
        <div class="metric-card">
          <div class="metric-label">{label}</div>
          <div class="metric-value">{value}</div>
          <div class="metric-help">{help_text}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# -----------------------------------------------------------------------------
# Page header and live-data filters
# -----------------------------------------------------------------------------

st.markdown(
    """
    <div class="hero">
      <div class="eyebrow">Applied data science · open government data</div>
      <h1>Montgomery County Crime Insights</h1>
      <p>An interactive exploration of reported crime records across Montgomery County, Maryland.
      Explore long-term patterns, compare police districts, and inspect how the published data changes over time.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("## Explore the data")
    st.caption("Filters are applied to the live, published dataset.")

    if st.button("↻ Refresh published data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.markdown("---")

try:
    metadata = fetch_metadata()
    district_options, crime_options = get_dimensions()
except (requests.RequestException, ValueError, RuntimeError) as exc:
    st.error(
        "The live open-data service could not be reached. Check the network connection or "
        "configure a Socrata app token in the deployment secrets."
    )
    st.code(str(exc))
    st.stop()

with st.sidebar:
    selected_dates = st.date_input(
        "Incident start-date range",
        value=(date(2016, 7, 1), date.today()),
        min_value=date(2016, 7, 1),
        max_value=date.today(),
        help="The public dataset covers founded crime records reported from 1 July 2016 onwards.",
    )
    if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
        selected_start, selected_end = selected_dates
    else:
        selected_start = selected_end = selected_dates

    if selected_start > selected_end:
        st.warning("The start date is later than the end date. The dates have been swapped.")
        selected_start, selected_end = selected_end, selected_start

    selected_district = st.selectbox(
        "Police district",
        options=["All districts", *district_options],
    )
    selected_crime = st.selectbox(
        "Crime category (Crime Name2)",
        options=["All crime categories", *crime_options],
    )

    st.markdown("---")
    st.markdown("**Data source**")
    st.markdown(f"[Montgomery County open-data portal]({DATA_PORTAL_URL})")
    st.caption("The catalogue lists the dataset update frequency as daily. Its notes also describe quarterly case-status refreshes; this is a published-data feed, not a streaming feed. The dashboard cache refreshes every 15 minutes.")

where_clause = make_where_clause(selected_start, selected_end, selected_district, selected_crime)

with st.spinner("Querying the latest published crime data and calculating summaries…"):
    try:
        dashboard = get_dashboard_data(where_clause)
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        st.error("A live data query failed. The API may be temporarily unavailable or rate-limited.")
        st.code(str(exc))
        st.stop()

kpi_frame = dashboard["kpi"]
total_records = kpi_frame.iloc[0].get("total_records", 0) if not kpi_frame.empty else 0
monthly = dashboard["monthly"].copy()
daily = dashboard["daily"].copy()
district_summary = dashboard["district"].copy()
crime_summary = dashboard["crime"].copy()
main_crime_summary = dashboard["main_crime"].copy()

if total_records in (0, "0", None) or (isinstance(total_records, float) and pd.isna(total_records)):
    st.info("No records matched the selected filters. Widen the date range or change the filters.")
    st.stop()

for frame, column in ((monthly, "month"), (daily, "day")):
    if not frame.empty and column in frame.columns:
        frame[column] = pd.to_datetime(frame[column], errors="coerce")
        frame.dropna(subset=[column], inplace=True)

portal_updated = portal_update_label(metadata)
retrieved_at = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")

st.markdown(
    f"<div class='small-muted'>Portal data updated: <b>{portal_updated}</b> &nbsp;·&nbsp; "
    f"Dashboard query checked: <b>{retrieved_at}</b> &nbsp;·&nbsp; "
    f"Selected period: <b>{selected_start:%d %b %Y} – {selected_end:%d %b %Y}</b></div>",
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# KPI summary
# -----------------------------------------------------------------------------

st.markdown("<div class='section-kicker'>Live snapshot</div>", unsafe_allow_html=True)
metric_cols = st.columns(4)
add_metric_card(metric_cols[0], "Offence records", format_number(total_records), "Matches the current filters")
add_metric_card(metric_cols[1], "Police districts", format_number(district_summary["district"].nunique() if "district" in district_summary else 0), "District labels in this selection")
add_metric_card(metric_cols[2], "Crime categories", format_number(crime_summary["crimename2"].nunique() if "crimename2" in crime_summary else 0), "Crime Name2 labels in this selection")
latest_incident = daily["day"].max().strftime("%d %b %Y") if not daily.empty else "—"
add_metric_card(metric_cols[3], "Latest incident date", latest_incident, "Latest date represented in selected records")

st.markdown(
    "<div class='note-box'><b>How to interpret the counts:</b> the dataset is organised around offence records. "
    "One police incident may contain more than one offence record, so an offence-record total is not the same as a count of unique incidents.</div>",
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Interactive analysis tabs
# -----------------------------------------------------------------------------

overview_tab, geography_tab, timing_tab, research_tab, methodology_tab = st.tabs(
    ["Overview", "Geography", "Time patterns", "Research findings", "Methodology"]
)

with overview_tab:
    st.markdown("## What is being recorded?")
    left, right = st.columns((1.25, 1))

    with left:
        if not monthly.empty:
            chart = px.line(
                monthly,
                x="month",
                y="total_records",
                markers=True,
                title="Monthly offence records",
                labels={"month": "Month", "total_records": "Offence records"},
            )
            chart.update_traces(line=dict(width=3, color="#087e8b"), marker=dict(size=5))
            chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=390, hovermode="x unified")
            st.plotly_chart(chart, use_container_width=True)
        else:
            st.info("No monthly trend is available for these filters.")

    with right:
        if not main_crime_summary.empty:
            chart = px.pie(
                main_crime_summary,
                names="crimename1",
                values="total_records",
                hole=0.62,
                title="Records by broad crime group",
                color_discrete_sequence=["#087e8b", "#2f6690", "#82a0bc", "#d9a441", "#9b6a82"],
            )
            chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=390, legend_title="Crime group")
            st.plotly_chart(chart, use_container_width=True)
        else:
            st.info("No crime-group summary is available for these filters.")

    st.markdown("## Most frequently recorded offence categories")
    if not crime_summary.empty:
        top_crimes = crime_summary.head(15).sort_values("total_records", ascending=True)
        chart = px.bar(
            top_crimes,
            x="total_records",
            y="crimename2",
            orientation="h",
            text_auto=".2s",
            title="Top offence categories in the selected period",
            labels={"total_records": "Offence records", "crimename2": "Crime category"},
            color="total_records",
            color_continuous_scale=["#b8d8d8", "#087e8b"],
        )
        chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=560, coloraxis_showscale=False)
        st.plotly_chart(chart, use_container_width=True)

with geography_tab:
    st.markdown("## Where are offence records concentrated?")
    if not district_summary.empty:
        district_view = district_summary.sort_values("total_records", ascending=True)
        chart = px.bar(
            district_view,
            x="total_records",
            y="district",
            orientation="h",
            text_auto=".2s",
            title="Offence records by police district",
            labels={"total_records": "Offence records", "district": "Police district"},
            color="total_records",
            color_continuous_scale=["#bdd7d8", "#087e8b"],
        )
        chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=460, coloraxis_showscale=False)
        st.plotly_chart(chart, use_container_width=True)

    if selected_district == "All districts" and selected_crime == "All crime categories":
        st.markdown(
            "<div class='note-box'><b>Reading geographical differences:</b> these are raw recorded-offence totals. "
            "They are not population-adjusted rates and should not be used on their own to compare individual risk between districts.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.caption("The selected district and crime filters are already applied to this comparison.")

    # DUI district summary is a separate, explicitly labelled live query.
    st.markdown("## DUI records by police district")
    dui_where = " AND ".join(
        part for part in [
            f"start_date >= '{selected_start.isoformat()}T00:00:00'",
            f"start_date < '{(pd.Timestamp(selected_end) + pd.Timedelta(days=1)).date().isoformat()}T00:00:00'",
            f"district = {_soql_string(selected_district)}" if selected_district != "All districts" else "",
            "crimename2 = 'Driving Under the Influence'",
        ] if part
    )
    try:
        dui_district = run_socrata_query(
            query_params(
                "district, count(*) AS total_records",
                where=dui_where,
                group="district",
                order="total_records DESC",
                limit=100,
            )
        )
        dui_district = _normalise_count_column(dui_district)
        if not dui_district.empty:
            dui_chart = px.bar(
                dui_district.sort_values("total_records", ascending=True),
                x="total_records",
                y="district",
                orientation="h",
                title="Driving Under the Influence — live filtered records",
                labels={"total_records": "DUI offence records", "district": "Police district"},
                color_discrete_sequence=["#d18b42"],
            )
            dui_chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=380)
            st.plotly_chart(dui_chart, use_container_width=True)
        else:
            st.info("No DUI records matched the selected period and district.")
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        st.warning(f"The separate DUI comparison could not be loaded: {exc}")

with timing_tab:
    st.markdown("## When do records occur?")
    st.markdown(
        "The daily series is aggregated by the data portal before it reaches this app. "
        "The weekday comparison is then calculated from those daily totals. This keeps the analysis focused on "
        "daily patterns without downloading the full row-level dataset."
    )
    if not daily.empty:
        recent_start = daily["day"].max() - pd.Timedelta(days=29)
        recent_daily = daily[daily["day"] >= recent_start].copy()
        chart = px.bar(
            recent_daily,
            x="day",
            y="total_records",
            title="Daily offence records — most recent 30 days in the selected range",
            labels={"day": "Incident date", "total_records": "Offence records"},
            color_discrete_sequence=["#087e8b"],
        )
        chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=360)
        st.plotly_chart(chart, use_container_width=True)

        weekday_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        daily["weekday"] = daily["day"].dt.day_name()
        weekday_summary = (
            daily.groupby("weekday", as_index=False)["total_records"].sum()
            .set_index("weekday").reindex(weekday_order).fillna(0).reset_index()
        )
        weekday_chart = px.bar(
            weekday_summary,
            x="weekday",
            y="total_records",
            title="Offence records by day of week",
            labels={"weekday": "Day of week", "total_records": "Offence records"},
            color_discrete_sequence=["#2f6690"],
        )
        weekday_chart.update_layout(margin=dict(l=10, r=10, t=55, b=10), height=360)
        st.plotly_chart(weekday_chart, use_container_width=True)
    else:
        st.info("No daily records are available for the selected filters.")

    st.markdown(
        "<div class='note-box'><b>Important:</b> daily counts describe when an incident was recorded as occurring. "
        "They do not show the time police arrived, the number of calls received, or whether an incident resulted in an arrest.</div>",
        unsafe_allow_html=True,
    )

with research_tab:
    st.markdown("## Questions explored in the original notebook")
    st.markdown(
        "The findings below are the baseline results from the supplied coursework notebook and its 508,106-row snapshot "
        "(incident dates from July 2016 to 14 September 2026). The charts in the other tabs are queried from the current "
        "published dataset, so these historical baseline statements are not automatically recalculated here."
    )

    findings = [
        ("Q1 · Assault trends", "Recorded simple and aggravated assault offences increased from 4,137 in 2017 to 4,988 in 2023, then declined to 4,535 in 2025. Silver Spring had the largest assault count (9,462); Germantown had the highest district share (11.32%)."),
        ("Q2 · District distribution", "Silver Spring recorded 106,353 offence records (20.93%), followed by Wheaton with 93,816 (18.46%) and Montgomery Village with 85,293 (16.79%). The top three represented about 56.18% of all records."),
        ("Q3 · Crime by Beat", "The analysis retained 46 standard Beats with at least 100 records. All Other Offenses appeared in the top three categories in all 46 Beats; Theft From Motor Vehicle appeared in 27 and Simple Assault in 22."),
        ("Q4 · Dispatch timestamps", "14.45% of records had no dispatch timestamp, 5.74% had a negative recorded interval, and 16.78% exceeded 24 hours. The median in the 0–24-hour candidate subset was 0.88 minutes. This is not a verified police response-time measure."),
        ("Q5 · Weekday and time patterns", "DUI averaged 8.99 records per weekend day versus 4.06 per weekday. 90.41% of DUI records occurred at night; 71.62% of shoplifting records occurred during the defined daytime period (06:00–17:59)."),
        ("Q6 · DUI geography and time", "The notebook identified 20,401 DUI offence records. Montgomery Village accounted for 5,504 (26.98%), Wheaton 4,449 (21.81%) and Silver Spring 3,784 (18.55%). The most common hour was 02:00–02:59 (2,943 records)."),
        ("Q7 · Place categories", "Residential locations accounted for 193,995 records (38.18%), commercial locations 130,197 (25.62%) and public/community/institutional locations 123,639 (24.33%). The six broad place groups were assigned using analyst-defined keyword rules."),
        ("Q8 · COVID-19 comparison", "Using the notebook's operational comparison windows, residential locations accounted for 35.92% before, 41.08% during and 38.09% after. Average monthly motor-vehicle-theft records rose from 75.79 before to 245.44 after."),
        ("Q9 · Selected protest-period window", "Average monthly assault records were 348.63 before, 363.03 during and 393.44 after the selected May 2020–May 2023 window. Vandalism stayed close to 262 per month. This is descriptive comparison, not evidence that protests caused the changes."),
        ("Q10 · Incident start-to-end intervals", "Takoma Park had the shortest median recorded start-to-end interval (80 minutes); Germantown had the longest (570 minutes). These timestamps do not establish case-closure or police response time."),
    ]

    for index in range(0, len(findings), 2):
        cols = st.columns(2)
        for col, item in zip(cols, findings[index:index + 2]):
            title, body = item
            col.markdown(
                f"<div class='finding-card'><div class='section-kicker'>Portfolio analysis</div>"
                f"<h4>{title}</h4><p>{body}</p></div>",
                unsafe_allow_html=True,
            )

with methodology_tab:
    st.markdown("## How the project works")
    st.markdown(
        "**1. Source and retrieval.** The app reads the public Montgomery County Crime dataset through its Socrata JSON endpoint. "
        "It requests grouped totals from the portal rather than downloading every individual offence record. "
        "**2. Filtering.** The date range, police district and Crime Name2 selections are converted into a SoQL `WHERE` clause. "
        "**3. Aggregation.** The data portal calculates offence counts by month, day, district and crime category. "
        "**4. Visualisation.** Pandas formats the returned aggregates and Plotly creates interactive charts."
    )

    st.markdown("### Tools and skills demonstrated")
    st.markdown(
        "Python · Pandas · REST APIs · Socrata Query Language (SoQL) · data cleaning · exploratory data analysis · "
        "aggregation · time-series analysis · geographical grouping · interactive visualisation · caching · cloud deployment."
    )

    st.markdown("### Interpretation and responsible use")
    st.markdown(
        "- The unit represented in the published dataset is an offence record; one incident may contain several offences.\n"
        "- Counts are not population-adjusted crime rates. A district with more records is not necessarily more dangerous.\n"
        "- The source describes the records as reported/founded crime data and notes that details may be preliminary or later revised.\n"
        "- The notebook's dispatch interval is `dispatch timestamp − incident start timestamp`; it is not a direct measure of response time.\n"
        "- The notebook's end-minus-start interval is not a verified case-closure duration.\n"
        "- Location groups are analyst-defined. They describe the recorded place label, not a validated land-use classification.\n"
        "- The public dashboard does not show names, report IDs, block addresses or individual coordinate points."
    )

    st.markdown("### Source and refresh behaviour")
    st.markdown(
        f"The live source is the [Montgomery County Crime dataset]({DATA_PORTAL_URL}) (dataset ID `{DATASET_ID}`). "
        "The catalogue metadata lists the dataset update frequency as daily. The dataset description also says case-status "
        "changes may be reflected quarterly as investigations progress. This dashboard caches API responses for 15 minutes "
        "to avoid unnecessary requests; use **Refresh published data** in the sidebar to request a fresh copy. This is a "
        "near-current published-data dashboard, not a streaming police dispatch feed."
    )

    st.markdown("### Dataset fields used by the live dashboard")
    fields = pd.DataFrame(
        [
            ("start_date", "Recorded incident start date/time", "Date filter and daily/monthly trends"),
            ("district", "Police district label", "Geographical comparisons and filter"),
            ("crimename1", "Broad crime group", "High-level crime composition"),
            ("crimename2", "Offence category", "Category ranking and filter"),
        ],
        columns=["API field", "Meaning", "Dashboard use"],
    )
    st.dataframe(fields, use_container_width=True, hide_index=True)

    st.markdown("### Further work")
    st.markdown(
        "Potential extensions include an authenticated API token for higher request quotas, a scheduled data-quality report, "
        "automated regression tests for the SoQL queries, and a properly sourced population dataset if per-capita rates are required. "
        "A model should only be added when a defensible target variable, evaluation plan and operational use case are defined."
    )

st.markdown("---")
st.markdown(
    f"<div class='small-muted'>Built as a data-science portfolio project · Source: <a href='{DATA_PORTAL_URL}'>Montgomery County dataMontgomery</a> · "
    "All figures should be interpreted as descriptive summaries of published records.</div>",
    unsafe_allow_html=True,
)
