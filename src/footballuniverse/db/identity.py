"""Source-independent player identity resolution (any statistics provider -> catalog persons).

Rules: a link needs the SAME KNOWN BIRTH DATE, a compatible name and, except for a full-name match, corroborating facts
(nationality, height, foot, position). Names are never enough on their own. One catalog person gets at most one id of a
source; ambiguous or contested cases stay candidates for review.
"""
from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

_TRANSLIT = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "Æ": "Ae",
                           "œ": "oe", "ı": "i", "þ": "th", "ð": "d"})


def tokens(name: str) -> tuple:
    s = unicodedata.normalize("NFKD", (name or "").translate(_TRANSLIT)).encode("ascii", "ignore").decode().lower()
    return tuple("".join(c if c.isalnum() else " " for c in s).split())


@dataclass(frozen=True)
class SourcePerson:
    external_id: str
    names: tuple                       # every spelling the source has: short name, full legal name ...
    birth_day: int                     # 0 = unknown: never linked
    nations: tuple = ()                # normalised country names
    height: int = 0
    foot: str = ""
    position: str = ""                 # GK / DEF / MID / FWD


@dataclass(frozen=True)
class Person:
    internal_id: int
    name: str
    birth_day: int
    nations: tuple = ()
    height: int = 0
    foot: str = ""
    position: str = ""


@dataclass
class Link:
    external_id: str
    internal_id: int
    confidence: str                    # "high" | "medium"
    name_level: int
    corroboration: tuple


@dataclass
class Resolution:
    links: list = field(default_factory=list)
    candidates: list = field(default_factory=list)     # (external_id, [internal ids], reason)
    unmatched: list = field(default_factory=list)


def name_level(source_names: tuple, name: str) -> int:
    """3 = same full name; 2 = all parts of the catalog name are in the source's names, or surname + first initial;
    1 = one shared name part only (single-name players, shared surnames); 0 = nothing in common."""
    c = set(tokens(name))
    if not c:
        return 0
    variants = [tokens(n) for n in source_names if n]
    full = {t for v in variants for t in v}
    if any(set(v) == c for v in variants) and len(c) > 1:
        return 3
    if len(c) > 1 and c <= full:
        return 2
    cand = tokens(name)
    for v in variants:
        if len(v) > 1 and len(v[0]) == 1 and len(cand) > 1 and v[-1] == cand[-1] and cand[0].startswith(v[0]):
            return 2
    return 1 if c & {t for t in full if len(t) > 2} else 0


def corroborate(s: SourcePerson, p: Person) -> tuple:
    out = []
    if s.nations and p.nations and set(s.nations) & set(p.nations):
        out.append("nationality")
    if s.height and p.height and abs(s.height - p.height) <= 3:
        out.append("height")
    if s.foot and p.foot and s.foot == p.foot:
        out.append("foot")
    if s.position and p.position and s.position == p.position:
        out.append("position")
    return tuple(out)


def _verdict(level: int, corr: tuple) -> str | None:
    if level >= 2 and ("nationality" in corr or len(corr) >= 2):
        return "high"
    if level == 3 or (level == 2 and corr):
        return "medium"
    if level == 1 and "nationality" in corr and len(corr) >= 3:
        return "medium"
    return None


def resolve(sources: list, persons: list) -> Resolution:
    by_birth: dict = defaultdict(list)
    for p in persons:
        if p.birth_day:
            by_birth[p.birth_day].append(p)
    res = Resolution()
    claims: dict = defaultdict(list)
    for s in sources:
        scored = []
        for p in by_birth.get(s.birth_day, []) if s.birth_day else []:
            level = name_level(s.names, p.name)
            if level:
                corr = corroborate(s, p)
                scored.append((_verdict(level, corr), level, corr, p))
        good = [x for x in scored if x[0]]
        if len(good) > 1:                                   # keep a clearly better one only
            good.sort(key=lambda x: (-x[1], -len(x[2])))
            if (good[0][1], len(good[0][2])) == (good[1][1], len(good[1][2])):
                res.candidates.append((s.external_id, [x[3].internal_id for x in good], "several equal matches"))
                continue
        if good:
            v, level, corr, p = good[0]
            claims[p.internal_id].append(Link(s.external_id, p.internal_id, v, level, corr))
        elif scored:
            res.candidates.append((s.external_id, [x[3].internal_id for x in scored], "birth date and a weak name only"))
        else:
            res.unmatched.append(s.external_id)
    for iid, links in claims.items():
        if len(links) == 1:
            res.links.append(links[0])
        else:
            for ln in links:
                res.candidates.append((ln.external_id, [iid], "two source records claim one person"))
    res.links.sort(key=lambda x: x.internal_id)
    return res


ADJACENT = {("DEF", "MID"), ("MID", "DEF"), ("MID", "FWD"), ("FWD", "MID")}


def resolve_undated(sources: list, persons: list, seen_on: dict) -> Resolution:
    """For a source WITHOUT birth dates (nationality and position known). A link needs a full name (two or more parts that
    all appear in the source's names), a shared nationality, a compatible position, a plausible age on the day the player
    was seen (``seen_on`` {external id: day}) and exactly one such person in the whole catalog. Always "medium"."""
    index: dict = defaultdict(list)
    for p in persons:
        parts = tokens(p.name)
        if len(parts) > 1:
            index[parts[-1]].append((p, set(parts)))
    res = Resolution()
    claims: dict = defaultdict(list)
    for s in sources:
        names = [tokens(n) for n in s.names if n]
        words = {t for v in names for t in v}
        day = seen_on.get(s.external_id, 0)
        found = {}
        for t in sorted(words):
            for p, parts in index.get(t, ()):
                if (parts <= words and set(p.nations) & set(s.nations)
                        and (p.position == s.position or (p.position, s.position) in ADJACENT)
                        and (not day or not p.birth_day or 15 * 365 <= day - p.birth_day <= 43 * 365)):
                    found[p.internal_id] = (3 if any(set(v) == parts for v in names) else 2, p)
        exact = {k: v for k, v in found.items() if v[0] == 3}
        pick = exact or found
        if len(pick) == 1:
            iid, (level, p) = next(iter(pick.items()))
            claims[iid].append(Link(s.external_id, iid, "medium", level, ("nationality", "position", "age", "unique")))
        elif pick:
            res.candidates.append((s.external_id, sorted(pick), "several people fit"))
        else:
            res.unmatched.append(s.external_id)
    for iid, links in claims.items():
        if len(links) == 1:
            res.links.append(links[0])
        else:
            res.candidates.extend((ln.external_id, [iid], "two source records claim one person") for ln in links)
    res.links.sort(key=lambda x: x.internal_id)
    return res
