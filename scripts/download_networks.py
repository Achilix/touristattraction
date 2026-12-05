import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import networkx as nx
import osmnx as ox


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "marrakech"
MOBILITY_AREA_PATH = DATA_DIR / "mobility_area.geojson"


def load_mobility_area():
    area = gpd.read_file(MOBILITY_AREA_PATH)
    if area.crs is None:
        area = area.set_crs("EPSG:4326")
    else:
        area = area.to_crs("EPSG:4326")
    if len(area) != 1:
        raise ValueError("mobility_area.geojson must contain exactly one feature")
    return area.geometry.iloc[0]


def add_walking_edge_speeds(graph: nx.MultiDiGraph) -> nx.MultiDiGraph:
    for _, _, edge_data in graph.edges(data=True):
        highway = edge_data.get("highway", [])
        highway_types = {highway} if isinstance(highway, str) else set(highway or [])
        if "steps" in highway_types:
            speed_kph = 2.5
        elif highway_types.intersection({"pedestrian", "path"}):
            speed_kph = 4.0
        else:
            speed_kph = 4.5
        edge_data["speed_kph"] = speed_kph
    return ox.routing.add_edge_travel_times(graph)


def main():
    area = load_mobility_area()

    walking_graph = ox.graph_from_polygon(
        area,
        network_type="walk",
        simplify=True,
    )
    walking_graph = add_walking_edge_speeds(walking_graph)
    ox.save_graphml(walking_graph, DATA_DIR / "walking_network.graphml")

    driving_graph = ox.graph_from_polygon(
        area,
        network_type="drive",
        simplify=True,
    )
    driving_graph = ox.routing.add_edge_speeds(
        driving_graph,
        hwy_speeds={
            "motorway": 90,
            "trunk": 70,
            "primary": 50,
            "secondary": 40,
            "tertiary": 35,
            "residential": 30,
            "unclassified": 30,
            "living_street": 15,
            "service": 15,
        },
        fallback=30,
    )
    driving_graph = ox.routing.add_edge_travel_times(driving_graph)
    ox.save_graphml(driving_graph, DATA_DIR / "driving_network.graphml")

    metadata_path = DATA_DIR / "metadata.json"
    metadata = {}
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata.update(
        {
            "mobility_area": str(MOBILITY_AREA_PATH),
            "network_generated_at": datetime.now(timezone.utc).date().isoformat(),
            "walking_network": {
                "provider": "OpenStreetMap via OSMnx",
                "nodes": walking_graph.number_of_nodes(),
                "edges": walking_graph.number_of_edges(),
                "speed_model": "walking speeds assigned to every highway class",
                "speed_assumptions_kmh": {
                    "footway": 4.5,
                    "pedestrian": 4.0,
                    "path": 4.0,
                    "steps": 2.5,
                    "fallback": 4.5,
                },
            },
            "driving_network": {
                "provider": "OpenStreetMap via OSMnx",
                "nodes": driving_graph.number_of_nodes(),
                "edges": driving_graph.number_of_edges(),
                "speed_assumptions_kmh": {
                    "motorway": 90,
                    "trunk": 70,
                    "primary": 50,
                    "secondary": 40,
                    "tertiary": 35,
                    "residential": 30,
                    "unclassified": 30,
                    "living_street": 15,
                    "service": 15,
                    "fallback": 30,
                },
            },
        }
    )
    metadata_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        "Saved walking network "
        f"({walking_graph.number_of_nodes()} nodes) and driving network "
        f"({driving_graph.number_of_nodes()} nodes)"
    )


if __name__ == "__main__":
    main()
