"""
Charging Planner
================
Decides which subset of charging stations each bus must stop at, such that:
  - No segment between consecutive charges exceeds battery_range_km
  - The number of charging stops is minimised (to reduce total trip time)

Algorithm: greedy "go as far as possible" — at each point, skip to the furthest
charging station still reachable. This is optimal for minimising stops under
uniform charging (always fills to full).

The planner is direction-agnostic: it receives the bus's ordered sequence of stops
and the charging stations within that sequence.
"""

from __future__ import annotations
from .engine import RouteInfo, Physics, BusSpec


def build_charging_plan(
    bus: BusSpec,
    ordered_route: list[str],       # full stop sequence for this bus's direction
    route: RouteInfo,
    physics: Physics,
) -> list[str]:
    """
    Return the minimal ordered list of charging stations this bus should use.

    Uses a greedy algorithm: from the current position, find the furthest
    charging station reachable within battery_range_km. Charge there, repeat.
    """
    charging_stations_set = set(route.charging_stations)
    range_km = physics.battery_range_km

    plan = []
    current_idx = 0          # index in ordered_route (start = 0 = origin)
    current_range = range_km  # full charge at origin

    while current_idx < len(ordered_route) - 1:
        # Find all reachable stops from current position
        km_so_far = 0.0
        last_reachable_charger_idx = None

        for i in range(current_idx + 1, len(ordered_route)):
            a = ordered_route[i - 1]
            b = ordered_route[i]
            key = (a, b) if (a, b) in route.segments else (b, a)
            km_so_far += route.segments[key]

            if km_so_far > range_km:
                break  # can't reach here

            if b in charging_stations_set:
                last_reachable_charger_idx = i
            elif b == ordered_route[-1]:
                # Destination is reachable — no more charging needed
                last_reachable_charger_idx = None
                break

        # Can we reach the destination directly from here?
        dest_km = _distance_to(current_idx, len(ordered_route) - 1, ordered_route, route)
        if dest_km <= range_km:
            break  # done — no more charging needed

        # We must charge at the furthest reachable charger
        if last_reachable_charger_idx is None:
            # This shouldn't happen with valid inputs, but guard against it
            raise ValueError(
                f"Bus {bus.id}: no reachable charger from {ordered_route[current_idx]} "
                f"with {range_km} km range. Check route distances."
            )

        station = ordered_route[last_reachable_charger_idx]
        plan.append(station)

        # Recharge to full and advance
        current_range = range_km
        current_idx = last_reachable_charger_idx

    return plan


def _distance_to(
    from_idx: int, to_idx: int,
    ordered_route: list[str], route: RouteInfo
) -> float:
    total = 0.0
    for i in range(from_idx, to_idx):
        a = ordered_route[i]
        b = ordered_route[i + 1]
        key = (a, b) if (a, b) in route.segments else (b, a)
        total += route.segments[key]
    return total