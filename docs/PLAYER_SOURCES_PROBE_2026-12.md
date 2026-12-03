# Real players from free sources — probe (2026-12)

Question: can real squads come from free, redistributable or at least locally usable sources (instead of the private
Transfermarkt snapshot), and how reliable are they? Identity of a player is **never the name**: it is the Transfermarkt id
(Wikidata P2446) or the Wikidata item. Identity of a club is the Transfermarkt club id (Wikidata P7223) or the Wikidata item.

## 1. Measured so far

### Wikidata P54 ("member of sports team") without end date, against the legacy Transfermarkt snapshot (2026-05)

| Association | Players with exactly one open club in Wikidata: share at the TM club (precision) | TM players found at their TM club in Wikidata (recall) |
|---|---|---|
| NED | 23 % | 12 % |
| SWE | 53 % | 39 % |
| POR | 8 % | 5 % |

Reading: open-ended P54 statements are mostly **stale** (transfers are added, ends of old spells are not), so P54 alone is not a
squad source. Identity data, however, is good: Wikidata items found by TM id — NED 496/498, SWE 403/426, POR 235/486 — with
birth date and citizenship almost always present. Wikidata is therefore used for **facts about a known person**, not for membership.

### Wikipedia squad templates (revision in force at the world start 2026-07-01) + Wikidata facts

| Pilot | Clubs (top 3 tiers in Wikidata) | With article | With a squad template | Players | With birth date |
|---|---|---|---|---|---|
| JPN | 108 | 86 | 83 | 2,861 | 1,147 |
| KOR | 43 | 42 | 38 | 1,457 | 461 |

Birth-date coverage is limited by **red links** (players without an article have no Wikidata item through the article, so no
birth date / citizenship): these players get an ESTIMATED birth date and are labelled so (`origin` 2). Loaned-out players are
**kept** with the flag `loan_out` (a status, not a reason to drop them). Every squad records the exact revision id (`data_sources/wikipedia_revisions.json`, 128 revisions).

First comparison Wikipedia vs legacy TM for NED by name (different dates: Wikipedia 2026-07-01, TM 2026-05): precision 0.46,
recall 0.53. **This number mixes two effects** (source disagreement and real squad changes between the two dates) and identified
players by name — it is superseded by the method below.

## 2. Method for the honest comparison (implemented, run pending)

`src/footballuniverse/db/squadcompare.py` (pure functions, fixture tests in `tests/test_squadcompare.py`) and
`experiments/squad_source_probe.py`:

* **Control sample** = the ORIGINAL raw Transfermarkt club files (`raw/transfermarkt/clubs__<id>__players*.json`, newest file per
  club, each with its own `updatedAt`), not the merged world: 390 clubs, 10,786 players, dates 2026-05-07..11.
* **Same date**: for every TM club the Wikipedia revision in force at *that club's* snapshot date is compared (`compare_sources`).
* **Change between dates** is measured separately (`squad_changes`, same source at the snapshot date and at 2026-07-01).
* Categories instead of one precision number: same club, same club on the loan list, **other club in the sample** (global
  cross-club matching: transfer / loan / disagreement), identified but outside the sample, **unidentified** (no external id —
  counted separately, never collapsed into one key), TM-only.
* Coverage is reported apart from precision/recall: share of clubs compared, clubs without a Wikidata page link, clubs without a squad template, share of unidentified players.

**Status:** not run yet. It needs uncached Wikipedia revisions and Wikidata lookups, and Wikidata answered HTTP 429 to the
earlier parallel jobs; by the owner's instruction no new network process starts before that limit is lifted. Run when allowed:
`.venv\Scripts\python.exe experiments\squad_source_probe.py NED SWE` → `experiments/results/squad_source_probe.json`.

## 3. Deduplication across sources

* A Wikipedia player whose Wikidata item has a TM id already present in the catalog is skipped (counted:
  `duplicates_skipped_already_real_from_transfermarkt`) — both import paths share one assignment of every Wikidata person to ONE club (the list where he is not marked loaned out, then the newest revision): 83 players listed by two clubs (loans, Gimcheon Sangmu military service) and 10 already-real TM players were removed; the catalog integrity check (name+birth+nation) is clean.
* The same Wikidata item listed by two clubs (typically a loanee on both lists) enters once (`duplicates_skipped_same_wikidata_item`).
* Players without any external id are never merged by name.

## 4. What it gives the world now (coverage report, real mode, world start 2026-07-01)

| Layer | Real players | From Wikipedia squads | Clubs with real players |
|---|---|---|---|
| open, redistributable (OpenFootball + Wikidata, CC0) | 0 | 0 | 0 |
| open, local cache (+ Wikipedia squads; text CC BY-SA, kept local) | 3,443 | 3,443 | 98 |
| extended local (+ private Transfermarkt cache) | 25,703 | 3,437 | 923 |

Licences: Wikidata facts CC0; Wikipedia text CC BY-SA 4.0 — the squad cache stays local, only revision ids are committed.
Not used: Transfermarkt/Sofascore live (terms), FBref, football-data.co.uk (see `docs/SOURCES_AUDIT_2026-12.md`).

## 5. Next (after the rate limit is lifted)

1. Run the same-date probe for NED and SWE; decide per country whether Wikipedia squads are good enough where TM is missing.
2. Finish the pilot build (SAU, EGY, MAR, ZAF, NGA, AUS, NZL, BRA, ARG, MEX, URY, BLR, CAN were not reached).
3. Use the shared limiter (`fds/store.py::acquire_slot`, Retry-After honoured) for these fetchers too.
