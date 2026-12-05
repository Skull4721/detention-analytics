"""Detention dashboard (Streamlit) on top of the dbt marts.

  streamlit run dashboard/app.py

Reads connection settings from the standard PG* environment variables.
"""

from __future__ import annotations

import os

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title="Detention & Dock-Time Analytics", page_icon="🚛", layout="wide")


@st.cache_resource
def engine():
    env = os.environ.get
    url = env("DATABASE_URL") or (
        f"postgresql+psycopg://{env('PGUSER', 'analytics')}:{env('PGPASSWORD', 'analytics')}"
        f"@{env('PGHOST', 'localhost')}:{env('PGPORT', '5432')}/{env('PGDATABASE', 'detention')}"
    )
    return create_engine(url.replace("postgresql://", "postgresql+psycopg://"))


@st.cache_data(ttl=300)
def query(sql: str, **params) -> pd.DataFrame:
    with engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def money(x: float) -> str:
    return f"${x:,.0f}"


st.title("Detention & Dock-Time Analytics")
st.caption("Where trucks wait, what it costs, and how much of it we're actually billing.")

try:
    facilities = query("select * from marts.mart_facility_scorecard order by detention_rank")
    weekly = query("select * from marts.mart_weekly_detention order by week_start")
    customers = query("select * from marts.mart_customer_detention order by detention_unbilled desc")
    dq = query("select * from marts.mart_data_quality").iloc[0]
except Exception as err:  # noqa: BLE001 - show setup help instead of a stack trace
    st.error(f"Couldn't read the marts. Run the pipeline first (`make pipeline`).\n\n{err}")
    st.stop()

# ----------------------------------------------------------------- KPIs
owed = facilities["detention_owed"].sum()
billed = facilities["detention_billed"].sum()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Detention owed", money(owed))
c2.metric("Actually invoiced", money(billed), help="Detention we actually put on an invoice.")
c3.metric("Left on the table", money(owed - billed),
          f"only {billed / owed:.0%} captured" if owed else None, delta_color="off")
c4.metric("Detention hours", f"{facilities['detention_hours'].sum():,.0f}")

# ------------------------------------------------------ worst facilities
st.subheader("Worst docks")
top_n = st.slider("Show top", 5, len(facilities), min(10, len(facilities)))
top = facilities.head(top_n)
pareto = facilities[facilities["cumulative_pct_of_detention"] <= 80]
st.markdown(
    f"**{len(pareto) + 1} of {len(facilities)} facilities** account for about 80% of all detention hours."
)
st.altair_chart(
    alt.Chart(top)
    .mark_bar()
    .encode(
        x=alt.X("detention_hours:Q", title="Detention hours"),
        y=alt.Y("facility_name:N", sort="-x", title=None),  # worst at the top
        tooltip=["facility_name", "detention_hours", "median_dwell_minutes", "detention_owed"],
    ),
    use_container_width=True,
)
st.dataframe(
    top[["detention_rank", "facility_name", "facility_type", "stops", "median_dwell_minutes",
         "p90_dwell_minutes", "pct_stops_with_detention", "detention_hours", "detention_owed",
         "detention_unbilled"]],
    hide_index=True,
    use_container_width=True,
)

# ------------------------------------------------------------- trend
st.subheader("Weekly trend")
st.line_chart(weekly.set_index("week_start")[["detention_owed", "detention_billed", "detention_owed_4wk_avg"]])

# ---------------------------------------------------------- customers
st.subheader("By customer")
st.dataframe(customers, hide_index=True, use_container_width=True)

# --------------------------------------------------- facility drill-down
st.subheader("Facility drill-down")
choice = st.selectbox("Facility", facilities["facility_name"])
fid = facilities.loc[facilities["facility_name"] == choice, "facility_id"].iloc[0]
stops = query(
    """
    select appt_ts, stop_type, driver_id, minutes_vs_appt, dwell_minutes, arrived_late,
           billable_minutes, detention_owed, detention_billed
    from marts.fct_stops
    where facility_id = :fid and is_matched
    order by appt_ts desc
    """,
    fid=fid,
)
st.dataframe(stops, hide_index=True, use_container_width=True)

# -------------------------------------------------------- data quality
with st.expander("Pipeline data quality"):
    st.write(
        f"Matched **{dq['matched_stops']:,} of {dq['planned_stops']:,}** planned stops to GPS "
        f"({dq['match_rate']:.1%}). Quarantined **{dq['quarantined_pings']:,}** of "
        f"{dq['raw_pings']:,} raw pings ({dq['quarantine_rate']:.2%}). "
        f"Last ETL run: {dq['etl_run_at']}."
    )
