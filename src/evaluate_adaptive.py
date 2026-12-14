"""Run with python -m src.evaluate_adaptive. Paired, independent shopping episodes."""
import json
from pathlib import Path
from random import Random
from statistics import mean, stdev
from .fresh import reallocate
from .adaptive import CATALOG, DAILY, MARGIN, Item, decisions, shopping_skus

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ["Nota saja", "Rutin", "Adaptif"]


def scenarios(skus, daily=False, seed=25122026, ample=False):
    rng = Random(seed)
    for month in range(12):
        for week in range(4):
            items = []
            for sku in skus:
                if sku["sku_id"] not in CATALOG:
                    continue
                h = sku["history"][month]
                rate = h["qty"] / max(1, h["active_days"])
                days = 1 if daily or sku["sku_id"] in DAILY else 2 if h["active_days"] < 15 else 3
                supply = round(rate * days * rng.uniform(.8, 1.25))
                items.append(Item(sku["sku_id"], rate * days, supply, int(h["unit_price"])))
            budget = round(sum(i.demand * i.price for i in items) * rng.uniform(.65, 1.2))
            if ample:
                budget = round(sum(i.demand * i.price for i in items) * 2)
            old = decisions(items, budget, legacy=True)
            service = decisions(items, budget, previous=old, service_only=True)
            previous = decisions(items, budget, previous=service)
            plans = reallocate(items, budget, previous, all_questions=True)
            yield items, plans, (old, service, previous), budget


def episode(items, plans, old, index, rng, error, skip, persistence, scheduled):
    old, service, previous_plan = old
    top = plans[3]
    truth = []
    total_demand = 0
    for item in items:
        shock = rng.uniform(.55, 1.45)
        previous = round(item.demand * shock)
        future = shock if rng.random() < persistence else rng.uniform(.55, 1.45)
        demand = round(item.demand * future * rng.uniform(.85, 1.15))
        total_demand += demand
        left = max(0, item.supply - previous)
        signal = (0 if previous > item.supply else 1 if left == 0 else
                  2 if left <= .25 * item.supply else 3)
        wrong = rng.random() < error
        other = (signal + rng.randrange(1, 4)) % 4
        report = None if rng.random() < skip else other if wrong else signal
        truth.append((demand - (0 if item.key in DAILY else left), report))

    bread = next(i for i, item in enumerate(items) if item.key == "RTI_GND")
    policies = [(plans, q) for q in (None, index % len(items), top, *range(len(items)))]
    policies.extend([(old, old[3]), (old, bread), (plans, bread if scheduled else None),
                     (service, service[3]), (previous_plan, previous_plan[3])])
    for model, question in policies:
        basket = model[0][2]
        if question is not None:
            report = truth[question][1]
            if report is not None:
                basket = model[1][question][report][2]
        loss = discarded = short = missed = fresh_short = 0
        for i, qty in enumerate(basket):
            item = items[i]
            extra = qty - truth[i][0]
            penalty = CATALOG[item.key][2]
            loss += item.price * max(extra * penalty, -extra * MARGIN)
            if penalty == 1:
                discarded += max(extra, 0)
                fresh_short += int(extra < 0)
            short += int(extra < 0)
            missed += max(0, -extra)
        yield (loss, discarded, short / len(items) * 100, int(question is not None),
               missed, total_demand, fresh_short)


def compare(cases, years, error=.15, skip=.10, persistence=.7, seed_start=1000):
    fixed = [CATALOG[i.key][0] for i in cases[0][0]]
    names = POLICIES + fixed + ["Adaptif lama", "Selalu roti lama", "Roti berkala", "Fokus stok", "Versi sebelumnya"]
    counts = {n: 0 for n in fixed + ["Lewati"]}
    for _, (_, _, _, top), _, _ in cases:
        counts["Lewati" if top is None else fixed[top]] += 1
    cycles = len(cases)
    quota = cycles - counts["Lewati"]
    totals = [[0.] * 7 for _ in names]
    diffs = []
    paired = []
    for seed in range(years):
        rng = Random(seed_start + seed)
        annual = [0.] * len(names)
        changes = [0., 0., 0.]
        for t, (items, plans, old, _) in enumerate(cases):
            # Evenly spaced bread prompts with the same count; rotate phase by seed.
            scheduled = (t * quota + seed) % cycles < quota
            results = episode(items, plans, old, seed + t, rng, error, skip, persistence, scheduled)
            for j, metrics in enumerate(results):
                annual[j] += metrics[0]
                if j in (2, len(names) - 1):
                    for k, v in enumerate((metrics[1], metrics[2], 100 * metrics[6] / (len(DAILY)+1))):
                        changes[k] += v * (1 if j == 2 else -1)
                for k, x in enumerate(metrics):
                    totals[j][k] += x
        paired.append([change / cycles for change in changes])
        diffs.append([(v - annual[2]) / cycles for v in annual])
    rows = []
    fresh = len(DAILY) + 1
    for j, name in enumerate(names):
        loss, waste, short, asked, missed, demand, short_fresh = [
            v / years / cycles for v in totals[j]]
        row = dict(name=name, loss=round(loss), waste=round(waste, 2),
                   short=round(short, 2), asked=round(asked, 4),
                   fill=round(100 * (1 - missed / demand), 2),
                   fresh_short=round(100 * short_fresh / fresh, 2),
                   durable_short=round((short * len(fixed) - short_fresh * 100) / (len(fixed)-fresh), 2))
        if j != 2:
            delta = [d[j] for d in diffs]
            width = 1.96 * stdev(delta) / years ** .5
            row["saving95"] = [round(mean(delta) + sign * width) for sign in (-1, 1)]
        rows.append(row)
    for metric, deltas in zip(("waste_delta95", "short_delta95", "fresh_delta95"), zip(*paired)):
        width = 1.96 * stdev(deltas) / years ** .5
        rows[2][metric] = [round(mean(deltas) + sign * width, 3) for sign in (-1, 1)]
    return (rows[:3] + [dict(rows[3 + fixed.index("Roti gandum")], name="Selalu roti")],
            rows[3:-5], counts, rows[-5:])


def evaluate(years=100):
    skus = json.loads((ROOT / "data/school_calendar_12m.json").read_text())["skus"]
    catalog = shopping_skus(skus)
    primary = list(scenarios(catalog))
    output, controls, counts, diagnostics = {}, {}, {}, {}
    def record(title, cases, **params):
        output[title], controls[title], counts[title], diagnostics[title] = compare(
            cases, years, **params)

    record("Utama", primary)
    record("Banyak gangguan", primary, error=.35, skip=.35)
    record("Permintaan independen", primary, persistence=0)
    record("Kalender uji", list(scenarios(catalog, seed=81736)), seed_start=3000)
    record("Validasi baru", list(scenarios(catalog, seed=613704)), seed_start=5000)
    record("Uji alokasi", list(scenarios(catalog, seed=702081)), seed_start=7000)
    record("Anggaran longgar", list(scenarios(catalog, ample=True)))
    daily = list(scenarios(catalog, daily=True))
    record("Semua satu hari", daily)
    for title, contexts in [("Sehari tanpa ambang", daily), ("Utama tanpa ambang", primary)]:
        record(title, [(items, (base, branches, values, max(range(len(items)), key=values.__getitem__)),
                        old, budget) for items, (base, branches, values, _), old, budget in contexts])
    return dict(years=years, cycles=len(primary), results=output, fixed=controls, questions=counts,
                comparisons=diagnostics, constrained=sum(
                    budget < sum(i.demand * i.price for i in items)
                    for items, _, _, budget in primary))


if __name__ == "__main__":
    report = json.dumps(evaluate(), indent=2)
    (ROOT / "data/adaptive_results.json").write_text(report + "\n", encoding="utf8")
    print(report)
