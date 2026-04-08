from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.entities import (
    AlertType,
    Listing,
    ListingMatch,
    ListingScore,
    SavedSearch,
    SavedSearchFrequency,
    User,
)


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user = User(email="demo@example.com", name="Demo User")
        db.add(user)
        db.flush()

        search = SavedSearch(
            user_id=user.id,
            brand="honda",
            model="cb",
            min_price=2000,
            max_price=6000,
            min_year=2010,
            max_mileage=50000,
            location_text="lisboa",
            min_score=70,
            min_confidence=60,
            alert_frequency=SavedSearchFrequency.INSTANT,
        )
        db.add(search)
        db.flush()

        listing = Listing(
            source="olx_pt",
            external_id="DEMO123",
            title="Honda CB 500",
            url="https://www.olx.pt/d/anuncio/honda-cb-500-IDDEMO123.html",
            brand="honda",
            model="cb",
            price=4300,
            year=2018,
            mileage=21000,
            location="Lisboa",
            description="Moto estimada, revisao feita.",
            raw_payload={"seed": True},
        )
        db.add(listing)
        db.flush()

        score = ListingScore(
            listing_id=listing.id,
            is_good_deal=True,
            deal_score=84,
            confidence=75,
            estimated_market_price_low=4500,
            estimated_market_price_high=5200,
            reasoning_summary="Preco abaixo do intervalo estimado.",
            risk_flags=["historico_desconhecido"],
            positive_flags=["preco_competitivo", "quilometragem_razoavel"],
            prompt_version="v1",
        )
        db.add(score)
        db.flush()

        match = ListingMatch(listing_id=listing.id, saved_search_id=search.id)
        db.add(match)
        db.flush()

        db.commit()
        print("Seed complete:")
        print(f"- user_id={user.id}")
        print(f"- saved_search_id={search.id}")
        print(f"- listing_id={listing.id}")
        print(f"- alert_type_example={AlertType.INSTANT.value}")


if __name__ == "__main__":
    seed()
