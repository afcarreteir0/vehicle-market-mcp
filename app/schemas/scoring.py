from pydantic import BaseModel, Field, field_validator


class ListingScoreLLMResponse(BaseModel):
    is_good_deal: bool
    deal_score: int = Field(ge=0, le=100)
    confidence: int = Field(ge=0, le=100)
    estimated_market_price_low: int = Field(ge=0)
    estimated_market_price_high: int = Field(ge=0)
    reasoning_summary: str
    risk_flags: list[str]
    positive_flags: list[str]

    @field_validator("estimated_market_price_high")
    @classmethod
    def high_must_be_greater_or_equal(cls, value: int, info):
        low = info.data.get("estimated_market_price_low")
        if low is not None and value < low:
            raise ValueError(
                "estimated_market_price_high must be >= estimated_market_price_low"
            )
        return value
