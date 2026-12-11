"""Data shapes used by the saved searches (web UI + email). The public API's are in schema.py."""

from pydantic import BaseModel, Field, field_validator

from app.schema import VehicleListing, VehicleType


class Listing(BaseModel):
    """A short, flat version of an ad: what the emails and the web UI need."""

    title: str
    link: str
    vehicle_type: VehicleType = VehicleType.motorcycle
    price: int | None = None  # EUR
    year: int | None = None
    kms: int | None = None
    cc_min: int | None = None
    cc_max: int | None = None
    power_hp: int | None = None
    fuel: str | None = None
    transmission: str | None = None
    location: str = ""
    description: str = ""

    @classmethod
    def from_vehicle(cls, item: VehicleListing) -> "Listing":
        v = item.vehicle
        return cls(
            title=item.title,
            link=item.source.url,
            vehicle_type=item.vehicle_type,
            price=item.price.amount,
            year=v.year,
            kms=v.mileage_km,
            cc_min=v.engine.displacement_min_cc,
            cc_max=v.engine.displacement_max_cc,
            power_hp=v.engine.power_hp,
            fuel=v.fuel and v.fuel.value,
            transmission=v.transmission and v.transmission.value,
            location=item.location.city or item.location.region or "",
            description=item.description[:2000],
        )


class Criteria(BaseModel):
    """What the user is looking for. Stored with each saved search."""

    name: str = ""
    vehicle_type: VehicleType = VehicleType.motorcycle  # default: searches saved before cars existed
    brand: str = Field(min_length=1)
    model: str = ""
    location: str = ""
    price_min: int | None = None
    price_max: int | None = None
    year_min: int | None = None
    mileage_max: int | None = None
    cc: int | None = Field(default=None, description="Engine size (cc)")
    max_results: int = Field(default=10, ge=1, le=100, description="Most ads to put in one email")
    email: str = Field(default="", description="Send new ads here (optional)")

    @field_validator("brand", "model", "location", "name", "email")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("email")
    @classmethod
    def _looks_like_email(cls, value: str) -> str:
        if value and ("@" not in value or "." not in value.split("@")[-1]):
            raise ValueError("not a valid email address")
        return value
