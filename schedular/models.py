"""Shared data models — imported by both engine and planner to avoid circular imports."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class RouteInfo:
    stops: list[str]
    segments: dict[tuple[str, str], float]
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
    direction: str
    departure_min: float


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
    charging_plan: list[str]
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
    station_order: dict[str, list[str]]
    weights: dict[str, float]