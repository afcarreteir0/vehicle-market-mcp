from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.db.session import get_db_session
from app.models.entities import Listing, ListingMatch, ListingScore, SavedSearch, User
from app.schemas.saved_search import (
    SavedSearchCreate,
    SavedSearchResponse,
    SavedSearchResultItem,
    SavedSearchResultsResponse,
)

router = APIRouter(prefix="/saved-searches", tags=["saved-searches"])


@router.post(
    "", response_model=SavedSearchResponse, status_code=status.HTTP_201_CREATED
)
def create_saved_search(
    payload: SavedSearchCreate, db: Session = Depends(get_db_session)
) -> SavedSearch:
    user = db.get(User, payload.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    saved_search = SavedSearch(
        user_id=payload.user_id,
        brand=payload.brand,
        model=payload.model,
        min_price=payload.min_price,
        max_price=payload.max_price,
        min_year=payload.min_year,
        max_mileage=payload.max_mileage,
        location_text=payload.location_text,
        min_score=payload.min_score,
        min_confidence=payload.min_confidence,
        alert_frequency=payload.alert_frequency,
    )
    db.add(saved_search)
    db.commit()
    db.refresh(saved_search)
    return saved_search


@router.get("/{saved_search_id}", response_model=SavedSearchResponse)
def get_saved_search(
    saved_search_id: int, db: Session = Depends(get_db_session)
) -> SavedSearch:
    saved_search = db.get(SavedSearch, saved_search_id)
    if saved_search is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Saved search not found"
        )
    return saved_search


@router.get("/{saved_search_id}/results", response_model=SavedSearchResultsResponse)
def list_saved_search_results(
    saved_search_id: int, db: Session = Depends(get_db_session)
) -> SavedSearchResultsResponse:
    saved_search = db.get(SavedSearch, saved_search_id)
    if saved_search is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Saved search not found"
        )

    stmt: Select = (
        select(
            Listing.id,
            Listing.title,
            Listing.url,
            Listing.price,
            Listing.year,
            Listing.mileage,
            Listing.location,
            ListingScore.deal_score,
            ListingScore.confidence,
            ListingScore.reasoning_summary,
            ListingMatch.matched_at,
        )
        .join(ListingMatch, ListingMatch.listing_id == Listing.id)
        .join(ListingScore, ListingScore.listing_id == Listing.id)
        .where(ListingMatch.saved_search_id == saved_search_id)
        .order_by(ListingMatch.matched_at.desc())
    )
    rows = db.execute(stmt).all()
    items = [
        SavedSearchResultItem(
            listing_id=row.id,
            title=row.title,
            url=row.url,
            price=row.price,
            year=row.year,
            mileage=row.mileage,
            location=row.location,
            deal_score=row.deal_score,
            confidence=row.confidence,
            reasoning_summary=row.reasoning_summary,
            matched_at=row.matched_at,
        )
        for row in rows
    ]
    return SavedSearchResultsResponse(
        saved_search_id=saved_search_id, total=len(items), items=items
    )
