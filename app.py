import streamlit as st
import json
import pandas as pd
from pathlib import Path
from schedular import run_simulation

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Bus Charging Scheduler",
    page_icon="🚌",
    layout="wide",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=DM+Sans:wght@300;400;600&display=swap');

html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
h1, h2, h3 { font-family: 'Space Mono', monospace; }

.main { background: #0d1117; }
[data-testid="stAppViewContainer"] { background: #0d1117; color: #e6edf3; }
[data-testid="stSidebar"] { background: #161b22; border-right: 1px solid #30363d; }

.metric-card {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 16px 20px;
    text-align: center;
}
.metric-card .val { font-family: 'Space Mono', monospace; font-size: 2rem; font-weight: 700; color: #58a6ff; }
.metric-card .lbl { font-size: 0.78rem; color: #8b949e; text-transform: uppercase; letter-spacing: .05em; margin-top: 4px; }

.station-badge {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 4px;
    font-family: 'Space Mono', monospace;
    font-size: 0.85rem;
    font-weight: 700;
    margin: 2px;
}
.op-kpn      { background: #1f3a5f; color: #58a6ff; }
.op-freshbus { background: #1f4a2f; color: #56d364; }
.op-flixbus  { background: #4a2020; color: #f85149; }

.timeline-row { border-bottom: 1px solid #21262d; padding: 8px 0; }
.wait-pill {
    background: #3d1f00;
    color: #f0883e;
    padding: 1px 8px;
    border-radius: 10px;
    font-size: 0.8rem;
    font-family: 'Space Mono', monospace;
}
</style>
""", unsafe_allow_html=True)


# ── Helpers ───────────────────────────────────────────────────────────────────
def fmt_time(minutes: float) -> str:
    h = int(minutes) // 60
    m = int(minutes) % 60
    return f"{h:02d}:{m:02d}"

def op_badge(op: str) -> str:
    css = f"op-{op.lower()}"
    return f'<span class="station-badge {css}">{op.upper()}</span>'

SCENARIO_FILES = sorted(Path("scenarios").glob("scenario_*.json"))

def load_scenario_meta(path):
    with open(path) as f:
        d = json.load(f)
    return d["name"], d

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🚌 Bus Scheduler")
    st.markdown("---")

    scenario_names = []
    scenario_paths = []
    for p in SCENARIO_FILES:
        name, _ = load_scenario_meta(p)
        scenario_names.append(name)
        scenario_paths.append(p)

    selected_idx = st.selectbox(
        "Select Scenario",
        range(len(scenario_names)),
        format_func=lambda i: scenario_names[i],
    )
    selected_path = scenario_paths[selected_idx]

    st.markdown("---")
    st.markdown("**Speed (km/h)**")
    speed_override = st.slider("", 30, 120, 60, step=10, label_visibility="collapsed")
    st.markdown("**Weights**")
    w_ind = st.slider("Individual", 0.0, 5.0, 1.0, 0.5)
    w_op  = st.slider("Operator",   0.0, 5.0, 1.0, 0.5)
    w_ov  = st.slider("Overall",    0.0, 5.0, 1.0, 0.5)

    run_btn = st.button("▶ Run Scheduler", use_container_width=True, type="primary")

# ── Load & run ────────────────────────────────────────────────────────────────
@st.cache_data(show_spinner=False)
def get_result(path_str, speed, wi, wo, wv):
    import json, tempfile, os
    with open(path_str) as f:
        data = json.load(f)
    data["physics"]["speed_kmh"] = speed
    data["weights"] = {"individual": wi, "operator": wo, "overall": wv}
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tmp:
        json.dump(data, tmp)
        tmp_path = tmp.name
    result = run_simulation(tmp_path)
    os.unlink(tmp_path)
    return result, data

if "result" not in st.session_state or run_btn:
    with st.spinner("Running simulation…"):
        result, raw_data = get_result(
            str(selected_path), speed_override, w_ind, w_op, w_ov
        )
    st.session_state.result   = result
    st.session_state.raw_data = raw_data
else:
    result   = st.session_state.result
    raw_data = st.session_state.raw_data

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown(f"# {raw_data['name']}")
st.markdown(f"<p style='color:#8b949e'>{raw_data['description']}</p>", unsafe_allow_html=True)

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["📋 Scenario Input", "🚌 Per-Bus Timetable", "🔌 Per-Station View"])

# ══════════════════════════════════════════════════════════════════════════════
# TAB 1 — Scenario Input
# ══════════════════════════════════════════════════════════════════════════════
with tab1:
    col_a, col_b = st.columns([1, 1])

    with col_a:
        st.subheader("Route")
        segs = raw_data["route"]["segments"]
        seg_rows = [{"From": s["from"], "To": s["to"], "Distance (km)": s["distance_km"]} for s in segs]
        st.dataframe(pd.DataFrame(seg_rows), use_container_width=True, hide_index=True)

        st.subheader("Physics & Weights")
        phy = raw_data["physics"]
        wts = raw_data["weights"]
        cfg = {
            "Battery range (km)": phy["battery_range_km"],
            "Charge time (min)":  phy["charge_time_min"],
            "Speed (km/h)":       speed_override,
            "Weight — individual": wts["individual"],
            "Weight — operator":   wts["operator"],
            "Weight — overall":    wts["overall"],
        }
        st.dataframe(
            pd.DataFrame(cfg.items(), columns=["Parameter", "Value"]),
            use_container_width=True, hide_index=True
        )

    with col_b:
        st.subheader("Bus Departure Schedule")
        rows = []
        for b in raw_data["buses"]:
            direction = "Bengaluru → Kochi" if b["direction"] == "BK" else "Kochi → Bengaluru"
            rows.append({
                "Bus ID": b["id"],
                "Operator": b["operator"].upper(),
                "Direction": direction,
                "Departure": b["departure"],
            })
        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, hide_index=True, height=560)

# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 — Per-Bus Timetable
# ══════════════════════════════════════════════════════════════════════════════
with tab2:
    # Summary metrics
    all_waits = [br.total_wait_min for br in result.buses]
    all_trips = [br.total_trip_min for br in result.buses]

    c1, c2, c3, c4 = st.columns(4)
    for col, val, lbl in [
        (c1, len(result.buses),         "Total Buses"),
        (c2, f"{max(all_waits):.0f}m",  "Max Wait"),
        (c3, f"{sum(all_waits)/len(all_waits):.1f}m", "Avg Wait"),
        (c4, f"{max(all_trips):.0f}m",  "Longest Trip"),
    ]:
        col.markdown(f"""
        <div class="metric-card">
            <div class="val">{val}</div>
            <div class="lbl">{lbl}</div>
        </div>""", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Filter controls
    fc1, fc2 = st.columns([1, 1])
    with fc1:
        dir_filter = st.radio("Direction", ["All", "Bengaluru→Kochi", "Kochi→Bengaluru"], horizontal=True)
    with fc2:
        ops = sorted({br.bus.operator for br in result.buses})
        op_filter = st.multiselect("Operators", ops, default=ops)

    buses_to_show = [
        br for br in result.buses
        if br.bus.operator in op_filter
        and (dir_filter == "All"
             or (dir_filter == "Bengaluru→Kochi" and br.bus.direction == "BK")
             or (dir_filter == "Kochi→Bengaluru"  and br.bus.direction == "KB"))
    ]
    buses_to_show.sort(key=lambda b: b.departure_min)

    # Timetable rows
    rows = []
    for br in buses_to_show:
        direction = "BK→" if br.bus.direction == "BK" else "←KB"
        origin    = "Bengaluru" if br.bus.direction == "BK" else "Kochi"
        dest      = "Kochi"     if br.bus.direction == "BK" else "Bengaluru"
        plan_str  = " → ".join(br.charging_plan) if br.charging_plan else "—"
        timeline  = f"{origin} {fmt_time(br.departure_min)}"
        for stop in br.stops:
            if stop.wait_min > 0:
                timeline += f" → {stop.station}(arr {fmt_time(stop.arrival_min)}, wait {stop.wait_min:.0f}m, chg→{fmt_time(stop.charge_end_min)})"
            else:
                timeline += f" → {stop.station}(arr {fmt_time(stop.arrival_min)}, chg→{fmt_time(stop.charge_end_min)})"
        timeline += f" → {dest} {fmt_time(br.arrival_min)}"

        rows.append({
            "Bus": br.bus.id,
            "Op": br.bus.operator.upper(),
            "Dir": direction,
            "Departs": fmt_time(br.departure_min),
            "Plan": plan_str,
            "Stops": len(br.stops),
            "Total Wait": f"{br.total_wait_min:.0f} min",
            "Arrives": fmt_time(br.arrival_min),
            "Trip Time": f"{br.total_trip_min:.0f} min",
        })

    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # Expandable detail per bus
    st.markdown("#### Detailed Timeline")
    for br in buses_to_show:
        origin = "Bengaluru" if br.bus.direction == "BK" else "Kochi"
        dest   = "Kochi"     if br.bus.direction == "BK" else "Bengaluru"
        label  = f"**{br.bus.id}** · {br.bus.operator.upper()} · {origin}→{dest} · departs {fmt_time(br.departure_min)} · arrives {fmt_time(br.arrival_min)}"
        with st.expander(label):
            st.markdown(f"**Charging plan:** {' → '.join(br.charging_plan) if br.charging_plan else 'No stops'}")
            if br.stops:
                detail_rows = []
                for stop in br.stops:
                    detail_rows.append({
                        "Station":      stop.station,
                        "Arrives":      fmt_time(stop.arrival_min),
                        "Wait":         f"{stop.wait_min:.0f} min" if stop.wait_min > 0 else "—",
                        "Charge Start": fmt_time(stop.charge_start_min),
                        "Charge End":   fmt_time(stop.charge_end_min),
                    })
                st.dataframe(pd.DataFrame(detail_rows), hide_index=True, use_container_width=True)

# ══════════════════════════════════════════════════════════════════════════════
# TAB 3 — Per-Station View
# ══════════════════════════════════════════════════════════════════════════════
with tab3:
    st.subheader("Charging Order at Each Station")
    st.markdown("<p style='color:#8b949e'>Buses listed in the order they used the charger.</p>", unsafe_allow_html=True)

    # Build lookup: bus_id -> BusResult
    bus_lookup = {br.bus.id: br for br in result.buses}

    cols = st.columns(len(result.station_order))
    for col, (station, bus_ids) in zip(cols, result.station_order.items()):
        with col:
            st.markdown(f"### Station {station}")
            if not bus_ids:
                st.markdown("<p style='color:#8b949e'>No buses</p>", unsafe_allow_html=True)
                continue

            rows = []
            for rank, bid in enumerate(bus_ids, 1):
                br   = bus_lookup[bid]
                stop = next((s for s in br.stops if s.station == station), None)
                rows.append({
                    "#":       rank,
                    "Bus":     bid,
                    "Op":      br.bus.operator.upper(),
                    "Dir":     "→KCH" if br.bus.direction == "BK" else "→BLR",
                    "Arrives": fmt_time(stop.arrival_min) if stop else "—",
                    "Wait":    f"{stop.wait_min:.0f}m"   if stop and stop.wait_min > 0 else "—",
                    "Done":    fmt_time(stop.charge_end_min) if stop else "—",
                })
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    st.markdown("---")
    st.subheader("Station Load Summary")
    load_rows = []
    for station, bus_ids in result.station_order.items():
        waits = []
        for bid in bus_ids:
            br   = bus_lookup[bid]
            stop = next((s for s in br.stops if s.station == station), None)
            if stop:
                waits.append(stop.wait_min)
        load_rows.append({
            "Station":      station,
            "Buses Served": len(bus_ids),
            "Total Wait":   f"{sum(waits):.0f} min",
            "Max Wait":     f"{max(waits):.0f} min" if waits else "—",
            "Avg Wait":     f"{sum(waits)/len(waits):.1f} min" if waits else "—",
        })
    st.dataframe(pd.DataFrame(load_rows), hide_index=True, use_container_width=True)