"""Unit test menyeluruh untuk seluruh pipeline AI KantinLens."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.benchmarks import run_all_benchmarks
from src.hmm_forecaster import analyze_calendar_and_forecast
from src.kb_planner import generate_three_procurement_paths
from src.ml_classifier import (
    MultiOutputCanteenClassifier,
    compute_kantin_sehat_index,
)
from src.nlp_normalizer import detect_price_and_shrinkflation, normalize_receipt_lines
from src.ocr_client import (
    ReceiptDeduplicator,
    build_payload_from_sample,
    compute_image_dhash,
    parse_raw_receipt_text,
    render_receipt_png,
)


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def _load_json(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def test_ocr_png_generation_and_duplicate_guard() -> None:
    samples = _load_json("sample_receipts.json")
    nota1 = samples[0]
    png_bytes = render_receipt_png(nota1)
    assert len(png_bytes) > 500
    dhash = compute_image_dhash(png_bytes)
    assert len(dhash) == 16

    dedup = ReceiptDeduplicator()
    payload1 = build_payload_from_sample(nota1)
    is_dup, reason = dedup.check_and_register(payload1)
    assert is_dup is False
    assert reason is None

    # 1. Duplikasi checksum identik harus ditolak.
    is_dup_2, reason_2 = dedup.check_and_register(payload1)
    assert is_dup_2 is True
    assert reason_2 is not None and reason_2["reason"] == "CHECKSUM_DUPLICATE"

    # 2. Duplikasi visual (dHash sama meski metadata toko/tanggal dimodifikasi) tetap harus ditolak.
    payload_altered_meta = build_payload_from_sample(nota1)
    payload_altered_meta.metadata_checksum = "deadbeef12345678"
    payload_altered_meta.merchant = "TOKO LAIN PURA-PURA"
    is_dup_3, reason_3 = dedup.check_and_register(payload_altered_meta)
    assert is_dup_3 is True
    assert reason_3 is not None and reason_3["reason"] == "DHASH_DUPLICATE"


def test_manual_receipt_parser_and_low_confidence() -> None:
    raw = "BRS PNDN WNG 5KG 2 KRNG @72500\nSNACK ?KABUR? 1 DUS 20PCS @30000"
    payload = parse_raw_receipt_text(raw, merchant="TOKO UJI", date="2026-11-25")
    assert len(payload.lines) == 2
    assert payload.lines[0].needs_review is False
    assert payload.lines[1].needs_review is True
    assert payload.total_rp == pytest.approx(145000.0 + 30000.0)


def test_nlp_normalization_price_spike_and_shrinkflation() -> None:
    samples = _load_json("sample_receipts.json")
    cal = _load_json("school_calendar_12m.json")["skus"]

    # Nota 01: cek konversi karung beras (4 x 5kg = 20kg) & 1 rak telur = 1.8kg.
    nota1_items = normalize_receipt_lines(samples[0]["lines"], cal)
    assert nota1_items[0].qty_std == pytest.approx(20.0)
    assert nota1_items[0].unit_std == "kg"
    assert nota1_items[0].unit_cost_rp == pytest.approx(14500.0)
    assert nota1_items[1].qty_std == pytest.approx(1.8)
    assert nota1_items[1].unit_std == "kg"

    # Nota 03: mengandung telur Z > 1.8 (64500 / 1.8 = 35833/kg vs 28800 mean) & Cheetos 15g->11g shrinkflation.
    nota3_items = normalize_receipt_lines(samples[2]["lines"], cal)
    anomalies = detect_price_and_shrinkflation(nota3_items, cal)
    assert len(anomalies["price_alerts"]) >= 1
    assert any(a["z_score"] > 1.8 for a in anomalies["price_alerts"])
    assert len(anomalies["shrinkflation_alerts"]) == 1
    assert anomalies["shrinkflation_alerts"][0]["observed_gram"] == 11.0


def test_ml_classifier_and_kantin_sehat_index() -> None:
    annotated = _load_json("annotated_skus.json")
    samples = _load_json("sample_receipts.json")
    cal = _load_json("school_calendar_12m.json")["skus"]

    clf = MultiOutputCanteenClassifier(annotated, model_type="svm")
    nota1_norm = [i.to_dict() for i in normalize_receipt_lines(samples[0]["lines"], cal)]
    classified1 = clf.classify_items(nota1_norm)
    assert classified1[0]["category"] == "Bahan Mentah"
    assert classified1[0]["nutrition"] == "Pangan Pokok Bergizi"

    idx1 = compute_kantin_sehat_index(classified1)
    assert idx1["spend_based_score"] >= 80.0


def test_hmm_calendar_and_fol_beam_search() -> None:
    cal = _load_json("school_calendar_12m.json")["skus"]
    samples = _load_json("sample_receipts.json")

    forecast = analyze_calendar_and_forecast(cal, next_month_active_days=8, next_month_phase="Pra-Libur")
    assert forecast["busiest_month"]["month"] == "Okt"
    assert forecast["quietest_month"]["month"] == "Jun"

    states = {s["sku_id"]: s["latest_state"] for s in forecast["sku_analyses"]}
    assert states["YUPI_GMY"] == "Slow-Moving"
    assert states["BRS_PNDN"] in {"Fast-Moving", "Normal"}

    # Uji FOL + Beam Search dengan SisaHariLibur = 5 dan Nota 04 (perlu alert minyak goreng jelantah).
    nota4_norm = [i.to_dict() for i in normalize_receipt_lines(samples[3]["lines"], cal)]
    plan = generate_three_procurement_paths(
        skus_raw=cal,
        forecast_data=forecast,
        budget_max_rp=5500000.0,
        days_to_holiday=5,
        recent_receipt_items=nota4_norm,
    )

    assert plan["fol_reasoning"]["hygiene_alert"] is True
    rule_map = {r["rule_id"]: r for r in plan["fol_reasoning"]["rule_traces"]}
    assert rule_map["R2_PRA_LIBUR_BASI"]["triggered"] is True
    assert rule_map["R5_HIGIENE_MINYAK"]["triggered"] is True
    assert len(plan["paths"]) == 3

    for path in plan["paths"]:
        assert path["latency_ms"] < 500.0
        assert path["comparison_vs_baseline"]["waste_reduction_pct"] > 0.0
        # Telur Ayam Negeri (masa simpan Rendah) wajib dibatasi multiplier <= 0.5 saat sisa hari libur <= 10.
        telur_row = next(it for it in path["items"] if it["sku_id"] == "TLR_AYM")
        assert telur_row["multiplier"] <= 0.5


def test_full_benchmarks_integrity() -> None:
    bench = run_all_benchmarks(DATA_DIR)
    cv = bench["classification_5fold_cv"]["overall"]
    assert cv["TF-IDF + Linear SVM"]["avg_macro_f1"] > cv["Keyword Baseline"]["avg_macro_f1"]
    assert cv["TF-IDF + Naive Bayes"]["avg_macro_f1"] >= 70.0

    ts = bench["forecast_baselines"]["models"]
    assert ts["HMM + Calendar Forecaster"]["rmse"] < ts["SQL SUM Mean Baseline"]["rmse"]
    assert ts["HMM + Calendar Forecaster"]["mape_pct"] < ts["SQL SUM Mean Baseline"]["mape_pct"]


def test_app_state_end_to_end_session() -> None:
    from app import APP_STATE

    APP_STATE.reset_session()
    res1 = APP_STATE.scan_receipt({"mode": "sample", "sample_id": "NOTA-03"})
    assert res1["accepted"] is True
    assert len(res1["scan_result"]["anomalies"]["shrinkflation_alerts"]) == 1

    # Nota yang sama persis harus diblokir pada percobaan kedua.
    dup_res = APP_STATE.scan_receipt({"mode": "sample", "sample_id": "NOTA-03"})
    assert dup_res["accepted"] is False
    assert dup_res["duplicate_guard"]["reason"] == "CHECKSUM_DUPLICATE"

    # Uji Nota-04 memicu peringatan higiene minyak goreng pada FOL KB.
    res4 = APP_STATE.scan_receipt({"mode": "sample", "sample_id": "NOTA-04"})
    assert res4["accepted"] is True
    assert res4["fol_alerts"]["hygiene_alert"] is True

    APP_STATE.reset_session()
    assert len(APP_STATE.scanned_receipts) == 0
