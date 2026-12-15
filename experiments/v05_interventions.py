"""Controlled experiments for TEST worlds only (v05_lab --intervention NAME:CODE). Nothing here exists in the game.

    develop:EST  grounds and coach education of the country are held 0.5 above where they started (nothing else is touched)
    boost:EST    the country's football facilities, coaching and investment are held well above where they started
    boom:CHN     owners of the country's top division are made rich and keen for four seasons, then lose the money
    crisis:ENG   the biggest club of the country is handed two years' income of debt and an owner who cannot help
    academy:GHA  the academies of the country's clubs are built up once; after that they live on the clubs' own money

Each is compared with a control run of the same seed."""
from __future__ import annotations

import numpy as np

from footballuniverse import finance


def build(w, spec: str):
    """One hook for ``NAME:CODE[,NAME:CODE...]``. Several countries can share a test world to save time; say so when
    reporting, because their markets touch."""
    hooks = [_one(w, part) for part in spec.split(",")]

    def all_of_them(w_):
        for h in hooks:
            h(w_)

    return all_of_them


def _one(w, spec: str):
    name, code = spec.split(":")
    at, e, ct, ow = (w.tables[k] for k in ("assocs", "economy", "clubs", "owners"))
    aid = int(at.id[at.str_cols["code"].index(code)])
    start_year = w.calendar.date.year
    state: dict = {}

    def clubs():
        rows = np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("assoc_id") == aid))[0]
        return rows

    def top():
        rows = clubs()
        tiers = finance._club_tiers(w)[rows]
        return rows[tiers == 1]

    def hook(w_):
        if not e.n or aid not in finance.country_of(w):
            return
        k = finance.country_of(w)[aid]
        season = w.calendar.date.year - start_year + (1 if w.calendar.date.month >= 7 else 0)
        if "base" not in state:
            state["base"] = {c: float(e.cols[c][k]) for c in ("infrastructure", "coaching", "investment", "interest")}
            if name == "academy":
                for r in clubs().tolist():
                    for col in ("youth_facilities", "youth_coaching", "scouting"):
                        ct.cols[col][r] = max(int(ct.cols[col][r]), 16)
            if name == "crisis":
                r = int(sorted(clubs().tolist(), key=lambda i: (-int(ct.cols["reputation"][i]), i))[0])
                state["club"] = ct.str_cols["name"][r]
                revenue = float(ct.cols["revenue"][r])
                finance.post(w, np.array([r]), "arrears paid", -int(revenue))
                ct.cols["debt"][r] += int(2 * revenue)
                o = int(ct.cols["owner"][r]) - 1
                if o >= 0:
                    ow.cols["wealth"][o] = 0
        base = state["base"]
        if name == "boost":
            for col, plus in (("infrastructure", 0.5), ("coaching", 0.5), ("investment", 0.5), ("interest", 0.15)):
                e.cols[col][k] = max(float(e.cols[col][k]), base[col] + plus)
        if name == "develop":                       # only the two things a federation can build: grounds and coach education
            for col in ("infrastructure", "coaching"):
                e.cols[col][k] = max(float(e.cols[col][k]), base[col] + 0.5)
        if name == "boom" and w.calendar.date.month == 6:
            for r in top().tolist():
                o = int(ct.cols["owner"][r]) - 1
                if o < 0:
                    continue
                if season < 4:
                    ow.cols["wealth"][o] = max(float(ow.cols["wealth"][o]), 6.0 * float(ct.cols["revenue"][r]))
                    ow.cols["ambition"][o], ow.cols["generosity"][o] = 95, 95
                elif season == 4:
                    ow.cols["wealth"][o] *= 0.03
                    ow.cols["ambition"][o], ow.cols["generosity"][o] = 20, 10

    return hook
