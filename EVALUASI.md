# KantinLens · Evaluasi sembilan produk

**Strategi adaptif mengurangi interaksi, tetapi belum mengalahkan biaya strategi selalu tanya roti.** Pada kondisi utama, adaptif menghindari 7 dari 48 pertanyaan dengan tambahan kerugian rata-rata Rp813 per siklus. Jika satu interaksi dianggap membebani pemilik lebih dari sekitar Rp5.600, pengurangan interaksi ini sepadan secara ekonomi. Nilai waktu pengguna belum diukur.

| Strategi | Rugi / siklus | Sisa cepat rusak (unit) | Stok kurang | Tanya / 48 sesi |
|---|---:|---:|---:|---:|
| Nota saja | Rp171.042 | 2,30 | 54,60% | 0 |
| Rutin bergiliran | Rp167.997 | 2,37 | 54,57% | 48 |
| Adaptif | Rp159.517 | 2,00 | 55,64% | 41 |
| Selalu roti | Rp158.704 | 1,98 | 55,79% | 48 |

Adaptif menghemat 6,7% dibanding nota saja dan 5,0% dibanding rutin. Dibanding rutin, frekuensi stok kurang naik 1,07 poin persentase. Angka kekurangan yang tinggi perlu diperbaiki sebelum uji operasional. Model memberi bobot kerugian sisa segar 100% harga beli dan kehilangan margin hanya 30%, sehingga cenderung membeli sedikit.

## Apakah pemilihan produk adaptif berguna?

Semua 41 pertanyaan utama menyasar roti. Dari sembilan strategi yang selalu menanyakan satu produk tertentu, roti termurah, disusul nasi ayam (Rp166.808). Selisih biaya adaptif terhadap selalu roti sekitar Rp539–1.086 per siklus pada interval 95% bersyarat atas kalender simulasi.

| Uji tambahan | Nota saja | Rutin | Adaptif | Selalu roti |
|---|---:|---:|---:|---:|
| Banyak gangguan | Rp171.042 | Rp170.249 | Rp167.252 | Rp167.015 |
| Permintaan independen | Rp159.211 | Rp160.577 | Rp159.928 | Rp160.158 |
| Utama tanpa ambang | Rp171.042 | Rp167.997 | Rp158.704 | Rp158.704 |
| Semua produk satu hari | Rp121.729 | Rp119.565 | Rp121.729 | Rp116.729 |
| Satu hari tanpa ambang | Rp121.729 | Rp119.565 | Rp116.278 | Rp116.729 |

Pada horizon satu hari, ambang Rp10.000 membuat AI melewatkan semua sesi. Tanpa ambang, AI memilih roti 40 kali, nasi ayam 7 kali dan nasi kuning sekali. Penghematan terhadap selalu roti hanya Rp451 (0,39%, interval 95% Rp130–771) dengan jumlah pertanyaan sama. Sisa rata-rata sedikit lebih tinggi (1,82 vs 1,77). Ini uji eksploratif. Aplikasi tetap memakai ambang Rp10.000.

**Rekomendasi** — Pertahankan strategi tetap sebagai pembanding. Ukur waktu menjawab, margin sesungguhnya, stok habis sebelum jam istirahat terakhir dan sisa per produk. Uji ambang berdasarkan biaya interaksi pada kantin dan periode terpisah, dengan batas minimum ketersediaan barang.

## Metode dan asumsi

- Katalog awal mencakup roti, wafer, susu UHT, air mineral dan teh gelas. Nasi ayam, nasi kuning, risol sayur dan buah potong memakai harga dan volume harian sintetis di `src/adaptive.py`. Keempat menu dipesan per lima unit untuk satu hari. Sisa sebelumnya memberi sinyal permintaan dan tidak bisa dijual kembali. Produk lama memakai dua atau tiga hari sesuai kalender. Roti bisa membawa sisa awal layak jual. Semua sisa roti dan empat menu segar pada akhir siklus dianggap terbuang. Produk lain dikenai biaya simpan 3–8%.
- Model menguji 11 tingkat permintaan sebelumnya dan memperkirakan permintaan berikutnya dengan campuran 50% pola sebelumnya dan 50% tiga skenario. Pembaruan Bayesian mengasumsikan peluang jawaban tepat 85%. Pencarian kombinasi pak utuh meminimalkan kerugian dengan batas anggaran. Pertanyaan dipilih berdasarkan penurunan ekspektasi kerugian setelah jawaban, maksimal satu tiap sesi.
- Setiap skenario memakai 48 konteks tetap (empat per bulan, seed 25122026) × 100 pengulangan berpasangan (seed 1000–1099). Semua strategi menerima kondisi dan kemungkinan jawaban yang sama. Rutin berganti produk setiap sesi. Salah jawab 15% dan lewati 10%, masing-masing 35% saat banyak gangguan. Peluang pola permintaan berlanjut 70%, atau nol pada uji independen. Stok kurang adalah persentase pasangan produk–siklus dengan permintaan melebihi persediaan.
- Siklus independen memakai laju kulakan sintetis sebagai pusat permintaan sekaligus estimasi awal. Interval memakai selisih rata-rata berpasangan antarulangan. Hasil belum mengukur akurasi OCR, perilaku pengguna, atau dampak nyata. Bandingkan strategi dalam skenario yang sama karena volume dan periode berbeda.

Jalankan `python -m src.evaluate_adaptive` dan `python -m pytest -q`. [Hasil lengkap](data/adaptive_results.json) memuat semua pembanding tetap, interval penghematan dan frekuensi pertanyaan.
