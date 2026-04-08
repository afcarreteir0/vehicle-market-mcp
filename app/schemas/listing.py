from pydantic import BaseModel, ConfigDict, Field


class ListingIn(BaseModel):
    source: str = "olx_pt"
    external_id: str
    title: str
    url: str
    brand: str
    model: str | None = None
    price: int | None = None
    year: int | None = None
    mileage: int | None = None
    location: str | None = None
    description: str | None = None
    raw_payload: dict = Field(default_factory=dict)


class ListingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str
    title: str
    url: str
    brand: str
    model: str | None
    price: int | None
    year: int | None
    mileage: int | None
    location: str | None
