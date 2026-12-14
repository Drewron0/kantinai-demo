"""Run with python -m src.evaluate_adaptive. Paired, independent shopping episodes."""
import json
from pathlib import Path
from random import Random
from statistics import mean, stdev
from .adaptive import CATALOG, MARGIN, Item, decisions

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ["Nota saja", "Rutin", "Adaptif"]


def scenarios(skus):
    rng = Random(25122026)
    for month in range(12):
        for week in range(4):
            items = []
            for sku in skus:
                if sku["sku_id"] not in CATALOG:
                    continue
                h = sku["history"][month]
                rate = h["qty"] / max(1, h["active_days"])
                days = 2 if h["active_days"] < 15 else 3
                supply = round(rate * days * rng.uniform(.8, 1.25))
                items.append(Item(sku["sku_id"], rate * days, supply, int(h["unit_price"])))
            budget = round(sum(i.demand * i.price for i in items) * rng.uniform(.65, 1.2))
            yield items, decisions(items, budget)


def episode(items, plans, index, rng, error, skip, persistence):
    base, branches, _, top = plans
    truth = []
    for item in items:
        shock = rng.uniform(.55, 1.45)
        previous = round(item.demand * shock)
        future = shock if rng.random() < persistence else rng.uniform(.55, 1.45)
        demand = round(item.demand * future * rng.uniform(.85, 1.15))
        left = max(0, item.supply - previous)
        signal = (0 if previous > item.supply else 1 if left == 0 else
                  2 if left <= .25 * item.supply else 3)
        wrong = rng.random() < error
        other = (signal + rng.randrange(1, 4)) % 4
        report = None if rng.random() < skip else other if wrong else signal
        truth.append((demand - left, report))

    for question in (None, index % len(items), top, next(i for i, item in enumerate(items) if item.key == "RTI_GND")):
        basket = base[2]
        if question is not None:
            report = truth[question][1]
            if report is not None:
                basket = branches[question][report][2]
        loss = discarded = short = 0
        for i, qty in enumerate(basket):
            item = items[i]
            extra = qty - truth[i][0]
            loss += item.price * max(extra * CATALOG[item.key][2], -extra * MARGIN)
            discarded += max(extra, 0) if item.key == "RTI_GND" else 0
            short += int(extra < 0)
        yield loss, discarded, short / len(items) * 100, int(question is not None)


def evaluate(years=100):
    skus = json.loads((ROOT / "data/school_calendar_12m.json").read_text())["skus"]
    cases = list(scenarios(skus))
    output = {}
    bread_only = {}
    for title, error, skip, persistence in [
        ("Utama", .15, .10, .7), ("Banyak gangguan", .35, .35, .7),
        ("Permintaan independen", .15, .1, 0)]:
        totals = [[0.] * 4 for _ in POLICIES]
        diffs = []
        for seed in range(years):
            rng = Random(1000 + seed)
            annual = [0.] * 4
            for t, (items, plans) in enumerate(cases):
                for j, metrics in enumerate(episode(items, plans, seed + t, rng, error, skip, persistence)):
                    annual[j] += metrics[0]
                    if j == 3:
                        continue
                    for k, x in enumerate(metrics):
                        totals[j][k] += x
            diffs.append([(v - annual[2]) / len(cases) for v in (annual[0], annual[1], annual[3])])
        rows = []
        for j, name in enumerate(POLICIES):
            loss, bread, short, asked = [v / years / len(cases) for v in totals[j]]
            row = dict(name=name, loss=round(loss), bread=round(bread, 2),
                       short=round(short, 2), asked=round(asked, 4))
            if j < 2:
                delta = [d[j] for d in diffs]
                width = 1.96 * stdev(delta) / years ** .5
                row["saving95"] = [round(mean(delta) + sign * width) for sign in (-1, 1)]
            rows.append(row)
        bread_only[title] = round(totals[2][0] / years / len(cases) + mean(d[2] for d in diffs))
        output[title] = rows
    return dict(years=years, cycles=len(cases), results=output, bread_only_loss=bread_only)


if __name__ == "__main__":
    report = json.dumps(evaluate(), indent=2)
    (ROOT / "data/adaptive_results.json").write_text(report + "\n", encoding="utf8")
    print(report)
