"""Pure-Python reference implementations used to cross-check the SQL marts."""

from __future__ import annotations

import math
import re
import statistics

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


def winrate_var(wins: int, losses: int, draws: int) -> float:
    """Sampling variance of the mean match score (1 / 0.5 / 0), computed from the outcomes."""
    scores = [1.0] * wins + [0.5] * draws + [0.0] * losses
    return statistics.pvariance(scores) / len(scores)


def ev_se(a, shares, counts, min_matches, field):
    """SE of ev over `field`: sqrt(sum w_b^2 Var(p_ab)); mirrors / thin pairs add nothing.
    counts: {(a, b): (wins, losses, draws)} from a's seat."""
    total = sum(shares[b] for b in field)
    var = 0.0
    for b in field:
        wld = counts.get((a, b))
        if b == a or wld is None or sum(wld) < min_matches:
            continue
        var += (shares[b] / total) ** 2 * winrate_var(*wld)
    return math.sqrt(var)


def field_weights(decks, event_cap, week_cap):
    """decks: list of (week, event, archetype). Returns per-deck weights (D19):
    event weight = min(1, event_cap / event size); then each week's total is capped at week_cap."""
    from collections import Counter

    event_n = Counter(e for _, e, _ in decks)
    ew = [min(1.0, event_cap / event_n[e]) for _, e, _ in decks]
    week_tot = Counter()
    for (w, _, _), x in zip(decks, ew, strict=True):
        week_tot[w] += x
    return [x * min(1.0, week_cap / week_tot[w]) for (w, _, _), x in zip(decks, ew, strict=True)]


def weighted_shares(decks, weights):
    total = sum(weights)
    out = {}
    for (_, _, a), x in zip(decks, weights, strict=True):
        out[a] = out.get(a, 0.0) + x / total
    return out


def shrink(wins: int, losses: int, draws: int, k: float) -> tuple[float, float]:
    """Posterior mean and variance of a Beta(k/2, k/2) prior updated with W/L/D (draws = half)."""
    a, b = wins + 0.5 * draws + k / 2, losses + 0.5 * draws + k / 2
    return a / (a + b), a * b / ((a + b) ** 2 * (a + b + 1))


def empirical_k(pairs, min_n=10, lo=2.0, hi=500.0, fallback=40.0) -> float:
    """pairs: iterable of (wins, losses, draws). Method of moments around 0.5 (D22)."""
    rows = [(w, l_, d) for w, l_, d in pairs if w + l_ + d >= min_n]
    if not rows:
        return fallback
    ps = [((w + 0.5 * d) / (w + l_ + d), w + l_ + d) for w, l_, d in rows]
    observed = sum((p - 0.5) ** 2 for p, _ in ps) / len(ps)
    noise = sum(p * (1 - p) / n for p, n in ps) / len(ps)
    tau2 = max(observed - noise, 1e-6)
    return min(hi, max(lo, 0.25 / tau2 - 1))


def mean_score_var(scores: list[float]) -> tuple[float, float]:
    """(mean, variance of the mean) for match scores 1 / 0.5 / 0 (population variance / n)."""
    return statistics.fmean(scores), statistics.pvariance(scores) / len(scores)


def sideboard_lift(with_card: list[float], without: list[float], z: float = Z):
    """D26: (lift, se, lb, ub) of the mean match score with vs without a sideboard card."""
    p1, v1 = mean_score_var(with_card)
    p0, v0 = mean_score_var(without)
    se = math.sqrt(v1 + v0)
    lift = p1 - p0
    return lift, se, lift - z * se, lift + z * se


WUBRG = "WUBRG"


def card_cast_colors(mana_cost: str, colors: str) -> tuple[str, str]:
    """D27: (cast_colors, hybrid_colors) from a Scryfall mana cost.
    Phyrexian and two-brid symbols need nothing; hybrid symbols go to hybrid_colors;
    an empty cost falls back to the card's colours."""
    symbols = re.findall(r"\{([^}]+)\}", mana_cost)
    paid = [s for s in symbols if "P" not in s and not any(ch.isdigit() for ch in s)]
    plain = colors if mana_cost == "" else "".join(s for s in paid if "/" not in s)
    hybrid = "".join(s for s in paid if "/" in s)
    return "".join(c for c in WUBRG if c in plain), "".join(c for c in WUBRG if c in hybrid)


def card_fits(cast_colors: str, hybrid_colors: str, chosen: str) -> bool:
    """D27: a card fits the chosen colours if all strict needs are covered and, when it has
    hybrid symbols, one of their colours is chosen."""
    return set(cast_colors) <= set(chosen) and (
        not hybrid_colors or bool(set(hybrid_colors) & set(chosen))
    )


def archetype_colors(deck_needs: list[str], min_share: float = 0.5) -> tuple[str, dict]:
    """D27: (colors, {colour: share}) for an archetype from each deck's strict colour needs."""
    shares = {c: sum(c in n for n in deck_needs) / len(deck_needs) for c in WUBRG}
    return "".join(c for c in WUBRG if shares[c] >= min_share), shares


def finish_points(
    platform: str,
    event_type: str,
    standing: int | None,
    wins: int | None,
    player_count: int | None,
    is_pro_tour: bool = False,
    include_leagues: bool = False,
) -> int:
    """D28: points one public deck earns from its finish."""
    if platform == "mtgo" and event_type == "league":
        return 1 if include_leagues else 0
    if platform == "mtgo" and event_type == "preliminary":
        return {3: 1, 4: 2}.get(wins or 0, 3 if (wins or 0) >= 5 else 0)
    if standing is None:
        return 0
    n = player_count or 0
    if platform == "mtgo":
        base = 3 if standing <= 8 else 2 if standing <= 16 else 1 if standing <= 32 else 0
        return base + (2 if n >= 400 else 1 if n >= 200 else 0) if base else 0
    if standing > 8:
        return 0
    if is_pro_tour:
        return 5
    return 1 if n <= 32 else 2 if n <= 128 else 3 if n <= 512 else 4


def qs_round(x: float) -> int:
    """D28: round up unless the decimal part is below .20 (Quiet Speculation's rule)."""
    whole = math.floor(x)
    return whole if x - whole < 0.2 else whole + 1


def sd_tiers(values: dict[str, float]) -> dict[str, int | None]:
    """D28: tiers from the mean and sample SD over all values, as whole-number cut-offs.
    start = qs_round(mean), step = qs_round(sd): tier 3 is start..start+step, tier 2 the next
    step (from start+step+1), tier 1 from start+2*step+2; below start is untiered (None)."""
    vals = list(values.values())
    start = qs_round(statistics.fmean(vals))
    step = qs_round(statistics.stdev(vals)) if len(vals) > 1 else 0

    def tier(v):
        if v >= start + 2 * step + 2:
            return 1
        if v >= start + step + 1:
            return 2
        return 3 if v >= start else None

    return {k: tier(v) for k, v in values.items()}


def composite_tier(tiers: list[int | None]) -> float:
    """D28: mean of the four platform tiers, a missing tier counting as 4."""
    return statistics.fmean(4 if t is None else t for t in tiers)


def ext_share_comparison(
    ext_share: float, our_lists: int, week_lists: int, flag_pts: float = 2.0
) -> tuple[float | None, float | None, bool]:
    """D29: our share of the week's MTGO Challenge Top 32 lists (percentage points), the gap to an
    external report's share, and whether the gap is big enough to flag."""
    if week_lists == 0:
        return None, None, False
    ours = 100.0 * our_lists / week_lists
    gap = ours - ext_share
    return ours, gap, abs(gap) > flag_pts
