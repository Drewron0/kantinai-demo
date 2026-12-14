# KantinLens · Alokasi ulang belanja produk segar

**Ketiga rata-rata turun pada simulasi utama dengan jumlah pertanyaan yang sama.** Bukti terkuat ada pada penghematan biaya. Penurunan sisa makanan belum meyakinkan. Kekurangan produk segar masih sekitar 80% dari pasangan produk segar dan siklus. Model belum siap dijadikan dasar tunggal pengadaan di kantin.

## Hasil utama · 48 konteks × 100 pengulangan berpasangan

| Strategi | Stok kurang segar | Sisa segar / siklus | Kerugian / siklus | Tanya / 48 |
|---|---:|---:|---:|---:|
| Adaptif sebelumnya | 80,58% | 2,79 | Rp167.192 | 27 |
| **Adaptif kini** | **80,46%** | **2,77** | **Rp165.873** | **27** |
| Roti berkala | 80,49% | 2,78 | Rp167.157 | 27 |
| Selalu roti | 80,45% | 2,70 | Rp162.150 | 48 |
| Bergiliran | 80,20% | 2,95 | Rp171.275 | 48 |
| Nota saja | 80,57% | 2,89 | Rp173.846 | 0 |

Semua strategi sederhana memakai perencana baru. Roti berkala membagi 27 interaksi secara merata dengan fase yang bergeser antarulangan. Adaptif menghemat Rp1.284 per siklus terhadap jadwal ini. Selalu menanyakan roti unggul tipis pada ketiga ukuran dengan tambahan 21 pertanyaan. Semua pertanyaan adaptif menyasar roti. Angka ini tidak menunjukkan keunggulan dalam memilih produk lain.

Dibanding versi sebelumnya, interval 95% perubahan stok kurang segar adalah −0,255 sampai +0,005 poin persentase dan perubahan sisa −0,043 sampai +0,003 unit. Keduanya mencakup nol. Interval penghematan Rp1.007–1.630 per siklus. **Dampak pada produk lain** perlu diperhatikan. Kekurangan barang tahan lama naik dari 8,60% ke 10,52%, stok kurang keseluruhan naik dari 48,59% ke 49,38%, dan proporsi permintaan terpenuhi turun dari 84,91% ke 84,67%.

## Validasi terpisah · 48 konteks baru × 1.000 pengulangan

| Ukuran | Sebelumnya | Kini | Interval 95% perubahan |
|---|---:|---:|---:|
| Stok kurang segar | 80,33% | 80,14% | −0,226 hingga −0,151 poin |
| Sisa / siklus | 2,84 | 2,83 | −0,012 hingga +0,002 unit |
| Kerugian / siklus | Rp165.110 | Rp163.858 | turun Rp1.167–1.337 |
| Pertanyaan / 48 | 29 | 29 | tetap |

Dalam validasi ini, roti berkala menghasilkan 80,10% kekurangan segar, 2,90 unit sisa dan kerugian Rp165.341. Penghematan dan pengurangan sisa terhadap jadwal ini dibayar dengan sedikit kenaikan frekuensi kekurangan segar.

## Cara kerja

1. Versi sebelumnya (`cd75e4b`) memberi bobot risiko kekurangan yang sama untuk semua produk. Menambah stok tahan lama dapat menurunkan frekuensi kekurangan keseluruhan sambil mengurangi anggaran menu segar. Pertanyaan, jawaban opsional, dan jadwal bertanya versi tersebut dipertahankan.
2. Setelah rekomendasi awal tersedia, hitung ulang distribusi permintaan dengan 61 tingkat permintaan dan 13 variasi perubahan. Model mengasumsikan peluang pola berlanjut 65%, serta ketepatan jawaban 85%. Jika jawaban tersedia, gunakan pembaruan Bayesian yang sama untuk menilai rencana awal dan alternatif. Tanpa jawaban, gunakan distribusi awal.
3. Coba kombinasi hingga enam unit roti lebih banyak atau sedikit dan satu kemasan lebih banyak atau sedikit untuk produk lain. Tolak kombinasi di atas anggaran, atau yang diperkirakan menaikkan salah satu dari tiga target. Jika tidak ada perbaikan, pertahankan rencana awal. Batas ini berlaku untuk estimasi, sehingga hasil aktual tetap bisa memburuk.
4. Urutkan kandidat yang lolos menurut kerugian ditambah bobot 400.000 per perkiraan kejadian kekurangan segar, 90.000 per unit sisa, dan 20.000 per kejadian kekurangan tahan lama. Bobot eksploratif hanya dipakai untuk mengurutkan pilihan. Evaluasi keuangan tetap memakai biaya sisa segar 100% harga beli, simpan barang tahan lama 3–8%, dan margin hilang 30%.
5. Contoh tanpa nota, tiga hari buka dan Rp1.400.000. Rekomendasi mengubah roti 5 → 6, nasi kuning 20 → 25, risol 30 → 25, dan wafer 80 → 60. Dengan Rp1.600.000, rencana tanpa jawaban tetap sama. Lihat **Belanja → Dasar estimasi**.

## Batasan dan replikasi

Kekurangan berarti permintaan melebihi ketersediaan setidaknya satu unit. Roti, nasi ayam, nasi kuning, risol, dan buah potong dihitung sebagai produk segar. Sisa akhir dianggap terbuang, dihitung per unit tanpa memperhitungkan berat. Empat menu harian dibeli per lima unit tanpa membawa sisa. Produk lainnya mengikuti periode belanja dua atau tiga hari kecuali pada skenario khusus sehari.

Perbaikan tidak seragam. Pada permintaan independen, kekurangan segar naik dari 80,82% ke 80,84%. Pada kalender uji naik dari 79,98% ke 79,99%. Kondisi utama memakai peluang pola permintaan berlanjut 70%, jawaban salah 15% dan dilewati 10%. Dua skenario tanpa ambang memaksa pertanyaan tiap sesi dan hanya untuk diagnosis. Beban pengguna diukur melalui jumlah pertanyaan, bukan durasi interaksi.

Jalankan `python -m src.evaluate_adaptive` untuk [sepuluh skenario](data/adaptive_results.json), `python -m src.validate_fresh` untuk [validasi terpisah](data/fresh_validation.json), dan `python -m pytest -q` untuk tes. Mulai ulang server agar tab Evaluasi memuat hasil baru. Validasi terpisah memakai seed konteks 192837 dan seed pengulangan 10000–10999. Interval memakai selisih berpasangan antarulangan pada konteks tetap. Semua data sintetis. Pengulangan ini tidak menggantikan pengamatan permintaan dan sisa di kantin nyata.
