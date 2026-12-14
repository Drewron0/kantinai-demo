"""Normalisasi teks nota grosir (NLP), konversi satuan kemasan, dan deteksi anomali harga/shrinkflation."""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple


# Kamus ekspansi singkatan khas nota grosir Indonesia -> istilah baku terbaca.
ABBREVIATION_MAP: Dict[str, str] = {
    "BRS": "Beras",
    "PNDN": "Pandan",
    "WNG": "Wangi",
    "TLR": "Telur",
    "AYM": "Ayam",
    "NGR": "Negeri",
    "MNYK": "Minyak",
    "GRG": "Goreng",
    "TPG": "Tepung",
    "TRG": "Terigu",
    "GLP": "Gula Pasir",
    "SYR": "Sayur",
    "RTI": "Roti",
    "SSU": "Susu",
    "CHTZS": "Cheetos",
    "CHTZ": "Cheetos",
    "JGNG": "Jagung",
    "BKR": "Bakar",
    "RMPT": "Rumput",
    "BENG2": "Beng-Beng",
    "WFR": "Wafer",
    "KCMP": "Kecap",
    "GLAS": "Gelas",
    "KRNG": "karung",
    "KRG": "karung",
    "PCH": "pouch",
    "JRG": "jerigen",
    "BKS": "bungkus",
    "PK": "pak",
    "DUS": "dus",
    "BOX": "box",
    "RAK": "rak",
    "PCS": "pcs",
}

# Ukuran kemasan baku bila tidak ditulis eksplisit di teks nota.
DEFAULT_PACK_UNITS: Dict[str, Tuple[float, str]] = {
    "RAK": (1.8, "kg"),     # 1 rak telur ~ 30 butir = 1.8 kg
    "KRNG": (5.0, "kg"),
    "KRG": (25.0, "kg"),
    "SAK": (10.0, "kg"),
    "DUS": (24.0, "pcs"),
    "BOX": (24.0, "pcs"),
    "KARTON": (24.0, "pcs"),
    "RENTENG": (10.0, "pcs"),
    "TOPLES": (24.0, "pcs"),
    "JRG": (5.0, "L"),
    "PCH": (2.0, "L"),
}

# Ukuran netto standar untuk mendeteksi shrinkflation (isi menyusut, harga tetap/naik).
KNOWN_NET_GRAMS: List[Tuple[str, float, float]] = [
    ("cheetos", 15.0, 1700.0),
    ("lays", 14.0, 1800.0),
    ("beng-beng", 20.0, 1850.0),
    ("chitato", 15.0, 1900.0),
]


@dataclass
class NormalizedItem:
    raw_text: str
    expanded_name: str
    matched_sku_id: Optional[str]
    qty_std: float
    unit_std: str
    pack_gram_or_ml: Optional[float]
    line_total_rp: float
    unit_cost_rp: float
    ocr_confidence: float
    needs_review: bool
    conversion_trace: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def expand_wholesale_abbreviations(raw_text: str) -> str:
    """Bersihkan simbol harga nota lalu uraikan singkatan toko menjadi nama produk jelas."""
    # Hapus ekor harga "@72500" sebelum dibaca sebagai deskripsi produk.
    head = re.sub(r"@.*$", "", raw_text).strip()
    tokens = re.split(r"\s+", head)
    expanded: List[str] = []
    for tok in tokens:
        upper_tok = re.sub(r"[^A-Z0-9-]", "", tok.upper())
        # Pertahankan ukuran (5KG, 2L, 30PCS) tanpa mengubah maknanya.
        if re.match(r"^\d+(?:KG|G|GR|L|ML|PCS)$", upper_tok):
            piece = tok.lower()
        elif upper_tok in ABBREVIATION_MAP:
            piece = ABBREVIATION_MAP[upper_tok]
        else:
            piece = tok.title() if tok.isupper() else tok
        # Hindari duplikasi berurutan seperti "GLP GULA PASIR" -> "Gula Pasir Gula Pasir".
        existing_tail = " ".join(expanded).lower()
        if not expanded or piece.lower() not in existing_tail.split()[-2:]:
            if piece.lower() != "gula pasir" or "gula" not in raw_text.lower().replace("glp", ""):
                expanded.append(piece)
            elif upper_tok != "GLP":
                expanded.append(piece)
    return " ".join(expanded)


def convert_to_standard_unit(raw_text: str) -> Tuple[float, str, Optional[float], str]:
    """Konversi frasa kuantitas nota (dus/rak/karung/pouch/gram/mL) ke (qty, unit_std, net_size, trace)."""
    text_u = re.sub(r"@.*$", "", raw_text).upper()

    # 1. Ekstrak berat/volume per unit (misal 5KG, 2L, 600ML, 15G).
    kg_match = re.search(r"(\d+(?:[.,]\d+)?)\s*KG\b", text_u)
    liter_match = re.search(r"(\d+(?:[.,]\d+)?)\s*L\b", text_u)
    gram_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:G|GR)\b", text_u)
    ml_match = re.search(r"(\d+(?:[.,]\d+)?)\s*ML\b", text_u)

    # 2. Ekstrak pengali jumlah kemasan besar (misal "4 KRNG", "2 DUS", "3 BOX").
    pack_match = re.search(
        r"(\d+)\s*(KRNG|KRG|SAK|RAK|DUS|BOX|KARTON|RENTENG|TOPLES|JRG|PCH|PK|BKS|SET|PCS)\b",
        text_u,
    )
    pcs_per_pack_match = re.search(r"(\d+)\s*PCS\b", text_u)

    # Kasus khusus Telur per Rak: 1 RAK = 30 butir = 1.8 kg baku.
    if "RAK" in text_u and ("TLR" in text_u or "TELUR" in text_u):
        rak_cnt_m = re.search(r"(\d+)\s*RAK\b", text_u)
        rak_cnt = float(rak_cnt_m.group(1)) if rak_cnt_m else 1.0
        qty_kg = round(rak_cnt * 1.8, 2)
        return qty_kg, "kg", None, f"{int(rak_cnt)} rak x 1,8 kg/rak = {qty_kg} kg"

    # Kasus snack/minuman eceran dalam DUS/BOX berisi N pcs (misal "2 DUS 40PCS").
    if pack_match and pack_match.group(2) in {"DUS", "BOX", "KARTON", "RENTENG", "TOPLES", "PK"}:
        pack_count = float(pack_match.group(1))
        pack_type = pack_match.group(2)
        if kg_match and pack_type == "PK":
            per_pack_kg = float(kg_match.group(1).replace(",", "."))
            qty_kg = round(pack_count * per_pack_kg, 2)
            return qty_kg, "kg", None, f"{int(pack_count)} {pack_type.lower()} x {per_pack_kg} kg = {qty_kg} kg"
        if pcs_per_pack_match and pack_type != "PCS":
            pcs_each = float(pcs_per_pack_match.group(1))
        else:
            pcs_each = DEFAULT_PACK_UNITS.get(pack_type, (1.0, "pcs"))[0]
        total_pcs = round(pack_count * pcs_each, 2)
        net_size = (
            float(gram_match.group(1).replace(",", ".")) if gram_match
            else float(ml_match.group(1).replace(",", ".")) if ml_match
            else None
        )
        return (
            total_pcs,
            "pcs",
            net_size,
            f"{int(pack_count)} {pack_type.lower()} x {int(pcs_each)} pcs = {int(total_pcs)} pcs",
        )

    # Kasus kemasan berat (kg) seperti Beras, Tepung, Sayur, Gula.
    if kg_match:
        per_unit_kg = float(kg_match.group(1).replace(",", "."))
        mult = float(pack_match.group(1)) if pack_match and pack_match.group(2) != "PCS" else 1.0
        qty_kg = round(per_unit_kg * mult, 2)
        return qty_kg, "kg", None, f"{int(mult)} kemasan x {per_unit_kg} kg = {qty_kg} kg"

    # Kasus kemasan cair (liter) seperti Minyak Goreng.
    if liter_match:
        per_unit_l = float(liter_match.group(1).replace(",", "."))
        mult = float(pack_match.group(1)) if pack_match and pack_match.group(2) != "PCS" else 1.0
        qty_l = round(per_unit_l * mult, 2)
        return qty_l, "L", None, f"{int(mult)} kemasan x {per_unit_l} L = {qty_l} L"

    # Kasus satuan bungkus/pcs polos (Roti, Tempe, dll).
    if pack_match:
        mult = float(pack_match.group(1))
        pack_type = pack_match.group(2)
        return mult, "pcs", None, f"{int(mult)} {pack_type.lower()} = {int(mult)} pcs"

    return 1.0, "pcs", None, "1 unit standar (fallback)"


GENERIC_MATCH_STOPWORDS = {
    "segar", "putih", "merah", "kuning", "spesial", "medium", "pulen",
    "botol", "kotak", "kaleng", "gelas", "utuh", "bakar", "grosir", "pak", "pcs",
}


def match_catalog_sku(expanded_name: str, catalog_skus: List[Dict[str, Any]]) -> Optional[str]:
    """Cocokkan nama produk hasil normalisasi ke SKU kalender historis berdasarkan kemiripan token inti."""
    # Preserve distinguishing words such as "kuning" in complete menu names.
    words = set(re.findall(r"[a-z]+", expanded_name.lower()))
    for sku in catalog_skus:
        if sku.get("daily_menu") and set(sku["name"].lower().split()) <= words:
            return sku["sku_id"]
    tokens_item = {
        t for t in re.findall(r"[a-z]+", expanded_name.lower())
        if len(t) >= 3 and t not in GENERIC_MATCH_STOPWORDS
    }
    best_id: Optional[str] = None
    best_overlap = 0
    for sku in catalog_skus:
        if sku.get("daily_menu"):
            continue
        tokens_sku = {
            t for t in re.findall(r"[a-z]+", sku["name"].lower())
            if len(t) >= 3 and t not in GENERIC_MATCH_STOPWORDS
        }
        overlap = len(tokens_item & tokens_sku)
        if overlap > best_overlap:
            best_overlap = overlap
            best_id = str(sku["sku_id"])
    # Produk generik butuh minimal 1 kecocokan kata kunci inti (dan minyak wajib kecocokan >1 jika merek beda).
    return best_id if best_overlap >= 1 else None


def normalize_receipt_lines(
    lines: List[Dict[str, Any]],
    catalog_skus: List[Dict[str, Any]],
) -> List[NormalizedItem]:
    """Normalisasi seluruh baris nota dari OCR menjadi item siap klasifikasi & analitik."""
    results: List[NormalizedItem] = []
    for row in lines:
        raw_text = str(row["raw_text"])
        line_total = float(row["line_total"])
        conf = float(row.get("ocr_confidence", 0.92))
        needs_review = bool(row.get("needs_review", conf < 0.85))

        expanded = expand_wholesale_abbreviations(raw_text)
        qty_std, unit_std, net_size, trace = convert_to_standard_unit(raw_text)
        unit_cost = round(line_total / max(qty_std, 1e-6), 2)
        sku_id = match_catalog_sku(expanded, catalog_skus)

        results.append(
            NormalizedItem(
                raw_text=raw_text,
                expanded_name=expanded,
                matched_sku_id=sku_id,
                qty_std=qty_std,
                unit_std=unit_std,
                pack_gram_or_ml=net_size,
                line_total_rp=line_total,
                unit_cost_rp=unit_cost,
                ocr_confidence=conf,
                needs_review=needs_review,
                conversion_trace=trace,
            )
        )
    return results


def detect_price_and_shrinkflation(
    normalized_items: List[NormalizedItem],
    catalog_skus: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Deteksi lonjakan harga (Z-score), potensi hemat supplier alternatif, & shrinkflation."""
    sku_map = {s["sku_id"]: s for s in catalog_skus}
    price_alerts: List[Dict[str, Any]] = []
    vendor_comparisons: List[Dict[str, Any]] = []
    shrinkflation_alerts: List[Dict[str, Any]] = []

    for item in normalized_items:
        # 1. Cek shrinkflation (ukuran gramasi menyusut dibanding ukuran standar pabrik).
        lower_name = item.expanded_name.lower()
        if item.pack_gram_or_ml is not None:
            for brand_kw, std_gram, std_price in KNOWN_NET_GRAMS:
                if brand_kw in lower_name and item.pack_gram_or_ml < std_gram * 0.85:
                    pct_shrink = round((std_gram - item.pack_gram_or_ml) / std_gram * 100.0, 1)
                    effective_price_per_std = round(item.unit_cost_rp * (std_gram / item.pack_gram_or_ml), 0)
                    shrinkflation_alerts.append(
                        {
                            "item_name": item.expanded_name,
                            "expected_gram": std_gram,
                            "observed_gram": item.pack_gram_or_ml,
                            "shrink_pct": pct_shrink,
                            "unit_cost_rp": item.unit_cost_rp,
                            "effective_inflation_rp": effective_price_per_std - std_price,
                            "message": (
                                f"Shrinkflation terdeteksi pada {item.expanded_name}: "
                                f"netto menyusut {std_gram:.0f}g -> {item.pack_gram_or_ml:.0f}g (-{pct_shrink}%) "
                                f"namun harga per bungkus tetap Rp{int(item.unit_cost_rp):,}."
                            ).replace(",", "."),
                        }
                    )

        # 2. Cek Z-score lonjakan harga + perbandingan supplier alternatif.
        sku = sku_map.get(item.matched_sku_id or "")
        if not sku:
            continue

        mean_p = float(sku["historical_price_mean"])
        std_p = max(float(sku["historical_price_std"]), 1.0)
        z_score = round((item.unit_cost_rp - mean_p) / std_p, 2)
        if z_score > 1.8:
            price_alerts.append(
                {
                    "sku_id": sku["sku_id"],
                    "item_name": sku["name"],
                    "observed_unit_cost": item.unit_cost_rp,
                    "historical_mean": mean_p,
                    "unit": item.unit_std,
                    "z_score": z_score,
                    "severity": "Tinggi" if z_score > 2.5 else "Sedang",
                    "message": (
                        f"Lonjakan harga {sku['name']} (Z = {z_score}): "
                        f"Rp{int(item.unit_cost_rp):,}/{item.unit_std} vs rata-rata historis Rp{int(mean_p):,}/{item.unit_std}."
                    ).replace(",", "."),
                }
            )

        alt_price = float(sku["alt_vendor_cost_rp"])
        if item.unit_cost_rp > alt_price * 1.03:
            savings_rp = round((item.unit_cost_rp - alt_price) * item.qty_std, 0)
            vendor_comparisons.append(
                {
                    "sku_id": sku["sku_id"],
                    "item_name": sku["name"],
                    "current_unit_cost": item.unit_cost_rp,
                    "alt_vendor": sku["alt_vendor_name"],
                    "alt_unit_cost": alt_price,
                    "unit": item.unit_std,
                    "potential_savings_rp": savings_rp,
                }
            )

    return {
        "price_alerts": price_alerts,
        "vendor_comparisons": vendor_comparisons,
        "shrinkflation_alerts": shrinkflation_alerts,
        "total_potential_vendor_savings_rp": sum(v["potential_savings_rp"] for v in vendor_comparisons),
    }
