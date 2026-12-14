"""Short-cycle purchasing decisions. All priors and costs are demo assumptions."""
from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil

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
THRESHOLD = 10000
MARGIN = .30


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


def updates(distribution):
    for answer in range(4):
        joint = [(n, s, p * (.85 if s == answer else .05)) for n, s, p in distribution]
        probability = sum(w for _, _, w in joint)
        yield probability, [(n, s, w / probability) for n, s, w in joint]


def options(item, distribution, budget):
    _, lot, penalty = CATALOG[item.key]
    needs = [n for n, _, _ in distribution]
    limit = min(max(0, ceil(max(needs) / lot)), budget // (lot * item.price))
    for packs in range(limit + 1):
        q = packs * lot
        loss = sum(w * max((n - q) * MARGIN, (q - n) * penalty)
                   for n, _, w in distribution)
        yield q * item.price, loss * item.price, q


def solve(groups, budget):
    """Exact multiple-choice knapsack. Drop dominated partial baskets."""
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
    return frontier[-1]


def decisions(items, budget):
    groups = [list(options(item, prior(item), budget)) for item in items]
    base = solve(groups, budget)
    branches, values = [], []
    for i, item in enumerate(items):
        expected, plans = 0., []
        for probability, posterior in updates(prior(item)):
            changed = groups.copy()
            changed[i] = list(options(item, posterior, budget))
            plan = solve(changed, budget)
            expected += probability * plan[1]
            plans.append(plan)
        branches.append(plans)
        values.append(max(0, base[1] - expected))
    top = max(range(len(items)), key=values.__getitem__)
    return base, branches, values, top if values[top] > THRESHOLD else None


def recommend(skus, records, body):
    budget, days = int(body.get("budget", 1600000)), int(body.get("days", 3))
    if not 0 <= budget <= 5000000 or not 1 <= days <= 5:
        raise ValueError("Periksa anggaran dan hari buka.")
    items = from_ledger(skus, records, days)
    base, branches, values, top = decisions(items, budget)
    answer = body.get("answer")
    plan = base
    if answer is not None:
        if (top is None or body.get("key") != items[top].key or
                type(answer) is not int or answer not in range(4)):
            raise ValueError("Rencana berubah. Muat ulang.")
        plan = branches[top][answer]
    return dict(total=plan[0], before=base[0], answers=ANSWERS,
                question=None if top is None else items[top].key,
                value=0 if top is None else round(values[top]),
                rows=[dict(key=i.key, name=CATALOG[i.key][0], pack=CATALOG[i.key][1],
                           daily=i.key in DAILY, price=i.price, supply=i.supply, scans=i.scans, qty=q, before=b)
                      for i, q, b in zip(items, plan[2], base[2])])
