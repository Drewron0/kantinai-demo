# KantinLens · Apakah bertanya seperlunya lebih efisien?

**Ya, dibanding pertanyaan bergilir dalam simulasi ini.** Kerugian turun 6,7% dan pertanyaan turun 16,7%. Frekuensi kekurangan stok naik 3,08 poin persentase. Belum ada pengujian lapangan.

| Strategi | Rugi / siklus | Roti sisa / siklus | Produk kekurangan stok | Pertanyaan / 48 sesi |
|---|---:|---:|---:|---:|
| Nota saja | Rp82.564 | 0,60 | 39,02% | 0 |
| Rutin bergiliran | Rp79.553 | 0,56 | 38,99% | 48 |
| Adaptif | Rp74.212 | 0,39 | 42,07% | 40 |

**Pembanding tambahan.** Semua pertanyaan adaptif terpilih untuk roti. Selalu menanyakan roti menghasilkan kerugian Rp73.134 per siklus. Adaptif melewatkan delapan pertanyaan dengan tambahan biaya rata-rata Rp1.078 per siklus. Belum terbukti bahwa pemilihan produk secara dinamis lebih bermanfaat di kantin dengan satu produk mudah rusak.

## Implementasi

- Lima produk dari katalog. Model memakai laju kulakan demo ditambah hingga tiga interval pembelian per produk (Senin–Jumat, jeda maksimal 30 hari), harga dan jumlah terakhir dari nota yang cocok. Barang lain tetap berlabel demo. Ukuran lot pembelian adalah asumsi katalog. Riwayat pembelian hanya proksi permintaan.
- Model menguji 11 tingkat permintaan sebelumnya (50–150% estimasi). Stok layak pakai diperkirakan dari pembelian terakhir dikurangi permintaan sebelumnya, minimal nol. Sisa hingga 25% dianggap sedikit. Permintaan berikutnya berpeluang 50% mengikuti periode sebelumnya, selebihnya memakai tiga skenario. Jawaban berbobot 85% jika cocok, 5% per kategori lain. Posterior Bayesian berlaku untuk keputusan saat ini.
- Pencarian kombinasi pak utuh membuang kombinasi yang lebih mahal tanpa penurunan kerugian. Biaya per unit sisa diasumsikan 100% harga beli untuk roti dan 3–8% untuk produk tahan lama. Kekurangan dikenai margin hilang 30% harga beli. Anggaran adalah batas keras.
- Nilai informasi = kerugian minimum awal dikurangi rata-rata kerugian minimum setelah tiap kemungkinan jawaban, dibobot peluangnya. Ajukan maksimal satu pertanyaan di atas Rp10.000. Lewati mempertahankan rencana awal. Ambang eksploratif dinaikkan setelah Rp2.000 terlalu sering memicu pertanyaan. Parameter belum dikalibrasi pada pengguna.

## Replikasi dan batas bukti

Jalankan `python -m src.evaluate_adaptive` lalu `python -m pytest -q`. Angka lengkap ada di [JSON](data/adaptive_results.json). Simulasi menggunakan 48 konteks tetap (4 per bulan, seed 25122026) dan 100 pengulangan berpasangan (seed 1000–1099) per skenario. Anggaran, harga, stok awal, permintaan tersembunyi, dan kemungkinan jawaban sama untuk semua strategi. Hanya evaluator melihat permintaan aktual. Titik awal rotasi produk berganti tiap pengulangan.

Setiap konteks merupakan keputusan independen. Jumlah pembelian per hari pada kalender sintetis menjadi pusat distribusi permintaan dan estimasi awal bersama. Simulasi menguji kebijakan bertanya dan alokasi belanja. Akurasi OCR, estimasi dari nota riil, perubahan stok lintas siklus dan waktu input belum terukur. Roti sisa diasumsikan terbuang. Kekurangan adalah persentase pasangan produk–siklus dengan permintaan melebihi persediaan.

| Skenario | Nota saja | Rutin | Adaptif |
|---|---:|---:|---:|
| Utama, 15% salah dan 10% lewati | Rp82.564 | Rp79.553 | Rp74.212 |
| Gangguan, 35% salah dan 35% lewati | Rp82.564 | Rp81.564 | Rp80.629 |
| Permintaan independen, tingkat kesalahan utama | Rp71.580 | Rp71.405 | Rp70.182 |

Dua skenario pertama memakai peluang 70% bahwa pola permintaan berlanjut. Pada skenario independen, roti sisa adaptif naik ke 0,36 dibanding 0,25 pada nota saja. Interval 95% penghematan adaptif terhadap rutin dalam skenario utama adalah Rp4.561–6.121 per siklus berdasarkan variasi antarpengulangan dengan konteks tetap. Interval ini tidak mencakup kesalahan asumsi atau variasi antarkantin.

**Uji berikutnya.** Tim mengamati stok, sisa dan waktu interaksi pada hari sampel di kantin dengan beberapa produk cepat rusak. Bandingkan dengan kebiasaan pemilik dan pertanyaan tetap tentang produk paling berisiko. Ukur penggunaan ulang sukarela serta tingkat stok habis sebelum istirahat terakhir.
