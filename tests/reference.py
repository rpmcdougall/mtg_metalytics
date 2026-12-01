"""Pure-Python reference implementations used to cross-check the SQL marts."""

from __future__ import annotations

import math

Z = 1.96


def wilson_lower_bound(p: float, n: int, z: float = Z) -> float:
    if n == 0:
        return 0.0
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / denom


def effective_wr(a, b, matrix, min_matches):
    """matrix: {(a, b): (win_rate, matches)}; 0.5 for mirrors, Unknown, or thin samples."""
    wr, n = matrix.get((a, b), (None, 0))
    return wr if n >= min_matches else 0.5


def ev(a, shares, matrix, min_matches, field=None):
    field = field or list(shares)
    total = sum(shares[b] for b in field)
    return sum(shares[b] * effective_wr(a, b, matrix, min_matches) for b in field) / total


def replicator(shares, matrix, min_matches, rounds):
    cur = dict(shares)
    for _ in range(rounds):
        fitness = {a: cur[a] * ev(a, cur, matrix, min_matches) for a in cur}
        total = sum(fitness.values())
        cur = {a: f / total for a, f in fitness.items()}
    return cur
