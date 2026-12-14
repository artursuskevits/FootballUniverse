"""Football Director gameplay, core: the user's career, the inbox and the stops of time.

The user is a sporting director INSIDE the world. His person is an ordinary staff person (role DIRECTOR, a row in ``staff``
with memory of the owner) and everything he does goes through the same mechanisms the autonomous directors use: the deals
table of the transfer market, contracts, the ledger. Nothing here creates money, buyers or players for him.

State lives in ``w.meta["career"]`` (JSON, saved with the world, part of the state hash):
    person_id, name, club_id (0 = unemployed), since, reputation (0-100), experience, history, settings, inbox, seq, ...
The inbox holds compact messages (title, short body, link, whether it needs a decision); archived ones are trimmed.
"""
from __future__ import annotations

import numpy as np

from . import progress, staff
from .calendar import day_to_date, format_day
from .ids import Kind
from .state import ACTIVE, ROLE_STAFF, STAFF_DIRECTOR, World

EXPERIENCE = {
    # label: (starting reputation 0-100, judgement of players, negotiation, description)
    "none": (12, 8, 8, "No professional experience in football"),
    "scout": (28, 12, 8, "Worked as a scout"),
    "analyst": (24, 11, 9, "Worked as a data analyst"),
    "assistant coach": (32, 10, 9, "Worked as an assistant coach"),
    "lower-division director": (40, 12, 12, "Sporting director of a lower-division club"),
    "former player": (38, 11, 10, "Former professional player"),
    "top-flight director": (62, 14, 14, "Sporting director of a top-flight club"),
}
DEFAULT_STOPS = {"offer": True, "negotiation": True, "offer_expiry": True, "coach": True, "owner": True, "injury": True,
                 "contract": True, "job": True, "sack_threat": True, "finance": True, "youth": True, "window": True,
                 "scouting": True}
# message kind -> the stop setting that governs it
STOP_OF = {"transfer_offer": "offer", "negotiation": "negotiation", "offer_expiring": "offer_expiry", "coach": "coach", "owner": "owner",
           "injury": "injury", "contract": "contract", "job_offer": "job", "sack_threat": "sack_threat", "finance": "finance",
           "youth": "youth", "window": "window", "scouting": "scouting", "dismissed": "job", "registration": "window"}
KINDS = ("transfer_offer", "negotiation", "offer_expiring", "scouting", "coach", "owner", "finance", "contract", "youth", "injury",
         "registration", "window", "job_offer", "sack_threat", "dismissed", "crisis", "news")
MAX_ARCHIVE = 400
MAX_INBOX = 1500


class DirectorError(Exception):
    """A user action that cannot be done; the message is shown to the user, the world is unchanged."""


# ------------------------------------------------------------------------------------------------------------------ state
def career(w: World) -> dict | None:
    c = w.meta.get("career")
    return c if c and c.get("active") else None


def active(w: World) -> bool:
    return career(w) is not None


def user_club_id(w: World) -> int:
    c = career(w)
    return int(c["club_id"]) if c else 0


def user_club_row(w: World) -> int:
    cid = user_club_id(w)
    return w.tables["clubs"].row(cid) if cid else -1


def user_person_id(w: World) -> int:
    c = career(w)
    return int(c["person_id"]) if c else 0


def is_user_club(w: World, club_id: int) -> bool:
    return bool(club_id) and int(club_id) == user_club_id(w)


# ------------------------------------------------------------------------------------------------------------------ inbox
def post(w: World, kind: str, title: str, body: str = "", link: dict | None = None, action: bool = False, key: str = "",
         ref: dict | None = None, expires: int = 0) -> int:
    """Add a message. ``key`` makes it idempotent (the same key is never posted twice while the first is unarchived)."""
    c = career(w)
    if c is None:
        return 0
    if key:
        keys = c.setdefault("keys", {})
        if key in keys:
            return 0
        keys[key] = w.calendar.today
    c["seq"] = int(c.get("seq", 0)) + 1
    m = {"id": c["seq"], "day": w.calendar.today, "kind": kind, "title": title, "body": body, "link": link or {},
         "action": bool(action), "read": False, "archived": False, "ref": ref or {}, "expires": int(expires), "done": False}
    c.setdefault("inbox", []).append(m)
    if len(c["inbox"]) > MAX_INBOX:
        _trim(c)
    return m["id"]


def _trim(c: dict) -> None:
    box = c["inbox"]
    old = [m for m in box if m["archived"] or (m["done"] and not m["action"])]
    keep = [m for m in box if not (m["archived"] or (m["done"] and not m["action"]))]
    old = old[-MAX_ARCHIVE:]
    c["inbox"] = sorted(old + keep, key=lambda m: m["id"])[-MAX_INBOX:]
    keys = c.get("keys", {})
    if len(keys) > 6000:                                           # idempotency keys of long gone messages
        for k in sorted(keys, key=keys.get)[:3000]:
            del keys[k]


def resolve(w: World, kind: str, ref_key: str, ref_val) -> None:
    """The matter of the open messages of this kind with this reference is settled (answered, expired, withdrawn)."""
    c = career(w)
    if c is None:
        return
    for m in c.get("inbox", []):
        if m["kind"] == kind and m["action"] and not m["done"] and m["ref"].get(ref_key) == ref_val:
            m["done"], m["read"] = True, True


def message(w: World, mid: int) -> dict:
    c = career(w)
    for m in (c or {}).get("inbox", []):
        if m["id"] == mid:
            return m
    raise DirectorError("no such message")


def inbox(w: World, kind: str = "", state: str = "inbox", q: str = "", limit: int = 200) -> dict:
    """state: inbox (not archived), todo (needs a decision), unread, archive."""
    c = career(w)
    if c is None:
        return {"messages": [], "unread": 0, "todo": 0}
    box = c.get("inbox", [])
    today = w.calendar.today
    shown = []
    for m in reversed(box):
        if kind and m["kind"] != kind:
            continue
        pending = m["action"] and not m["done"] and not (m["expires"] and m["expires"] < today)
        if state == "archive":
            if not m["archived"]:
                continue
        else:
            if m["archived"]:
                continue
            if state == "todo" and not pending:
                continue
            if state == "unread" and m["read"]:
                continue
        if q and q.lower() not in (m["title"] + " " + m["body"]).lower():
            continue
        shown.append({**m, "date": format_day(m["day"]), "pending": pending,
                      "expired": bool(m["action"] and not m["done"] and m["expires"] and m["expires"] < today)})
        if len(shown) >= limit:
            break
    unread = sum(1 for m in box if not m["read"] and not m["archived"])
    todo = sum(1 for m in box if m["action"] and not m["done"] and not m["archived"] and not (m["expires"] and m["expires"] < today))
    return {"messages": shown, "unread": unread, "todo": todo, "kinds": list(KINDS)}


def mark(w: World, ids: list, read: bool | None = None, archived: bool | None = None) -> int:
    c = career(w)
    n = 0
    s = set(int(i) for i in ids)
    for m in (c or {}).get("inbox", []):
        if m["id"] in s:
            if read is not None:
                m["read"] = read
            if archived is not None:
                m["archived"] = archived
                if archived:
                    m["read"] = True
            n += 1
    return n


# ------------------------------------------------------------------------------------------------------------------ creation
def create(w: World, name: str, age: int, nation: str, experience: str, club_id: int | None, settings: dict | None = None) -> dict:
    """Start a career in an existing world. ``club_id`` None starts unemployed. Free choice of club: the incumbent director (if
    any) leaves; reputation only shapes later opportunities and how the owner sees the new man."""
    if career(w) is not None:
        raise DirectorError("a career already exists in this world")
    name = " ".join(str(name).split())
    if not 2 <= len(name) <= 40:
        raise DirectorError("name: 2-40 characters")
    if not 21 <= int(age) <= 75:
        raise DirectorError("age: 21-75")
    if experience not in EXPERIENCE:
        raise DirectorError(f"experience must be one of {sorted(EXPERIENCE)}")
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    if club_id and (not ct.has(int(club_id)) or int(ct.cols["team_type"][ct.row(int(club_id))]) != 0
                    or int(ct.cols["alive"][ct.row(int(club_id))]) != 1):
        raise DirectorError("choose a club, not a youth or reserve team")
    codes = {str(at.str_cols["code"][r]).upper(): int(at.id[r]) for r in range(at.n)}
    if nation.upper() not in codes:
        raise DirectorError(f"unknown nationality {nation!r}")
    rep, judge, negot, _ = EXPERIENCE[experience]
    progress.stage("career_staff")
    if staff.enabled(w) and w.tables["staff"].n == 0:
        staff.bootstrap(w)                                          # the world's own staff first: the user joins a populated market
    progress.stage("career_director")
    pid = int(w.ids.allocate_many(Kind.PERSON, 1)[0])
    pt.append(np.array([pid]), birth_day=int(w.calendar.today - int(age) * 365.25 - 100), ability=60, potential=60, club_id=0,
              status=ACTIVE, created_day=w.calendar.today, retired_day=0, nation_assoc=codes[nation.upper()], role=ROLE_STAFF,
              position=4, staff_role=STAFF_DIRECTOR, name=[name])
    row = pt.n - 1
    staff.create_characters(w, np.array([row]))
    s = staff.row_of(w, pid)
    st = w.tables["staff"]
    st.cols["judge"][s], st.cols["negot"][s] = judge, negot
    st.cols["reputation"][s] = float(rep)
    stops = dict(DEFAULT_STOPS)
    stops.update({k: bool(v) for k, v in (settings or {}).get("stops", {}).items() if k in DEFAULT_STOPS})
    w.meta["career"] = {"active": True, "person_id": pid, "name": name, "club_id": 0, "since": w.calendar.today, "reputation": float(rep),
                        "experience": experience, "history": [], "settings": {"stops": stops, "autosave": bool((settings or {}).get("autosave", True))},
                        "inbox": [], "seq": 0, "keys": {}, "start_day": w.calendar.today, "created": w.calendar.today,
                        "watch": [], "notes": {}, "searches": [], "planned": {}, "policy": {}}
    w.log_event("DirectorCareerStarted", {"person_id": pid, "club_id": club_id or 0})
    if club_id:
        progress.stage("career_squad")
        take_post(w, int(club_id))
    else:
        post(w, "news", "You are a free agent", "Browse the world, apply for vacancies or wait for offers.", {"type": "jobs"})
    if w.day_counter == 0:
        from .sim import Simulation
        progress.stage("career_finances")
        Simulation(w).step_day()                  # opening day: contracts, budgets and the first monthly systems exist before the director looks at the books
    progress.stage("career_workspace")
    w.version += 1
    return summary(w)


def take_post(w: World, club_id: int) -> None:
    """The user becomes the club's sporting director (the incumbent, if there is one, leaves)."""
    c = career(w)
    pt, ct = w.tables["persons"], w.tables["clubs"]
    if not ct.has(club_id) or ct.cols["alive"][ct.row(club_id)] != 1:
        raise DirectorError("no such club")
    crow = ct.row(club_id)
    prow = pt.row(int(c["person_id"]))
    if int(c["club_id"]):
        leave(w, "resigned" if not c.get("_dismissed") else "sacked")
    holders = staff.holders(w).get((club_id, STAFF_DIRECTOR), [])
    for h in holders:
        staff._leave(w, h, staff.R_HIRED)                                         # "hired away": replaced
    staff._clear_contract(w, prow)
    pt.cols["club_id"][prow] = club_id
    pt.cols["moved_day"][prow] = w.calendar.today
    s = staff.row_of(w, int(c["person_id"]))
    st = w.tables["staff"]
    st.cols["since"][s] = w.calendar.today
    st.cols["m_owner"][s] = 10
    st.cols["promised"][s] = int(ct.cols["transfer_budget"][crow])
    staff._open_job(w, int(c["person_id"]), club_id, STAFF_DIRECTOR)
    c["club_id"], c["since"] = club_id, w.calendar.today
    c["history"].append({"club_id": club_id, "from": w.calendar.today, "to": 0, "reason": ""})
    from . import contracts
    contracts.cover(w)
    k = int(pt.cols["contract"][prow]) - 1
    if k >= 0:                                                         # a new appointment is a proper contract, not what remained of the old one
        w.tables["contracts"].cols["end"][k] = max(int(w.tables["contracts"].cols["end"][k]), w.calendar.today + 2 * 365)
    c["inbox"] = c.get("inbox", [])
    post(w, "owner", f"Welcome to {ct.str_cols['name'][crow]}", "The owner expects you to run the club's sporting side. Open your workspace.",
         {"type": "club", "id": club_id}, key=f"start{club_id}{w.calendar.today}")
    w.log_event("DirectorAppointed", {"person_id": int(c["person_id"]), "club_id": club_id})
    from . import owner_goals
    owner_goals.set_objectives(w)
    w.version += 1


def leave(w: World, reason: str) -> None:
    """The post ends (resigned / sacked / contract ended). The career goes on, unemployed."""
    c = career(w)
    if c is None or not c["club_id"]:
        return
    pt = w.tables["persons"]
    prow = pt.row(int(c["person_id"]))
    code = {"sacked": staff.R_SACKED, "resigned": staff.R_RESIGNED, "contract ended": staff.R_ENDED}.get(reason, staff.R_RESIGNED)
    staff._leave(w, prow, code)
    for h in c["history"][::-1]:
        if h["to"] == 0:
            h["to"], h["reason"] = w.calendar.today, reason
            break
    old = c["club_id"]
    c["club_id"] = 0
    w.log_event("DirectorLeft", {"person_id": int(c["person_id"]), "club_id": old, "reason": reason})
    w.version += 1


def summary(w: World) -> dict:
    c = career(w)
    if c is None:
        return {"active": False}
    ct = w.tables["clubs"]
    cid = int(c["club_id"])
    club = None
    if cid:
        r = ct.row(cid)
        club = {"id": cid, "name": str(ct.str_cols["name"][r])}
    box = inbox(w, limit=1)
    return {"active": True, "person_id": int(c["person_id"]), "name": c["name"], "club": club, "since": format_day(int(c["since"])),
            "experience": c["experience"], "reputation": reputation_label(float(c["reputation"])), "unread": box["unread"], "todo": box["todo"],
            "settings": c["settings"]}


def reputation_label(x: float) -> str:
    return "unknown" if x < 20 else "local" if x < 35 else "established" if x < 50 else "respected" if x < 65 else "renowned" if x < 80 else "elite"


def settings_update(w: World, stops: dict | None = None, autosave: bool | None = None) -> dict:
    c = career(w)
    if c is None:
        raise DirectorError("no career")
    for k, v in (stops or {}).items():
        if k in DEFAULT_STOPS:
            c["settings"]["stops"][k] = bool(v)
    if autosave is not None:
        c["settings"]["autosave"] = bool(autosave)
    return c["settings"]


# ------------------------------------------------------------------------------------------------------------------ time
def _club_matches(w: World, club_id: int, after: int):
    mt = w.tables["matches"]
    if not mt.n:
        return np.zeros(0, dtype=np.int64)
    sel = (mt.col("status") == 0) & ((mt.col("home") == club_id) | (mt.col("away") == club_id)) & (mt.col("day") > after)
    return np.nonzero(sel)[0]


def next_match_day(w: World, club_id: int) -> int | None:
    m = _club_matches(w, club_id, w.calendar.today - 1)
    return int(w.tables["matches"].cols["day"][m].min()) if len(m) else None


def season_end_day(w: World, club_id: int) -> int | None:
    ct, mt = w.tables["clubs"], w.tables["matches"]
    comp = int(ct.cols["comp_id"][ct.row(club_id)])
    if not comp or not mt.n:
        return None
    sel = (mt.col("comp_id") == comp) & (mt.col("status") == 0)
    return int(mt.cols["day"][np.nonzero(sel)[0]].max()) + 1 if sel.any() else None


def window_state(w: World, club_id: int, ahead: int = 0) -> bool:
    """Is the club's transfer window open (``ahead`` days from today)?"""
    from . import market
    at, ct = w.tables["assocs"], w.tables["clubs"]
    return market.window_open(w, at.row(int(ct.cols["assoc_id"][ct.row(club_id)])), ahead)


def window_opens(w: World, club_id: int) -> int:
    """The next day on which the club's transfer window is open (today, if it is open now)."""
    return w.calendar.today + next((d for d in range(367) if window_state(w, club_id, d)), 0)


class TimePlan:
    """What to advance to. ``mode``: days | date | match | window | event | season_end. Evaluated after each simulated day."""

    def __init__(self, w: World, mode: str, arg=None, limit: int = 400):
        self.mode, self.arg, self.start = mode, arg, w.calendar.today
        c = career(w)
        self.seq0 = int(c["seq"]) if c else 0
        self.club = int(c["club_id"]) if c else 0
        self.limit = min(int(limit), 800)
        self.win0 = window_state(w, self.club) if self.club else None
        today = w.calendar.today
        if mode == "days":
            self.target = today + max(1, int(arg or 1))
        elif mode == "date":
            self.target = int(arg)
            if self.target <= today:
                raise DirectorError("the date is not in the future")
        elif mode in ("match", "season_end"):
            if not self.club:
                raise DirectorError("you have no club")
            self.target = None                                      # found as soon as the fixtures exist
            self._resolve(w)
        elif mode in ("window", "event"):
            if mode == "window" and not self.club:
                raise DirectorError("you have no club")
            self.target = today + self.limit
        else:
            raise DirectorError(f"unknown mode {mode!r}")
        if self.target is not None:
            self.target = min(self.target, today + self.limit + 400)
        self.reason = ""

    def _resolve(self, w: World) -> None:
        if self.mode == "match":
            t = next_match_day(w, self.club)
            self.target = t + 1 if t is not None else None         # stop the morning after, when the result is in
        else:
            t = season_end_day(w, self.club)
            self.target = t

    def total(self) -> int:
        return max(1, (self.target if self.target is not None else self.start + 60) - self.start)

    def done(self, w: World) -> bool:
        """Called after a day was simulated: True when time should stop (``self.reason`` says why)."""
        c = career(w)
        if c is not None:
            stops = c["settings"]["stops"]
            for m in c["inbox"][::-1]:
                if m["id"] <= self.seq0:
                    break
                k = STOP_OF.get(m["kind"])
                if m["action"] and (k is None or stops.get(k, True)):
                    self.reason = f"{m['title']}"
                    return True
                if not m["action"] and k and stops.get(k, False) and m["kind"] in ("injury", "contract", "finance", "youth", "window", "negotiation", "scouting"):
                    self.reason = m["title"]
                    return True
        today = w.calendar.today
        if self.mode == "window" and self.club and window_state(w, self.club) != self.win0:
            self.reason = "The transfer window " + ("opened" if window_state(w, self.club) else "closed")
            return True
        if self.mode == "event":
            return False
        if self.target is None:
            self._resolve(w)
            if self.target is None:
                return today - self.start >= self.limit
        if today >= self.target:
            self.reason = {"days": "", "date": "Reached the date", "match": "Match day", "season_end": "End of the season"}.get(self.mode, "")
            return True
        return False


# ------------------------------------------------------------------------------------------------------------------ daily
def _name(w: World, pid: int) -> str:
    pt = w.tables["persons"]
    return str(pt.str_cols["name"][pt.row(pid)])


def squad_rows(w: World, club_id: int) -> np.ndarray:
    """Active players the club holds today (on loan in included, loaned out excluded)."""
    from .state import ROLE_PLAYER
    pt = w.tables["persons"]
    return np.nonzero((pt.col("club_id") == club_id) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]


def daily(w: World) -> None:
    """Daily system: things in the user's club that call for his attention become messages (idempotent by key)."""
    c = career(w)
    if c is None:
        return
    from . import relations
    relations.daily(w)
    relations.contract_daily(w)
    if w.calendar.date.day == 1:
        relations.review(w)
    if not c["club_id"]:
        return
    cid = int(c["club_id"])
    ct, pt, co = w.tables["clubs"], w.tables["persons"], w.tables["contracts"]
    if not ct.has(cid) or ct.cols["alive"][ct.row(cid)] != 1:
        return
    crow = ct.row(cid)
    today = w.calendar.today
    win = window_state(w, cid, 1)                                 # systems run before the calendar turns: look at tomorrow
    if c.get("win") is not None and c["win"] != win:
        post(w, "window", "The transfer window " + ("opened" if win else "closed"),
             "Deals can be agreed and registered now." if win else "Players can no longer be bought or sold until the next window.",
             {"type": "transfers"}, key=f"win{int(win)}{today}")
    c["win"] = win
    _season_messages(w, c, crow)
    deal_messages(w)
    crisis = int(ct.cols["crisis"][crow])
    if crisis > int(c.get("crisis", 0)):
        post(w, "finance", ("Financial trouble" if crisis == 1 else "Serious financial crisis"),
             "The club's finances have deteriorated. Budgets will be cut.", {"type": "club", "id": cid, "tab": "Finances"},
             action=False, key=f"crisis{crisis}{today // 30}")
    c["crisis"] = crisis
    if w.calendar.date.day % 7 == 1:                              # weekly: scouting, contracts and injuries
        from . import scouting
        scouting.weekly(w)
        from . import living
        living.review_plans(w)
        from . import relations as _rl
        _rl.weekly(w)
        squad = squad_rows(w, cid)
        sq = squad[pt.cols["loan_from"][squad] == 0]
        cr = pt.cols["contract"][sq] - 1
        has = cr >= 0
        for p, k in zip(sq[has].tolist(), cr[has].tolist()):
            left = int(co.cols["end"][k]) - today
            if 0 < left <= 150 and int(co.cols["state"][k]) == 0:
                post(w, "contract", f"{_name(w, int(pt.id[p]))}'s contract ends in {left // 30} months",
                     "Renew it, or he leaves for nothing.", {"type": "person", "id": int(pt.id[p])}, key=f"exp{int(co.id[k])}")
        top = sq[np.argsort(-pt.cols["ability"][sq])[:16]]
        for p in top.tolist():
            until = int(pt.cols["inj_until"][p])
            if until - today >= 28:
                post(w, "injury", f"{_name(w, int(pt.id[p]))} is out for {(until - today) // 7} weeks", "Long-term injury.",
                     {"type": "person", "id": int(pt.id[p])}, key=f"inj{int(pt.id[p])}{until}")


def _season_messages(w: World, c: dict, crow: int) -> None:
    """The end of the club's season and the start of the next one are the two dates a director must not miss."""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    cid, comp = int(ct.id[crow]), int(ct.cols["comp_id"][crow])
    a = at.row(int(ct.cols["assoc_id"][crow]))
    now = [cid, int(at.cols["season_year"][a]), int(at.cols["state"][a])]
    before = c.get("season_told")
    c["season_told"] = now
    if before is None or before[0] != cid or before == now:             # first look, or a new job: nothing has happened
        return
    _, season, running = now
    from . import owner_goals
    if running and season != before[1]:
        owner_goals.set_objectives(w)
        post(w, "news", "A new season has begun", "The fixtures are in your office, and every table starts from nothing.",
             {"type": "competition", "id": comp} if comp else None, key=f"start{cid}:{season}")
    elif not running and before[2]:
        owner_goals.season_review(w, season)
        sr = w.tables["season_results"]
        mine = np.nonzero((sr.col("club_id") == cid) & (sr.col("season") == season))[0] if sr.n else []
        if not len(mine):
            return
        row = mine[-1]
        league = int(sr.cols["comp_id"][row])
        name = w.tables["comps"].str_cols["name"][w.tables["comps"].row(league)]
        post(w, "news", f"Season over: your club finished {int(sr.cols['pos'][row])} in {name}",
             "Before the next season, look at the contracts running out, the budget and the squad.",
             {"type": "competition", "id": league}, key=f"end{cid}:{season}")


def deal_messages(w: World) -> None:
    """Every change in the user's deals reaches the inbox once: what waits for him, what was agreed, what fell through."""
    from . import market
    c = career(w)
    cid = int(c["club_id"])
    deals, pt = w.tables["deals"], w.tables["persons"]
    if not deals.n:
        return
    rows = np.nonzero(((deals.col("buyer") == cid) | (deals.col("seller") == cid)))[0]
    for d in rows.tolist():
        stage, user, rounds = int(deals.cols["stage"][d]), int(deals.cols["user"][d]), int(deals.cols["rounds"][d])
        sig = 1 + stage * 10 + user + rounds * 100
        if int(deals.cols["seen"][d]) == sig:
            continue
        deals.cols["seen"][d] = sig
        did = int(deals.id[d])
        pid = int(deals.cols["person_id"][d])
        name = _name(w, pid) if pt.has(pid) else "player"
        buying = int(deals.cols["buyer"][d]) == cid
        ct = w.tables["clubs"]
        other_id = int(deals.cols["seller"][d] if buying else deals.cols["buyer"][d])
        other = str(ct.str_cols["name"][ct.row(other_id)]) if other_id and ct.has(other_id) else "the player"
        fee = int(deals.cols["offer"][d])
        link = {"type": "negotiation", "id": did}
        ref = {"deal": did}
        if stage <= market.TERMS:
            if user == market.U_OFFER:
                post(w, "transfer_offer", f"{other} offer {fee:,} for {name}", f"{market.KIND_NAMES[int(deals.cols['kind'][d])]}. Answer by {format_day(int(deals.cols['exp'][d]))}.",
                     link, action=True, ref=ref, expires=int(deals.cols["exp"][d]))
            elif user == market.U_COUNTER:
                post(w, "negotiation", f"{other} want {int(deals.cols['asking'][d]):,} for {name}", "They did not accept your offer. Accept their price, revise it or walk away.",
                     link, action=True, ref=ref, expires=int(deals.cols["exp"][d]))
            elif user == market.U_TERMS:
                if int(deals.cols["wage_ask"][d]):
                    post(w, "negotiation", f"{name} wants {int(deals.cols['wage_ask'][d]):,} a year", "He turned your terms down but would sign for about this.",
                         link, action=True, ref=ref, expires=int(deals.cols["exp"][d]))
                else:
                    post(w, "negotiation", f"{other if buying and int(deals.cols['kind'][d]) != market.FREE else 'The player'} agreed: talk to {name}" if int(deals.cols["kind"][d]) != market.FREE
                         else f"{name} will talk to you", "Offer him a contract.", link, action=True, ref=ref, expires=int(deals.cols["exp"][d]))
        elif stage == market.DONE:
            resolve(w, "negotiation", "deal", did)
            if buying:
                post(w, "negotiation", f"{name} has joined the club", f"{market.KIND_NAMES[int(deals.cols['kind'][d])]} from {other}.", {"type": "person", "id": pid}, ref=ref)
            else:
                post(w, "negotiation", f"{name} has left for {other}", f"{market.KIND_NAMES[int(deals.cols['kind'][d])]} completed for {fee:,}.", {"type": "person", "id": pid}, ref=ref)
        else:
            resolve(w, "negotiation", "deal", did)
            resolve(w, "transfer_offer", "deal", did)
            reason = market.REASONS[int(deals.cols["reason"][d])]
            if reason not in ("withdrawn", ""):
                post(w, "negotiation", f"{name}: {reason}", f"The deal with {other} fell through.", link, ref=ref)


def save_search(w: World, name: str, filters: dict, delete: bool = False) -> list:
    c = career(w)
    name = name.strip()[:40]
    if not name:
        raise DirectorError("name the search")
    c["searches"] = [s for s in c["searches"] if s["name"] != name]
    if not delete:
        c["searches"].append({"name": name, "filters": {k: v for k, v in filters.items() if v not in ("", None, 0, [])}})
    return c["searches"][-30:]


def watch(w: World, pid: int, on: bool = True) -> dict:
    c = career(w)
    if not w.tables["persons"].has(pid):
        raise DirectorError("no such person")
    if on and pid not in c["watch"]:
        c["watch"].append(pid)
    elif not on and pid in c["watch"]:
        c["watch"].remove(pid)
    return {"watching": pid in c["watch"], "count": len(c["watch"])}
