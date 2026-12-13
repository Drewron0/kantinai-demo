"""Model ketidakpastian & peramalan stok kantin berbasis kalender sekolah.

Mencakup:
1. Hidden Markov Model (HMM) 3-state (Fast-Moving, Normal, Slow-Moving) dengan
   algoritma Forward dan Viterbi di atas laju restock yang dinormalisasi hari sekolah.
2. Bayesian Risk Network untuk probabilitas Stockout dan Food Waste.
3. Peramal kebutuhan bahan baku bulanan (Beras, Telur, Minyak Goreng, dll.) dengan
   95% Prediction Interval serta deteksi bulan paling ramai vs paling sepi.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np


HMM_STATES = ("Fast-Moving", "Normal", "Slow-Moving")


class LatentDemandHMM:
    """HMM 3-state untuk mengklasifikasi status pergerakan produk di balik fluktuasi hari sekolah."""

    def __init__(self) -> None:
        # Prior awal seimbang condong ke Normal.
        self.pi = np.array([0.30, 0.50, 0.20], dtype=np.float64)
        # Matriks transisi T[i, j] = P(S_t = j | S_{t-1} = i).
        self.transition = np.array(
            [
                [0.74, 0.22, 0.04],  # Fast-Moving
                [0.18, 0.66, 0.16],  # Normal
                [0.05, 0.21, 0.74],  # Slow-Moving
            ],
            dtype=np.float64,
        )
        # Parameter emisi Gaussian pada rasio laju harian ternormalisasi r = rate_obs / baseline_rate:
        # Fast-Moving ~ 1.08 (+/- 0.14), Normal ~ 0.90 (+/- 0.14), Slow-Moving ~ 0.45 (+/- 0.16)
        self.emission_means = np.array([1.06, 0.88, 0.45], dtype=np.float64)
        self.emission_stds = np.array([0.14, 0.14, 0.17], dtype=np.float64)

    def _emission_likelihoods(self, obs_ratio: float) -> np.ndarray:
        """Hitung kepadatan Gaussian P(E_t | S_t = s) untuk ketiga state."""
        diff = obs_ratio - self.emission_means
        var = self.emission_stds ** 2
        density = (1.0 / np.sqrt(2.0 * np.pi * var)) * np.exp(-0.5 * (diff ** 2) / var)
        return np.maximum(density, 1e-12)

    def forward_and_viterbi(self, obs_ratios: List[float]) -> Dict[str, Any]:
        """Jalankan algoritma Forward (posterior) & Viterbi (jalur state optimal) sekaligus."""
        n_steps = len(obs_ratios)
        n_states = len(HMM_STATES)

        # 1. Forward Algorithm dengan normalisasi setiap langkah agar terhindar dari underflow.
        alpha = np.zeros((n_steps, n_states), dtype=np.float64)
        alpha[0] = self.pi * self._emission_likelihoods(obs_ratios[0])
        alpha[0] /= max(float(alpha[0].sum()), 1e-12)

        for t in range(1, n_steps):
            em = self._emission_likelihoods(obs_ratios[t])
            alpha[t] = (alpha[t - 1] @ self.transition) * em
            alpha[t] /= max(float(alpha[t].sum()), 1e-12)

        # 2. Viterbi Decoding di domain log-probabilitas.
        log_dp = np.zeros((n_steps, n_states), dtype=np.float64)
        backptr = np.zeros((n_steps, n_states), dtype=int)
        log_T = np.log(self.transition)

        log_dp[0] = np.log(self.pi) + np.log(self._emission_likelihoods(obs_ratios[0]))
        for t in range(1, n_steps):
            log_em = np.log(self._emission_likelihoods(obs_ratios[t]))
            for s in range(n_states):
                cand = log_dp[t - 1] + log_T[:, s]
                best_prev = int(np.argmax(cand))
                backptr[t, s] = best_prev
                log_dp[t, s] = cand[best_prev] + log_em[s]

        best_path_idx = [0] * n_steps
        best_path_idx[-1] = int(np.argmax(log_dp[-1]))
        for t in range(n_steps - 2, -1, -1):
            best_path_idx[t] = int(backptr[t + 1, best_path_idx[t + 1]])

        viterbi_states = [HMM_STATES[idx] for idx in best_path_idx]
        posterior_last = {HMM_STATES[s]: round(float(alpha[-1, s]), 4) for s in range(n_states)}
        return {
            "latest_state": viterbi_states[-1],
            "viterbi_path": viterbi_states,
            "posterior_last": posterior_last,
            "monthly_posteriors": [
                {HMM_STATES[s]: round(float(alpha[t, s]), 3) for s in range(n_states)}
                for t in range(n_steps)
            ],
        }


class BayesianRiskNetwork:
    """Jaringan Bayesian untuk mengestimasi P(Stockout) dan P(FoodWaste) dari kondisi pasar & kalender."""

    @staticmethod
    def infer_risks(
        calendar_phase: str,
        shelf_life: str,
        latent_state: str,
        price_volatile: bool,
    ) -> Dict[str, Any]:
        # Base prior P(Stockout) berdasarkan permintaan laten dan fase kalender.
        stockout_base = {"Fast-Moving": 0.34, "Normal": 0.14, "Slow-Moving": 0.04}[latent_state]
        phase_so_mult = {"Aktif Tinggi": 1.35, "Ujian": 1.10, "Aktif Sedang": 0.90, "Pra-Libur": 0.35}.get(
            calendar_phase, 1.0
        )
        p_stockout = min(0.92, round(stockout_base * phase_so_mult, 3))

        # Base prior P(FoodWaste) dipengaruhi masa simpan pendek, fase pra-libur, dan pergerakan lambat.
        waste_shelf = {"Rendah": 0.32, "Sedang": 0.14, "Tinggi": 0.06}.get(shelf_life, 0.12)
        state_waste_mult = {"Fast-Moving": 0.65, "Normal": 1.00, "Slow-Moving": 1.85}[latent_state]
        phase_waste_mult = {"Pra-Libur": 1.90, "Aktif Sedang": 1.10, "Ujian": 1.05, "Aktif Tinggi": 0.85}.get(
            calendar_phase, 1.0
        )
        price_mult = 1.12 if price_volatile else 1.0
        p_waste = min(0.95, round(waste_shelf * state_waste_mult * phase_waste_mult * price_mult, 3))

        return {
            "p_stockout": p_stockout,
            "p_food_waste": p_waste,
            "risk_summary": (
                "Risiko Kehabisan Tinggi" if p_stockout >= 0.30
                else ("Risiko Limbah/Deadstock Tinggi" if p_waste >= 0.30 else "Risiko Terkendali")
            ),
        }


def analyze_calendar_and_forecast(
    skus: List[Dict[str, Any]],
    next_month_active_days: int = 21,
    next_month_phase: str = "Aktif Tinggi",
) -> Dict[str, Any]:
    """Jalankan HMM + Bayesian Risk + Regresi Kalender 12 bulan untuk seluruh SKU kantin."""
    hmm = LatentDemandHMM()
    bayes = BayesianRiskNetwork()
    sku_analyses: List[Dict[str, Any]] = []

    # Agregasi profil keramaian bulan dari seluruh SKU.
    months = [h["month"] for h in skus[0]["history"]]
    monthly_totals: List[Dict[str, Any]] = []
    for m_idx, month_name in enumerate(months):
        total_spend = 0.0
        total_waste = 0.0
        total_freq = 0
        sample_hist = skus[0]["history"][m_idx]
        for sku in skus:
            h = sku["history"][m_idx]
            total_spend += float(h["qty"]) * float(h["unit_price"])
            total_waste += float(h["waste_qty"])
            total_freq += int(h["restock_freq"])
        monthly_totals.append(
            {
                "month": month_name,
                "active_days": int(sample_hist["active_days"]),
                "calendar_phase": sample_hist["calendar_phase"],
                "event_note": sample_hist["event_note"],
                "total_spend_rp": round(total_spend, 0),
                "total_restock_freq": total_freq,
                "total_waste_units": round(total_waste, 1),
            }
        )

    busiest = max(monthly_totals, key=lambda x: (x["active_days"], x["total_spend_rp"]))
    quietest = min(monthly_totals, key=lambda x: (x["active_days"], x["total_spend_rp"]))

    predicted_next_cashflow_rp = 0.0
    for sku in skus:
        hist = sku["history"]
        base_rate = max(float(sku["baseline_daily_rate"]), 1e-6)
        obs_ratios = [
            float(h["qty"]) / max(int(h["active_days"]), 1) / base_rate
            for h in hist
        ]
        hmm_out = hmm.forward_and_viterbi(obs_ratios)
        latest_state = hmm_out["latest_state"]

        # Regresi sederhana: y = qty, x = active_days, dibobotkan tren 4 bulan terakhir agar adaptif pada item yang melambat.
        x_days = np.array([float(h["active_days"]) for h in hist], dtype=np.float64)
        y_qty = np.array([float(h["qty"]) for h in hist], dtype=np.float64)
        daily_rates = y_qty / np.maximum(x_days, 1.0)
        recent_rate = float(np.mean(daily_rates[-3:]))
        overall_rate = float(np.mean(daily_rates))
        blended_rate = 0.65 * recent_rate + 0.35 * overall_rate

        phase_factor = {"Aktif Tinggi": 1.04, "Ujian": 0.98, "Aktif Sedang": 0.95, "Pra-Libur": 0.72}.get(
            next_month_phase, 1.0
        )
        pred_qty = round(blended_rate * next_month_active_days * phase_factor, 1)

        # Hitung standar error residual historis terhadap prediksi berbasis hari aktif.
        fitted_hist = blended_rate * x_days
        residuals = y_qty - fitted_hist
        sigma = float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 1.0
        ci_half = round(1.96 * sigma, 1)
        ci_low = max(0.0, round(pred_qty - ci_half, 1))
        ci_high = round(pred_qty + ci_half, 1)

        latest_price = float(hist[-1]["unit_price"])
        mean_p = float(sku["historical_price_mean"])
        std_p = max(float(sku["historical_price_std"]), 1.0)
        z_price = (latest_price - mean_p) / std_p
        bayesian_risks = bayes.infer_risks(
            calendar_phase=next_month_phase,
            shelf_life=sku["shelf_life"],
            latent_state=latest_state,
            price_volatile=z_price > 1.8,
        )

        # Kebutuhan rata-rata bulanan sepanjang tahun aktif (>= 15 hari).
        active_month_qtys = [float(h["qty"]) for h in hist if int(h["active_days"]) >= 15]
        avg_active_monthly_qty = round(float(np.mean(active_month_qtys)), 1)

        est_spend = pred_qty * latest_price
        predicted_next_cashflow_rp += est_spend

        sku_analyses.append(
            {
                "sku_id": sku["sku_id"],
                "name": sku["name"],
                "category": sku["category"],
                "shelf_life": sku["shelf_life"],
                "nutrition": sku["nutrition"],
                "unit": sku["unit"],
                "unit_cost_rp": latest_price,
                "alt_vendor_cost_rp": float(sku["alt_vendor_cost_rp"]),
                "alt_vendor_name": sku["alt_vendor_name"],
                "price_z_score": round(z_price, 2),
                "fried_driver": bool(sku.get("fried_driver", False)),
                "latest_state": latest_state,
                "posterior_last": hmm_out["posterior_last"],
                "viterbi_path": hmm_out["viterbi_path"],
                "recent_daily_rate": round(recent_rate, 2),
                "avg_active_monthly_qty": avg_active_monthly_qty,
                "predicted_next_qty": pred_qty,
                "ci_95_half": ci_half,
                "ci_95_range": [ci_low, ci_high],
                "predicted_spend_rp": round(est_spend, 0),
                "p_stockout": bayesian_risks["p_stockout"],
                "p_food_waste": bayesian_risks["p_food_waste"],
                "risk_summary": bayesian_risks["risk_summary"],
                "total_annual_waste": round(sum(float(h["waste_qty"]) for h in hist), 1),
            }
        )

    # Ringkasan khusus bahan pokok dapur (pertanyaan inti pengguna: beras/telur/minyak per bulan).
    staple_ids = {"BRS_PNDN", "TLR_AYM", "MNYK_GRG", "TPG_TRG"}
    staple_summary = [s for s in sku_analyses if s["sku_id"] in staple_ids]

    return {
        "next_month_context": {
            "active_days": next_month_active_days,
            "calendar_phase": next_month_phase,
            "predicted_cashflow_rp": round(predicted_next_cashflow_rp, 0),
        },
        "busiest_month": busiest,
        "quietest_month": quietest,
        "monthly_calendar_overview": monthly_totals,
        "staple_monthly_summary": staple_summary,
        "sku_analyses": sku_analyses,
        "fast_moving": [s for s in sku_analyses if s["latest_state"] == "Fast-Moving"],
        "slow_moving": [s for s in sku_analyses if s["latest_state"] == "Slow-Moving"],
    }


def evaluate_forecast_baselines(skus: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Bandingkan akurasi peramalan HMM+Kalender vs SQL SUM Mean vs 3-Month SMA pada bulan ke 4..12."""
    models = ("SQL SUM Mean Baseline", "3-Month SMA Baseline", "HMM + Calendar Forecaster")
    errors: Dict[str, List[float]] = {m: [] for m in models}
    abs_pct_errors: Dict[str, List[float]] = {m: [] for m in models}
    ci_covered = 0
    total_evals = 0

    for sku in skus:
        hist = sku["history"]
        qtys = [float(h["qty"]) for h in hist]
        days = [max(float(h["active_days"]), 1.0) for h in hist]
        for t in range(3, len(hist)):
            actual = qtys[t]
            # 1. SQL Mean tanpa sadar hari libur.
            pred_sql = float(np.mean(qtys[:t]))
            # 2. Moving Average 3 bulan terakhir tanpa faktor kalender.
            pred_sma = float(np.mean(qtys[t - 3:t]))
            # 3. HMM + Calendar: laju per hari aktif 3 bulan terakhir x hari aktif bulan target.
            rates_prev = [qtys[k] / days[k] for k in range(max(0, t - 3), t)]
            pred_hmm = float(np.mean(rates_prev)) * days[t]

            res_hist = [qtys[k] - float(np.mean(rates_prev)) * days[k] for k in range(t)]
            sigma = float(np.std(res_hist, ddof=1)) if len(res_hist) > 1 else 2.0
            sigma = max(sigma, 0.10 * pred_hmm)
            if abs(actual - pred_hmm) <= 1.96 * sigma:
                ci_covered += 1
            total_evals += 1

            for m, pred in zip(models, (pred_sql, pred_sma, pred_hmm)):
                err = actual - pred
                errors[m].append(err)
                abs_pct_errors[m].append(abs(err) / max(actual, 1.0) * 100.0)

    metrics: Dict[str, Dict[str, float]] = {}
    for m in models:
        arr = np.array(errors[m], dtype=np.float64)
        metrics[m] = {
            "rmse": round(float(np.sqrt(np.mean(arr ** 2))), 2),
            "mae": round(float(np.mean(np.abs(arr))), 2),
            "mape_pct": round(float(np.mean(abs_pct_errors[m])), 2),
            "ci_95_coverage_pct": round(ci_covered / max(total_evals, 1) * 100.0, 1)
            if m == "HMM + Calendar Forecaster"
            else 0.0,
        }
    return {"evaluated_points": total_evals, "models": metrics}
