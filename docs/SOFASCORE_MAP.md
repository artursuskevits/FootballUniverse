# Sofascore Data Access: Capability Map

Research date: 2026-12-02. Method: web search plus reading public open-source client code, package docs and vendor docs only.
No request was sent to any Sofascore-owned API or data host. Endpoints were never called live, so every response-shape
statement below comes from other people's code or docs, not from our own verification.

Process disclosures:
- The Sofascore terms page was fetched once, as allowed (`https://www.sofascore.com/sl/terms-and-conditions`). The fetch returned only page chrome and no
  terms text, so no ToS wording is quoted here. A later attempt to read a Sofascore news page was blocked by the tool permission layer before any content came back and was not retried.
- Several vendor pages were not readable (API-Football pricing returned 403, datafc PyPI page failed to load). Those facts come from search snippets and are flagged.

Legend: CONFIRMED = appears in 2+ independent clients or docs. UNCONFIRMED = single source or hearsay.

---

## 1. Legal and access reality (read first)

| Topic | Finding | Source |
|---|---|---|
| Official public API | None. Sofascore's own help page says it cannot offer its data sources as API endpoints because its agreements with data providers bind how the data may be used. It also says it does not supply data to bookmakers. | https://sofascore.helpscoutdocs.com/article/129-sports-data-api-availability |
| Media/widget route | Only a "media partnership" route for website widgets is mentioned. No public price list or data-licence product was found. | same page |
| Data upstream | Sofascore's data is itself sourced from partners/providers (and crowdsourcing), so even Sofascore does not own the right to re-license it freely. | same page (paraphrase) |
| ToS on scraping | Could not read the terms text (fetch returned no body). The task brief states they restrict automated collection. Comparable sites (FotMob, Squawka, Sports-Reference) explicitly forbid bulk/robot retrieval. | https://www.fotmob.com/tos.txt , https://www.sports-reference.com/data_use.html |
| Client author warnings | sofascore-wrapper's README says the project is unofficial and that use "may be at risk via Sofascore's TOS". | https://github.com/tommhe14/sofascore-wrapper |
| Anti-bot | Multiple reports of 403 "challenge" responses from datacenter/VPS IPs and from plain HTTP clients; the main Python wrapper switched to Playwright/Chromium to avoid 403 on all REST requests. A PHP client mentions a headless-Chrome fallback for a Cloudflare 403. Cloudflare involvement is inferred, not confirmed. | wrapper README above; https://pythonanywhere.com/forums/topic/35429 ; https://packagist.org/packages/nietonchique/sofascore-api-bundle |
| Rate limits | No client documents a numeric limit. Open-source clients ship no backoff. Hosted scrapers (ScrapeUnblocker, Apify actors, Crawlora) exist precisely because direct access is unreliable. | soccerdata, ScraperFC code (below) |

Conclusion for this section: unlicensed use of Sofascore data in a shipped product is a legal and operational risk. See section 7.

---

## 2. Open-source clients, wrappers and hosted scrapers

| Project | URL | Lang | Licence | Maintenance signal | Notes |
|---|---|---|---|---|---|
| apdmatos/sofascore-api | https://github.com/apdmatos/sofascore-api | OpenAPI doc + TS tooling | MIT | 5 commits, 39 stars, no date visible. Docs only. | Documents 11 GET endpoints (config, categories, scheduled events, seasons, standings, round events, event, incidents, graph). No player/team stats. |
| probberechts/soccerdata (sofascore.py) | https://github.com/probberechts/soccerdata | Python | Apache-2.0 (not re-verified this session) | Active library | Only 5 endpoints: config tournaments, seasons, standings, rounds, round events. League table and schedule only. Plain fetch with file cache and proxy support, no anti-bot logic. https://raw.githubusercontent.com/probberechts/soccerdata/master/soccerdata/sofascore.py |
| tommhe14/sofascore-wrapper | https://github.com/tommhe14/sofascore-wrapper , https://pypi.org/project/sofascore-wrapper/ | Python async | MIT | 65 commits, 12 stars, date not visible | Broadest per-entity wrapper (league, team, player, match). Requires Playwright + Chromium because plain REST got 403. No league-wide player statistics method. |
| oseymour/ScraperFC | https://github.com/oseymour/ScraperFC , docs https://scraperfc.readthedocs.io/en/latest/sofascore.html | Python | GPL-3.0 | 355 commits, 425 stars | The only library found that uses the league-wide `/statistics` endpoint (`scrape_player_league_stats`) plus heatmaps, shots, momentum, average positions. Uses a botasaurus browser helper for requests. GPL is a problem if code is embedded, fine if used only as reference. |
| Wolfxyz16/football-scrapping | https://github.com/Wolfxyz16/football-scrapping | Python | none stated | 4 commits | Independent confirmation of league-wide statistics query (67 field names, limit 100, offset steps). |
| victorstdev/sofascore-api-stats | https://github.com/victorstdev/sofascore-api-stats | Python | none stated | 12 commits, ~25 stars | Endpoints not listed in README. Low value. |
| ScrapeUnblocker/sofascore-scraper | https://github.com/ScrapeUnblocker/sofascore-scraper | Python CLI/lib | MIT (wrapper only) | Copyright 2026, active | Thin wrapper over a paid proxy/unblock API. Documents the five stat groups and filters. States that top competitions have stats, lineups, ratings and shotmaps while smaller ones may have only the score. |
| Crawlora (SofaScore API, 109 endpoints) | https://crawlora.net/docs/sofascore , https://github.com/Crawlora-org/crawlora-sofascore , https://packagist.org/packages/crawlora/sofascore | Go / TS / PHP clients | clients open, service paid | Active | Paid credit-based hosted wrapper (1-2 credits per call, tiers not seen). Best public endpoint catalogue incl. attribute overviews and per-event player stats. Not affiliated with Sofascore. |
| Crawlora MCP tool doc | https://glama.ai/mcp/servers/Crawlora-org/crawlora-mcp/tools/sofascore_tournament_player_statistics | n/a | n/a | n/a | Documents the league-wide player statistics parameters (limit 1-100, offset, order, group, accumulation, filters). |
| datafc | https://pypi.org/project/datafc/ | Python | not verified | PyPI page not readable | Search snippet lists accumulation options total/per90/perMatch. UNCONFIRMED beyond that. |
| aiosofascore | https://pypi.org/project/aiosofascore/ | Python async | not verified | several 0.0.x/0.1 releases | Accepts browser cookies for 403 challenges and an optional proxy (search snippet only). |
| EasySoccerData | https://pypi.org/project/EasySoccerData/ | Python | not verified | Early (0.0.x) | Sofascore module (live events) plus FBref and Promiedos. |
| nietonchique/sofascore-api-bundle | https://packagist.org/packages/nietonchique/sofascore-api-bundle | PHP | not verified | n/a | Headless-Chrome fallback for 403. |
| Apify actors (many: gio21, parsebird, abotapi, rl1987, scrapesage, ...) | https://apify.com/parsebird/sofascore-scraper | JS/Python API | paid | Active | Hosted scraping. parsebird says it reads the internal JSON API. Brightdata also sells a Sofascore scraper: https://brightdata.com/products/web-scraper/sofascore |
| APIHub x402 listing | https://apihub.io/marketplace/sofascore | n/a | paid | n/a | Another resold wrapper. |
| Kaggle datasets | search only | n/a | varies | n/a | No Kaggle dataset clearly built from Sofascore was found. Related sets use WhoScored/FBref/Transfermarkt. Not an available shortcut. |
| RapidAPI "Sofascore" listings | not inspected | n/a | paid | n/a | Resellers of the same unofficial JSON. UNCONFIRMED, same legal status. |

No Rust or Go-native open-source client (other than Crawlora's Go package) was found.

---

## 3. Endpoint catalogue

Base used by clients: `https://api.sofascore.com/api/v1` or `https://www.sofascore.com/api/v1`. Image URL pattern `https://img.sofascore.com/api/v1/{player|team}/{id}/image` (wrapper only). All GET. Observed response keys are from client docs, not verified.

### 3.1 Discovery and competitions

| Path pattern | Purpose / params | Response keys | Status | Sources |
|---|---|---|---|---|
| `/sport/{sport}/categories` | Country/region list per sport; `alpha2`, `priority` | categories | CONFIRMED (apdmatos doc; Crawlora `categories`) | apdmatos/sofascore-api; crawlora.net/docs/sofascore |
| `/category/{categoryId}/unique-tournaments` | Competitions in a country category | uniqueTournaments | CONFIRMED (wrapper `leagues()`; Crawlora `category-tournaments`) | tommhe14 league.py; Crawlora |
| `/config/unique-tournaments/{lang}/{sport}` and `/config/default-unique-tournaments/{LANG}/football` | Curated "top" competitions list | uniqueTournaments, topUniqueTournamentIds | CONFIRMED (soccerdata, apdmatos, Crawlora `default-tournaments`) | soccerdata sofascore.py; apdmatos |
| `/unique-tournament/{id}` | Competition metadata | tournament info | CONFIRMED (wrapper; singular/plural variant used in wrapper, treat as uncertain) | tommhe14 league.py |
| `/unique-tournament/{id}/seasons` | Season list with id, name, year | seasons | CONFIRMED (soccerdata, apdmatos, wrapper, ScraperFC) | multiple |
| `/sport/football/scheduled-events/{YYYY-MM-DD}` | All events on a date | events | CONFIRMED (apdmatos, wrapper) | apdmatos; tommhe14 match.py |
| `/search/players/{query}` ; Crawlora `search`, `search-typed` | Search players/teams/managers | players etc. | CONFIRMED-ish (wrapper + Crawlora) | tommhe14 player.py; Crawlora |

### 3.2 Season-level: tables, events, rounds

| Path | Purpose | Status |
|---|---|---|
| `/unique-tournament/{t}/season/{s}/standings/{total|home|away}` | League tables | CONFIRMED (soccerdata, apdmatos, wrapper, Crawlora) |
| `/unique-tournament/{t}/season/{s}/rounds` | Round list and `currentRound` | CONFIRMED (soccerdata, wrapper) |
| `/unique-tournament/{t}/season/{s}/events/round/{n}` | Events in a round, `hasNextPage` | CONFIRMED (soccerdata, apdmatos, wrapper) |
| `/unique-tournament/{t}/season/{s}/events/last/{page}` and `/next/{page}` | Paged season events | CONFIRMED (ScraperFC; Crawlora `season-events` next/last) |
| `/unique-tournament/{t}/season/{s}/teams` | Teams in a season | UNCONFIRMED (ScraperFC only) |
| `/unique-tournament/{t}/season/{s}/players` | Player ids in a season | UNCONFIRMED (ScraperFC only; Wolfxyz16 uses statistics instead) |
| `/unique-tournament/{t}/season/{s}/info` | Season info | UNCONFIRMED (wrapper only) |
| `/unique-tournament/{t}/season/{s}/cuptrees` | Knockout bracket | UNCONFIRMED (wrapper only) |
| `/unique-tournament/{t}/season/{s}/team-of-the-week/rounds` and `/{round}` | Team of the week | CONFIRMED (wrapper, Crawlora) |
| `/unique-tournament/{t}/season/{s}/player-of-the-season` | Award | UNCONFIRMED (wrapper only) |
| `/unique-tournament/{t}/season/{s}/top-players/overall`, `/top-teams/overall`, `/top-players-per-game/all/overall` | Small top-N leaderboards | UNCONFIRMED (wrapper only; superseded by `/statistics`) |
| `/unique-tournament/{t}/season/{s}/team/{team}/team-performance-graph-data` | Position-by-week graph | UNCONFIRMED (wrapper only) |

### 3.3 League-wide player statistics (the key question)

| Path | Detail | Status |
|---|---|---|
| `/unique-tournament/{t}/season/{s}/statistics` with query `limit`, `offset`, `order`, `accumulation`, `fields` or `group`, `filters` | Paged table of ALL players of one competition-season. `limit` max 100. `offset` in steps of 100; response carries `page` / `pages`, loop until done. `accumulation` = `total`, `per90`, `perMatch`. `fields` = comma-separated stat keys (ScraperFC sends ~100, Wolfxyz16 sends 67). `group` = `summary`, `attack`, `defence`, `passing`, `goalkeeper` (Crawlora doc; may be a wrapper abstraction over `fields`). `order` = stat key, `-` prefix for descending (example `-id`, `rating`). Filters: `position.in.D~M~F` (G/D/M/F joined by `~`); Crawlora also lists team, nationality, min_appearances, min_minutes. | CONFIRMED by 4 independent sources: ScraperFC code, Wolfxyz16 repo, Crawlora MCP doc, ScrapeUnblocker README (+ datafc snippet) |

Answer: yes. One request returns season stats for up to 100 players of a league; roughly 6-12 requests cover a 20-team league (Wolfxyz16 paginated offset 0-500 for one competition). This is the cheapest bulk route in the whole Sofascore surface.

Field names listed by Wolfxyz16 (https://github.com/Wolfxyz16/football-scrapping): goals, expectedGoals, bigChancesMissed, successfulDribbles(+%), totalShots, shotsOnTarget, shotsOffTarget, blockedShots, goalConversionPercentage, penaltiesTaken, penaltyGoals, penaltyWon, shotFromSetPiece, freeKickGoal, goalsFromInsideTheBox, goalsFromOutsideTheBox, headedGoals, left/rightFootGoals, hitWoodwork, offsides, rating, tackles, interceptions, penaltyConceded, clearances, errorLeadToGoal, errorLeadToShot, ownGoals, dribbledPast, cleanSheet, bigChancesCreated, assists, accuratePasses, inaccuratePasses, totalPasses, accuratePassesPercentage, accurateOwnHalfPasses, accurateOppositionHalfPasses, accurateFinalThirdPasses, keyPasses, accurateCrosses(+%), accurateLongBalls(+%), passToAssist, yellowCards, redCards, groundDuelsWon(+%), aerialDuelsWon(+%), totalDuelsWon(+%), minutesPlayed, wasFouled, fouls, dispossessed, possessionLost, appearances, matchesStarted. Goalkeeper fields (saves, goalsPrevented etc.) are not in that list; ScraperFC's ~100-field list and the `goalkeeper` group are the pointers (field names UNCONFIRMED here).

### 3.4 Teams

| Path | Purpose | Status |
|---|---|---|
| `/team/{id}` | Profile, manager, venue, colours, country | CONFIRMED (wrapper, Crawlora) |
| `/team/{id}/players` | Squad with player profile, position, DOB, height, foot, contract expiry, market value estimate | CONFIRMED (wrapper `squad`, Crawlora `team-players`) |
| `/team/{id}/events/{last|next}/{page}` | Fixtures | CONFIRMED |
| `/team/{id}/transfers` | transfersIn/Out | UNCONFIRMED (wrapper only) |
| `/team/{id}/team-statistics/seasons` | Seasons available | CONFIRMED (wrapper, Crawlora `team-statistics-seasons`) |
| `/team/{id}/unique-tournament/{t}/season/{s}/statistics/overall` | Team season stats (about 150 keys incl. xG-adjacent, possession, passes, duels, `Against` suffix variants) | CONFIRMED (wrapper, ScraperFC, Crawlora) |
| `/team/{id}/unique-tournament/{t}/season/{s}/top-players/overall` | Team top players | CONFIRMED (wrapper, Crawlora) |
| `/team/{id}/near-events`, `/performance`, `/media` | Misc | UNCONFIRMED |

### 3.5 Players

| Path | Purpose | Status |
|---|---|---|
| `/player/{id}` | Profile: name, position, DOB, height, preferred foot, contract, country, proposedMarketValue | CONFIRMED (wrapper, ScraperFC, Crawlora) |
| `/player/{id}/unique-tournament/{t}/season/{s}/statistics/overall` | One player, one competition-season, full stats set | CONFIRMED (wrapper, ScraperFC comment, Crawlora) |
| `/player/{id}/statistics/seasons` and `/unique-tournaments` | Which seasons/competitions have stats | CONFIRMED (wrapper, Crawlora) |
| `/player/{id}/attribute-overviews` | Sofascore's own attribute radar: categories attacking, technical, tactical, defending, creativity (plus `average` comparison and `yearShift`) | CONFIRMED (wrapper, Crawlora `player-attributes`). Formula and scale not documented in any source read. |
| `/player/{id}/transfer-history` | Career transfers with fees | CONFIRMED (wrapper, Crawlora) |
| `/player/{id}/national-team-statistics` | Caps, goals, debut | CONFIRMED (wrapper, Crawlora) |
| `/player/{id}/events/last/{page}` | Recent matches | CONFIRMED |
| Crawlora extras: `player-last-year-summary` (ratings, injury periods, missed matches), `player-statistical-rankings` (rank in ~78 stats), `player-ratings`, `player-season-heatmap`, `player-penalty-history` | Not seen in open-source clients | UNCONFIRMED (single vendor) |

### 3.6 Events (matches)

| Path | Purpose | Status |
|---|---|---|
| `/event/{id}` | Match detail, status, score, flags such as `hasEventPlayerStatistics`, `hasEventPlayerHeatMap`, `hasXg` | CONFIRMED |
| `/event/{id}/lineups` | Confirmed flag, formation, starters, substitutes, `missing_players` (injured/suspended), player stats inside entries | CONFIRMED (wrapper, ScraperFC, Crawlora) |
| `/event/{id}/incidents` | Goals, cards, substitutions with minute | CONFIRMED (apdmatos, wrapper, Crawlora) |
| `/event/{id}/statistics` | Team stats per period and group | CONFIRMED |
| `/event/{id}/shotmap` (optional `/{teamId}`) | Shots with coordinates and xG | CONFIRMED |
| `/event/{id}/heatmap/{teamId}` | Team heatmap points | CONFIRMED (wrapper, Crawlora) |
| `/event/{id}/player/{playerId}/heatmap` | Per-player heatmap | CONFIRMED (ScraperFC, Crawlora) |
| `/event/{id}/player/{playerId}/statistics` | Per-player match stats | UNCONFIRMED path (Crawlora lists the feature; ScraperFC `scrape_player_match_stats` implies it; actual path not seen) |
| `/event/{id}/average-positions` | Average position per player | CONFIRMED-ish (ScraperFC, Crawlora) |
| `/event/{id}/graph` | Momentum | CONFIRMED (apdmatos, ScraperFC) |
| `/event/{id}/managers` | Managers of both sides | CONFIRMED (wrapper, Crawlora) |
| `/event/{id}/best-players/summary`, `/h2h`, `/pregame-form`, `/votes`, `/odds/...`, `/comments`, `/highlights`, `/graph/win-probability` | Extras | Mostly single-client (wrapper); Crawlora mirrors several |

### 3.7 Managers, injuries, national teams, youth, history

| Need | Finding | Status |
|---|---|---|
| Managers | `/event/{id}/managers`, team profile `manager`; Crawlora `manager`, `manager-events`. No manager attribute data. | CONFIRMED for event/team level |
| Injuries / missing players | No standalone league-wide injury endpoint in any client. Per event: `missing_players` in lineups. Per player: Crawlora `player-last-year-summary` (injury periods). Cannot build a global injury list cheaply. | LIMITATION |
| National-team stats | Per player only (`national-team-statistics`). No national-team squad endpoint seen. `unique-tournament` also covers international competitions, so national-team matches are accessible as events. | CONFIRMED (player level) |
| Rankings | Crawlora `ranking-types` (32 rankings), `rankings?type=` (FIFA, UEFA coefficients) | UNCONFIRMED (single vendor) |
| Youth / reserve | Sofascore has pages for some youth competitions (for example U19 Friendly Games; search result only, not fetched) with basic standings and scorers. No source says whether ratings, xG or lineups exist there. | UNCONFIRMED; assume basic only |
| Historical seasons | `/seasons` lists past seasons; `/statistics` and standings take any season id, so history is reachable. How far back advanced stats go per competition is not documented in any source read. | UNCONFIRMED depth |
| Small countries | Categories endpoint lists regions; per ScrapeUnblocker, smaller competitions may have only the score. Sofascore advertises 500+ leagues live-covered (search snippet, livescore marketing). | PARTIAL / UNCONFIRMED per league |

---

## 4. Statistic availability

Granularity: M = per match (event endpoints), S = per season (league-wide `/statistics` or per-player `statistics/overall`). "Coverage" is what sources support; there is NO source giving an authoritative list of competitions with advanced stats. ScrapeUnblocker's README states the principle: top competitions have stats, lineups, ratings and shotmaps, smaller ones may have only the score. Per-event flags (`hasXg`, `hasEventPlayerStatistics`, `hasEventPlayerHeatMap`) exist so coverage can be tested per match from the event object.

| Stat | Available | Granularity | Coverage note |
|---|---|---|---|
| Appearances | yes (`appearances`) | S, M | wherever player stats exist |
| Minutes | yes (`minutesPlayed`) | S, M | same |
| Starts | yes (`matchesStarted`) | S | same |
| Goals | yes | S, M | goals also exist basic (incidents) for almost all covered competitions |
| Assists | yes | S, M | basic in incidents where recorded |
| xG | yes (`expectedGoals`) | S, M | top competitions only (`hasXg` flag per event); coverage list not documented |
| xA | not seen in any field list | n/a | UNCONFIRMED. Only `bigChancesCreated`, `keyPasses`, `passToAssist` seen. |
| Shots / on target / off target | yes (`totalShots`, `shotsOnTarget`, `shotsOffTarget`) | S, M | advanced-stats competitions |
| Big chances (created, missed) | yes | S, M | advanced-stats competitions |
| Pass accuracy | yes (`accuratePasses`, `totalPasses`, `accuratePassesPercentage`, own half, opposition half, final third) | S, M | same |
| Key passes | yes (`keyPasses`) | S, M | same |
| Long balls | yes (`accurateLongBalls`, %) | S, M | same |
| Crosses | yes (`accurateCrosses`, %) | S, M | same |
| Dribbles | yes (`successfulDribbles`, %, `dribbledPast`) | S, M | same |
| Possession lost / dispossessed | yes (`possessionLost`, `dispossessed`) | S, M | same |
| Tackles, interceptions, clearances | yes | S, M | same |
| Blocked shots | yes (`blockedShots`) | S, M | same |
| Duels ground / aerial / total | yes (won and %) | S, M | same |
| Fouls committed / drawn | yes (`fouls`, `wasFouled`) | S, M | same |
| Cards | yes (yellow, red; incidents too) | S, M | basic, broad coverage |
| GK saves, goals prevented | saves and goalkeeper group exist; "goals prevented" field name not seen | S, M | goalkeeper group; exact field names UNCONFIRMED |
| Rating | yes (`rating`, 0-10 style) | S (avg), M | top competitions only; algorithm proprietary |
| Heatmaps | yes (per match per player; Crawlora also lists a season heatmap) | M, S | `hasEventPlayerHeatMap` flag; top competitions |
| Shotmaps | yes with coordinates | M | top competitions |
| Lineups | yes, with formation | M | broad; "confirmed" flag |
| Substitutions | yes (incidents; lineups have substitutes) | M | broad |
| Formations | yes (in lineups) | M | broad |
| Attribute radar | yes (`attribute-overviews`) | S (year-shifted) | undocumented scale and coverage |

Relevant to the "which competitions" question: the open-source corpus does not contain a coverage matrix. The only reliable way is empirical: probe `hasXg` / `hasEventPlayerStatistics` flags on events (only through a licensed route, see section 7).

---

## 5. Using Sofascore-type statistics to derive FM-style 1-20 attributes

This is a design proposal and applies to ANY per-player stats source (Sofascore-like, Opta-like, StatsBomb-like), not only Sofascore. Nothing here has been tested on real data.

### 5.1 What is observable vs estimable

| FM attribute | Evidence quality | Candidate signals (per 90) |
|---|---|---|
| Finishing | medium | goals - xG (needs large sample), conversion %, headed/foot goals |
| Long Shots | medium | goalsFromOutsideTheBox, shotsFromOutsideTheBox |
| Heading | medium-low | aerialDuelsWon %, headedGoals, aerial duels per 90 (role confounded) |
| Passing | medium | accuratePasses %, adjusted for pass difficulty (final-third/opposition-half share), key passes |
| Vision | low-medium | keyPasses, bigChancesCreated, passToAssist, xA if available |
| Crossing | medium | accurateCrosses % and volume |
| Dribbling | medium | successfulDribbles volume and %, dribbledPast (inverse) |
| Tackling | medium | tackles, groundDuelsWon %, minus fouls rate |
| Marking / Positioning (defensive) | low | interceptions, clearances, blockedShots, errors leading to shot/goal |
| Anticipation | low | interceptions per defensive action |
| Technique, First Touch, Flair | low | possessionLost / dispossessed (inverse), dribble success; mostly estimated from position, age, league level |
| Corners, Free kicks, Penalties | medium | setpiece conversion, penaltyConversion, freeKickGoal (small samples) |
| Pace, Acceleration | not directly observable | indirect proxy only: dribble/long-ball-carry volume, age curve; heatmap/average-position range is weak |
| Strength, Jumping | low | aerial/ground duel % (role confounded), height from profile |
| Stamina, Work Rate, Natural Fitness | low-medium | minutes per appearance, matches started, total defensive actions per 90, injury gaps (if available) |
| Aggression, Bravery | low | fouls, cards per 90, duels contested volume |
| Composure, Decisions | very low | pass accuracy under pressure not available; use rating residual only |
| Teamwork, Determination, Leadership, Off the Ball | not observable | priors by position/age/role; random seeded noise |
| Goalkeeping (Reflexes, Handling, One on One, Aerial Reach, Command of Area) | medium for shot-stopping | saves, goals prevented (if available), clean sheets (team-confounded), high claims; others from priors |
| Mental/physical hidden (Consistency, Injury proneness, Big Matches) | partially | rating variance across matches, injury-history length, performance in high-rated fixtures |

Rule: Technical and some Mental attributes are partly observable; Physical (pace, acceleration, strength) are mostly inferred from priors. Do not claim precision the data cannot support.

### 5.2 Pipeline

1. Competition strength adjustment. Give each competition a strength factor `C` (for example from a club Elo or UEFA coefficient-like rating). Compare rates against league-wide percentiles, then map percentile to attribute via a league-relative scale shifted by `C`. Because the league-wide endpoint returns the whole population, percentiles within position within league are computed locally with no extra requests. A player at the 90th percentile in a weak league should land below the same percentile in a strong league. Calibrate `C` using players who moved between leagues (before and after stat ratios), shrinking the estimate.
2. Position and role grouping. Compare only within position group (G/D/M/F from the position filter). Where possible split further (full-back vs centre-back) using profile positions, otherwise accept coarse groups.
3. Minutes threshold and reliability weight. Per stat, weight `w = n / (n + k)` where `n` is minutes (or the relevant event count such as shots for finishing) and `k` a stat-specific stabilization constant (large for finishing/xG overperformance, small for volume stats like tackles). Below roughly 450 minutes treat only the prior as reliable. Below about 900 minutes finishing-style attributes stay mostly prior.
4. Shrinkage toward priors. `estimate = w * observed + (1 - w) * prior`. The prior is the mean attribute for (position, age band, competition tier). Age priors follow a growth/decline curve, for example technical and mental rising to about 27-30 and physical peaking about 24-27.
5. Multi-season blending with confidence decay. Weight seasons by exponential decay (half-life about 1.5 seasons for physical and form-like attributes, 3-4 seasons for technical and mental). Store per-attribute `confidence` in [0,1] that grows with accumulated reliable minutes and decays when the player has no data for a long time, in which case the estimate drifts back to the prior.
6. Missing advanced stats. If a competition lacks xG/key passes, switch to the basic set (goals, assists, cards, minutes, rating if present) and cap confidence for the attributes that need advanced stats. Never invent advanced values.
7. Mapping to 1-20. Convert shrunken percentile within position to 1-20 through a monotone curve calibrated so that league average is about 10-11 for top-division outfield players, elite top-league about 16-18, and weak lower-league averages about 6-9. Keep a separate "current ability" scalar from rating (ratings are proprietary but provide an overall performance signal) used as a consistency check, not as a source of individual attributes.
8. Leave unobservable attributes (Teamwork, Leadership, Off the Ball, Pace, Acceleration) generated from priors plus deterministic seeded variation, and flag them in the data model as `estimated`.
9. Provenance. Store per attribute: source stats, minutes used, strength factor, confidence, season. This lets later data sources replace estimates cleanly.

### 5.3 Using Sofascore's own attribute radar

`/player/{id}/attribute-overviews` returns five category scores (attacking, technical, tactical, defending, creativity) with a position-average comparison and year shift. Scale and derivation are undocumented in sources read. It could serve as a sanity check or additional feature, but its coverage, scale and meaning cannot be verified without direct access; do not make it a dependency.

---

## 6. Licensed and openly-licensed alternatives

Prices and tiers below come from pages fetched or searched this session; confirm before purchase.

| Source | Licence / terms | Coverage | Price (public) | Suitability for a global DB |
|---|---|---|---|---|
| football-data.org | Commercial API, ToS apply | 12 free competitions; paid tiers up to 100 competitions; deep data (lineups, scorers, bookings, squads) from the EUR 29 tier; statistics add-on EUR 15 | Free (10 calls/min) to EUR 199/mo (Pro, 120 calls/min). https://www.football-data.org/pricing | Good for top European/major leagues, schedules, squads. No youth or small-country depth. No season player stat tables. |
| API-Football (api-sports) | Commercial API | Pages say all plans include all competitions and endpoints (players, statistics). Not fetched (403). | Free 100 requests/day; Pro 7,500/day, Ultra 75,000/day, Mega 150,000/day reported by third party at about $19-39/mo (unverified). https://www.api-football.com/pricing , https://www.api-football.com/coverage | Probably the best price/coverage compromise for a global player database, but coverage depth for lower leagues/youth must be verified per competition on their coverage page. |
| Sportmonks | Commercial API | 2,200-2,500 leagues claimed (figures vary across its pages); xG is an add-on from 2024/25 | From about EUR 29 starter to EUR 129+, Enterprise for all leagues. https://www.sportmonks.com/football-api/plans-pricing | Wide coverage claim. Youth coverage not confirmed in sources read. |
| TheStatsAPI | Commercial API | Has xG and a coverage page (not read in depth) | n/a | UNCONFIRMED; https://thestatsapi.com/coverage |
| StatsBomb Open Data | Free with attribution requirement (credit StatsBomb, use logo); licence PDF not read | Selected competitions/seasons only; events, lineups, 360 for some matches | Free. https://github.com/statsbomb/open-data | Excellent for calibrating attribute formulas against event data, not a global database. |
| openfootball | CC0-1.0 (most repos), public domain | Schedules and results for many European/world leagues, World Cups, clubs and stadiums; no player stats | Free. https://github.com/openfootball | Good for fixtures/results/club metadata skeleton, free of legal risk. |
| Transfermarkt datasets (dcaribou) | Repo CC0-1.0, but underlying data is scraped from Transfermarkt whose own terms were not reviewed | 50,000+ players, 790+ clubs, 65 competitions, 124 countries, 88,000+ games, valuations, appearances, lineups, transfers. Updates paused (current to 6 July 2026). | Free. https://github.com/dcaribou/transfermarkt-datasets | Good seed for players, clubs, valuations, but data provenance carries Transfermarkt ToS risk (not assessed) and the pipeline is stalled. |
| Wikidata | CC0 | Large coverage of clubs, players (births, nationality, clubs), many amateur and small-country clubs | Free. https://www.wikidata.org (licence from general knowledge, not fetched) | Useful for identity and club skeleton in small countries. No performance stats. |
| FBref / Opta | Sports-Reference data-use policy restricts scraping; Opta ended the advanced-stats arrangement and FBref removed advanced stats on 2026-01-20 (secondary reporting) | Basic stats remain | n/a | Not a viable source any more for advanced data. https://www.sports-reference.com/data_use.html , https://awfulannouncing.com/soccer/sports-reference-pulls-advanced-data-agreement-violation-dispute.html |
| Statscore | Commercial licensed provider, official partnership programme | Large coverage, per-competition statistics-level table at https://coverage.statscore.com/coverage/sportsapi/competitions | Quote-based | Potential licensed route to youth and small-country data with a published coverage matrix. https://www.statscore.com/service-license-agreement/ |

Gap: no free source offers season statistics for players in lower, youth or small-country leagues. The licensed providers' per-competition coverage tables (API-Football, Statscore, Sportmonks) are the way to learn where such data exists at all.

---

## 7. Final assessment

### 7.1 CONFIRMED capabilities (2+ independent sources)
- Competition discovery: categories, competitions per category, curated top-tournament config, seasons per competition.
- Season tables (total/home/away), rounds, events per round, season event lists.
- Team squad (player profile incl. position, DOB, height, foot, contract expiry, market-value estimate), team season statistics.
- Player profile, per-player per-competition-season statistics, player seasons/competitions listing, national-team stats, transfer history, attribute overview.
- League-wide paged player statistics endpoint (`/unique-tournament/{t}/season/{s}/statistics`, limit 100, offset, accumulation total/per90/perMatch, fields/group, position and other filters). Four independent sources.
- Match-level: event detail, lineups with formation and missing players, incidents, statistics, shotmap, heatmaps, average positions, momentum graph, managers.

### 7.2 UNCONFIRMED (single source or inferred)
- `/unique-tournament/{t}/season/{s}/teams`, `/players`, `/info`, `/cuptrees`, `/player-of-the-season`, top-players variants.
- Exact path of per-event player statistics (`/event/{id}/player/{id}/statistics` is plausible, not seen).
- Goalkeeper field names, "goals prevented", xA (none seen).
- Crawlora-only features: season heatmap, player ratings per season, last-year summary with injuries, statistical rankings, rankings catalogue, penalty history, referee stats.
- Which competitions have xG, ratings, heatmaps, shotmaps; depth of history per competition; youth/reserve coverage; attribute radar formula.
- `datafc`, `aiosofascore`, RapidAPI/APIHub listings (not source-inspected).

### 7.3 LIMITATIONS
- Legal: no official API; Sofascore itself says its data cannot be offered as API endpoints because of upstream provider agreements. The brief says their terms restrict automated collection (text not retrievable by our fetch; comparable sites forbid it explicitly). Using resold scrapers (Crawlora, Apify, ScrapeUnblocker) shifts the technical burden but not necessarily the licensing issue. Do not redistribute Sofascore data inside a shipped game.
- Technical: 403 challenges for plain HTTP clients and datacenter IPs, TLS fingerprint and browser-challenge behaviour reported; clients use Playwright/botasaurus or paid unblockers; endpoints are undocumented and may change without notice; page size capped at 100.
- Coverage: advanced stats, ratings, shotmaps and heatmaps only for top competitions per vendor README; lower, youth and small-country leagues may have scores only; no public coverage matrix; no league-wide injury feed; no national-team squad endpoint seen; no xA.
- Legal fit of tools: ScraperFC is GPL-3.0 (copyleft if code is reused); several repos state no licence.
- Evidence quality: this report has no live verification; all shapes come from other clients' code and docs.

### 7.4 Recommendation
A separate local Sofascore service is NOT worthwhile as a production data dependency for Football Universe:
1. No licensed route exists and the provider itself disclaims providing API access, so a shipped product built on it would carry legal exposure and break on any change.
2. The best technical feature (bulk league stats) is still blocked by anti-bot measures that require browser automation or paid proxies, which an offline game should not carry.
3. Coverage of exactly the places a global database needs (youth, small countries, lower divisions) is the least documented part.

Suggested path instead:
- Treat the Sofascore endpoint map as a design reference for the shape of a stats pipeline (league-wide paged table per competition-season, per90 accumulation, minutes filters) and for the attribute-mapping method in section 5.
- Build the world skeleton from openly licensed data (openfootball CC0, Wikidata CC0, optionally the Transfermarkt CC0 dataset after reviewing its provenance risk).
- For real performance statistics, evaluate a licensed provider (API-Football, Sportmonks or Statscore) by checking their per-competition coverage tables for the divisions that matter, and use StatsBomb open data to calibrate the section-5 formulas.
- If the owner still wants Sofascore, do it only as a personal, offline, non-redistributed research experiment after reading the actual terms and ideally obtaining written permission, and keep the importer behind an adapter interface so it can be swapped for a licensed source.
