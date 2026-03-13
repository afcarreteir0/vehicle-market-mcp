import json
from src.scraper import Listing
from typing import List

with open("config.json") as cfg:
    config = json.load(cfg)
    user_filters = config["filters"]


def passes_user_criteria(listing: Listing) -> bool:
    """Filtrar as listings para obter apenas as que devm ser utilizadas"""
    price = listing.price.replace("€", "").replace(".","")
    kms = listing.kms.replace(".", "")

    try:
        if int(price) < user_filters["price_min"] or int(price) > user_filters["price_max"]:
            return False

        if int(listing.year) < user_filters["year_min"]:
            return False

        if int(listing.cc_min) > user_filters["cc"] or int(listing.cc_max) < user_filters["cc"]:
            return False

        if int(kms) > user_filters["mileage_max"]:
            return False

    except Exception as e:
        return False

    return True