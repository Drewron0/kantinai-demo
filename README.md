# KantinLens AI

Prototipe sistem kecerdasan buatan untuk pengelolaan stok dan pengadaan **kantin sekolah berbasis pemindaian nota kulakan** (*restock-based proxy*), selaras dengan **UN SDGs 12.3** (pengurangan *food waste* & *deadstock*), **8.3** (efisiensi usaha mikro kantin), dan **3** (indeks kantin sehat).

## Belanja adaptif

Katalog belanja berisi sembilan produk. Pilih **Pindai → Contoh → NOTA-05** untuk mencoba nasi ayam, nasi kuning, risol sayur, dan buah potong. Empat menu ini dihitung untuk satu hari, terlepas dari horizon produk lain. Anggaran contoh Rp1.600.000.

Buka **Belanja**, pilih anggaran dan hari buka, lalu tekan panah. Coba *Habis lebih awal* dan *Sisa banyak* lewat **Ubah jawaban**. **Pindai → Contoh → Pindai Nota → Lihat daftar belanja** memperbarui produk yang cocok. Foto di luar contoh membutuhkan Gemini Vision atau transkripsi teks. Sesi nota berada di memori server demo, jawaban di tab browser. Tab Bulanan adalah simulasi terpisah.

[Metode, hasil simulasi, dan batasan](EVALUASI.md) · Jalankan `python -m src.evaluate_adaptive` untuk memperbarui hasil, lalu mulai ulang server.

## Cara Menjalankan (Tanpa Node/NPM, Langsung Jalan)

1. Pastikan Python 3.10+ terpasang (`numpy`, `Pillow`, `requests`, `pytest` di `requirements.txt`).
2. Jalankan unit test & verifikasi metrik AI:
   ```bash
   cd KantinLens_AI
   pytest -v
   ```
3. Jalankan aplikasi web lokal:
   ```bash
   python app.py
   ```
4. Buka browser ke `http://127.0.0.1:8765`.
5. *(Opsional)* Untuk menguji ekstraksi OCR langsung ke Gemini Vision API, set environment variable `GEMINI_API_KEY`. Tanpa API key pun, seluruh pipeline AI (OCR simulator, parser teks nota, pHash guard, NLP, ML, HMM, Bayesian Risk, FOL + Beam Search) berjalan 100% lokal dan deterministik untuk demo.

## Peta Modul Kode (Untuk Presentasi & Pemahaman Baris per Baris)

- `src/ocr_client.py` — Persepsi nota kulakan: pembuat pratinjau struk PNG, integrasi opsional Gemini Vision API, validasi skema JSON, *confidence scoring* token OCR, serta pengaman duplikasi nota (*perceptual difference hash* `dHash` + *metadata checksum*).
- `src/nlp_normalizer.py` — Normalisasi singkatan grosir Indonesia dengan Regex, konversi satuan kemasan (`dus`, `rak`, `box`, `renteng`, `karung`, `jerigen`) ke metrik baku (`kg`, `L`, `pcs`), kalkulasi harga satuan riil, perbandingan antar-supplier, serta deteksi *shrinkflation* dan *price spike Z-score*.
- `src/ml_classifier.py` — Ekstraksi fitur `TF-IDF` (*word* + *character n-grams*) + *Multinomial Naive Bayes* dan *Linear SVM* murni dengan `numpy` (tanpa black-box eksternal) untuk klasifikasi multi-output (`Kategori`, `Masa Simpan`, `Profil Gizi`), evaluasi *5-fold stratified cross-validation*, serta Indeks Kantin Sehat.
- `src/hmm_forecaster.py` — *Hidden Markov Model* 3-state (`Fast-Moving`, `Normal`, `Slow-Moving`) dengan algoritma **Forward & Viterbi** yang dinormalisasi terhadap jumlah hari masuk sekolah, *Bayesian Risk Network* (`P(Stockout)` & `P(FoodWaste)`), peramalan kebutuhan beras/telur/minyak bulanan beserta *95% prediction interval*, dan perbandingan *baseline* (`SQL COUNT/SUM` & `3-Month SMA`).
- `src/kb_planner.py` — *First-Order Logic Knowledge Base* (`TELL`, `ASK`, `REASON`) dengan 6 aturan operasional (batas anggaran, aturan larangan beli grosir pra-libur, batas bawah kantin sehat, pengalihan vendor saat lonjakan Z-score, anomali rasio minyak goreng jelantah, serta *bundling* pra-libur) + *Heuristic Beam Search* (`B = 16`, *Maximum Expected Utility*) untuk menyusun 3 jalur keputusan (*Hemat Modal*, *Anti-Kosong*, *Minim Limbah & Sehat*).
- `src/benchmarks.py` — Skrip evaluasi otomatis membandingkan seluruh model AI terhadap *baseline* konvensional.
- `app.py` & `web/` — Server HTTP Python bawaan (`ThreadingHTTPServer`) + antarmuka HTML/CSS/JS murni.
