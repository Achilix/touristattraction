import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import osmnx as ox


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "marrakech"


def load_study_area(path: Path):
    area = gpd.read_file(path)
    if area.crs is None:
        area = area.set_crs("EPSG:4326")
    else:
        area = area.to_crs("EPSG:4326")
    if len(area) != 1:
        raise ValueError("study_area.geojson must contain exactly one study-area feature")
    return area.geometry.iloc[0]


def main():
    parser = argparse.ArgumentParser(description="Collect raw Marrakech points of interest")
    parser.add_argument("--area", type=Path, default=DATA_DIR / "study_area.geojson")
    args = parser.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    area = load_study_area(args.area)
    retrieved_at = datetime.now(timezone.utc).date().isoformat()

    tags = {
        "tourism": ["attraction", "museum", "gallery", "viewpoint"],
        "historic": True,
        "leisure": ["garden", "park"],
        "amenity": ["marketplace", "arts_centre"],
    }
    pois = ox.features_from_polygon(area, tags)
    pois.to_file(DATA_DIR / "attractions_raw.geojson", driver="GeoJSON")

    metadata = {
        "study_area": str(args.area),
        "retrieved_at": retrieved_at,
        "sources": [
            {
                "provider": "OpenStreetMap",
                "license": "ODbL",
                "attribution": "© OpenStreetMap contributors",
            }
        ],
        "tags": tags,
        "raw_poi_count": len(pois),
    }
    (DATA_DIR / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Collected {len(pois)} raw POIs")


if __name__ == "__main__":
    main()
