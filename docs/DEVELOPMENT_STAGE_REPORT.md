# Отчёт этапа Player Development & Youth Engine (2026-12-08): полный вывод проверок

# Player Development & Youth Engine (implemented 2026-12-08)

## Modules
- `development.py` — monthly growth and ageing of ability and 37 attributes; coaches pick training focus and intensity,
  position learning; slow decline of players without a club.
- `academy.py` — national and club youth values, intakes on each association's calendar, first/reserve/youth moves,
  squad sizes per team, release, free agents, retirement.
- `archive.py` — compressed, immutable columnar chunks (match lines, events, yearly attribute records), saved with the world.
- `matchrules.py` — substitution and bench limits per competition (default 5 + 1 in extra time, bench 9: SYNTHETIC).
- `api/careers.py` — public attribute history, development card, club academy page.

## Rules that matter
- Growth depends on age (with a personal timing shift), professionalism, ambition, facilities, coaching, minutes, level of
  matches, momentum, injuries, intensity and focus. Potential can bloom, be wasted or erode.
- Physical qualities decline from about 28, technical about 31.5, mental about 34, with personal differences.
- No fixed retirement age.
- Free agent = active player without a club. Stays in the world, declines gradually, may stay several seasons, can be signed;
  retirement hazard depends on age, time out, ambition, ability and injuries.
- No national ceiling on potential; every association has a non-zero chance of a world-class player.
- True ability, potential and personality never leave the engine through the API.

## Temporary stand-ins
- `academy.sign_free_agents` (same-country signing for shortages and an occasional upgrade) is replaced by the transfer market.
- The youth squad plays no matches: it only gives a development-exposure estimate.

## Measured
Balance runs: `experiments/career_balance.py`, results in `experiments/results/`.
Players with intake potential >= 140 (small world, intakes 2027-2030, followed to 2039): 24 % came within 5 of it,
54 % within 10, 10 % missed by more than 20, almost none by more than 40.

## Known limits
- Complete failures of top prospects are very rare (see above).
- No youth leagues or youth statistics; reserve teams play only where the pyramid has them.
- Country population, football culture, academy and facility values are synthetic.
- No contracts or transfer market. Attribute history has one record per year.
- Former players reach staff roles only through the existing manager-vacancy logic.

## Verification 2026-12-08
- Full suite 471 passed; stress on the full pinned snapshot 4 passed (three seasons in 659 s).
- 100 years, 422 clubs (`career_balance_100y_2026-12-08.json`, 39 min): no invariant violations at the 10-year checks, players
  in clubs 9.4-9.7 thousand, free agents at most 878, mean ability 92.7-94.2, smallest squad 20.
- Full real world: seasons 195 and 230 s, peak memory 1.98 GB (0.94 GB at the Match Engine stage), archive about 40-45 MB a
  season, save 257 MB after two seasons (save 1.6 s, load 0.7 s).
- Archive and person rows grow without bound over decades (141 MB and 81 thousand rows after 100 years of the small world).

## Полный набор тестов
```
pytest -m not stress -n 4 --dist loadfile
bringing up nodes...
bringing up nodes...

........................................................................ [ 15%]
........................................................................ [ 30%]
........................................................................ [ 45%]
........................................................................ [ 61%]
........................................................................ [ 76%]
........................................................................ [ 91%]
.......................................                                  [100%]
471 passed in 2319.67s (0:38:39)
```

## Stress на полном снимке
```
pytest -m stress -s
..
[intl stress] snapshot: C:\Users\DESKTOP 4\source\repos\FootballUniverse\data\tm_live\snapshots\latest.json (created 2026-12-04T09:26:35, 16285 files)
[intl stress] clubs: 7359, real persons: 196033, synthetic persons: 25999
[intl stress] confederations with real regulations: UEFA (intl_uefa_v1.json), CONMEBOL (intl_conmebol_v1.json), CONCACAF (intl_concacaf_v1.json), AFC (intl_afc_v1.json), CAF (intl_caf_v1.json), OFC (intl_ofc_v1.json), FIFA (intl_fifa_v1.json)
[intl stress] build 93 s, three seasons 659 s
[intl stress] IntlMatchMoved by competition prefix: {'ICC': 6, 'UEL': 1, 'UCL': 3}; MatchRescheduled: 42; IntlDrawConstraintRelaxed: 8; IntlPotAdjusted: 10; IntlProhibitedPairByResults: 0; IntlDoubleQualification: 0
[intl stress] date deviation AFC:official: {'matches': 311, 'on_date': 311, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation AFC:synthetic: {'matches': 622, 'on_date': 622, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation CAF:official: {'matches': 65, 'on_date': 65, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation CAF:synthetic: {'matches': 328, 'on_date': 328, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation CONCACAF:official: {'matches': 21, 'on_date': 21, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation CONCACAF:synthetic: {'matches': 543, 'on_date': 543, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation CONMEBOL:synthetic: {'matches': 900, 'on_date': 900, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation FIFA:synthetic: {'matches': 68, 'on_date': 62, 'max_abs': 5, 'mean_abs_days': 0.22}
[intl stress] date deviation OFC:synthetic: {'matches': 7, 'on_date': 7, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation UEFA:official: {'matches': 961, 'on_date': 961, 'max_abs': 0, 'mean_abs_days': 0.0}
[intl stress] date deviation UEFA:synthetic: {'matches': 2034, 'on_date': 2030, 'max_abs': 1, 'mean_abs_days': 0.0}
..
4 passed, 471 deselected in 2259.04s (0:37:39)
```

## Два сезона реального мира: лиги, FIFA, население
```
SPREAD (mean XI ability, std, range, league, clubs)
(159.2, 5.9, 21.5, 'Premier League', 20)
(146.3, 8.3, 27.9, 'Serie A', 20)
(146.1, 9.1, 37.1, 'Bundesliga', 18)
(144.2, 11.1, 39.5, 'LaLiga', 20)
(143.1, 9.6, 37.8, 'Ligue 1', 18)
(126.9, 14.1, 47.3, 'Primeira Liga', 18)
(125.5, 12.1, 42.6, 'Super Lig', 18)
(124.3, 13.0, 40.8, 'Eredivisie', 18)
(121.2, 9.7, 48.9, 'Major League Soccer', 30)
(113.9, 14.2, 57.6, 'Liga MX', 18)
(112.0, 17.3, 61.0, 'Saudi Arabia Saudi Professional League', 18)
(110.9, 7.0, 22.9, 'Polish Ekstraklasa', 18)
(106.5, 2.3, 8.6, 'J1 League', 20)
(99.0, 7.0, 28.1, 'Uruguayan Primera Divisi�n', 22)
(98.4, 17.1, 61.6, 'Brasileiro S�rie A', 20)
season 0 {"league_matches": 81210, "goals_per_match": 2.433, "home_win": 0.441, "draw": 0.266, "away_win": 0.292, "goal_distribution_0_to_6plus": [0.093, 0.215, 0.256, 0.207, 0.125, 0.063, 0.041], "finished_tables": 260, "champion_ppg": 1.996, "ppg_std": 0.328} 176
  ppg Premier League 20 38 1.95 0.27
  ppg Serie A 20 38 2.39 0.48
  ppg Bundesliga 18 34 1.82 0.34
  ppg LaLiga 20 38 2.16 0.36
  ppg Ligue 1 18 34 2.44 0.4
  ppg Primeira Liga 18 34 2.38 0.51
season 1 {"league_matches": 176441, "goals_per_match": 2.432, "home_win": 0.44, "draw": 0.266, "away_win": 0.294, "goal_distribution_0_to_6plus": [0.094, 0.214, 0.256, 0.207, 0.125, 0.063, 0.041], "finished_tables": 633, "champion_ppg": 1.996, "ppg_std": 0.332} 386
  ppg Premier League 20 38 2.13 0.43
  ppg Serie A 20 38 2.18 0.41
  ppg LaLiga 20 38 2.39 0.48
  ppg Bundesliga 18 34 2.47 0.43
  ppg Ligue 1 18 34 2.32 0.37
  ppg Eredivisie 18 34 2.18 0.4
DEV {'FIFA:synthetic': {'matches': 10, 'on_date': 7, 'max_abs': 4, 'mean_abs_days': 1.2}}
EVENT 2026-09-01 ICC-R1 1125899906843496 v 11258999068440 2026-09-17 ['2026-09-13'] clubs not free on the regulation dates
EVENT 2026-09-17 ICC-R2 1125899906843814 v 11258999068440 2026-09-19 [] clubs not free on the regulation dates
EVENT 2027-06-20 UEL-Q1 1125899906843137 v 11258999068430 2027-07-09 ['2027-07-08'] clubs not free on the regulation dates
EVENT 2027-09-12 ICC-R2 1125899906843814 v 11258999068436 2027-09-18 ['2027-09-14'] clubs not free on the regulation dates
EVENT 2028-06-20 UCL-Q1C 1125899906843538 v 1125899906843 2028-07-13 ['2028-07-11', '2028-07-12'] clubs not free on the regulation dates
POP active 214737 free agents 3096 min squad 16 released then retired 391 invariants []
```

## Производительность полного мира
```
build 291
year 1 s 195 played 91027 peakGB 1.95 archiveMB 34.5 free 2184
year 2 s 230 played 196244 peakGB 1.98 archiveMB 80.9 free 3020
save s 1.6 MB 257
load s 0.7

[exited with code 0]
```

## Примеры карьер и динамика молодёжи (внутренние значения)
```
star Sera Zasame pos=1 PA=188 apps=331 goals=17 clubs=2 активен | 17:146 18:156 19:167 20:170 21:173 22:179 23:182 24:183 25:183 26:186 27:186 28:188 29:189 30:189 31:188
late Riek Koseli pos=0 PA=97 apps=13 goals=0 clubs=2 активен | 18:52 19:54 20:58 21:61 22:67 23:62 24:72 25:78 26:80 27:83 28:82 29:82 30:84 31:84 32:84
wasted Mino Benoov pos=2 PA=156 apps=174 goals=32 clubs=2 активен | 19:83 20:85 21:88 22:92 23:97 24:100 25:102 26:106 27:108 28:110 29:110 30:109
rebound Heon Zanati pos=1 PA=87 apps=42 goals=0 clubs=2 активен | 18:84 19:89 20:90 21:88 22:83 23:87 24:88 25:91 26:90 27:90 28:91 29:89 30:89 31:89 32:88
age 17 n 1225 mean 78.3 p10 45.0 p90 112.0
age 19 n 2624 mean 86.9 p10 53.0 p90 120.0
age 21 n 2737 mean 91.6 p10 57.0 p90 126.0
age 23 n 2691 mean 94.2 p10 58.0 p90 130.0
age 25 n 2585 mean 95.9 p10 59.0 p90 132.0
age 27 n 2423 mean 96.5 p10 60.0 p90 133.0
cohort 2739 PA>=140 199 reached PA-10 0.88 never 120 0.02
--- против потенциала на момент набора ---
