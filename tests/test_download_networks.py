import networkx as nx
import pytest

from scripts.download_networks import add_walking_edge_speeds


@pytest.mark.parametrize(
    ("highway", "expected_speed_kph"),
    [
        ("residential", 4.5),
        ("footway", 4.5),
        ("pedestrian", 4.0),
        ("path", 4.0),
        ("steps", 2.5),
    ],
)
def test_walking_speed_model_overrides_motor_vehicle_defaults(
    highway,
    expected_speed_kph,
):
    graph = nx.MultiDiGraph()
    graph.graph["crs"] = "EPSG:4326"
    graph.add_node(1, x=-8.0, y=31.6)
    graph.add_node(2, x=-7.999, y=31.6)
    graph.add_edge(1, 2, length=100.0, highway=highway)

    updated = add_walking_edge_speeds(graph)

    edge = updated[1][2][0]
    assert edge["speed_kph"] == expected_speed_kph
    assert edge["travel_time"] == pytest.approx(
        100 / (expected_speed_kph / 3.6)
    )
