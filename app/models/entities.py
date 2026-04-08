from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class SavedSearchFrequency(str, enum.Enum):
    INSTANT = "instant"
    DAILY = "daily"


class AlertType(str, enum.Enum):
    INSTANT = "instant"
    DAILY = "daily"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(
        String(320), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    saved_searches: Mapped[list[SavedSearch]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    alerts_sent: Mapped[list[AlertSent]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class SavedSearch(Base):
    __tablename__ = "saved_searches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    brand: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    min_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_mileage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    location_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    min_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_confidence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alert_frequency: Mapped[SavedSearchFrequency] = mapped_column(
        Enum(SavedSearchFrequency, name="saved_search_frequency"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="saved_searches")
    matches: Mapped[list[ListingMatch]] = relationship(
        back_populates="saved_search", cascade="all, delete-orphan"
    )


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint(
            "source", "external_id", name="uq_listings_source_external_id"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    brand: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    price: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    mileage: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    score: Mapped[ListingScore | None] = relationship(
        back_populates="listing", cascade="all, delete-orphan"
    )
    matches: Mapped[list[ListingMatch]] = relationship(
        back_populates="listing", cascade="all, delete-orphan"
    )


class ListingScore(Base):
    __tablename__ = "listing_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    is_good_deal: Mapped[bool] = mapped_column(nullable=False)
    deal_score: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_market_price_low: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_market_price_high: Mapped[int] = mapped_column(Integer, nullable=False)
    reasoning_summary: Mapped[str] = mapped_column(Text, nullable=False)
    risk_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    positive_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    listing: Mapped[Listing] = relationship(back_populates="score")


class ListingMatch(Base):
    __tablename__ = "listing_matches"
    __table_args__ = (
        UniqueConstraint(
            "listing_id",
            "saved_search_id",
            name="uq_listing_matches_listing_saved_search",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    saved_search_id: Mapped[int] = mapped_column(
        ForeignKey("saved_searches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    matched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    listing: Mapped[Listing] = relationship(back_populates="matches")
    saved_search: Mapped[SavedSearch] = relationship(back_populates="matches")
    alerts_sent: Mapped[list[AlertSent]] = relationship(
        back_populates="match", cascade="all, delete-orphan"
    )


class AlertSent(Base):
    __tablename__ = "alerts_sent"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "saved_search_id",
            "listing_id",
            "alert_type",
            name="uq_alerts_sent_user_search_listing_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    saved_search_id: Mapped[int] = mapped_column(
        ForeignKey("saved_searches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    listing_match_id: Mapped[int | None] = mapped_column(
        ForeignKey("listing_matches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    alert_type: Mapped[AlertType] = mapped_column(
        Enum(AlertType, name="alert_type"), nullable=False
    )
    send_status: Mapped[str] = mapped_column(String(40), nullable=False, default="sent")
    message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="alerts_sent")
    match: Mapped[ListingMatch | None] = relationship(back_populates="alerts_sent")
