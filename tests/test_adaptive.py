import json
from itertools import product
import pytest

from src.nlp_normalizer import normalize_receipt_lines
from src.adaptive import (WASTE_WEIGHT, SHORTAGE_WEIGHT, predictive, CATALOG, DAILY, shopping_skus, Item, decisions, from_ledger, options, prior, recommend,
                          solve, updates)
from src.evaluate_adaptive import ROOT, evaluate
from src.fresh import forecast, nearby, reallocate

SKUS = shopping_skus(json.loads((ROOT / "data/school_calendar_12m.json").read_text())["skus"])


def test_posterior_and_exact_budget():
    items = [Item("RTI_GND", 12, 12, 18500), Item("SSU_UHT", 25, 24, 5600)]
    dist = prior(items[0])
    post = list(updates(dist))
    assert sum(p for p, _ in post) == pytest.approx(1)
    for j, (_, _, weight) in enumerate(dist):
        assert sum(p * d[j][2] for p, d in post) == pytest.approx(weight)
    budget = 220000
    choices = [list(options(i, prior(i), budget)) for i in items]
    expected = min(a[1] + b[1] for a, b in product(*choices) if a[0] + b[0] <= budget)
    assert solve(choices, budget)[1] == pytest.approx(expected)
    assert decisions(items, 0)[3] is None


def test_one_question_changes_plan():
    plan = recommend(SKUS, [], {})
    key = plan["question"]
    assert key
    plans = [recommend(SKUS, [], dict(key=key, answer=i)) for i in range(4)]
    assert plans[0]["rows"] != plans[-1]["rows"]
    for result in plans:
        assert result["total"] <= 1600000
        assert all(r["qty"] % r["pack"] == 0 for r in result["rows"])
    assert recommend(SKUS, [], dict(answer=None)) == plan
    with pytest.raises(ValueError):
        recommend(SKUS, [], dict(answer=4, key=key))


def test_scan_dates_and_latest_price():
    def receipt(day, qty, cost):
        return dict(receipt=dict(date=day), items=[dict(matched_sku_id="RTI_GND",
                    unit_std="pcs", qty_std=qty, line_total_rp=cost*qty, unit_cost_rp=cost)])
    records = [receipt("2026-10-12", 6, 17000), receipt("2026-10-09", 12, 18000)]
    bread = from_ledger(SKUS, records, 3)[0]
    assert bread.supply == 6 and bread.price == 17000 and bread.scans == 2
    assert bread.demand == pytest.approx((from_ledger(SKUS, [], 3)[0].demand + 36) / 2)


def test_daily_menu():
    sample = json.loads((ROOT / "data/sample_receipts.json").read_text(encoding="utf8"))[-1]
    rows = normalize_receipt_lines(sample["lines"], SKUS)
    assert [r.matched_sku_id for r in rows] == list(DAILY)
    assert [r.qty_std for r in rows] == [35, 40, 45, 30]
    one, five = (from_ledger(SKUS, [], d) for d in (1, 5))
    assert all(a.demand == b.demand for a, b in zip(one, five) if a.key in DAILY)
    assert min(n for n, _ in Item("BUAH", 20, 50, 5000).outcomes()) == 10


def test_service_objective_and_posterior_baskets():
    items = [Item("RTI_GND", 15, 13, 18500), Item("BUAH", 32, 30, 5000)]
    budget = 300000
    base, branches, _, _ = decisions(items, budget)
    distributions = [predictive(i) for i in items]
    groups = [list(options(i, d, budget, SHORTAGE_WEIGHT, WASTE_WEIGHT)) for i, d in zip(items, distributions)]
    assert base == solve(groups, budget)
    for j, dist in enumerate(distributions):
        assert sum(p for _, _, p in dist) == pytest.approx(1)
        for k, (_, posterior) in enumerate(updates(dist)):
            changed = groups.copy()
            changed[j] = list(options(items[j], posterior, budget, SHORTAGE_WEIGHT, WASTE_WEIGHT))
            assert branches[j][k][1] == pytest.approx(solve(changed, budget)[1])
            assert branches[j][k][0] <= budget


def test_penalty_counts_only_fresh_surplus():
    dist = [(0, 3, .1), (20, 0, .9)]
    for sku, lot, expected in [("BUAH", 5, .5), ("BENG_WFR", 20, 0)]:
        item = Item(sku, 20, 20, 5000)
        original = list(options(item, dist, 200000))
        revised = list(options(item, dist, 200000, waste_weight=WASTE_WEIGHT))
        assert original[1][2] == revised[1][2] == lot
        assert revised[1][1] - original[1][1] == pytest.approx(WASTE_WEIGHT * expected)


@pytest.mark.parametrize("budget,changed", [(1400000, True), (1600000, False)])
def test_fresh_reallocation_preserves_all_three_forecast_limits(budget, changed):
    items = from_ledger(SKUS, [], 3)
    reference = decisions(items, budget)
    result = reallocate(items, budget, reference, all_questions=True)
    assert result[3] == reference[3]
    assert all(sum(w for _, _, w in forecast(item)) == pytest.approx(1) for item in items)

    def risks(plan, key, answer):
        cost = waste = short = loss = 0
        for i, (item, qty) in enumerate(zip(items, plan[2])):
            choices = nearby(item, qty, answer if key == i else None)
            spend, risk, _, left, prob = next(r for r in choices if r[2] == qty)
            assert qty >= 0 and qty % CATALOG[item.key][1] == 0
            cost += spend
            loss += risk
            if CATALOG[item.key][2] == 1:
                waste += left
                short += prob
        assert cost == plan[0] <= budget
        return loss, waste, short

    cases = [(reference[0], result[0], None, None)]
    for i, plans in enumerate(reference[1]):
        cases.extend((plan, result[1][i][k], i, k) for k, plan in enumerate(plans))
    for before, after, index, answer in cases:
        limits = risks(before, index, answer)
        revised = risks(after, index, answer)
        assert all(a <= b + 1e-7 for a, b in zip(revised, limits))
    assert (reference[0][2] != result[0][2]) == changed


def test_report_matches_simulation():
    report = evaluate()
    assert report == json.loads((ROOT / "data/adaptive_results.json").read_text())
    for name, (none, routine, adaptive, bread) in report["results"].items():
        assert sum(report["questions"][name].values()) == report["cycles"]
        assert len(report["fixed"][name]) == len(CATALOG)
        assert bread["loss"] == report["fixed"][name][0]["loss"]
        assert none["asked"] == 0 and routine["asked"] == 1
        assert 0 <= adaptive["asked"] <= 1
        old, _, periodic, service, previous = report["comparisons"][name]
        assert periodic["asked"] == adaptive["asked"]
        assert 0 <= adaptive["fill"] <= 100
        if "tanpa ambang" not in name:
            assert adaptive["asked"] == previous["asked"] <= service["asked"] <= old["asked"]
