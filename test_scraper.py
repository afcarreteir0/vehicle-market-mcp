from src.scraper import scrape_olx

def test_scraper():
    listings = scrape_olx("https://www.olx.pt/carros-motos-e-barcos/motociclos-scooters/yamaha/lisboa/")
    print(listings)
    print(listings[1].title)
    print(listings[1].year)
    print(listings[1].price)
    print(listings[1].link)
    print(listings[1].description)
    print(listings[1].cc_min)
    print(listings[1].cc_max)
    print(listings[1].kms)


if __name__ == '__main__':
    test_scraper()