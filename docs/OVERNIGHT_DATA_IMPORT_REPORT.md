# Overnight Global Football Database Expansion — report

Measured files only (`experiments/results/`, `data/fds/`). Tests: full suite 323 passed, exit 0 (2026-12-04 07:4x, FU_TM_SNAPSHOT=off). Frontend build: npm run build exit 0 (6 s).

Vocabulary: **discovered** = known to exist (ids, profiles, participant lists); **downloaded** = answer stored in the live cache;
**verified** = passed the integration rules (complete participant list, tier, identity by id) and the integrity/invariant checks;
**integrated** = present in the simulated world (a discovered club is NOT a simulated club).

## Importer (Transfermarkt, live, 1 request / 3 s, owner-confirmed permission)

- started 2026-12-03T23:56:09, last checkpoint 2026-12-04T07:07:22, last OK request 2026-12-04T07:07:19
- requests this run: processed 8,554, OK 8,501, failed 52 (parser/network errors 1), source refusals 0, stopped: queue exhausted (nothing new discovered)
- queue: {'done': 16285, 'failed': 98}; done by kind: {'club profiles': 6076, 'competition lists': 646, 'squads': 9563}
- downloaded (live cache): 16,285 answers = 646 competition lists, 6,076 club profiles, 9,563 squads with 201,219 distinct players; 57.7 MB
- discovered (last re-discovery): {'competitions_found': 552, 'competitions_with_members': 480, 'competitions_assigned_to_association': 449, 'associations': 120, 'clubs': 10409, 'clubs_with_competition': 7462, 'squads_cached': 10396, 'squads_missing': 13, 'pending_profiles': 2947, 'pending_competitions': 72, 'pending_tier_profiles': 0, 'stopped': None}

## Integration of the newest pinned snapshot

- snapshot 2026-12-04T06:50:37 (15,950 files, list sha256 `bde16e0867bea053…`), world build 122.5 s, integrity issues 1, invariant issues 0
- verified + integrated: divisions created 229 (regional groups 140), clubs created 4624 (999 without a division, real squad only), real players added 163,923, synthetic squads replaced by real ones 722, real squads of new clubs 4592, new clubs still with a labelled synthetic squad 32
- not integrated (reasons): {'unplaced': 25, 'participant list not fetched yet (only clubs known from their profiles)': 18, 'not a tiered national league per Transfermarkt (tier unknown)': 47, 'only 5 of 27 clubs are new to the world': 1, 'not a tiered national league per Transfermarkt (Youth league)': 11, 'not a tiered national league per Transfermarkt (Reserve league)': 2, 'tier 2 already has a division from another source and Transfermarkt lists one le': 5, 'tier 3 already has a division from another source and Transfermarkt lists one le': 1, 'only 4 of 23 clubs are new to the world': 1, 'not a tiered national league per Transfermarkt (Regional Championship)': 9, 'not a tiered national league per Transfermarkt (Play-Offs)': 2, 'tier 1 already has a division from another source and Transfermarkt lists one le': 2, 'only 4 of 9 clubs are new to the world': 1}
- equivalent to an existing division (no second table): 131; clubs matched by association + name (review list in the cycle file): 421; persons skipped as same name + birth date as an existing real player: 44

## Notes, obstacles and open points (written by hand after the generated sections)

- **Source refusals: 0** all night (no 403/429/CAPTCHA). All 98 failed requests are HTTP 404 (mostly cups and a few searches/squads
  that Transfermarkt does not serve) plus 1 network error; they are not retried. The 500s from the parser on heights ('1 87m') and
  dotted member counts were fixed locally (`services/transfermarkt-api-patch/patch_parse_numbers.py`, in the Dockerfile; image
  `:bee4c49-patched-build`); one graceful stop, one container restart, `retry-failed`, every retried request succeeded.
- **Importer ended by itself** ("queue exhausted, nothing new discovered") at 07:07. The last integrated snapshot is 06:50 (15,950
  files); the ~330 answers downloaded after it are in the live cache and enter the world at the next `tm_world snapshot`.
- **Discovered ≠ integrated.** 10,409 clubs and 552 competitions are known to the importer; 7,157 clubs are simulated. 2,947 club
  profiles are not queued on purpose: profiles are only fetched where they decide placement (associations without real players,
  tier lookups); their clubs' squads are downloaded.
- **Country-name search was weak** (86 associations searched, few hits: Belize, Comoros, Hong Kong, Puerto Rico, Sri Lanka ...; some
  answers name another country, e.g. 'Niger' → Nigeria, 'Togo' → Venezuela, and are filed under the country Transfermarkt gives).
  Generic league-term searches with result pages found competitions in 74 countries, including new African and Asian ones.
- **Not integrated, by reason** (list above): international/confederation competitions have no single country and stay unplaced;
  youth, reserve, play-off and regional-championship items are not tiered national leagues; a list made mostly of clubs that are
  already placed is not turned into a second division (so the division count of an association can drop between cycles, e.g. FR5H).
- **Integrity: 1 flagged 'duplicate person'** = two DIFFERENT Transfermarkt players (ids 334806 and 393206, same common name,
  German amateur clubs) whose source gives neither birth date nor age; the placeholder birth day (spread by id, labelled
  UNKNOWN in provenance) collided. Correctly NOT merged (never by name alone); left flagged.
- **Hybrid-mode bug found by the final test run and fixed**: the overnight Wikidata seasons discovery cached `seasons_SLV.json`;
  `wikidata.covered_codes` then counted El Salvador as covered although the import refuses its chain root ('Tercera Division'), so
  hybrid worlds had no Salvadoran clubs. `covered_codes` now applies the same root check (regression test added). Real mode was
  not affected.
- **Coverage layers** in `docs/GLOBAL_COVERAGE.md` now build the open/legacy layers with `FU_TM_SNAPSHOT=off` and show the live
  Transfermarkt snapshot as its own layer (before, the 'open, redistributable' row silently included it).
- **Build times**: a cold world build with the full snapshot takes 62–171 s (first reads + sha256 checks of ~16k files); warm builds
  13–24 s. `world_creation_s` above is a warm build.
- **Wikidata resume loop** (`data/fds/wd_resume_loop.sh`) checks for 'done' instead of 'completed' and ran harmless no-op rounds,
  exiting with code 1 at the end; not fixed yet.
- **Sofascore**: not used live (no API key yet). Nothing else from Sofascore was imported.
- Market value is never shown as a transfer fee; abilities derived from it are labelled ESTIMATED.

## Before / after (real world)

| metric | before | after |
|---|---:|---:|
| associations_with_real_league | 110 | 138 |
| associations_with_real_players_in_their_clubs | 55 | 128 |
| associations_with_real_players_by_nationality | 162 | 204 |
| competitions_total | 191 | 422 |
| league_divisions | 161 | 391 |
| parallel_divisions_regional_groups | 4 | 146 |
| max_pyramid_depth | 5 | 6 |
| clubs_alive | 2,520 | 7,157 |
| teams_non_first | 0 | 412 |
| players_total | 57,601 | 208,194 |
| real_players_unique | 25,631 | 189,554 |
| duplicate_real_players_same_name_and_birth | 0 | 2 |
| catalog_integrity_issues | 0 | 1 |
| world_creation_s | 8.0 | 21.64 |
| save_size_bytes | 4,304,009 | 15,229,429 |
| seconds_per_1000_matches | 3.624 | 3.253 |
| rss_mb_after_sim | 207 | 751 |
| tm_live_cache_bytes | 479,401 | 58,865,993 |
| squads (real / partly / synthetic) | 919 / 4 / 1597 | 6212 / 25 / 920 |

## Per confederation

| confed | assocs | with league (b→a) | with real players in clubs (b→a) | divisions (b→a) | clubs (b→a) | real players (b→a) | synthetic (b→a) |
|---|---:|---:|---:|---:|---:|---:|---:|
| AFC | 46 | 22→36 | 2→34 | 35→80 | 527→1,204 | 3,126→28,271 | 9,194→6,926 |
| CAF | 54 | 18→21 | 0→15 | 19→23 | 372→530 | 0→8,806 | 7,827→5,958 |
| CONCACAF | 35 | 6→14 | 0→13 | 8→19 | 132→319 | 0→7,215 | 2,788→1,898 |
| CONMEBOL | 10 | 8→10 | 0→10 | 12→25 | 226→763 | 0→16,406 | 4,806→4,030 |
| OFC | 11 | 2→3 | 0→2 | 2→4 | 22→47 | 0→820 | 467→423 |
| UEFA | 55 | 54→54 | 53→54 | 85→240 | 1,241→4,294 | 20,835→117,346 | 10,472→12,786 |

## Per association (changed ones first)

| assoc | status after | divisions (b→a) | depth (b→a) | clubs (b→a) | real players (b→a) | completeness after |
|---|---|---:|---:|---:|---:|---:|
| ALB | several tiers | 1→2 | 1→2 | 10→22 | 262→652 | 0.939 |
| ALG | top division only | 1→1 | 1→1 | 16→19 | 0→512 | 0.863 |
| AND | several tiers | 1→2 | 1→2 | 10→20 | 218→477 | 0.844 |
| ARG | several tiers | 1→5 | 1→3 | 30→151 | 0→3,240 | 0.8 |
| ARM | several tiers | 1→2 | 1→2 | 15→28 | 251→812 | 0.89 |
| AUS | several tiers | 1→3 | 1→2 | 11→41 | 0→1,283 | 0.928 |
| AUT | several tiers | 2→11 | 2→4 | 27→172 | 332→4,800 | 0.919 |
| BAN | top division only | 1→1 | 1→1 | 15→20 | 0→386 | 0.674 |
| BEL | several tiers | 2→7 | 2→5 | 27→119 | 436→3,110 | 0.877 |
| BHR | top division only | 1→1 | 1→1 | 12→12 | 0→19 | 0.075 |
| BHU | top division only | 0→1 | 0→1 | 0→10 | 0→286 | 0.941 |
| BIH | several tiers | 3→3 | 2→2 | 52→64 | 271→1,121 | 0.67 |
| BLR | several tiers | 2→2 | 2→2 | 29→39 | 0→779 | 0.818 |
| BLZ | top division only | 0→1 | 0→1 | 0→7 | 0→171 | 0.91 |
| BOL | top division only | 1→1 | 1→1 | 21→28 | 0→473 | 0.656 |
| BRA | several tiers | 2→2 | 2→2 | 39→248 | 0→5,537 | 0.826 |
| BRU | top division only | 0→1 | 0→1 | 0→13 | 0→297 | 0.856 |
| BUL | several tiers | 1→2 | 1→2 | 16→34 | 379→907 | 0.927 |
| CAM | top division only | 1→1 | 1→1 | 22→23 | 0→327 | 0.562 |
| CAN | top division only | 0→1 | 0→1 | 3→10 | 0→252 | 0.93 |
| CHI | several tiers | 0→3 | 0→3 | 0→46 | 0→1,120 | 0.927 |
| CHN | several tiers | 2→7 | 2→3 | 34→99 | 0→2,225 | 0.807 |
| CIV | top division only | 1→1 | 1→1 | 23→23 | 0→85 | 0.172 |
| COL | several tiers | 1→2 | 1→2 | 20→42 | 0→984 | 0.827 |
| COM | top division only | 0→1 | 0→1 | 0→30 | 0→855 | 0.925 |
| CRC | top division only | 1→1 | 1→1 | 12→16 | 0→397 | 0.778 |
| CRO | several tiers | 1→2 | 1→2 | 10→25 | 281→757 | 0.937 |
| CYP | several tiers | 4→4 | 4→4 | 49→58 | 371→922 | 0.62 |
| CZE | several tiers | 2→4 | 2→3 | 27→105 | 432→2,847 | 0.91 |
| DEN | several tiers | 2→4 | 2→4 | 23→52 | 308→1,471 | 0.889 |
| DOM | top division only | 0→1 | 0→1 | 0→8 | 0→239 | 0.93 |
| ECU | several tiers | 2→2 | 2→2 | 27→41 | 0→727 | 0.695 |
| EGY | top division only | 1→1 | 1→1 | 18→29 | 0→757 | 0.776 |
| ENG | several tiers | 4→7 | 4→6 | 86→209 | 1,086→5,596 | 0.878 |
| ESP | several tiers | 2→9 | 2→4 | 42→189 | 1,012→4,977 | 0.922 |
| EST | several tiers | 1→3 | 1→3 | 10→30 | 251→700 | 0.932 |
| ETH | top division only | 0→1 | 0→1 | 0→20 | 0→653 | 0.946 |
| FIJ | top division only | 1→1 | 1→1 | 12→19 | 0→322 | 0.601 |
| FIN | several tiers | 2→6 | 2→5 | 26→91 | 301→2,197 | 0.861 |
| FRA | several tiers | 2→13 | 2→5 | 36→252 | 897→6,570 | 0.897 |
| FRO | several tiers | 1→2 | 1→2 | 10→20 | 274→553 | 0.929 |
| GEO | several tiers | 2→2 | 2→2 | 33→38 | 245→532 | 0.58 |
| GER | several tiers | 2→34 | 2→6 | 36→650 | 1,000→20,183 | 0.939 |
| GHA | top division only | 1→1 | 1→1 | 18→24 | 0→671 | 0.807 |
| GRE | several tiers | 2→2 | 2→2 | 27→55 | 390→1,563 | 0.892 |
| GUA | top division only | 0→1 | 0→1 | 0→13 | 0→378 | 0.889 |
| HON | top division only | 1→1 | 1→1 | 18→23 | 0→422 | 0.635 |
| HUN | several tiers | 1→2 | 1→2 | 12→29 | 335→831 | 0.939 |
| IDN | several tiers | 0→3 | 0→3 | 0→60 | 0→1,803 | 0.942 |
| IND | several tiers | 1→4 | 1→4 | 12→57 | 0→1,523 | 0.864 |
| IRL | several tiers | 2→3 | 2→3 | 24→41 | 297→967 | 0.835 |
| IRN | several tiers | 0→3 | 0→3 | 0→62 | 0→2,042 | 0.943 |
| IRQ | top division only | 0→1 | 0→1 | 0→21 | 0→658 | 0.941 |
| ISL | several tiers | 1→3 | 1→3 | 12→36 | 263→839 | 0.929 |
| ISR | several tiers | 2→2 | 2→2 | 29→37 | 357→920 | 0.836 |
| ITA | several tiers | 2→14 | 2→4 | 40→270 | 1,034→8,342 | 0.939 |
| JAM | top division only | 0→1 | 0→1 | 0→15 | 0→583 | 0.951 |
| JOR | top division only | 1→1 | 1→1 | 23→24 | 0→316 | 0.496 |
| JPN | several tiers | 6→19 | 5→6 | 94→210 | 1,859→5,981 | 0.929 |
| KAZ | several tiers | 1→2 | 1→2 | 16→30 | 351→709 | 0.922 |
| KGZ | top division only | 0→1 | 0→1 | 0→16 | 0→391 | 0.938 |
| KOR | several tiers | 4→4 | 4→4 | 56→60 | 1,267→1,515 | 0.794 |
| KOS | top division only | 1→1 | 1→1 | 10→11 | 261→286 | 0.92 |
| KSA | several tiers | 3→3 | 3→3 | 47→59 | 0→1,092 | 0.688 |
| KUW | top division only | 1→1 | 1→1 | 15→15 | 0→28 | 0.09 |
| LAO | top division only | 0→1 | 0→1 | 0→12 | 0→330 | 0.859 |
| LBN | top division only | 1→1 | 1→1 | 14→19 | 0→373 | 0.719 |
| LBY | top division only | 0→1 | 0→1 | 0→36 | 0→1,044 | 0.931 |
| LTU | several tiers | 2→2 | 2→2 | 23→37 | 236→645 | 0.726 |
| LUX | several tiers | 1→2 | 1→2 | 16→32 | 393→860 | 0.927 |
| LVA | several tiers | 1→2 | 1→2 | 10→24 | 264→659 | 0.927 |
| MAR | top division only | 1→1 | 1→1 | 16→31 | 0→539 | 0.622 |
| MAS | several tiers | 1→2 | 1→2 | 14→37 | 0→861 | 0.796 |
| MDA | several tiers | 1→2 | 1→2 | 11→27 | 197→685 | 0.897 |
| MDV | top division only | 1→1 | 1→1 | 10→16 | 0→241 | 0.592 |
| MEX | several tiers | 2→2 | 2→2 | 33→45 | 0→1,104 | 0.776 |
| MKD | top division only | 1→1 | 1→1 | 12→13 | 268→297 | 0.911 |
| MLT | several tiers | 1→3 | 1→3 | 14→42 | 321→1,291 | 0.936 |
| MNE | several tiers | 1→2 | 1→2 | 10→21 | 226→576 | 0.929 |
| MNG | top division only | 1→1 | 1→1 | 16→16 | 0→38 | 0.111 |
| MYA | top division only | 1→1 | 1→1 | 15→20 | 0→375 | 0.667 |
| NCA | top division only | 0→1 | 0→1 | 0→10 | 0→367 | 0.953 |
| NED | several tiers | 2→2 | 2→2 | 34→42 | 464→742 | 0.662 |
| NGA | top division only | 1→1 | 1→1 | 54→57 | 0→795 | 0.498 |
| NIR | several tiers | 1→3 | 1→3 | 12→38 | 281→1,066 | 0.937 |
| NOR | several tiers | 2→10 | 2→4 | 31→145 | 400→4,052 | 0.927 |
| NZL | top division only | 0→2 | 0→1 | 2→20 | 0→498 | 0.924 |
| OMA | top division only | 0→1 | 0→1 | 0→15 | 0→486 | 0.922 |
| PAN | several tiers | 2→2 | 2→2 | 27→35 | 0→413 | 0.445 |
| PAR | several tiers | 1→2 | 1→2 | 12→33 | 0→784 | 0.825 |
| PER | several tiers | 2→3 | 2→3 | 40→96 | 0→1,730 | 0.734 |
| PHI | several tiers | 2→2 | 2→2 | 26→35 | 0→361 | 0.419 |
| POL | several tiers | 2→7 | 2→4 | 34→135 | 489→3,686 | 0.896 |
| POR | several tiers | 2→7 | 2→4 | 32→136 | 458→3,836 | 0.926 |
| PUR | top division only | 0→1 | 0→1 | 0→10 | 0→396 | 0.959 |
| QAT | top division only | 1→1 | 1→1 | 18→22 | 0→713 | 0.889 |
| ROU | several tiers | 1→2 | 1→2 | 16→38 | 423→1,152 | 0.935 |
| RSA | top division only | 1→1 | 1→1 | 16→21 | 0→610 | 0.827 |
| RUS | several tiers | 1→4 | 1→4 | 16→113 | 430→3,012 | 0.925 |
| RWA | top division only | 1→1 | 1→1 | 18→19 | 0→90 | 0.215 |
| SCO | several tiers | 1→5 | 1→5 | 12→61 | 305→1,745 | 0.933 |
| SEN | several tiers | 1→2 | 1→2 | 16→35 | 0→634 | 0.622 |
| SGP | top division only | 0→1 | 0→1 | 0→16 | 0→357 | 0.856 |
| SLV | top division only | 0→1 | 0→1 | 0→13 | 0→438 | 0.948 |
| SOM | top division only | 1→1 | 1→1 | 18→18 | 0→18 | 0.048 |
| SRB | several tiers | 1→2 | 1→2 | 16→52 | 423→1,487 | 0.91 |
| SUI | several tiers | 3→10 | 3→5 | 27→151 | 326→4,515 | 0.925 |
| SVK | several tiers | 1→2 | 1→2 | 12→42 | 315→1,215 | 0.938 |
| SVN | several tiers | 1→2 | 1→2 | 10→42 | 249→1,204 | 0.935 |
| SWE | several tiers | 3→4 | 3→3 | 53→78 | 393→1,506 | 0.783 |
| THA | several tiers | 0→2 | 0→2 | 0→37 | 0→1,048 | 0.94 |
| TJK | top division only | 0→1 | 0→1 | 0→12 | 0→247 | 0.901 |
| TLS | top division only | 0→1 | 0→1 | 0→10 | 0→243 | 0.931 |
| TPE | several tiers | 1→2 | 1→2 | 10→19 | 0→351 | 0.734 |
| TUN | several tiers | 2→2 | 2→2 | 39→42 | 0→1,048 | 0.813 |
| TUR | several tiers | 1→7 | 1→4 | 18→129 | 476→4,392 | 0.941 |
| UAE | several tiers | 2→2 | 2→2 | 29→38 | 0→839 | 0.772 |
| UGA | top division only | 1→1 | 1→1 | 16→22 | 0→495 | 0.762 |
| UKR | several tiers | 1→3 | 1→3 | 16→74 | 412→2,026 | 0.926 |
| URU | several tiers | 2→3 | 2→2 | 37→47 | 0→934 | 0.745 |
| USA | several tiers | 1→4 | 1→3 | 27→102 | 0→2,055 | 0.883 |
| UZB | several tiers | 0→2 | 0→2 | 0→30 | 0→796 | 0.927 |
| VEN | several tiers | 0→2 | 0→2 | 0→31 | 0→877 | 0.914 |
| VIE | top division only | 0→1 | 0→1 | 0→14 | 0→440 | 0.942 |
| WAL | several tiers | 1→3 | 1→2 | 15→49 | 291→1,377 | 0.937 |
| AFG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| AIA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ANG | top division only | 1→1 | 1→1 | 18→18 | 0→0 | 0.0 |
| ARU | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ASA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ATG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| AZE | top division only | 1→1 | 1→1 | 12→12 | 293→293 | 0.939 |
| BAH | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| BDI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| BEN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| BER | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| BFA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| BOT | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| BRB | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CAY | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CGO | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CHA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CMR | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| COD | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| COK | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CPV | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CTA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CUB | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| CUW | top division only | 1→1 | 1→1 | 12→12 | 0→0 | 0.0 |
| DJI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| DMA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| EQG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ERI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GAB | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GAM | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GIB | top division only | 1→1 | 1→1 | 12→12 | 276→276 | 0.911 |
| GNB | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GRN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GUI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GUM | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| GUY | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| HAI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| HKG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| KEN | top division only | 1→1 | 1→1 | 18→18 | 0→0 | 0.0 |
| LBR | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| LCA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| LES | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| LIE | no national league (confirmed) | 0→0 | 0→0 | 7→7 | 0→0 | 0.0 |
| MAC | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MAD | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MLI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MOZ | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MRI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MSR | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MTN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| MWI | top division only | 1→1 | 1→1 | 16→16 | 0→0 | 0.0 |
| NAM | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| NCL | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| NEP | top division only | 1→1 | 1→1 | 12→12 | 0→0 | 0.0 |
| NIG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| PAK | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| PLE | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| PNG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| PRK | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SAM | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SDN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SEY | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SKN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SLE | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SMR | top division only | 1→1 | 1→1 | 16→16 | 331→331 | 0.914 |
| SOL | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SRI | top division only | 1→1 | 1→1 | 22→22 | 0→0 | 0.0 |
| SSD | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| STP | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SUR | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SWZ | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| SYR | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| TAH | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| TAN | top division only | 1→1 | 1→1 | 16→16 | 0→0 | 0.0 |
| TCA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| TGA | top division only | 1→1 | 1→1 | 8→8 | 0→0 | 0.0 |
| TKM | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| TOG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| TRI | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| VAN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| VGB | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| VIN | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| VIR | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| YEM | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ZAM | top division only | 1→1 | 1→1 | 18→18 | 0→0 | 0.0 |
| ZIM | top division only | 1→1 | 1→1 | 18→18 | 0→0 | 0.0 |

Data: Transfermarkt (transfermarkt.com), Wikidata (CC0), Wikipedia (CC BY-SA), OpenFootball (CC0). Raw data stays out of Git.
