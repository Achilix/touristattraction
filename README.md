# Marrakech Tourist Itinerary Pipeline

This repository starts the prototype with reproducible Marrakech POI collection and classification.

## Setup

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## First data step

1. Review `data/marrakech/study_area.geojson`.
2. Collect raw POIs:

```powershell
.\.venv\Scripts\python.exe scripts\collect_pois.py
```

3. Download walking and driving networks covering the airport and central area:

```powershell
.\.venv\Scripts\python.exe scripts\download_networks.py
```

4. Clean and rule-classify up to 275 named attractions:

```powershell
.\.venv\Scripts\python.exe scripts\clean_attractions.py
```

5. Snap POIs to the walking network and build directed matrices:

```powershell
.\.venv\Scripts\python.exe scripts\build_matrices.py
```

6. Validate catalog and matrix consistency:

```powershell
.\.venv\Scripts\python.exe scripts\validate_data.py
```

## Run recommendation API

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the interactive API.

Itinerary routes use saved OpenStreetMap walking and driving graphs via OSMnx;
no Google API key or billing account is needed. Choose walking, car, or taxi
from the preference form. Taxi mode routes to the first stop by car, then walks
between stops. Public transit displays tips only; it does not calculate transit
directions or timetables. Route finding can use Dijkstra, A*, or bidirectional Dijkstra; each minimizes
the same saved travel-time weights. A* uses an admissible great-circle-distance
heuristic. This choice affects path search only; attraction selection uses the
same time matrix and optimizer for all three. Car and walking durations use
assumed speeds and are not live traffic estimates.
The browser asks for location permission when the user selects **Use my current
location**; chosen coordinates are saved in that browser only and can also be
entered manually. A login/account system is not implemented yet.

## Run itinerary API

POST `/api/itineraries/generate` with a start coordinate, time budget, budget,
pace, interests, result limit, and an optional `routing_algorithm` of
`dijkstra`, `astar`, or `bidirectional_dijkstra` (default: `dijkstra`). The API
returns ordered stops, the selected pathfinding algorithm, route geometry, and
distance totals.

The raw OSM export is kept in `attractions_raw.geojson`; generated cleaned files are:

- `data/marrakech/attractions.json`
- `data/marrakech/attractions.geojson`
- `data/marrakech/walking_network.graphml`
- `data/marrakech/driving_network.graphml`
- `data/marrakech/mobility_area.geojson`
- `data/marrakech/metadata.json`
- `data/marrakech/classification_report.json`
