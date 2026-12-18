"""The public JSON contract: what the REST API and the MCP tools accept and return.

Rules that keep it easy for an agent to consume:

* Every source (OLX, Standvirtual, PiscaPisca, Auto.PT) is converted to ``VehicleListing``.
* The shape never changes: a value we don't know is ``null``, never a missing key.
* Numbers are numbers, and the unit is in the name (``mileage_km``, ``power_hp``).
* Categories are fixed English enums (``petrol``), not the source's wording (``Gasolina``).
* Only what the ad says: no scores, ratings or opinions of ours.
* No personal data about sellers (see docs/PLAN.md).

Breaking changes here must bump ``SCHEMA_VERSION``.
"""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

SCHEMA_VERSION = "1.0"


# ---------------------------------------------------------------- enums
class VehicleType(str, Enum):
    car = "car"
    motorcycle = "motorcycle"


class SourceName(str, Enum):
    olx = "olx"
    standvirtual = "standvirtual"
    piscapisca = "piscapisca"
    autopt = "autopt"


class Fuel(str, Enum):
    petrol = "petrol"
    diesel = "diesel"
    electric = "electric"
    hybrid = "hybrid"
    plugin_hybrid = "plugin_hybrid"
    lpg = "lpg"
    cng = "cng"
    hydrogen = "hydrogen"


class Transmission(str, Enum):
    manual = "manual"
    automatic = "automatic"
    automatic_dct = "automatic_dct"  # motorcycles: dual clutch
    automatic_cvt = "automatic_cvt"  # motorcycles / scooters: no gears


class BodyType(str, Enum):
    # cars
    city_car = "city_car"
    small_city_car = "small_city_car"
    hatchback = "hatchback"
    sedan = "sedan"
    estate = "estate"
    suv = "suv"
    mpv = "mpv"
    coupe = "coupe"
    convertible = "convertible"
    # motorcycles
    naked = "naked"
    supersport = "supersport"
    sport_touring = "sport_touring"
    touring = "touring"
    trail = "trail"
    enduro = "enduro"
    cruiser = "cruiser"
    scooter = "scooter"
    motorcycle_125 = "motorcycle_125"
    classic_national = "classic_national"
    quad = "quad"
    trike = "trike"
    utility = "utility"


class SellerType(str, Enum):
    private = "private"
    dealer = "dealer"


class SortBy(str, Enum):
    newest = "newest"
    price_asc = "price_asc"
    price_desc = "price_desc"
    mileage_asc = "mileage_asc"
    year_desc = "year_desc"


class Refresh(str, Enum):
    auto = "auto"  # live, unless the same search ran in the last few minutes
    force = "force"  # always live
    never = "never"  # stored data only


# ---------------------------------------------------------------- one listing
class Source(BaseModel):
    name: str = Field(description="Site the ad was read from: 'olx', 'standvirtual', 'piscapisca' or 'autopt'")
    listing_id: str = Field(description="The ad's id on that site")
    url: str = Field(description="Link to the ad, to show to the user")
    syndicated_from: str | None = Field(None, description="Set when the ad was originally posted elsewhere, e.g. 'standvirtual'")
    syndicated_url: str | None = Field(None, description="Link to that original ad")


class Engine(BaseModel):
    displacement_cc: int | None = Field(None, description="Exact displacement. null for motorcycles on OLX, which only gives a range")
    displacement_min_cc: int | None = Field(None, description="Lower bound (equals displacement_cc when exact)")
    displacement_max_cc: int | None = Field(None, description="Upper bound. null with a lower bound means 'or more'")
    power_hp: int | None = Field(None, description="Power in metric horsepower (cv)")


class Vehicle(BaseModel):
    brand: str | None = Field(None, description="Display name, e.g. 'Mercedes-Benz'")
    brand_slug: str | None = Field(None, description="Stable id to search with, e.g. 'mercedes-benz'")
    model: str | None = None
    model_slug: str | None = None
    version: str | None = Field(None, description="Trim or variant as advertised, e.g. '2.2 D Super'. Not on OLX")
    year: int | None = Field(None, description="Year of first registration")
    registration_month: int | None = Field(None, ge=1, le=12)
    mileage_km: int | None = None
    condition: Literal["used", "new"] | None = None
    body_type: BodyType | None = None
    fuel: Fuel | None = None
    transmission: Transmission | None = None
    engine: Engine = Field(default_factory=Engine)
    color: str | None = Field(None, description="In English")
    doors: str | None = Field(None, description="As advertised, e.g. '4-5'")
    seats: int | None = None
    origin: Literal["national", "imported"] | None = None
    co2_g_km: int | None = None


class Price(BaseModel):
    amount: int | None = Field(None, description="Asking price. null when the ad has no price")
    currency: str = "EUR"
    negotiable: bool | None = None


class Location(BaseModel):
    country: str = "PT"
    region: str | None = Field(None, description="District, e.g. 'Lisboa'")
    region_slug: str | None = None
    city: str | None = None


class Seller(BaseModel):
    type: SellerType


class Media(BaseModel):
    photo_count: int = 0
    photos: list[str] = Field(default_factory=list)


class Dates(BaseModel):
    published_at: datetime | None = Field(None, description="null in PiscaPisca summaries: get the ad by id to know it")
    refreshed_at: datetime | None = Field(None, description="Last time the seller bumped the ad")
    expires_at: datetime | None = None
    first_seen_at: datetime | None = Field(None, description="When we first saw it")
    last_seen_at: datetime | None = Field(None, description="When we last confirmed it was online")


class VehicleListing(BaseModel):
    """One ad, in the same shape whatever the source or vehicle type."""

    id: str = Field(description="Use with get_vehicle, e.g. 'olx:674842988'")
    vehicle_type: VehicleType
    status: Literal["active", "removed"] = "active"
    title: str
    description: str = ""
    description_truncated: bool = False
    summary_only: bool = Field(
        False,
        description="true = only the summary in the search results was read, so the description, most photos and some "
        "details are missing (not blank in the ad). Use get_vehicle to read them",
    )
    vehicle: Vehicle
    price: Price
    location: Location
    seller: Seller
    media: Media = Field(default_factory=Media)
    source: Source
    dates: Dates = Field(default_factory=Dates)

    # Roughly when it was published, only to sort by, for sources that don't say it in search results. Not in the JSON.
    _sort_date: datetime | None = PrivateAttr(None)


# ---------------------------------------------------------------- requests
class SearchQuery(BaseModel):
    """Search filters. A filter on a value the seller left blank excludes that ad."""

    model_config = ConfigDict(extra="forbid")  # a misspelt filter is an error, not silently ignored

    vehicle_type: VehicleType | None = Field(None, description="Leave empty to search cars and motorcycles")
    source: SourceName | None = Field(None, description="Only ads from this site. Leave empty to search all of them")
    brand: str | None = Field(None, description="Brand name or slug, e.g. 'BMW'. See /catalog/brands")
    model: str | None = Field(None, description="Model name or slug, e.g. '320'. Requires brand. See /catalog/models")
    text: str | None = Field(None, description="Words that must all appear in the title or description")
    price_min: int | None = Field(None, ge=0)
    price_max: int | None = Field(None, ge=0)
    year_min: int | None = Field(None, ge=1900, le=2100)
    year_max: int | None = Field(None, ge=1900, le=2100)
    mileage_max: int | None = Field(None, ge=0, description="km")
    fuel: Fuel | None = None
    transmission: Transmission | None = Field(None, description="'automatic' also matches automatic_dct / automatic_cvt")
    body_type: BodyType | None = None
    displacement_min: int | None = Field(None, ge=0, description="cc")
    displacement_max: int | None = Field(None, ge=0, description="cc")
    power_min: int | None = Field(None, ge=0, description="hp")
    region: str | None = Field(None, description="Portuguese district, e.g. 'Lisboa'. See /catalog/filters")
    city: str | None = Field(None, description="City, or part of its name")
    seller_type: SellerType | None = None
    sort: SortBy = SortBy.newest
    limit: int = Field(20, ge=1, le=100)
    offset: int = Field(0, ge=0)
    detail: Literal["compact", "full"] = Field("compact", description="compact = short description and one photo")
    refresh: Refresh = Refresh.auto

    @model_validator(mode="after")
    def _consistent(self) -> "SearchQuery":
        for field in ("brand", "model", "text", "region", "city"):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        if self.model and not self.brand:
            raise ValueError("'model' precisa também de 'brand'")
        for name in ("price", "year", "displacement"):
            low, high = getattr(self, f"{name}_min"), getattr(self, f"{name}_max")
            if low is not None and high is not None and low > high:
                raise ValueError(f"{name}_min é maior do que {name}_max")
        return self


# ---------------------------------------------------------------- responses
class SourceReport(BaseModel):
    """How much of a site was read to answer. Lets the caller judge if the answer is exhaustive."""

    source: str
    vehicle_type: VehicleType
    ads_on_site: int | None = Field(None, description="How many ads match on the site itself")
    pages_read: int = 0
    pages_total: int | None = None
    complete: bool = Field(False, description="true = every matching ad on the site was read")
    fetched_at: datetime | None = None
    from_cache: bool = False


class SearchMeta(BaseModel):
    total: int = Field(description="Matching ads in our database")
    returned: int
    offset: int
    next_offset: int | None = Field(None, description="Pass as 'offset' for the next page; null on the last page")
    sources: list[SourceReport]
    warnings: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    query: dict = Field(description="The filters as understood (brand / model / region resolved to slugs)")
    meta: SearchMeta
    results: list[VehicleListing]


class PricePoint(BaseModel):
    seen_at: datetime
    amount: int | None


class ListingResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    listing: VehicleListing
    price_history: list[PricePoint] = Field(default_factory=list, description="Oldest first")
    warnings: list[str] = Field(default_factory=list)


class CatalogItem(BaseModel):
    slug: str
    name: str


class BrandsResponse(BaseModel):
    vehicle_type: VehicleType
    brands: list[CatalogItem]


class ModelsResponse(BaseModel):
    vehicle_type: VehicleType
    brand: CatalogItem
    models: list[CatalogItem]


class FiltersResponse(BaseModel):
    vehicle_types: list[str]
    fuels: list[str]
    transmissions: list[str]
    body_types: list[str]
    seller_types: list[str]
    sort: list[str]
    regions: list[CatalogItem]
    sources: list[str]


class ApiError(Exception):
    """A problem the caller can act on. Becomes ``{"error": {...}}`` in the API and a tool error in MCP."""

    def __init__(self, code: str, message: str, status: int = 422, suggestions: list[str] | None = None):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.suggestions = suggestions or []

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "suggestions": self.suggestions}}

    def __str__(self) -> str:
        hint = f" Did you mean: {', '.join(self.suggestions)}?" if self.suggestions else ""
        return f"[{self.code}] {self.message}{hint}"
