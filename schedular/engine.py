"""
Bus Charging Scheduler — Core Engine
=====================================
Architecture: Discrete Event Simulation (DES) with a pluggable weighted cost function.

Key design decisions:
- Events are processed in chronological order from a priority queue.
- When multiple buses queue at a station, the NEXT bus to charge is chosen by
  scoring each candidate with cost_function.py — changing weights or adding rules
  never touches the simulation loop.
- All physical constants and weights come from the scenario data; nothing is
  hardcoded here.
"""

from __future__ import annotations
import heapq
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .planner import build_charging_plan
from .cost import score_candidate


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class RouteInfo:
    stops: list[str]
    segments: dict[tuple[str, str], float]   # (from, to) -> km
    charging_stations: list[str]
    chargers_per_station: dict[str, int]


@dataclass
class Physics:
    battery_range_km: float
    charge_time_min: float
    speed_kmh: float

    def travel_time_min(self, distance_km: float) -> float:
        return distance_km / self.speed_kmh * 60.0


@dataclass
class BusSpec:
    id: str
    operator: str
    direction: str          # "BK" = Bengaluru→Kochi, "KB" = Kochi→Bengaluru
    departure_min: float    # minutes since midnight


@dataclass
class ChargingStop:
    station: str
    arrival_min: float
    wait_min: float
    charge_start_min: float
    charge_end_min: float

    @property
    def total_delay_min(self) -> float:
        return self.wait_min


@dataclass
class BusResult:
    bus: BusSpec
    charging_plan: list[str]           # ordered stations this bus charges at
    stops: list[ChargingStop]
    departure_min: float
    arrival_min: float

    @property
    def total_wait_min(self) -> float:
        return sum(s.wait_min for s in self.stops)

    @property
    def total_trip_min(self) -> float:
        return self.arrival_min - self.departure_min


@dataclass
class SimulationResult:
    scenario_id: str
    buses: list[BusResult]
    station_order: dict[str, list[str]]   # station -> ordered list of bus IDs
    weights: dict[str, float]


# ---------------------------------------------------------------------------
# Event types for the simulation queue
# ---------------------------------------------------------------------------

# Event kinds
ARRIVE   = "ARRIVE"    # bus reaches a charging station
DEPART   = "DEPART"    # bus finishes charging and leaves
FINISH   = "FINISH"    # bus reaches final destination

@dataclass(order=True)
class Event:
    time: float
    kind: str = field(compare=False)
    bus_id: str = field(compare=False)
    station: str = field(compare=False, default="")
    extra: dict = field(compare=False, default_factory=dict)


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def run_simulation(scenario_path: str | Path) -> SimulationResult:
    """Load a scenario JSON and run the full simulation. Returns SimulationResult."""
    with open(scenario_path) as f:
        data = json.load(f)

    route   = _parse_route(data["route"])
    physics = Physics(**data["physics"])
    weights = data["weights"]
    buses   = [_parse_bus(b) for b in data["buses"]]

    # Build each bus's charging plan (which stations it must stop at)
    plans: dict[str, list[str]] = {}
    for bus in buses:
        ordered_stops = _route_stops_for_bus(bus, route)
        plans[bus.id] = build_charging_plan(
            bus, ordered_stops, route, physics
        )

    # --- Event-driven simulation ---
    # State
    charger_free_at: dict[str, float] = {s: 0.0 for s in route.charging_stations}
    # queue per station: list of (bus_id, arrival_time) waiting
    station_queue: dict[str, list[tuple[float, str]]] = {s: [] for s in route.charging_stations}
    # bus current state
    bus_state: dict[str, dict] = {}
    bus_results_map: dict[str, BusResult] = {}
    station_order: dict[str, list[str]] = {s: [] for s in route.charging_stations}

    # Operator wait accumulator for cost scoring
    operator_wait: dict[str, float] = {}

    # Initialize bus state
    for bus in buses:
        ordered_stops = _route_stops_for_bus(bus, route)
        bus_state[bus.id] = {
            "bus": bus,
            "plan": plans[bus.id],
            "plan_index": 0,
            "ordered_route": ordered_stops,
            "current_location": ordered_stops[0],  # origin
            "stops_done": [],
        }
        bus_results_map[bus.id] = BusResult(
            bus=bus,
            charging_plan=plans[bus.id],
            stops=[],
            departure_min=bus.departure_min,
            arrival_min=0.0,
        )
        operator_wait.setdefault(bus.operator, 0.0)

    # Seed event queue with first events for each bus
    eq: list[Event] = []

    for bus in buses:
        state = bus_state[bus.id]
        if not state["plan"]:
            # No charging stops — straight to destination (edge case, shouldn't
            # happen given 540 km > 240 km range, but handle gracefully)
            travel = _total_remaining_travel(bus, state["ordered_route"], state["current_location"], route, physics)
            heapq.heappush(eq, Event(
                time=bus.departure_min + travel,
                kind=FINISH,
                bus_id=bus.id,
            ))
        else:
            first_station = state["plan"][0]
            travel = _travel_to_station(
                state["current_location"], first_station,
                state["ordered_route"], route, physics
            )
            heapq.heappush(eq, Event(
                time=bus.departure_min + travel,
                kind=ARRIVE,
                bus_id=bus.id,
                station=first_station,
            ))

    # Process events
    while eq:
        event = heapq.heappop(eq)
        bus_id  = event.bus_id
        state   = bus_state[bus_id]
        bus     = state["bus"]
        result  = bus_results_map[bus_id]

        if event.kind == ARRIVE:
            station = event.station
            arrival = event.time

            # Is the charger free?
            if charger_free_at[station] <= arrival:
                # Charge immediately
                _schedule_charge(
                    bus_id, station, arrival, arrival,
                    physics, eq, state, result,
                    station_order, charger_free_at,
                    route, operator_wait
                )
            else:
                # Join queue
                heapq.heappush(station_queue[station], (arrival, bus_id))
                # Store arrival for wait calculation
                state["queued_at"] = {station: arrival}

        elif event.kind == DEPART:
            station = event.station
            depart_time = event.time

            # Advance bus to next stop or finish
            state["plan_index"] += 1
            state["current_location"] = station

            if state["plan_index"] < len(state["plan"]):
                next_station = state["plan"][state["plan_index"]]
                travel = _travel_to_station(
                    station, next_station,
                    state["ordered_route"], route, physics
                )
                heapq.heappush(eq, Event(
                    time=depart_time + travel,
                    kind=ARRIVE,
                    bus_id=bus_id,
                    station=next_station,
                ))
            else:
                # Head to final destination
                destination = state["ordered_route"][-1]
                travel = _travel_to_station(
                    station, destination,
                    state["ordered_route"], route, physics
                )
                heapq.heappush(eq, Event(
                    time=depart_time + travel,
                    kind=FINISH,
                    bus_id=bus_id,
                ))

            # Wake up queue at this station
            _process_queue(
                station, depart_time, station_queue, charger_free_at,
                bus_state, bus_results_map, station_order,
                physics, eq, route, operator_wait, weights
            )

        elif event.kind == FINISH:
            result.arrival_min = event.time

    return SimulationResult(
        scenario_id=data["id"],
        buses=list(bus_results_map.values()),
        station_order=station_order,
        weights=weights,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _schedule_charge(
    bus_id, station, arrival, charge_start,
    physics, eq, state, result,
    station_order, charger_free_at,
    route, operator_wait
):
    wait = charge_start - arrival
    charge_end = charge_start + physics.charge_time_min

    stop = ChargingStop(
        station=station,
        arrival_min=arrival,
        wait_min=wait,
        charge_start_min=charge_start,
        charge_end_min=charge_end,
    )
    result.stops.append(stop)
    station_order[station].append(bus_id)
    charger_free_at[station] = charge_end

    # Update operator wait tracker
    bus = state["bus"]
    operator_wait[bus.operator] = operator_wait.get(bus.operator, 0.0) + wait

    heapq.heappush(eq, Event(
        time=charge_end,
        kind=DEPART,
        bus_id=bus_id,
        station=station,
    ))


def _process_queue(
    station, freed_at, station_queue, charger_free_at,
    bus_state, bus_results_map, station_order,
    physics, eq, route, operator_wait, weights
):
    """Pick the best bus from the waiting queue at this station."""
    queue = station_queue[station]
    if not queue:
        return

    # Score each waiting bus and pick the best (lowest score)
    candidates = list(queue)

    best_idx = 0
    best_score = float("inf")
    for i, (arr_time, bid) in enumerate(candidates):
        bstate = bus_state[bid]
        score = score_candidate(
            bus=bstate["bus"],
            arrival_time=arr_time,
            freed_at=freed_at,
            operator_wait=operator_wait,
            weights=weights,
        )
        if score < best_score:
            best_score = score
            best_idx = i

    # Remove chosen bus from queue
    chosen_arr, chosen_id = candidates[best_idx]
    station_queue[station] = [c for j, c in enumerate(candidates) if j != best_idx]

    charge_start = freed_at
    _schedule_charge(
        chosen_id, station, chosen_arr, charge_start,
        physics, eq, bus_state[chosen_id], bus_results_map[chosen_id],
        station_order, charger_free_at,
        route, operator_wait
    )


def _route_stops_for_bus(bus: BusSpec, route: RouteInfo) -> list[str]:
    """Return the ordered list of stops this bus visits (including origin/dest)."""
    if bus.direction == "BK":
        return list(route.stops)
    else:
        return list(reversed(route.stops))


def _travel_to_station(
    from_stop: str, to_stop: str,
    ordered_route: list[str], route: RouteInfo, physics: Physics
) -> float:
    """Compute travel time in minutes from from_stop to to_stop along the route."""
    idx_from = ordered_route.index(from_stop)
    idx_to   = ordered_route.index(to_stop)
    assert idx_to > idx_from, f"Cannot travel backwards: {from_stop} → {to_stop}"
    total_km = 0.0
    for i in range(idx_from, idx_to):
        a, b = ordered_route[i], ordered_route[i + 1]
        key = (a, b) if (a, b) in route.segments else (b, a)
        total_km += route.segments[key]
    return physics.travel_time_min(total_km)


def _total_remaining_travel(
    bus: BusSpec, ordered_route: list[str],
    current: str, route: RouteInfo, physics: Physics
) -> float:
    return _travel_to_station(current, ordered_route[-1], ordered_route, route, physics)


def _parse_route(d: dict) -> RouteInfo:
    segs = {}
    for s in d["segments"]:
        segs[(s["from"], s["to"])] = s["distance_km"]
        segs[(s["to"], s["from"])] = s["distance_km"]   # bidirectional lookup
    return RouteInfo(
        stops=d["stops"],
        segments=segs,
        charging_stations=d["charging_stations"],
        chargers_per_station=d.get("chargers_per_station", {s: 1 for s in d["charging_stations"]}),
    )


def _parse_bus(d: dict) -> BusSpec:
    h, m = map(int, d["departure"].split(":"))
    return BusSpec(
        id=d["id"],
        operator=d["operator"],
        direction=d["direction"],
        departure_min=h * 60.0 + m,
    )