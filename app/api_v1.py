"""REST API v1. Interactive documentation: /docs"""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app import catalog, service
from app.schema import (
    BodyType,
    BrandsResponse,
    FiltersResponse,
    Fuel,
    ListingResponse,
    ModelsResponse,
    Refresh,
    SearchQuery,
    SearchResponse,
    SellerType,
    SortBy,
    SourceName,
    Transmission,
    VehicleType,
)

router = APIRouter(prefix="/api/v1", tags=["vehicle market"])


@router.get("/listings", summary="Search cars and motorcycles for sale")
def search(q: Annotated[SearchQuery, Query()]) -> SearchResponse:
    return service.search(q)


@router.get("/listings/{listing_id}", summary="One ad in full, checked to be still online")
def get_listing(
    listing_id: Annotated[str, Path(examples=["olx:674842988"])], refresh: Refresh = Refresh.auto
) -> ListingResponse:
    return service.get_listing(listing_id, refresh)


@router.get("/catalog/brands", summary="Brands you can search")
def brands(vehicle_type: VehicleType) -> BrandsResponse:
    return BrandsResponse(vehicle_type=vehicle_type, brands=catalog.brands(vehicle_type))


@router.get("/catalog/models", summary="Models of a brand")
def models(vehicle_type: VehicleType, brand: str) -> ModelsResponse:
    item = catalog.resolve_brand(vehicle_type, brand)
    return ModelsResponse(vehicle_type=vehicle_type, brand=item, models=catalog.models(vehicle_type, item.slug))


@router.get("/catalog/filters", summary="Allowed values of every other filter")
def filters() -> FiltersResponse:
    def values(enum) -> list[str]:
        return [e.value for e in enum]

    return FiltersResponse(
        vehicle_types=values(VehicleType),
        fuels=values(Fuel),
        transmissions=values(Transmission),
        body_types=values(BodyType),
        seller_types=values(SellerType),
        sort=values(SortBy),
        regions=catalog.REGIONS,
        sources=values(SourceName),
    )
