"""Persepsi nota kulakan (OCR client) dan pengaman duplikasi nota (dHash + checksum).

Modul ini mendukung 3 jalur input tanpa mengunci pengguna pada satu penyedia:
1. Contoh nota terstruktur (`sample_receipts.json`) + generator struk PNG realistis.
2. Teks nota mentah yang ditempel/edit langsung oleh pengguna.
3. Unggahan foto nota (PNG/JPG base64): dihitung perceptual dHash 64-bit-nya untuk
   mencegah pemindaian nota ganda, lalu diekstrak via Gemini Vision API (jika
   GEMINI_API_KEY tersedia) atau fallback simulasi/ekstraksi lokal deterministik.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from PIL import Image, ImageDraw, ImageFont


LOW_CONFIDENCE_THRESHOLD = 0.85
DHASH_MAX_HAMMING_DISTANCE = 5


@dataclass
class OcrLineItem:
    raw_text: str
    line_total: float
    ocr_confidence: float
    needs_review: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ReceiptPayload:
    receipt_id: str
    merchant: str
    date: str
    total_rp: float
    source_mode: str
    dhash_hex: str
    metadata_checksum: str
    lines: List[OcrLineItem]
    api_used: str = "Local Simulator"

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["lines"] = [line.to_dict() for line in self.lines]
        return payload


def compute_metadata_checksum(merchant: str, date: str, total_rp: float) -> str:
    """Bangun checksum SHA-256 kanonis dari identitas toko, tanggal, dan total nota."""
    canonical_merchant = re.sub(r"\s+", " ", merchant.strip().upper())
    canonical = f"{canonical_merchant}|{date.strip()}|{round(float(total_rp))}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def compute_image_dhash(image_bytes: bytes, hash_size: int = 8) -> str:
    """Hitung 64-bit Difference Hash (dHash) agar foto nota identik/terkompresi terdeteksi.

    Cara kerja: ubah citra ke grayscale, perkecil ke (hash_size + 1) x hash_size (9x8),
    lalu bandingkan intensitas piksel kiri terhadap piksel kanannya.
    """
    with Image.open(io.BytesIO(image_bytes)) as img:
        gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
        pixels = list(gray.getdata())

    bits = 0
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            left = pixels[row_start + col]
            right = pixels[row_start + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming_distance_hex(hex_a: str, hex_b: str) -> int:
    """Hitung jarak Hamming antara dua hash heksadesimal 64-bit."""
    if not hex_a or not hex_b:
        return 64
    xor_val = int(hex_a, 16) ^ int(hex_b, 16)
    return xor_val.bit_count()


def render_receipt_png(receipt_dict: Dict[str, Any], out_path: Optional[Path] = None) -> bytes:
    """Gambar struk belanja termal sintetis ke PNG untuk demo visual & uji dHash."""
    lines_text: List[str] = [
        receipt_dict.get("merchant", "GROSIR KANTIN").upper(),
        "NOTA KULAKAN GROSIR SEKOLAH",
        f"TGL : {receipt_dict.get('date', '2026-10-12')}   ID: {receipt_dict.get('id', 'NOTA')}",
        "-" * 42,
    ]
    total = 0.0
    for item in receipt_dict.get("lines", []):
        raw = str(item.get("raw_text", ""))[:30]
        amt = float(item.get("line_total", 0))
        total += amt
        lines_text.append(f"{raw:<30} Rp{int(amt):>8,}".replace(",", "."))
    lines_text.extend([
        "-" * 42,
        f"{'TOTAL BAYAR':<30} Rp{int(total):>8,}".replace(",", "."),
        "TERIMA KASIH - SIMPAN STRUK INI",
    ])

    font = ImageFont.load_default()
    line_height = 20
    width = 430
    height = max(240, 48 + len(lines_text) * line_height)
    img = Image.new("RGB", (width, height), color=(252, 252, 249))
    draw = ImageDraw.Draw(img)

    # Pola gerigi halus di bagian atas dan bawah agar menyerupai kertas struk termal.
    for x in range(0, width, 12):
        draw.polygon([(x, 0), (x + 6, 8), (x + 12, 0)], fill=(230, 234, 231))
        draw.polygon([(x, height), (x + 6, height - 8), (x + 12, height)], fill=(230, 234, 231))

    y = 22
    for idx, line in enumerate(lines_text):
        color = (20, 34, 28) if idx != 1 else (78, 93, 85)
        draw.text((20, y), line, fill=color, font=font)
        y += line_height

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(png_bytes)
    return png_bytes


def parse_raw_receipt_text(
    raw_text: str,
    merchant: str = "TOKO GROSIR MANUAL",
    date: str = "2026-11-20",
    receipt_id: str = "MANUAL",
) -> ReceiptPayload:
    """Ubah teks nota ketikan/tempelan menjadi skema tervalidasi beserta confidence token."""
    parsed_lines: List[OcrLineItem] = []
    for raw_line in raw_text.splitlines():
        clean = raw_line.strip()
        if not clean or clean.startswith("-") or clean.upper().startswith("TOTAL"):
            continue

        # Tangkap format: "<DESKRIPSI> @<HARGA_SATUAN>" atau "= <TOTAL>"
        eq_match = re.search(r"=\s*(?:RP\s*)?([0-9][0-9.,]*)", clean, flags=re.IGNORECASE)
        at_match = re.search(r"@\s*(?:RP\s*)?([0-9][0-9.,]*)", clean, flags=re.IGNORECASE)
        # Prioritaskan satuan kemasan pembelian (KRNG, DUS, BOX, RAK) sebelum ukuran isi (5KG, 20PCS)
        # agar "BRS 5KG 2 KRNG @72500" dikalikan 2 karung, bukan 5 kg.
        container_match = re.search(
            r"\b(\d+)\s*(?:KRNG|KRG|SAK|RAK|DUS|BOX|PCH|JRG|PK|BKS|SET|KARTON|RENTENG|TOPLES)\b",
            clean,
            flags=re.IGNORECASE,
        )
        bulk_unit_match = re.search(r"\b(\d+)\s*(?:KG|L|PCS)\b", clean, flags=re.IGNORECASE)
        qty_match = container_match or bulk_unit_match

        def _to_number(num_str: str) -> float:
            digits = re.sub(r"[^\d]", "", num_str)
            return float(digits) if digits else 0.0

        if eq_match:
            line_total = _to_number(eq_match.group(1))
        elif at_match:
            unit_price = _to_number(at_match.group(1))
            # Jika tertulis seperti "4 KRNG" sebelum "@72500", kalikan jumlah kemasan.
            # Pengecualian: "1 RAK 30PCS @54000" biasanya harga per 1 rak.
            qty_val = int(qty_match.group(1)) if qty_match else 1
            line_total = unit_price * max(qty_val, 1)
        else:
            tail_num = re.search(r"([0-9]{4,})\s*$", clean.replace(".", "").replace(",", ""))
            line_total = float(tail_num.group(1)) if tail_num else 25000.0

        # Simulasikan OCR confidence berdasarkan kejelasan format angka & karakter non-standar.
        noise_chars = len(re.findall(r"[?*~#]", clean))
        has_price_marker = bool(eq_match or at_match)
        confidence = 0.94 if has_price_marker else 0.80
        confidence = max(0.55, round(confidence - 0.12 * noise_chars, 2))
        cleaned_text = re.sub(r"\s*=\s*(?:RP\s*)?[0-9][0-9.,]*$", "", clean, flags=re.IGNORECASE).strip()

        parsed_lines.append(
            OcrLineItem(
                raw_text=cleaned_text,
                line_total=line_total,
                ocr_confidence=confidence,
                needs_review=confidence < LOW_CONFIDENCE_THRESHOLD,
            )
        )

    total_rp = sum(item.line_total for item in parsed_lines)
    synthetic_img = render_receipt_png(
        {
            "id": receipt_id,
            "merchant": merchant,
            "date": date,
            "lines": [line.to_dict() for line in parsed_lines],
        }
    )
    return ReceiptPayload(
        receipt_id=receipt_id,
        merchant=merchant.strip().upper() or "TOKO GROSIR MANUAL",
        date=date,
        total_rp=total_rp,
        source_mode="manual_text",
        dhash_hex=compute_image_dhash(synthetic_img),
        metadata_checksum=compute_metadata_checksum(merchant, date, total_rp),
        lines=parsed_lines,
        api_used="Local OCR Text Parser",
    )


def extract_receipt_with_gemini(image_bytes: bytes, api_key: str) -> ReceiptPayload:
    """Integrasi opsional Gemini Vision API untuk mengekstrak foto nota menjadi JSON baku."""
    b64_img = base64.b64encode(image_bytes).decode("ascii")
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={api_key}"
    )
    prompt = (
        "Ekstrak struk belanja grosir kantin sekolah ini menjadi JSON valid SAJA tanpa markdown: "
        '{"merchant": "...", "date": "YYYY-MM-DD", "lines": '
        '[{"raw_text": "...", "line_total": 0, "ocr_confidence": 0.95}]}.'
    )
    body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/png", "data": b64_img}},
                ]
            }
        ],
        "generationConfig": {"response_mime_type": "application/json"},
    }
    resp = requests.post(endpoint, json=body, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    text_out = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text_out)
    lines: List[OcrLineItem] = []
    for row in parsed.get("lines", []):
        conf = float(row.get("ocr_confidence", 0.9))
        lines.append(
            OcrLineItem(
                raw_text=str(row["raw_text"]),
                line_total=float(row["line_total"]),
                ocr_confidence=round(conf, 2),
                needs_review=conf < LOW_CONFIDENCE_THRESHOLD,
            )
        )
    if not lines:
        raise ValueError("Respons Vision API tidak berisi daftar barang yang valid.")
    merchant = str(parsed.get("merchant", "TOKO VISION API")).upper()
    date = str(parsed.get("date", "2026-11-20"))
    total_rp = sum(item.line_total for item in lines)
    return ReceiptPayload(
        receipt_id=f"VIS-{compute_metadata_checksum(merchant, date, total_rp)[:6].upper()}",
        merchant=merchant,
        date=date,
        total_rp=total_rp,
        source_mode="vision_api",
        dhash_hex=compute_image_dhash(image_bytes),
        metadata_checksum=compute_metadata_checksum(merchant, date, total_rp),
        lines=lines,
        api_used="Gemini Vision 2.5 Flash API",
    )


class ReceiptDeduplicator:
    """Penjaga integritas nota agar struk yang sama tidak terhitung dua kali."""

    def __init__(self) -> None:
        self.records: List[Dict[str, str]] = []

    def reset(self) -> None:
        self.records.clear()

    def check_and_register(self, payload: ReceiptPayload) -> Tuple[bool, Optional[Dict[str, Any]]]:
        """Kembalikan (is_duplicate, detail_alasan). Daftarkan jika lolos validasi."""
        for existing in self.records:
            if existing["metadata_checksum"] == payload.metadata_checksum:
                return True, {
                    "reason": "CHECKSUM_DUPLICATE",
                    "message": (
                        f"Nota ditolak: metadata identik dengan nota tersimpan "
                        f"({existing['receipt_id']} - {existing['merchant']} tanggal {existing['date']})."
                    ),
                    "matched_receipt_id": existing["receipt_id"],
                }
            dist = hamming_distance_hex(existing["dhash_hex"], payload.dhash_hex)
            if dist <= DHASH_MAX_HAMMING_DISTANCE:
                return True, {
                    "reason": "DHASH_DUPLICATE",
                    "message": (
                        f"Nota ditolak: sidik visual foto nota (dHash Hamming distance = {dist} <= {DHASH_MAX_HAMMING_DISTANCE}) "
                        f"terdeteksi sama dengan {existing['receipt_id']}."
                    ),
                    "matched_receipt_id": existing["receipt_id"],
                    "hamming_distance": dist,
                }

        self.records.append(
            {
                "receipt_id": payload.receipt_id,
                "merchant": payload.merchant,
                "date": payload.date,
                "dhash_hex": payload.dhash_hex,
                "metadata_checksum": payload.metadata_checksum,
            }
        )
        return False, None


def build_payload_from_sample(sample_dict: Dict[str, Any]) -> ReceiptPayload:
    """Bangun ReceiptPayload tervalidasi beserta PNG dHash dari preset JSON."""
    png_bytes = render_receipt_png(sample_dict)
    lines: List[OcrLineItem] = []
    for row in sample_dict["lines"]:
        conf = float(row.get("ocr_confidence", 0.92))
        lines.append(
            OcrLineItem(
                raw_text=str(row["raw_text"]),
                line_total=float(row["line_total"]),
                ocr_confidence=round(conf, 2),
                needs_review=conf < LOW_CONFIDENCE_THRESHOLD,
            )
        )
    total_rp = sum(item.line_total for item in lines)
    return ReceiptPayload(
        receipt_id=str(sample_dict["id"]),
        merchant=str(sample_dict["merchant"]).upper(),
        date=str(sample_dict["date"]),
        total_rp=total_rp,
        source_mode="sample_preset",
        dhash_hex=compute_image_dhash(png_bytes),
        metadata_checksum=compute_metadata_checksum(sample_dict["merchant"], sample_dict["date"], total_rp),
        lines=lines,
        api_used="Local Structured OCR Simulator",
    )
