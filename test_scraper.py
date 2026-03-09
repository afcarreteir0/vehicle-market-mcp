from src.scraper import scrape_olx

def test_scraper():
    listings = scrape_olx("https://www.olx.pt/carros-motos-e-barcos/motociclos-scooters/yamaha/lisboa/")
    print(listings)
    print(listings[0].title)
    print(listings[0].price)
    print(listings[0].link)
    print(listings[0].description)


if __name__ == '__main__':
    test_scraper()