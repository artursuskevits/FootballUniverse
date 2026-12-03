# World football audit — 211 associations

**Status: scaffold plus a handful of special cases. NOT a completed audit.** No claim below is source-verified.
Rule: *missing information is not evidence that a competition does not exist*; gaps are never filled with invented rules without an explicit label.

## What exists
- Machine-readable, versioned regulations: `src/footballuniverse/data/regulations_v1.json` (policy text inside). A world freezes a snapshot in `w.meta["regulations"]`.
- Engine fields that already read it: `has_national_league` (realistic modes create no fictional league and no synthetic clubs for such an association), `closed_league_tiers` (no automatic promotion/relegation), `intl_qualification_via` (`cup`: the national cup winner takes the continental place when there is no league path).
- Architecture already separates: club registration association (`clubs.assoc_id`), competition organiser (`comps.assoc_id`), pyramid membership (`clubs.comp_id`), confederation (`assocs.confed_id`). A club registered with association A can play in association B's league without being duplicated (regression-tested with Liechtenstein-style clubs in a host pyramid).
- Synthetic mode deliberately gives every association a league (documented fiction). Hybrid and Real modes do not invent leagues for associations flagged as having none.

## Fields to audit per association (all currently UNAUDITED unless listed in the JSON)
national league · national cup · number of divisions · number of clubs · formats · season dates · promotion/relegation · professional status · international qualification · reserve-team rules · foreign-player limits · registration rules · transfer windows · participation in other countries' competitions · special exceptions · **source and date of each fact**.

## Special cases recorded (all `unverified (general knowledge)`; need primary sources)
Liechtenstein (no league, Swiss pyramid, national cup gives the European place) · Andorra / FC Andorra in Spain · Welsh clubs in England · Derry City in the League of Ireland · New Zealand clubs in the Australian league · Canadian clubs in MLS · closed leagues (USA, Australia, India) · Apertura/Clausura (Mexico; **not supported by the engine yet**) · Russia's international exclusion (**not modelled**).

## Special cases still to research
Monaco (not in the 211 list; plays in the French pyramid) · associations in a confederation but not FIFA members (e.g. French Guiana, Guadeloupe, Martinique, Saint-Martin, Sint Maarten appear in the Transfermarkt data and are not in the 211) · leagues split into groups or with playoffs · regional pyramids · competitions with reserve teams · suspended leagues · changing formats between seasons · other exceptions found during the audit.

## Plan
1. For each association collect facts from the national association site, the confederation regulations and FIFA; record `status`, `sources[]`, `verified_on`.
2. Extend the JSON schema (versioned) rather than adding code branches; add a regression test per special rule.
3. Engine work still required: groups/playoff phases in leagues, Apertura/Clausura, cross-pyramid international-qualification rules, reserve-team entries, sporting restrictions.
4. Free sources only; no live scraping against site terms.

## Update 2026-12-02 (after review of 389bb13)
- Liechtenstein corrected: no league, but **seven registered clubs** (FC Vaduz, FC Balzers, FC Triesen, FC Schaan, FC Ruggell, FC Triesenberg, USV Eschen/Mauren). Source: https://www.uefa.com/nationalassociations/LIE/ (retrieved 2026-12-02; page footer dated 2023-07-26; names the clubs without the FC prefix; says they play in the Swiss league system and the Liechtenstein Cup; does NOT state the European qualification route; Vaduz was promoted to the Challenge League in 2001, current division unverified).
- Data: `regulations_v2.json` `registered_clubs`; created by `db/registry.py` in hybrid/real; Swiss divisions missing from the dataset -> `incomplete_coverage` (clubs unplaced, play the LIE cup). This is not absence.
- Engine assumptions fixed: cup entry by registration; host-league European places only for clubs registered with the organiser.
