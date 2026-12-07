"""Statistical layer of the Football DNA Engine v2: observed playing style -> attribute signals.

Each feature is a per-90 rate or a success share, shrunk toward the mean of the role (the strength of the shrinkage is chosen
on held-out matches). An attribute signal is the weighted z-score of its features inside the role. Signals describe HOW a
player played in the observed season, relative to others in the same role of top competitions. They never change the level:
the attribute model re-centres every profile on the simulated ability, and signals fade with the age of the observation.

CLI:  python -m footballuniverse.dna_stats calibrate      (needs data/wyscout/aggregate.json)
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .db import wyscout

CALIBRATION = Path(__file__).parent / "data" / "dna_calibration_v2.json"
MIN_MINUTES = 900                      # players who define the role distribution
K_GRID = (0.5, 1, 2, 4, 8, 16, 32, 64, 128)

# feature: (numerator counters, denominator counters or None for per-90, sign)
FEATURES = {
    "conversion": (("goals",), ("shots",)), "box_shots": (("box_shots",), None), "long_shots": (("long_shots",), None),
    "goals": (("goals",), None), "pass_acc": (("passes_ok",), ("passes",)), "passes": (("passes",), None),
    "progressive": (("progressive",), None), "key_passes": (("key_passes",), None), "smart": (("smart_ok",), None),
    "assists": (("assists",), None), "crosses": (("crosses",), None), "cross_acc": (("crosses_ok",), ("crosses",)),
    "take_ons": (("take_on",), None), "take_on_share": (("take_on_won",), ("take_on",)), "accelerations": (("accelerations",), None),
    "tackles": (("defend_won",), None), "tackle_share": (("defend_won",), ("defend",)), "interceptions": (("interceptions",), None),
    "loose": (("loose_won",), None), "loose_share": (("loose_won",), ("loose",)), "air": (("air_won",), None),
    "air_share": (("air_won",), ("air",)), "fouls": (("fouls",), None), "cards": (("yellow", "red"), None),
    "duels": (("air", "attack", "defend", "loose"), None), "set_pieces": (("set_pieces",), None),
    "save_share": (("saves",), ("save_tries",)), "gk_leaving": (("gk_leaving",), None), "long_acc": (("long_ok",), ("long",)),
}

OUTFIELD = {
    "finishing": {"conversion": 1.0, "goals": 1.0}, "long_shots": {"long_shots": 1.0}, "off_the_ball": {"box_shots": 1.0},
    "passing": {"pass_acc": 1.0, "passes": 0.7, "progressive": 0.5}, "first_touch": {"pass_acc": 1.0},
    "technique": {"smart": 1.0, "take_on_share": 0.5, "pass_acc": 0.5}, "vision": {"key_passes": 1.0, "smart": 1.0, "assists": 0.5},
    "crossing": {"crosses": 0.7, "cross_acc": 1.0}, "dribbling": {"take_ons": 1.0, "take_on_share": 0.7},
    "tackling": {"tackles": 1.0, "tackle_share": 0.7}, "positioning": {"interceptions": 1.0},
    "anticipation": {"interceptions": 0.7, "loose": 0.5}, "heading": {"air_share": 1.0, "air": 0.7}, "jumping": {"air_share": 1.0},
    "strength": {"loose_share": 1.0, "air_share": 0.5}, "aggression": {"fouls": 1.0, "cards": 0.5},
    "self_control": {"cards": -1.0}, "work_rate": {"duels": 1.0}, "set_pieces": {"set_pieces": 1.0},
    "acceleration": {"accelerations": 1.0}, "pace": {"accelerations": 1.0},
}
KEEPER = {"reflexes": {"save_share": 1.0}, "handling": {"save_share": 0.5}, "one_on_ones": {"gk_leaving": 0.5, "save_share": 0.5},
          "area_command": {"gk_leaving": 1.0}, "distribution": {"pass_acc": 1.0}, "kicking": {"long_acc": 1.0},
          "passing": {"pass_acc": 1.0}}
SIGNALS = tuple(sorted(set(OUTFIELD) | set(KEEPER)))


def source_role(entry: dict) -> str | None:
    """Calibration role of a source player: GK, CB, FB, CM, W, ST (the data does not separate DM and AM from CM)."""
    code, cluster = entry["profile"].get("role"), (entry.get("cluster") or "").split("-")[0]
    if code == "GK":
        return "GK"
    if "CB" in cluster:
        return "CB"
    if cluster in ("left MF", "right MF"):
        return "FB" if code == "DF" else "W"
    if cluster in ("left FW", "right FW"):
        return "W"
    if cluster == "central MF":
        return "CM"
    if cluster == "central FW":
        return "ST"
    return {"DF": "CB", "MD": "CM", "FW": "ST"}.get(code)


def calibration_role(role: str) -> str:
    return "CM" if role in ("DM", "AM") else role


def _counts(c: dict, name: str) -> tuple:
    """(numerator, exposure) of one feature in a counter dict."""
    num, den = FEATURES[name]
    n = sum(c.get(k, 0) for k in num)
    e = sum(c.get(k, 0) for k in den) if den else c.get("minutes", 0) / 90.0
    return float(n), float(e)


def shrunk(c: dict, name: str, mu: float, k: float) -> float:
    n, e = _counts(c, name)
    return (n + k * mu) / (e + k) if e + k > 0 else mu


def calibrate(agg: dict, min_minutes: int = MIN_MINUTES) -> dict:
    by_role: dict = {}
    for entry in agg["players"].values():
        r = source_role(entry)
        if r:
            by_role.setdefault(r, []).append(entry)
    out: dict = {"version": "dna-calibration-2", "source": agg["attribution"], "min_minutes": min_minutes, "roles": {}}
    for role, entries in sorted(by_role.items()):
        feats = KEEPER if role == "GK" else OUTFIELD
        used = sorted({f for w in feats.values() for f in w})
        regular = [e for e in entries if wyscout.total(e).get("minutes", 0) >= min_minutes]
        stats = {}
        for f in used:
            tot = [_counts(wyscout.total(e), f) for e in regular]
            mu = sum(n for n, _ in tot) / max(1e-9, sum(x for _, x in tot))
            # held-out: predict the even matches from the odd ones; baseline = the role mean
            pairs = [(e["halves"][0], _counts(e["halves"][1], f)) for e in entries]
            pairs = [(h, n / x, x) for h, (n, x) in pairs if x > 0 and h.get("minutes", 0) > 0]
            wsum = sum(x for _, _, x in pairs)
            if not wsum:                                    # the source never records this for the role
                continue
            err = lambda pred: sum(x * (pred(h) - y) ** 2 for h, y, x in pairs) / wsum      # noqa: E731
            base = err(lambda h: mu)
            k = min(K_GRID, key=lambda k: err(lambda h: shrunk(h, f, mu, k)))
            raw = err(lambda h: _counts(h, f)[0] / _counts(h, f)[1] if _counts(h, f)[1] else mu)
            vals = np.array([shrunk(wyscout.total(e), f, mu, k) for e in regular])
            stats[f] = {"mu": mu, "sd": float(vals.std()) or 1.0, "k": k,
                        "heldout": {"role_mean": base, "raw_half": raw, "shrunk": err(lambda h: shrunk(h, f, mu, k))}}
        out["roles"][role] = {"players": len(entries), "regulars": len(regular), "features": stats}
    return out


@lru_cache(maxsize=None)
def calibration() -> dict:
    return json.loads(CALIBRATION.read_text(encoding="utf-8"))


def signals(entry: dict, role: str, cal: dict | None = None) -> dict:
    """{attribute: z-score within the role, clipped to +-2.5} from one source player's statistics."""
    cal = cal or calibration()
    r = calibration_role(role)
    stats = cal["roles"][r]["features"]
    total = wyscout.total(entry)
    z = {f: (shrunk(total, f, s["mu"], s["k"]) - s["mu"]) / s["sd"] for f, s in stats.items()}
    out = {}
    for attr, weights in (KEEPER if r == "GK" else OUTFIELD).items():
        w = sum(abs(x) for x in weights.values())
        out[attr] = float(np.clip(sum(z.get(f, 0.0) * x for f, x in weights.items()) / w * min(1.4, len(weights) ** 0.5), -2.5, 2.5))
    return out


def archetype_fit(sig: dict, archetypes: tuple) -> np.ndarray:
    """Shares of a role's archetypes that best explain a player's signals (softmax of the projection)."""
    scores = []
    for _name, delta in archetypes:
        common = [a for a in delta if a in sig]
        norm = sum(delta[a] ** 2 for a in common) ** 0.5
        scores.append(sum(sig[a] * delta[a] for a in common) / norm if norm else 0.0)
    e = np.exp(1.5 * (np.array(scores) - max(scores)))
    return e / e.sum()


def archetype_priors(agg: dict, cal: dict) -> dict:
    """How common each archetype is among the observed regulars of a role (used for players without statistics)."""
    from .dna import ARCHETYPES
    mix: dict = {}
    for entry in agg["players"].values():
        r = source_role(entry)
        if r and wyscout.total(entry).get("minutes", 0) >= MIN_MINUTES:
            mix.setdefault(r, []).append(archetype_fit(signals(entry, r, cal), ARCHETYPES[r]))
    return {r: [round(float(x), 4) for x in np.mean(v, axis=0)] for r, v in sorted(mix.items())}


def main(argv=None) -> int:
    agg = wyscout.load()
    if agg is None:
        raise SystemExit("run `python -m footballuniverse.db.wyscout aggregate` first")
    cal = calibrate(agg)
    cal["archetype_priors"] = archetype_priors(agg, cal)
    CALIBRATION.write_text(json.dumps(cal, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for r, v in cal["roles"].items():
        gain = [1 - s["heldout"]["shrunk"] / s["heldout"]["role_mean"] for s in v["features"].values() if s["heldout"]["role_mean"] > 0]
        raw = [1 - s["heldout"]["raw_half"] / s["heldout"]["role_mean"] for s in v["features"].values() if s["heldout"]["role_mean"] > 0]
        print(f"{r}: {v['players']} players, {v['regulars']} regulars; held-out error vs role mean: "
              f"shrunk {np.median(gain):+.0%} better (median), raw rates {np.median(raw):+.0%}")
    print("archetype priors:", cal["archetype_priors"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
