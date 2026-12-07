"""Football DNA Engine, model ``dna-1``: 1-20 attributes, hidden traits, role and archetype mix for every player.

A profile is a pure function of (world seed, person id, model version) and of the simulated state (ability, age) plus the few
facts a source gave (detailed position, height, foot: table ``dna``). Nothing else is stored, so every player has a profile,
saves stay small and a later data update never silently changes a player of a running career.

This is a MODEL, not measurement: no match statistics are used yet (no permitted statistics source is imported). Attribute
values are probabilistic estimates around the player's simulated level; hidden traits are game values drawn at random and say
nothing about the real person.

The position-weighted mean of the attributes of a role equals ability/10 (CA consistency, up to the 1..20 limits).
``public_profile`` is the only view for the game API: it is distorted by a persistent per-person error, so that neither the
true attributes nor ability/potential can be recovered from it.
"""
from __future__ import annotations

import numpy as np

MODEL_VERSION = "dna-1"
_SALT = 0x444E4131

TECHNICAL = ("finishing", "long_shots", "passing", "first_touch", "dribbling", "technique", "crossing", "tackling", "heading", "set_pieces")
MENTAL = ("anticipation", "decisions", "vision", "concentration", "composure", "positioning", "off_the_ball", "teamwork",
          "work_rate", "aggression", "self_control", "leadership")
PHYSICAL = ("pace", "acceleration", "stamina", "strength", "agility", "balance", "jumping")
GOALKEEPING = ("reflexes", "handling", "gk_positioning", "aerial_command", "one_on_ones", "distribution", "kicking", "area_command")
HIDDEN = ("professionalism", "ambition", "consistency", "adaptability", "loyalty", "injury_proneness", "pressure")
VISIBLE = TECHNICAL + MENTAL + PHYSICAL + GOALKEEPING
_IX = {a: i for i, a in enumerate(VISIBLE)}
_GK_COL = np.array([a in GOALKEEPING for a in VISIBLE])

ROLES = ("GK", "CB", "FB", "DM", "CM", "AM", "W", "ST")
_GROUP_ROLES = {0: ("GK",), 1: ("CB", "CB", "FB", "FB"), 2: ("DM", "CM", "CM", "AM", "W"), 3: ("W", "ST", "ST")}
_DETAIL = {"goalkeeper": "GK", "centre-back": "CB", "sweeper": "CB", "right-back": "FB", "left-back": "FB",
           "defensive midfield": "DM", "central midfield": "CM", "attacking midfield": "AM", "right midfield": "W",
           "left midfield": "W", "right winger": "W", "left winger": "W", "centre-forward": "ST", "second striker": "ST", "striker": "ST",
           "cb": "CB", "lb": "FB", "rb": "FB", "lwb": "FB", "rwb": "FB", "dm": "DM", "cdm": "DM", "cm": "CM", "am": "AM", "cam": "AM",
           "lm": "W", "rm": "W", "lw": "W", "rw": "W", "st": "ST", "cf": "ST", "ss": "ST"}


def role_from_detail(position_detail: str | None) -> int:
    """1 + index into ROLES; 0 = the source gave no detailed position."""
    r = _DETAIL.get((position_detail or "").strip().lower())
    return ROLES.index(r) + 1 if r else 0


# role -> {attribute: (offset from the player's level on the 1..20 scale, weight in the current-ability mean)}
def _role(**kw) -> tuple:
    off, wt = np.full(len(VISIBLE), -3.0), np.zeros(len(VISIBLE))
    for a in MENTAL:
        off[_IX[a]] = -1.0
        wt[_IX[a]] = 0.4
    for a in PHYSICAL:
        off[_IX[a]] = -0.5
        wt[_IX[a]] = 0.6
    for a in GOALKEEPING:
        off[_IX[a]] = -12.0
    for a, (o, w) in kw.items():
        off[_IX[a]], wt[_IX[a]] = o, w
    return off, wt


_K, _S, _N = (1.5, 3.0), (0.5, 2.0), (-1.0, 1.0)          # key, secondary, minor
_ROLE_DEF = {
    "GK": _role(reflexes=_K, handling=_K, gk_positioning=_K, one_on_ones=_K, aerial_command=_S, area_command=_S, distribution=_S,
                kicking=_N, concentration=_S, positioning=_N, agility=_S, passing=(-4.0, 0.3), finishing=(-9.0, 0.0),
                long_shots=(-8.0, 0.0), dribbling=(-7.0, 0.0), tackling=(-8.0, 0.0), crossing=(-9.0, 0.0), off_the_ball=(-7.0, 0.0),
                stamina=(-3.0, 0.1), pace=(-2.5, 0.2)),
    "CB": _role(tackling=_K, heading=_K, positioning=_K, strength=_S, jumping=_S, anticipation=_S, concentration=_S, passing=_N,
                first_touch=_N, finishing=(-7.0, 0.0), dribbling=(-4.0, 0.1), crossing=(-5.0, 0.0), aggression=_N),
    "FB": _role(tackling=_S, crossing=_S, stamina=_K, pace=_K, acceleration=_S, positioning=_S, work_rate=_S, passing=_N,
                dribbling=_N, first_touch=_N, finishing=(-6.0, 0.0), heading=(-2.5, 0.3)),
    "DM": _role(tackling=_K, positioning=_K, passing=_S, anticipation=_S, work_rate=_S, stamina=_S, strength=_N, decisions=_S,
                first_touch=_N, technique=_N, finishing=(-6.0, 0.0), heading=(-2.0, 0.4)),
    "CM": _role(passing=_K, decisions=_K, first_touch=_S, vision=_S, technique=_S, stamina=_S, teamwork=_S, tackling=_N,
                long_shots=_N, dribbling=_N, finishing=(-4.0, 0.2)),
    "AM": _role(passing=_K, vision=_K, first_touch=_S, technique=_K, dribbling=_S, off_the_ball=_S, long_shots=_S,
                set_pieces=_N, finishing=_N, composure=_S, tackling=(-6.0, 0.0), strength=(-2.0, 0.2)),
    "W": _role(pace=_K, acceleration=_K, dribbling=_K, crossing=_S, agility=_S, technique=_S, off_the_ball=_S, first_touch=_S,
               finishing=_N, tackling=(-6.0, 0.0), heading=(-4.0, 0.1), strength=(-2.0, 0.2)),
    "ST": _role(finishing=_K, off_the_ball=_K, composure=_K, first_touch=_S, anticipation=_S, heading=_S, strength=_N,
                pace=_S, acceleration=_S, dribbling=_N, tackling=(-8.0, 0.0), positioning=(-3.0, 0.0)),
}

# role -> ((archetype, {attribute: extra offset}), ...). A player is a MIX of them, not a template.
ARCHETYPES = {
    "GK": (("shot stopper", {"reflexes": 2, "one_on_ones": 1.5, "distribution": -1.5}),
           ("sweeper keeper", {"distribution": 2, "kicking": 1.5, "pace": 1, "handling": -1}),
           ("commander", {"aerial_command": 2, "area_command": 2, "reflexes": -1})),
    "CB": (("stopper", {"strength": 1.5, "aggression": 2, "heading": 1, "passing": -1.5}),
           ("ball-playing", {"passing": 2.5, "first_touch": 1.5, "composure": 1, "aggression": -1}),
           ("cover", {"pace": 2, "anticipation": 1.5, "strength": -1})),
    "FB": (("attacking", {"crossing": 2, "dribbling": 1.5, "off_the_ball": 1.5, "tackling": -1.5, "positioning": -1}),
           ("defensive", {"tackling": 2, "positioning": 1.5, "strength": 1, "crossing": -1.5})),
    "DM": (("destroyer", {"tackling": 2, "aggression": 2, "work_rate": 1, "passing": -1.5, "vision": -1}),
           ("deep playmaker", {"passing": 2.5, "vision": 2, "composure": 1, "tackling": -1.5})),
    "CM": (("box-to-box", {"stamina": 2.5, "work_rate": 2, "tackling": 1, "off_the_ball": 1, "vision": -1}),
           ("playmaker", {"vision": 2.5, "passing": 1.5, "technique": 1, "stamina": -1, "tackling": -1.5}),
           ("carrier", {"dribbling": 2, "pace": 1.5, "long_shots": 1, "positioning": -1})),
    "AM": (("playmaker", {"vision": 2, "passing": 1.5, "set_pieces": 1.5, "pace": -1}),
           ("shadow striker", {"finishing": 2.5, "off_the_ball": 2, "vision": -1, "passing": -1})),
    "W": (("wide winger", {"crossing": 2.5, "pace": 1, "finishing": -1}),
          ("inverted winger", {"finishing": 2, "long_shots": 1.5, "crossing": -1.5})),
    "ST": (("pace forward", {"pace": 2.5, "acceleration": 2, "heading": -1.5, "strength": -1}),
           ("target man", {"heading": 2.5, "strength": 2.5, "jumping": 2, "pace": -2, "dribbling": -1}),
           ("false nine", {"passing": 2, "vision": 2, "technique": 1.5, "heading": -1.5}),
           ("poacher", {"finishing": 2, "anticipation": 1.5, "passing": -2})),
}


def _uniform(seed: int, ids: np.ndarray, k: int) -> np.ndarray:
    """(n, k) uniforms in [0, 1): splitmix64 of (seed, person id, column); stable across runs and platforms."""
    with np.errstate(over="ignore"):
        x = (ids.astype(np.uint64)[:, None] * np.uint64(0x9E3779B97F4A7C15)
             + np.uint64((int(seed) ^ _SALT) & 0xFFFFFFFFFFFF) * np.uint64(0xD1B54A32D192ED03)
             + (np.arange(1, k + 1, dtype=np.uint64) * np.uint64(0x94D049BB133111EB))[None, :])
        x ^= x >> np.uint64(30)
        x *= np.uint64(0xBF58476D1CE4E5B9)
        x ^= x >> np.uint64(27)
        x *= np.uint64(0x94D049BB133111EB)
        x ^= x >> np.uint64(31)
    return (x >> np.uint64(11)).astype(np.float64) / float(1 << 53)


def _normal(u1: np.ndarray, u2: np.ndarray) -> np.ndarray:
    return np.sqrt(-2.0 * np.log1p(-u1)) * np.cos(2.0 * np.pi * u2)


def attach_facts(w, cat) -> int:
    """Store what the catalog knows about the world's real players (detailed position, height, foot, data tier). Called once
    when a world is created; later data updates never change a running career."""
    pt = w.tables["persons"]
    feet = {"left": 1, "right": 2, "both": 3}
    rows = []
    for pid, height, foot, detail, mv, origin in cat.conn.execute(
            "SELECT e.person_id, e.height_cm, e.foot, e.position_detail, e.market_value, p.origin FROM person_extra e "
            "JOIN persons p ON p.id = e.person_id WHERE p.role = 'player' ORDER BY e.person_id"):
        if str(origin).startswith("synthetic") or not pt.has(int(pid)):
            continue
        h = int(height) if height and 140 <= int(height) <= 215 else 0       # implausible source values stay unknown
        rows.append((int(pid), role_from_detail(detail), h, feet.get(str(foot or "").lower(), 0), 3 if mv else 4))
    if rows:
        a = np.array(rows, dtype=np.int64)
        w.tables["dna"].append(a[:, 0], role=a[:, 1], height=a[:, 2], foot=a[:, 3], tier=a[:, 4])
    return len(rows)


def _facts(w, ids: np.ndarray) -> tuple:
    """(role code, height cm, foot, data tier) per person; zeros where no source fact is stored."""
    t = w.tables["dna"]
    out = [np.zeros(len(ids), dtype=np.int64) for _ in range(4)]
    for i, pid in enumerate(ids.tolist()):
        if t.has(pid):
            r = t.row(pid)
            for k, c in enumerate(("role", "height", "foot", "tier")):
                out[k][i] = int(t.cols[c][r])
    return tuple(out)


def profiles(w, person_ids) -> dict:
    """Full TRUE profiles (simulation use only, never the API): arrays over ``person_ids``."""
    pt = w.tables["persons"]
    ids = np.asarray(person_ids, dtype=np.int64)
    rows = np.array([pt.row(int(p)) for p in ids], dtype=np.int64)
    n = len(ids)
    ability = pt.cols["ability"][rows].astype(np.float64)
    group = pt.cols["position"][rows].astype(np.int64)
    group = np.where((group >= 0) & (group <= 3), group, 2)         # unknown position: modelled as a midfielder
    age = (w.calendar.today - pt.cols["birth_day"][rows].astype(np.float64)) / 365.25
    role_src, height, foot, tier = _facts(w, ids)

    m = len(VISIBLE)
    u = _uniform(w.seed, ids, 2 * m + 2 * len(HIDDEN) + 16)
    role = np.where(role_src > 0, role_src - 1, 0)
    for i in np.nonzero(role_src == 0)[0].tolist():
        opts = _GROUP_ROLES[int(group[i])]
        role[i] = ROLES.index(opts[int(u[i, -1] * len(opts))])
    height = np.where(height > 0, height, np.rint(181 + np.where(role == 0, 8, np.where(role == 1, 5, np.where(role == 7, 2, 0)))
                                                  + 6 * _normal(u[:, -2], u[:, -3])))
    foot = np.where(foot > 0, foot, np.where(u[:, -4] < 0.72, 2, np.where(u[:, -4] < 0.96, 1, 3)))   # 1 left 2 right 3 both

    noise = _normal(u[:, :m], u[:, m:2 * m]) * 1.5
    # shared factors make attributes correlated: a good technician is good at several technical things
    f_tech, f_phys, f_ment = (_normal(u[:, -5 - 2 * k], u[:, -6 - 2 * k]) for k in range(3))
    for block, f in ((TECHNICAL, f_tech), (PHYSICAL, f_phys), (MENTAL, f_ment)):
        noise[:, [_IX[a] for a in block]] += 0.9 * f[:, None]

    values = np.zeros((n, m))
    weights = np.zeros((n, m))
    arche = []
    mix_u = u[:, -16:-12]
    for i in range(n):
        name = ROLES[int(role[i])]
        off, wt = _ROLE_DEF[name]
        kinds = ARCHETYPES[name]
        share = mix_u[i, :len(kinds)] ** 3 + 0.02                  # cubed: usually one dominant style
        if name == "ST":                                            # height pulls a forward toward or away from target man
            share[1] *= float(np.clip((height[i] - 178) / 6.0, 0.1, 2.5))
        share = share / share.sum()
        # penalties for skills outside the role shrink with the level (a weak centre-back is not a 1 at finishing); an
        # outfield player's goalkeeping stays near the floor
        shrink = float(np.clip(ability[i] / 130.0, 0.35, 1.0))
        v = np.where((off < 0) & ~_GK_COL, off * shrink, off) + noise[i] * np.sqrt(shrink)
        for s, (_, delta) in zip(share, kinds):
            for a, d in delta.items():
                v[_IX[a]] += s * d * 1.4
        values[i], weights[i] = v, wt
        arche.append([(kinds[j][0], round(float(share[j]), 3)) for j in np.argsort(-share, kind="stable")])

    ix = lambda *names: [_IX[a] for a in names]                    # noqa: E731
    old, young = np.clip(age - 30, 0, None), np.clip(21 - age, 0, None)
    values[:, ix("pace", "acceleration", "agility", "stamina")] -= (0.45 * old)[:, None]
    values[:, ix("anticipation", "decisions", "positioning", "composure", "leadership")] += np.clip((age - 25) * 0.25, -2, 2)[:, None]
    values[:, ix("strength", "stamina")] -= (0.5 * young)[:, None]
    tall = (height - 181) / 6.0
    values[:, ix("jumping", "heading", "strength", "aerial_command")] += (0.7 * tall)[:, None]
    values[:, ix("agility", "balance", "acceleration")] -= (0.4 * tall)[:, None]

    # CA consistency: shift all attributes so the role-weighted mean equals ability/10 (repeated: clipping moves the mean)
    target = np.clip(ability / 10.0, 1.0, 20.0)
    for _ in range(3):
        mean = (np.clip(values, 1, 20) * weights).sum(1) / weights.sum(1)
        values += (target - mean)[:, None]
    values = np.clip(values, 1.0, 20.0)

    h0 = 2 * m
    hidden = np.clip(np.rint(11 + 3.2 * _normal(u[:, h0:h0 + len(HIDDEN)], u[:, h0 + len(HIDDEN):h0 + 2 * len(HIDDEN)])), 1, 20)
    tiers = np.where(tier > 0, tier, np.where(pt.cols["origin"][rows] == 0, 5, 4))
    return {"ids": ids, "values": values, "hidden": hidden.astype(np.int16), "role": role, "height": height.astype(np.int64),
            "height_known": _facts(w, ids)[1] > 0, "foot": foot.astype(np.int64), "archetypes": arche, "tier": tiers, "age": age,
            "weights": weights}


# data tiers (plan 5.5). A/B need match statistics: none imported, so no player has them yet.
TIERS = {1: "A: detailed statistics from several sources", 2: "B: detailed statistics from one source",
         3: "C: basic facts and market value, no match statistics", 4: "D: biography, position and club only",
         5: "E: generated player"}
_SPREAD = {1: 0.7, 2: 1.0, 3: 1.5, 4: 2.0, 5: 1.5}
_FEET = {1: "left", 2: "right", 3: "both"}


def public_profile(w, person_id: int, public_error: float) -> dict:
    """What the game may show. ``public_error``: the persistent error of the person's public rating on the 1-20 scale
    (the same one the rating uses, so the two agree); each attribute gets a further persistent error that grows with the
    uncertainty of the data tier. No hidden trait, ability or potential is included."""
    p = profiles(w, [person_id])
    tier = int(p["tier"][0])
    u = _uniform(w.seed ^ 0x5EE, p["ids"], 2 * len(VISIBLE))
    err = float(public_error) + _SPREAD[tier] * _normal(u[:, :len(VISIBLE)], u[:, len(VISIBLE):])[0]
    shown = np.clip(np.rint(p["values"][0] + err), 1, 20).astype(int)
    role = ROLES[int(p["role"][0])]
    blocks = {"technical": TECHNICAL, "mental": MENTAL, "physical": PHYSICAL}
    if role == "GK":
        blocks = {"goalkeeping": GOALKEEPING, "mental": MENTAL, "physical": PHYSICAL}
    return {"model": MODEL_VERSION, "role": role, "foot": _FEET[int(p["foot"][0])],
            "height_cm": int(p["height"][0]) if p["height_known"][0] else None,
            "styles": [name for name, share in p["archetypes"][0] if share >= 0.25][:2],
            "attributes": {k: {a: int(shown[_IX[a]]) for a in names} for k, names in blocks.items()},
            "data_tier": TIERS[tier], "uncertainty": round(_SPREAD[tier] + 1.0, 1),
            "note": "Modelled estimate, not measured: no match statistics are used. Values are the public view and can be wrong."}
