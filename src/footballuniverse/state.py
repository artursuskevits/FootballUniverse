"""World state: columnar entity tables (NumPy) + calendar + RNG + id allocator + event log + command bus."""
from __future__ import annotations

import hashlib
import json

import numpy as np

from .calendar import GameCalendar
from .commands import CommandBus
from .events import EventLog
from .ids import IdAllocator, Kind
from .rng import RngStreams

SCHEMA_VERSION = 18
N_ATTRS = 37                      # len(dna.VISIBLE); tested
# attributes with a statistical signal (equals dna_stats.SIGNALS; tested)
_DNA_SIGNALS = ("acceleration", "aggression", "anticipation", "area_command", "crossing", "distribution", "dribbling", "finishing",
                "first_touch", "handling", "heading", "jumping", "kicking", "long_shots", "off_the_ball", "one_on_ones", "pace",
                "passing", "positioning", "reflexes", "self_control", "set_pieces", "strength", "tackling", "technique", "vision",
                "work_rate")

# columns of the match records (equal matchengine.TEAM / STAT; tested)
_TEAM_STATS = ("goals", "shots", "sot", "xg", "possession", "passes", "passes_ok", "corners", "fouls", "yellow", "red", "offsides",
               "subs", "penalties")
_PLAYER_STATS = ("minutes", "goals", "assists", "shots", "sot", "xg", "xa", "passes", "passes_ok", "key_passes", "dribbles", "dribbles_ok",
                 "tackles", "interceptions", "duels", "duels_won", "fouls", "yellow", "red", "saves", "conceded", "offsides",
                 "crosses", "corners", "big_missed", "xg_faced")


class EntityTable:
    """Struct-of-arrays table. Rows are append-only: entities are never removed, only flagged (stable ids, history)."""

    def __init__(self, name: str, kind: Kind, columns: dict, str_columns: tuple = (), hidden: tuple = (),
                 indexed: bool = True):
        self.name, self.kind = name, kind
        self.indexed = indexed
        self.dtypes = {k: np.dtype(v) for k, v in columns.items()}
        self.hidden = frozenset(hidden)
        self.n = 0
        self._cap = 1024
        self.id = np.zeros(self._cap, dtype=np.int64)
        self.cols = {k: np.zeros(self._cap, dtype=d) for k, d in self.dtypes.items()}
        self.str_cols = {k: [] for k in str_columns}
        self._row = {}

    def _grow(self, need: int) -> None:
        if need <= self._cap:
            return
        cap = max(need, self._cap * 2)
        nid = np.zeros(cap, dtype=np.int64)
        nid[:self._cap] = self.id[:self._cap]
        self.id = nid
        for k, a in self.cols.items():
            b = np.zeros(cap, dtype=self.dtypes[k])    # dtypes may be vectors (cap, n)
            b[:self._cap] = a[:self._cap]
            self.cols[k] = b
        self._cap = cap

    def append(self, ids: np.ndarray, **values) -> slice:
        m = len(ids)
        self._grow(self.n + m)
        s = slice(self.n, self.n + m)
        if self.indexed:
            for e in ids.tolist():
                if e in self._row:
                    raise ValueError(f"duplicate id {e} in {self.name}")
        self.id[s] = ids
        for k in self.dtypes:
            if k in values:
                self.cols[k][s] = values[k]
        for k in self.str_cols:
            v = values.get(k, [""] * m)
            if len(v) != m:
                raise ValueError("string column length mismatch")
            self.str_cols[k].extend(str(x) for x in v)
        if self.indexed:
            for i, e in enumerate(ids.tolist()):
                self._row[e] = self.n + i
        self.n += m
        return s

    def row(self, entity_id: int) -> int:
        try:
            return self._row[int(entity_id)]
        except KeyError:
            raise KeyError(f"{self.name}: unknown id {entity_id}") from None

    def has(self, entity_id: int) -> bool:
        return int(entity_id) in self._row

    def ids(self) -> np.ndarray:
        return self.id[:self.n]

    def col(self, name: str) -> np.ndarray:
        return self.cols[name][:self.n]

    def arrays(self) -> dict:
        out = {f"{self.name}.id": self.id[:self.n]}
        for k in sorted(self.cols):
            out[f"{self.name}.{k}"] = self.cols[k][:self.n]
        return out

    def load_arrays(self, arrs, strs: dict) -> None:
        if f"{self.name}.id" not in arrs:        # table introduced by a newer schema: starts empty
            ids = np.zeros(0, dtype=np.int64)
        else:
            ids = np.asarray(arrs[f"{self.name}.id"])
        self.n = 0
        self._cap = 1024
        self.id = np.zeros(self._cap, dtype=np.int64)
        self.cols = {k: np.zeros(self._cap, dtype=d) for k, d in self.dtypes.items()}
        self._grow(len(ids))
        self.id[:len(ids)] = ids
        for k in self.cols:
            if f"{self.name}.{k}" in arrs:
                self.cols[k][:len(ids)] = arrs[f"{self.name}.{k}"]
        self.str_cols = {k: list(strs.get(f"{self.name}.{k}", [])) for k in self.str_cols}
        self._row = {int(e): i for i, e in enumerate(ids.tolist())} if self.indexed else {}
        self.n = len(ids)

    def feed_hash(self, h) -> None:
        h.update(self.name.encode())
        h.update(self.id[:self.n].tobytes())
        for k in sorted(self.cols):
            h.update(k.encode())
            h.update(self.cols[k][:self.n].tobytes())
        for k in sorted(self.str_cols):
            h.update(k.encode())
            h.update(json.dumps(self.str_cols[k], ensure_ascii=False).encode())


# life state of a person: ACTIVE plays or looks for a club (full daily detail); DORMANT is away from football for now, kept as one
# person with the whole record and out of the daily systems (levels.py); RETIRED has stopped playing for good (identity stays)
ACTIVE, RETIRED, DORMANT = 0, 1, 2
ORIGIN_SYNTHETIC, ORIGIN_REAL, ORIGIN_REAL_BIRTH_ESTIMATED = 0, 1, 2   # data origin at world creation
ROLE_PLAYER, ROLE_STAFF, ROLE_FORMER_PLAYER = 0, 1, 2   # former player: retired from playing, identity kept
STAFF_NONE, STAFF_MANAGER, STAFF_SCOUT, STAFF_DIRECTOR, STAFF_NT_COACH = 0, 1, 2, 3, 4
STAFF_ASSISTANT, STAFF_YOUTH_COACH, STAFF_MEDICAL = 5, 6, 7
POSITIONS = ("GK", "DEF", "MID", "FWD", "")   # index 4 = not applicable (staff)


def _records(name: str, **columns) -> EntityTable:
    return EntityTable(name, Kind.RECORD, columns, indexed=False)


def _business_tables() -> dict:
    ids = lambda *n: {k: "i8" for k in n}  # noqa: E731
    econ = dict(assoc_id="i8", population="f8", gdp="f8", interest="f4", infrastructure="f4", investment="f4", appeal="f4",
                league_rep="f4", market="f8", coaching="f4", cycle="f4", strength="f4",
                interest0="f4", infra0="f4", coaching0="f4")
    tables = (
        # what clubs have seen of players (knowledge.py): one row per (club, player, observer); sparse
        # years a young player (15-21) spent at a club: "trained in a country" is a fact of his history, not his passport
        _records("training", person_id="i8", club_id="i8", assoc_id="i8", years="i2"),
        # v0.5: the periods a young player was actually registered somewhere; end 0 = still there. ``club_id`` is the
        # organisation (first team, reserves and youth count together); persons.period = row + 1 of the open one
        _records("regperiods", person_id="i8", club_id="i8", team_id="i8", assoc_id="i8", start="i4", end="i4", loan="i1"),
        # what the director promised a player when he signed; state 0 open, 1 kept, 2 broken (negotiation.py)
        _records("promises", person_id="i8", club_id="i8", kind="i1", made="i4", due="i4", state="i1"),
        _records("know", club_id="i8", person_id="i8", observer="i8", views="f4", looks="i2", level="f4", pot="f4", bias_sd="f4",
                 last_day="i4"),
        _records("economy", **econ), _records("econ_hist", year="i2", **econ),
        _records("owners", club_id="i8", since="i4", until="i4", wealth="f8", ambition="i1", patience="i1", risk="i1",
                 generosity="i1", strategy="i1", misses="i1"),
        # autonomous staff (staff.py): skills and character 1-20, philosophy, career goal and a compact memory (-100..100)
        _records("staff", person_id="i8", role="i1", coach="i1", judge="i1", negot="i1", youthc="i1", medic="i1", scout="i1",
                 ambition="i1", patience="i1", risk="i1", loyalty="i1", adapt="i1", principle="i1", money="i1", youth_pref="i1",
                 formation="i1", style="i1", goal="i1", reputation="f4", since="i4", promised="i8",
                 m_owner="i2", m_success="i2", m_conflict="i2", m_promise="i2", m_sacked="i2", m_director="i2"),
        # one row per spell at a club: who, where, in which role, when, and how it ended (0 open, see staff.REASONS)
        _records("staff_jobs", person_id="i8", club_id="i8", role="i1", start="i4", end="i4", reason="i1", pos="i1"),
        _records("ledger", club_id="i8", day="i4", cat="i1", amount="i8", ref="i8"),
        _records("projects", club_id="i8", kind="i1", start="i4", end="i4", cost="i8", monthly="i8", paid="i8", done="i1"),
        _records("contracts", **ids("person_id", "club_id", "wage", "appearance_bonus", "signing", "clause", "loan_to"),
                 start="i4", end="i4", ended="i4", role="i1", kind="i1", option="i1", origin="i1", state="i1", talks="i1",
                 loan_share="i2"),
        _records("deals", **ids("person_id", "buyer", "seller", "wage", "value", "asking", "offer", "option", "addon", "swap"),
                 day="i4", next_day="i4", share="i2", role="i1", stage="i1", kind="i1", obligation="i1", clause_used="i1",
                 installments="i1", sellon="i1", rounds="i1", reason="i1",
                 # the user's deals (director.py): user 0 none, 1 user side acts next turn is the world's, 2 incoming offer waits for the user,
                 # 3 the seller's counter waits for the user, 4 the player's terms wait for the user; exp = last day to answer;
                 # contract terms the user proposes (years, signing and appearance bonuses, release clause, extension option); wage_ask = what the
                 # player said he wants; seen = last stage/state announced to the inbox
                 user="i1", exp="i4", years="i1", opt="i1", seen="i2", signing="i8", bonus="i8", clause="i8", wage_ask="i8"),
        _records("transfers", **ids("person_id", "from_club", "to_club", "fee", "value", "addon"), day="i4", kind="i1",
                 sellon="i1", installments="i1"),
        _records("loans", **ids("person_id", "parent", "host", "option"), obligation="i1", state="i1"),
        _records("obligations", **ids("payer", "payee", "amount", "person_id"), due="i4", apps="i2", paid="i1"),
        # sponsorship contracts (economy2.py): state 0 running, 1 ended
        _records("sponsors", **ids("club_id", "value", "bonus"), start="i4", end="i4", category="i1", state="i1"),
        # v0.5: one row per notable club and season, for the history pages (reputation.py)
        _records("clubhist", year="i2", club_id="i8", reputation="i1", brand="f4", strength="f4", elo="f4", revenue="i8"),
        # v0.5: an owner's commitment to put money into the club over several years; state 0 running, 1 completed, 2 stopped
        _records("investments", club_id="i8", owner="i4", since="i2", years="i1", left="i1", yearly="f8", total="f8",
                 purpose="i1", state="i1"),
        _records("news", **ids("person_id", "club_id", "other_id", "comp_id", "number"), day="i4", etype="i1", note="i2"),
    )
    return {t.name: t for t in tables}


def make_tables() -> dict:
    return {
        "confeds": EntityTable("confeds", Kind.CONFEDERATION, {}, str_columns=("code", "name")),
        "assocs": EntityTable("assocs", Kind.ASSOCIATION,
                              {"confed_id": "i8", "strength": "f4", "start_month": "i1", "start_offset": "i2",
                               "next_start": "i4", "season_year": "i2", "state": "i1", "season_end": "i4",
                               "youth_index": "f4", "cohort": "f4"},     # how well the country raises players just now (academy.py)
                              str_columns=("code", "name")),
        "comps": EntityTable("comps", Kind.COMPETITION,
                             {"assoc_id": "i8", "confed_id": "i8", "tier": "i1", "kind": "i1", "strength": "f4", "origin": "i1"},
                             str_columns=("name",)),
        "matches": EntityTable("matches", Kind.MATCH,
                               {"comp_id": "i8", "season": "i2", "round": "i2", "day": "i4", "home": "i8", "away": "i8",
                                "hg": "i1", "ag": "i1", "status": "i1", "hrow": "i4", "arow": "i4",
                                "tie": "i8", "leg": "i1", "legs": "i1", "et": "i1", "hpen": "i1", "apen": "i1", "neutral": "i1",
                                "stage": "i1", "replay": "i1"},
                               indexed=False),
        "cups": EntityTable("cups", Kind.RECORD,
                            {"comp_id": "i8", "season": "i2", "base_day": "i4", "rounds": "i1", "cur_round": "i1",
                             "round_last": "i4", "state": "i1", "winner": "i8", "runner": "i8", "entrants": "i2", "ctype": "i1",
                             # format snapshot taken when the competition starts: later config changes never alter it
                             "cfg": "i1", "f_semis": "i1", "f_all2": "i1", "f_min2": "i2", "f_neutral": "i1", "f_et": "i1",
                             "f_pens": "i1", "f_rgap": "i2", "f_lgap": "i1", "ngroups": "i1", "f_allneu": "i1", "f_wait": "i1"},
                            indexed=False),
        # --- national teams (Phase 1D): a team is a Kind.TEAM entity; its players are ordinary club players called up
        "nteams": EntityTable("nteams", Kind.TEAM,
                              {"assoc_id": "i8", "coach": "i8", "elo": "f4", "games": "i2", "won": "i2", "drawn": "i2", "lost": "i2",
                               "gf": "i2", "ga": "i2", "active": "i1", "elo_peak": "f4"}),
        "nt_squad": EntityTable("nt_squad", Kind.RECORD, {"team_id": "i8", "person_id": "i8", "until": "i4"}, indexed=False),
        "nt_coach": EntityTable("nt_coach", Kind.RECORD, {"team_id": "i8", "person_id": "i8", "from_day": "i4", "to_day": "i4"}, indexed=False),
        "citizen": EntityTable("citizen", Kind.RECORD, {"person_id": "i8", "assoc_id": "i8", "basis": "i1", "since": "i4"}, indexed=False),
        "nt_edition": EntityTable("nt_edition", Kind.RECORD,
                                  {"comp_id": "i8", "season": "i2", "etype": "i1", "confed_id": "i8", "parent": "i8", "field": "i2",
                                   "groups": "i1", "slots": "i2", "host": "i8", "start_day": "i4", "qual_start": "i4", "phase": "i1"},
                                  indexed=False),
        "nt_qual": EntityTable("nt_qual", Kind.RECORD, {"comp_id": "i8", "season": "i2", "team_id": "i8", "via": "i1"}, indexed=False),
        "cup_byes": EntityTable("cup_byes", Kind.RECORD, {"comp_id": "i8", "season": "i2", "club_id": "i8"}, indexed=False),
        "standings": EntityTable("standings", Kind.RECORD,
                                 {"comp_id": "i8", "season": "i2", "club_id": "i8", "played": "i2", "won": "i2",
                                  "drawn": "i2", "lost": "i2", "gf": "i2", "ga": "i2", "pts": "i2", "grp": "i1",
                                  # stage of a multi-stage format (0 = first/only stage) and the record carried over from an
                                  # earlier stage (c_*): played..pts include c_*, match history explains (value - c_value)
                                  "stage": "i1", "c_played": "i2", "c_won": "i2", "c_drawn": "i2", "c_lost": "i2",
                                  "c_gf": "i2", "c_ga": "i2", "c_pts": "i2",
                                  "pscheme": "i1"}, indexed=False),   # points scheme (0 = 3/1/0; others in meta point_schemes)
        # sporting decisions of a competition season by named zone (champion, relegated, promotion_playoff, intl_1, ...)
        "zones": EntityTable("zones", Kind.RECORD, {"comp_id": "i8", "season": "i2", "club_id": "i8", "rank": "i2"},
                             str_columns=("zone",), indexed=False),
        # one row per stage of a multi-stage league competition season (formats.py / stages.py)
        "stages": EntityTable("stages", Kind.RECORD,
                              {"comp_id": "i8", "season": "i2", "stage": "i1", "phase": "i1", "state": "i1", "size": "i2",
                               "rounds": "i1", "cur_round": "i1", "first_day": "i4", "last_day": "i4", "winner": "i8"}, indexed=False),
        "pstats": EntityTable("pstats", Kind.RECORD,
                              {"person_id": "i8", "club_id": "i8", "comp_id": "i8", "season": "i2", "apps": "i2",
                               "minutes": "i4", "goals": "i2", "assists": "i2", "starts": "i2", "shots": "i2", "sot": "i2",
                               "xg": "f4", "xa": "f4", "passes": "i4", "passes_ok": "i4", "key_passes": "i2", "dribbles": "i2",
                               "dribbles_ok": "i2", "tackles": "i2", "interceptions": "i2", "duels": "i2", "duels_won": "i2",
                               "yellow": "i2", "red": "i2", "saves": "i2", "conceded": "i2", "clean_sheets": "i2",
                               "rating_sum": "f4", "rated": "i2"}, indexed=False),
        # match records (matchday.py): team statistics of every match; player lines and timeline for a rolling window
        "mstats": EntityTable("mstats", Kind.RECORD,
                              {"match_id": "i8", "h_form": "i1", "a_form": "i1", "h_mentality": "i1", "a_mentality": "i1",
                               **{f"{s}_{n}": ("f4" if n == "xg" else "i2") for s in ("h", "a") for n in _TEAM_STATS}}, indexed=False),
        "mplayers": EntityTable("mplayers", Kind.RECORD,
                                {"match_id": "i8", "day": "i4", "comp_id": "i8", "person_id": "i8", "team_id": "i8", "side": "i1",
                                 "slot": "i1", "role": "i1", "started": "i1", "on_min": "i2", "off_min": "i2", "rating": "i2",
                                 **{n: ("f4" if n in ("xg", "xa", "xg_faced") else "i2") for n in _PLAYER_STATS}}, indexed=False),
        "mevents": EntityTable("mevents", Kind.RECORD,
                               {"match_id": "i8", "day": "i4", "comp_id": "i8", "minute": "i2", "kind": "i1", "side": "i1",
                                "person_id": "i8", "person2_id": "i8"}, indexed=False),
        "season_results": EntityTable("season_results", Kind.RECORD,
                                      {"comp_id": "i8", "season": "i2", "club_id": "i8", "pos": "i2", "pts": "i2",
                                       "gf": "i2", "ga": "i2", "move": "i1"}, indexed=False),
        "clubs": EntityTable("clubs", Kind.CLUB,
                             {"assoc_id": "i8", "balance": "i8", "reputation": "i2", "founded_day": "i4",
                              "alive": "i1", "comp_id": "i8", "origin": "i1",
                              # organisation: org_id = the first team's id for a reserve/B/youth team, 0 = an independent first
                              # team (its own organisation); team_type 0 first team, see orgs.TEAM_TYPES; region = regional key
                              # inside the association for regional divisions (0 = unknown)
                              "org_id": "i8", "team_type": "i1", "region": "i2", "borrowed": "i1",   # youth entry without own players
                              # training and academy (1-20; 0 = not set yet), recruitment reach 0 local 1 national 2 abroad,
                              # usual squad size and the level the club's own youth work is anchored to (ability scale)
                              "facilities": "i1", "coaching": "i1", "youth_facilities": "i1", "youth_coaching": "i1",
                              "scouting": "i1", "reach": "i1", "squad_target": "i2", "level_anchor": "f4",
                              # business (finance.py, owners.py): money in whole euros; booked = sum of all ledger lines
                              "capacity": "i4", "ticket": "f4", "booked": "i8", "debt": "i8", "wage_budget": "i8",
                              "transfer_budget": "i8", "crisis": "i1", "crisis_months": "i2", "att_sum": "i8", "att_n": "i2",
                              "form": "i1", "tv": "i8", "sponsor": "i8", "merch": "i8", "revenue": "i8", "owner": "i4",
                              "last_pos": "i1", "elo": "f4", "brand": "f4", "intl_n": "f4",
                              # insolvency (distress.py): unpaid obligations, liquidation at season end, last restructuring,
                              # professional status lost
                              "overdue": "i8", "closing": "i1", "restr_day": "i4", "amateur": "i1",
                              # what the club's staff add to it, as deviations from an average staff (staff.py)
                              "st_coach": "f4", "st_scout": "f4", "st_youth": "f4", "st_medic": "f4", "st_judge": "f4",
                              "st_negot": "f4", "st_form": "i1",
                              # yearly wage of a player at the club's level, from its wage budget and squad (contracts.refresh_wage_scale)
                              "wage_unit": "f8",
                              # second economy model (economy2.py): yearly euros the club's following abroad is worth, and
                              # hospitality income as a share of ticket money
                              "following": "f8", "hospitality": "f4"}, str_columns=("name",)),
        "persons": EntityTable("persons", Kind.PERSON,
                               {"birth_day": "i4", "ability": "i2", "potential": "i2", "club_id": "i8",
                                "status": "i1", "created_day": "i4", "retired_day": "i4", "nation_assoc": "i8", "role": "i1", "position": "i1", "staff_role": "i1", "origin": "i1",
                                # condition: load left from the last match (0-100) and its day, injury, suspension, bookings
                                "fatigue": "i1", "fit_day": "i4", "inj_until": "i4", "ban": "i1", "ban_comp": "i8",
                                "bookings": "i1", "book_season": "i2",
                                # development (development.py): attribute shape in 1/100 point, rounding carry, form of the
                                # last months, share of football played (0-100), minutes and opposition level of the month
                                "attr_d": ("i2", N_ATTRS), "dev_on": "i1", "dev_carry": "f4", "momentum": "i1", "exposure": "i1",
                                "min_month": "i2", "lvl_month": "f4", "inj_days": "i2",
                                # training: squad 0 first team / 1 youth squad, focus, intensity, learned position
                                "squad": "i1", "focus": "i1", "intensity": "i1", "alt_role": "i1", "alt_fam": "i1",
                                "academy": "i8", "released_day": "i4",
                                # market: row of the active contract + 1, loan parent and end, day of the last move
                                "contract": "i4", "loan_from": "i8", "loan_until": "i4", "moved_day": "i4",
                                # labour market scope of a player without a club: 0 professional, 1 semi-professional, 2 amateur
                                "scope": "i1",
                                # 1 = not on the club's registered list (registration.py): not eligible to be picked
                                "unlisted": "i1", "period": "i4",
                                # day the person went dormant (0 = never / not now), see levels.py
                                "dormant_since": "i4"},
                               str_columns=("name",), hidden=("ability", "potential")),
        **_business_tables(),
        # facts a source gave about a player, used by the attribute model (dna.py); no row = nothing known
        "dna": EntityTable("dna", Kind.PERSON, {"role": "i1", "height": "i2", "foot": "i1", "tier": "i1"}),
        # historical match statistics of a player as style signals (dna_stats.SIGNALS, z-score * 40)
        "dna_src": EntityTable("dna_src", Kind.PERSON, {"mask": "i1"}),          # 1 Wyscout, 2 StatsBomb
        "dna_obs": EntityTable("dna_obs", Kind.PERSON, {"minutes": "i4", "last_day": "i4", "rank": "i2",
                                                        **{f"s_{a}": "i1" for a in _DNA_SIGNALS}}),
    }


class World:
    def __init__(self, seed: int, start_day: int):
        self.seed = int(seed)
        self.schema_version = SCHEMA_VERSION
        self.calendar = GameCalendar(start_day)
        self.rng = RngStreams(seed)
        self.ids = IdAllocator()
        self.events = EventLog()
        self.bus = CommandBus()
        self.tables = make_tables()
        self.archive: list = []      # immutable compressed history chunks (archive.py)
        self.meta = {}
        self.poisoned = False
        self.day_counter = 0
        self.version = 0      # bumped whenever squads/abilities/clubs change; invalidates derived caches (not saved)
        self.rt = None        # competition runtime caches (derived, rebuilt after load)

    def log_event(self, etype: str, payload: dict | None = None):
        return self.events.append(self.calendar.today, etype, payload)

    def state_hash(self) -> str:
        h = hashlib.sha256()
        h.update(f"{self.schema_version}|{self.seed}|{self.day_counter}".encode())
        h.update(json.dumps(self.calendar.to_dict(), sort_keys=True).encode())
        h.update(json.dumps(self.ids.to_dict(), sort_keys=True).encode())
        h.update(json.dumps(self.rng.export_state(), sort_keys=True).encode())
        h.update(json.dumps(self.meta, sort_keys=True, default=str).encode())
        for name in sorted(self.tables):
            self.tables[name].feed_hash(h)
        for c in self.archive:
            h.update(c["sha"].encode())
        h.update(f"{self.events.last_seq}|{self.events.last_hash}".encode())
        return h.hexdigest()
