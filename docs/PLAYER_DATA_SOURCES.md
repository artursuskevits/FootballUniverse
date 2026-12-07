# Player statistics sources (checked 2026-12-07)

Nothing from this list is imported yet. Licence statements below come from search results and listing pages; read the
licence file of a source before importing it. An open repository is not by itself permission for third-party data in it.

| Source | Data | Coverage | Licence as seen | Use for us |
|---|---|---|---|---|
| Wyscout "Soccer match event dataset" (Pappalardo et al., figshare collection 4415000) | players (players.json 1.66 MB), matches (matches.zip 630 kB), events (size not checked) | season 2017/18 of ENG, ESP, ITA, GER, FRA; Euro 2016; World Cup 2018 | CC BY 4.0 (stated by a repository hosting a processed copy; confirm on figshare) | best first choice: calibrate how statistics map to attributes; old season, so not current form |
| StatsBomb Open Data (github.com/statsbomb/open-data) | events, lineups | selected competitions and seasons | own user agreement (LICENSE.pdf), public non-commercial use, attribution; full text not read | calibration; read the agreement first |
| SkillCorner Open Data (github.com/SkillCorner/opendata) | broadcast tracking | 10 matches, A-League 2024/25 (sample) | MIT per a third-party index; not confirmed | too small for player estimates; physical-range sanity checks only |
| Transfermarkt (local snapshot) | biography, position, height, foot, market value, squads | the imported world | local use, never published in Git | already used: the facts behind `dna` and the ability estimate |
| Wikidata, OpenFootball | identity facts, results | broad | CC0 / public domain | identity and structure, no player performance |
| Sofascore | season statistics, ratings | broad | **no confirmed permission** (D-068); automated collection is off | not used |

Not used: Football Manager or EA FC databases; paid APIs.

## Next step
With the owner's approval, download the Wyscout players and matches/events files into `data/` (not committed), match its
players to ours by external id where possible, otherwise by name AND birth date (never by name alone), and measure precision
on a hand-checked sample before any estimate uses it.
