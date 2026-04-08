from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.entities import SavedSearchFrequency


class SavedSearchCreate(BaseModel):
    user_id: int
    brand: str
    model: str | None = None
    min_price: int | None = None
    max_price: int | None = None
    min_year: int | None = None
    max_mileage: int | None = None
    location_text: str | None = None
    min_score: int = Field(default=0, ge=0, le=100)
    min_confidence: int = Field(default=0, ge=0, le=100)
    alert_frequency: SavedSearchFrequency


class SavedSearchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    brand: str
    model: str | None
    min_price: int | None
    max_price: int | None
    min_year: int | None
    max_mileage: int | None
    location_text: str | None
    min_score: int
    min_confidence: int
    alert_frequency: SavedSearchFrequency
    is_active: bool
    created_at: datetime


class SavedSearchResultItem(BaseModel):
    listing_id: int
    title: str
    url: str
    price: int | None
    year: int | None
    mileage: int | None
    location: str | None
    deal_score: int
    confidence: int
    reasoning_summary: str
    matched_at: datetime


class SavedSearchResultsResponse(BaseModel):
    saved_search_id: int
    total: int
    items: list[SavedSearchResultItem]
