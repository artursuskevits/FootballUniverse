"""The news feed: built only from events the world actually logged, with local templates. A news row stores facts (ids and
one number); the sentence is written when somebody reads it."""
from __future__ import annotations

import numpy as np

from .ids import Kind
from .state import World

TYPES = ("PlayerTransferred", "ContractRenewed", "PreContractSigned", "FinancialCrisis", "DebtRestructured", "ClubBankrupt",
         "FinancialRecovery", "InfrastructureStarted", "InfrastructureCompleted", "OwnerChanged", "PlayerRetired",
         "YouthIntake", "SeasonEnded", "CupWon", "YouthSeasonEnded", "ClubLiquidated", "SuccessorFounded",
         "ProfessionalStatusLost", "StaffSacked", "StaffAppointed", "StaffResigned", "StaffMoved", "InvestmentStarted",
         "InvestmentEnded")
KEEP_DAYS = 400
# a rank so that one bulk event type cannot drown the others: what a person or club must be to make the news
MIN_REPUTATION = {"ContractRenewed": 65, "PlayerRetired": 55, "YouthIntake": 70, "StaffSacked": 45, "StaffAppointed": 45,
                  "StaffResigned": 45, "StaffMoved": 45}
_CATEGORY = {"PlayerTransferred": "transfers", "PreContractSigned": "transfers", "ContractRenewed": "contracts",
             "FinancialCrisis": "finance", "DebtRestructured": "finance", "ClubBankrupt": "finance",
             "FinancialRecovery": "finance", "InfrastructureStarted": "investment", "InfrastructureCompleted": "investment",
             "OwnerChanged": "ownership", "PlayerRetired": "careers", "YouthIntake": "youth", "SeasonEnded": "results",
             "CupWon": "results", "YouthSeasonEnded": "youth", "ClubLiquidated": "finance", "SuccessorFounded": "finance",
             "ProfessionalStatusLost": "finance", "StaffSacked": "management", "StaffAppointed": "management",
             "StaffResigned": "management", "StaffMoved": "management", "InvestmentStarted": "investment",
             "InvestmentEnded": "investment"}


def category(code: int) -> str:
    return _CATEGORY[TYPES[code]]


def _notable(w: World, etype: str, club: int) -> bool:
    ct = w.tables["clubs"]
    bar = MIN_REPUTATION.get(etype)
    return bar is None or (club and ct.has(club) and ct.cols["reputation"][ct.row(club)] >= bar)


def _items(w: World, etype: str, p: dict):
    """(person, club, other club, competition, number, note)"""
    pt = w.tables["persons"]
    if etype == "PlayerTransferred":
        if p["kind"] != "return from loan":
            yield p["person_id"], p["to"], p["from"], 0, p["fee"], p["kind"]
    elif etype in ("ContractRenewed", "PreContractSigned"):
        yield p["person_id"], p["club_id"], p.get("from", 0), 0, p.get("wage", 0), ""
    elif etype == "PlayerRetired":
        r = pt.row(p["person_id"])
        last = w.tables["contracts"]
        mine = np.nonzero(last.col("person_id") == p["person_id"])[0]
        yield p["person_id"], int(last.cols["club_id"][mine[-1]]) if len(mine) else int(pt.cols["academy"][r]), 0, 0, 0, ""
    elif etype == "YouthIntake":
        if w.calendar.date.day == 1:                       # the yearly intake, not the emergency call-ups
            yield 0, p["club_id"], 0, 0, len(p["person_ids"]), ""
    elif etype == "SeasonEnded":
        co = w.tables["comps"]
        for comp, club in p["champions"].items():
            if co.cols["tier"][co.row(int(comp))] == 1:
                yield 0, int(club), 0, int(comp), p["season"], "champion"
    elif etype == "YouthSeasonEnded":
        for comp, club in p["champions"].items():
            yield 0, int(club), 0, int(comp), p["season"], "champion"
    elif etype == "CupWon":
        yield 0, p["winner"], p["runner_up"], p["comp_id"], p["season"], ""
    elif etype in ("StaffSacked", "StaffAppointed", "StaffResigned", "StaffMoved"):
        if p["staff_role"] in (1, 3):                      # managers and directors make the news, not every scout
            yield p["person_id"], p.get("club_id", p.get("to_club", 0)), p.get("from_club", 0), 0, p["staff_role"], ""
    elif etype == "SuccessorFounded":
        yield 0, p["club_id"], p["predecessor"], p.get("comp_id", 0), 0, ""
    elif etype == "InvestmentStarted":
        yield 0, p["club_id"], 0, 0, p["years"], p["purpose"]
    elif etype == "InvestmentEnded":
        yield 0, p["club_id"], 0, 0, p["total"], p["reason"]
    else:
        yield 0, p["club_id"], 0, 0, p.get("cost", p.get("written_off", p.get("debt", 0))), p.get("kind", p.get("strategy", ""))


def sys_news(w: World) -> None:
    """End of the day: turn today's logged events into news rows."""
    nw = w.tables["news"]
    done = w.meta.get("news_seq", 0)
    notes = w.meta.setdefault("news_notes", [""])
    batch = []
    for ev in w.events.since(done):
        if ev.type not in TYPES:
            continue
        for person, club, other, comp, number, note in _items(w, ev.type, ev.payload):
            if not _notable(w, ev.type, int(club)):
                continue
            if note not in notes:
                notes.append(note)
            batch.append((ev.day, TYPES.index(ev.type), person, club, other, comp, number, notes.index(note)))
    w.meta["news_seq"] = w.events.last_seq
    if batch:
        a = np.array(batch, dtype=np.int64).T
        nw.append(w.ids.allocate_many(Kind.RECORD, len(batch)), day=a[0], etype=a[1], person_id=a[2], club_id=a[3],
                  other_id=a[4], comp_id=a[5], number=a[6], note=a[7])
    if w.calendar.date.day == 1 and nw.n and nw.cols["day"][0] < w.calendar.today - KEEP_DAYS:
        from . import archive
        old = nw.col("day") < w.calendar.today - KEEP_DAYS
        archive.add(w, "news", int(nw.col("day")[old].min()), int(nw.col("day")[old].max()),
                    {"id": nw.ids()[old], **{k: nw.col(k)[old] for k in nw.cols}})
        archive._drop(nw, old)
