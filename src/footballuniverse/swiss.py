"""League-phase ("Swiss model") draw and matchday allocation, as data-driven as the regulation allows.

``draw``: clubs in seed order are cut into ``pots`` equal pots; every club meets ``per_pot`` opponents from every pot (itself
included). ``per_pot == 2``: one at home and one away per pot (UCL/UEL 2024-); ``per_pot == 1``: home/away is balanced over
all matches (UECL 2024-: 3 home, 3 away), by orienting the opponent graph along Euler circuits.
Constraints: no opponent from the club's own association, at most ``max_same`` opponents from one association, no
politically prohibited pairing. The search is randomised backtracking driven by the world's RNG stream (reproducible);
if it ever fails it restarts, and only after many restarts relaxes ``max_same`` by one (returned, so the caller logs it).

``matchdays``: splits the matches into rounds in which every club plays once (an edge colouring of a regular graph) by
peeling random perfect matchings with backtracking and restarts. UEFA's further scheduling rules (no more than two
consecutive home/away games, same-city clubs on different days, broadcast slots) are NOT modelled.
"""
from __future__ import annotations


class DrawFailed(RuntimeError):
    pass


def _ok_pair(a, b, assoc, opp_assoc, max_same, prohibited) -> bool:
    ca, cb = assoc[a], assoc[b]
    if (ca == cb and max_same < 99) or frozenset((ca, cb)) in prohibited:
        return False
    if opp_assoc[a].get(cb, 0) >= max_same or opp_assoc[b].get(ca, 0) >= max_same:
        return False
    return True


def _add(a, b, assoc, opp_assoc, opps, d=1):
    opp_assoc[a][assoc[b]] = opp_assoc[a].get(assoc[b], 0) + d
    opp_assoc[b][assoc[a]] = opp_assoc[b].get(assoc[a], 0) + d
    if d > 0:
        opps[a].add(b); opps[b].add(a)
    else:
        opps[a].discard(b); opps[b].discard(a)


def _bijection(rng, src, dst, assoc, opp_assoc, opps, max_same, prohibited, home_src: bool, out: list, budget: list) -> bool:
    """Match every club of ``src`` to a distinct club of ``dst`` (new opponents only). Edges appended to ``out``."""
    order = [src[i] for i in rng.permutation(len(src))]
    used = set()

    def go(k):
        budget[0] -= 1
        if budget[0] < 0:
            return False
        if k == len(order):
            return True
        a = order[k]
        for j in rng.permutation(len(dst)).tolist():
            b = dst[j]
            if b in used or b == a or b in opps[a] or not _ok_pair(a, b, assoc, opp_assoc, max_same, prohibited):
                continue
            used.add(b); _add(a, b, assoc, opp_assoc, opps); out.append((a, b) if home_src else (b, a))
            if go(k + 1):
                return True
            used.discard(b); _add(a, b, assoc, opp_assoc, opps, -1); out.pop()
        return False

    return go(0)


def _cycle_perm(rng, pot, assoc, opp_assoc, opps, max_same, prohibited, out, budget) -> bool:
    """Within one pot, per_pot == 2: a permutation without fixed points or 2-cycles; i hosts pi(i)."""
    order = [pot[i] for i in rng.permutation(len(pot))]
    img, pre = {}, {}

    def go(k):
        budget[0] -= 1
        if budget[0] < 0:
            return False
        if k == len(order):
            return True
        a = order[k]
        for j in rng.permutation(len(pot)).tolist():
            b = pot[j]
            if b == a or b in pre or pre.get(a) == b or b in opps[a] or not _ok_pair(a, b, assoc, opp_assoc, max_same, prohibited):
                continue
            img[a], pre[b] = b, a
            _add(a, b, assoc, opp_assoc, opps); out.append((a, b))
            if go(k + 1):
                return True
            del img[a], pre[b]
            _add(a, b, assoc, opp_assoc, opps, -1); out.pop()
        return False

    return go(0)


def _pot_matching(rng, pot, assoc, opp_assoc, opps, max_same, prohibited, out, budget) -> bool:
    """Within one pot, per_pot == 1: a perfect matching (orientation decided later)."""
    free = set(pot)

    def go():
        budget[0] -= 1
        if budget[0] < 0:
            return False
        if not free:
            return True
        a = sorted(free)[0]
        free.discard(a)
        cands = sorted(free)
        for j in rng.permutation(len(cands)).tolist():
            b = cands[j]
            if b in opps[a] or not _ok_pair(a, b, assoc, opp_assoc, max_same, prohibited):
                continue
            free.discard(b); _add(a, b, assoc, opp_assoc, opps); out.append((a, b))
            if go():
                return True
            free.add(b); _add(a, b, assoc, opp_assoc, opps, -1); out.pop()
        free.add(a)
        return False

    return go()


def _euler_orient(edges: list) -> list:
    """Orient an undirected graph with even degrees so that every vertex has in-degree == out-degree (Hierholzer)."""
    adj: dict = {}
    for i, (a, b) in enumerate(edges):
        adj.setdefault(a, []).append((b, i)); adj.setdefault(b, []).append((a, i))
    used = [False] * len(edges)
    out = []
    ptr = {v: 0 for v in adj}
    for start in sorted(adj):
        stack = [start]
        while stack:
            v = stack[-1]
            while ptr[v] < len(adj[v]) and used[adj[v][ptr[v]][1]]:
                ptr[v] += 1
            if ptr[v] == len(adj[v]):
                stack.pop()
                continue
            u, i = adj[v][ptr[v]]
            used[i] = True
            out.append((v, u))                         # traverse v -> u: v hosts
            stack.append(u)
    return out


def draw(rng, clubs: list, assoc: dict, pots: int, per_pot: int, max_same: int = 2, prohibited=(), restarts: int = 400) -> tuple:
    """(matches [(home, away)], max_same actually used). ``clubs`` in seed order (pot 1 first)."""
    n = len(clubs)
    if n % pots:
        raise DrawFailed(f"{n} clubs cannot be split into {pots} equal pots")
    size = n // pots
    pl = [list(clubs[k * size:(k + 1) * size]) for k in range(pots)]
    prohibited = {frozenset(p) for p in prohibited}
    for ms in (max_same, max_same + 1, max_same + 2, 99):          # 99 = last resort: even same-association pairs (caller logs)
        for _ in range(restarts):
            opp_assoc = {c: {} for c in clubs}
            opps = {c: set() for c in clubs}
            out: list = []
            budget = [100000]
            ok = True
            for p in range(pots):
                for q in range(p, pots):
                    if per_pot == 2:
                        if p == q:
                            ok = _cycle_perm(rng, pl[p], assoc, opp_assoc, opps, ms, prohibited, out, budget)
                        else:
                            ok = (_bijection(rng, pl[p], pl[q], assoc, opp_assoc, opps, ms, prohibited, True, out, budget)
                                  and _bijection(rng, pl[p], pl[q], assoc, opp_assoc, opps, ms, prohibited, False, out, budget))
                    else:
                        if p == q:
                            ok = _pot_matching(rng, pl[p], assoc, opp_assoc, opps, ms, prohibited, out, budget)
                        else:
                            ok = _bijection(rng, pl[p], pl[q], assoc, opp_assoc, opps, ms, prohibited, True, out, budget)
                    if not ok:
                        break
                if not ok:
                    break
            if ok:
                if per_pot == 1:
                    out = _euler_orient(out)
                return out, ms
    raise DrawFailed("no valid league-phase draw found")


def _perfect_matching(rng, verts: list, adj: dict, budget: list):
    """A perfect matching of the graph induced on ``verts`` using edge ids in ``adj[v] = [(u, edge id)]``."""
    free = set(verts)
    chosen = []

    def go():
        budget[0] -= 1
        if budget[0] < 0:
            return False
        if not free:
            return True
        # most constrained vertex first
        v = min(free, key=lambda x: (sum(1 for u, _ in adj[x] if u in free), x))
        cand = [(u, e) for u, e in adj[v] if u in free]
        if not cand:
            return False
        free.discard(v)
        for j in rng.permutation(len(cand)).tolist():
            u, e = cand[j]
            free.discard(u); chosen.append(e)
            if go():
                return True
            free.add(u); chosen.pop()
        free.add(v)
        return False

    return chosen if go() else None


def matchdays(rng, matches: list, rounds: int, restarts: int = 300) -> list:
    """[[match index, ...] per matchday]: every club exactly once per matchday."""
    clubs = sorted({c for m in matches for c in m})
    for _ in range(restarts):
        remaining = set(range(len(matches)))
        out = []
        budget = [200000]
        ok = True
        for _r in range(rounds):
            adj = {c: [] for c in clubs}
            for e in sorted(remaining):
                a, b = matches[e]
                adj[a].append((b, e)); adj[b].append((a, e))
            pm = _perfect_matching(rng, clubs, adj, budget)
            if pm is None:
                ok = False
                break
            out.append(sorted(pm))
            remaining -= set(pm)
        if ok and not remaining:
            return out
    raise DrawFailed("league-phase matches could not be split into matchdays")
