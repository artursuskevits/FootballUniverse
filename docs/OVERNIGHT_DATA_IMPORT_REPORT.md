# Overnight Global Football Database Expansion — report

Measured files only (`experiments/results/`, `data/fds/`). Tests: full suite 327 passed, exit 0 (2026-12-04, FU_TM_SNAPSHOT=off). Frontend build: npm run build exit 0.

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

- snapshot 2026-12-04T09:26:35 (16,285 files, list sha256 `a0a7e0ef09ad91f0…`), world build 267.6 s, integrity issues 1, invariant issues 0
- verified + integrated: divisions created 238 (regional groups 149), clubs created 4826 (1054 without a division, real squad only), real players added 170,402, synthetic squads replaced by real ones 722, real squads of new clubs 4794, new clubs still with a labelled synthetic squad 32
- not integrated (reasons): {'unplaced': 31, 'participant list not fetched yet (only clubs known from their profiles)': 17, 'not a tiered national league per Transfermarkt (tier unknown)': 57, 'only 5 of 27 clubs are new to the world': 1, 'not a tiered national league per Transfermarkt (Youth league)': 11, 'not a tiered national league per Transfermarkt (Reserve league)': 2, 'tier 2 already has a division from another source and Transfermarkt lists one le': 5, 'tier 3 already has a division from another source and Transfermarkt lists one le': 1, 'only 4 of 23 clubs are new to the world': 1, 'not a tiered national league per Transfermarkt (Regional Championship)': 9, 'not a tiered national league per Transfermarkt (Play-Offs)': 2, 'tier 1 already has a division from another source and Transfermarkt lists one le': 2, 'only 4 of 9 clubs are new to the world': 1}
- equivalent to an existing division (no second table): 132; clubs matched by association + name (review list in the cycle file): 421; persons skipped as same name + birth date as an existing real player: 44

## Notes, obstacles and open points (written by hand after the generated sections)

- **Source refusals: 0** all night (no 403/429/CAPTCHA). All 98 failed requests are HTTP 404 (mostly cups and a few searches/squads
  that Transfermarkt does not serve) plus 1 network error; they are not retried. The 500s from the parser on heights ('1 87m') and
  dotted member counts were fixed locally (`services/transfermarkt-api-patch/patch_parse_numbers.py`, in the Dockerfile; image
  `:bee4c49-patched-build`); one graceful stop, one container restart, `retry-failed`, every retried request succeeded.
- **Importer ended by itself** ("queue exhausted, nothing new discovered") at 07:07. The final snapshot (09:26, 16,285 files) holds every
  downloaded answer and is integrated (closing audit).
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
- **Wikidata resume loop** checked for 'done' while the job writes 'completed', so it idled to round 16 and exited 1. FIXED 2026-12-04:
  `experiments/wd_resume_loop.sh` (tracked) stops on `completed` / `completed_with_errors` with exit 0 (2 = rounds exhausted); not re-run (discovery was already complete).
- **Sofascore**: not used live (no API key yet). Nothing else from Sofascore was imported.
- Market value is never shown as a transfer fee; abilities derived from it are labelled ESTIMATED.

## Closing audit 2026-12-04 (after the importer finished)

**Final snapshot**: 2026-12-04 09:26, 16,285 files = every answer of the live cache (the ~330 answers after the 06:50 snapshot are in).
Integrated from the live layer: 238 divisions (149 regional groups), 4,826 clubs (1,054 without a division: real squad, no league
known), 170,402 real players. Invariants 0. Integrity: 1 flag = 3 pairs of DIFFERENT Transfermarkt players (ids 914935/1075535,
1031626/537051, 334806/393206) whose source gives neither birth date nor age; placeholder birth days collided; never merged.
No network request was made for this audit; the importer was not restarted.

**189,554 vs 178,864 explained and fixed.** The total was counted at world creation, the per-confederation sum after the 30 simulated
days of the metric: the season rollover (retirements by age, youth intake) ran on the world's FIRST day (1 July = the creation day)
and retired 10,820 real players of the 2026/27 squads at once (measured: 196,033 -> 185,205 still playing, 10,820 former players,
8 of them appointed coaches; 0 without a club). Fixed (D-053): no rollover on the creation day. Now total = sum = **196,033**.

**Discovered but not simulated clubs.** The 3,252 of the morning report compared two different sets (10,409 discovered by the
importer vs 7,157 simulated clubs, which include 776 clubs from OpenFootball / Wikidata / the registry without a Transfermarkt id).
Exact comparison by Transfermarkt id (`experiments/club_audit.py`): discovered 10,918, simulated with that id 6,583, **not simulated
4,335**; first matching reason from the source data only:

| group | clubs | evidence |
|---|---:|---|
| missing division | 2,123 | 2,086 TM profile names no current league (squad listed); 37 competition not a tiered national league (tier unknown 25, regional championship 9, play-offs 2, equivalent tier 1) |
| incomplete data | 1,219 | 815 seen only in the 'International Friendlies' list (league unknown); 404 known only by a Wikidata Transfermarkt id (no profile, no list) |
| inactive | 661 | TM profile: no current league and an empty squad |
| youth | 182 | youth team by name / youth competition |
| historical | 118 | dissolved per Wikidata (P576) |
| other | 22 | competition simulated, club absent (review list: Sri Lanka 6, Rwanda 4, ...) |
| reserve | 10 | reserve / second team by name (most reserve teams ARE simulated: 412 non-first teams) |

**Pyramid depth** (simulated tiers; divisions per tier): England 6 (1,1,1,1,1,2), Germany 6 (1,1,1,5,13,22), Japan 6 (1,1,1,1,9,6),
France 5 (1,1,1,3,7), Spain 4 (1,1,2,5), Italy 4 (1,1,3,9), Argentina 3 (1,1,3), Estonia 3 (1,1,1), Brazil 2 (1,1). Depth histogram
over 211 associations: 0 tiers 73, 1: 61, 2: 41, 3: 16, 4: 12, 5: 5, 6: 3. The limit is the SOURCE: Transfermarkt profiles classify
tiers only down to 'Sixth Tier' (no code cap); Estonia has 3 tiers there; Brazil has Serie A/B plus state championships
('Regional Championship', not tiered), so Serie C/D are absent. Full per-association table: `docs/GLOBAL_COVERAGE.md`.

**Distributions of the 196,033 real players** (`experiments/results/data_audit_final.json`): age median 24.4 (1st-99th percentile
16.9-38.4); 31 younger than 15 and 132 older than 45 (max 73.5) - all with a real birth date in the source (amateur squads list
veterans / youth), kept as data. Birth date: 170,513 real, 25,520 estimated from age or unknown (labelled). Positions after the fix:
GK 22,339, DEF 61,549, MID 64,471, FWD 47,674 (before: 19,747 legacy players without a position: CB/ST... codes unmapped, fixed).
Nationalities: 205 distinct, 0 unknown. Foreign share is plausible (San Marino 74 %, Gibraltar 64 %, Luxembourg 60 %, Qatar 57 % ...
Ghana 1.8 %, Iran 2.0 %). Squads 11-45 (median 29); 68 clubs below 16 players, 17 clubs without a goalkeeper (real partial squads).
Per tier: tier 1 47,336, tier 2 30,322, tier 3 24,226, tier 4 29,212, tier 5 17,249, tier 6 14,773, **no division 32,915** (clubs
whose league is unknown: they exist and play cups/national selection only).

**Load tests** (`experiments/load_test.py`; one process, Windows, pinned snapshot):

| world | create | RSS after create | persons / clubs | week | month | rest of season | save | load | RSS end | slowest player query |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| real | 19.9 s | 753 MB | 222,032 / 7,359 | 0.25 s | 0.06 s | 30.6 s (86,186 matches) | 0.37 s / 29.8 MB | 0.20 s | 830 MB | 0.15 s |
| hybrid medium | 22.7 s | 866 MB | 429,914 / 15,353 | 0.40 s | 0.09 s | 57.4 s (187,933 matches) | 0.57 s / 61.4 MB | 0.34 s | 1022 MB | 0.36 s |

Player search and filters (7 queries: name, accent-insensitive name, nation, position + age, sort by perceived, deep page, combined)
answer in 3-360 ms; save/load round trip keeps all counts. A cold build after a NEW snapshot takes 2-4 min (sha256 of 16k files);
warm builds 20-25 s.

**Multi-year runs**: real world 5 seasons (33 s, 39 s, 47 s, 38 s, 44 s): invariant issues 0, competition consistency issues
0; events {'NationalPoolRepaired': 3, 'PromotionDenied': 32, 'ReserveTeamForcedDown': 2, 'SyntheticNationalPoolPlayers': 2, 'MinimumRestWaived': 2}. Hybrid medium 3 seasons (94 s, 111 s, 132 s): 0 / 0.
Two crashes found and fixed on the way (D-053): national team with a scheduled match but a shrunken pool (Turkmenistan, real,
season 3) and synthetic tables larger than the season window can schedule (hybrid medium 72 clubs, synthetic large 51).

**Performance bottleneck** (`experiments/profile_season.py`, cProfile, real world, one season): 85 % of the time is lineup selection
(`competitions.build_lineup`: 144k calls; per call 7 formations each scored in Python `_select` = 1.0M calls, plus 1.0M
`stable_name_hash` calls for the manager style bias). Match resolution itself is minor. Season time grows from 33 s to 39-47 s after
year 1 because the first season starts in July (86k matches vs 106-110k) and squads grow (no transfers/releases yet: active players
214,673 -> 235,217 in 5 years). Candidates for a later stage (not done now): cache lineups until the squad changes (`w.version`),
precompute the style bias per (manager, formation), vectorise `_select`.

**Privacy and attribution**: Git history contains no SQLite, no raw/live cache, no snapshot, no .env/keys; tracked result files
contain aggregates only (cycle files with names are git-ignored); `data_snapshots/wikidata_cache.zip` is Wikidata (CC0) only.
Attribution: Browser footer, README (new section), provenance of every imported record, this report.

## Before / after (real world)

| metric | before | after |
|---|---:|---:|
| associations_with_real_league | 110 | 138 |
| associations_with_real_players_in_their_clubs | 55 | 128 |
| associations_with_real_players_by_nationality | 162 | 205 |
| competitions_total | 191 | 431 |
| league_divisions | 161 | 400 |
| parallel_divisions_regional_groups | 4 | 155 |
| max_pyramid_depth | 5 | 6 |
| clubs_alive | 2,520 | 7,359 |
| teams_non_first | 0 | 427 |
| players_total | 57,601 | 214,673 |
| real_players_unique | 25,631 | 196,033 |
| duplicate_real_players_same_name_and_birth | 0 | 4 |
| catalog_integrity_issues | 0 | 1 |
| world_creation_s | 8.0 | 183.95 |
| save_size_bytes | 4,304,009 | 15,692,641 |
| seconds_per_1000_matches | 3.624 | 1.406 |
| rss_mb_after_sim | 207 | 773 |
| tm_live_cache_bytes | 479,401 | 60,480,250 |
| squads (real / partly / synthetic) | 919 / 4 / 1597 | 6414 / 25 / 920 |

## Per confederation

| confed | assocs | with league (b→a) | with real players in clubs (b→a) | divisions (b→a) | clubs (b→a) | real players (b→a) | synthetic (b→a) |
|---|---:|---:|---:|---:|---:|---:|---:|
| AFC | 46 | 22→36 | 2→34 | 35→80 | 527→1,204 | 3,126→30,531 | 9,194→4,786 |
| CAF | 54 | 18→21 | 0→15 | 19→23 | 372→530 | 0→9,365 | 7,827→5,120 |
| CONCACAF | 35 | 6→14 | 0→13 | 8→19 | 132→319 | 0→7,623 | 2,788→1,324 |
| CONMEBOL | 10 | 8→10 | 0→10 | 12→25 | 226→763 | 0→18,151 | 4,806→2,640 |
| OFC | 11 | 2→3 | 0→2 | 2→4 | 22→47 | 0→873 | 467→340 |
| UEFA | 55 | 54→54 | 53→54 | 85→249 | 1,241→4,496 | 20,835→129,490 | 10,472→4,430 |

## Per association (changed ones first)

| assoc | status after | divisions (b→a) | depth (b→a) | clubs (b→a) | real players (b→a) | completeness after |
|---|---|---:|---:|---:|---:|---:|
| ALB | several tiers | 1→2 | 1→2 | 10→22 | 262→674 | 1.0 |
| ALG | top division only | 1→1 | 1→1 | 16→19 | 0→548 | 0.932 |
| AND | several tiers | 1→2 | 1→2 | 10→20 | 218→533 | 0.917 |
| ARG | several tiers | 1→5 | 1→3 | 30→151 | 0→3,609 | 0.874 |
| ARM | several tiers | 1→2 | 1→2 | 15→28 | 251→830 | 0.954 |
| AUS | several tiers | 1→3 | 1→2 | 11→41 | 0→1,338 | 0.985 |
| AUT | several tiers | 2→11 | 2→4 | 27→187 | 332→5,486 | 0.986 |
| AZE | top division only | 1→1 | 1→1 | 12→12 | 293→306 | 1.0 |
| BAN | top division only | 1→1 | 1→1 | 15→20 | 0→417 | 0.723 |
| BEL | several tiers | 2→7 | 2→5 | 27→119 | 436→3,234 | 0.942 |
| BHR | top division only | 1→1 | 1→1 | 12→12 | 0→25 | 0.102 |
| BHU | top division only | 0→1 | 0→1 | 0→10 | 0→296 | 1.0 |
| BIH | several tiers | 3→3 | 2→2 | 52→64 | 271→1,184 | 0.72 |
| BLR | several tiers | 2→2 | 2→2 | 29→39 | 0→820 | 0.891 |
| BLZ | top division only | 0→1 | 0→1 | 0→7 | 0→179 | 1.0 |
| BOL | top division only | 1→1 | 1→1 | 21→28 | 0→540 | 0.73 |
| BRA | several tiers | 2→2 | 2→2 | 39→248 | 0→6,211 | 0.899 |
| BRU | top division only | 0→1 | 0→1 | 0→13 | 0→389 | 0.951 |
| BUL | several tiers | 1→2 | 1→2 | 16→34 | 379→972 | 1.0 |
| CAM | top division only | 1→1 | 1→1 | 22→23 | 0→343 | 0.609 |
| CAN | top division only | 0→1 | 0→1 | 3→10 | 0→255 | 1.0 |
| CHI | several tiers | 0→3 | 0→3 | 0→46 | 0→1,261 | 1.0 |
| CHN | several tiers | 2→7 | 2→3 | 34→99 | 0→2,469 | 0.873 |
| CIV | top division only | 1→1 | 1→1 | 23→23 | 0→89 | 0.19 |
| COL | several tiers | 1→2 | 1→2 | 20→42 | 0→1,068 | 0.899 |
| COM | top division only | 0→1 | 0→1 | 0→30 | 0→922 | 1.0 |
| CRC | top division only | 1→1 | 1→1 | 12→16 | 0→429 | 0.843 |
| CRO | several tiers | 1→2 | 1→2 | 10→25 | 281→799 | 1.0 |
| CYP | several tiers | 4→4 | 4→4 | 49→58 | 371→977 | 0.671 |
| CZE | several tiers | 2→4 | 2→3 | 27→105 | 432→2,995 | 0.974 |
| DEN | several tiers | 2→4 | 2→4 | 23→52 | 308→1,516 | 0.95 |
| DOM | top division only | 0→1 | 0→1 | 0→8 | 0→258 | 1.0 |
| ECU | several tiers | 2→2 | 2→2 | 27→41 | 0→773 | 0.748 |
| EGY | top division only | 1→1 | 1→1 | 18→29 | 0→815 | 0.836 |
| ENG | several tiers | 4→7 | 4→6 | 86→209 | 1,086→5,916 | 0.937 |
| ESP | several tiers | 2→9 | 2→4 | 42→189 | 1,012→5,283 | 0.992 |
| EST | several tiers | 1→3 | 1→3 | 10→30 | 251→731 | 1.0 |
| ETH | top division only | 0→1 | 0→1 | 0→20 | 0→672 | 1.0 |
| FIJ | top division only | 1→1 | 1→1 | 12→19 | 0→355 | 0.664 |
| FIN | several tiers | 2→6 | 2→5 | 26→91 | 301→2,241 | 0.921 |
| FRA | several tiers | 2→13 | 2→5 | 36→252 | 897→6,986 | 0.967 |
| FRO | several tiers | 1→2 | 1→2 | 10→20 | 274→603 | 1.0 |
| GEO | several tiers | 2→2 | 2→2 | 33→38 | 245→556 | 0.635 |
| GER | several tiers | 2→43 | 2→6 | 36→837 | 1,000→26,687 | 0.999 |
| GHA | top division only | 1→1 | 1→1 | 18→24 | 0→682 | 0.85 |
| GIB | top division only | 1→1 | 1→1 | 12→12 | 276→316 | 1.0 |
| GRE | several tiers | 2→2 | 2→2 | 27→55 | 390→1,658 | 0.954 |
| GUA | top division only | 0→1 | 0→1 | 0→13 | 0→440 | 0.957 |
| HON | top division only | 1→1 | 1→1 | 18→23 | 0→473 | 0.703 |
| HUN | several tiers | 1→2 | 1→2 | 12→29 | 335→886 | 1.0 |
| IDN | several tiers | 0→3 | 0→3 | 0→60 | 0→1,941 | 1.0 |
| IND | several tiers | 1→4 | 1→4 | 12→57 | 0→1,593 | 0.926 |
| IRL | several tiers | 2→3 | 2→3 | 24→41 | 297→1,010 | 0.894 |
| IRN | several tiers | 0→3 | 0→3 | 0→62 | 0→2,223 | 1.0 |
| IRQ | top division only | 0→1 | 0→1 | 0→21 | 0→703 | 1.0 |
| ISL | several tiers | 1→3 | 1→3 | 12→36 | 263→880 | 1.0 |
| ISR | several tiers | 2→2 | 2→2 | 29→37 | 357→972 | 0.89 |
| ITA | several tiers | 2→14 | 2→4 | 40→270 | 1,034→8,817 | 0.998 |
| JAM | top division only | 0→1 | 0→1 | 0→15 | 0→615 | 1.0 |
| JOR | top division only | 1→1 | 1→1 | 23→24 | 0→336 | 0.545 |
| JPN | several tiers | 6→19 | 5→6 | 94→210 | 1,859→6,385 | 0.991 |
| KAZ | several tiers | 1→2 | 1→2 | 16→30 | 351→751 | 1.0 |
| KGZ | top division only | 0→1 | 0→1 | 0→16 | 0→405 | 1.0 |
| KOR | several tiers | 4→4 | 4→4 | 56→60 | 1,267→1,608 | 0.852 |
| KOS | top division only | 1→1 | 1→1 | 10→11 | 261→303 | 1.0 |
| KSA | several tiers | 3→3 | 3→3 | 47→59 | 0→1,209 | 0.751 |
| KUW | top division only | 1→1 | 1→1 | 15→15 | 0→40 | 0.133 |
| LAO | top division only | 0→1 | 0→1 | 0→12 | 0→348 | 0.928 |
| LBN | top division only | 1→1 | 1→1 | 14→19 | 0→405 | 0.771 |
| LBY | top division only | 0→1 | 0→1 | 0→36 | 0→1,152 | 1.0 |
| LTU | several tiers | 2→2 | 2→2 | 23→37 | 236→671 | 0.788 |
| LUX | several tiers | 1→2 | 1→2 | 16→32 | 393→944 | 1.0 |
| LVA | several tiers | 1→2 | 1→2 | 10→24 | 264→674 | 1.0 |
| MAR | top division only | 1→1 | 1→1 | 16→31 | 0→589 | 0.678 |
| MAS | several tiers | 1→2 | 1→2 | 14→37 | 0→924 | 0.852 |
| MDA | several tiers | 1→2 | 1→2 | 11→27 | 197→739 | 0.971 |
| MDV | top division only | 1→1 | 1→1 | 10→16 | 0→294 | 0.677 |
| MEX | several tiers | 2→2 | 2→2 | 33→45 | 0→1,149 | 0.827 |
| MKD | top division only | 1→1 | 1→1 | 12→13 | 268→325 | 1.0 |
| MLT | several tiers | 1→3 | 1→3 | 14→42 | 321→1,399 | 1.0 |
| MNE | several tiers | 1→2 | 1→2 | 10→21 | 226→612 | 1.0 |
| MNG | top division only | 1→1 | 1→1 | 16→16 | 0→40 | 0.125 |
| MYA | top division only | 1→1 | 1→1 | 15→20 | 0→389 | 0.709 |
| NCA | top division only | 0→1 | 0→1 | 0→10 | 0→388 | 1.0 |
| NED | several tiers | 2→2 | 2→2 | 34→42 | 464→777 | 0.708 |
| NGA | top division only | 1→1 | 1→1 | 54→57 | 0→823 | 0.533 |
| NIR | several tiers | 1→3 | 1→3 | 12→38 | 281→1,173 | 1.0 |
| NOR | several tiers | 2→10 | 2→4 | 31→145 | 400→4,171 | 0.991 |
| NZL | top division only | 0→2 | 0→1 | 2→20 | 0→518 | 1.0 |
| OMA | top division only | 0→1 | 0→1 | 0→15 | 0→539 | 0.984 |
| PAN | several tiers | 2→2 | 2→2 | 27→35 | 0→431 | 0.484 |
| PAR | several tiers | 1→2 | 1→2 | 12→33 | 0→871 | 0.897 |
| PER | several tiers | 2→3 | 2→3 | 40→96 | 0→1,867 | 0.795 |
| PHI | several tiers | 2→2 | 2→2 | 26→35 | 0→394 | 0.461 |
| POL | several tiers | 2→7 | 2→4 | 34→135 | 489→3,866 | 0.96 |
| POR | several tiers | 2→7 | 2→4 | 32→136 | 458→4,028 | 0.99 |
| PUR | top division only | 0→1 | 0→1 | 0→10 | 0→407 | 1.0 |
| QAT | top division only | 1→1 | 1→1 | 18→22 | 0→782 | 0.951 |
| ROU | several tiers | 1→2 | 1→2 | 16→38 | 423→1,233 | 1.0 |
| RSA | top division only | 1→1 | 1→1 | 16→21 | 0→665 | 0.893 |
| RUS | several tiers | 1→4 | 1→4 | 16→113 | 430→3,099 | 0.996 |
| RWA | top division only | 1→1 | 1→1 | 18→19 | 0→98 | 0.246 |
| SCO | several tiers | 1→5 | 1→5 | 12→61 | 305→1,876 | 1.0 |
| SEN | several tiers | 1→2 | 1→2 | 16→35 | 0→642 | 0.654 |
| SGP | top division only | 0→1 | 0→1 | 0→16 | 0→381 | 0.918 |
| SLV | top division only | 0→1 | 0→1 | 0→13 | 0→471 | 1.0 |
| SMR | top division only | 1→1 | 1→1 | 16→16 | 331→385 | 1.0 |
| SOM | top division only | 1→1 | 1→1 | 18→18 | 0→19 | 0.053 |
| SRB | several tiers | 1→2 | 1→2 | 16→52 | 423→1,562 | 0.975 |
| SUI | several tiers | 3→10 | 3→5 | 27→151 | 326→4,769 | 0.988 |
| SVK | several tiers | 1→2 | 1→2 | 12→42 | 315→1,258 | 1.0 |
| SVN | several tiers | 1→2 | 1→2 | 10→42 | 249→1,221 | 1.0 |
| SWE | several tiers | 3→4 | 3→3 | 53→78 | 393→1,562 | 0.848 |
| THA | several tiers | 0→2 | 0→2 | 0→37 | 0→1,224 | 1.0 |
| TJK | top division only | 0→1 | 0→1 | 0→12 | 0→265 | 1.0 |
| TLS | top division only | 0→1 | 0→1 | 0→10 | 0→244 | 1.0 |
| TPE | several tiers | 1→2 | 1→2 | 10→19 | 0→377 | 0.809 |
| TUN | several tiers | 2→2 | 2→2 | 39→42 | 0→1,133 | 0.876 |
| TUR | several tiers | 1→7 | 1→4 | 18→129 | 476→4,617 | 1.0 |
| UAE | several tiers | 2→2 | 2→2 | 29→38 | 0→918 | 0.836 |
| UGA | top division only | 1→1 | 1→1 | 16→22 | 0→516 | 0.811 |
| UKR | several tiers | 1→3 | 1→3 | 16→74 | 412→2,090 | 0.996 |
| URU | several tiers | 2→3 | 2→2 | 37→47 | 0→1,023 | 0.81 |
| USA | several tiers | 1→4 | 1→3 | 27→102 | 0→2,128 | 0.962 |
| UZB | several tiers | 0→2 | 0→2 | 0→30 | 0→830 | 1.0 |
| VEN | several tiers | 0→2 | 0→2 | 0→31 | 0→928 | 0.979 |
| VIE | top division only | 0→1 | 0→1 | 0→14 | 0→457 | 1.0 |
| WAL | several tiers | 1→3 | 1→2 | 15→49 | 291→1,517 | 1.0 |
| AFG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| AIA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ANG | top division only | 1→1 | 1→1 | 18→18 | 0→0 | 0.0 |
| ARU | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ASA | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
| ATG | no league in local data (gap) | 0→0 | 0→0 | 0→0 | 0→0 | None |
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
