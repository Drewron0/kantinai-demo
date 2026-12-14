"""Local reallocation with explicit no-regression checks against an existing basket."""
from collections import defaultdict
from functools import lru_cache

import numpy as np

from .adaptive import CATALOG, DAILY, MARGIN, updates


@lru_cache(maxsize=256)
def forecast(item):
    """Integrate both persistent and changing demand, using only decision-time inputs."""
    levels = [item.demand * (.55 + .9 * (j + .5) / 61) for j in range(61)]
    changes = [.85 + .30 * (r + .5) / 13 for r in range(13)]
    independent = defaultdict(float)
    for level in levels:
        for change in changes:
            independent[round(level * change)] += 1 / (len(levels) * len(changes))

    mass = defaultdict(float)
    for level in levels:
        previous = round(level)
        left = max(0, item.supply - previous)
        signal = (0 if previous > item.supply else 1 if not left else
                  2 if left <= item.supply / 4 else 3)
        carry = 0 if item.key in DAILY else left
        for change in changes:
            mass[round(level * change) - carry, signal] += .65 / (len(levels) * len(changes))
        for qty, probability in independent.items():
            mass[qty - carry, signal] += .35 * probability / len(levels)
    return tuple((n, s, p) for (n, s), p in mass.items())


@lru_cache(maxsize=2048)
def nearby(item, original, answer):
    """Rows: purchase cost, financial loss, quantity, surplus, shortage probability."""
    dist = forecast(item)
    if answer is not None:
        dist = list(updates(dist))[answer][1]
    _, lot, holding = CATALOG[item.key]
    radius = 6 if lot == 1 else lot
    rows = []
    for qty in range(max(0, original - radius), original + radius + 1, lot):
        surplus = sum(p * (qty - n) for n, _, p in dist if qty > n)
        missed = sum(p * (n - qty) for n, _, p in dist if n > qty)
        risk = sum(p for n, _, p in dist if n > qty)
        loss = item.price * (surplus * holding + missed * MARGIN)
        rows.append((qty * item.price, loss, qty, surplus, risk))
    return np.array(rows)


def grid(groups, indices):
    if not indices:
        return np.zeros((1, 5)), np.zeros((1, 0))
    choices = [groups[i] for i in indices]
    positions = np.indices([len(g) for g in choices]).reshape(len(indices), -1)
    rows = [g[k] for g, k in zip(choices, positions)]
    return sum(rows), np.stack([r[:, 2] for r in rows], axis=1)


def refine(items, budget, plan, index=None, answer=None):
    """Evaluate neighboring whole lots with the same information as the reference."""
    original = plan[2]
    groups = [nearby(item, original[i], answer if i == index else None)
              for i, item in enumerate(items)]
    fresh = [i for i, item in enumerate(items) if CATALOG[item.key][2] == 1]
    durable = [i for i in range(len(items)) if i not in fresh]
    f, fq = grid(groups, fresh)
    d, dq = grid(groups, durable)
    reference = np.array(original)
    baseline = f[(fq == reference[fresh]).all(axis=1)][0]
    other = d[(dq == reference[durable]).all(axis=1)][0]
    limit = baseline[1] + other[1]
    # The reference is always feasible, even when no change helps.
    ok = (f[:, 3] <= baseline[3] + 1e-9) & (f[:, 4] <= baseline[4] + 1e-9)
    f, fq = f[ok], fq[ok]
    fi, di = np.where((f[:, 0, None] + d[:, 0] <= budget) &
                      (f[:, 1, None] + d[:, 1] <= limit + 1e-8))
    loss = f[fi, 1] + d[di, 1]
    # Tie-break among feasible moves. These weights never enter reported rupiah loss.
    rank = loss + 400000 * f[fi, 4] + 90000 * f[fi, 3] + 20000 * d[di, 4]
    best = int(rank.argmin())
    i, j = fi[best], di[best]
    if not (loss[best] < limit - 1e-8 or f[i, 3] < baseline[3] - 1e-9
            or f[i, 4] < baseline[4] - 1e-9):
        return plan
    basket = reference.copy()
    basket[fresh], basket[durable] = fq[i], dq[j]
    return int(f[i, 0] + d[j, 0]), float(rank[best]), tuple(map(int, basket))


def reallocate(items, budget, reference, all_questions=False):
    """Keep the previous question and skip policy, then improve the action only."""
    base, branches, values, top = reference
    revised = list(branches)
    for i in range(len(items)):
        if all_questions or i == top:
            revised[i] = [refine(items, budget, plan, i, k)
                          for k, plan in enumerate(branches[i])]
    return refine(items, budget, base), revised, values, top
