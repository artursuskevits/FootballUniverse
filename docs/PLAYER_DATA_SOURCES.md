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

## Imported: StatsBomb Open Data (2026-12-07, owner's approval after reading the agreement)
463 men's matches from June 2021 on (Euro 2020 and 2024, World Cup 2022, AFCON 2023, Copa America 2024, Bundesliga 2023/24,
Ligue 1, MLS and others, several of them partial), 2,982 players, 129 MB compressed in `data/statsbomb` (not in Git).
Agreement (last updated 8 September 2023, copy in `data/statsbomb/licence`), what binds us:
- research and analysis only; NO distribution or reproduction of the data to third parties; NO commercial exploitation of the
  data or of analysis derived from it;
- publishing analysis requires the StatsBomb logo;
- StatsBomb asks users to register name and e-mail at statsbomb.com/resource-centre: **the owner has to do this himself or herself**.
Consequences here: aggregate and calibration are NOT committed; `FU_STATSBOMB=off` builds a world without it. Before the game
or any world built with it is shared or sold, switch it off (or get StatsBomb's written permission).

```powershell
$env:PYTHONPATH="src"; $env:FU_LIVE_ALLOWED="statsbomb"; .venv\Scripts\python.exe -m footballuniverse.db.statsbomb download
```
```powershell
$env:PYTHONPATH="src"; .venv\Scripts\python.exe -m footballuniverse.db.statsbomb aggregate
```

## Checked and not used (2026-12-07)
- football-data.co.uk: match-level only (includes Japan, Brazil, Argentina); its terms exclude AI and data-training use.
- openfootball/champions-league (CC0): European club results, no player statistics.
- SkillCorner sample (A-League 2024/25, 10 matches) and Metrica sample (anonymised): too small.
- No permitted source of recent individual statistics for the Japanese, Korean or African domestic leagues was found among those checked.
