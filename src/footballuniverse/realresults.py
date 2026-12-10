"""Real league fixtures and results for the part of a season that is over when a world starts (``preplay``).

Source: the local OpenFootball clones (public domain). A league is replayed from real data only when the file holds a
complete fixture list for the season (every pairing, dated) and every team in it can be matched to exactly one club of that
division; otherwise the league is simulated and listed as unmatched. Results dated on or after the world's start date are
never used. Only scores are known: such matches have no line-ups or player statistics."""
from __future__ import annotations

import datetime as _dt
from functools import lru_cache

from .db import openfootball as of

# words that are club-type affixes or fillers in either data source: never enough on their own to identify a club
_FILLER = {"ac", "ad", "af", "afc", "ca", "cd", "cf", "clube", "club", "cr", "de", "do", "da", "ec", "fbc", "fbpa", "fc", "fk",
           "fr", "if", "sa", "sad", "saf", "sbv", "sc", "se", "sk", "sp", "sv", "esporte", "futebol", "sport", "sports",
           "football", "calcio", "sociedade", "esportiva", "regatas", "associacao", "atletico", "athletic", "the"}


@lru_cache(maxsize=4)
def _seasons(root: str) -> dict:
    """{(association code, tier, start year): Season} for league files that list dated fixtures."""
    by = of._assoc_codes()
    out: dict = {}
    for s in of.scan(root):
        if s.kind != "league" or s.start_year < 2025 or s.group_stages:
            continue
        code = of.resolve_code(s.country, by)
        if code is None:
            continue
        cur = out.get((code, s.tier, s.start_year))
        if cur is None or len(s.fixtures) + len(s.matches) > len(cur.fixtures) + len(cur.matches):
            out[(code, s.tier, s.start_year)] = s
    return out


def _lookup(code: str, tier: int, year: int):
    root = of.default_root()
    return _seasons(str(root)).get((code, tier, year)) if of.available(root) else None


def _day(iso: str) -> int:
    return _dt.date.fromisoformat(iso).toordinal()


def first_day(w, code: str, year: int):
    """First day of the real top division's season, or None. Only worlds built from real data use real calendars."""
    if w.meta.get("data_origin") not in ("real", "hybrid"):
        return None
    s = _lookup(code, 1, year)
    if s is None:
        return None
    days = [_day(m[0]) for m in s.matches if m[0]] + [_day(f[0]) for f in s.fixtures if f[0]]
    return min(days) if days else None


def _tokens(name: str) -> set:
    return {t for t in of.norm(name).split() if t not in _FILLER and not t.isdigit()}


def match_teams(teams: list, clubs: dict) -> dict | None:
    """``{team name in the file: club id}`` or None unless every team gets exactly one club and every club one team.
    ``clubs``: {club id: name}. Exact name first, then the clearly best shared words; ties are never guessed."""
    if len(teams) != len(clubs):
        return None
    out, free = {}, dict(clubs)
    for t in teams:
        hit = [c for c, n in free.items() if of.core(n) == of.core(t)]
        if len(hit) == 1:
            out[t] = hit[0]
            del free[hit[0]]
    left = [t for t in teams if t not in out]
    while left:
        best = None
        for t in left:
            a = _tokens(t)
            scores = []
            for c, n in free.items():
                b = _tokens(n)
                shared = sum(1 for x in a if any(x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x))) for y in b))
                if shared:
                    scores.append((shared / max(len(a), len(b), 1), c))
            scores.sort(reverse=True)
            if scores and (len(scores) == 1 or scores[0][0] > scores[1][0]):
                if best is None or scores[0][0] > best[0]:
                    best = (scores[0][0], t, scores[0][1])
        if best is None:
            return None
        _, t, c = best
        out[t] = c
        left.remove(t)
        del free[c]
    return out


def apply(w, rt, comp_id: int, season: int) -> None:
    """Called while a season in progress is being set up, right after its league matches were scheduled: move them to the real
    dates and remember the real scores of those played before the world's start."""
    state = w.meta.get("preplay")
    if state is None or w.meta.get("data_origin") not in ("real", "hybrid"):
        return
    ct, at, cl, mt = w.tables["comps"], w.tables["assocs"], w.tables["clubs"], w.tables["matches"]
    cr = ct.row(comp_id)
    aid = int(ct.cols["assoc_id"][cr])
    code = at.str_cols["code"][at.row(aid)]
    s = _lookup(code, int(ct.cols["tier"][cr]), season)
    if s is None:
        return
    label = f"{code}: {ct.str_cols['name'][cr]} {s.label}"
    rows = ((mt.col("comp_id") == comp_id) & (mt.col("season") == season) & (mt.col("tie") == 0)).nonzero()[0].tolist()
    members = sorted({int(mt.cols["home"][r]) for r in rows})
    ids = match_teams(s.teams, {c: cl.str_cols["name"][cl.row(c)] for c in members})
    if ids is None:
        state["unmatched"].append(f"{label}: team names do not match the clubs of the division")
        return
    real: dict = {}
    for d, h, a, hg, ag in s.matches:
        if d and h in ids and a in ids:
            real[(ids[h], ids[a])] = (_day(d), hg, ag)
    for d, h, a in s.fixtures:
        if d and h in ids and a in ids:
            real.setdefault((ids[h], ids[a]), (_day(d), None, None))
    pairs = [(int(mt.cols["home"][r]), int(mt.cols["away"][r])) for r in rows]
    if len(set(pairs)) != len(pairs) or any(p not in real for p in pairs):
        state["unmatched"].append(f"{label}: the file has no complete fixture list for this format")
        return
    today = w.calendar.today
    cutoff = state["until"]
    used = 0
    # every booking is taken out before any match gets its new date: a club's booking of a day is not counted, so releasing
    # one match after another had already moved onto that day would free it for a cup tie
    for r in rows:
        rt.unbook(r)
    for r, p in zip(rows, pairs):
        day, hg, ag = real[p]
        known = hg is not None and day < cutoff
        if not known and day < cutoff:
            day = cutoff                       # due before the start but no result in the data: still to be played
        day = max(day, today)
        rt.move_match(r, day)
        if known:
            state["scores"][str(int(mt.id[r]))] = [hg, ag]
            used += 1
    state["competitions"].append({"competition": label, "results": used, "source": of.SOURCE})
