import json
import math
from pathlib import Path


PACE_VISIT_MULTIPLIER = {
    "relaxed": 1.25,
    "balanced": 1.0,
    "fast": 0.75,
}
DEFAULT_VISIT_MIN = 45


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def haversine_seconds(origin: dict, attraction: dict) -> int:
    lat1 = math.radians(origin["lat"])
    lon1 = math.radians(origin["lon"])
    lat2 = math.radians(attraction["coordinates"]["lat"])
    lon2 = math.radians(attraction["coordinates"]["lon"])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    value = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    metres = 6371000 * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))
    return round((metres / 4000) * 3600)


def visit_duration(attraction: dict, pace: str) -> int:
    value = attraction.get("visit_duration_min")
    duration = value if isinstance(value, (int, float)) else DEFAULT_VISIT_MIN
    return max(5, round(duration * PACE_VISIT_MULTIPLIER.get(pace, 1.0)))


def build_itinerary(
    attractions: list[dict],
    ranked: list[dict],
    time_matrix: dict,
    distance_matrix: dict,
    start: dict,
    time_budget_min: int,
    budget_mad: float | None,
    pace: str,
) -> dict:
    place_ids = time_matrix["place_ids"]
    positions = {place_id: index for index, place_id in enumerate(place_ids)}
    attractions_by_id = {attraction["id"]: attraction for attraction in attractions}

    candidates = []
    for ranked_item in ranked:
        attraction = ranked_item["attraction"]
        attraction_id = attraction["id"]
        if attraction_id not in positions:
            continue
        price = attraction.get("ticket_price_mad")
        if isinstance(price, (int, float)):
            if budget_mad is not None and price > budget_mad:
                continue
        candidates.append(
            {
                "attraction": attraction,
                "score": ranked_item["content_score"],
                "visit_min": visit_duration(attraction, pace),
            }
        )

    selected_ids = []
    used_min = 0
    spent_mad = 0.0
    remaining = time_budget_min

    while remaining > 0 and candidates:
        best = None
        best_density = -1.0
        for candidate in candidates:
            attraction = candidate["attraction"]
            if selected_ids:
                previous_id = selected_ids[-1]
                row = positions[previous_id]
                column = positions[attraction["id"]]
                leg_sec = time_matrix["durations"][row][column]
            else:
                leg_sec = haversine_seconds(start, attraction)

            leg_min = math.ceil((leg_sec or 0) / 60)
            cost_min = leg_min + candidate["visit_min"]
            if cost_min > remaining:
                continue

            price = attraction.get("ticket_price_mad")
            price_value = price if isinstance(price, (int, float)) else 0.0
            if budget_mad is not None and spent_mad + price_value > budget_mad:
                continue

            density = candidate["score"] / max(cost_min, 1)
            if density > best_density:
                best_density = density
                best = (candidate, leg_min, price_value)

        if best is None:
            break

        candidate, leg_min, price_value = best
        selected_ids.append(candidate["attraction"]["id"])
        used_min += leg_min + candidate["visit_min"]
        remaining = time_budget_min - used_min
        spent_mad += price_value
        candidates.remove(candidate)

    selected_ids = two_opt(
        selected_ids,
        time_matrix,
        start,
        attractions_by_id,
    )

    stops = []
    arrival_offset = 0
    total_walking_distance = 0
    warnings = []

    for sequence, attraction_id in enumerate(selected_ids, start=1):
        attraction = attractions_by_id[attraction_id]
        visit_min = visit_duration(attraction, pace)

        if sequence == 1:
            leg_sec = haversine_seconds(start, attraction)
            leg_distance = 0
        else:
            previous_id = selected_ids[sequence - 2]
            row = positions[previous_id]
            column = positions[attraction_id]
            leg_sec = time_matrix["durations"][row][column]
            leg_distance = distance_matrix["distances"][row][column]
            if leg_sec is None:
                warnings.append(
                    f"No pedestrian path found between {previous_id} and {attraction_id}"
                )
                leg_sec = 0
            if leg_distance is None:
                leg_distance = 0

        leg_min = math.ceil((leg_sec or 0) / 60)
        arrival_offset += leg_min
        total_walking_distance += leg_distance or 0
        price = attraction.get("ticket_price_mad")
        if not isinstance(price, (int, float)):
            warnings.append(
                f"Ticket price is unverified for {attraction['name']}"
            )
        if attraction.get("opening_hours") is None:
            warnings.append(
                f"Opening hours are unverified for {attraction['name']}"
            )

        stops.append(
            {
                "sequence": sequence,
                "attraction_id": attraction_id,
                "attraction_name": attraction["name"],
                "coordinates": attraction["coordinates"],
                "leg_walk_min": leg_min,
                "visit_duration_min": visit_min,
                "arrival_offset_min": arrival_offset,
                "departure_offset_min": arrival_offset + visit_min,
            }
        )
        arrival_offset += visit_min

    if spent_mad == 0:
        estimated_spend = None
    else:
        estimated_spend = round(spent_mad, 2)

    return {
        "total_duration_min": arrival_offset,
        "total_walking_distance_m": total_walking_distance,
        "estimated_spend_mad": estimated_spend,
        "stops": stops,
        "warnings": list(dict.fromkeys(warnings)),
    }


def route_cost(
    route_ids: list[str],
    time_matrix: dict,
    start: dict,
    attractions_by_id: dict,
) -> int:
    if not route_ids:
        return 0
    positions = {place_id: index for index, place_id in enumerate(time_matrix["place_ids"])}
    cost = haversine_seconds(start, attractions_by_id[route_ids[0]])
    for previous_id, next_id in zip(route_ids, route_ids[1:]):
        value = time_matrix["durations"][positions[previous_id]][positions[next_id]]
        cost += value or 0
    return cost


def two_opt(
    route_ids: list[str],
    time_matrix: dict,
    start: dict,
    attractions_by_id: dict,
) -> list[str]:
    route = route_ids.copy()
    if len(route) < 3:
        return route

    improved = True
    while improved:
        improved = False
        current_cost = route_cost(route, time_matrix, start, attractions_by_id)
        for left in range(len(route) - 1):
            for right in range(left + 1, len(route)):
                candidate = route[:left] + route[left:right + 1][::-1] + route[right + 1:]
                candidate_cost = route_cost(
                    candidate,
                    time_matrix,
                    start,
                    attractions_by_id,
                )
                if candidate_cost < current_cost:
                    route = candidate
                    improved = True
                    break
            if improved:
                break
    return route
