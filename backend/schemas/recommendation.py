from pydantic import BaseModel, Field, field_validator


class RecommendationRequest(BaseModel):
    interests: dict[str, float] = Field(
        default_factory=dict,
        description="Interest weights from 0 to 5",
    )
    limit: int = Field(default=10, ge=1, le=100)

    @field_validator("interests")
    @classmethod
    def validate_interest_weights(cls, interests):
        invalid = {
            interest: score
            for interest, score in interests.items()
            if score < 0 or score > 5
        }
        if invalid:
            raise ValueError(
                f"Interest weights must be between 0 and 5: {invalid}"
            )
        return interests


class RankedAttraction(BaseModel):
    attraction: dict
    content_score: float
    matched_interests: list[str]
