"""Server web KantinLens AI berbasis Python ThreadingHTTPServer (tanpa dependensi framework berat)."""

from __future__ import annotations

import base64
import copy
import json
import mimetypes
import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

from src.adaptive import recommend, shopping_skus
from src.benchmarks import run_all_benchmarks
from src.hmm_forecaster import analyze_calendar_and_forecast
from src.kb_planner import generate_three_procurement_paths
from src.ml_classifier import MultiOutputCanteenClassifier, compute_kantin_sehat_index
from src.nlp_normalizer import detect_price_and_shrinkflation, normalize_receipt_lines
from src.ocr_client import (
    DHASH_MAX_HAMMING_DISTANCE,
    ReceiptDeduplicator,
    ReceiptPayload,
    build_payload_from_sample,
    compute_image_dhash,
    compute_metadata_checksum,
    extract_receipt_with_gemini,
    hamming_distance_hex,
    parse_raw_receipt_text,
    render_receipt_png,
)


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
WEB_DIR = ROOT_DIR / "web"
GENERATED_RECEIPT_DIR = DATA_DIR / "generated_receipts"


class AppState:
    """Penyimpanan status aplikasi dalam memori selama sesi demo berjalan."""

    def __init__(self) -> None:
        self.samples: List[Dict[str, Any]] = json.loads((DATA_DIR / "sample_receipts.json").read_text(encoding="utf-8"))
        self.annotated_skus: List[Dict[str, str]] = json.loads((DATA_DIR / "annotated_skus.json").read_text(encoding="utf-8"))
        self.calendar_skus_base: List[Dict[str, Any]] = json.loads((DATA_DIR / "school_calendar_12m.json").read_text(encoding="utf-8"))["skus"]

        self.shopping_catalog = shopping_skus(self.calendar_skus_base)

        # Bangun model ML & cache benchmark saat startup agar respons API instan.
        self.classifier = MultiOutputCanteenClassifier(self.annotated_skus, model_type="nb")
        self.benchmarks = run_all_benchmarks(DATA_DIR)

        # Render PNG realistis untuk setiap contoh nota agar bisa diunduh & diunggah ulang untuk uji dHash.
        self.sample_dhashes: Dict[str, str] = {}
        for sample in self.samples:
            png_path = GENERATED_RECEIPT_DIR / f"{sample['id']}.png"
            png_bytes = render_receipt_png(sample, out_path=png_path)
            self.sample_dhashes[sample["id"]] = compute_image_dhash(png_bytes)

        self.deduplicator = ReceiptDeduplicator()
        self.scanned_receipts: List[Dict[str, Any]] = []
        self.last_forecast_params = {
            "active_days": 22,
            "calendar_phase": "Aktif Tinggi",
            "budget_max_rp": 13500000.0,
            "days_to_holiday": 18,
        }

    def reset_session(self) -> None:
        self.deduplicator.reset()
        self.scanned_receipts.clear()

    def _effective_skus(self) -> List[Dict[str, Any]]:
        """Gabungkan nota yang baru dipindai di sesi aktif ke data bulan terakhir untuk demo langsung."""
        skus = copy.deepcopy(self.calendar_skus_base)
        sku_map = {s["sku_id"]: s for s in skus}
        for rec in self.scanned_receipts:
            for item in rec["items"]:
                sid = item.get("matched_sku_id")
                if sid and sid in sku_map:
                    # Tambahkan restock yang baru discan ke observasi bulan terakhir (Mei/bulan berjalan).
                    last_hist = sku_map[sid]["history"][-2]
                    last_hist["qty"] = round(float(last_hist["qty"]) + float(item["qty_std"]), 2)
                    last_hist["restock_freq"] = int(last_hist["restock_freq"]) + 1
                    last_hist["unit_price"] = float(item["unit_cost_rp"])
        return skus

    def build_analytics_and_plan(
        self,
        active_days: Optional[int] = None,
        calendar_phase: Optional[str] = None,
        budget_max_rp: Optional[float] = None,
        days_to_holiday: Optional[int] = None,
    ) -> Dict[str, Any]:
        if active_days is not None:
            self.last_forecast_params["active_days"] = int(active_days)
        if calendar_phase is not None:
            self.last_forecast_params["calendar_phase"] = str(calendar_phase)
        if budget_max_rp is not None:
            self.last_forecast_params["budget_max_rp"] = float(budget_max_rp)
        if days_to_holiday is not None:
            self.last_forecast_params["days_to_holiday"] = int(days_to_holiday)

        skus = self._effective_skus()
        forecast = analyze_calendar_and_forecast(
            skus=skus,
            next_month_active_days=int(self.last_forecast_params["active_days"]),
            next_month_phase=str(self.last_forecast_params["calendar_phase"]),
        )
        recent_items = self.scanned_receipts[-1]["items"] if self.scanned_receipts else None
        plan = generate_three_procurement_paths(
            skus_raw=skus,
            forecast_data=forecast,
            budget_max_rp=float(self.last_forecast_params["budget_max_rp"]),
            days_to_holiday=int(self.last_forecast_params["days_to_holiday"]),
            recent_receipt_items=recent_items,
        )
        return {"forecast": forecast, "planner": plan}

    def scan_receipt(self, body: Dict[str, Any]) -> Dict[str, Any]:
        mode = str(body.get("mode", "sample"))
        payload: ReceiptPayload

        if mode == "sample":
            sample_id = str(body.get("sample_id", "NOTA-01"))
            sample = next((s for s in self.samples if s["id"] == sample_id), self.samples[0])
            payload = build_payload_from_sample(sample)
        elif mode == "text":
            raw_text = str(body.get("raw_text", "")).strip()
            if not raw_text:
                raise ValueError("Teks nota masih kosong.")
            payload = parse_raw_receipt_text(
                raw_text=raw_text,
                merchant=str(body.get("merchant", "TOKO GROSIR MANUAL")),
                date=str(body.get("date", "2026-11-20")),
                receipt_id=f"MNL-{len(self.scanned_receipts) + 1:02d}",
            )
        elif mode == "image":
            b64_data = str(body.get("image_base64", ""))
            if "," in b64_data:
                b64_data = b64_data.split(",", 1)[1]
            if not b64_data:
                raise ValueError("Berkas gambar nota tidak ditemukan.")
            image_bytes = base64.b64decode(b64_data)
            uploaded_dhash = compute_image_dhash(image_bytes)
            api_key = os.environ.get("GEMINI_API_KEY", "").strip()
            use_live = bool(body.get("use_vision_api", False)) and bool(api_key)

            if use_live:
                payload = extract_receipt_with_gemini(image_bytes, api_key)
            else:
                # Cocokkan dHash unggahan terhadap nota contoh agar PNG yang diunduh lalu diunggah kembali langsung terbaca realistis.
                matched_sample = None
                for sample in self.samples:
                    if hamming_distance_hex(uploaded_dhash, self.sample_dhashes[sample["id"]]) <= DHASH_MAX_HAMMING_DISTANCE:
                        matched_sample = sample
                        break
                if matched_sample is not None:
                    payload = build_payload_from_sample(matched_sample)
                    payload.source_mode = "image_upload_matched"
                    payload.dhash_hex = uploaded_dhash
                    payload.api_used = "Local OCR Image Simulator (dHash Matched)"
                else:
                    fallback_text = str(body.get("override_text", "")).strip()
                    if not fallback_text:
                        raise ValueError("Foto tidak dikenal. Gunakan teks atau aktifkan Gemini Vision.")
                    payload = parse_raw_receipt_text(
                        raw_text=fallback_text,
                        merchant=str(body.get("merchant", "FOTO NOTA UNGGAHAN")),
                        date=str(body.get("date", "2026-11-22")),
                        receipt_id=f"IMG-{len(self.scanned_receipts) + 1:02d}",
                    )
                    payload.source_mode = "image_upload_local"
                    payload.dhash_hex = uploaded_dhash
                    payload.api_used = "Local Image Hash + Simulasi OCR (Set GEMINI_API_KEY untuk Vision API eksternal)"
        else:
            raise ValueError(f"Mode pindai tidak dikenal: {mode}")

        # Cek duplikasi nota via metadata checksum & perceptual difference hash (dHash).
        is_dup, dup_detail = self.deduplicator.check_and_register(payload)
        if is_dup:
            return {
                "accepted": False,
                "duplicate_guard": dup_detail,
                "receipt": payload.to_dict(),
            }

        # Tahap NLP Normalizer -> Harga Satuan & Shrinkflation -> Multi-Output ML Classifier -> Kantin Sehat & FOL.
        norm_objs = normalize_receipt_lines([l.to_dict() for l in payload.lines], self.shopping_catalog)
        anomalies = detect_price_and_shrinkflation(norm_objs, self.calendar_skus_base)
        norm_dicts = [n.to_dict() for n in norm_objs]
        classified_items = self.classifier.classify_items(norm_dicts)
        kantin_sehat = compute_kantin_sehat_index(classified_items)

        record = {
            "receipt": payload.to_dict(),
            "items": classified_items,
            "anomalies": anomalies,
            "kantin_sehat": kantin_sehat,
            "low_confidence_count": sum(1 for it in classified_items if it["needs_review"]),
        }
        self.scanned_receipts.append(record)

        # Jalankan ulang analitik & FOL agar peringatan nota langsung muncul (termasuk cek higiene minyak goreng).
        dynamic = self.build_analytics_and_plan()
        return {
            "accepted": True,
            "duplicate_guard": None,
            "scan_result": record,
            "fol_alerts": dynamic["planner"]["fol_reasoning"],
            "ledger_count": len(self.scanned_receipts),
        }


APP_STATE = AppState()
ADAPTIVE_RESULTS = json.loads((DATA_DIR / "adaptive_results.json").read_text(encoding="utf8"))


class KantinLensHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler melayani halaman statis HTML/CSS/JS dan endpoint JSON REST."""

    server_version = "KantinLensAI/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Redam log HTTP per-aset agar terminal tetap bersih saat demo.
        pass

    def _send_json(self, data: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Berkas tidak ditemukan.")
            return
        ctype, _ = mimetypes.guess_type(str(path))
        if path.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif path.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif path.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path == "/api/state":
            dynamic = APP_STATE.build_analytics_and_plan()
            self._send_json(
                {
                    "gemini_api_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
                    "samples": [
                        {
                            "id": s["id"],
                            "title": s["title"],
                            "description": s["description"],
                            "merchant": s["merchant"],
                            "date": s["date"],
                            "lines": s["lines"],
                            "preview_url": f"/receipts/{s['id']}.png",
                        }
                        for s in APP_STATE.samples
                    ],
                    "ledger": {
                        "scanned_count": len(APP_STATE.scanned_receipts),
                        "receipts": APP_STATE.scanned_receipts,
                    },
                    "analytics": dynamic["forecast"],
                    "planner": dynamic["planner"],
                    "benchmarks": APP_STATE.benchmarks,
                    "experiment": ADAPTIVE_RESULTS,
                }
            )
            return

        if path == "/api/benchmarks":
            self._send_json(APP_STATE.benchmarks)
            return

        if path.startswith("/receipts/"):
            fname = Path(path).name
            self._send_file(GENERATED_RECEIPT_DIR / fname)
            return

        rel = "index.html" if path in {"/", ""} else path.lstrip("/")
        safe_path = (WEB_DIR / rel).resolve()
        if WEB_DIR.resolve() not in safe_path.parents and safe_path != WEB_DIR.resolve():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        self._send_file(safe_path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json({"error": "Payload JSON tidak valid."}, status=HTTPStatus.BAD_REQUEST)
            return

        try:
            if path == "/api/shopping":
                self._send_json(recommend(APP_STATE.shopping_catalog, APP_STATE.scanned_receipts, body))
                return

            if path == "/api/scan":
                res = APP_STATE.scan_receipt(body)
                self._send_json(res)
                return

            if path == "/api/plan":
                dynamic = APP_STATE.build_analytics_and_plan(
                    active_days=body.get("active_days"),
                    calendar_phase=body.get("calendar_phase"),
                    budget_max_rp=body.get("budget_max_rp"),
                    days_to_holiday=body.get("days_to_holiday"),
                )
                self._send_json(dynamic)
                return

            if path == "/api/reset":
                APP_STATE.reset_session()
                dynamic = APP_STATE.build_analytics_and_plan(
                    active_days=22,
                    calendar_phase="Aktif Tinggi",
                    budget_max_rp=13500000.0,
                    days_to_holiday=18,
                )
                self._send_json({"reset": True, "analytics": dynamic["forecast"], "planner": dynamic["planner"]})
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Endpoint tidak ditemukan.")
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), KantinLensHandler)
    print(f"KantinLens AI berjalan di http://{host}:{port} (Ctrl+C untuk berhenti)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer KantinLens AI dihentikan.")
    finally:
        server.server_close()


if __name__ == "__main__":
    port_arg = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8765"))
    run_server(port=port_arg)
