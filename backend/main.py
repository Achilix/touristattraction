from fastapi import FastAPI, Query
from fastapi import HTTPException
from pathlib import Path
from fastapi.middleware.cors import CORSMiddleware

from backend.services.recommendation import load_attractions, rank_attractions
from backend.schemas.recommendation import (
    RankedAttraction,
    RecommendationRequest,
)
from backend.schemas.itinerary import ItineraryRequest
from backend.services.itinerary import build_itinerary, load_json
from backend.services.osm_routes import (
    OSMRouteError,
    apply_car_route,
    apply_osm_route,
    apply_taxi_then_walk_route,
    load_driving_graph,
    load_walking_graph,
)


ROOT = Path(__file__).resolve().parents[1]
ATTRACTIONS_PATH = ROOT / "data" / "marrakech" / "attractions.json"
TIME_MATRIX_PATH = ROOT / "data" / "marrakech" / "walking_time_matrix.json"
DISTANCE_MATRIX_PATH = ROOT / "data" / "marrakech" / "walking_distance_matrix.json"
WALKING_GRAPH_PATH = ROOT / "data" / "marrakech" / "walking_network.graphml"
DRIVING_GRAPH_PATH = ROOT / "data" / "marrakech" / "driving_network.graphml"

app = FastAPI(
    title="Marrakech Tourist Itinerary API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/attractions")
def attractions(limit: int = Query(default=100, ge=1, le=275)):
    all_attractions = load_attractions(ATTRACTIONS_PATH)
    return all_attractions[:limit]


@app.post("/api/recommendations", response_model=list[RankedAttraction])
def recommendations(request: RecommendationRequest):
    attractions = load_attractions(ATTRACTIONS_PATH)
    return rank_attractions(
        attractions,
        request.interests,
        limit=request.limit,
    )


@app.post("/api/itineraries/generate")
def generate_itinerary(request: ItineraryRequest):
    attractions = load_attractions(ATTRACTIONS_PATH)
    ranked = rank_attractions(
        attractions,
        request.interests,
        limit=request.limit,
    )
    time_matrix = load_json(TIME_MATRIX_PATH)
    distance_matrix = load_json(DISTANCE_MATRIX_PATH)
    itinerary = build_itinerary(
        attractions=attractions,
        ranked=ranked,
        time_matrix=time_matrix,
        distance_matrix=distance_matrix,
        start=request.start.model_dump(),
        time_budget_min=request.time_budget_min,
        budget_mad=request.budget_mad,
        pace=request.pace,
    )
    try:
        start = request.start.model_dump()
        if request.transport_mode == "car":
            driving_graph = load_driving_graph(str(DRIVING_GRAPH_PATH))
            itinerary = apply_car_route(
                itinerary,
                start=start,
                time_budget_min=request.time_budget_min,
                graph=driving_graph,
                routing_algorithm=request.routing_algorithm,
            )
        elif request.transport_mode == "taxi":
            walking_graph = load_walking_graph(str(WALKING_GRAPH_PATH))
            driving_graph = load_driving_graph(str(DRIVING_GRAPH_PATH))
            itinerary = apply_taxi_then_walk_route(
                itinerary,
                start=start,
                time_budget_min=request.time_budget_min,
                driving_graph=driving_graph,
                walking_graph=walking_graph,
                routing_algorithm=request.routing_algorithm,
            )
        elif request.transport_mode == "public_transit":
            if itinerary["stops"]:
                first_stop_name = itinerary["stops"][0]["attraction_name"]
                walk_start = itinerary["stops"][0]["coordinates"]
                walking_graph = load_walking_graph(str(WALKING_GRAPH_PATH))
                itinerary = apply_osm_route(
                    itinerary,
                    start=walk_start,
                    time_budget_min=request.time_budget_min,
                    graph=walking_graph,
                    routing_algorithm=request.routing_algorithm,
                )
                itinerary["routing_provider"] = "OpenStreetMap walking route after transit access"
                itinerary["transport_tips"] = [
                    "Transit directions, departure times, and fares are not calculated.",
                    (
                        f"Use a local transit service to reach {first_stop_name}; "
                        "the mapped route starts there."
                        if itinerary["stops"]
                        else "No walking stops fit within the requested time budget."
                    ),
                ]
                if itinerary["stops"]:
                    itinerary["warnings"].append(
                        "Public-transit access to the first stop is not routed "
                        "or included in itinerary time."
                    )
            else:
                itinerary["routing_provider"] = "Public-transit tips only; no walking stops fit"
                itinerary["route_geojson"] = None
                itinerary["transport_tips"] = [
                    "Transit directions, departure times, and fares are not calculated."
                ]
        else:
            walking_graph = load_walking_graph(str(WALKING_GRAPH_PATH))
            itinerary = apply_osm_route(
                itinerary,
                start=start,
                time_budget_min=request.time_budget_min,
                graph=walking_graph,
                routing_algorithm=request.routing_algorithm,
            )
    except OSMRouteError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    itinerary.setdefault("total_walking_distance_m", 0)
    itinerary.setdefault("total_driving_distance_m", 0)
    return {
        "itinerary_id": "demo-001",
        "transport_mode": request.transport_mode,
        **itinerary,
        "routing_algorithm": request.routing_algorithm,
    }
