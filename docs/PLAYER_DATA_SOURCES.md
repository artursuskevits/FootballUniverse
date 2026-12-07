# Player statistics sources (checked 2026-12-07)

Imported: the Wyscout set (below) and the facts already in the world. For other sources, read the licence before importing. An open repository is not by itself permission for third-party data in it.

| Source | Data | Coverage | Licence as seen | Use for us |
|---|---|---|---|---|
| Wyscout "Soccer match event dataset" (Pappalardo et al., figshare collection 4415000) | players (players.json 1.66 MB), matches (matches.zip 630 kB), events (size not checked) | season 2017/18 of ENG, ESP, ITA, GER, FRA; Euro 2016; World Cup 2018 | CC BY 4.0 (stated by a repository hosting a processed copy; confirm on figshare) | best first choice: calibrate how statistics map to attributes; old season, so not current form |
| StatsBomb Open Data (github.com/statsbomb/open-data) | events, lineups | selected competitions and seasons | own user agreement (LICENSE.pdf), public non-commercial use, attribution; full text not read | calibration; read the agreement first |
| SkillCorner Open Data (github.com/SkillCorner/opendata) | broadcast tracking | 10 matches, A-League 2024/25 (sample) | MIT per a third-party index; not confirmed | too small for player estimates; physical-range sanity checks only |
| Transfermarkt (local snapshot) | biography, position, height, foot, market value, squads | the imported world | local use, never published in Git | already used: the facts behind `dna` and the ability estimate |
| Wikidata, OpenFootball | identity facts, results | broad | CC0 / public domain | identity and structure, no player performance |
| Sofascore | season statistics, ratings | broad | **no confirmed permission** (D-068); automated collection is off | not used |

Not used: Football Manager or EA FC databases; paid APIs.

## Imported: Wyscout open data (2026-12-07, owner's approval)
Files in `data/wyscout/raw` (not in Git): players, matches, events, playerank, teams, competitions, eventid2name, tags2name.
Authors, DOI, version, URL and checksums of every file: `data/wyscout/SOURCE.json`. Licence: CC BY 4.0 as stated on the
dataset pages. Required attribution (also shown in the Browser footer and player profile):

> Wyscout soccer match event dataset: L. Pappalardo, P. Cintia, A. Rossi, E. Massucco et al., figshare collection 4415000,
> CC BY 4.0. Pappalardo et al., "A public data set of spatio-temporal match events in soccer competitions", Scientific Data
> 6:236, 2019. PlayeRank: Pappalardo et al., ACM TIST 10(5), 2019. Modified here: aggregated per player.

Coverage: season 2017/18 of ENG, ESP, ITA, GER, FRA, Euro 2016, World Cup 2018. Historical, men only.

Rebuild on a new machine:
```powershell
$env:PYTHONPATH="src"; .venv\Scripts\python.exe -m footballuniverse.db.wyscout aggregate
```
```powershell
$env:PYTHONPATH="src"; .venv\Scripts\python.exe -m footballuniverse.dna_stats calibrate
```

## Candidates, not downloaded (need the owner's approval)
- StatsBomb Open Data (repository now served as github.com/hudl/open-data). README: public use for research and analytics
  interest, name StatsBomb as the source and use its logo. LICENSE.pdf text NOT read. Men's data from 2020 on includes Euro
  2020 and 2024, Copa America 2024, AFCON 2023, World Cup 2022, Bundesliga 2023/24, Ligue 1 2021-23, La Liga 2020/21, MLS 2023,
  Indian Super League 2021/22 (some of these are partial). This is the best way to get RECENT observations. Size not checked.
- SkillCorner sample: too small for player estimates.
No open source found so far with player event data for Japan or Korea.
