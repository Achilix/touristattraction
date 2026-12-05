import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "marrakech"

RULES = [
    ("history", ["historic", "castle", "palace", "monument", "ruins", "archaeological"]),
    ("architecture", ["building", "mosque", "palace", "museum", "gate", "tower"]),
    ("culture", ["museum", "gallery", "arts_centre", "heritage"]),
    ("nature", ["garden", "park", "botanical"]),
    ("shopping", ["market", "marketplace", "souq", "bazaar"]),
    ("food", ["restaurant", "cafe", "food_court"]),
]


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def repair_text(value):
    if not isinstance(value, str):
        return value
    for encoding in ("latin-1", "cp1252"):
        try:
            repaired = value.encode(encoding).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if "�" not in repaired:
            return repaired
    return value


def representative_point(geometry):
    if isinstance(geometry, dict):
        geometry_type = geometry.get("type")
        coordinates = geometry.get("coordinates")
        if geometry_type == "Point":
            return {"lat": coordinates[1], "lon": coordinates[0]}
        if geometry_type == "Polygon":
            ring = coordinates[0]
            lon = sum(point[0] for point in ring) / len(ring)
            lat = sum(point[1] for point in ring) / len(ring)
            return {"lat": lat, "lon": lon}
    return None


def get_geometry_point(row):
    geometry = row.get("_geometry")
    if geometry:
        return representative_point(geometry)
    geometry_value = row.get("geometry")
    if isinstance(geometry_value, dict):
        return representative_point(geometry_value)
    return None


def classify(row) -> tuple[str, list[str]]:
    text = " ".join(
        str(row.get(key, "")).lower()
        for key in [
            "name",
            "name:en",
            "tourism",
            "historic",
            "leisure",
            "amenity",
            "building",
            "shop",
            "museum",
            "religion",
            "tomb",
            "man_made",
            "memorial",
        ]
    )

    if any(value in text for value in ("restaurant", "cafe", "fast_food", "coffee", "bar")):
        category = "restaurant"
        interests = ["food", "culture"]
    elif any(value in text for value in ("marketplace", "market", "souq", "bazaar")):
        category = "market"
        interests = ["shopping", "culture", "food"]
    elif "museum" in text or "gallery" in text:
        category = "museum"
        interests = ["culture", "history", "architecture"]
    elif any(value in text for value in ("garden", "park", "botanical")):
        category = "nature"
        interests = ["nature", "relaxation"]
    elif any(value in text for value in ("place_of_worship", "mosque", "synagogue", "church", "religion")):
        category = "religious_site"
        interests = ["history", "architecture", "culture"]
    elif any(
        value in text
        for value in (
            "city_gate",
            "tomb",
            "monument",
            "palace",
            "castle",
            "ruins",
            "archaeological",
            "memorial",
        )
    ):
        category = "historical_place"
        interests = ["history", "architecture", "culture"]
    elif any(value in text for value in ("tower", "gatehouse", "building", "historic")):
        category = "architecture"
        interests = ["architecture", "history", "culture"]
    elif any(value in text for value in ("viewpoint", "terrace")):
        category = "viewpoint"
        interests = ["architecture", "nature", "culture"]
    elif "hotel" in text:
        category = "accommodation"
        interests = ["shopping"]
    elif "shop" in text or "books" in text or "art" in text:
        category = "shopping"
        interests = ["shopping", "culture"]
    else:
        category = "cultural"
        interests = ["culture"]
    return category, interests


def main():
    parser = argparse.ArgumentParser(description="Clean and classify raw Marrakech POIs")
    parser.add_argument("--limit", type=int, default=275)
    args = parser.parse_args()

    raw_path = DATA_DIR / "attractions_raw.geojson"
    if not raw_path.exists():
        raise FileNotFoundError("Run scripts/collect_pois.py first")

    geojson = json.loads(raw_path.read_text(encoding="utf-8"))
    cleaned = []
    seen = set()

    for feature in geojson.get("features", []):
        properties = feature.get("properties", {})
        name = repair_text(
            properties.get("name") or properties.get("name:en")
        )
        if not name:
            continue
        point = representative_point(feature.get("geometry"))
        if not point:
            continue

        base_id = slugify(name)
        if not base_id:
            continue
        if base_id in seen:
            continue
        seen.add(base_id)

        osm_id = properties.get("@id") or properties.get("osm_id") or properties.get("id")
        row = dict(properties)
        row["_geometry"] = feature.get("geometry")
        category, interests = classify(row)

        cleaned.append(
            {
                "id": base_id,
                "name": name,
                "category": category,
                "coordinates": point,
                "interests": interests,
                "visit_duration_min": None,
                "ticket_price_mad": None,
                "opening_hours": None,
                "accessibility": {"wheelchair": None},
                "source": {
                    "provider": "OpenStreetMap",
                    "source_id": str(osm_id) if osm_id is not None else None,
                    "retrieved_at": datetime.now(timezone.utc).date().isoformat(),
                    "last_verified_at": None,
                    "license": "ODbL",
                },
                "classification": {
                    "category": category,
                    "interests": interests,
                    "method": "rule_based_osm_tags",
                    "confidence": None,
                },
            }
        )
        if len(cleaned) >= args.limit:
            break

    output = {"attractions": cleaned}
    (DATA_DIR / "attractions.json").write_text(
        json.dumps(output, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    features = []
    for attraction in cleaned:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [
                        attraction["coordinates"]["lon"],
                        attraction["coordinates"]["lat"],
                    ],
                },
                "properties": {
                    key: value
                    for key, value in attraction.items()
                    if key != "coordinates"
                },
            }
        )
    geo_output = {"type": "FeatureCollection", "features": features}
    (DATA_DIR / "attractions.geojson").write_text(
        json.dumps(geo_output, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    category_counts = {}
    category_records = {}
    for attraction in cleaned:
        category = attraction["category"]
        category_counts[category] = category_counts.get(category, 0) + 1
        category_records.setdefault(category, []).append(
            {
                "id": attraction["id"],
                "name": attraction["name"],
                "source_id": attraction["source"]["source_id"],
            }
        )
    (DATA_DIR / "classification_report.json").write_text(
        json.dumps(
            {
                "counts": dict(sorted(category_counts.items())),
                "categories": {
                    category: category_records[category]
                    for category in sorted(category_records)
                },
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Cleaned and classified {len(cleaned)} attractions")


if __name__ == "__main__":
    main()
