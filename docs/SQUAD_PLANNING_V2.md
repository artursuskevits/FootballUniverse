# Squad planning 2.0

Code: `planning.py`. API: `GET /api/director/plan/outlook`, `POST /api/director/plan/policy`,
`GET /api/director/plan/registration/{pid}`.

- **Outlook**: this season and three more: age, contract, future level as a widening range from the club's estimate, wages
  committed and freed, depth by position, ageing, foreigners, homegrown and unknown homegrown status, agreed talks. Tags: key
  player, develop, for sale, loan candidate, renew, find a successor. Projections assume no new signings or renewals.
- **Transfer policy**: balanced, youth, trade, win now, moneyball, local, recovery, international, or a weighted mix. It
  steers which candidates scouts look at first, the age limit of automated searches and appears in reports. It forbids nothing.
- **Registration view**: can he be registered today, which limit breaks, free places, homegrown status and what is unknown.
  Only the rules already in the data are used; countries without confirmed rules say so.
- **Training history**: every 1 July each player aged 15-21 gets a year at his club (`training` table). Three years at a club
  or in a country make him homegrown, whatever his passport. Older players keep the recorded academy.
