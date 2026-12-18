# Design of the web page

## Who it is for

1. **Someone buying a used car or motorcycle in Portugal.** They already check OLX, Standvirtual and PiscaPisca one by one.
   They need to see what is for sale in one place and compare it.
2. **Someone connecting an AI agent.** They need to see a real answer, then connect. This is the future paid product
   ([PLAN.md](PLAN.md)), so it has its own page, `agents.html`, kept out of the buyer's way.

Success is: a comparable list within seconds, then one ad opened on its site.

## The idea: the search is a number plate

| Zone of the plate | Part of the search |
|---|---|
| Blue strip | where (district) |
| White | what (brand, model) |
| Yellow strip | first registered from |

Plates issued in Portugal from 1998 to 2020 carried the year over the month of *first registration* on a yellow strip. Our ads have
exactly that (`year`, `registration_month`), so every ad wears the same yellow tab and its age is read at a glance.
**Yellow is used for nothing else.** Motorcycles get a two-line plate and another paint colour.

Rules:

- **A plate here only ever holds a search**, never the number of a real vehicle.
- Type is Overpass, drawn after road-sign lettering. The band behind the plate is car paint (`--paint` in `style.css`).
- No score, no "good deal" badge (see PLAN.md). The chart plots what the ads say and leaves the judging to the reader.
- What we don't know is said: "km not given", "read 3 of 9 pages", "couldn't be read".
- PiscaPisca's image server refuses to show photos elsewhere (403). We don't work around it: the ad says where its photos are.

## The direction not taken

**"O Stand"**: the results as a forecourt, photos placed by price and mileage, prices as fluorescent windscreen stickers. Built as a
comp with real ads and dropped: photos overlap beyond about 30 ads (a normal search has 200), expired ads have no photo, and it
can't work on a phone. Its price by mileage view stayed, as the chart beside the list.

## References

| Looked at | What it does | What we did with it |
|---|---|---|
| [AutoTempest](https://www.autotempest.com/) | Names the sites it searches above the form | The headline names the sites |
| [Cars & Bids](https://carsandbids.com/) | Led by large photos | Not followed: our photos are the least reliable data |
| [Better Stack on Supahero](https://supahero.io/hero/better-stack) | One bright form on a quiet background | The plate is the only loud thing on the page |
| [Stripe API reference](https://docs.stripe.com/api/charges) | Tools as plain rows: name, then what it does | Same on `agents.html`, after a request you can run |
