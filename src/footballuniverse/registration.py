"""Player registration as DATA (``data/registration_v1.json``): squad lists, homegrown quotas, foreigner limits, work permits,
youth exemptions and the international transfer of minors, by association, division tier and season.

One rule engine serves two callers, so that they can never disagree: the transfer market asks ``may_join`` before a deal
(``market.may_register``) and the match day asks nothing at all, because the club's list is built here by ``refresh`` and a
player who is not on it (``persons.unlisted`` = 1) is simply not eligible to be picked (``matchday.select``).

UNKNOWN is not "no limit by design": an association, tier or season without an entry is unrestricted because nothing reliable
is known, and every entry says how far it is verified. Homegrown status needs a youth history: players created by the
academy have one (``persons.academy``), imported players have none; where it is unknown the player is given the benefit of the
doubt if he is from the country, and is not homegrown if he is not. A rule may only say what the model can compute; what it
cannot represent (family moves of minors, border clubs, real work-permit points) is stated in the data as SYNTHETIC or unmodelled."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .state import ACTIVE, ROLE_PLAYER, World

VERSION = 1
_DATA = Path(__file__).with_name("data")
HOMEGROWN_UNKNOWN, HOMEGROWN_NO, HOMEGROWN_ASSOC, HOMEGROWN_CLUB = -1, 0, 1, 2
MIN_FIELD = 14                                   # below this many listed players a side may use anyone it has (never a forfeit)


def load(version: int = VERSION) -> dict:
    return json.loads((_DATA / f"registration_v{version}.json").read_text(encoding="utf-8"))


def snapshot(w: World) -> dict:
    """The rules a world uses: copied into the world when it first needs them, so editing the file changes no running world."""
    if "registration" not in w.meta:
        w.meta["registration"] = load()
    return w.meta["registration"]


def enabled(w: World) -> bool:
    return w.meta.get("registration") is not False


def season_of(w: World, assoc_row: int) -> int:
    month = int(w.tables["assocs"].cols["start_month"][assoc_row]) or 7
    d = w.calendar.date
    return d.year if d.month >= month else d.year - 1


def rule_for(w: World, assoc_code: str, tier: int, season: int) -> dict | None:
    """The rule in force, or None when nothing reliable is known (UNKNOWN: unrestricted)."""
    if not enabled(w):
        return None
    for e in snapshot(w)["entries"]:
        if e["code"] != assoc_code:
            continue
        for r in e["rules"]:
            if tier in r["tiers"] and season >= r["from_season"] and (r["to_season"] is None or season <= r["to_season"]):
                return dict(r, status=e["status"], code=assoc_code)
    return None


def group_members(w: World, name: str | None) -> set:
    return set(snapshot(w)["groups"][name]["members"]) if name else set()


def _tier_of(w: World, club_rows: np.ndarray) -> np.ndarray:
    ct, co = w.tables["clubs"], w.tables["comps"]
    tiers = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    return np.array([tiers.get(int(c), 0) for c in ct.cols["comp_id"][club_rows]], dtype=np.int64)


# ------------------------------------------------------------------------------------------------------- player facts
def homegrown_level(w: World, person_rows: np.ndarray, club_row: int) -> np.ndarray:
    """Per player: club-trained (2), association-trained (1), not homegrown (0) or unknown (-1, treated as a pass for a national
    of the country and as not homegrown for anybody else)."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    aid = int(ct.cols["assoc_id"][club_row])
    org = int(ct.cols["org_id"][club_row]) or int(ct.id[club_row])
    academy = pt.cols["academy"][person_rows]
    out = np.full(len(person_rows), HOMEGROWN_NO, dtype=np.int64)
    known = academy != 0
    if known.any():
        from . import contracts
        home = contracts.rows_of_clubs(w, academy[known])
        same_assoc = np.where(home >= 0, ct.cols["assoc_id"][np.maximum(home, 0)] == aid, False)
        level = np.where(academy[known] == org, HOMEGROWN_CLUB, np.where(same_assoc, HOMEGROWN_ASSOC, HOMEGROWN_NO))
        out[known] = level
    out[~known] = np.where(pt.cols["nation_assoc"][person_rows[~known]] == aid, HOMEGROWN_UNKNOWN, HOMEGROWN_NO)
    _from_history(w, person_rows, org, aid, out)
    return out


TRAINING_YEARS = 3                                   # three full years (36 months) between 15 and 21 make a player homegrown
TRAINING_DAYS = TRAINING_YEARS * 365
TRAIN_FROM, TRAIN_TO = 15, 21                        # from the 15th birthday to the 21st


def training_days(w: World, person_rows: np.ndarray) -> tuple:
    """(person id, organisation, association, days, estimated) of every stretch of training on record for these players,
    clipped to the ages that count. Periods the simulation has watched are facts; the yearly credits of older saves are
    estimates and marked so."""
    pt = w.tables["persons"]
    ids = pt.id[person_rows]
    birth = dict(zip(ids.tolist(), pt.cols["birth_day"][person_rows].tolist()))
    out = []
    t = w.tables["regperiods"]
    if t.n:
        mine = np.nonzero(np.isin(t.col("person_id"), ids))[0]
        for r in mine.tolist():
            pid = int(t.cols["person_id"][r])
            start = max(int(t.cols["start"][r]), birth[pid] + int(TRAIN_FROM * 365.25))
            end = min(int(t.cols["end"][r]) or w.calendar.today, birth[pid] + int(TRAIN_TO * 365.25))
            if end > start:
                out.append((pid, int(t.cols["club_id"][r]), int(t.cols["assoc_id"][r]), end - start, False))
    old = w.tables["training"]
    if old.n:
        for r in np.nonzero(np.isin(old.col("person_id"), ids))[0].tolist():
            out.append((int(old.cols["person_id"][r]), int(old.cols["club_id"][r]), int(old.cols["assoc_id"][r]),
                        int(old.cols["years"][r]) * 365, True))
    return tuple(out)


def _from_history(w: World, person_rows: np.ndarray, org: int, aid: int, out: np.ndarray) -> None:
    """Training recorded in the simulation itself: enough time at the club or in the country makes him homegrown."""
    club, assoc = {}, {}
    for pid, at_org, at_assoc, days, _estimated in training_days(w, person_rows):
        if at_assoc == aid:
            assoc[pid] = assoc.get(pid, 0) + days
        if at_org == org:
            club[pid] = club.get(pid, 0) + days
    ids = w.tables["persons"].id[person_rows]
    for totals, level in ((assoc, HOMEGROWN_ASSOC), (club, HOMEGROWN_CLUB)):
        done = [p for p, d in totals.items() if d >= TRAINING_DAYS]
        if done:
            out[np.isin(ids, done)] = level


def homegrown_basis(w: World, person_row: int, club_row: int) -> str:
    """How sure the status is: ``recorded`` (registration periods prove it), ``estimated`` (academy on record or yearly
    credits of an older save) or ``unknown`` (no history: nothing is assumed to be confirmed)."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    org = int(ct.cols["org_id"][club_row]) or int(ct.id[club_row])
    aid = int(ct.cols["assoc_id"][club_row])
    stretches = training_days(w, np.array([person_row]))
    proved = max(sum(d for _p, o, _a, d, est in stretches if o == org and not est),
                 sum(d for _p, _o, a, d, est in stretches if a == aid and not est))
    if proved >= TRAINING_DAYS:
        return "recorded"
    if stretches or int(pt.cols["academy"][person_row]):
        return "estimated"
    return "unknown"


def sync_periods(w: World) -> None:
    """Every day: open a period for a young player who has arrived somewhere, close it for one who has left or grown past
    the age that counts. Reads nothing but where people are today."""
    pt, ct, t = w.tables["persons"], w.tables["clubs"], w.tables["regperiods"]
    today = w.calendar.today
    age = (today - pt.col("birth_day")) / 365.25
    club = pt.col("club_id")
    current = pt.cols["period"][:pt.n].astype(np.int64) - 1
    track = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (club != 0) & (age >= TRAIN_FROM) & (age < TRAIN_TO)
    open_rows = np.nonzero(current >= 0)[0]
    if len(open_rows):
        leaving = open_rows[~(track[open_rows] & (t.cols["team_id"][current[open_rows]] == club[open_rows]))]
        t.cols["end"][current[leaving]] = today
        pt.cols["period"][leaving] = 0
        current[leaving] = -1
    new = np.nonzero(track & (current < 0))[0]
    if not len(new):
        return
    from . import contracts
    cr = contracts.rows_of_clubs(w, club[new])
    new, cr = new[cr >= 0], cr[cr >= 0]
    if not len(new):
        return
    from .ids import Kind
    org = np.where(ct.cols["org_id"][cr] != 0, ct.cols["org_id"][cr], club[new])
    first = t.n
    t.append(w.ids.allocate_many(Kind.RECORD, len(new)), person_id=pt.id[new], club_id=org, team_id=club[new],
             assoc_id=ct.cols["assoc_id"][cr], start=np.full(len(new), today), end=np.zeros(len(new)),
             loan=(pt.cols["loan_from"][new] != 0).astype(np.int8))
    pt.cols["period"][new] = first + 1 + np.arange(len(new))


def passports(w: World, rows: np.ndarray) -> list:
    """Per player the set of association ids whose citizenship he holds: nationality plus every further one on record."""
    pt, cz = w.tables["persons"], w.tables["citizen"]
    out = [{int(a)} for a in pt.cols["nation_assoc"][rows].tolist()]
    if cz.n:
        ids = pt.id[rows]
        at = {int(p): i for i, p in enumerate(ids.tolist())}
        for k in np.nonzero(np.isin(cz.col("person_id"), ids))[0].tolist():
            out[at[int(cz.cols["person_id"][k])]].add(int(cz.cols["assoc_id"][k]))
    return out


def _facts(w: World, rows: np.ndarray, club_row: int, rule: dict) -> dict:
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    aid = int(ct.cols["assoc_id"][club_row])
    code = {int(i): c for i, c in zip(at.ids().tolist(), at.str_cols["code"])}
    nation = np.array([code.get(int(a), "") for a in pt.cols["nation_assoc"][rows]])
    age = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25
    fr = rule.get("foreigners")
    outside = group_members(w, fr["outside_group"]) if fr and fr.get("outside_group") else None
    # any passport counts: a Brazilian who also holds a Spanish one does not take a non-EU place in Spain
    held = passports(w, rows)
    local = {aid} if outside is None else {aid} | {i for i, c in code.items() if c in outside}
    foreign = np.array([not (h & local) for h in held], dtype=bool)
    hg = homegrown_level(w, rows, club_row)
    exempt_age = (rule.get("list") or {}).get("exempt_under_age") or 0
    return {"age": age, "foreign": foreign, "homegrown": hg, "exempt": age < exempt_age, "nation": nation}


def _counts_ok(rule: dict, listed: np.ndarray, facts: dict) -> bool:
    """Does this set of listed players (a boolean mask over the squad) satisfy the rule?"""
    lst = rule.get("list")
    pool = listed & ~facts["exempt"]
    if lst and lst.get("max") is not None and pool.sum() > lst["max"]:
        return False
    fr = rule.get("foreigners")
    if fr and int((listed & facts["foreign"]).sum()) > fr["max"]:
        return False
    return True


def build_list(w: World, rows: np.ndarray, club_row: int, rule: dict) -> np.ndarray:
    """Which of a club's players are on its list: the exempt ones always; the rest, best first, with the homegrown quota
    filled first and two goalkeepers kept, inside the list size and the foreigner limit. Returns a mask over ``rows``."""
    pt = w.tables["persons"]
    if not len(rows):
        return np.zeros(0, dtype=bool)
    f = _facts(w, rows, club_row, rule)
    order = np.argsort(-pt.cols["ability"][rows].astype(float), kind="stable")
    lst, fr, hg = rule.get("list"), rule.get("foreigners"), rule.get("homegrown")
    cap = (lst or {}).get("max")
    fcap = fr["max"] if fr else None
    chosen = np.zeros(len(rows), dtype=bool)
    chosen |= f["exempt"]
    n_pool, n_for = 0, int((chosen & f["foreign"]).sum())

    def take(i: int) -> bool:
        nonlocal n_pool, n_for
        if chosen[i]:
            return True
        if cap is not None and n_pool >= cap:
            return False
        if fcap is not None and f["foreign"][i] and n_for >= fcap:
            return False
        chosen[i] = True
        n_pool += 1
        n_for += int(f["foreign"][i])
        return True

    if hg:                                                    # the quota first: the best qualifying players
        need = hg["min"]
        good = f["homegrown"] != HOMEGROWN_NO
        club_need = hg.get("club_trained_min") or 0
        got_club = 0
        for i in order.tolist():
            if got_club >= club_need:
                break
            if f["homegrown"][i] == HOMEGROWN_CLUB and take(i):
                got_club += 1
        have = int((chosen & good & ~f["exempt"]).sum())
        for i in order.tolist():
            if have >= need:
                break
            if good[i] and not chosen[i] and take(i):
                have += 1
    keepers = [i for i in order.tolist() if pt.cols["position"][rows[i]] == 0]
    for i in keepers[:2]:
        take(i)
    for i in order.tolist():
        if cap is not None and n_pool >= cap:
            break
        take(i)
    return chosen


def refresh_club(w: World, club_row: int, squads: dict | None = None) -> None:
    """Rebuild one club's list (a signing, a window opening). Clubs and tiers without a rule have nobody unlisted."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    rule = _club_rule(w, club_row)
    cid = int(ct.id[club_row])
    if squads is None:
        from . import academy
        squads = academy._club_players(w)[1]
    rows = squads.get(cid, np.zeros(0, dtype=np.int64))
    if not len(rows):
        return
    if rule is None:
        if (pt.cols["unlisted"][rows] != 0).any():
            pt.cols["unlisted"][rows] = 0
            w.version += 1
        return
    on = build_list(w, rows, club_row, rule)
    new = (~on).astype(np.int8)
    if (pt.cols["unlisted"][rows] != new).any():
        pt.cols["unlisted"][rows] = new
        w.version += 1


def _club_rule(w: World, club_row: int, tier: int | None = None) -> dict | None:
    ct, at = w.tables["clubs"], w.tables["assocs"]
    if not ct.cols["comp_id"][club_row] or ct.cols["team_type"][club_row] != 0:
        return None
    aid = int(ct.cols["assoc_id"][club_row])
    if not at.has(aid):
        return None
    ar = at.row(aid)
    if tier is None:
        co = w.tables["comps"]
        tier = int(co.cols["tier"][co.row(int(ct.cols["comp_id"][club_row]))])
    return rule_for(w, at.str_cols["code"][ar], tier, season_of(w, ar))


def refresh_all(w: World, assoc_id: int | None = None) -> int:
    """Every club of an association (or of the world) rebuilds its list. Returns the number of clubs under a rule."""
    if not enabled(w):
        return 0
    from . import academy
    ct = w.tables["clubs"]
    squads = academy._club_players(w)[1]
    n = 0
    tier = _tier_of(w, np.arange(ct.n))
    cache: dict = {}
    for r in np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("comp_id") != 0))[0].tolist():
        if assoc_id is not None and int(ct.cols["assoc_id"][r]) != assoc_id:
            continue
        key = (int(ct.cols["assoc_id"][r]), int(tier[r]))
        if key not in cache:
            cache[key] = _club_rule(w, r, int(tier[r]))
        if cache[key] is not None or _any_unlisted(w, squads.get(int(ct.id[r]))):
            refresh_club(w, r, squads)
            n += cache[key] is not None
    return n


def _any_unlisted(w: World, rows) -> bool:
    return rows is not None and len(rows) > 0 and bool((w.tables["persons"].cols["unlisted"][rows] != 0).any())


# ----------------------------------------------------------------------------------------------- the market's question
def may_join(w: World, person_row: int, club_row: int, squads: dict) -> bool:
    """May this club register the player? The minors rule applies to everybody; a list rule asks whether he would be on the
    club's list afterwards (it may drop its weakest non-required player to make room)."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    aid = int(ct.cols["assoc_id"][club_row])
    nation = int(pt.cols["nation_assoc"][person_row])
    if not at.has(aid):
        return True
    age = (w.calendar.today - pt.cols["birth_day"][person_row]) / 365.25
    if age < snapshot(w)["minors_default"]["min_age"] and aid not in passports(w, np.array([person_row]))[0]:
        m = snapshot(w)["minors_default"]
        confed = lambda a: int(at.cols["confed_id"][at.row(a)]) if at.has(a) else 0  # noqa: E731
        code = w.tables["confeds"].str_cols["code"][w.tables["confeds"].row(confed(aid))]
        if age < m["exception_age"] or code != m["exception_confederation"] or confed(nation) != confed(aid):
            return False
    rule = _club_rule(w, club_row)
    if rule is None:
        return True
    cid = int(ct.id[club_row])
    rows = squads.get(cid, np.zeros(0, dtype=np.int64))
    if person_row in set(rows.tolist()):
        return True
    if not _permit_ok(w, person_row, club_row, rule):
        return False
    both = np.append(rows, person_row)
    on = build_list(w, both, club_row, rule)
    return bool(on[-1])


def _permit_ok(w: World, person_row: int, club_row: int, rule: dict) -> bool:
    """A player from outside the permit group must clear the division's bar (SYNTHETIC stand-in for real permit rules)."""
    pm = rule.get("permit")
    if not pm:
        return True
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    aid = int(ct.cols["assoc_id"][club_row])
    group = group_members(w, pm["group"])
    held = passports(w, np.array([person_row]))[0]
    if aid in held or any(at.has(a) and at.str_cols["code"][at.row(a)] in group for a in held):
        return True
    comp = int(ct.cols["comp_id"][club_row])
    peers = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    mates = np.nonzero(np.isin(pt.cols["club_id"][peers], ct.ids()[ct.cols["comp_id"][:ct.n] == comp]))[0]
    if not len(mates):
        return True
    bar = float(np.percentile(pt.cols["ability"][peers[mates]], pm["value"]))
    return float(pt.cols["ability"][person_row]) >= bar


def describe(w: World, assoc_code: str) -> dict:
    """What the data says about an association, for display: rules with their status; UNKNOWN stated plainly."""
    for e in snapshot(w)["entries"]:
        if e["code"] == assoc_code:
            return {"code": assoc_code, "status": e["status"], "source": e["source"], "checked": e["checked"], "rules": e["rules"],
                    "groups": {k: v["members"] for k, v in snapshot(w)["groups"].items()}}
    return {"code": assoc_code, "status": "UNKNOWN", "source": None, "checked": None, "rules": [],
            "note": "no reliable data: nothing is restricted and nothing is claimed"}
