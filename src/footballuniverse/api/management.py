"""Public views of who runs the football: staff careers, appointments and dismissals, vacancies, the staff market and the
registration rules in force.

Visibility: a person's results, posts, moves and public reputation are published. Skills, character, ambitions, career goals and
the memory of how he was treated stay inside the engine (they are what the decisions are made of), as does anything said in
private. The rules of registration are shown with their status; unknown rules are shown as unknown."""
from __future__ import annotations

import numpy as np

from .. import registration, staff
from ..calendar import format_day
from ..state import ACTIVE, ROLE_STAFF

NOTE = "SYNTHETIC people and appointments: nothing here describes a real person's career."


def _reputation_label(x: float) -> str:
    return ("unknown" if x < 20 else "local" if x < 40 else "established" if x < 60 else "respected" if x < 80 else "elite")


def _club_name(w, cid: int) -> str | None:
    ct = w.tables["clubs"]
    return ct.str_cols["name"][ct.row(cid)] if cid and ct.has(cid) else None


def _person_line(w, r: int) -> dict:
    pt = w.tables["persons"]
    sr = staff.row_of(w, int(pt.id[r]))
    rep = float(w.tables["staff"].cols["reputation"][sr]) if sr >= 0 else 30.0
    return {"id": int(pt.id[r]), "name": pt.str_cols["name"][r],
            "role": staff.ROLE_NAMES.get(int(pt.cols["staff_role"][r]), "Staff"),
            "age": int((w.calendar.today - int(pt.cols["birth_day"][r])) / 365.25), "standing": _reputation_label(rep)}


def career(w, pid: int) -> dict:
    """The posts a staff person has held, newest first, and what ended each of them."""
    pt = w.tables["persons"]
    if not pt.has(pid):
        raise KeyError("person")
    r = pt.row(pid)
    if int(pt.cols["role"][r]) != ROLE_STAFF and not (w.tables["staff_jobs"].col("person_id") == pid).any():
        return {"available": False, "note": "Not a staff person.", "posts": []}
    posts = []
    for club, role, start, end, why in staff.career(w, pid)[::-1]:
        posts.append({"club_id": club, "club": _club_name(w, club), "role": staff.ROLE_NAMES.get(role, "Staff"),
                      "from": format_day(start), "to": format_day(end) if end else None, "ended": why or "in post"})
    out = {"available": True, "note": NOTE, "posts": posts, "status": "active" if int(pt.cols["status"][r]) == ACTIVE else "retired"}
    out["employed"] = bool(int(pt.cols["club_id"][r])) and int(pt.cols["status"][r]) == ACTIVE
    sr = staff.row_of(w, pid)
    if sr >= 0:
        out["standing"] = _reputation_label(float(w.tables["staff"].cols["reputation"][sr]))
        out["preferred_system"] = staff._forms()[int(w.tables["staff"].cols["formation"][sr])] \
            if int(pt.cols["staff_role"][r]) in (1, 5) else None
    return out


def club_management(w, cid: int) -> dict:
    """Who works at the club now and everybody who held a post there: appointments, dismissals, resignations."""
    ct, pt, jb = w.tables["clubs"], w.tables["persons"], w.tables["staff_jobs"]
    if not ct.has(cid):
        raise KeyError("club")
    org = int(ct.cols["org_id"][ct.row(cid)]) or cid
    now = np.nonzero((pt.col("club_id") == org) & (pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE))[0]
    current = [dict(_person_line(w, int(r)), since=format_day(int(jb.cols["start"][
        np.nonzero((jb.col("person_id") == pt.id[r]) & (jb.col("end") == 0))[0][-1]])) if ((jb.col("person_id") == pt.id[r]) & (jb.col("end") == 0)).any() else None)
        for r in now.tolist()]
    rows = np.nonzero(jb.col("club_id") == org)[0]
    history = []
    for i in rows[::-1][:80].tolist():
        pid = int(jb.cols["person_id"][i])
        history.append({"person_id": pid, "name": pt.str_cols["name"][pt.row(pid)], "role": staff.ROLE_NAMES.get(int(jb.cols["role"][i]), "Staff"),
                        "from": format_day(int(jb.cols["start"][i])), "to": format_day(int(jb.cols["end"][i])) if jb.cols["end"][i] else None,
                        "ended": staff.REASONS[int(jb.cols["reason"][i])] or "in post"})
    return {"note": NOTE, "current": current, "history": history, "vacancies": _vacancies_of(w, ct.row(org))}


def _vacancies_of(w, club_row: int) -> list:
    return [staff.ROLE_NAMES[role] for r, role in staff.vacancies(w) if r == club_row]


def market(w, role: str = "", page: int = 1, size: int = 30) -> dict:
    """Open posts and staff without a job."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    ids = {v.lower(): k for k, v in staff.ROLE_NAMES.items()}
    rid = ids.get(role.lower()) if role else None
    posts = [{"club_id": int(ct.id[r]), "club": ct.str_cols["name"][r], "role": staff.ROLE_NAMES[ro], "standing": _club_standing(w, r)}
             for r, ro in staff.vacancies(w) if rid is None or ro == rid]
    seek = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("club_id") == 0)
                      & np.isin(pt.col("staff_role"), tuple(staff.ROLE_NAMES)))[0]
    if rid is not None:
        seek = seek[pt.cols["staff_role"][seek] == rid]
    lines = sorted((_person_line(w, int(r)) for r in seek.tolist()), key=lambda x: (x["role"], -ord(x["standing"][0]), x["name"]))
    start = (max(page, 1) - 1) * size
    return {"note": NOTE, "vacancies": posts[:200], "vacancy_total": len(posts), "seeking_total": len(lines),
            "seeking": lines[start:start + size], "page": page, "size": size}


def _club_standing(w, r: int) -> str:
    return _reputation_label(float(w.tables["clubs"].cols["reputation"][r]))


def rules(w, assoc_id: int) -> dict:
    at = w.tables["assocs"]
    if not at.has(assoc_id):
        raise KeyError("association")
    return registration.describe(w, at.str_cols["code"][at.row(assoc_id)])


def squad_list(w, cid: int) -> dict:
    """The club's registered list under the rule in force: who is on it and who is not (public: lists are published)."""
    from .. import academy
    ct, pt = w.tables["clubs"], w.tables["persons"]
    if not ct.has(cid):
        raise KeyError("club")
    r = ct.row(cid)
    rule = registration._club_rule(w, r)
    rows = academy._club_players(w)[1].get(cid, np.zeros(0, dtype=np.int64))
    out = {"rule": None if rule is None else {"status": rule["status"], "list": rule.get("list"), "homegrown": rule.get("homegrown"),
                                               "foreigners": rule.get("foreigners")},
           "note": "No reliable rule is known for this club's association and division: nobody is restricted." if rule is None else
                   "Rules are PARTIAL / SYNTHETIC pilots (see the association page).",
           "listed": int((pt.cols["unlisted"][rows] == 0).sum()), "unlisted": int((pt.cols["unlisted"][rows] == 1).sum())}
    return out
