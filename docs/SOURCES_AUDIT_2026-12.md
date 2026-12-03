# Data sources audit - real football world database (retrieved 2026-12-03)

Scope: which sources can legally seed an offline, free, open game with REAL clubs, divisions, squads and
players across 211 FIFA associations. Only licence/terms/doc pages were read; no scraping and no calls to
Transfermarkt/Sofascore. "Could not verify" = page unreachable from the research tool (403/404/timeout/blocked).
Not legal advice. Facts about Wikidata properties not re-read this session are marked (from prior knowledge).

Key legal note: facts (a team played a match, a player exists) are not copyrightable in many jurisdictions, but
EU database rights (sui generis) and site terms/contract can still restrict extraction. Licences below are
those of the compilation, not of the underlying facts.

## Summary table

| Source | Clubs/leagues | Squads/players | Results | Licence | Verdict |
|---|---|---|---|---|---|
| Wikidata | yes, global, uneven | yes, uneven | partial | CC0 | USABLE |
| OpenFootball | top leagues + clubs list | no (not confirmed) | yes, major comps | CC0 | USABLE |
| StatsBomb Open Data | competitions only | lineups | events | custom, attribution | USABLE WITH ATTRIBUTION (limited use) |
| football-data.co.uk | ~38 divisions | no | yes, odds | private use only | NOT USABLE |
| Wikipedia / DBpedia | yes | yes | yes | CC BY-SA | USABLE WITH ATTRIBUTION (share-alike) |
| FIFA / UEFA / CAF / AFC / CONMEBOL / CONCACAF / OFC | official | partial | official | all-rights-reserved style | NOT USABLE |
| Sofascore | yes | yes | yes | proprietary | NOT USABLE |
| Transfermarkt | yes | yes | yes | proprietary | NOT USABLE |
| FBref / Opta | yes | yes | yes | proprietary | NOT USABLE |
| TheSportsDB | teams, leagues | players, patchy | events | API terms, CC art only | RESEARCH ONLY (see notes) |
| API-Football free | broad | yes | yes | could not verify | RESEARCH ONLY |
| dcaribou transfermarkt-datasets | clubs, players | yes | yes | CC0 claimed on scraped data | NOT USABLE (tainted) |
| martj42 international_results | national teams only | scorers | 50k+ matches | CC0 | USABLE |

## 1. Wikidata
- Offers: clubs (class Q476028 association football club, instance of / country P17 / league P118 / home venue P115 /
  inception P571 / coordinates P625 / sport P641), leagues and divisions (Q15991303 league, "part of"/"follows"
  chain for tiers), players (Q937857 association football player; position P413, date of birth P569, nationality
  P27, citizenship, height P2048, member of sports team P54 with start/end qualifiers, number P1618), national
  teams (P1532 country for sport). (from prior knowledge; not re-fetched.) No season stats or coaches beyond
  sporadic P286 head coach; match results sparse.
- Coverage: strong for top European leagues and any club with a Wikipedia article; thin and inconsistent for
  lower divisions, Africa, Asia, Oceania. Squads are historical career entries (P54), not season rosters;
  current squads are often stale. Must measure per-country completeness before relying on it.
- Licence: URL https://www.wikidata.org/wiki/Wikidata:Licensing , retrieved 2026-12-03. Main-namespace data is
  "released into the public domain under Creative Commons Zero." (CC0)
- Access: JSON/RDF dumps weekly (https://www.wikidata.org/wiki/Wikidata:Database_download, 2026-12-03; full JSON
  was 130.53 GiB gz in the Jan 2024 example), partial dumps via WDumper, public SPARQL endpoint (usage limits page
  not read; could not verify limits). Bulk access explicitly intended.
- Redistribution/commercial: allowed without restriction (CC0). Attribution not required, but give it anyway.
- Verdict: USABLE. Backbone for club/league structure. Note: images and linked Wikipedia/Commons text are NOT CC0.

## 2. OpenFootball (github.com/openfootball)
- Offers: org lists 36 repos: clubs ("world's football clubs & stadiums"), world (major leagues in North America,
  Asia, Africa, Australia), england, europe, espana, south-america, worldcup(.json), club-worldcup, football.json,
  spec. Fixtures/results in Football.TXT, JSON and football.db (SQLite). Squads/players: not confirmed; the world
  cup repos carry rosters for some tournaments only (could not verify depth).
- Licence: URL https://github.com/openfootball , retrieved 2026-12-03. Most repos show CC0-1.0, descriptions say
  "free open public domain". awesome-football repo shows no licence (it is only an index). Check per repo.
- Access: files in git, clone freely. Redistribution/commercial: allowed (CC0).
- Verdict: USABLE. Good for results/fixtures and a seed club list; coverage mostly top divisions, uneven recency.

## 3. StatsBomb Open Data
- Offers: JSON events, lineups, matches, competitions, some 360 frames for selected competitions only (not a
  world database; no club master list, no lower divisions).
- Terms: URL https://github.com/statsbomb/open-data , retrieved 2026-12-03. Page requires crediting StatsBomb as
  source and using their logo when sharing work; it says data is for "research projects and genuine interest in
  football analytics". LICENSE.pdf/terms PDF could not be read (fetch failed), so commercial/redistribution
  terms could not verify.
- Verdict: USABLE WITH ATTRIBUTION for calibrating match-model statistics (non-redistributed); do not bundle
  raw data until the terms PDF is read. Not a source of clubs/squads.

## 4. football-data.co.uk
- Offers: CSV results, match stats, betting odds for ~22 European divisions and ~16 other top divisions (England
  to tier 5, Scotland, Germany, Italy, Spain, France, etc.; extras like Brazil, Japan, USA, Mexico).
- Terms: URL https://www.football-data.co.uk/data.php , retrieved 2026-12-03. Data is free but "intended for
  private individuals only" and commercial or data-training use "using automated bots/scrapers/AI" is not
  permitted. notes.txt lists its own sources (XScores, BBC, Flashscore, ESPN, bookmakers): upstream terms unknown.
- Verdict: NOT USABLE for bundling or bulk automated ingestion into the game. A user may manually download for
  private calibration only.

## 5. Wikipedia / DBpedia
- Offers: everything (clubs, league tables, season squads, results, coaches, lower divisions) as prose and
  infoboxes; coverage excellent for Europe/Americas top tiers, weaker elsewhere. DBpedia is a derived extraction.
- Licence: https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use , retrieved 2026-12-03: text is CC BY-SA 4.0
  (and GFDL); reuse requires attribution (link to page or author list) and share-alike for modified text.
  Section 4 bars "abusive or disruptive" automated use; use dumps, not crawling, and follow the Robot/User-Agent
  policy. DBpedia site (dbpedia.org, dbpedia.org/about) could not be reached (timeout/refused); its data is
  documented as CC BY-SA, could not verify this session.
- Share-alike risk: copying extracted text/tables into a database that is redistributed may make that derived
  dataset CC BY-SA. Individual facts (names, dates) carry less risk than prose or whole tables.
- Verdict: USABLE WITH ATTRIBUTION; use only to fill gaps, as facts, with page-level attribution file.

## 6. Official federations
- FIFA: https://inside.fifa.com/en/legal/terms-of-service , 2026-12-03. Sec 6.6: "You may not use any robots,
  spiders or other automated programmes" (framed around manipulating the platforms, esp. tickets). Sec 5.3/6.5:
  content licence is private, non-commercial; no commercial use without written consent. Rankings and rosters are
  therefore not a free dataset. Verdict: NOT USABLE (facts like a national team's name are fine; do not copy
  feeds).
- UEFA: https://www.uefa.com/terms-and-conditions/ returned 404 and /legal/ returned 404; could not verify.
  Treat as all rights reserved. NOT USABLE until read.
- CAF, AFC, CONMEBOL, CONCACAF, OFC: terms pages not fetched (time-boxed); could not verify. Assume the same
  as FIFA/UEFA (proprietary, no open licence, no bulk data offering). NOT USABLE; they remain useful only as
  human references to verify competition structure.

## 7. Sofascore
- Offers: clubs, leagues, squads, player profiles, season stats, results, wide global and lower-division
  coverage. No public documented API.
- Terms: https://www.sofascore.com/terms-of-use and /terms-of-service both returned HTTP 404 (and sofascore.com
  redirected to http), so the exact automated-access wording could not verify. Third-party scraper vendors tell
  users to comply with Sofascore's ToS, which implies restrictions, but that is secondhand.
- Verdict: NOT USABLE (no licence for redistribution found; no permission for bulk access found). Do not
  scrape or call the private API.

## 8. Transfermarkt
- Offers: most complete worldwide squads, market values, transfers, coaches, lower divisions.
- Terms: transfermarkt.com/.co.uk /intern/anb are blocked to the research tool, so the primary text could not
  verify. Secondhand (2018 R-pkg-devel thread, https://stat.ethz.ch/pipermail/r-package-devel/2018q1/002327.html):
  Transfermarkt states the data is copyrighted under German law with "no license whatsoever" and blocks bots.
  Reported German notice bars commercial resale and reproduction without written consent. Treat as prohibited.
- Verdict: NOT USABLE. Their market values are proprietary editorial estimates. Any CC0 repackaging of
  scraped Transfermarkt data (dcaribou/transfermarkt-datasets, https://github.com/dcaribou/transfermarkt-datasets,
  labelled CC0-1.0, built by an "automated collection pipeline", updates paused at 2026-07-06) does not cure
  the upstream restriction: treat as NOT USABLE / tainted. Page contains no Transfermarkt-terms disclaimer.

## 9. FBref / Opta
- Offers: squads, season stats, results for many leagues (basic data only now).
- Terms: https://www.sports-reference.com/data_use.html returned 403, so could not verify the text. Press
  reports (awfulannouncing.com, theixsports.com) say advanced Opta stats were removed from FBref in January 2026
  after an Opta/Stats Perform dispute. Opta data is commercially licensed.
- Verdict: NOT USABLE (proprietary; unverified bot rules; dataset itself shrinking).

## 10. TheSportsDB
- Offers: teams, leagues, players, events, artwork; community-edited; limited free tier (v1 key "123", 30 req/min,
  many endpoints capped; v2 premium). Source: https://www.thesportsdb.com/documentation , 2026-12-03.
- Terms: https://www.thesportsdb.com/docs_terms_of_use.php , 2026-12-03: "You may publicly display API data and
  monetise projects that use it"; "You can scrape, copy and modify content returned from the API using the
  official end points" but "Please do not scrape our website"; "You cannot resell our API in any way";
  attribution optional; app-store publishing needs a paid subscription; third-party content needs owner permission;
  only original artwork is Creative Commons; no licence named for text data.
- Verdict: RESEARCH ONLY for the project (no explicit permission to redistribute the dataset inside a shipped
  game; free tier is throttled; data quality in lower divisions unknown). Could be used to cross-check names.

## 11. API-Football (api-sports.io)
- Offers: broad global coverage (claims 1,000+ competitions; not verified). Free tier is a request-limited plan
  (about 100 requests/day by memory; not verified). Pages https://www.api-football.com/pricing, /, and the terms
  returned 403 or DNS error; could not verify.
- Verdict: RESEARCH ONLY (API terms generally forbid caching/redistribution of the dataset; verify before use).

## 12. Other open datasets
- martj42/international_results (https://github.com/martj42/international_results , 2026-12-03): CC0-1.0, 50,000+
  men's internationals since 1872, scorers, shootouts. Sources: Wikipedia, rsssf, federation sites. USABLE for
  national-team history and Elo-like strength priors.
- Kaggle (e.g. davidcariboo/player-scores): page text did not load, licence could not verify; it is the
  Transfermarkt scrape above. Avoid.
- Not read this session (candidates to check next): RSSSF (copyright per article, no open licence known),
  ClubElo (clubelo.com, API terms not read), Wikimedia Commons (logos mostly non-free; do not ship real crests),
  GeoNames (CC BY 4.0, for city/region coordinates; not verified here), EA FC / FM data (proprietary).

## Recommendation (ranked)

(a) Club / league structure worldwide
1. Wikidata (CC0) - clubs, countries, tier chain, stadium, founding year, coordinates. Run per-country coverage
   audit; expect gaps below tier 2 and in Africa/Asia/Oceania.
2. OpenFootball `clubs` / `world` / `europe` / `south-america` (CC0) - validation and fixture structure.
3. Wikipedia (CC BY-SA) via dumps - manual gap fill of division pyramids; keep an attribution manifest.
4. Procedural generation for uncovered tiers (see below), flagged `synthetic=true`.

(b) Squads / players
1. Wikidata P54 membership + player items (CC0) for real names/birth dates/positions where present.
2. Wikipedia (CC BY-SA) for current top-flight squads, facts only, attributed.
3. Procedurally generated squads (names from open per-country name lists, ratings from league strength) for
   the large majority of clubs. No licensed source gives free worldwide squads. Do NOT ship Transfermarkt,
   Sofascore, FBref, FIFA ratings or EA data.

(c) Results / history
1. OpenFootball (CC0) for league and cup seasons in covered countries.
2. martj42/international_results (CC0) for national teams.
3. Wikidata/Wikipedia for league champions history.
4. StatsBomb (attribution) only for calibrating the match engine; football-data.co.uk for private calibration
   only, never bundled.

What remains uncovered
- Real, complete lower-division clubs and rosters outside Europe and the top Americas leagues: no open source.
- Current-season rosters worldwide, market values, contract data, youth players: no open source; must be
  synthetic or community-contributed (e.g. an editable mod pack under CC0/CC BY the players write themselves).
- Verification gaps from this audit: UEFA/CAF/AFC/CONMEBOL/CONCACAF/OFC terms, Sofascore terms text, Transfermarkt
  primary terms, StatsBomb LICENSE.pdf, DBpedia licence, API-Football terms, Wikidata SPARQL usage limits.
