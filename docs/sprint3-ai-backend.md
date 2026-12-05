# Sprint 3 — AI, NLP & Backend: catatan teknis

## 1. Alur pipeline dan status tiap tahap
scrape → **filter** (aturan; alasan dibuang disimpan di `Ulasan.alasan_filter`) → **ekstraksi** (LLM; galat di `GalatEkstraksi`)
→ **clustering** (embedding WHAT) → **validasi analis** (`HasilEkstraksi.status_validasi`, `Cluster.status_cluster`, jejak di `LogValidasi`)
→ susun user story → persetujuan PO.
`GET /api/v1/ulasan/` mengembalikan status keempat tahap itu per ulasan (dihitung dari data tersimpan, selalu konsisten).

## 2. Penyedia LLM
| Penyedia | Ekstraktor | Env | Catatan |
|---|---|---|---|
| Gemini (utama) | `--extractor gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite`, `GEMINI_RPM=12` | batch 50 ulasan/permintaan |
| LLM kampus (opsional) | `--extractor kampus` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL=gemma4:12b`, `LLM_TIMEOUT=180`, `LLM_BATCH=15` | hanya terjangkau dari aplikasi yang di-deploy di server kampus |
Embedding: `EMBED_PROVIDER=gemini` (default, `gemini-embedding-001`, 768 dim). Server kampus belum punya model embedding.

## 3. Kalibrasi ambang clustering (gemini-embedding-001, 101 hasil ekstraksi)
| ambang | cluster | singleton | terbesar | silhouette |
|---|---|---|---|---|
| 0.05 | 81 | 67 | 6 | 0.155 |
| 0.08 | 54 | 34 | 15 | 0.180 |
| **0.10** | 35 | 16 | 19 | **0.201** |
| 0.12 | 23 | 10 | 21 | 0.164 |
| 0.14 | 12 | 6 | 32 | 0.169 |
| 0.16 | 5 | 2 | 86 | 0.109 |
| 0.18 | 2 | 1 | 100 | 0.230 (degenerasi) |
| 0.20 | 1 | 0 | 101 | – |

Dipilih **0.10**. Pada 0.12 cluster terbesar menjadi kumpulan umum (pendaftaran akun, melihat identitas, tanpa bukti fisik) dan
"verifikasi data" bercampur dengan "unduh data". Kelemahan 0.10: 16 singleton yang seharusnya bergabung dan wakil cluster
kecil yang terlalu spesifik; analis dapat menggabung/menolak. Ambang pada artikel acuan (0.5) tidak dapat dipakai karena
bergantung pada model embedding. Opsi `--pusatkan` (kurangi vektor rata-rata) tersedia; kalibrasi ulang bila dipakai.

## 4. API JSON (`/api/v1/`)
Semua respons: `{"status": "success"|"error", "data": ..., "error": null|{"code","message"}, "meta": {...}}`.
Autentikasi sesi Django; POST wajib `X-CSRFToken` dan body JSON. Peran: RE dan Analyst membaca, hanya Analyst memvalidasi.

| Metode | Path | Fungsi |
|---|---|---|
| GET | `/ringkasan/` | hitungan per tahap |
| GET | `/ulasan/?aplikasi=&filter=` | ulasan + status 4 tahap |
| GET | `/ekstraksi/?status=&aplikasi=&cluster=` | daftar user story (WHO/WHAT/WHY) |
| GET | `/ekstraksi/<id>/` | detail + evidence + ulasan asli |
| GET | `/ekstraksi/<id>/riwayat/` | jejak validasi (siapa, kapan, lama → baru) |
| POST | `/ekstraksi/<id>/setujui/` | `{"catatan"?}` |
| POST | `/ekstraksi/<id>/tolak/` | `{"alasan"?}` |
| POST | `/ekstraksi/<id>/perbaiki/` | `{"who"?, "what"?, "why"?, "catatan"?}` |
| GET | `/cluster/?status=` , `/cluster/<id>/` | daftar / detail + anggota |
| POST | `/cluster/<id>/setujui/` , `/tolak/` | validasi cluster |

Paginasi: `?halaman=&ukuran=` (maks. 100); metadata di `meta`. Kode galat: `tidak_login` 401, `akses_ditolak` 403,
`tidak_ditemukan` 404, `metode_tidak_diizinkan` 405, `permintaan_tidak_valid` 400, `status_tidak_valid` 409.

## 5. Evaluasi AI (bagian F)
Tidak ada penulisan ke basis data; semua hasil di `data/evaluasi/`.

**Alur**
1. `python manage.py catat_devset` — catat ulasan yang dipakai menyetel prompt (dikecualikan dari evaluasi).
2. `python manage.py siapkan_anotasi --per-aplikasi 50 --seed 42` — sampel 50 ulasan LOLOS per aplikasi di luar dev set
   → `data/anotasi/sampel_anotasi.csv` (opsi `--strata-bintang seimbang`). Dua anotator menyalin file ini dan mengisi
   `ada_kebutuhan` (ya/tidak), `who`, `what`, `why`; ulasan dengan beberapa kebutuhan memakai baris tambahan dengan
   `review_id` sama. WHY dikosongkan bila tidak tersurat di ulasan.
3. `python manage.py bandingkan_anotasi --a anotator_a.csv --b anotator_b.csv` — kappa Cohen (ada/tidak ada kebutuhan),
   kesepakatan WHAT, dan `data/anotasi/selisih_adjudikasi.csv` untuk adjudikator (isi kolom `putusan_*`).
4. Gabungkan keputusan menjadi satu CSV gold (kolom `review_id, aplikasi, isi_ulasan, ada_kebutuhan, who, what, why`).
5. `python manage.py evaluasi_ekstraksi --anotasi gold.csv --ekstraktor gemini --ekstraktor kampus --ekstraktor aturan`
   — menjalankan tiap ekstraktor pada ulasan gold, menyimpan prediksi (`data/evaluasi/prediksi/`), menulis
   `ringkasan.json` dan `ringkasan.md` (P/R/F1 WHO/WHAT/WHY, deteksi kebutuhan, tingkat WHY dikarang, per aplikasi).
   Nilai ulang tanpa LLM: tambahkan `--pakai-prediksi`. Kecocokan semantik: `--semantik gemini|kampus` (memakai kuota
   embedding, hanya teks unik).

**Aturan penilaian** (`extraction/services/evaluasi.py`): objek prediksi dan gold dipasangkan satu-satu per ulasan menurut
kemiripan WHAT; cocok bila F1 token >= 0,5 atau (dengan embedding) cosine >= 0,7 seperti artikel acuan. Presisi =
TP / nilai prediksi tak kosong, recall = TP / nilai gold tak kosong (micro). Pasangan tanpa kecocokan = FP dan FN.
Karena F1 token 0,5 lebih longgar daripada kecocokan token artikel, laporkan hasil dengan dan tanpa `--semantik`.
Evaluasi kualitas clustering memakai silhouette dan ukuran cluster dari `cluster_reviews --sweep`.

### 5.x Mengimpor file anotasi anotator (`impor_anotasi`)

File anotasi yang berformat bebas (kolom `Relevance;WHO;WHAT;WHY;EVIDENCE;User Story;isi_ulasan`, atau versi
koma dengan `review_id`) diubah ke format baku sebelum dibandingkan/dievaluasi. File tanpa `review_id` dicocokkan
lewat `isi_ulasan` ke file acuan **dari aplikasi yang sama** (satu `--acuan` per aplikasi; ulasan kembar dicocokkan
berurutan). Baris `Relevance` kosong dianggap belum dianotasi. WHO "User"/"user"/"pengguna X" dianggap sama.

    python manage.py impor_anotasi --file mentah/m-pajak_baari.csv --acuan mentah/id_go_pajak_djp_Sakha.csv --keluar data/anotasi/baari_1.csv

## 6. Jenis kebutuhan: bug atau fitur

Setiap hasil ekstraksi diberi `jenis_kebutuhan`: `BUG` (pelaporan bug) atau `FITUR` (request fitur). Penentuannya
oleh LLM pada langkah terpisah, sehingga prompt ekstraksi v5 tidak berubah (versi prompt klasifikasi: `j1`).

- Batasan: BUG = fungsi yang seharusnya ada gagal/error/macet/lambat/hasil salah. FITUR = sesuatu yang belum
  ada atau perubahan alur/aturan/desain yang diminta. Keluhan "susah/ribet" tanpa kegagalan teknis dihitung FITUR.
- Perintah: `python manage.py klasifikasi_jenis [--limit N] [--batch 30] [--provider kampus] [--ulangi] [--dry-run]`.
  Idempoten (hanya yang berlabel kosong), tahan gagal per kelompok, berhenti rapi saat kuota habis.
  Tombol "Jalankan Pipeline" di UI memanggilnya otomatis setelah ekstraksi dan sebelum clustering.
- Cluster: `ringkasan_jenis()` = jumlah bug/fitur/belum + `dominan` (BUG/FITUR bila >= 70% dari yang berlabel,
  selain itu CAMPURAN). Clustering sendiri tidak berubah (tetap berdasarkan kemiripan WHAT).
- UI: badge jenis pada tiap ekstraksi (pipeline, detail cluster, validasi), komposisi pada tiap cluster, dan filter
  "Jenis kebutuhan" (Bug & Fitur / Pelaporan Bug / Request Fitur) di halaman pipeline dan clustering.
  Filter cluster memakai aturan "mengandung": cluster campuran muncul di kedua filter.
- API: `jenis` pada ekstraksi (BUG/FITUR/null) dan cluster ({bug, fitur, belum, dominan, persen_bug});
  `?jenis=BUG|FITUR` pada `/api/v1/ekstraksi/` dan `/api/v1/cluster/`; hitungan di `/api/v1/ringkasan/`.
- Evaluasi: tambahkan kolom `jenis` (bug/fitur) pada anotasi bila ingin melaporkan akurasinya.
- Label ketiga `LAINNYA` (prompt `j2`): pujian, ucapan terima kasih, atau permintaan yang terlalu umum
  ("bagus semoga bermanfaat", "tolong diperbaiki secepatnya"). Hasil berlabel LAINNYA tidak diikutkan ke
  clustering (baik pembentukan biasa maupun `--bangun-ulang`/`--sweep`), tidak muncul di filter cluster, tetapi
  tetap ada dan bisa difilter di halaman Pipeline (badge "Umum") untuk diperiksa. Prompt ekstraksi v5 tidak berubah.
  Label lama (prompt `j1`) tidak otomatis berubah: jalankan `python manage.py klasifikasi_jenis --ulangi` sekali
  (sekitar 32 panggilan untuk 950 hasil), lalu `cluster_reviews --threshold 0.6 --pusatkan --bangun-ulang`.

## 7. Menyambungkan LLM kampus (server Aorus) dan membandingkan model

Sumber: `docs/server-aorus.md` di repo dosen. Ringkas: Ollama (OpenAI-compatible) di VM `ai-server`, IP statis
`192.168.88.217`, port `11434`, **hanya terjangkau dari aplikasi yang di-deploy di Coolify server tersebut**
(tidak dari laptop/internet). Model default yang disarankan `gemma4:12b`; alternatif `qwen3.5:9b`. Belum ada
model embedding, jadi `EMBED_PROVIDER` tetap `gemini`. Hindari batch ribuan request tanpa koordinasi dosen.

Environment variable di Coolify (nilai diset dosen/admin):

    LLM_BASE_URL=http://192.168.88.217:11434/v1
    LLM_API_KEY=ollama
    LLM_MODEL=gemma4:12b
    LLM_TIMEOUT=120
    LLM_BATCH=5

Pengujian dan perbandingan:

- `python manage.py llm_check --provider semua --daftar-model` (Coolify terminal): uji koneksi, daftar model, waktu respons.
- UI: Extraction Pipeline -> **Bandingkan Model** (khusus RE). Menjalankan Gemini dan kampus pada <= 8 ulasan acak
  yang sama (seed dapat diulang), hasil berdampingan, **tidak disimpan** ke basis data/cluster/validasi.
- Evaluasi resmi (P/R/F1): `evaluasi_ekstraksi --anotasi ... --ekstraktor gemini --ekstraktor kampus`, dijalankan
  dari dalam server karena endpoint kampus tidak terjangkau dari luar. Berkas anotasi harus ada di container.

## 8. Nama cluster oleh LLM (`namai_cluster`)

Nama heuristik lama (`bentuk_label_topik`) hanya memotong tiga kata pertama dari WHAT wakil, sehingga sering berupa
potongan kalimat ("Kendala Giliran Mau Ngurus"). `namai_cluster` meminta LLM membaca sampai 6 WHAT anggota per
cluster (12 cluster per permintaan, PII disamarkan) lalu menulis nama topik 3-8 kata (prompt `n1`).

- Hanya cluster **Menunggu Validasi** yang namanya **bukan hasil edit manual** (`nama_topik_manual=False`).
- Bawaan idempoten: hanya cluster yang masih bernama heuristik. `--ulangi` menamai ulang semua yang memenuhi syarat.
- Nama tak layak (kosong, satu kata) ditolak dan nama lama dipertahankan; kuota habis menghentikan dengan aman.
- Dijalankan otomatis setelah clustering oleh tombol "Jalankan Pipeline" (kegagalan hanya memunculkan peringatan).
- Setelah `cluster_reviews --bangun-ulang`: `python manage.py namai_cluster` (sekitar 22 panggilan untuk 262 cluster).
  Opsi: `--dry-run`, `--limit`, `--batch`, `--provider kampus`.
