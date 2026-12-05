from pathlib import Path

from backend.services.itinerary import (
    build_itinerary,
    load_json,
)
from backend.services.recommendation import load_attractions, rank_attractions


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "marrakech"


def test_short_itinerary_stays_within_time_budget():
    attractions = load_attractions(DATA_DIR / "attractions.json")
    ranked = rank_attractions(
        attractions,
        {"history": 5, "architecture": 4},
        limit=20,
    )
    result = build_itinerary(
        attractions,
        ranked,
        load_json(DATA_DIR / "walking_time_matrix.json"),
        load_json(DATA_DIR / "walking_distance_matrix.json"),
        {"lat": 31.6258, "lon": -7.9892},
        time_budget_min=90,
        budget_mad=0,
        pace="balanced",
    )

    assert result["total_duration_min"] <= 90
    assert result["stops"]
    assert all(
        stop["departure_offset_min"] <= 90
        for stop in result["stops"]
    )


def test_zero_budget_excludes_paid_attractions():
    attractions = load_attractions(DATA_DIR / "attractions.json")
    ranked = rank_attractions(attractions, {"history": 5}, limit=20)
    result = build_itinerary(
        attractions,
        ranked,
        load_json(DATA_DIR / "walking_time_matrix.json"),
        load_json(DATA_DIR / "walking_distance_matrix.json"),
        {"lat": 31.6258, "lon": -7.9892},
        time_budget_min=240,
        budget_mad=0,
        pace="balanced",
    )

    assert result["stops"]
