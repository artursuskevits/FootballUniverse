"""Real first-team squads from Wikipedia squad templates + biographical facts from Wikidata (free sources, measured).

Why this exists (measured 2026-12-03, see docs/PLAYER_SOURCES_PROBE_2026-12.md): Wikidata's open-ended P54 ("member of sports team")
statements are NOT a squad list (against the legacy Transfermarkt squads of three leagues: precision 8-53 %, recall 5-39 %), but
Wikidata is an excellent *identity* source (birth date, citizenship, TM id for 95-100 % of known players of NED/SWE). Wikipedia club
articles carry a maintained squad template; against the same legacy squads it gave ~53 % recall / ~46 % precision (loanees, youth
and snapshot dates differ), i.e. a real but imperfect squad. So: squads = Wikipedia template, facts = Wikidata, both labelled.

* the article revision IN FORCE AT THE WORLD START DATE is used (not today's), so squads match the world's date;
* players out on loan are not part of the squad (they are registered elsewhere); the revision id, article URL, retrieval date and
  licence (CC BY-SA 4.0, attribution = the article URL) are kept per club; data stay local (data/ is git-ignored, not redistributed);
* a player is real only if he appears in the template; ability/potential are ESTIMATES (no market value exists for them);
  a missing birth date is estimated and flagged (origin 2), never silently invented;
* polite access: generic User-Agent, >= 1.2 s between Wikipedia requests, >= 3 s between SPARQL requests, everything cached.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
from pathlib import Path

from .wikidata import ENDPOINT, ISO_TO_FIFA, USER_AGENT

LICENCE = "CC BY-SA 4.0 (Wikipedia text) + CC0 (Wikidata facts)"
API = "https://en.wikipedia.org/w/api.php"
_last = {"wp": 0.0, "wd": 0.0}
_POS = {"GK": "GK", "DF": "DEF", "DEF": "DEF", "CB": "DEF", "LB": "DEF", "RB": "DEF", "MF": "MID", "MID": "MID", "CM": "MID", "DM": "MID", "AM": "MID",
        "FW": "FWD", "FWD": "FWD", "ST": "FWD", "CF": "FWD", "LW": "FWD", "RW": "FWD"}


class SourceUnavailable(RuntimeError):
    pass


def default_dir() -> Path:
    return Path(os.environ.get("FU_WIKIPEDIA") or Path(__file__).resolve().parents[3] / "data" / "wikipedia")


# ------------------------------------------------------------------------------------------------ polite fetching (cached)
def _curl(url: str, data: str | None = None, headers=()) -> str:
    """One request through the shared FDS limiter (db/net.py). A refusal (403/429/503/CAPTCHA) raises net.AccessRefused, which callers
    do NOT catch: the build stops and the source cools down. A transient failure returns "" so the caller's polite back-off applies."""
    from . import net
    form = None
    if data is not None:
        k, _, v = data.partition("=")
        form = {k: v}
    hdr = dict(h.split(": ", 1) for h in headers)
    try:
        return net.fetch("wikidata" if url == ENDPOINT else "wikipedia", url, form=form, headers=hdr, user_agent=USER_AGENT)
    except net.Transient:
        return ""


def _wait(kind: str, gap: float) -> None:
    """Spacing between requests is enforced by the shared limiter (net.MIN_INTERVAL); kept for the call sites' readability."""
    return None


def sparql(query: str, cache: Path) -> list:
    key = hashlib.sha256(query.encode()).hexdigest()[:24]
    f = cache / "sparql" / f"{key}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    f.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        _wait("wd", 3.0 * (attempt + 1))
        body = _curl(ENDPOINT, "query=" + query, ["Accept: application/sparql-results+json"])
        _last["wd"] = time.time()
        try:
            rows = [{k: v["value"] for k, v in r.items()} for r in json.loads(body)["results"]["bindings"]]
            f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            return rows
        except (ValueError, KeyError):
            continue
    raise RuntimeError("Wikidata SPARQL failed 3 times; nothing cached")


def revision_at(title: str, as_of: str, cache: Path) -> dict | None:
    """Wikitext of the article revision that was current at `as_of` (YYYY-MM-DD); cached; None if the article did not exist yet."""
    f = cache / "pages" / (hashlib.sha256((title + as_of).encode()).hexdigest()[:24] + ".json")
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8")) or None
    f.parent.mkdir(parents=True, exist_ok=True)
    q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "ids|timestamp|content", "rvslots": "main", "rvlimit": 1, "rvdir": "older",
                                "rvstart": f"{as_of}T00:00:00Z", "titles": title, "format": "json", "formatversion": 2, "redirects": 1})
    page = None
    for backoff in (0, 8, 30, 90):                       # polite back-off on an empty/error answer; never hammered, never bypassed
        time.sleep(backoff)
        _wait("wp", 1.2)
        body = _curl(f"{API}?{q}")
        _last["wp"] = time.time()
        try:
            page = json.loads(body)["query"]["pages"][0]
            break
        except (ValueError, KeyError, IndexError):
            continue
    if page is None:
        raise SourceUnavailable(f"Wikipedia API gave no usable answer for {title} after 4 polite attempts")
    revs = page.get("revisions")
    out = None
    if revs:
        r = revs[0]
        out = {"title": page["title"], "revid": r["revid"], "timestamp": r["timestamp"], "text": r["slots"]["main"]["content"]}
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


# ------------------------------------------------------------------------------------------------ parsing
_HEAD = re.compile(r"^=+\s*(.+?)\s*=+\s*$", re.M)
_TPL = re.compile(r"\{\{\s*(?:Football squad2? player|Fs2? player|Football squad player)\s*\|(.*?)\}\}", re.I | re.S)
_NOT_FIRST_TEAM = re.compile(r"youth|academy|reserve|second team|\bb team|u-?\d{2}|former|capped|honou?rs|award|world cup|olympic|record|retired|notable|hall of fame|staff|management|coach|loan|women|ladies|futsal|junior|\bii\b", re.I)
_FIRST_TEAM = re.compile(r"^(?:current |first[- ]team |senior )?(?:squad|players|roster|team|first team)(?: as of.*)?$|^current", re.I)
_LINK = re.compile(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]")


def parse_squad(text: str) -> list:
    """Players of the squad template(s) in document order with the section they appear under; loan sections are flagged.
    If the article has a recognisable first-team section (Players / Squad / First-team squad), ONLY those sections (plus loan lists) are used;
    otherwise every section that is not youth/reserve/former/honours/etc. is accepted."""
    heads = [(m.start(), m.group(1).lower()) for m in _HEAD.finditer(text)]
    found = []
    for m in _TPL.finditer(text):
        sec = ""
        for pos, h in heads:
            if pos < m.start():
                sec = h
        f = {}
        body = _LINK.sub(lambda x: x.group(0).replace("|", "\x00"), m.group(1))           # keep [[Target|Shown]] in one piece
        for part in body.split("|"):
            if "=" in part:
                k, v = part.split("=", 1)
                f[k.strip().lower()] = v.strip().replace("\x00", "|")
        raw = f.get("name", "")
        lk = _LINK.search(raw)
        name = (lk.group(2) or lk.group(1)) if lk else re.sub(r"\{\{.*?\}\}|<[^>]+>|'''?", "", raw).strip()
        if name:
            found.append((sec, f, name, lk))
    has_first = any(_FIRST_TEAM.match(sec) for sec, *_ in found)
    out = []
    for sec, f, name, lk in found:
        loan = "loan" in sec
        if has_first:
            if not (loan or _FIRST_TEAM.match(sec)):
                continue
        elif not loan and _NOT_FIRST_TEAM.search(sec):
            continue                                  # youth/reserve/former/honours lists are not the first-team squad
        out.append({"name": name.strip(), "title": lk.group(1).strip() if lk else None, "pos": _POS.get(f.get("pos", "").upper()), "no": f.get("no"),
                    "nat": (f.get("nat") or "").upper() or None, "loan_out": bool(loan), "section": sec})
    return out


# ------------------------------------------------------------------------------------------------ resolution
def club_titles(qids: list, cache: Path) -> dict:
    out = {}
    for i in range(0, len(qids), 150):
        vals = " ".join("wd:" + q for q in qids[i:i + 150])
        for r in sparql('SELECT ?club ?a WHERE { VALUES ?club { %s } ?a schema:about ?club; schema:isPartOf <https://en.wikipedia.org/>. }' % vals, cache):
            out[r["club"].rsplit("/", 1)[-1]] = urllib.parse.unquote(r["a"].rsplit("/", 1)[-1]).replace("_", " ")
    return out


def player_facts(titles: list, cache: Path) -> dict:
    """enwiki title -> {qid, birth, cits (FIFA codes), tm}; only what Wikidata actually states."""
    out: dict = {}
    for i in range(0, len(titles), 100):
        names = " ".join('"%s"@en' % t.replace('"', '\\"') for t in titles[i:i + 100])
        q = ('SELECT ?name ?p ?birth ?iso ?tm WHERE { VALUES ?name { %s } ?a schema:name ?name; schema:isPartOf <https://en.wikipedia.org/>; schema:about ?p. '
             'OPTIONAL{?p wdt:P569 ?birth} OPTIONAL{?p wdt:P27 ?c. ?c wdt:P298 ?iso} OPTIONAL{?p wdt:P2446 ?tm} }' % names)
        for r in sparql(q, cache):
            d = out.setdefault(r["name"], {"qid": r["p"].rsplit("/", 1)[-1], "birth": None, "cits": [], "tm": None})
            if r.get("birth") and not d["birth"] and re.match(r"\d{4}-\d{2}-\d{2}", r["birth"]):
                d["birth"] = r["birth"][:10]
            code = ISO_TO_FIFA.get(r.get("iso", ""))
            if code and code not in d["cits"]:
                d["cits"].append(code)
            d["tm"] = d["tm"] or r.get("tm")
    return out


def titles_to_qids(titles: list, cache: Path) -> dict:
    """enwiki title -> Wikidata QID through the MediaWiki API (pageprops), 50 titles per request, cached per title. Forward mapping:
    requested title -> normalised -> redirect target -> page. A batch that fails is retried with back-off and, if still failing, left
    UNCACHED (a later run retries it); a title whose page has no Wikidata item is cached as None."""
    f = cache / "title_qid.json"
    known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    todo = [t for t in sorted(set(titles)) if t not in known]
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        data = None
        for backoff in (0, 8, 30):
            time.sleep(backoff)
            _wait("wp", 1.2)
            q = urllib.parse.urlencode({"action": "query", "prop": "pageprops", "ppprop": "wikibase_item", "titles": "|".join(batch), "redirects": 1, "format": "json", "formatversion": 2})
            body = _curl(f"{API}?{q}")
            _last["wp"] = time.time()
            try:
                data = json.loads(body)["query"]
                break
            except (ValueError, KeyError):
                continue
        if data is None:
            continue
        norm = {n["from"]: n["to"] for n in data.get("normalized", [])}
        redir = {r["from"]: r["to"] for r in data.get("redirects", [])}
        pages = {pg["title"]: (pg.get("pageprops") or {}).get("wikibase_item") for pg in data.get("pages", [])}
        for t in batch:
            n = norm.get(t, t)
            known[t] = pages.get(redir.get(n, n))
        f.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    return {t: known.get(t) for t in titles}


def facts_by_qid(qids: list, cache: Path) -> dict:
    """QID -> {birth, cits (FIFA codes), tm}; only what Wikidata states. 150 ids per query (id lookups are cheap)."""
    out: dict = {}
    qids = sorted(set(q for q in qids if q))
    for i in range(0, len(qids), 60):
        vals = " ".join("wd:" + q for q in qids[i:i + 60])
        q = ('SELECT ?p ?birth ?iso ?tm WHERE { VALUES ?p { %s } OPTIONAL{?p wdt:P569 ?birth} OPTIONAL{?p wdt:P27 ?c. ?c wdt:P298 ?iso} OPTIONAL{?p wdt:P2446 ?tm} }' % vals)
        try:
            rows = sparql(q, cache)
        except RuntimeError:
            continue                                  # skipped batch: these players simply have no facts yet (never invented)
        for r in rows:
            qid = r["p"].rsplit("/", 1)[-1]
            d = out.setdefault(qid, {"birth": None, "cits": [], "tm": None})
            if r.get("birth") and not d["birth"] and re.match(r"\d{4}-\d{2}-\d{2}", r["birth"]):
                d["birth"] = r["birth"][:10]
            code = ISO_TO_FIFA.get(r.get("iso", ""))
            if code and code not in d["cits"]:
                d["cits"].append(code)
            d["tm"] = d["tm"] or r.get("tm")
    return out


def build_many(clubs: dict, as_of: str, cache: Path) -> dict:
    """clubs: qid -> enwiki title. Phases: pages -> title->QID -> facts -> squad files. Every phase is cached/resumable."""
    parsed, out = {}, {}
    for q, t in clubs.items():
        f = cache / "squads" / f"{q}.json"
        if f.exists():
            out[q] = json.loads(f.read_text(encoding="utf-8"))
            continue
        try:
            rev = revision_at(t, as_of, cache)
        except SourceUnavailable:
            continue                                     # skipped for now (not cached): a later run retries it
        if rev:
            parsed[q] = (rev, parse_squad(rev["text"]))                         # loaned-out players are KEPT, flagged loan_out (status, not exclusion)
    qmap = titles_to_qids([p["title"] for _, (_, pl) in parsed.items() for p in pl if p["title"]], cache)
    facts = facts_by_qid(list(qmap.values()), cache)
    (cache / "squads").mkdir(parents=True, exist_ok=True)
    for q, (rev, pl) in parsed.items():
        for p in pl:
            pq = qmap.get(p["title"]) if p["title"] else None
            fa = facts.get(pq) if pq else None
            p.update({"qid": pq, "birth": fa["birth"] if fa else None, "cits": fa["cits"] if fa else [], "tm": fa["tm"] if fa else None})
        sq = {"club_qid": q, "article": rev["title"], "revid": rev["revid"], "revision_time": rev["timestamp"], "as_of": as_of, "retrieved": time.strftime("%Y-%m-%d"),
              "url": f"https://en.wikipedia.org/w/index.php?title={urllib.parse.quote(rev['title'].replace(' ', '_'))}&oldid={rev['revid']}", "licence": LICENCE, "players": pl}
        (cache / "squads" / f"{q}.json").write_text(json.dumps(sq, ensure_ascii=False), encoding="utf-8")
        out[q] = sq
    return out


def build_club(qid: str, title: str, as_of: str, cache: Path) -> dict | None:
    f = cache / "squads" / f"{qid}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    rev = revision_at(title, as_of, cache)
    f.parent.mkdir(parents=True, exist_ok=True)
    if rev is None:
        return None
    pl = parse_squad(rev["text"])
    facts = player_facts(sorted({p["title"] for p in pl if p["title"]}), cache)
    for p in pl:
        fa = facts.get(p["title"] or "")
        p.update({"qid": fa["qid"], "birth": fa["birth"], "cits": fa["cits"], "tm": fa["tm"]} if fa else {"qid": None, "birth": None, "cits": [], "tm": None})
    out = {"club_qid": qid, "article": rev["title"], "revid": rev["revid"], "revision_time": rev["timestamp"], "as_of": as_of, "retrieved": time.strftime("%Y-%m-%d"),
           "url": f"https://en.wikipedia.org/w/index.php?title={urllib.parse.quote(rev['title'].replace(' ', '_'))}&oldid={rev['revid']}", "licence": LICENCE, "players": pl}
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def load_squad(qid: str, cache: Path | None = None, min_players: int = 11) -> dict | None:
    f = (cache or default_dir()) / "squads" / f"{qid}.json"
    if not f.exists():
        return None
    d = json.loads(f.read_text(encoding="utf-8"))
    return d if len(d["players"]) >= min_players else None


MIN_REAL_SQUAD = 14          # fewer usable real players after de-duplication -> the club keeps its labelled synthetic squad


def player_assignment(cache: Path | None = None) -> dict:
    """Wikidata person -> the ONE club (club QID) he enters the world with, over ALL cached squads: a list on which he is NOT marked
    as loaned out wins (the club he actually plays for), then the newest revision, then the club QID (deterministic)."""
    sq_dir = (cache or default_dir()) / "squads"
    best: dict = {}
    playing: dict = {}                       # players WITHOUT a Wikidata item listed as playing (not loaned out): name -> clubs
    for f in sorted(sq_dir.glob("*.json")) if sq_dir.exists() else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        for p in d.get("players", []):
            if p.get("qid"):
                k = (not p.get("loan_out"), d.get("revision_time", ""), d["club_qid"])
                if p["qid"] not in best or k > best[p["qid"]]:
                    best[p["qid"]] = k
            elif not p.get("loan_out"):
                playing.setdefault(_person_key(p.get("name", "")), set()).add(d["club_qid"])
    out = {q: k[2] for q, k in best.items()}
    out[PLAYING_WITHOUT_ID] = playing
    return out


PLAYING_WITHOUT_ID = "_playing_without_id"     # key inside the assignment map (Wikidata ids start with Q: no collision)


def _person_key(name: str) -> str:
    import unicodedata
    return " ".join("".join(ch for ch in unicodedata.normalize("NFKD", name) if not unicodedata.combining(ch)).lower().split())


def dedupe_squad(sq: dict, tm_ids: set, assign: dict, rep: dict) -> dict:
    """Players of `sq` that may enter the world: not already real from Transfermarkt (same TM id) and assigned to THIS club.
    Players without any external id are never merged by name (kept)."""
    keep = []
    for p in sorted(sq["players"], key=lambda x: x.get("loan_out", False)):         # players actually in the squad first, loan-outs after
        if p.get("tm") and str(p["tm"]) in tm_ids:
            rep["duplicates_skipped_already_real_from_transfermarkt"] = rep.get("duplicates_skipped_already_real_from_transfermarkt", 0) + 1
            continue
        if p.get("qid") and assign.get(p["qid"], sq["club_qid"]) != sq["club_qid"]:
            rep["duplicates_skipped_same_wikidata_item"] = rep.get("duplicates_skipped_same_wikidata_item", 0) + 1   # listed by two clubs (loan, military service)
            continue
        if not p.get("qid") and p.get("loan_out") and (assign.get(PLAYING_WITHOUT_ID, {}).get(_person_key(p.get("name", ""))) or set()) - {sq["club_qid"]}:
            # no id, but two independent facts: this club says "out on loan" AND another club lists him as playing -> one person,
            # entered at the club he plays for (not a merge by name alone: the loan mark is required)
            rep["loaned_out_listed_by_loan_club_skipped"] = rep.get("loaned_out_listed_by_loan_club_skipped", 0) + 1
            continue
        keep.append(p)
    return dict(sq, players=keep)


def real_squad_rows(squad: dict, club_id: int, assoc_id: int, code_id: dict, strength: float, world, rng, today: int, persons: list, extras: list, cits: list, prov: list, refs: list | None = None) -> None:
    """Append catalog rows for a REAL squad. Ability/potential are estimates (labelled); a missing birth date is estimated and flagged."""
    from .realdata import estimate_ability, estimate_potential
    from ..calendar import ymd_to_day
    from ..ids import Kind
    origin = f"wikipedia:{squad['revid']}"
    for p in squad["players"][:40]:
        pid = int(world.ids.allocate(Kind.PERSON))
        est_birth = 0
        if p.get("birth"):
            y, m, d = (int(x) for x in p["birth"].split("-"))
            birth = ymd_to_day(y, max(1, m), max(1, d))
        else:
            birth, est_birth = int(today - int((24 + abs(rng.normal(0, 3))) * 365.25)), 1
        age = int((today - birth) / 365.25)
        nat_code = (p.get("cits") or [None])[0] or p.get("nat")
        nat = code_id.get(nat_code, assoc_id)
        ab = estimate_ability(0, age, strength, float(rng.normal(0, 7)))
        persons.append((pid, p["name"], birth, nat, "player", p.get("pos") or "MID", club_id, origin))
        if refs is not None and p.get("qid"):
            refs.append(("wikidata", "person", p["qid"], pid, "qid", 1.0))
        extras.append((pid, None, None, None, None, None, est_birth, ab, estimate_potential(ab, age), "wikipedia-squad:estimate-from-league-strength"))
        for rank, c in enumerate(p.get("cits") or []):
            if rank > 0 and code_id.get(c):
                cits.append((pid, code_id[c], rank))
        prov.append((pid, "*", origin, f"revision:{squad['revision_time']}", LICENCE, 0.75 if p.get("birth") else 0.6,
                     f"{'LOANED OUT per article; ' if p.get('loan_out') else ''}squad member per {squad['url']}; birth {'Wikidata ' + p['qid'] if p.get('birth') else 'ESTIMATED (not stated)'}; ability ESTIMATED"))


def upgrade_synthetic_squads(world, cat, cache: Path | None = None) -> dict:
    """Replace the LABELLED SYNTHETIC squad of a catalog club by its cached real squad when the club can be linked to a Wikidata club:
    same association AND same normalised name (the project-wide duplicate rule; never across associations). Returns a report."""
    from . import wikidata as wd
    from .openfootball import core
    cache = cache or default_dir()
    sq_dir = cache / "squads"
    rep = {"duplicates_skipped_already_real_from_transfermarkt": 0, "duplicates_skipped_same_wikidata_item": 0, "loaned_out_players_kept": 0, "clubs_upgraded": 0, "real_players": 0, "clubs_with_cached_squad_not_linked": 0, "squads_too_small_after_dedupe_kept_synthetic": 0, "revision_months": {}}
    if not sq_dir.exists():
        return rep
    have = {f.stem for f in sq_dir.glob("*.json")}
    qid_key = {}
    for iso, code in ISO_TO_FIFA.items():
        for fn, par in ((f"seasons_{iso}.json", None), (f"clubs_{iso}.json", None)):                # (file, unused)
            fp = wd.default_dir() / fn
            if not fp.exists():
                continue
            for L in wd.parse(json.loads(fp.read_text(encoding="utf-8"))).values() if fn.startswith("seasons") else wd._parse_membership(json.loads(fp.read_text(encoding="utf-8"))).values():
                for S in L.seasons.values():
                    for q, c in S.clubs.items():
                        if q in have:
                            qid_key.setdefault((code, core(c["name"])), q)
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    id_code = {v: k for k, v in code_id.items()}
    strength = {r[0]: r[1] for r in cat.conn.execute("SELECT id, strength FROM associations")}
    rng = world.rng.get("worldgen")
    today = world.calendar.today
    persons, extras, cits, prov, refs = [], [], [], [], []
    linked = set()
    assign = player_assignment(cache)
    tm_ids = {str(r[0]) for r in cat.conn.execute("SELECT external_id FROM external_refs WHERE provider = 'transfermarkt' AND entity_type = 'person'")}
    used = {r[0] for r in cat.conn.execute("SELECT external_id FROM external_refs WHERE provider = 'wikidata' AND entity_type = 'person'")}
    assign = {q: (c if q not in used else None) for q, c in assign.items()}       # already placed by the Wikidata club import: never twice
    rows = cat.conn.execute("SELECT c.id, c.assoc_id, c.name, c.competition_id FROM clubs c WHERE EXISTS (SELECT 1 FROM persons p WHERE p.club_id = c.id AND p.origin LIKE 'synthetic:%club-squad')").fetchall()
    for cid, aid, name, comp in rows:
        q = qid_key.get((id_code.get(aid), core(name)))
        sq = load_squad(q, cache) if q else None
        if sq is None:
            continue
        linked.add(q)
        old = [r[0] for r in cat.conn.execute("SELECT id FROM persons WHERE club_id = ? AND role = 'player' AND origin LIKE 'synthetic:%club-squad'", (cid,))]
        tier = cat.conn.execute("SELECT tier FROM competitions WHERE id = ?", (comp,)).fetchone() if comp else None
        st = strength.get(aid, 40) - 9 * ((tier[0] - 1) if tier else 3)
        sq = dedupe_squad(sq, tm_ids, assign, rep)
        if len(sq["players"]) < MIN_REAL_SQUAD:
            rep["squads_too_small_after_dedupe_kept_synthetic"] += 1
            continue
        rep["loaned_out_players_kept"] += sum(1 for p in sq["players"] if p.get("loan_out"))
        cat.conn.executemany("DELETE FROM persons WHERE id = ?", [(i,) for i in old])
        cat.conn.executemany("DELETE FROM provenance WHERE entity_id = ?", [(i,) for i in old])
        before = len(persons)
        real_squad_rows(sq, cid, aid, code_id, st, world, rng, today, persons, extras, cits, prov, refs)
        rep["clubs_upgraded"] += 1; rep["real_players"] += len(persons) - before
        m = sq["revision_time"][:7]
        rep["revision_months"][m] = rep["revision_months"].get(m, 0) + 1
    placed = {r[0] for r in cat.conn.execute("SELECT external_id FROM external_refs WHERE provider = 'wikidata' AND entity_type = 'club'")}
    rep["clubs_with_cached_squad_not_linked"] = len(have - linked - placed)          # cached squads whose club is in neither import path
    cat.insert_persons(persons)
    cat.insert_person_extra(extras)
    cat.insert_citizenships(cits)
    cat.insert_refs(refs)
    cat.insert_provenance(prov)
    return rep


def build_countries(isos) -> dict:
    """Fetch (cached, polite) the as-of revision of every top-3-tier club article of the given associations and build squad files."""
    from . import wikidata as wd
    cache = default_dir()
    cache.mkdir(parents=True, exist_ok=True)
    as_of = "2026-07-01"
    stats = {}
    for iso in isos:
        f = wd.default_dir() / f"seasons_{iso}.json"
        mf = wd.default_dir() / f"clubs_{iso}.json"
        data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"rows": []}
        mdata = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else None
        leagues = wd.parse(data, mdata)
        qids = []
        for L in leagues.values():
            if L.tier and L.tier <= 3:
                S, stale = L.season_as_of(as_of)
                if S and not stale and 6 <= len(S.clubs) <= wd.UNSTRUCTURED_TABLE_MAX and not wd._NOT_MENS_LEAGUE.search(L.name):
                    qids += list(S.clubs)
        qids = sorted(set(qids))
        titles = club_titles(qids, cache)
        squads = build_many({q: titles[q] for q in qids if q in titles}, as_of, cache)
        got = sum(1 for sq in squads.values() if len(sq["players"]) >= 11)
        n_players = sum(len(sq["players"]) for sq in squads.values() if len(sq["players"]) >= 11)
        n_birth = sum(1 for sq in squads.values() if len(sq["players"]) >= 11 for p in sq["players"] if p.get("birth"))
        stats[iso] = {"clubs_in_top3": len(qids), "with_article": len(titles), "with_squad_template": got, "players": n_players, "players_with_birth_date": n_birth}
        print(iso, stats[iso], flush=True)
    (cache / "build_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    return stats


def revision_manifest(cache: Path | None = None) -> dict:
    """Reproducibility record of every cached squad: which article REVISION (oldid) was read for which club and date.
    Identifiers and dates only (no Wikipedia text), so it can be committed; `revision_at` re-fetches exactly these revisions."""
    sq_dir = (cache or default_dir()) / "squads"
    rows = []
    for f in sorted(sq_dir.glob("*.json")) if sq_dir.exists() else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        rows.append({"club_qid": d["club_qid"], "article": d["article"], "revid": d["revid"], "revision_time": d["revision_time"],
                     "as_of": d["as_of"], "retrieved": d.get("retrieved"), "players": len(d.get("players", [])),
                     "players_with_wikidata_item": sum(1 for p in d.get("players", []) if p.get("qid"))})
    return {"source": "English Wikipedia (squad templates) + Wikidata (player facts)", "licence": LICENCE,
            "note": "Revision ids only; text is NOT redistributed here. Restore: python -m footballuniverse.db.wikisquads build <ISO...> "
                    "re-reads the same as-of revisions (revision_at uses rvstart=as_of).", "squads": rows}


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args[:1] == ["manifest"]:
        out = Path(args[1]) if len(args) > 1 else Path(__file__).resolve().parents[3] / "data_sources" / "wikipedia_revisions.json"
        m = revision_manifest()
        out.write_text(json.dumps(m, indent=1, ensure_ascii=False) + chr(10), encoding="utf-8")
        print(f"{len(m['squads'])} revisions -> {out}")
    else:
        if args[:1] == ["build"]:
            args = args[1:]
        build_countries(args or ["JPN", "KOR", "BRA", "ARG", "USA", "SAU", "EGY", "MAR", "ZAF", "NGA", "AUS", "NZL"])
