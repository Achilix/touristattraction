import json
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity


DEFAULT_INTERESTS = (
    "history",
    "architecture",
    "food",
    "nature",
    "shopping",
    "culture",
    "relaxation",
)


def load_attractions(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    attractions = data.get("attractions", data)
    if not isinstance(attractions, list):
        raise ValueError("Attractions JSON must contain an 'attractions' list")
    return attractions


def normalize_preferences(
    preferences: Mapping[str, float],
) -> dict[str, float]:
    normalized = {
        str(interest).strip().lower(): float(score)
        for interest, score in preferences.items()
        if str(interest).strip() and float(score) > 0
    }
    return normalized


def rank_attractions(
    attractions: Iterable[dict],
    preferences: Mapping[str, float],
    limit: int = 10,
) -> list[dict]:
    attraction_list = list(attractions)
    if limit < 1:
        raise ValueError("limit must be at least 1")

    normalized = normalize_preferences(preferences)
    interest_names = sorted(set(DEFAULT_INTERESTS) | set(normalized))

    if not normalized:
        ranked = [
            {
                "attraction": attraction,
                "content_score": 0.0,
                "matched_interests": [],
            }
            for attraction in attraction_list
        ]
        return sorted(
            ranked,
            key=lambda item: item["attraction"]["name"].lower(),
        )[:limit]

    tourist_vector = np.array(
        [[normalized.get(interest, 0.0) for interest in interest_names]],
        dtype=float,
    )
    attraction_vectors = np.array(
        [
            [
                1.0
                if interest in {
                    str(item).lower()
                    for item in attraction.get("interests", [])
                }
                else 0.0
                for interest in interest_names
            ]
            for attraction in attraction_list
        ],
        dtype=float,
    )

    scores = cosine_similarity(tourist_vector, attraction_vectors)[0]
    ranked = []
    for attraction, score in zip(attraction_list, scores):
        attraction_interests = {
            str(item).lower() for item in attraction.get("interests", [])
        }
        matched = sorted(attraction_interests & set(normalized))
        ranked.append(
            {
                "attraction": attraction,
                "content_score": round(float(score), 6),
                "matched_interests": matched,
            }
        )

    ranked.sort(
        key=lambda item: (
            -item["content_score"],
            item["attraction"]["name"].lower(),
        )
    )
    return ranked[:limit]
