from typing import Literal

from pydantic import BaseModel, Field


class Coordinate(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class ItineraryRequest(BaseModel):
    start: Coordinate
    time_budget_min: int = Field(ge=30, le=480)
    budget_mad: float | None = Field(default=None, ge=0)
    pace: str = "balanced"
    interests: dict[str, float] = Field(default_factory=dict)
    limit: int = Field(default=12, ge=1, le=100)
    transport_mode: Literal["walking", "car", "taxi", "public_transit"] = "walking"
    routing_algorithm: Literal[
        "dijkstra",
        "astar",
        "bidirectional_dijkstra",
    ] = "dijkstra"
