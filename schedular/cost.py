"""
Cost Function — Weighted Scoring for Charger Queue Priority
============================================================
This is the ONLY place where scheduling priorities are defined.

To change a weight: edit the scenario JSON (weights.individual, weights.operator,
weights.overall). The engine reads them at runtime — no code change needed.

To add a new rule: add a new term below (e.g., time_of_day_penalty, priority_bus_bonus).
The engine passes this function the candidate bus and context; return a lower score
to give a bus higher priority.

Score interpretation: LOWER = higher priority (bus charges sooner).
"""

from __future__ import annotations


def score_candidate(
    bus,                         # BusSpec
    arrival_time: float,         # when this bus arrived at the station (min)
    freed_at: float,             # when the charger becomes free (min)
    operator_wait: dict,         # accumulated wait per operator so far (min)
    weights: dict,               # {"individual": float, "operator": float, "overall": float}
) -> float:
    """
    Compute a priority score for a bus waiting in a station queue.
    Lower score = higher priority = charges first.

    Three components, each multiplied by its weight:

    1. individual  — how long THIS bus has already been waiting.
       Longer wait → lower score → goes sooner (FCFS-like fairness).

    2. operator    — average accumulated wait across THIS operator's buses.
       Higher operator burden → lower score → that operator's buses get relief.

    3. overall     — estimated additional delay if this bus waits one more slot.
       We approximate as the charge_time (25 min) — a bus that has charged more
       already is less time-sensitive, so we discount by stops_done count.
       This gently prefers buses that are earlier in their journey.
    """

    w_ind = weights.get("individual", 1.0)
    w_op  = weights.get("operator",   1.0)
    w_ov  = weights.get("overall",    1.0)

    # --- Individual wait penalty ---
    # Waiting since arrival; negated so longer wait → lower score
    wait_so_far = freed_at - arrival_time          # how long they'd have waited
    individual_term = -wait_so_far * w_ind

    # --- Operator fairness penalty ---
    # Buses from operators that have collectively waited more get priority
    op_total_wait = operator_wait.get(bus.operator, 0.0)
    operator_term = -op_total_wait * w_op

    # --- Overall network efficiency term ---
    # Buses that are further behind schedule contribute more to total delay.
    # We penalise lateness: a bus that arrived early (arrival_time is small)
    # is less urgent; one that arrived late (lots of waits already) is more urgent.
    # Proxy: departure_min is the baseline; how far behind is this bus?
    lateness = arrival_time - bus.departure_min    # elapsed time since departure
    overall_term = -lateness * w_ov

    score = individual_term + operator_term + overall_term

    # -----------------------------------------------------------------------
    # EXTENSION POINT — add new terms here, e.g.:
    #
    # priority_bonus = -999 if getattr(bus, "is_priority", False) else 0
    # score += priority_bonus
    #
    # time_of_use_cost = electricity_rate(freed_at) * w_tou
    # score += time_of_use_cost
    # -----------------------------------------------------------------------

    return score