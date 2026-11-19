"""Live dashboard for the carbon-aware scheduler.

    .venv/Scripts/python -m streamlit run dashboard/app.py

Reads the scheduler's SQLite decision log (config.toml db_path) and its API
(SCHEDULER_URL, default http://127.0.0.1:8080), refreshing every 10 s. The sidebar
demo panel sends requests through the scheduler (one, or a burst).
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from dashboard import data as D  # noqa: E402
from evaluation.palette import NODE_COLOR, NODE_LABEL, NODE_ORDER  # noqa: E402
from scheduler.config import load_settings  # noqa: E402
from scheduler.policies import POLICIES  # noqa: E402

SCHEDULER = os.environ.get("SCHEDULER_URL", "http://127.0.0.1:8080")
SAMPLE = ROOT / "tests" / "fixtures" / "sample.jpg"
REFRESH_S = 10
WINDOWS = {"Last 5 min": 300, "Last 15 min": 900, "Last hour": 3600, "Last 24 h": 86400}
POLICY_LABEL = {"carbon_aware": "carbon-aware (ours)", "cloud_only": "cloud-only (us-east-1)",
                "edge_only": "edge-only", "round_robin": "round-robin", "latency_only": "latency-only",
                "greenest_grid": "greenest grid", "prd_score": "PRD score"}

st.set_page_config(page_title="EdgeAI carbon scheduler", layout="wide")
settings = load_settings()
NODE_COLOR_SCALE = alt.Scale(domain=[NODE_LABEL[n] for n in NODE_ORDER],
                             range=[NODE_COLOR[n] for n in NODE_ORDER])


# ---------------------------------------------------------------- sidebar: demo panel
with st.sidebar:
    st.header("Demo panel")
    upload = st.file_uploader("Your image (optional)", type=["jpg", "jpeg", "png"],
                              help="JPEG or PNG. Without one, the built-in test image is sent.")
    if upload is not None:
        image, image_name = upload.getvalue(), upload.name
        st.image(image, use_container_width=True)
    else:
        image, image_name = SAMPLE.read_bytes(), "built-in test image"
    st.caption(f"Sends {image_name} ({len(image) // 1000} KB) through the scheduler at {SCHEDULER}.")
    model = st.selectbox("Model", sorted(settings.request_kb), index=sorted(settings.request_kb).index("mobilenetv2"))
    limit = st.select_slider("Latency limit (ms)", options=[100, 250, 500, 1000, 2000, 3000], value=1000)
    policy = st.selectbox("Policy", POLICIES, format_func=lambda p: POLICY_LABEL.get(p, p))
    c1, c2 = st.columns(2)
    one = c1.button("Send 1", use_container_width=True)
    burst_n = st.slider("Burst size", 5, 60, 20, step=5)
    burst = c2.button(f"Burst ×{burst_n}", use_container_width=True)
    if one or burst:
        n = 1 if one else burst_n
        with st.spinner(f"Sending {n} request{'s' if n > 1 else ''}..."):
            res = D.send(SCHEDULER, image, model, limit, policy, n)
        st.session_state["last_action"] = {"at": datetime.now().strftime("%H:%M:%S"), "n": n,
                                           "image": image_name,
                                           "model": model, "limit": limit, "policy": policy, **res}
    act = st.session_state.get("last_action")
    if act:
        st.subheader("Last action")
        where = ", ".join(f"{NODE_LABEL.get(k, k)} {v}" for k, v in sorted(act["nodes"].items(), key=lambda kv: -kv[1]))
        st.markdown(
            f"**{act['at']}**: {act['n']} × {act['model']}, {act['limit']} ms, "
            f"{POLICY_LABEL.get(act['policy'], act['policy'])}  \n"
            f"Served {act['ok']}/{act['sent']}, within limit {act['met']}/{act['sent']}  \n"
            f"Went to: {where or 'nowhere'}  \n"
            + (("Model saw: **" + ", ".join(k + (f" ×{v}" if v > 1 else "") for k, v in act["labels"].items())
                + "**" + (f" (confidence {act['score']:.0%})" if act.get("score") else "") + "  \n")
               if act.get("labels") else "")
            + (f"Mean {act['mean_ug']:.1f} µg CO₂ per inference" if act["mean_ug"] is not None else "")
            + (f"  \nErrors: {', '.join(sorted(set(act['errors'])))}" if act["errors"] else ""))


# ---------------------------------------------------------------- header + filters
st.title("Carbon-aware inference scheduler")
f1, f2, f3 = st.columns([1, 1, 2])
window = f1.selectbox("Time window", list(WINDOWS), index=1)
policy_filter = f2.selectbox("Policy shown", ["All policies", *POLICIES],
                             format_func=lambda p: POLICY_LABEL.get(p, p))
f3.caption(f"Decision log: `{settings.db_path.relative_to(ROOT)}` · scheduler API: `{SCHEDULER}` · "
           f"refreshes every {REFRESH_S} s")


@st.fragment(run_every=REFRESH_S)
def live() -> None:
    nodes = D.api_get(SCHEDULER, "/nodes")
    carbon = D.api_get(SCHEDULER, "/carbon")
    con = D.connect(settings.db_path)
    rows = []
    if con is not None:
        rows = D.recent_requests(con, time.time() - WINDOWS[window],
                                 None if policy_filter == "All policies" else policy_filter)
        con.close()

    if nodes is None:
        st.warning(f"Scheduler not answering at {SCHEDULER}. Start it with "
                   "`.venv/Scripts/python -m uvicorn scheduler.main:app --port 8080`. Showing the log only.")

    # ---- headline numbers
    k = D.kpis(rows)
    m = st.columns(5)
    m[0].metric("Requests served", f"{k['served']:,}", help=f"{k['failed']} failed" if k["failed"] else None)
    m[1].metric("µg CO₂ per inference", "–" if k["mean_ug"] is None else f"{k['mean_ug']:.1f}",
                help="Mean actual carbon of served requests (measured service time).")
    m[2].metric("Saving vs cloud-only", "–" if k["saving_vs_cloud_only"] is None else f"{100 * k['saving_vs_cloud_only']:.0f}%",
                help="Against the same requests sent to us-east-1 (its predicted cost at decision time).")
    m[3].metric("Within latency limit", "–" if k["within_limit"] is None else f"{100 * k['within_limit']:.0f}%")
    m[4].metric("Decision time", "–" if k["decision_us"] is None else f"{k['decision_us']:.0f} µs")

    # ---- nodes and grid
    st.subheader("Nodes")
    if nodes:
        zones = (carbon or {}).get("zones", {})
        table = []
        for n in sorted(nodes, key=lambda x: NODE_ORDER.index(x["node"]) if x["node"] in NODE_ORDER else 99):
            z = zones.get(n["zone"], {})
            table.append({
                "Node": NODE_LABEL.get(n["node"], n["node"]),
                "Status": "● up" if n["healthy"] else "○ down",
                "Queue": n["queue"],
                "RTT ms (learned)": n["rtt_ms"],
                "mobilenetv2 ms": n["service_ms"].get("mobilenetv2"),
                "Grid zone": n["zone"],
                "gCO₂/kWh": z.get("g_per_kwh"),
                "Carbon data": f"{z.get('tier', '?')}" + (f", {z['age_s']:.0f} s old" if z.get("age_s") is not None else ""),
            })
        st.dataframe(pd.DataFrame(table), hide_index=True, use_container_width=True)

    if not rows:
        st.info("No requests in this window yet. Use the demo panel on the left, or run an evaluation.")
        return

    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df["ts"], unit="s").dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    df["Node"] = df["chosen"].map(lambda n: NODE_LABEL.get(n, n) if n else "failed")
    df["µg CO₂"] = df["actual_ug"].fillna(df["predicted_ug"])
    df["Policy"] = df["policy"].map(lambda p: POLICY_LABEL.get(p, p))
    df["Within limit"] = df["met_limit"].map({1: "yes", 0: "no"}).fillna("no")
    served = df[df["status"] == "ok"]

    # ---- charts
    left, right = st.columns([2, 1])
    with left:
        st.subheader("Carbon per request")
        chart = (alt.Chart(served)
                 .mark_circle(size=60, opacity=0.85, stroke="#fcfcfb", strokeWidth=1.5)
                 .encode(x=alt.X("time:T", title=None, axis=alt.Axis(format="%H:%M:%S", labelOverlap=True)),
                         y=alt.Y("µg CO₂:Q", title="µg CO₂ per inference"),
                         color=alt.Color("Node:N", scale=NODE_COLOR_SCALE,
                                         legend=alt.Legend(title=None, orient="bottom", columns=5)),
                         tooltip=[alt.Tooltip("time:T", format="%H:%M:%S"), "Node", "Policy", alt.Tooltip("µg CO₂:Q", format=".1f"),
                                  alt.Tooltip("actual_latency_ms:Q", title="latency ms", format=".0f"),
                                  "latency_limit_ms", "Within limit", "reason"])
                 .properties(height=280))
        st.altair_chart(chart, use_container_width=True)
    with right:
        st.subheader("Where requests went")
        split = (served.groupby("Node").size().reset_index(name="requests")
                 .assign(share=lambda d: d["requests"] / d["requests"].sum()))
        bars = (alt.Chart(split)
                .mark_bar(cornerRadiusEnd=4, size=22)
                .encode(y=alt.Y("Node:N", sort=[NODE_LABEL[n] for n in NODE_ORDER], title=None),
                        x=alt.X("share:Q", axis=alt.Axis(format="%"), title="share of served requests"),
                        color=alt.Color("Node:N", scale=NODE_COLOR_SCALE, legend=None),
                        tooltip=["Node", "requests", alt.Tooltip("share:Q", format=".0%")]))
        # text wears ink, never the series colour
        labels = bars.mark_text(align="left", dx=4).encode(text=alt.Text("share:Q", format=".0%"),
                                                           color=alt.value("#52514e"))
        st.altair_chart((bars + labels).properties(height=280), use_container_width=True)

    # ---- recent decisions
    st.subheader("Latest decisions")
    df["time"] = df["time"].dt.strftime("%H:%M:%S")
    recent = df.head(15)[["time", "Policy", "Node", "reason", "latency_limit_ms", "actual_latency_ms",
                          "Within limit", "µg CO₂", "ci_tier", "attempts"]]
    recent = recent.rename(columns={"time": "Time", "reason": "Why", "latency_limit_ms": "Limit ms",
                                    "actual_latency_ms": "Latency ms", "ci_tier": "Carbon data",
                                    "attempts": "Attempts"})
    st.dataframe(recent.style.format({"Latency ms": "{:.0f}", "µg CO₂": "{:.1f}", "Limit ms": "{:.0f}"},
                                     na_rep="–"),
                 hide_index=True, use_container_width=True)


live()
