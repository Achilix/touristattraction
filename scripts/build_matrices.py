import argparse
import json
from pathlib import Path

import networkx as nx
import osmnx as ox


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "marrakech"


def main():
    parser = argparse.ArgumentParser(
        description="Snap attractions to the pedestrian network and build matrices"
    )
    parser.add_argument("--max-snap-m", type=float, default=150.0)
    args = parser.parse_args()

    attractions_path = DATA_DIR / "attractions.json"
    graph_path = DATA_DIR / "walking_network.graphml"
    if not attractions_path.exists():
        raise FileNotFoundError("Run scripts/clean_attractions.py first")
    if not graph_path.exists():
        raise FileNotFoundError("Run scripts/collect_pois.py first")

    attractions = json.loads(
        attractions_path.read_text(encoding="utf-8")
    )["attractions"]
    graph = ox.load_graphml(graph_path)

    place_ids = [attraction["id"] for attraction in attractions]
    node_for = {}
    snap_distances = {}
    disconnected = []

    for attraction in attractions:
        lat = attraction["coordinates"]["lat"]
        lon = attraction["coordinates"]["lon"]
        node = ox.distance.nearest_nodes(graph, X=lon, Y=lat)
        distance = float(
            ox.distance.great_circle(
                lat,
                lon,
                graph.nodes[node]["y"],
                graph.nodes[node]["x"],
            )
        )
        node_for[attraction["id"]] = node
        snap_distances[attraction["id"]] = round(distance, 2)
        if distance > args.max_snap_m:
            disconnected.append(
                {
                    "attraction_id": attraction["id"],
                    "snap_distance_m": round(distance, 2),
                }
            )

    time_rows = []
    distance_rows = []
    no_path_pairs = 0
    for origin_id in place_ids:
        origin_node = node_for[origin_id]
        time_costs = nx.single_source_dijkstra_path_length(
            graph,
            origin_node,
            weight="travel_time",
        )
        distance_costs = nx.single_source_dijkstra_path_length(
            graph,
            origin_node,
            weight="length",
        )

        time_row = []
        distance_row = []
        for destination_id in place_ids:
            destination_node = node_for[destination_id]
            time_value = time_costs.get(destination_node)
            distance_value = distance_costs.get(destination_node)
            time_row.append(round(time_value) if time_value is not None else None)
            distance_row.append(
                round(distance_value) if distance_value is not None else None
            )
            if time_value is None or distance_value is None:
                no_path_pairs += 1
        time_rows.append(time_row)
        distance_rows.append(distance_row)

    time_output = {
        "mode": "foot",
        "unit": "seconds",
        "place_ids": place_ids,
        "durations": time_rows,
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).date().isoformat(),
        "network_source": "OpenStreetMap via OSMnx",
        "speed_model": "assumed pedestrian speed by path type",
    }
    distance_output = {
        "mode": "foot",
        "unit": "metres",
        "place_ids": place_ids,
        "distances": distance_rows,
    }

    (DATA_DIR / "walking_time_matrix.json").write_text(
        json.dumps(time_output, indent=2),
        encoding="utf-8",
    )
    (DATA_DIR / "walking_distance_matrix.json").write_text(
        json.dumps(distance_output, indent=2),
        encoding="utf-8",
    )
    (DATA_DIR / "network_snap_report.json").write_text(
        json.dumps(
            {
                "snap_distances_m": snap_distances,
                "max_snap_distance_m": args.max_snap_m,
                "large_snap_count": len(disconnected),
                "large_snap_attractions": disconnected,
                "no_path_pair_count": no_path_pairs,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(
        f"Built {len(place_ids)}x{len(place_ids)} directed matrices "
        f"with {no_path_pairs} missing paths"
    )
    print(f"Large snap warnings: {len(disconnected)}")


if __name__ == "__main__":
    main()
