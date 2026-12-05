import json
from pathlib import Path

import osmnx as ox


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "marrakech"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    attractions = json.loads(
        (DATA_DIR / "attractions.json").read_text(encoding="utf-8")
    )["attractions"]
    time_data = json.loads(
        (DATA_DIR / "walking_time_matrix.json").read_text(encoding="utf-8")
    )
    distance_data = json.loads(
        (DATA_DIR / "walking_distance_matrix.json").read_text(encoding="utf-8")
    )

    ids = [attraction["id"] for attraction in attractions]
    require(ids, "Attraction catalog is empty")
    require(len(ids) == len(set(ids)), "Duplicate attraction IDs found")
    require(all(ids), "An attraction ID is empty")
    require(
        time_data["place_ids"] == ids,
        "Time-matrix place_ids do not match the attraction catalog",
    )
    require(
        distance_data["place_ids"] == ids,
        "Distance-matrix place_ids do not match the attraction catalog",
    )
    require(
        len(time_data["durations"]) == len(ids),
        "Time matrix row count does not match attraction count",
    )
    require(
        all(len(row) == len(ids) for row in time_data["durations"]),
        "Time matrix is not square",
    )
    require(
        len(distance_data["distances"]) == len(ids),
        "Distance matrix row count does not match attraction count",
    )
    require(
        all(len(row) == len(ids) for row in distance_data["distances"]),
        "Distance matrix is not square",
    )

    missing_time = sum(
        value is None
        for row in time_data["durations"]
        for value in row
    )
    missing_distance = sum(
        value is None
        for row in distance_data["distances"]
        for value in row
    )
    require(missing_time == 0, f"Time matrix has {missing_time} missing paths")
    require(
        missing_distance == 0,
        f"Distance matrix has {missing_distance} missing paths",
    )
    require(
        all(
            attraction["classification"]["method"] == "rule_based_osm_tags"
            for attraction in attractions
        ),
        "Attraction classification metadata is incomplete",
    )

    walking_graph = ox.load_graphml(DATA_DIR / "walking_network.graphml")
    implied_speeds_kph = [
        float(edge["length"]) / float(edge["travel_time"]) * 3.6
        for _, _, edge in walking_graph.edges(data=True)
        if float(edge.get("length", 0)) > 0
        and float(edge.get("travel_time", 0)) > 0
    ]
    require(implied_speeds_kph, "Walking graph has no valid travel-time edges")
    require(
        max(implied_speeds_kph) <= 4.5 + 1e-6,
        "Walking graph contains edge speeds above the 4.5 km/h model limit",
    )

    print(
        f"Validated {len(attractions)} attractions, "
        f"{len(ids)}x{len(ids)} time matrix, "
        f"{len(ids)}x{len(ids)} distance matrix, "
        "and pedestrian edge speeds"
    )


if __name__ == "__main__":
    main()
