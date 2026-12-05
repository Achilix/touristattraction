import math
from functools import lru_cache
from pathlib import Path
from typing import Literal

import networkx as nx
import osmnx as ox


RoutingAlgorithm = Literal["dijkstra", "astar", "bidirectional_dijkstra"]
MAX_SNAP_DISTANCE_M = 600.0
MAX_DRIVE_SNAP_DISTANCE_M = 800.0
SNAP_WARNING_DISTANCE_M = 75.0


class OSMRouteError(Exception):
    pass


@lru_cache(maxsize=1)
def load_walking_graph(path: str) -> nx.MultiDiGraph:
    graph_path = Path(path)
    if not graph_path.exists():
        raise FileNotFoundError(f"Walking network not found: {graph_path}")
    return ox.load_graphml(graph_path)


@lru_cache(maxsize=1)
def load_driving_graph(path: str) -> nx.MultiDiGraph:
    graph_path = Path(path)
    if not graph_path.exists():
        raise FileNotFoundError(
            f"Driving network not found: {graph_path}. "
            "Run scripts/download_networks.py first."
        )
    return ox.load_graphml(graph_path)


@lru_cache(maxsize=8)
def _maximum_travel_speed_mps(graph: nx.MultiDiGraph) -> float:
    return max(
        (
            float(edge_data["length"]) / float(edge_data["travel_time"])
            for _, _, edge_data in graph.edges(data=True)
            if float(edge_data.get("length", 0)) > 0
            and float(edge_data.get("travel_time", 0)) > 0
        ),
        default=0.0,
    )


def _snap_node(
    graph: nx.MultiDiGraph,
    point: dict,
    max_snap_distance_m: float,
) -> tuple[int, float]:
    node = ox.distance.nearest_nodes(
        graph,
        X=point["lon"],
        Y=point["lat"],
    )
    node_data = graph.nodes[node]
    distance = float(
        ox.distance.great_circle(
            point["lat"],
            point["lon"],
            node_data["y"],
            node_data["x"],
        )
    )
    if distance > max_snap_distance_m:
        raise OSMRouteError(
            f"Location is {round(distance)} m from the mapped network, beyond "
            f"the {round(max_snap_distance_m)} m limit. The current network "
            "does not cover this location."
        )
    return node, distance


def _snap_reachable_node(
    graph: nx.MultiDiGraph,
    point: dict,
    origin: int,
    max_snap_distance_m: float,
) -> tuple[int, float]:
    reachable_nodes = nx.descendants(graph, origin)
    reachable_nodes.add(origin)
    latitude_scale = math.cos(math.radians(point["lat"]))
    node = min(
        reachable_nodes,
        key=lambda candidate: (
            (graph.nodes[candidate]["x"] - point["lon"]) ** 2
            * latitude_scale**2
            + (graph.nodes[candidate]["y"] - point["lat"]) ** 2
        ),
    )
    node_data = graph.nodes[node]
    distance = float(
        ox.distance.great_circle(
            point["lat"],
            point["lon"],
            node_data["y"],
            node_data["x"],
        )
    )
    if distance > max_snap_distance_m:
        raise OSMRouteError(
            f"Location is {round(distance)} m from the mapped network, beyond "
            f"the {round(max_snap_distance_m)} m limit. The current network "
            "does not cover this location."
        )
    return node, distance


def _edge_coordinates(
    graph: nx.MultiDiGraph,
    origin: int,
    destination: int,
    edge_data: dict,
) -> list[tuple[float, float]]:
    geometry = edge_data.get("geometry")
    if geometry is None:
        return [
            (graph.nodes[origin]["x"], graph.nodes[origin]["y"]),
            (graph.nodes[destination]["x"], graph.nodes[destination]["y"]),
        ]

    if geometry.geom_type == "LineString":
        coordinates = list(geometry.coords)
    elif geometry.geom_type == "MultiLineString":
        coordinates = [
            coordinate
            for line in geometry.geoms
            for coordinate in line.coords
        ]
    else:
        raise OSMRouteError(
            f"Unsupported walking-edge geometry: {geometry.geom_type}"
        )

    start = (graph.nodes[origin]["x"], graph.nodes[origin]["y"])
    end = (graph.nodes[destination]["x"], graph.nodes[destination]["y"])
    forward_error = (
        (coordinates[0][0] - start[0]) ** 2
        + (coordinates[0][1] - start[1]) ** 2
        + (coordinates[-1][0] - end[0]) ** 2
        + (coordinates[-1][1] - end[1]) ** 2
    )
    reverse_error = (
        (coordinates[-1][0] - start[0]) ** 2
        + (coordinates[-1][1] - start[1]) ** 2
        + (coordinates[0][0] - end[0]) ** 2
        + (coordinates[0][1] - end[1]) ** 2
    )
    if reverse_error < forward_error:
        coordinates.reverse()
    return [(coordinate[0], coordinate[1]) for coordinate in coordinates]


def _route_between(
    graph: nx.MultiDiGraph,
    origin: int,
    destination: int,
    routing_algorithm: RoutingAlgorithm = "dijkstra",
) -> tuple[int, int, list[tuple[float, float]]]:
    try:
        if routing_algorithm == "dijkstra":
            route = nx.dijkstra_path(
                graph,
                origin,
                destination,
                weight="travel_time",
            )
        elif routing_algorithm == "bidirectional_dijkstra":
            _, route = nx.bidirectional_dijkstra(
                graph,
                origin,
                destination,
                weight="travel_time",
            )
        elif routing_algorithm == "astar":
            goal = graph.nodes[destination]
            max_speed_mps = _maximum_travel_speed_mps(graph)

            def heuristic(node: int, _: int) -> float:
                if max_speed_mps == 0:
                    return 0.0
                node_data = graph.nodes[node]
                distance_m = ox.distance.great_circle(
                    node_data["y"],
                    node_data["x"],
                    goal["y"],
                    goal["x"],
                )
                return float(distance_m) / max_speed_mps

            route = nx.astar_path(
                graph,
                origin,
                destination,
                heuristic=heuristic,
                weight="travel_time",
            )
        else:
            raise ValueError(f"Unsupported routing algorithm: {routing_algorithm}")
    except (nx.NetworkXNoPath, nx.NodeNotFound) as exc:
        raise OSMRouteError("No mapped route connects the selected stops.") from exc

    time_seconds = 0.0
    distance_metres = 0.0
    coordinates = [
        (graph.nodes[origin]["x"], graph.nodes[origin]["y"])
    ]
    for source, target in zip(route, route[1:]):
        edges = graph[source][target]
        edge_data = min(
            edges.values(),
            key=lambda edge: edge.get("travel_time", math.inf),
        )
        time_seconds += float(edge_data["travel_time"])
        distance_metres += float(edge_data["length"])
        edge_coordinates = _edge_coordinates(
            graph,
            source,
            target,
            edge_data,
        )
        coordinates.extend(edge_coordinates[1:])

    return (
        math.ceil(time_seconds),
        round(distance_metres),
        coordinates,
    )


def _calculate_route(
    graph: nx.MultiDiGraph,
    start: dict,
    stops: list[dict],
    mode: str = "walking",
    max_snap_distance_m: float = MAX_SNAP_DISTANCE_M,
    routing_algorithm: RoutingAlgorithm = "dijkstra",
) -> dict:
    start_node, start_snap = _snap_node(
        graph,
        start,
        max_snap_distance_m,
    )
    route_coordinates = [(start["lon"], start["lat"])]
    legs = []
    current_node = start_node
    for stop in stops:
        stop_node, snap_distance = _snap_node(
            graph,
            stop["coordinates"],
            max_snap_distance_m,
        )
        if not nx.has_path(graph, current_node, stop_node):
            stop_node, snap_distance = _snap_reachable_node(
                graph,
                stop["coordinates"],
                current_node,
                max_snap_distance_m,
            )
        duration, distance, edge_coordinates = _route_between(
            graph,
            current_node,
            stop_node,
            routing_algorithm,
        )
        route_coordinates.extend(edge_coordinates)
        route_coordinates.append(
            (stop["coordinates"]["lon"], stop["coordinates"]["lat"])
        )
        legs.append(
            {
                "duration_sec": duration,
                "distance_m": distance,
                "snap_distance_m": round(snap_distance, 1),
                "mode": mode,
            }
        )
        current_node = stop_node

    return {
        "legs": legs,
        "coordinates": route_coordinates,
        "start_snap_distance_m": round(start_snap, 1),
    }


def _calculate_taxi_route(
    start: dict,
    stops: list[dict],
    driving_graph: nx.MultiDiGraph,
    walking_graph: nx.MultiDiGraph,
    routing_algorithm: RoutingAlgorithm = "dijkstra",
) -> dict:
    first_stop = stops[0]
    start_node, start_snap = _snap_node(
        driving_graph,
        start,
        MAX_DRIVE_SNAP_DISTANCE_M,
    )
    first_drive_node, first_drive_snap = _snap_node(
        driving_graph,
        first_stop["coordinates"],
        MAX_DRIVE_SNAP_DISTANCE_M,
    )
    duration, distance, edge_coordinates = _route_between(
        driving_graph,
        start_node,
        first_drive_node,
        routing_algorithm,
    )
    coordinates = [(start["lon"], start["lat"])]
    coordinates.extend(edge_coordinates)
    coordinates.append(
        (first_stop["coordinates"]["lon"], first_stop["coordinates"]["lat"])
    )
    legs = [
        {
            "duration_sec": duration,
            "distance_m": distance,
            "snap_distance_m": round(first_drive_snap, 1),
            "mode": "taxi",
        }
    ]

    previous_node, previous_snap = _snap_node(
        walking_graph,
        first_stop["coordinates"],
        MAX_SNAP_DISTANCE_M,
    )
    legs[0]["walking_snap_distance_m"] = round(previous_snap, 1)

    for stop in stops[1:]:
        next_node, snap_distance = _snap_node(
            walking_graph,
            stop["coordinates"],
            MAX_SNAP_DISTANCE_M,
        )
        duration, distance, edge_coordinates = _route_between(
            walking_graph,
            previous_node,
            next_node,
            routing_algorithm,
        )
        coordinates.extend(edge_coordinates)
        coordinates.append(
            (stop["coordinates"]["lon"], stop["coordinates"]["lat"])
        )
        legs.append(
            {
                "duration_sec": duration,
                "distance_m": distance,
                "snap_distance_m": round(snap_distance, 1),
                "mode": "walking",
            }
        )
        previous_node = next_node

    return {
        "legs": legs,
        "coordinates": coordinates,
        "start_snap_distance_m": round(start_snap, 1),
    }


def _apply_route(
    itinerary: dict,
    time_budget_min: int,
    route_builder,
    provider: str,
    mode_description: str,
    routing_algorithm: RoutingAlgorithm,
) -> dict:
    stops = itinerary["stops"]
    if not stops:
        itinerary["route_geojson"] = None
        itinerary["routing_provider"] = provider
        itinerary["routing_algorithm"] = routing_algorithm
        itinerary["total_walking_distance_m"] = 0
        itinerary["total_driving_distance_m"] = 0
        return itinerary

    removed_stops = 0
    while stops:
        route = route_builder(stops)
        route_duration_min = sum(
            math.ceil(leg["duration_sec"] / 60) for leg in route["legs"]
        )
        visit_min = sum(stop["visit_duration_min"] for stop in stops)
        if route_duration_min + visit_min <= time_budget_min:
            break
        stops.pop()
        removed_stops += 1

    warnings = itinerary.setdefault("warnings", [])
    if removed_stops:
        warnings.append(
            f"Removed {removed_stops} stop(s) because mapped routes "
            "exceeded the time budget."
        )
    if not stops:
        warnings.append(
            "No stops fit within the requested time budget using mapped routes."
        )
        itinerary["stops"] = []
        itinerary["total_duration_min"] = 0
        itinerary["total_walking_distance_m"] = 0
        itinerary["total_driving_distance_m"] = 0
        itinerary["route_geojson"] = None
        itinerary["routing_provider"] = provider
        itinerary["routing_algorithm"] = routing_algorithm
        return itinerary

    if route["start_snap_distance_m"] > SNAP_WARNING_DISTANCE_M:
        warnings.append(
            "Your start point was snapped "
            f"{route['start_snap_distance_m']} m to the mapped network."
        )
    for stop, leg in zip(stops, route["legs"]):
        if leg["snap_distance_m"] > SNAP_WARNING_DISTANCE_M:
            warnings.append(
                f"{stop['attraction_name']} is "
                f"{leg['snap_distance_m']} m from the mapped network."
            )
        if leg.get("walking_snap_distance_m", 0) > SNAP_WARNING_DISTANCE_M:
            warnings.append(
                f"{stop['attraction_name']} is "
                f"{leg['walking_snap_distance_m']} m from the walking network."
            )

    elapsed_min = 0
    total_walking_distance = 0
    total_driving_distance = 0
    for sequence, (stop, leg) in enumerate(
        zip(stops, route["legs"]),
        start=1,
    ):
        leg_min = math.ceil(leg["duration_sec"] / 60)
        elapsed_min += leg_min
        stop["sequence"] = sequence
        stop["leg_walk_min"] = leg_min if leg["mode"] == "walking" else 0
        stop["leg_travel_min"] = leg_min
        stop["leg_mode"] = leg["mode"]
        stop["leg_distance_m"] = leg["distance_m"]
        stop["arrival_offset_min"] = elapsed_min
        stop["departure_offset_min"] = elapsed_min + stop["visit_duration_min"]
        elapsed_min += stop["visit_duration_min"]
        if leg["mode"] == "walking":
            total_walking_distance += leg["distance_m"]
        else:
            total_driving_distance += leg["distance_m"]

    coordinates = route["coordinates"]
    itinerary["stops"] = stops
    itinerary["total_duration_min"] = elapsed_min
    itinerary["total_walking_distance_m"] = total_walking_distance
    itinerary["total_driving_distance_m"] = total_driving_distance
    itinerary["route_geojson"] = {
        "type": "Feature",
        "properties": {
            "provider": provider,
            "mode": mode_description,
            "algorithm": routing_algorithm,
            "time_estimate": "assumed speeds; not live",
        },
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [longitude, latitude] for longitude, latitude in coordinates
            ],
        },
    }
    itinerary["routing_provider"] = provider
    itinerary["routing_algorithm"] = routing_algorithm
    warnings.append(
        "Travel times are estimates based on assumed speeds, not live conditions."
    )
    itinerary["warnings"] = list(dict.fromkeys(warnings))
    return itinerary


def apply_osm_route(
    itinerary: dict,
    start: dict,
    time_budget_min: int,
    graph: nx.MultiDiGraph,
    routing_algorithm: RoutingAlgorithm = "dijkstra",
) -> dict:
    return _apply_route(
        itinerary,
        time_budget_min,
        lambda stops: _calculate_route(
            graph,
            start,
            stops,
            routing_algorithm=routing_algorithm,
        ),
        "OpenStreetMap via OSMnx",
        "walking",
        routing_algorithm,
    )


def apply_car_route(
    itinerary: dict,
    start: dict,
    time_budget_min: int,
    graph: nx.MultiDiGraph,
    routing_algorithm: RoutingAlgorithm = "dijkstra",
) -> dict:
    return _apply_route(
        itinerary,
        time_budget_min,
        lambda stops: _calculate_route(
            graph,
            start,
            stops,
            mode="car",
            max_snap_distance_m=MAX_DRIVE_SNAP_DISTANCE_M,
            routing_algorithm=routing_algorithm,
        ),
        "OpenStreetMap via OSMnx (car)",
        "driving",
        routing_algorithm,
    )


def apply_taxi_then_walk_route(
    itinerary: dict,
    start: dict,
    time_budget_min: int,
    driving_graph: nx.MultiDiGraph,
    walking_graph: nx.MultiDiGraph,
    routing_algorithm: RoutingAlgorithm = "dijkstra",
) -> dict:
    return _apply_route(
        itinerary,
        time_budget_min,
        lambda stops: _calculate_taxi_route(
            start,
            stops,
            driving_graph,
            walking_graph,
            routing_algorithm,
        ),
        "Taxi to first stop, then walking (OpenStreetMap via OSMnx)",
        "taxi then walking",
        routing_algorithm,
    )
