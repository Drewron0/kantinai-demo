"""Separate paired validation on one unseen synthetic calendar, without tuning."""
import json

from .adaptive import shopping_skus
from .evaluate_adaptive import ROOT, compare, scenarios


def validate():
    catalog = shopping_skus(json.loads((ROOT / "data/school_calendar_12m.json").read_text())["skus"])
    cases = list(scenarios(catalog, seed=192837))
    rows, _, counts, extra = compare(cases, years=1000, seed_start=10000)
    return dict(context_seed=192837, demand_seed_start=10000, repeats=1000,
                cycles=len(cases), questions=counts, current=rows[2],
                previous=extra[-1], periodic=extra[2], bread=rows[3])


if __name__ == "__main__":
    report = json.dumps(validate(), indent=2)
    (ROOT / "data/fresh_validation.json").write_text(report + "\n", encoding="utf8")
    print(report)
