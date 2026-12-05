from pathlib import Path

from backend.services.recommendation import load_attractions, rank_attractions


ROOT = Path(__file__).resolve().parents[1]
ATTRACTIONS_PATH = ROOT / "data" / "marrakech" / "attractions.json"


def test_history_preference_ranks_history_match_first():
    attractions = load_attractions(ATTRACTIONS_PATH)
    ranked = rank_attractions(
        attractions,
        {"history": 5, "architecture": 1},
        limit=10,
    )

    assert ranked
    assert ranked[0]["matched_interests"]
    assert {"history", "architecture"} & set(
        ranked[0]["matched_interests"]
    )


def test_empty_preferences_are_cold_start_fallback():
    attractions = load_attractions(ATTRACTIONS_PATH)
    ranked = rank_attractions(attractions, {}, limit=5)

    assert len(ranked) == 5
    assert all(item["content_score"] == 0.0 for item in ranked)
    assert all(item["matched_interests"] == [] for item in ranked)
    assert [item["attraction"]["name"] for item in ranked] == sorted(
        [item["attraction"]["name"] for item in ranked],
        key=str.lower,
    )


def test_limit_is_validated():
    try:
        rank_attractions([], {"history": 5}, limit=0)
    except ValueError as exc:
        assert "limit" in str(exc)
    else:
        raise AssertionError("Expected ValueError for limit=0")
