# Special Cases Audit (2026-12)

Retrieval date for all sources: 2026-12-03. Seasons stated per fact.

Status legend:
- VERIFIED = confirmed on an official/primary page that I actually read (URL given).
- PARTIAL = from a secondary source (news, Wikipedia lead) or only part of the fact confirmed.
- UNKNOWN = not found / not researched. Do not treat as fact.

Wikipedia is used only as a LEAD and is flagged `[WP-lead]`. Press = `[press]`.
Several official sites returned errors or empty pages (concacaf.com news article, fifa.com/associations, uefa.com/nationalassociations/mon). Those facts are left PARTIAL/UNKNOWN.

## Four roles a simulation must keep separate

1. Registration association (the FA a club is registered with: governs discipline, licensing, player registration).
2. Pyramid / league system (where its league matches are played, promotion/relegation).
3. Competition organiser (who runs a given cup/league; may differ from 1).
4. International qualification right (which association's "slot" a club uses to enter a continental cup).

These four are different entities for most cases below.

---

## 1. Monaco (AS Monaco)

| Fact | Season | Status | Source |
|---|---|---|---|
| UEFA's list of 55 national associations does not contain Monaco (Gibraltar, Kosovo, Liechtenstein, Faroe Islands, Andorra, San Marino, Russia, Belarus all appear). | 2026-12 (live page) | VERIFIED | https://www.uefa.com/nationalassociations/ |
| AS Monaco plays in Ligue 1 (French pyramid) since 1933. | current | PARTIAL [WP-lead] | https://en.wikipedia.org/wiki/List_of_association_football_clubs_playing_in_the_league_of_another_country |
| Monaco enters UEFA competitions through France's slots, e.g. Champions League qualification via Ligue 1 finish (2023-24, 2024-25). | 2023-24, 2024-25 | PARTIAL [press/UEFA match reports via search; not fetched] | search results incl. uefa.com round-ups |
| Monaco has no FIFA/UEFA membership of its own. | current | PARTIAL (UEFA absence verified; FIFA not read) | - |
| Registration association is FFF (inferred). | - | UNKNOWN (not read from FFF/FFF licensing) | - |

Engine must model: registration = FFF, pyramid = France (Ligue 1), qualification right = France's association slots; geography/"home country" = Monaco (stadium, currency, nationality of club may differ from association). A club's `country_of_origin` must not equal `association`.

## 2. Welsh clubs in the English pyramid (Cardiff, Swansea, Newport, Wrexham)

| Fact | Season | Status | Source |
|---|---|---|---|
| Cardiff City, Swansea City, Wrexham play in the EFL Championship; Newport in EFL League Two (list is a lead). | listing as read 2026-12 | PARTIAL [WP-lead] | https://en.wikipedia.org/wiki/List_of_association_football_clubs_playing_in_the_league_of_another_country |
| The FA changed rules so Welsh clubs in English comps can represent England in UEFA comps via English routes; Swansea first did so after winning the 2012-13 League Cup. | 2008 rule, 2012-13 | PARTIAL [WP-lead + press] | https://en.wikipedia.org/wiki/Welsh_football_clubs_in_English_competitions ; https://www.fourfourtwo.com/news/uefa-rejects-welsh-plea-european-places |
| UEFA ruled (2012) that English-league Welsh clubs cannot use the Welsh Cup as a route to Europe. | 2012 | PARTIAL [press] | fourfourtwo link above |
| FA board blocked a proposed revamped Welsh League Cup (Conference League place) that would have admitted the four clubs; the four would have forfeited English routes. | c. 2024-25 | PARTIAL [press] | https://africa.espn.com/football/story/_/id/43545709/fa-blocks-welsh-league-cup-proposal-ends-wrexham-europe-dream |
| Cymru Premier has 4 European places for 2026/27: champion (UCL Q1), runner-up, Welsh Cup winner, play-off winner (Conference League). Play-off format depends on Welsh Cup winner's league position. | 2025/26 season for 2026/27 slots | VERIFIED (qualification structure); 2025-26 cup final named Caernarfon Town v Flint Town United | https://faw.cymru/cymru-leagues/news/2025-26-jd-cymru-premier-european-play-offs-explained/ |
| The FAW page says nothing about the four English-pyramid clubs. | - | VERIFIED (absence) | same |
| Whether the 4 clubs are today registered with FAW (discipline/Welsh Cup eligibility) vs the FA. | - | UNKNOWN | - |

Engine must model: pyramid = England, qualification right = England's (via FA Cup / League Cup / league finish) even though the registration/home association is Wales and the national team is Wales. Welsh Cup route is closed to them. Also: a team's place in an association's cup-winner slot can pass to the next eligible club; a Welsh-registered club cannot take England's slot unless the FA rule allows it (it does per press).

## 3. FC Andorra (Spain) and Andorra's own league

| Fact | Season | Status | Source |
|---|---|---|---|
| Andorra (FA) is a UEFA member association. | 2026-12 | VERIFIED | https://www.uefa.com/nationalassociations/ |
| FC Andorra plays in the Spanish pyramid (Segunda Division as of the 2023-24 season per sources; allowed in Spanish leagues since 1942/1948 depending on source). | 2023-24 | PARTIAL [WP-lead/press] | https://en.wikipedia.com/wiki/FC_Andorra |
| FC Andorra's current (2026-27) division. | 2026-27 | UNKNOWN | - |
| Andorra's own league (Primera Divisio) exists and gives the association European places (a press item says 4 Andorran clubs in the preliminary rounds after coefficient rise; undated). | undated | PARTIAL [press] | https://en.ara.cat/sports/not-only-barca-speaks-catalan-in-europe-the-last-frontier-of-andorran-football_130_5832897.amp.html |
| Whether FC Andorra can use Andorra's or Spain's European slot. | - | UNKNOWN (not read from UEFA/FAF; commonly understood as only via Spanish routes) | - |

Engine must model: a club can be in association X (domicile) while in pyramid Y; association X still runs a full domestic league without that club; club's qualification right follows pyramid Y (to be confirmed per UEFA rules).

## 4. Derry City (League of Ireland)

| Fact | Season | Status | Source |
|---|---|---|---|
| Derry City is based in Northern Ireland, plays in the League of Ireland Premier Division since 1985; only such club. | current | PARTIAL [WP-lead] | https://en.wikipedia.com/wiki/Derry_City_FC |
| Republic of Ireland and Northern Ireland are both UEFA associations. | 2026-12 | VERIFIED | https://www.uefa.com/nationalassociations/ |
| Derry enters UEFA comps via League of Ireland / FAI slots (Conference League qualifiers seen). | 2020s | PARTIAL [press] | search results (fotmob/skysports) |
| Official FAI/UEFA statement on registration. | - | UNKNOWN | - |

Engine must model: geography (NI) != association (FAI) != pyramid (Ireland). Another example: stadium country and currency/economy can differ from association.

## 5. New Zealand clubs in the A-League (OFC vs AFC)

| Fact | Season | Status | Source |
|---|---|---|---|
| Australia is an AFC member (listed under ASEAN zone; AFC has 47 associations). | 2026-12 | VERIFIED | https://www.the-afc.com/en/about_afc/member_associations.html |
| Wellington Phoenix (NZ) and Auckland FC (NZ) play in the A-League Men (Australia). | 2025-26/2026-27 | PARTIAL (club page identifies Phoenix as A-League; Auckland per WP-lead) | https://wellingtonphoenix.com/news/club-statement-on-ofc-pro-league-licensing-decision/ |
| Wellington Phoenix not selected for the OFC Professional League 2026 (picked: Auckland FC, Christchurch United per press); statement dated 2025-08-29. | 2026 | VERIFIED (Phoenix not selected, statement date); the Auckland/Christchurch list = PARTIAL [press] | same |
| Phoenix/Auckland cannot enter AFC Champions League; OFC Champions League is for NZ National League clubs. | current | PARTIAL [WP-lead + press] | https://www.rnz.co.nz/news/sport/560686/live-sport |
| 2026-27 A-League Men: 12 clubs; Western United not licensed; licensing under AFC-mandated Football Australia regs, FIB decision 2026-05-14. Starts 16 Oct 2026, ends ~5/6 Jun 2027. | 2026-27 | VERIFIED (licensing, Western United, dates of FIB); season dates PARTIAL [WP-lead] | https://footballaustralia.com.au/news/a-league-licensing-determination |
| A-League is a closed league, no promotion/relegation (licence-based). | 2026-27 | PARTIAL (licensing is verified; no pro/rel not stated on page) | same |

Engine must model: pyramid = Australia, association = NZ (for club registration, with FIFA-level approvals), qualification right = none to AFC cups for NZ-based clubs (club-level flag), OFC cup access separate. Sporting merit does not translate to continental slot.

## 6. Canadian clubs in MLS / CPL (CONCACAF route)

| Fact | Season | Status | Source |
|---|---|---|---|
| 2026 Canadian Championship: 15 clubs listed, Forge FC (CPL) won on pens v CF Montreal at Stade Saputo, 2026-10-21 (1-1, 4-2 pens). Format: R1 play-off, two-legged QF/SF, single-match final. | 2026 | VERIFIED | https://www.canadasoccer.com/championship/canChamp/ |
| 2027 Champions Cup qualifiers: MLS 5 slots (Nashville SC Supporters' Shield, Vancouver Whitecaps Western Conf. winner, Inter Miami, New England, plus MLS Cup winner pending), CPL 2 (Cavalry, Atletico Ottawa), Canadian Championship 1 (Forge), Liga MX 7 named, Leagues Cup 3 (Toluca, Monterrey, Leon), US Open Cup 1 (St. Louis CITY). | 2027 edition (qualification in 2026) | VERIFIED (live tracker, may change) | https://www.concacaf.com/competitions/champions-cup/news/2027-concacaf-champions-cup-qualified-clubs |
| Vancouver Whitecaps qualified via MLS route (not Canadian pathway), earlier via Canadian Championship (2025 winner, 2026 edition). | 2026, 2027 | VERIFIED (2027 route); PARTIAL (2025 CanChamp) [press] | Concacaf page above; https://www.mlssoccer.com/news/four-peat-vancouver-whitecaps-retain-canadian-championship-title |
| Leagues Cup 2026: 36 clubs (18 MLS, 18 Liga MX), Phase One Aug 4, final Sep 6; top 3 qualify for 2027 Champions Cup; winner gets R16 bye. | 2026 | VERIFIED (MLS site) | https://www.mlssoccer.com/competitions/leagues-cup/news/leagues-cup-2026-competition-dates-format-teams |
| Toronto FC, Vancouver Whitecaps, CF Montreal in MLS (US). | current | PARTIAL [WP-lead] | WP list above |

Engine must model: the same club can hold multiple qualification routes (league, national cup, inter-league cup); a cross-border league (MLS) sends Canadian clubs via its own slots, and Canada's association can have its own slot(s) (CPL + CanChamp). Qualification is by competition, not association. Slot redistribution when one club wins two routes (Toluca/Pachuca example is visible in the tracker).

## 7. Closed leagues (MLS, A-League, ISL)

| Fact | Season | Status | Source |
|---|---|---|---|
| A-League: licence-based, Western United denied licence for 2026-27, licences decided by FIB under national regs. | 2026-27 | VERIFIED | Football Australia page above |
| ISL 2026-27 proceeds with 13 clubs, double round-robin, announced 2026-08-19; start date to be announced by AIFF at that time (press later reports 10 Oct 2026 start). | 2026-27 | VERIFIED (13 clubs, format, date); start date PARTIAL [press] | https://www.the-aiff.com/article/indian-super-league-2026-27-to-proceed-with-13-clubs |
| ISL: no relegation effectively this season; Diamond Harbour (I-League champions) did not take promotion; clubs get commercial rights; Jamshedpur withdraws. | 2026-27 | PARTIAL [press] (AIFF page says nothing on promotion/relegation) | https://www.outlookindia.com/sports/football/aiff-isl-clubs-outline-club-led-commercial-model-for-indian-super-league (search result) |
| MLS: no promotion/relegation; slots allocated by Supporters' Shield, conference winners, MLS Cup winner. | 2027 qual. | PARTIAL (slot types VERIFIED via Concacaf page; absence of pro/rel not read from MLS) | Concacaf page |

Engine must model: league membership is a licence (entry/exit by committee, expansion, hibernation) not sporting merit; franchise relocation; commercial-rights changes; the table-to-continental-slot mapping is separate.

## 8. Apertura/Clausura and split-season formats

| Fact | Season | Status | Source |
|---|---|---|---|
| Liga MX 2026-27: Apertura 2026 and Clausura 2027, 18 clubs; play-in eliminated permanently; top 8 go straight to Liguilla QF. Clausura Liguilla starts 12 May 2027 (finals 27 and 30 May). | 2026-27 | PARTIAL [press/WP] | https://www.elfinanciero.com.mx/deportes/2026/12/01/liga-mx-cuando-comienza-el-clausura-2027-fechas-clave-del-proximo-torneo/ ; https://en.wikipedia.org/wiki/2026%E2%80%9327_Liga_MX_season |
| Argentina 2026: 30 clubs in two zones of 15, one round-robin of 16 matchdays, top 8 per zone into play-offs; Apertura and Clausura; annual-table "League champion"; Trofeo de Campeones; 2 relegations by annual table and averages; format changes in 2027 (30 matchdays + two play-offs). | 2026 | PARTIAL [press] | https://eleconomista.com.ar/deportes/la-afa-vuelve-cambiar-formato-liga-profesional-como-jugara-partir-2027-n99315 (search result) |
| Paraguay, Colombia, Chile, Uruguay, others current formats. | 2026-27 | UNKNOWN (not researched) | - |
| Calendars: Liga MX Apertura-to-Clausura inside calendar year; pushing ties with MLS Leagues Cup. | 2026 | PARTIAL | Leagues Cup page |

Engine must model: season = N competitions (tournaments) each with its own champion; annual aggregate table decides relegation/continental slots; format can change between years (versioned rulesets by year); seed lines.

## 9. Leagues split into groups / with play-offs / regional pyramids

| Fact | Status |
|---|---|
| Argentina 2026 uses two zones plus play-offs (see 8). | PARTIAL |
| Regional pyramids in large countries (Germany Regionalliga, Spain RFEF groups, Italy Serie C/D groups, Brazil state championships, Russia/India/USA regionals, Indonesia, etc.). | UNKNOWN (not researched, only from general knowledge; do not rely) |
| Spanish B teams rule shows group-based lower tiers (Primera/Segunda Federacion). | PARTIAL [press] |

Engine must model: tiers with N parallel groups, geographic assignment, play-offs between groups, variable promotion/relegation counts, per-region calendars.

## 10. Non-FIFA members, territories, confederation membership

| Fact | Season | Status | Source |
|---|---|---|---|
| UEFA has 55 associations, including Gibraltar, Kosovo, Liechtenstein, Faroe Islands, San Marino, Andorra, England/Scotland/Wales/NI as separate associations. | 2026-12 | VERIFIED | https://www.uefa.com/nationalassociations/ |
| Gibraltar FA admitted to UEFA May 2013 (provisional Oct 2012). | 2013 | VERIFIED | https://www.uefa.com/nationalassociations/gib/ |
| FIFA: "211 countries and territories". | 2026-12 | VERIFIED | https://inside.fifa.com/about-fifa/associations |
| Gibraltar/Faroe Islands are FIFA members (inferred from UEFA membership + known FIFA lists). | - | PARTIAL (UEFA verified; FIFA listing not read) | - |
| Concacaf: 41 members (NAFU 3, UNCAF 7, CFU 31); full Concacaf but non-FIFA: Bonaire, French Guiana, Guadeloupe, Martinique, Saint Martin, Sint Maarten. Guyana, Suriname, French Guiana in Concacaf. Greenland's application rejected June 2025. | as of page 2026-12 | PARTIAL [WP-lead] | https://en.wikipedia.org/wiki/Concacaf |
| Non-FIFA territories' clubs: they play in their own territory leagues + Concacaf (e.g., Caribbean Cup) but not FIFA events. | - | UNKNOWN (not read from Concacaf) | - |
| The AFC lists 47 associations. | 2026-12 | VERIFIED | https://www.the-afc.com/en/about_afc/member_associations.html |

Engine must model: "association" has a flag set: {FIFA member, confederation member, confederation(s)}. Eligibility for national-team and club competitions depends on which flags are true. French overseas collectivities can be both part of France (FFF/regional leagues/Coupe de France, press-known but not verified here) and their own Concacaf member.

## 11. Suspended leagues and sporting bans

| Fact | Season | Status | Source |
|---|---|---|---|
| FIFA and UEFA suspended all Russian clubs and national teams on 2022-02-28 "until further notice". | 2022 onwards | VERIFIED | https://www.uefa.com/news-media/news/0272-148df1faf082-6e50b5ea1f84-1000--fifa-uefa-suspend-russian-clubs-and-national-teams/ |
| UEFA ExCo on 2026-06-07 amended entrants for 2026/27 to reflect the suspension; Russia stays in the ranking with minimum coefficient. | 2026/27 | PARTIAL [press: euronews] (UEFA original not read) | https://www.euronews.com/my-europe/2026/06/07/uefa-extends-ban-on-russian-national-teams-and-clubs-from-competitions-for-202627-season |
| Russia and Belarus both appear on UEFA's association list. | 2026-12 | VERIFIED | UEFA list |
| Ukraine asked FIFA/UEFA to impose similar sanctions on Belarus (June 2026); no action reported. Belarus club status in UEFA comps. | 2026 | PARTIAL [press] / UNKNOWN | euronews |
| Crimean clubs play in Russian system; UEFA does not recognise them. | from 2014 | PARTIAL [WP-lead] | WP list |
| Sudanese clubs Al-Hilal and Al-Merrikh playing in Rwanda (relocated because of civil war); Kosovo Serb clubs in Serbian system. | 2024-26 | PARTIAL [WP-lead] | WP list |

Engine must model: association-level suspension (league can run domestically while clubs are excluded from continental competitions); coefficient frozen/minimum; slot redistribution of vacated places; league can run but be internationally invisible; relocated clubs and displaced leagues.

## 12. Reserve / B teams in senior pyramids

| Fact | Status |
|---|---|
| Spain: B teams must sit at least one tier below the parent; if parent relegated into B's tier the B team is relegated. | PARTIAL [press/WP] |
| Germany: reserve teams cannot go above 3. Liga; excluded from DFB-Pokal since 2008-09. | PARTIAL [WP] |
| Portugal: B teams in Liga Portugal 2; cannot be in same division as senior team. | PARTIAL [press 2021] |
| UEFA eligibility of B teams for continental competitions. | UNKNOWN |
| England: U21 sides in EFL Trophy (not researched). | UNKNOWN |
| Toronto FC II in MLS Next Pro (cross-border reserve). | PARTIAL [WP-lead] |

Engine must model: team_parent link; constraint "reserve team cannot be in same or higher tier than parent"; cup/continental ineligibility; promotion slot passing to next eligible club; squad-sharing with parent (player pool overlap).

## 13. Other notable exceptions found (all leads unless stated)

| Case | Facts | Status |
|---|---|---|
| Liechtenstein | No league of its own; 7 clubs in Swiss system; Liechtenstein Cup winner takes UEFA (Conference League) place; FC Vaduz won Swiss Challenge League 2025-26 and returns to Swiss top flight 2026-27 (per WP-lead). UEFA lists Liechtenstein as member (VERIFIED). | PARTIAL / member VERIFIED |
| San Marino | San Marino Calcio in Italian Serie D (2021-); San Marino is UEFA member (VERIFIED). Domestic league and European entry not read. | PARTIAL / UNKNOWN |
| Channel Islands / Isle of Man | Guernsey FC (Southern Combination), Jersey Bulls (Isthmian South), FC Isle of Man (NW Counties) in English pyramid. Neither island is a UEFA member (consistent with UEFA list, VERIFIED). | PARTIAL [WP-lead] |
| Berwick Rangers / Tweedmouth Rangers | English towns, Scottish pyramid (Berwick in Lowland League). | PARTIAL [WP-lead] |
| The New Saints (Wales association, England-based, Cymru Premier). | PARTIAL [WP-lead]; TNS qualified for UCL Q1 per FAW page (VERIFIED for 2026/27) | mixed |
| Enclaves: Bussingen (DE) in Swiss league, Kleinwalsertal (AT) in German league, UE Bosson (ES) in French league, Campionese (IT) in Swiss league. | PARTIAL [WP-lead] |
| Sheriff Tiraspol (Transnistria) in Moldovan system; North Kosovo clubs in Serbian system. | PARTIAL [WP-lead] |
| Cyprus/UK sovereign base: APEA Akrotiri in Cypriot system. | PARTIAL [WP-lead] |
| Western Sahara: JS Massira in Moroccan Botola 2. | PARTIAL [WP-lead] |
| Singapore satellite teams (Albirex, etc.): foreign-club-owned teams, stopped from 2025-26 per WP lead. | PARTIAL [WP-lead] |
| Seoul Phoenix (KOR) in Malaysian semi-pro league 2025-. | PARTIAL [WP-lead] |
| Caribbean/Pacific US-pyramid clubs (Bermuda, Puerto Rico, Antigua) | historic or UNKNOWN |
| England, Scotland, Wales and Northern Ireland are four separate UEFA members AND four separate FIFA member associations (each its own FIFA entry/code ENG, SCO, WAL, NIR). **Correction 2026-12-03:** the earlier text claiming "one FIFA seat" was wrong. | UEFA list: VERIFIED. FIFA: PARTIAL — the project reference list `db/fifa_members.txt` (FIFA ranking data read 2026-12-02, 211 entries) has all four as separate entries; the FIFA associations page (https://inside.fifa.com/about-fifa/associations) states 211 member associations but its list is JavaScript-rendered and could not be read by the fetch tool (retrieved 2026-12-03). |
| Hibernating clubs: Western United 2025-26 "hibernation" then rejected licence 2026. | PARTIAL [press/official-ish] |
| South Melbourne in OFC Pro League 2026 and Australian Championship. | PARTIAL [WP-lead/press] |

## 14. Engine assumptions this breaks

Rows = assumption, columns = which cases break it.

| Engine assumption | Cases that break it |
|---|---|
| One country = one association | UK home nations (4 UEFA and 4 FIFA member associations), Gibraltar/Faroe/territories, Kosovo, non-FIFA Concacaf members (French Guiana etc.), Monaco (no association), Liechtenstein (association without a league) |
| One country = one pyramid | Monaco, Welsh clubs, Derry, FC Andorra, Liechtenstein, San Marino, Channel Islands/IoM, Berwick, MLS Canadian clubs, NZ in A-League, enclaves, regional pyramids with parallel groups |
| Every association has a league | Liechtenstein (cup only), Monaco, Channel Islands, Gibraltar-size leagues (small), suspended associations (Russia has a league but no UEFA access) |
| Club's association = its geographic country | Monaco, Welsh, Derry, Andorra, NZ in A-League, TNS, Vancouver/Toronto/Montreal |
| Clubs play only in own association's competitions | Welsh clubs in FA Cup/League Cup, Derry in FAI, MLS+Canadian CPL cross-border Leagues Cup, Wales-England cups, Vaduz in Swiss Cup (per lead: not allowed; Liechtenstein Cup separate) |
| Continental slots = by association rank and domestic league finish | Welsh clubs (English route only), Liechtenstein (cup), Canadian MLS clubs (multiple routes), Leagues Cup/US Open Cup routes, NZ clubs (no AFC/OFC route), Russia (vacated slots), Concacaf dual-route clubs (Toluca/Pachuca re-allocation) |
| Promotion/relegation everywhere | MLS, A-League, ISL (closed or licence-based); ISL 2026-27 no relegation; reserve-team constraints (Spain/Germany/Portugal) |
| One champion per season | Liga MX (two per year), Argentina (two + Trofeo de Campeones + annual-table champion), Leagues Cup/CanChamp as separate trophies |
| Single league table | Argentina zones, regional groups, MLS conferences, play-offs, Liga MX Liguilla |
| Same calendar (Aug-May) | MLS, Liga MX, A-League (Oct-Jun), ISL (Oct-May), Argentina calendar-year; Leagues Cup in Aug-Sep |
| Same international competition set | NZ clubs (no AFC), Russian clubs (none), Concacaf-only territories, Caribbean clubs |
| Format is stable year to year | Argentina (changes 2027), Liga MX (play-in removed), Cymru Premier European play-offs (format depends on cup winner) |
| Eligible clubs are always the top finishers | Reserve teams (cannot be promoted), clubs failing licensing (Western United, Diamond Harbour not taking promotion), withdrawn clubs |
| Club always exists | Hibernation (Western United), franchise relocations, ISL withdrawals |

## Suggested modelling summary (not verified; design guidance)

- Store per club: `home_country`, `registration_association`, `pyramid_id`, `eligible_competitions[]`, `qualification_rights[]`.
- Per association: flags `fifa_member`, `confederation[]`, `has_domestic_league`, `suspension{from,to,scope}`.
- Per competition: `organiser`, `participation_rule` (by pyramid/association/club list), `slot_table_per_season`, `ruleset_version`.
- Per season: slots are computed from ranking tables then re-allocated for vacated places (suspension, multiple-route winners, reserve-team ineligibility).

## Gaps (UNKNOWN, need another pass)

Primary sources not read: FAF (Andorra), FAI (Derry registration), FFF (Monaco registration), FA/FAW rules, CONCACAF membership page, FIFA association list, Liga MX / AFA / CONMEBOL league formats, UEFA B-team rules, Faroe/Gibraltar FIFA status, regional pyramids, Colombia/Paraguay/Chile formats, Belarus status, UEFA ExCo release of 2026-06-07.
