# KantinLens · Ketersediaan stok dan biaya bertanya

**Pada jumlah pertanyaan yang sama, adaptif menghemat Rp708 per siklus dibanding menanyakan roti secara berkala.** Selalu menanyakan roti tetap paling murah pada skenario utama. Adaptif menghindari 10 pertanyaan per 48 sesi dengan biaya tambahan Rp1.617 per siklus dibanding selalu bertanya. Semua pertanyaan adaptif pada skenario utama menyasar roti. Manfaat yang terukur berasal dari waktu bertanya dan perencanaan.

## Hasil simulasi utama

| Strategi | Rugi / siklus | Stok kurang | Permintaan terpenuhi | Sisa segar / siklus | Tanya / 48 |
|---|---:|---:|---:|---:|---:|
| Adaptif lama | Rp159.517 | 55,64% | 82,72% | 2,00 | 41 |
| Selalu roti lama | Rp158.704 | 55,79% | 82,70% | 1,98 | 48 |
| Nota saja | Rp169.304 | 49,66% | 85,34% | 4,33 | 0 |
| Bergiliran | Rp166.214 | 49,73% | 85,50% | 4,29 | 48 |
| Roti berkala | Rp158.440 | 50,87% | 85,10% | 3,99 | 38 |
| **Adaptif baru** | **Rp157.732** | **50,72%** | **85,28%** | **3,96** | **38** |
| Selalu roti | Rp156.115 | 51,13% | 85,01% | 3,94 | 48 |

Semua baris kecuali dua pertama memakai perencana baru. Roti berkala membagi kuota pertanyaan adaptif secara merata dan menggeser jadwal tiap pengulangan. Interval 95% penghematan adaptif terhadap roti berkala adalah Rp107–1.309. Dibanding selalu roti, adaptif lebih mahal Rp1.301–1.933. Manfaat finansial menghindari satu pertanyaan perlu bernilai sekitar Rp7.762 untuk menutup selisih rata-rata. Waktu pengguna belum diukur.

## Mengapa stok sering kurang?

- **Metrik.** Satu produk kekurangan satu unit dihitung sama dengan kekurangan 20 unit. Stok kurang mengukur proporsi pasangan produk–siklus yang kekurangan. Tingkat pemenuhan menghitung unit yang terlayani dibagi seluruh unit yang diminta. Waktu persis kehabisan tidak disimulasikan.
- **Biaya.** Satu unit makanan segar tersisa dibebani 100% harga beli, sedangkan kehilangan penjualan hanya 30%. Tanpa batas lain, titik pemesanan ekonomis untuk barang segar berada di sekitar persentil ke-23 (0,30 / 1,30). Pada adaptif lama, kekurangan terjadi pada 83,60% produk segar dan 20,70% produk tahan lama. Versi baru menurunkannya menjadi 76,74% dan 18,20%. Sisa makanan naik hampir dua kali lipat. Belum ada dasar untuk mengklaim pengurangan limbah dari revisi ini.
- **Modal dan kemasan.** Pada 32 dari 48 konteks, anggaran di bawah biaya membeli seluruh permintaan rata-rata sebelum memperhitungkan sisa awal. Dengan anggaran dua kali kebutuhan rata-rata, kekurangan adaptif baru masih 42,36%. Kemasan utuh dan ketidakpastian permintaan tetap membatasi pilihan.

## Apa yang berubah?

1. Perkiraan Bayesian memakai 19 tingkat permintaan sebelumnya. Sebanyak 60% bobot mengikuti pola terakhir dengan variasi hingga 12%, sisanya mewakili perubahan pola. Jawaban diasumsikan benar 85%.
2. Pencarian kombinasi pak utuh dalam anggaran meminimalkan perkiraan kerugian ditambah 10.000 poin per kejadian kekurangan dalam ekspektasi. Bobot ini adalah preferensi simulasi. Evaluator keuangan tetap hanya menghitung sisa segar, biaya simpan 3–8% dan margin hilang 30%. Perhitungan ulang memakai kembali kombinasi efisien produk lain.
3. AI memilih penurunan skor terbesar setelah kemungkinan jawaban. Ambang 9.000 poin diuji secara eksploratif. Sistem juga wajib diam jika kebijakan lama tidak akan bertanya. Maksimal satu ketukan opsional. Jawaban atau keputusan melewati dipakai kembali saat anggaran berubah pada hari dan kumpulan nota yang sama.

## Ketahanan hasil

| Kondisi | Adaptif | Roti berkala | Selalu roti | Tanya adaptif / 48 |
|---|---:|---:|---:|---:|
| Kalender uji | Rp158.276 | Rp159.415 | Rp155.628 | 33 |
| Banyak gangguan | Rp165.244 | Rp165.658 | Rp164.673 | 38 |
| Permintaan independen | Rp156.601 | Rp156.304 | Rp156.142 | 38 |
| Anggaran longgar | Rp149.868 | Rp150.682 | Rp149.271 | 44 |
| Semua satu hari | Rp119.579 | Rp119.579 | Rp114.684 | 0 |

Pola permintaan yang tidak berlanjut menghilangkan keunggulan biaya terhadap jadwal berkala. Tanpa ambang, adaptif sama dengan selalu roti pada skenario utama maupun satu hari. Skenario tanpa ambang hanya untuk diagnosis.

## Replikasi dan batasan

Jalankan `python -m src.evaluate_adaptive` lalu `python -m pytest -q`. [JSON lengkap](data/adaptive_results.json) mencakup sembilan pembanding produk tetap, strategi lama, dan interval selisih berpasangan. Aplikasi membaca hasil saat server dimulai.

Setiap skenario memakai 48 konteks (empat per bulan) × 100 pengulangan berpasangan. Seed konteks 25122026 dan pengulangan 1000–1099. Kalender uji mengacak anggaran, pasokan dan permintaan dengan seed 81736 dan 3000–3099 pada profil bulanan sama. Peluang pola bertahan 70%, salah jawab 15%, lewati 10%. Gangguan tinggi memakai 35% untuk masing-masing kesalahan dan lewati. Skenario independen tidak mempertahankan pola sebelumnya.

Nasi ayam, nasi kuning, risol dan buah dipesan per lima unit untuk satu hari tanpa membawa sisa. Roti, wafer, susu, air dan teh memakai dua atau tiga hari. Sisa akhir roti dan empat menu harian dianggap terbuang. Simulasi memakai laju kulakan sintetis sebagai pusat permintaan dan estimasi awal bersama. Siklus independen. Interval mencerminkan variasi antarulangan dengan konteks tetap. Parameter dipilih selama eksplorasi simulasi. Validasi lapangan perlu mengukur margin, permintaan yang gagal dilayani dan sisa nyata sebelum menaikkan bobot ketersediaan lagi.
