"""Short-cycle purchasing decisions. All priors and costs are demo assumptions."""
from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil
from bisect import bisect_right
from collections import defaultdict

# Daily delivery only. Synthetic prices and demand, not survey data.
# Name, cost per piece, daily units from July to June.
DAILY = {
    "NASI_AYAM": ("Nasi ayam", 10000, [30, 35, 24, 38, 33, 19, 30, 36, 26, 34, 40, 20]),
    "NASI_KUNING": ("Nasi kuning", 7000, [34, 42, 40, 35, 39, 22, 43, 35, 38, 40, 32, 25]),
    "RISOL": ("Risol sayur", 3000, [42, 48, 35, 43, 50, 32, 45, 48, 38, 42, 50, 32]),
    "BUAH": ("Buah potong", 5000, [28, 35, 32, 38, 33, 20, 28, 32, 30, 28, 36, 18]),
}


def shopping_skus(skus):
    """Extend the short-cycle catalogue without altering monthly benchmarks."""
    calendar = skus[0]["history"]
    fresh = []
    for key, (name, price, rates) in DAILY.items():
        history = [dict(active_days=h["active_days"], unit_price=price,
                        qty=rate * h["active_days"]) for rate, h in zip(rates, calendar, strict=True)]
        fresh.append(dict(daily_menu=True, sku_id=key, name=name, unit_cost_rp=price, history=history))
    return skus + fresh


# Name, order lot in pieces, cost fraction lost on surplus.
CATALOG = {
    **{key: (name, 5, 1.) for key, (name, _, _) in DAILY.items()},
    "RTI_GND": ("Roti gandum", 1, 1.0),
    "SSU_UHT": ("Susu UHT", 12, .08),
    "BENG_WFR": ("Wafer cokelat", 20, .05),
    "AQUA_600": ("Air mineral", 24, .03),
    "TEH_GLS": ("Teh gelas", 24, .04),
}
ANSWERS = ("Habis lebih awal", "Habis pas", "Sisa sedikit", "Sisa banyak")
THRESHOLD = 9000
LEGACY_THRESHOLD = 10000
MARGIN = .30
# Planning preference, never counted as actual money lost in the simulator.
PREVIOUS_WEIGHT = 10000
SHORTAGE_WEIGHT = 40000
WASTE_WEIGHT = 5000


@dataclass(frozen=True)
class Item:
    key: str
    demand: float
    supply: int
    price: int
    scans: int = 0

    def outcomes(self):
        # Half the time demand persists, otherwise it returns to a broad prior.
        for step in range(11):
            previous = round(self.demand * (.5 + step / 10))
            left = max(0, self.supply - previous)
            signal = (0 if previous > self.supply else 1 if not left else
                      2 if left <= self.supply / 4 else 3)
            for future in (previous, self.demand * .65, self.demand, self.demand * 1.35):
                yield round(future) - (0 if self.key in DAILY else left), signal


def from_ledger(skus, records, days):
    items = []
    for sku in skus:
        key = sku["sku_id"]
        if key not in CATALOG:
            continue
        by_date = {}
        for record in records:
            for row in record["items"]:
                if (row["matched_sku_id"] != key or row["unit_std"] != "pcs"
                        or row["qty_std"] <= 0 or row["unit_cost_rp"] <= 0):
                    continue
                try:
                    day = date.fromisoformat(record["receipt"]["date"])
                except (ValueError, TypeError):
                    continue
                qty, total = by_date.get(day, (0, 0))
                by_date[day] = qty + row["qty_std"], total + row["line_total_rp"]
        dates = sorted(by_date)
        rates = []
        for start, end in zip(dates, dates[1:]):
            gap = (end - start).days
            if gap <= 30:
                active = sum((start + timedelta(i)).weekday() < 5 for i in range(gap))
                if active and by_date[start][0] <= 1000:
                    rates.append(by_date[start][0] / active)
        hist = sku["history"]
        base = sum(h["qty"] for h in hist) / sum(h["active_days"] for h in hist)
        recent = rates[-3:]
        rate = (base + sum(recent)) / (1 + len(recent))
        qty, price = round(base * (1 if key in DAILY else 3)), sku["unit_cost_rp"]
        if dates:
            qty, total = by_date[dates[-1]]
            price = max(1, round(total / qty))
        items.append(Item(key, rate * (1 if key in DAILY else days), round(qty), int(price), len(dates)))
    return items


def prior(item):
    outcomes = list(item.outcomes())
    return [(n, signal, weight / 66) for (n, signal), weight in
            zip(outcomes, [3, 1, 1, 1] * 11)]


def predictive(item):
    """Smooth demand over adjacent levels instead of concentrating mass at the mean."""
    mass = defaultdict(float)
    for step in range(19):
        prev = round(item.demand * (.55 + step * .05))
        left = max(0, item.supply - prev)
        signal = 0 if prev > item.supply else 1 if not left else 2 if left <= item.supply / 4 else 3
        carry = 0 if item.key in DAILY else left
        for change in (-.12, -.06, 0, .06, .12):
            mass[round(prev * (1 + change)) - carry, signal] += .6 / (19 * 5)
        for level in range(19):
            mass[round(item.demand * (.55 + level * .05)) - carry, signal] += .4 / (19 * 19)
    return [(n, s, p) for (n, s), p in mass.items()]


def updates(distribution):
    for answer in range(4):
        joint = [(n, s, p * (.85 if s == answer else .05)) for n, s, p in distribution]
        probability = sum(w for _, _, w in joint)
        yield probability, [(n, s, w / probability) for n, s, w in joint]


def options(item, distribution, budget, weight=0, waste_weight=0):
    _, lot, penalty = CATALOG[item.key]
    needs = [n for n, _, _ in distribution]
    limit = min(max(0, ceil(max(needs) / lot)), budget // (lot * item.price))
    best = float("inf")
    for packs in range(limit + 1):
        q = packs * lot
        loss = sum(w * max((n - q) * MARGIN, (q - n) * penalty)
                   for n, _, w in distribution)
        risk = sum(w for n, _, w in distribution if n > q)
        score = loss * item.price + weight * risk
        if waste_weight and penalty == 1:
            # Count edible units, independent of price. Durable surplus only incurs holding cost.
            score += waste_weight * sum(w * (q - n) for n, _, w in distribution if q > n)
        if score < best:
            yield q * item.price, score, q
            best = score


def frontier_for(groups, budget, frontier=None):
    """Exact multiple-choice knapsack. Drop dominated partial baskets."""
    if frontier is None:
        frontier = [(0, 0., ())]
    for choices in groups:
        best = float("inf")
        candidates = sorted((spent + cost, loss + risk, basket + (qty,))
                            for spent, loss, basket in frontier
                            for cost, risk, qty in choices if spent + cost <= budget)
        frontier = []
        for candidate in candidates:
            if candidate[1] < best:
                best = candidate[1]
                frontier.append(candidate)
    return frontier


def solve(groups, budget):
    return frontier_for(groups, budget)[-1]


def decisions(items, budget, *, legacy=False, service_only=False, previous=None):
    weight = PREVIOUS_WEIGHT if service_only else SHORTAGE_WEIGHT
    waste_weight = 0 if legacy or service_only else WASTE_WEIGHT
    if legacy:
        weight = 0
    distributions = [prior(i) if legacy else predictive(i) for i in items]
    groups = [list(options(i, d, budget, weight, waste_weight)) for i, d in zip(items, distributions)]
    prefixes = [frontier_for([], budget)]
    for group in groups:
        prefixes.append(frontier_for([group], budget, prefixes[-1]))
    base = prefixes[-1][-1]
    branches, values = [], []
    for i, item in enumerate(items):
        # Only one product's posterior changes. Reuse the other products' frontier.
        others = frontier_for(groups[i+1:], budget, prefixes[i])
        costs = [x[0] for x in others]
        expected, plans = 0., []
        for probability, posterior in updates(distributions[i]):
            candidates = []
            for spend, score, qty in options(item, posterior, budget, weight, waste_weight):
                cost, rest, basket = others[bisect_right(costs, budget-spend) - 1]
                candidates.append((score + rest, spend + cost, basket[:i] + (qty,) + basket[i:]))
            score, spend, basket = min(candidates)
            expected += probability * score
            plans.append((spend, score, basket))
        branches.append(plans)
        values.append(max(0, base[1] - expected))
    top = max(range(len(items)), key=values.__getitem__)
    threshold = LEGACY_THRESHOLD if legacy else THRESHOLD
    question = top if values[top] > threshold else None
    if not legacy and question is not None:
        # Never add an interaction where the previous policy would have stayed silent.
        if previous is None:
            previous = decisions(items, budget, legacy=service_only, service_only=not service_only)
        if previous[3] is None:
            question = None
    return base, branches, values, question


def recommend(skus, records, body):
    budget, days = int(body.get("budget", 1600000)), int(body.get("days", 3))
    if not 0 <= budget <= 5000000 or not 1 <= days <= 5:
        raise ValueError("Periksa anggaran dan hari buka.")
    items = from_ledger(skus, records, days)
    from .fresh import reallocate
    reference = decisions(items, budget)
    base, branches, values, top = reallocate(items, budget, reference)
    answer = body.get("answer")
    plan = base
    if answer is not None:
        if (top is None or body.get("key") != items[top].key or
                type(answer) is not int or answer not in range(4)):
            raise ValueError("Rencana berubah. Muat ulang.")
        plan = branches[top][answer]
    original = reference[0] if answer is None else reference[1][top][answer]
    return dict(threshold=THRESHOLD, total=plan[0], before=base[0], answers=ANSWERS,
                question=None if top is None else items[top].key,
                value=0 if top is None else round(values[top]),
                rows=[dict(key=i.key, name=CATALOG[i.key][0], pack=CATALOG[i.key][1],
                           reference=ref, daily=i.key in DAILY, price=i.price, supply=i.supply, scans=i.scans, qty=q, before=b)
                      for i, q, b, ref in zip(items, plan[2], base[2], original[2])])
