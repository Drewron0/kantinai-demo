# KantinLens · Mengurangi stok kurang dan makanan terbuang

**Dibanding versi sebelumnya, adaptif baru menurunkan stok kurang dari 50,72% ke 48,59% dan sisa makanan dari 3,96 ke 2,79 unit per siklus.** Pertanyaan turun dari 38 ke 27 per 48 sesi. Jumlah sisa masih lebih tinggi daripada versi awal (2,00). Angka simulasi menganggap seluruh sisa produk segar pada akhir siklus terbuang. Ini belum pengukuran sampah dalam kg di kantin.

**Batas penting** — Pada produk segar, stok kurang naik dari 76,74% ke 80,58%. Perbaikan gabungan berasal dari produk tahan lama (18,20% ke 8,60%). Pemenuhan permintaan turun 0,37 poin persentase, sedangkan kerugian naik Rp9.460 per siklus. Jika kantin memprioritaskan ketersediaan menu segar atau laba, hasil ini belum cukup untuk merekomendasikan penerapan penuh.

## Skenario utama

| Strategi | Sisa segar / siklus | Stok kurang | Terpenuhi | Rugi / siklus | Tanya / 48 |
|---|---:|---:|---:|---:|---:|
| Adaptif awal | 2,00 | 55,64% | 82,72% | Rp159.517 | 41 |
| Adaptif sebelumnya | 3,96 | 50,72% | 85,28% | Rp157.732 | 38 |
| **Adaptif kini** | **2,79** | **48,59%** | **84,91%** | **Rp167.192** | **27** |
| Nota saja | 2,90 | 48,27% | 84,73% | Rp175.436 | 0 |
| Rutin bergiliran | 2,96 | 48,24% | 84,94% | Rp172.712 | 48 |
| Selalu roti | 2,73 | 49,25% | 84,74% | Rp163.286 | 48 |
| Roti berkala | 2,79 | 48,81% | 84,72% | Rp168.458 | 27 |

Semua strategi sederhana memakai perencana terbaru. Roti berkala membagi jumlah pertanyaan adaptif secara merata dengan fase bergeser tiap pengulangan. Pada beban yang sama, adaptif menghemat Rp1.266 per siklus (interval 95% Rp553–1.979) dan mengurangi stok kurang 0,22 poin. Sisa sama setelah pembulatan. Semua 27 pertanyaan adaptif menyasar roti. Keuntungan yang terlihat berasal dari pemilihan waktu. Selalu menanyakan roti masih lebih murah dan menghasilkan sedikit lebih sedikit sisa.

## Apa yang diubah?

1. Versi sebelumnya menilai risiko kekurangan berdasarkan kejadian dan sisa berdasarkan harga. Akibatnya, menambah beberapa makanan murah bisa terlihat menarik walaupun sebagian diperkirakan terbuang. Sekarang setiap unit segar yang berpotensi terbuang mendapat bobot tersendiri.
2. Skor yang diminimalkan adalah perkiraan rugi rupiah + 40.000 × ekspektasi jumlah produk kurang + 5.000 × ekspektasi unit segar terbuang. Dua bobot terakhir adalah preferensi perencanaan. Kerugian yang dilaporkan tetap memakai biaya sisa segar 100%, simpan produk tahan lama 3–8%, dan kehilangan margin 30% harga beli. Anggaran dan kelipatan kemasan tetap sama.
3. Agen menghitung penurunan skor dengan pembaruan Bayesian untuk empat kemungkinan jawaban. Pertanyaan opsional hanya muncul jika nilai tertinggi melebihi 9.000 poin dan versi sebelumnya juga akan bertanya. Saat pengguna melewati, sistem memakai rencana awal. Tidak perlu laporan stok baru.
4. Versi awal dan sebelumnya dihitung ulang pada kondisi yang identik. Versi sebelumnya menggunakan bobot 10.000 per kejadian tanpa penalti tambahan per unit. Tab **Evaluasi** menyediakan perbandingan versi dan strategi sederhana.

## Uji ketahanan

| Kondisi | Sisa sebelumnya → kini | Stok kurang sebelumnya → kini | Tanya sebelumnya → kini |
|---|---:|---:|---:|
| Utama | 3,96 → 2,79 | 50,72% → 48,59% | 38 → 27 |
| Validasi baru | 4,09 → 2,67 | 50,42% → 48,99% | 33 → 28 |
| Kalender uji | 4,03 → 2,91 | 49,70% → 47,96% | 33 → 26 |
| Banyak gangguan | 4,23 → 2,92 | 50,27% → 48,46% | 38 → 27 |
| Permintaan independen | 3,95 → 2,75 | 49,02% → 47,86% | 38 → 27 |
| Anggaran longgar | 5,39 → 4,17 | 42,36% → 41,92% | 44 → 44 |
| Semua satu hari | 3,75 → 2,67 | 46,33% → 44,59% | 0 → 0 |

Pada validasi baru, adaptif juga sedikit mengungguli roti berkala dengan 28 pertanyaan (2,67 vs 2,73 unit, 48,99% vs 49,11%, Rp167.525 vs Rp169.119). Namun, kekurangan produk segar naik dari 76,81% ke 81,20% terhadap versi sebelumnya. Dua skenario tambahan tanpa ambang hanya untuk diagnosis karena memaksa satu pertanyaan setiap sesi.

## Cara membaca dan mereplikasi

- Stok kurang menghitung pasangan produk–siklus yang kekurangan minimal satu unit. Pemenuhan menghitung proporsi unit permintaan yang terlayani. Sisa menghitung jumlah unit lima produk cepat rusak. Nasi ayam, nasi kuning, risol dan buah dipesan per lima unit untuk sehari. Roti dan empat produk tahan lama memakai dua atau tiga hari kecuali pada uji sehari.
- Sembilan skenario masing-masing memakai 48 konteks × 100 pengulangan berpasangan. Benih acak utama 25122026 dan 1000–1099. Kalender uji memakai 81736 dan 3000–3099. Validasi baru memakai 613704 dan 5000–5099 setelah eksplorasi bobot pada konteks utama. Profil bulanan sintetis tetap sama. Peluang pola permintaan berlanjut 70%, salah jawab 15%, lewati 10%. Saat gangguan tinggi, salah jawab dan lewati masing-masing 35%.
- Interval 95% penurunan utama sebesar 1,11–1,24 unit sisa dan 1,89–2,36 poin persentase kekurangan, berdasarkan selisih berpasangan antarulangan dengan konteks tetap. Interval ini tidak mencakup bias asumsi, variasi antarkantin, atau efek pemilihan bobot. Waktu interaksi belum diukur.
- Jalankan `python -m src.evaluate_adaptive` lalu `python -m pytest -q`. Mulai ulang server setelah memperbarui [hasil lengkap](data/adaptive_results.json).
