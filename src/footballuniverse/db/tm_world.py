"""Transfermarkt live layer -> canonical Football Universe catalog (clubs, divisions, real squads).

Input = a PINNED SNAPSHOT of the live cache (``snapshot``: file list + sha256), never the files being written right now, so a
world build is reproducible and tests are not affected by the running importer. Rules (D-051):
* a division is created only from a COMPLETE participant list (``/competitions/{id}/clubs`` cached); a partial membership
  known from club profiles never becomes an invented table (the clubs are kept, without a division, with the reason);
* a Transfermarkt league equals an existing division when its clubs already in the world mostly sit in that division
  (shared clubs, never the name); then no second table is made;
* the tier is Transfermarkt's own ("Fourth Tier" = 4); a tier already filled by another source is shared only when
  Transfermarkt itself lists several leagues of that tier for the association (regional groups); a division needs the
  tier above it (no floating tiers);
* identity: club by Transfermarkt id, then Wikidata item; a club with neither already in the world is matched by
  association + normalised name only as the project's existing rule, recorded with method ``name+association`` and
  listed for review; persons by Transfermarkt id; a real person with the same normalised name AND birth date is not
  created twice (reported, never merged by name alone);
* players of the source are kept with their fields (birth date, nationalities, position, height, foot, contract, joined,
  signed from, market value when given - a market value is not a transfer fee); ability/potential are labelled estimates.

CLI:  python -m footballuniverse.db.tm_world snapshot | report
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from .. import progress
from . import tm_global
from .openfootball import core, is_reserve, norm, organisation

SOURCE = "transfermarkt"
LICENCE = "Transfermarkt data, owner-confirmed permission 2026-12-02 (non-commercial, attribution, no redistribution)"
ATTRIBUTION = "Data: Transfermarkt (transfermarkt.com)"
MIN_LEAGUE = 6
MIN_REAL = 11                 # a new club with fewer real players is topped up with labelled synthetic players
MIN_UPGRADE = 14              # an existing synthetic squad is replaced only by a real squad at least this large
_TIERS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
          "tenth": 10, "eleventh": 11, "twelfth": 12}
_TEAM_TYPE = [(re.compile(r"\bU-?23$|\bU23\b"), 3), (re.compile(r"\bU-?21$"), 4), (re.compile(r"\bU-?19$"), 5),
              (re.compile(r"\bU-?18$|\bU-?17$"), 6), (re.compile(r"\sB$|^Jong\s"), 2), (re.compile(r"\s(II|III|IV|2|3)$|-\d$"), 1)]


def tier_of(text: str | None) -> int | None:
    m = re.match(r"\s*(\w+)\s+tier", (text or "").lower())
    return _TIERS.get(m.group(1)) if m else None


def team_type(name: str) -> int:
    for rx, t in _TEAM_TYPE:
        if rx.search(name.strip()):
            return t
    return 7 if is_reserve(name) else 0


# ---------------------------------------------------------------------------------------------------- snapshots
def snapshot_dir() -> Path:
    return tm_global.live_dir().parent / "snapshots"


def make_snapshot(note: str = "") -> dict:
    """Freeze the current live cache: name -> sha256 of every answer file. Files keep being written by the importer; a world
    build reads only the files listed here and checks their hashes."""
    live = tm_global.live_dir()
    files = {}
    for f in sorted(live.glob("*.json")):
        files[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    d = snapshot_dir()
    d.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    data = {"created": time.strftime("%Y-%m-%dT%H:%M:%S"), "dir": str(live), "files": files, "note": note,
            "sha256_of_list": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()}
    for name in (f"snapshot_{stamp}.json", "latest.json"):
        tmp = d / (name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(d / name)
    return {"files": len(files), "created": data["created"], "sha256_of_list": data["sha256_of_list"]}


def load_snapshot() -> dict | None:
    """The pinned snapshot: FU_TM_SNAPSHOT = path of a snapshot file, or "off"; default snapshots/latest.json if present."""
    v = os.environ.get("FU_TM_SNAPSHOT", "")
    if v.lower() in ("off", "0", "none"):
        return None
    f = Path(v) if v else snapshot_dir() / "latest.json"
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


# words that say what kind of club it is, not which one
_LEGAL_WORDS = {"ca", "cd", "cf", "ec", "se", "sc", "sv", "fc", "afc", "sfc", "fk", "as", "s", "c", "de", "club", "clube", "atletico",
                "sociedade", "esportiva", "esporte", "associacao", "deportivo", "futebol", "futbol", "football"}


def loose_key(name: str) -> str:
    """Name without the words for the kind of club ("CA Boca Juniors" == "Boca Juniors"). Far too weak to match clubs on its
    own: used only for a league both sources describe, within one country, and only when it is unique on both sides."""
    toks = [t for t in norm(name).split() if t not in _LEGAL_WORDS]
    return " ".join(toks) or norm(name)


class Layer:
    """Parsed answers of one snapshot (files whose hash changed since the snapshot are skipped and counted)."""

    def __init__(self, snap: dict):
        self.snap = snap
        d = Path(snap["dir"])
        self.profiles, self.comp_lists, self.squads = {}, {}, {}
        self.changed = 0
        for i, (name, sha) in enumerate(snap["files"].items()):
            if i % 200 == 0:
                progress.step(i, len(snap["files"]))
            f = d / name
            try:
                raw = f.read_bytes()
            except OSError:
                self.changed += 1
                continue
            if hashlib.sha256(raw).hexdigest() != sha:
                self.changed += 1
                continue
            try:
                data = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            p = name[:-5].split("__")
            if len(p) >= 3 and p[0] == "clubs" and p[2] == "profile":
                self.profiles[p[1]] = data
            elif len(p) >= 3 and p[0] == "clubs" and p[2] == "players":
                self.squads[p[1]] = data.get("players") or []
            elif len(p) >= 3 and p[0] == "competitions" and p[2] == "clubs":
                self.comp_lists[p[1]] = data

    @classmethod
    def pinned(cls):
        s = load_snapshot()
        return cls(s) if s else None


# ---------------------------------------------------------------------------------------------------- import
class Report(dict):
    pass


_BIRTH_NOTE = {0: "dateOfBirth", 1: "ESTIMATED from age (day inside the age year chosen from the id)",
               2: "UNKNOWN: no date and no age in the source; placeholder age 24 (day chosen from the id)"}


def estimated_birth(today: int, age, ext_id: str) -> int:
    """Birth day for a player without a date of birth. Age N means a birth inside the year (today-(N+1)y, today-Ny]; the day
    inside that window comes from the provider id, so different people of the same age do not share one invented date
    (which would look like a same name + birth duplicate). Unknown age uses the placeholder 24 and is labelled as unknown."""
    n = int(age) if isinstance(age, int) else 24
    h = int(ext_id) if str(ext_id).isdigit() else sum(map(ord, str(ext_id)))
    return int(today - (n + 1) * 365.25) + 1 + h % 365


def import_into_catalog(world, cat, layer: Layer | None, crosswalk: dict | None = None) -> dict:
    from ..calendar import ymd_to_day
    from ..ids import Kind
    from . import wikidata
    from .importers import _assoc_lookup, _resolve_country
    from .realdata import _POS_GROUP, estimate_ability, estimate_potential
    from .registry import make_squad
    rep: dict = {"snapshot": None, "leagues": {}, "divisions_created": 0, "regional_groups": 0, "clubs_created": 0,
                 "clubs_created_without_division": 0, "clubs_matched_by_name_association": [], "real_players": 0,
                 "squads_real": 0, "squads_topped_up": 0, "squads_synthetic": 0, "synthetic_squads_upgraded": 0,
                 "players_already_in_world_by_tm_id": 0, "players_same_name_and_birth_skipped": [], "unplaced": [],
                 "equivalent_divisions": [], "formats": {}, "club_regions": {}, "org_links": [], "per_association": {},
                 "attribution": ATTRIBUTION, "files_changed_since_snapshot": 0}
    if layer is None:
        rep["snapshot"] = "none (no pinned snapshot or FU_TM_SNAPSHOT=off)"
        return rep
    rep["snapshot"] = {"created": layer.snap["created"], "files": len(layer.snap["files"]), "sha256_of_list": layer.snap["sha256_of_list"]}
    rep["files_changed_since_snapshot"] = layer.changed
    stamp = f"snapshot:{layer.snap['created']}"
    crosswalk = crosswalk if crosswalk is not None else tm_global.load_crosswalk()
    lookup = _assoc_lookup(cat)
    code_id = {c: i for i, c in cat.conn.execute("SELECT id, code FROM associations")}
    id_code = {i: c for c, i in code_id.items()}
    confed_of = {r[0]: r[1] for r in cat.conn.execute("SELECT a.code, c.code FROM associations a JOIN confederations c ON c.id = a.confed_id")}
    strength = {i: s for i, s in cat.conn.execute("SELECT id, strength FROM associations")}
    iso_by_tm, qid_by_tm = {}, {}
    for r in crosswalk["clubs"]["rows"]:
        if r.get("iso"):
            iso_by_tm.setdefault(r["tm"], set()).add(r["iso"])
        qid_by_tm.setdefault(r["tm"], set()).add(r["club"].rsplit("/", 1)[-1])
    tm_club = {e: i for e, i in cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='club'")}
    wd_club = {e: i for e, i in cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='wikidata' AND entity_type='club'")}
    has_tm = set(tm_club.values())
    club_info = {i: (a, c, n) for i, a, c, n in cat.conn.execute("SELECT id, assoc_id, competition_id, name FROM clubs")}
    by_name = {(a, core(n)): i for i, (a, c, n) in club_info.items()}
    comp_info = {i: (a, k, t) for i, a, k, t in cat.conn.execute("SELECT id, assoc_id, kind, tier FROM competitions")}
    have_tiers: dict = defaultdict(set)
    for i, (a, k, t) in comp_info.items():
        if k == "league" and a:
            have_tiers[a].add(t)
    tm_person = {e for (e,) in cat.conn.execute("SELECT external_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='person'")}
    name_birth = {(core(n), b) for n, b in cat.conn.execute("SELECT name, birth_day FROM persons WHERE role='player' AND origin NOT LIKE 'synthetic%'")}

    def canonical(tm: str):
        if tm in tm_club:
            return tm_club[tm]
        for q in qid_by_tm.get(tm, ()):
            if q in wd_club:
                return wd_club[q]
        return None

    # ---------- leagues of the snapshot
    leagues: dict = {}
    for cid, pr in layer.profiles.items():
        lg = pr.get("league") or {}
        if lg.get("id"):
            L = leagues.setdefault(lg["id"], {"id": lg["id"], "name": lg.get("name"), "tier_text": lg.get("tier"), "country": lg.get("countryName"),
                                             "members": set(), "complete": False, "names": {}})
            L["members"].add(cid)
            L["names"][cid] = pr.get("name")
    for lid, cl in layer.comp_lists.items():
        L = leagues.setdefault(lid, {"id": lid, "name": cl.get("name"), "tier_text": None, "country": None, "members": set(), "complete": False, "names": {}})
        L["name"] = L["name"] or cl.get("name")
        L["complete"] = True
        for c in cl.get("clubs") or []:
            L["members"].add(str(c["id"]))
            L["names"].setdefault(str(c["id"]), c.get("name"))

    def assoc_of(L) -> int | None:
        isos = Counter(i for c in L["members"] for i in iso_by_tm.get(c, ()) if len(iso_by_tm.get(c, ())) == 1)
        if isos:
            iso, n = isos.most_common(1)[0]
            if n * 2 > sum(isos.values()) and wikidata.ISO_TO_FIFA.get(iso) in code_id:
                return code_id[wikidata.ISO_TO_FIFA[iso]]
        if L["country"]:
            a = _resolve_country(L["country"], lookup)
            if a is not None:
                return a
        known = Counter(club_info[k][0] for k in (canonical(c) for c in L["members"]) if k in club_info)
        if known:
            a, n = known.most_common(1)[0]
            if n * 2 > sum(known.values()):
                return a                                       # association of the member clubs already in the world
        return None

    tm_tiers: dict = defaultdict(Counter)                   # (assoc, tier) -> number of TM leagues (regional structure evidence)
    for L in leagues.values():
        L["tier"] = tier_of(L["tier_text"])
        L["aid"] = assoc_of(L)
        if L["aid"] and L["tier"]:
            tm_tiers[L["aid"]][L["tier"]] += 1

    rng = world.rng.get("worldgen")
    today = world.calendar.today
    comp_rows, club_rows, persons, extras, cits, prov, refs = [], [], [], [], [], [], []
    per_assoc: dict = defaultdict(Counter)
    unresolved_nat: Counter = Counter()
    new_club_of: dict = {}                                   # tm id -> new internal club id

    def add_players(club_id: int, aid: int, tm: str, st: float, min_real: int) -> int:
        """Real squad rows; returns the number of real players added (persons already in the world are not added twice)."""
        n0 = len(persons)
        for p in layer.squads.get(tm, [])[:45]:
            pid_ext = str(p.get("id") or "")
            if not pid_ext or pid_ext in tm_person:
                rep["players_already_in_world_by_tm_id"] += 1
                continue
            dob = p.get("dateOfBirth") or ""
            est = 0
            if re.match(r"^\d{4}-\d{2}-\d{2}", dob):
                birth = ymd_to_day(int(dob[:4]), int(dob[5:7]), int(dob[8:10]))
            else:
                age_known = isinstance(p.get("age"), int)
                birth, est = estimated_birth(today, p.get("age") if age_known else None, pid_ext), (1 if age_known else 2)
            if not est and (core(p.get("name") or ""), birth) in name_birth:
                rep["players_same_name_and_birth_skipped"].append((pid_ext, p.get("name"), dob, tm))
                continue
            nats = []
            for nm in p.get("nationality") or []:
                a = _resolve_country(nm, lookup)
                if a is None:
                    unresolved_nat[nm] += 1
                elif a not in nats:
                    nats.append(a)
            pid = int(world.ids.allocate(Kind.PERSON))
            pos_detail = p.get("position") or ""
            pos = _POS_GROUP.get(pos_detail.lower(), "MID")
            agey = max(15, int((today - birth) / 365.25))
            mv = p.get("marketValue") if isinstance(p.get("marketValue"), (int, float)) else None
            ab = estimate_ability(mv or 0, agey, st, float(rng.normal(0, 6)))
            contract = p.get("contract") or ""
            persons.append((pid, p.get("name") or "?", birth, nats[0] if nats else aid, "player", pos, club_id, f"{SOURCE}:{stamp}"))
            extras.append((pid, mv, int(contract[:4]) if re.match(r"^\d{4}", contract) else None, p.get("height") if isinstance(p.get("height"), int) else None,
                           p.get("foot") or None, pos_detail or None, min(est, 1), ab, estimate_potential(ab, agey),
                           "transfermarkt squad: ability ESTIMATED (market value if given, else division strength); no match statistics"))
            for r, a in enumerate(nats):
                cits.append((pid, a, r))
            refs.append((SOURCE, "person", pid_ext, pid, "provider-id", 1.0))
            tm_person.add(pid_ext)
            name_birth.add((core(p.get("name") or ""), birth))
            facts = "; ".join(f"{k} {p[k]}" for k in ("joinedOn", "signedFrom", "contract") if p.get(k))
            prov.append((pid, "*", f"{SOURCE}:clubs/{tm}/players#{pid_ext}", stamp, LICENCE, 0.85 if not est else 0.6,
                         f"{ATTRIBUTION}; {facts or 'no contract facts'}; birth {_BIRTH_NOTE[est]}; "
                         f"{'market value as listed (not a transfer fee)' if mv else 'no market value in this answer'}; ability ESTIMATED"))
        n_real = len(persons) - n0
        if 0 < n_real < min_real:
            need = min_real + 5 - n_real
            from .generator import _names
            for j, nm in enumerate(_names(rng, need, ())):
                pid = int(world.ids.allocate(Kind.PERSON))
                agey = int(min(36, max(17, rng.normal(25, 4))))
                persons.append((pid, nm, int(today - (agey + 0.5) * 365.25), aid, "player", ("GK", "DEF", "MID", "FWD")[j % 4], club_id, "synthetic:squad-topup"))
                prov.append((pid, "*", "synthetic:squad-topup", stamp, "generated-internal", 1.0, "fills an incomplete Transfermarkt squad"))
            rep["squads_topped_up"] += 1
        return n_real

    def new_club(tm: str, name: str, aid: int, comp: int | None, tier: int | None, rank: int, n: int, why: str) -> int | None:
        if (aid, core(name)) in by_name:                       # a club of that name exists (another id): never a second one
            rep.setdefault("same_name_existing_not_created", []).append((tm, name, by_name[(aid, core(name))]))
            return None
        k = int(world.ids.allocate(Kind.CLUB))
        by_name[(aid, core(name))] = k
        st = strength.get(aid, 40) - 9 * ((tier or 4) - 1)
        rep_val = int(round(max(5.0, min(85.0, st + 4 - 8 * rank / max(1, n - 1)))))
        club_rows.append((k, aid, comp, name, rep_val, f"{SOURCE}:{stamp}"))
        refs.append((SOURCE, "club", tm, k, "provider-id", 1.0))
        qs = qid_by_tm.get(tm, set())
        if len(qs) == 1 and next(iter(qs)) not in wd_club:
            refs.append(("wikidata", "club", next(iter(qs)), k, "wikidata:P7223", 0.95))
            wd_club[next(iter(qs))] = k
        prov.append((k, "*", f"{SOURCE}:clubs/{tm}", stamp, LICENCE, 0.85, f"{ATTRIBUTION}; {why}; reputation = labelled spread, not a rating"))
        tm_club[tm] = k
        has_tm.add(k)                                          # a club linked to one TM id is never name-matched to another
        new_club_of[tm] = k
        real = add_players(k, aid, tm, st, MIN_REAL)
        if real:
            rep["squads_real"] += 1
            rep["real_players"] += real
        else:
            make_squad(world, rng, k, aid, aid, today, persons, prov, "synthetic:transfermarkt-club-squad", "real club (Transfermarkt), squad not fetched yet: synthetic squad")
            rep["squads_synthetic"] += 1                     # make_squad adds its own (synthetic) manager
        if real:
            from .wikidata import make_squad_manager_name
            mid = int(world.ids.allocate(Kind.PERSON))
            persons.append((mid, make_squad_manager_name(rng), int(today - 48 * 365), aid, "staff", "manager", k, "synthetic:manager"))
            prov.append((mid, "*", "synthetic:manager", stamp, "generated-internal", 1.0, "no real manager data"))
        per_assoc[aid]["clubs_created"] += 1
        per_assoc[aid]["real_players"] += real
        return k

    # ---------- decide every league (tier order inside each association, so the tier above exists first)
    order = sorted(leagues.values(), key=lambda L: (L["aid"] or 0, L["tier"] or 99, L["id"]))
    claimed = {i for (i,) in cat.conn.execute("SELECT internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='competition'")}
    for L in order:
        lid, aid, tier = L["id"], L["aid"], L["tier"]
        info = {"name": L["name"], "tier": tier, "tier_text": L["tier_text"], "assoc": id_code.get(aid), "members_known": len(L["members"]),
                "complete_list": L["complete"]}
        rep["leagues"][lid] = info
        if aid is None:
            info["status"] = (f"unplaced: country '{L['country']}' not mapped to an association" if L.get("country") else
                              "unplaced: no single country (international / confederation competition or country unknown)")
            rep["unplaced"].append((lid, L["name"], info["status"]))
            continue
        for c in sorted(L["members"]):
            nm = L["names"].get(c)
            if canonical(c) is None and nm:
                k = by_name.get((aid, core(nm)))
                if k is not None and k not in has_tm:          # the project rule (association + normalised name), reviewed
                    refs.append((SOURCE, "club", c, k, "name+association", 0.7))
                    tm_club[c] = k
                    has_tm.add(k)
                    rep["clubs_matched_by_name_association"].append((c, nm, k))
        in_world = {c: canonical(c) for c in L["members"]}
        placed = Counter(club_info[k][1] for k in in_world.values() if k in club_info and club_info[k][1])
        if placed:
            comp, n = placed.most_common(1)[0]
            ci = comp_info.get(comp, (None, None, None))
            same_tier = tier is None or ci[2] == tier                # promoted/relegated clubs are shared across tiers: not the same league
            if ci[1] == "league" and same_tier and n * 2 >= sum(placed.values()) and n >= (max(1, len(L["members"]) // 2) if tier is None else min(3, max(1, len(L["members"]) // 2))):
                info["status"] = f"equivalent to existing division {comp} ({n} shared clubs)"
                if comp not in claimed:                              # one TM id per division (Apertura/Clausura: the first is linked)
                    refs.append((SOURCE, "competition", lid, comp, f"shared-clubs:{n}", 0.9))
                    claimed.add(comp)
                rep["equivalent_divisions"].append((lid, L["name"], comp, n))
                # the same league written two ways: a member still unmatched and a league club of the country still without
                # a Transfermarkt id are one club when their names agree apart from the words for the kind of club. Any
                # division of the country: the two sources may be a season apart, with a promotion in between
                here: dict = defaultdict(list)
                for k, (a, c_, n_) in club_info.items():
                    if a == aid and c_ and k not in has_tm:
                        here[loose_key(n_)].append(k)
                missing: dict = defaultdict(list)
                for c in sorted(L["members"]):
                    if in_world[c] is None and L["names"].get(c):
                        missing[loose_key(L["names"][c])].append(c)
                for key_, theirs in sorted(missing.items()):
                    if len(theirs) == 1 and len(here.get(key_, ())) == 1:
                        c, k = theirs[0], here[key_][0]
                        refs.append((SOURCE, "club", c, k, "name+league country", 0.7))
                        tm_club[c] = in_world[c] = k
                        has_tm.add(k)
                        rep["clubs_matched_by_name_association"].append((c, L["names"][c], k))
                why_new = f"member of {L['name']} ({lid}); that league is already simulated from another source: club kept without a division"
                for rank, c in enumerate(sorted(L["members"])):
                    if in_world[c] is None and c in layer.squads and len(layer.squads[c]) >= MIN_REAL:
                        new_club(c, L["names"].get(c) or c, aid, None, tier, rank, len(L["members"]), why_new)
                continue
        new = [c for c in sorted(L["members"]) if in_world[c] is None and (aid, core(L["names"].get(c) or c)) not in by_name]
        reason = None
        if tier is None:
            reason = f"not a tiered national league per Transfermarkt ({L['tier_text'] or 'tier unknown'})"
        elif not L["complete"]:
            reason = "participant list not fetched yet (only clubs known from their profiles): no partial table is invented"
        elif len(new) < MIN_LEAGUE:
            reason = f"only {len(new)} of {len(L['members'])} clubs are new to the world"
        elif tier > 1 and (tier - 1) not in have_tiers[aid]:
            reason = f"tier {tier - 1} above it is not in the world (no floating tier)"
        elif tier in have_tiers[aid] and tm_tiers[aid][tier] < 2:
            reason = f"tier {tier} already has a division from another source and Transfermarkt lists one league of that tier (no shared clubs: conflicting sources, nothing guessed)"
        groups = None if reason else wikidata._groups_that_fit(id_code[aid], confed_of.get(id_code[aid], "UEFA"), len(new), today)
        regional = bool(tier and tm_tiers[aid][tier] > 1)
        if not reason and groups is None:
            reason = f"{len(new)} clubs do not fit the season calendar"
        if not reason and regional and groups > 1:
            reason = "regional group too large for one table in the season window"
        comp = None
        if reason:
            info["status"] = "unplaced: " + reason
            rep["unplaced"].append((lid, L["name"], reason))
        else:
            comp = int(world.ids.allocate(Kind.COMPETITION))
            comp_rows.append((comp, aid, None, L["name"] or lid, "league", tier, float(max(1.0, strength.get(aid, 40) - 9 * (tier - 1))), f"{SOURCE}:{stamp}"))
            prov.append((comp, "*", f"{SOURCE}:competitions/{lid}", stamp, LICENCE, 0.85,
                         f"{ATTRIBUTION}; participants of season {layer.comp_lists[lid].get('seasonId')}; tier from Transfermarkt ({L['tier_text']}); game format NOT from this source"))
            refs.append((SOURCE, "competition", lid, comp, "provider-id", 1.0))
            have_tiers[aid].add(tier)
            comp_info[comp] = (aid, "league", tier)
            rep["divisions_created"] += 1
            per_assoc[aid]["divisions_created"] += 1
            info["status"] = f"simulated (division {comp})"
            if regional:
                rep["regional_groups"] += 1
                rep["club_regions"][comp] = tm_tiers[aid][tier]
            if groups > 1:
                rep["formats"][comp] = {"key": f"synthetic:groups-{groups}:{comp}", "status": "SYNTHETIC",
                                        "origin": f"format UNKNOWN: {len(new)} participants (Transfermarkt {lid}) do not fit one double round robin; engine splits them into {groups} groups (labelled assumption)",
                                        "stages": [{"id": "groups", "type": "league", "legs": 2, "groups": groups}]}
        if comp is not None or L["complete"]:
            why = f"participant of {L['name']} ({lid}, {L['tier_text']})" + ("" if comp else f"; no division: {reason}")
            for rank, c in enumerate(new):
                if comp is None and not (c in layer.squads and len(layer.squads[c]) >= MIN_REAL):
                    continue                                   # an unplaced club enters only with a real squad
                new_club(c, L["names"].get(c) or c, aid, comp, tier, rank, len(new), why)
        else:                                                  # profiles only: clubs with a real squad enter without a division
            for rank, c in enumerate(new):
                if c in layer.squads and len(layer.squads[c]) >= MIN_REAL:
                    new_club(c, L["names"].get(c) or c, aid, None, tier, rank, len(new), f"club of {L['name']} ({lid}); no division: {reason}")
    rep["clubs_created"] = len(club_rows)
    rep["clubs_created_without_division"] = sum(1 for r in club_rows if r[2] is None)

    # ---------- real squads for clubs already in the world that only have a labelled synthetic squad
    syn = cat.conn.execute("SELECT DISTINCT club_id FROM persons WHERE role='player' AND origin LIKE 'synthetic:%club-squad'").fetchall()
    syn_clubs = {r[0] for r in syn}
    real_any = {r[0] for r in cat.conn.execute("SELECT DISTINCT club_id FROM persons WHERE role='player' AND origin NOT LIKE 'synthetic%'")}
    inv = {k: t for t, k in tm_club.items() if k in club_info}
    for k in sorted(syn_clubs - real_any):
        t = inv.get(k)
        if not t or t not in layer.squads or len([p for p in layer.squads[t] if str(p.get("id")) not in tm_person]) < MIN_UPGRADE:
            continue
        aid, comp, _ = club_info[k]
        tier = comp_info.get(comp, (None, None, 4))[2] if comp else 4
        old = [r[0] for r in cat.conn.execute("SELECT id FROM persons WHERE club_id=? AND role='player' AND origin LIKE 'synthetic:%club-squad'", (k,))]
        n = add_players(k, aid, t, strength.get(aid, 40) - 9 * ((tier or 4) - 1), MIN_UPGRADE)
        if n >= MIN_UPGRADE:
            cat.conn.executemany("DELETE FROM persons WHERE id=?", [(i,) for i in old])
            cat.conn.executemany("DELETE FROM provenance WHERE entity_id=?", [(i,) for i in old])
            rep["synthetic_squads_upgraded"] += 1
            rep["real_players"] += n
            per_assoc[aid]["synthetic_squads_upgraded"] += 1
            per_assoc[aid]["real_players"] += n
    # organisation links of reserve / youth teams created here (first team = same association, same organisation name)
    first = {(a, core(n)): i for i, (a, c, n) in club_info.items() if team_type(n) == 0}
    for row in club_rows:
        k, aid, _, name = row[0], row[1], row[2], row[3]
        if team_type(name) == 0:
            first.setdefault((aid, core(name)), k)
    for row in club_rows:
        k, aid, name = row[0], row[1], row[3]
        tt = team_type(name)
        if tt:
            org = first.get((aid, core(organisation(name))))
            if org and org != k:
                rep["org_links"].append((k, org, tt))
    cat.insert_competitions(comp_rows)
    cat.insert_clubs(club_rows)
    cat.insert_persons(persons)
    cat.insert_person_extra(extras)
    cat.insert_citizenships(cits)
    with cat.conn:                                         # a re-import of the same snapshot adds nothing twice
        cat.conn.executemany("INSERT OR IGNORE INTO external_refs VALUES (?,?,?,?,?,?)", refs)
    cat.insert_provenance(prov)
    rep["nationality_names_unresolved"] = dict(unresolved_nat.most_common(60))
    rep["per_association"] = {id_code.get(a, str(a)): dict(c) for a, c in sorted(per_assoc.items())}
    rep["players_same_name_and_birth_skipped"] = rep["players_same_name_and_birth_skipped"][:300]
    return rep


def write_priority_targets(cat) -> dict:
    """For the importer: Transfermarkt ids of world clubs that still have a synthetic squad, and the associations whose clubs
    already have real players (their profiles can wait)."""
    rows = cat.conn.execute("SELECT r.external_id FROM external_refs r WHERE r.provider='transfermarkt' AND r.entity_type='club' AND "
                            "EXISTS (SELECT 1 FROM persons p WHERE p.club_id = r.internal_id AND p.role='player' AND p.origin LIKE 'synthetic%') AND "
                            "NOT EXISTS (SELECT 1 FROM persons p WHERE p.club_id = r.internal_id AND p.role='player' AND p.origin NOT LIKE 'synthetic%')").fetchall()
    codes = [c for (c,) in cat.conn.execute("SELECT DISTINCT a.code FROM persons p JOIN clubs c ON c.id = p.club_id JOIN associations a ON a.id = c.assoc_id "
                                            "WHERE p.role='player' AND p.origin NOT LIKE 'synthetic%'")]
    have = set(codes)
    search = {c: n for c, n in cat.conn.execute("SELECT code, name FROM associations") if c not in have and n}
    data = {"written": time.strftime("%Y-%m-%dT%H:%M:%S"), "squads": sorted(r[0] for r in rows), "codes_with_real_players": sorted(codes),
            "search_names": search}                                  # associations without real players: search their competitions
    f = tm_global.priority_targets_path()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(f)
    return {"squads": len(data["squads"]), "codes_with_real_players": len(codes), "search_names": len(search)}


def apply_world_extras(w, rep: dict) -> None:
    """Labelled formats of grouped divisions, regions of parallel regional divisions, organisation links of reserve teams."""
    from .. import stages
    for cid, spec in (rep.get("formats") or {}).items():
        if w.tables["comps"].has(int(cid)):
            stages.assign(w, int(cid), spec)
    cl = w.tables["clubs"]
    regions: dict = defaultdict(int)
    for comp in sorted(rep.get("club_regions") or {}):      # regional parallel divisions: region index per division of one tier
        rows = [r for r in range(cl.n) if int(cl.cols["comp_id"][r]) == int(comp)]
        if rows:
            regions[comp] = len(regions) + 1
            for r in rows:
                cl.cols["region"][r] = regions[comp]
    for k, org, tt in rep.get("org_links") or []:
        if cl.has(int(k)) and cl.has(int(org)):
            r = cl.row(int(k))
            cl.cols["org_id"][r] = int(org)
            cl.cols["team_type"][r] = int(tt)
    w.version += 1


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    cmd = a[0] if a else "report"
    if cmd == "snapshot":
        print(json.dumps(make_snapshot(" ".join(a[1:])), indent=1))
        return 0
    if cmd == "report":
        lay = Layer.pinned()
        if lay is None:
            print("no pinned snapshot")
            return 1
        print(json.dumps({"files": len(lay.snap["files"]), "profiles": len(lay.profiles), "competition_lists": len(lay.comp_lists),
                          "squads": len(lay.squads), "players": sum(len(v) for v in lay.squads.values()), "changed": lay.changed}, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
