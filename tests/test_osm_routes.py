import networkx as nx
import pytest
from shapely.geometry import LineString

from backend.services.osm_routes import (
    OSMRouteError,
    apply_car_route,
    apply_osm_route,
    apply_taxi_then_walk_route,
)


def small_walking_graph():
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    graph.add_node(1, x=-8.0, y=31.6)
    graph.add_node(2, x=-7.999, y=31.6)
    graph.add_node(3, x=-7.998, y=31.6)
    graph.add_edge(
        1,
        2,
        length=100.0,
        travel_time=60.0,
        geometry=LineString([(-8.0, 31.6), (-7.9995, 31.6002), (-7.999, 31.6)]),
    )
    graph.add_edge(
        2,
        3,
        length=100.0,
        travel_time=60.0,
        geometry=LineString([(-7.999, 31.6), (-7.9985, 31.6002), (-7.998, 31.6)]),
    )
    return graph


def itinerary_fixture():
    return {
        "stops": [
            {
                "sequence": 1,
                "attraction_id": "first",
                "attraction_name": "First stop",
                "coordinates": {"lat": 31.6, "lon": -7.9991},
                "visit_duration_min": 20,
                "arrival_offset_min": 0,
                "departure_offset_min": 20,
            },
            {
                "sequence": 2,
                "attraction_id": "second",
                "attraction_name": "Second stop",
                "coordinates": {"lat": 31.6, "lon": -7.9981},
                "visit_duration_min": 20,
                "arrival_offset_min": 21,
                "departure_offset_min": 41,
            },
        ],
        "warnings": [],
    }


def test_routes_on_walking_edges_and_returns_geojson_geometry():
    result = apply_osm_route(
        itinerary_fixture(),
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=45,
        graph=small_walking_graph(),
    )

    assert result["total_duration_min"] == 42
    assert result["total_walking_distance_m"] == 200
    assert result["routing_provider"] == "OpenStreetMap via OSMnx"
    assert result["route_geojson"]["geometry"]["type"] == "LineString"
    route_coordinates = result["route_geojson"]["geometry"]["coordinates"]
    assert [-7.9995, 31.6002] in route_coordinates
    assert result["stops"][1]["arrival_offset_min"] == 22


@pytest.mark.parametrize(
    "routing_algorithm",
    ["dijkstra", "astar", "bidirectional_dijkstra"],
)
def test_routing_algorithms_return_same_weighted_route(routing_algorithm):
    result = apply_osm_route(
        itinerary_fixture(),
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=45,
        graph=small_walking_graph(),
        routing_algorithm=routing_algorithm,
    )

    assert result["total_duration_min"] == 42
    assert result["total_walking_distance_m"] == 200
    assert result["routing_algorithm"] == routing_algorithm


@pytest.mark.parametrize(
    "routing_algorithm",
    ["dijkstra", "astar", "bidirectional_dijkstra"],
)
def test_algorithms_choose_fastest_path_not_shortest_distance(routing_algorithm):
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    graph.add_node(1, x=-8.0, y=31.6)
    graph.add_node(2, x=-7.9995, y=31.6)
    graph.add_node(3, x=-8.0, y=31.6005)
    graph.add_node(4, x=-7.999, y=31.6)
    graph.add_edge(1, 2, length=50.0, travel_time=30.0)
    graph.add_edge(2, 4, length=50.0, travel_time=30.0)
    graph.add_edge(1, 3, length=60.0, travel_time=100.0)
    graph.add_edge(3, 4, length=130.0, travel_time=100.0)
    itinerary = {
        "stops": [
            {
                "attraction_id": "destination",
                "attraction_name": "Destination",
                "coordinates": {"lat": 31.6, "lon": -7.999},
                "visit_duration_min": 5,
            }
        ],
        "warnings": [],
    }

    result = apply_osm_route(
        itinerary,
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=30,
        graph=graph,
        routing_algorithm=routing_algorithm,
    )

    assert result["stops"][0]["leg_distance_m"] == 100
    assert result["stops"][0]["leg_travel_min"] == 1
    assert [-7.9995, 31.6] in result["route_geojson"]["geometry"]["coordinates"]


def test_trims_stops_to_respect_mapped_route_time_budget():
    result = apply_osm_route(
        itinerary_fixture(),
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=25,
        graph=small_walking_graph(),
    )

    assert len(result["stops"]) == 1
    assert result["total_duration_min"] == 21
    assert any("Removed 1 stop" in warning for warning in result["warnings"])


def test_rejects_start_too_far_from_downloaded_network():
    with pytest.raises(OSMRouteError, match="does not cover"):
        apply_osm_route(
            itinerary_fixture(),
            {"lat": 31.8, "lon": -8.0},
            time_budget_min=120,
            graph=small_walking_graph(),
        )


def test_car_mode_routes_all_legs_on_driving_graph():
    result = apply_car_route(
        itinerary_fixture(),
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=45,
        graph=small_walking_graph(),
    )

    assert result["total_duration_min"] == 42
    assert result["total_driving_distance_m"] == 200
    assert result["total_walking_distance_m"] == 0
    assert [stop["leg_mode"] for stop in result["stops"]] == ["car", "car"]


def test_car_uses_nearest_reachable_node_when_closest_is_one_way_unreachable():
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    graph.add_node(1, x=-8.0, y=31.6)
    graph.add_node(2, x=-7.999, y=31.6)
    graph.add_node(3, x=-7.998, y=31.6)
    graph.add_node(4, x=-7.9981, y=31.6)
    graph.add_edge(1, 2, length=100.0, travel_time=60.0)
    graph.add_edge(2, 4, length=100.0, travel_time=60.0)
    itinerary = {
        "stops": [
            {
                "attraction_id": "unreachable-nearest-node",
                "attraction_name": "One-way stop",
                "coordinates": {"lat": 31.6, "lon": -7.998},
                "visit_duration_min": 10,
            }
        ],
        "warnings": [],
    }

    result = apply_car_route(
        itinerary,
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=30,
        graph=graph,
    )

    assert result["total_driving_distance_m"] == 200
    assert result["stops"][0]["leg_mode"] == "car"
    assert result["stops"][0]["leg_distance_m"] == 200


def test_taxi_to_first_stop_then_walks_between_stops():
    graph = small_walking_graph()
    result = apply_taxi_then_walk_route(
        itinerary_fixture(),
        {"lat": 31.6, "lon": -8.0},
        time_budget_min=45,
        driving_graph=graph,
        walking_graph=graph,
    )

    assert result["total_duration_min"] == 42
    assert result["total_driving_distance_m"] == 100
    assert result["total_walking_distance_m"] == 100
    assert [stop["leg_mode"] for stop in result["stops"]] == [
        "taxi",
        "walking",
    ]
