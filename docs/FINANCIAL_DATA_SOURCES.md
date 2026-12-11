# Financial data sources (v0.3)

Everything the game reads is a local file. Nothing is fetched while a world is built or played.
Checked on 2026-12-11. Figures marked ESTIMATE are not facts and the game does not present them as facts.

## Status labels

| Label | Meaning |
|---|---|
| REPORTED | A headline figure published in euros by the club or a named study, read from a public page |
| CONVERTED | Reported in another currency; converted to euros at an approximate rate |
| PARTLY_REPORTED | A league figure assembled from reported contracts plus an estimate for the rest |
| ESTIMATE | No figure found; a plausible value chosen for the model |
| SIMULATED | Produced by the game (for example a broadcasting deal renegotiated inside a world) |
| SYNTHETIC | Invented entirely (owners, sponsors, wages, staff) |

## Club revenue: `data/club_finance_v1.json`

One record per club with revenue in euros, reporting period, original currency, retrieval date, status, source and URL.
Eleven clubs: Real Madrid, Barcelona, Bayern Munich, Paris Saint-Germain, Manchester City, Manchester United,
Newcastle United, Benfica, Flamengo, Urawa Red Diamonds, Vissel Kobe.

**These clubs are calibration points.** The model computes broadcasting, match days, the home market and continental
money, and sets the club's following abroad to whatever the published revenue leaves unexplained. So for these eleven the
starting revenue matches the source by construction; it is not a test of the model. Every other club's revenue is the
model's estimate.

No published figure was found (or used) for Estonian clubs, Ajax, Dinamo Zagreb or K League clubs.

## Public sources consulted

| Source | Used for |
|---|---|
| Deloitte Football Money League 2026 (season 2024/25), public summaries (deloitte.com, goal.com, footballbusinessinside.com) | Revenue of the leading clubs |
| SportsPro, Premier League club finances 2024/25 | Manchester City, Newcastle |
| UEFA European Club Footballing Landscape (ecfil.uefa.com) and press reports of it | Totals to compare against: top divisions about €28.6bn in 2024, Premier League about €7.45bn, LaLiga about €3.9bn, wages about 47% of revenue |
| UEFA circular 46/2025, distribution to clubs 2025/26 | Continental competition money |
| SportsPro, big-five domestic television deals | Broadcasting pools |
| Sports Value, Brazilian clubs 2025 | Flamengo |
| J.League club financial disclosure FY2024 (aboutj.jleague.jp) | Urawa, Vissel |
| FIFA Global Transfer Report 2025 | Comparison only: international fees about US$13.1bn, 24,558 men's international transfers |

Only headline numbers were taken. No reports, tables or databases are copied into the repository, and no site's access
limits, sign-in or CAPTCHA was bypassed.

## League broadcasting: `data/economy_v2.json`

A yearly pool per association and division with a status and a short basis. The large leagues are PARTLY_REPORTED; most
others are ESTIMATE. The split (50% equal, 28% by last season's place, 22% by popularity) is a model rule, not any
league's real formula.

## Stadiums

| Source | Licence / terms | Use |
|---|---|---|
| Club profiles in the pinned local Transfermarkt snapshot | local use only, never committed | name and capacity, first choice (2,672 clubs) |
| Wikidata (P115 home venue, P1083 capacity), joined by Transfermarkt id | CC0 | second choice (725 clubs); one query, cached in `data/wikidata/tm_stadiums.json` by `python -m footballuniverse.db.stadiums fetch` |
| none | | capacity estimated from the club's reputation |

Attendance and ticket prices are always simulated.

## Transfer windows: `data/transfer_windows_v1.json`

2026 dates for England, Spain, Italy, Germany, France and Saudi Arabia from press reports (status PARTIAL; sources differ
for Germany and France), and Estonia's periods from the federation's 2027 regulations. Every other association, and any window not listed, uses the game's synthetic calendar.

## Country inputs

`data/nation_economy_v1.json` (population, income per head, football interest): rounded general-knowledge ESTIMATE.
