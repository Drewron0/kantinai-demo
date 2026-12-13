"""Pembanding eksperimental (ablation & baseline comparison) untuk seluruh modul KantinLens AI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from .hmm_forecaster import analyze_calendar_and_forecast, evaluate_forecast_baselines
from .kb_planner import generate_three_procurement_paths
from .ml_classifier import evaluate_5fold_cv


def run_all_benchmarks(data_dir: Path) -> Dict[str, Any]:
    """Jalankan benchmark 5-Fold CV, Time-Series Forecast Baselines, dan Beam Search Planner."""
    annotated_skus = json.loads((data_dir / "annotated_skus.json").read_text(encoding="utf-8"))
    calendar_data = json.loads((data_dir / "school_calendar_12m.json").read_text(encoding="utf-8"))
    skus_raw = calendar_data["skus"]

    clf_bench = evaluate_5fold_cv(annotated_skus)
    ts_bench = evaluate_forecast_baselines(skus_raw)

    # Uji planner dalam skenario pra-libur (hari ke-6 sebelum libur) di mana aturan FOL R2 paling krusial!
    forecast_preholiday = analyze_calendar_and_forecast(
        skus=skus_raw,
        next_month_active_days=8,
        next_month_phase="Pra-Libur",
    )
    planner_preholiday = generate_three_procurement_paths(
        skus_raw=skus_raw,
        forecast_data=forecast_preholiday,
        budget_max_rp=5500000.0,
        days_to_holiday=6,
    )

    # Dan skenario bulan aktif padat (22 hari aktif, anggaran modal penuh Rp13,5 juta).
    forecast_peak = analyze_calendar_and_forecast(
        skus=skus_raw,
        next_month_active_days=22,
        next_month_phase="Aktif Tinggi",
    )
    planner_peak = generate_three_procurement_paths(
        skus_raw=skus_raw,
        forecast_data=forecast_peak,
        budget_max_rp=13500000.0,
        days_to_holiday=22,
    )

    return {
        "classification_5fold_cv": clf_bench,
        "forecast_baselines": ts_bench,
        "planner_preholiday_scenario": {
            "baseline": planner_preholiday["baseline"],
            "paths": [
                {
                    "title": p["title"],
                    "latency_ms": p["latency_ms"],
                    "metrics": p["metrics"],
                    "comparison_vs_baseline": p["comparison_vs_baseline"],
                }
                for p in planner_preholiday["paths"]
            ],
        },
        "planner_peak_scenario": {
            "baseline": planner_peak["baseline"],
            "paths": [
                {
                    "title": p["title"],
                    "latency_ms": p["latency_ms"],
                    "metrics": p["metrics"],
                    "comparison_vs_baseline": p["comparison_vs_baseline"],
                }
                for p in planner_peak["paths"]
            ],
        },
    }
