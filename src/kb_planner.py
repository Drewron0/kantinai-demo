"""Knowledge Base First-Order Logic (FOL) & Heuristic Beam Search Planner (MEU).

Mengimplementasikan konsep:
- Logical Agent (TELL, ASK, REASON) dari materi AI-04/AI-05.
- Maximum Expected Utility (MEU) dari materi AI-06.
- Heuristic Beam Search (f(n) = g(n) + h(n), lebar beam B = 16) dari materi AI-03.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple


DISCRETE_MULTIPLIERS = (0.0, 0.5, 1.0, 1.25)

STRATEGY_PROFILES: Dict[str, Dict[str, Any]] = {
    "hemat_modal": {
        "id": "hemat_modal",
        "title": "Jalur 1: Hemat Modal & Efisiensi Kas",
        "subtitle": "Memangkas stok lambat, mengalihkan ke vendor lebih murah, menjaga kas tunai kantin.",
        "sdg_focus": "SDG 8.3 (Efisiensi Usaha Mikro)",
        "weights": {"cost": 0.34, "stockout": 0.36, "waste": 0.16, "health": 0.14},
        "min_health_pct": 52.0,
    },
    "anti_kosong": {
        "id": "anti_kosong",
        "title": "Jalur 2: Anti-Kosong di Bulan Ramai",
        "subtitle": "Menjaga ketersediaan beras, telur, minyak, dan item terlaris saat hari sekolah penuh.",
        "sdg_focus": "Ketersediaan Operasional & SDG 8",
        "weights": {"stockout": 0.56, "cost": 0.14, "waste": 0.14, "health": 0.16},
        "min_health_pct": 55.0,
    },
    "minim_limbah_sehat": {
        "id": "minim_limbah_sehat",
        "title": "Jalur 3: Minim Limbah & Kantin Sehat",
        "subtitle": "Menekan risiko basi bahan rentan, menaikkan pangsa pangan bergizi dan air mineral/susu.",
        "sdg_focus": "SDG 12.3 (Food Waste) & SDG 3 (Gizi)",
        "weights": {"waste": 0.36, "health": 0.30, "stockout": 0.24, "cost": 0.10},
        "min_health_pct": 68.0,
    },
}


@dataclass
class FolRuleTrace:
    rule_id: str
    predicate: str
    triggered: bool
    status: str
    explanation: str
    affected_items: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class FirstOrderLogicKB:
    """Basis pengetahuan First-Order Logic dengan operasi eksplisit TELL, ASK, dan REASON."""

    def __init__(self) -> None:
        self.facts: Dict[str, Any] = {}

    def tell(self, predicate_key: str, value: Any) -> None:
        """Tambahkan atau perbarui fakta ke dalam Knowledge Base."""
        self.facts[predicate_key] = value

    def ask(self, predicate_key: str, default: Any = None) -> Any:
        """Kueri nilai fakta yang tersimpan dalam Knowledge Base."""
        return self.facts.get(predicate_key, default)

    def reason(
        self,
        sku_analyses: List[Dict[str, Any]],
        recent_receipt_items: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Jalankan inferensi aturan FOL pada seluruh kandidat SKU dan nota aktif."""
        budget_max = float(self.ask("budget_max_rp", 6500000.0))
        days_to_holiday = int(self.ask("days_to_holiday", 20))
        min_health_pct = float(self.ask("min_health_pct", 50.0))

        # Tentukan batasan per-SKU berdasarkan predikat FOL.
        holiday_blocked_ids: List[str] = []
        vendor_switch_ids: List[str] = []
        slow_movers: List[Dict[str, Any]] = []
        fast_movers: List[Dict[str, Any]] = []

        for sku in sku_analyses:
            # Aturan R2: MasaSimpanRendah(x) ^ SisaHariSebelumLibur <= 10 -> ~BeliGrosir(x)
            if days_to_holiday <= 10 and sku["shelf_life"] == "Rendah":
                holiday_blocked_ids.append(sku["sku_id"])

            # Aturan R4: AnomaliHarga(x, z > 1.8) v SelisihVendor > 4% -> PrioritasVendorAlternatif(x)
            if sku["price_z_score"] > 1.8 or sku["unit_cost_rp"] > sku["alt_vendor_cost_rp"] * 1.04:
                vendor_switch_ids.append(sku["sku_id"])

            if sku["latest_state"] == "Slow-Moving":
                slow_movers.append(sku)
            elif sku["latest_state"] == "Fast-Moving":
                fast_movers.append(sku)

        # Aturan R5: Cek Higiene Minyak Goreng (SDG 3) dari nota terakhir atau histori.
        oil_liters = 0.0
        fried_driver_kg = 0.0
        if recent_receipt_items:
            for it in recent_receipt_items:
                nm = str(it.get("expanded_name", "")).lower()
                qty = float(it.get("qty_std", 0.0))
                if "minyak" in nm and it.get("unit_std") == "L":
                    oil_liters += qty
                elif any(k in nm for k in ("tepung", "tahu", "tempe", "ayam")):
                    fried_driver_kg += qty if it.get("unit_std") == "kg" else qty * 0.4
        else:
            for sku in sku_analyses:
                if sku["sku_id"] == "MNYK_GRG":
                    oil_liters += float(sku["predicted_next_qty"])
                elif sku.get("fried_driver"):
                    fried_driver_kg += float(sku["predicted_next_qty"]) * 0.35

        oil_ratio = round(oil_liters / max(fried_driver_kg, 1e-6), 2) if fried_driver_kg > 0 else 1.0
        hygiene_alert = fried_driver_kg >= 5.0 and oil_ratio < 0.22

        # Aturan R6: Paket Bundling Pra-Libur untuk Slow-Moving + Fast-Moving.
        clearance_bundles: List[Dict[str, Any]] = []
        if slow_movers and fast_movers:
            anchor = fast_movers[0]
            for slow in slow_movers[:3]:
                bundle_price = round((slow["unit_cost_rp"] + anchor["unit_cost_rp"]) * 0.85, 0)
                clearance_bundles.append(
                    {
                        "slow_item": slow["name"],
                        "fast_anchor": anchor["name"],
                        "discount_pct": 20,
                        "suggested_bundle_note": (
                            f"Paket Bundling: Beli {anchor['name']} + {slow['name']} "
                            f"(diskon clearance 20% jelang libur, estimasi modal paket Rp{int(bundle_price):,})."
                        ).replace(",", "."),
                    }
                )

        traces = [
            FolRuleTrace(
                rule_id="R1_ANGGARAN",
                predicate="TotalBiaya(plan) <= AnggaranMaks",
                triggered=True,
                status="Aktif (Hard Constraint)",
                explanation=f"Batas anggaran belanja ditetapkan sebesar Rp{int(budget_max):,}.".replace(",", "."),
                affected_items=[],
            ),
            FolRuleTrace(
                rule_id="R2_PRA_LIBUR_BASI",
                predicate="SisaHariLibur(h <= 10) ^ MasaSimpanRendah(x) -> tidak BeliGrosir(x)",
                triggered=bool(holiday_blocked_ids),
                status="Diblokir (Cegah Basi)" if holiday_blocked_ids else "Aman (Hari Masuk Cukup)",
                explanation=(
                    f"Libur sekolah tinggal {days_to_holiday} hari: pembelian bahan rentan dibatasi <= 50% porsi normal."
                    if holiday_blocked_ids
                    else f"Jarak ke libur {days_to_holiday} hari (> 10 hari): stok bahan mentah aman dibeli sesuai ramalan."
                ),
                affected_items=[s["name"] for s in sku_analyses if s["sku_id"] in holiday_blocked_ids],
            ),
            FolRuleTrace(
                rule_id="R3_KANTIN_SEHAT",
                predicate="IndeksKantinSehat(plan) >= ThresholdSehat",
                triggered=True,
                status=f"Target >= {min_health_pct:.0f}%",
                explanation="Memprioritaskan proporsi belanja pangan pokok bergizi dibanding jajanan ultra-proses.",
                affected_items=[],
            ),
            FolRuleTrace(
                rule_id="R4_VENDOR_ANOMALI",
                predicate="AnomaliHarga(x, Z > 1.8) -> PrioritasVendorAlternatif(x)",
                triggered=bool(vendor_switch_ids),
                status=f"{len(vendor_switch_ids)} SKU Dialihkan" if vendor_switch_ids else "Harga Stabil",
                explanation="Mengalihkan SKU mahal/lonjakan Z-score ke supplier pembanding yang lebih murah.",
                affected_items=[s["name"] for s in sku_analyses if s["sku_id"] in vendor_switch_ids],
            ),
            FolRuleTrace(
                rule_id="R5_HIGIENE_MINYAK",
                predicate="(BahanGorengan_kg >= 5) ^ (Minyak_L / BahanGorengan_kg < 0.22) -> PeringatanJelantah",
                triggered=hygiene_alert,
                status="PERINGATAN HIGIENE (SDG 3)" if hygiene_alert else "Rasio Minyak Higienis",
                explanation=(
                    f"Rasio minyak goreng ({oil_liters:.1f} L) vs bahan gorengan ({fried_driver_kg:.1f} kg) = {oil_ratio:.2f} L/kg (< 0.22). "
                    "Waspadai penggunaan minyak jelantah berulang di dapur kantin."
                    if hygiene_alert
                    else f"Rasio minyak goreng terhadap bahan gorengan tercatat memadai ({oil_ratio:.2f} L/kg)."
                ),
                affected_items=["Minyak Goreng Bimoli 2L", "Tepung Terigu"] if hygiene_alert else [],
            ),
            FolRuleTrace(
                rule_id="R6_BUNDLING_DEADSTOCK",
                predicate="Status(x, Slow-Moving) ^ Status(y, Fast-Moving) -> BundlingClearance(x, y)",
                triggered=bool(clearance_bundles),
                status=f"{len(clearance_bundles)} Paket Bundling" if clearance_bundles else "Tidak Ada Slow-Mover",
                explanation="Memasangkan item lambat laku dengan item jangkar cepat laku sebelum masa simpan habis.",
                affected_items=[b["slow_item"] for b in clearance_bundles],
            ),
        ]

        return {
            "holiday_blocked_ids": set(holiday_blocked_ids),
            "vendor_switch_ids": set(vendor_switch_ids),
            "hygiene_alert": hygiene_alert,
            "oil_ratio": oil_ratio,
            "clearance_bundles": clearance_bundles,
            "rule_traces": [t.to_dict() for t in traces],
        }


def _score_partial_state(
    choices: List[Tuple[Dict[str, Any], float, float, float]],
    strategy_id: str,
    budget_max: float,
) -> Dict[str, float]:
    """Hitung komponen biaya, MEU utility, risiko stockout, waste, dan Indeks Kantin Sehat.

    Tuple choice: (sku_dict, mult, effective_unit_price, allowed_qty).
    """
    profile = STRATEGY_PROFILES[strategy_id]
    w = profile["weights"]

    total_cost = 0.0
    healthy_cost = 0.0
    weighted_stockout = 0.0
    weighted_waste = 0.0
    sum_so_weight = 0.0
    sum_waste_weight = 0.0

    for sku, mult, unit_price, qty in choices:
        spend = qty * unit_price
        total_cost += spend
        if sku["nutrition"] == "Pangan Pokok Bergizi":
            healthy_cost += spend

        # Semakin kecil multiplier terhadap ramalan, risiko stockout meningkat; jika >1.0 risiko waste naik.
        base_so = float(sku["p_stockout"])
        if mult == 0.0:
            adj_so = min(0.95, max(base_so, 0.30) + 0.55)
            adj_waste = 0.0
        elif mult == 0.5:
            adj_so = min(0.85, base_so + 0.22)
            adj_waste = float(sku["p_food_waste"]) * 0.40
        elif mult == 1.0:
            adj_so = base_so * 0.65
            adj_waste = float(sku["p_food_waste"]) * 0.85
        else:  # 1.25x
            adj_so = base_so * 0.22
            adj_waste = min(0.95, float(sku["p_food_waste"]) * 1.45)

        imp_so = 1.45 if sku["latest_state"] == "Fast-Moving" else (1.0 if sku["latest_state"] == "Normal" else 0.45)
        imp_waste = 1.5 if sku["shelf_life"] == "Rendah" else 1.0
        weighted_stockout += adj_so * imp_so
        weighted_waste += adj_waste * imp_waste
        sum_so_weight += imp_so
        sum_waste_weight += imp_waste

    norm_cost = total_cost / max(budget_max, 1.0)
    norm_so = weighted_stockout / max(sum_so_weight, 1e-6)
    norm_waste = weighted_waste / max(sum_waste_weight, 1e-6)
    health_ratio = (healthy_cost / total_cost) if total_cost > 0 else 0.0
    health_pct = health_ratio * 100.0

    # Penalti keras jika melampaui anggaran atau di bawah threshold sehat jalur tersebut.
    budget_penalty = max(0.0, (total_cost - budget_max) / max(budget_max, 1.0)) * 3.5
    health_deficit = max(0.0, (profile["min_health_pct"] - health_pct) / 100.0) * 1.8

    # Fungsi biaya f(n) untuk diminimalkan di Beam Search (ekivalen dengan memaksimalkan MEU).
    cost_obj = (
        w["cost"] * norm_cost
        + w["stockout"] * norm_so
        + w["waste"] * norm_waste
        - w["health"] * health_ratio
        + budget_penalty
        + health_deficit
    )
    meu_score = round(max(1.0, min(99.9, (1.0 - cost_obj) * 100.0)), 2)

    return {
        "f_score": cost_obj,
        "meu_score": meu_score,
        "total_cost_rp": round(total_cost, 0),
        "avg_stockout_risk_pct": round(norm_so * 100.0, 1),
        "avg_waste_risk_pct": round(norm_waste * 100.0, 1),
        "kantin_sehat_pct": round(health_pct, 1),
    }


def run_beam_search_strategy(
    sku_analyses: List[Dict[str, Any]],
    strategy_id: str,
    fol_context: Dict[str, Any],
    budget_max: float,
    beam_width: int = 16,
) -> Dict[str, Any]:
    """Jalankan Heuristic Beam Search (lebar beam B = 16) untuk satu jalur keputusan."""
    t0 = time.perf_counter()
    # Batasi paling banyak 120 SKU aktif sesuai proposal; urutkan berdasarkan kontribusi nilai belanja.
    candidates = sorted(sku_analyses, key=lambda s: float(s["predicted_spend_rp"]), reverse=True)[:120]

    # Optimasi urutan nilai heuristik sisa item (h(n)) -> estimasi minimum biaya sisa.
    beam: List[Tuple[float, List[Tuple[Dict[str, Any], float, float, float]]]] = [(0.0, [])]

    holiday_blocked = fol_context["holiday_blocked_ids"]
    vendor_switches = fol_context["vendor_switch_ids"]

    for idx, sku in enumerate(candidates):
        next_beam: List[Tuple[float, List[Tuple[Dict[str, Any], float, float, float]]]] = []
        # Gunakan harga vendor alternatif bila Aturan R4 terpicu atau di semua jalur demi efisiensi pengadaan.
        use_alt_vendor = sku["sku_id"] in vendor_switches or strategy_id in {"hemat_modal", "minim_limbah_sehat", "anti_kosong"}
        eff_price = float(sku["alt_vendor_cost_rp"]) if use_alt_vendor else float(sku["unit_cost_rp"])
        vendor_chosen = sku["alt_vendor_name"] if use_alt_vendor else "Supplier Utama"

        # Penghematan memori: pilih subset multiplier yang sah menurut aturan FOL!
        allowed_mults = list(DISCRETE_MULTIPLIERS)
        if sku["sku_id"] in holiday_blocked:
            # Aturan R2 FOL: bahan rentan jelang libur dilarang beli grosir (>0.5x dipangkas!).
            allowed_mults = [0.0, 0.5]
        elif sku["latest_state"] == "Slow-Moving" and strategy_id in {"hemat_modal", "minim_limbah_sehat"}:
            allowed_mults = [0.0, 0.5]
        elif sku["latest_state"] == "Fast-Moving" and strategy_id == "anti_kosong":
            # Jalur Anti-Kosong melindungi barang cepat laku minimal 1.0x kebutuhan.
            allowed_mults = [1.0, 1.25]
        elif sku["latest_state"] == "Fast-Moving":
            # Barang cepat laku tidak boleh dikosongkan total (0.0x) agar kantin tetap beroperasi.
            allowed_mults = [0.5, 1.0, 1.25] if strategy_id != "minim_limbah_sehat" else [0.5, 1.0]
        elif strategy_id == "minim_limbah_sehat" and sku["nutrition"] == "Jajanan Ultra-Proses":
            allowed_mults = [0.0, 0.5]

        for _, seq in beam:
            for mult in allowed_mults:
                qty = round(float(sku["predicted_next_qty"]) * mult, 1)
                new_seq = seq + [(sku, mult, eff_price, qty)]
                partial_metrics = _score_partial_state(new_seq, strategy_id, budget_max)

                # f(n) = g(n) + h(n): tambahkan estimasi heuristik untuk SKU tersisa.
                remaining = candidates[idx + 1:]
                h_est = sum(float(r["predicted_spend_rp"]) * 0.55 for r in remaining) / max(budget_max, 1.0) * 0.12
                f_val = partial_metrics["f_score"] + h_est
                next_beam.append((f_val, new_seq))

        next_beam.sort(key=lambda pair: pair[0])
        beam = next_beam[:beam_width]

    best_seq = beam[0][1]
    final_metrics = _score_partial_state(best_seq, strategy_id, budget_max)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    plan_items: List[Dict[str, Any]] = []
    for sku, mult, eff_price, qty in best_seq:
        use_alt = sku["sku_id"] in vendor_switches or strategy_id in {"hemat_modal", "minim_limbah_sehat", "anti_kosong"}
        plan_items.append(
            {
                "sku_id": sku["sku_id"],
                "name": sku["name"],
                "category": sku["category"],
                "nutrition": sku["nutrition"],
                "latest_state": sku["latest_state"],
                "unit": sku["unit"],
                "multiplier": mult,
                "recommended_qty": qty,
                "unit_cost_rp": eff_price,
                "line_cost_rp": round(qty * eff_price, 0),
                "vendor_choice": sku["alt_vendor_name"] if use_alt else "Supplier Utama",
                "fol_capped": sku["sku_id"] in holiday_blocked,
            }
        )

    profile = STRATEGY_PROFILES[strategy_id]
    return {
        "strategy_id": strategy_id,
        "title": profile["title"],
        "subtitle": profile["subtitle"],
        "sdg_focus": profile["sdg_focus"],
        "latency_ms": elapsed_ms,
        "beam_width": beam_width,
        "metrics": final_metrics,
        "items": plan_items,
    }


def compute_repeat_last_order_baseline(
    skus_raw: List[Dict[str, Any]],
    sku_analyses: List[Dict[str, Any]],
    days_to_holiday: int,
) -> Dict[str, Any]:
    """Hitung baseline pengadaan konvensional: mengulang order bulan puncak sebelumnya tanpa AI."""
    # Ambil kuantitas bulan Mei (bulan aktif sebelumnya) tanpa memperhitungkan hari libur/alternatif vendor.
    analysis_map = {s["sku_id"]: s for s in sku_analyses}
    total_cost = 0.0
    healthy_cost = 0.0
    stockout_acc = 0.0
    waste_acc = 0.0

    for sku_raw in skus_raw:
        s_an = analysis_map[sku_raw["sku_id"]]
        last_active_qty = float(sku_raw["history"][-2]["qty"])  # bulan Mei penuh
        price = float(s_an["unit_cost_rp"])
        spend = last_active_qty * price
        total_cost += spend
        if s_an["nutrition"] == "Pangan Pokok Bergizi":
            healthy_cost += spend

        # Jika mendekati libur namun tetap memesan porsi bulan aktif penuh, limbah melonjak tajam!
        holiday_penalty = 2.1 if days_to_holiday <= 10 and s_an["shelf_life"] in {"Rendah", "Sedang"} else 1.25
        slow_penalty = 1.6 if s_an["latest_state"] == "Slow-Moving" else 1.0
        waste_acc += float(s_an["p_food_waste"]) * holiday_penalty * slow_penalty
        stockout_acc += float(s_an["p_stockout"]) * 0.9

    n_items = max(len(skus_raw), 1)
    return {
        "strategy_id": "baseline_repeat_last",
        "title": "Baseline Konvensional (Ulangi Pesanan Terakhir)",
        "total_cost_rp": round(total_cost, 0),
        "avg_stockout_risk_pct": round(min(95.0, stockout_acc / n_items * 100.0), 1),
        "avg_waste_risk_pct": round(min(95.0, waste_acc / n_items * 100.0), 1),
        "kantin_sehat_pct": round((healthy_cost / total_cost * 100.0) if total_cost > 0 else 0.0, 1),
    }


def generate_three_procurement_paths(
    skus_raw: List[Dict[str, Any]],
    forecast_data: Dict[str, Any],
    budget_max_rp: float = 13500000.0,
    days_to_holiday: int = 18,
    recent_receipt_items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Hasilkan evaluasi FOL KB + 3 jalur solusi Beam Search + perbandingan terhadap baseline."""
    sku_analyses = forecast_data["sku_analyses"]
    kb = FirstOrderLogicKB()
    kb.tell("budget_max_rp", budget_max_rp)
    kb.tell("days_to_holiday", days_to_holiday)
    kb.tell("min_health_pct", 50.0)

    fol_context = kb.reason(sku_analyses, recent_receipt_items=recent_receipt_items)
    baseline = compute_repeat_last_order_baseline(skus_raw, sku_analyses, days_to_holiday)

    paths: List[Dict[str, Any]] = []
    for sid in ("hemat_modal", "anti_kosong", "minim_limbah_sehat"):
        plan = run_beam_search_strategy(
            sku_analyses=sku_analyses,
            strategy_id=sid,
            fol_context=fol_context,
            budget_max=budget_max_rp,
            beam_width=16,
        )
        m = plan["metrics"]
        base_cost = max(baseline["total_cost_rp"], 1.0)
        base_waste = max(baseline["avg_waste_risk_pct"], 0.1)
        base_so = max(baseline["avg_stockout_risk_pct"], 0.1)

        plan["comparison_vs_baseline"] = {
            "savings_rp": round(baseline["total_cost_rp"] - m["total_cost_rp"], 0),
            "savings_pct": round((baseline["total_cost_rp"] - m["total_cost_rp"]) / base_cost * 100.0, 1),
            "waste_reduction_pct": round((base_waste - m["avg_waste_risk_pct"]) / base_waste * 100.0, 1),
            "stockout_reduction_pct": round((base_so - m["avg_stockout_risk_pct"]) / base_so * 100.0, 1),
        }
        paths.append(plan)

    return {
        "parameters": {
            "budget_max_rp": budget_max_rp,
            "days_to_holiday": days_to_holiday,
            "active_days_forecast": forecast_data["next_month_context"]["active_days"],
            "calendar_phase": forecast_data["next_month_context"]["calendar_phase"],
        },
        "fol_reasoning": {
            "hygiene_alert": fol_context["hygiene_alert"],
            "oil_ratio": fol_context["oil_ratio"],
            "clearance_bundles": fol_context["clearance_bundles"],
            "rule_traces": fol_context["rule_traces"],
        },
        "baseline": baseline,
        "paths": paths,
    }
