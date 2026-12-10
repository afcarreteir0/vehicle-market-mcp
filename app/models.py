"""Data shapes shared by the whole app."""

from pydantic import BaseModel, Field, field_validator


class Listing(BaseModel):
    """One motorcycle ad, normalised (numbers are real ints, not strings)."""

    title: str
    link: str
    price: int | None = None  # EUR
    year: int | None = None
    kms: int | None = None
    cc_min: int | None = None  # OLX only gives an engine-size *range*
    cc_max: int | None = None
    location: str = ""
    description: str = ""


class Deal(BaseModel):
    """The LLM's verdict on a listing."""

    is_good_deal: bool
    score: int = Field(ge=0, le=100, description="Overall value, 0-100")
    confidence: int = Field(ge=0, le=100, description="How sure you are, 0-100")
    reason: str = Field(description="1-2 sentences in European Portuguese (pt-PT)")
    deal_type: str | None = Field(default=None, description="One-word classification")
    risk_flags: list[str] = Field(default_factory=list)


class Criteria(BaseModel):
    """What the user is looking for. Stored with each saved search."""

    name: str = ""
    brand: str = Field(min_length=1)
    location: str = ""
    price_min: int | None = None
    price_max: int | None = None
    year_min: int | None = None
    mileage_max: int | None = None
    cc: int | None = Field(default=None, description="Engine size (cc) the bike must fall in")
    min_score: int = Field(default=70, ge=0, le=100)
    min_confidence: int = Field(default=65, ge=0, le=100)
    max_results: int = Field(default=10, ge=1, le=100)
    email: str = Field(default="", description="Send new good deals here (optional)")

    @field_validator("brand", "location", "name", "email")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("email")
    @classmethod
    def _looks_like_email(cls, value: str) -> str:
        if value and ("@" not in value or "." not in value.split("@")[-1]):
            raise ValueError("not a valid email address")
        return value
