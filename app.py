import streamlit as st
import json
import pandas as pd

# -----------------------------
# PAGE CONFIG
# -----------------------------
st.set_page_config(
    page_title="Bus Charging Scheduler",
    layout="wide"
)

st.title("🚌 Bus Charging Scheduler")

# -----------------------------
# SCENARIO DROPDOWN
# -----------------------------
scenario = st.selectbox(
    "Select Scenario",
    [
        "scenario_1",
        "scenario_2",
        "scenario_3",
        "scenario_4",
        "scenario_5"
    ]
)

# -----------------------------
# LOAD JSON FILE
# -----------------------------
file_path = f"scenarios/{scenario}.json"

with open(file_path, "r") as file:
    data = json.load(file)

# -----------------------------
# SHOW SCENARIO INFO
# -----------------------------
st.header("📌 Scenario Information")

col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        "Individual Weight",
        data["weights"]["individual"]
    )

with col2:
    st.metric(
        "Operator Weight",
        data["weights"]["operator"]
    )

with col3:
    st.metric(
        "Overall Weight",
        data["weights"]["overall"]
    )

# -----------------------------
# SHOW BUS DATA
# -----------------------------
st.header("🚌 Bus Data")

bus_df = pd.DataFrame(data["buses"])

st.dataframe(
    bus_df,
    use_container_width=True
)

# -----------------------------
# SIMPLE CHARGING PLAN
# -----------------------------
st.header("⚡ Generated Charging Schedule")

results = []

for bus in data["buses"]:

    # Dummy scheduling logic
    # Later you can replace this with engine.py logic

    charging_stations = ["B", "D"]

    results.append({
        "Bus ID": bus["id"],
        "Operator": bus["operator"],
        "Direction": bus["direction"],
        "Departure": bus["departure"],
        "Charging Stations": " → ".join(charging_stations),
        "Total Wait": "0 min",
        "Final Arrival": "06:00"
    })

schedule_df = pd.DataFrame(results)

st.dataframe(
    schedule_df,
    use_container_width=True
)

# -----------------------------
# STATION VIEW
# -----------------------------
st.header("🔌 Station Charging Order")

stations = {
    "A": [],
    "B": [],
    "C": [],
    "D": []
}

for bus in data["buses"]:
    stations["B"].append(bus["id"])
    stations["D"].append(bus["id"])

for station, buses in stations.items():

    st.subheader(f"Station {station}")

    if buses:
        station_df = pd.DataFrame({
            "Charging Order": range(1, len(buses)+1),
            "Bus": buses
        })

        st.table(station_df)

    else:
        st.write("No buses scheduled")

# -----------------------------
# RAW JSON VIEW
# -----------------------------
with st.expander("📂 View Raw Scenario JSON"):
    st.json(data)