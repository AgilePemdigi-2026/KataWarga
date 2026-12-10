# Sprint 3 — AI, NLP & Backend: catatan teknis

## 1. Alur pipeline dan status tiap tahap
scrape → **filter** (aturan; alasan dibuang disimpan di `Ulasan.alasan_filter`) → **ekstraksi** (LLM; galat di `GalatEkstraksi`)
→ **clustering** (embedding WHAT) → **validasi analis** (`HasilEkstraksi.status_validasi`, `Cluster.status_cluster`, jejak di `LogValidasi`)
→ susun user story → persetujuan PO.
`GET /api/v1/ulasan/` mengembalikan status keempat tahap itu per ulasan (dihitung dari data tersimpan, selalu konsisten).

## 2. Penyedia LLM
| Penyedia | Ekstraktor | Env | Catatan |
|---|---|---|---|
| Gemini (utama) | `--extractor gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.1-flash-lite`, `GEMINI_RPM=10` | batch 50 ulasan/permintaan; dipilih otomatis bila `EXTRACTION_EKSTRAKTOR` kosong dan `LLM_BASE_URL` kosong |
| LLM kampus (opsional) | `--extractor kampus` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL=qwen3:14b`, `LLM_TIMEOUT=180`, `LLM_BATCH=15` | dipilih otomatis bila `EXTRACTION_EKSTRAKTOR` kosong dan `LLM_BASE_URL`/`OLLAMA_BASE_URL` terisi |

Urutan auto-deteksi default ekstraktor (`pilih_ekstraktor_default` di `config/settings/base.py`): `EXTRACTION_EKSTRAKTOR` (eksplisit) → `kampus` (jika `LLM_BASE_URL`/`OLLAMA_BASE_URL` terisi) → `gemini` (jika `GEMINI_API_KEY` terisi) → `aturan` (baseline regex). Untuk membersihkan hasil lama dari mode `aturan` (skor 0,60) dan mengekstrak ulang dengan LLM tanpa menyentuh Sprint Backlog yang sudah `DISETUJUI`, jalankan `python manage.py run_pipeline --skip-scrape --ganti-aturan --sumber manual` (atau `extract_reviews --ganti-aturan`).
Embedding: `EMBED_PROVIDER=gemini` (default, `gemini-embedding-001`, 768 dim; default ramah free tier `CLUSTER_BATCH_EMBED=50`, `CLUSTER_EMBED_JEDA=35` agar tidak menabrak batas ~100 RPM; di Tier 1 dapat diset `100` dan `0`). Server kampus belum punya model embedding.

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

Kalibrasi awal tanpa pemusatan memilih **0.10** (kelemahan: 16 singleton yang seharusnya bergabung).
Pada Sprint 3 terbaru, default diubah menjadi **pemusatan embedding aktif (`CLUSTER_PUSATKAN=1`) + ambang `0.6` (`CLUSTER_AMBANG=0.6`)** setelah label `LAINNYA` dipisahkan dari clustering, dan pengelompokan **dipisahkan per `Aplikasi`** (1 `Cluster` = 1 `Aplikasi`; lihat `GLOSSARY.md`) agar kebutuhan tim pengembang SATU SEHAT, IKD, dan M-Pajak tidak pernah tercampur.
Embedding teks `WHAT` yang identik lintas aplikasi tetap di-embed sekali (cache bersama) untuk menghemat kuota.
Nilai default dikelola di `config/settings/base.py` dan `.env.example`, dan tetap dapat ditimpa via `--threshold` / `--pusatkan` atau env.

## 4. API JSON (`/api/v1/`)
Semua respons: `{"status": "success"|"error", "data": ..., "error": null|{"code","message"}, "meta": {...}}`.
Autentikasi sesi Django; POST wajib `X-CSRFToken` dan body JSON. Peran: RE dan Analyst membaca, hanya Analyst memvalidasi.

| Metode | Path | Fungsi |
|---|---|---|
| GET | `/ringkasan/` | hitungan per tahap |
| GET | `/ulasan/?aplikasi=&filter=` | ulasan + status 4 tahap |
| GET | `/ekstraksi/?status=&aplikasi=&cluster=&jenis=` | daftar user story (WHO/WHAT/WHY) |
| GET | `/ekstraksi/<id>/` | detail + evidence + ulasan asli |
| GET | `/ekstraksi/<id>/riwayat/` | jejak validasi (siapa, kapan, lama → baru) |
| POST | `/ekstraksi/<id>/setujui/` | `{"catatan"?}` |
| POST | `/ekstraksi/<id>/tolak/` | `{"alasan"?}` |
| POST | `/ekstraksi/<id>/perbaiki/` | `{"who"?, "what"?, "why"?, "catatan"?}` |
| GET | `/cluster/?aplikasi=&status=&jenis=&ukuran_min=` , `/cluster/<id>/` | daftar / detail + anggota (urut terbesar dulu; 1 cluster = 1 aplikasi) |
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

## 6. Jenis kebutuhan: bug, fitur, atau lainnya

Setiap hasil ekstraksi diberi `jenis_kebutuhan`: `BUG` (pelaporan bug), `FITUR` (request fitur), atau `LAINNYA` (bukan kebutuhan spesifik). Penentuannya
oleh LLM pada langkah terpisah, sehingga prompt ekstraksi v5 tidak berubah (versi prompt klasifikasi saat ini: `j2`, menggantikan `j1`).

- Batasan: BUG = fungsi yang seharusnya ada gagal/error/macet/lambat/hasil salah. FITUR = sesuatu yang belum
  ada atau perubahan alur/aturan/desain yang diminta. Keluhan "susah/ribet" tanpa kegagalan teknis dihitung FITUR.
- Perintah: `python manage.py klasifikasi_jenis [--limit N] [--batch 30] [--provider kampus] [--ulangi] [--dry-run]`.
  Idempoten (hanya yang berlabel kosong), tahan gagal per kelompok, berhenti rapi saat kuota habis.
  Tombol "Jalankan Ekstraksi" di UI memanggilnya otomatis setelah ekstraksi dan sebelum clustering.
- Cluster: `ringkasan_jenis()` = `{bug, fitur, belum, lainnya, total, dominan, persen_bug}` dengan `dominan` (BUG/FITUR bila >= 70% dari anggota BUG+FITUR,
  selain itu CAMPURAN). Clustering sendiri tetap berdasarkan kemiripan WHAT.
- UI: badge jenis pada tiap ekstraksi (pipeline, detail cluster, validasi), komposisi pada tiap cluster (pipeline, daftar cluster, detail cluster, validasi),
  filter "Jenis kebutuhan" (Semua jenis / Pelaporan Bug / Request Fitur / Bukan Kebutuhan Spesifik di pipeline; Bug & Fitur / Pelaporan Bug / Request Fitur di clustering),
  serta filter ukuran (`?ukuran=2|5|10`) dan urutan cluster terbesar dulu.
  Filter cluster memakai aturan "mengandung": cluster campuran muncul di kedua filter.
- API: `jenis` pada ekstraksi (`BUG`/`FITUR`/`LAINNYA`/`null`) dan cluster (`{bug, fitur, belum, lainnya, total, dominan, persen_bug}`);
  `?jenis=BUG|FITUR|LAINNYA` pada `/api/v1/ekstraksi/`; `?jenis=BUG|FITUR` dan `?ukuran_min=<N>` pada `/api/v1/cluster/`; hitungan di `/api/v1/ringkasan/`.
- Evaluasi akurasi kolom `jenis` pada `evaluasi_ekstraksi` direncanakan untuk iterasi berikutnya (belum dihitung di `evaluasi.py`).
- Label ketiga `LAINNYA` (prompt `j2`): pujian, ucapan terima kasih, atau permintaan yang terlalu umum
  ("bagus semoga bermanfaat", "tolong diperbaiki secepatnya"). Hasil berlabel LAINNYA tidak diikutkan ke
  clustering (embedding maupun TF-IDF, termasuk `--bangun-ulang`/`--sweep`), tidak muncul di filter cluster (UI maupun API), tetapi
  tetap ada dan bisa difilter di halaman Pipeline (badge "Umum") untuk diperiksa. Prompt ekstraksi v5 tidak berubah.
  Label lama (prompt `j1`) tidak otomatis berubah: jalankan `python manage.py klasifikasi_jenis --ulangi` sekali
  (sekitar 32 panggilan untuk 950 hasil), lalu `cluster_reviews --bangun-ulang` (default `0.6` + `--pusatkan`).

## 7. Menyambungkan LLM kampus (server prox0) dan membandingkan model

Sumber: `README.md` di repo dosen (`github.com/indrakharisma/ai-server`). Server Aorus (`192.168.88.217`) sedang
dimatikan; aplikasi di Coolify memakai **Server 1 — prox0** (2× RTX 3090 48 GB VRAM, Ollama OpenAI-compatible)
pada IP internal **`192.168.88.237:11434/v1`**. Model tersedia: `qwen3:14b` (default, ~50 tok/s) dan `qwen3:32b`
(~22 tok/s). Output `<think>...</think>` milik Qwen3 otomatis dibersihkan oleh `OpenAICompatClient`. Belum ada
model embedding di server, jadi `EMBED_PROVIDER` tetap `gemini`.

Environment variable di Coolify (kode membaca `LLM_BASE_URL` atau fallback `OLLAMA_BASE_URL`):

    LLM_BASE_URL=http://192.168.88.237:11434/v1
    LLM_API_KEY=ollama
    LLM_MODEL=qwen3:14b
    LLM_TIMEOUT=180
    LLM_BATCH=15
    # Opsional (hanya jika lewat Cloudflare Access https://ollama.ebruar.my.id/v1):
    # CF_ACCESS_CLIENT_ID=...
    # CF_ACCESS_CLIENT_SECRET=...
    # Untuk memakai LLM kampus sebagai ekstraktor default tombol pipeline:
    # EXTRACTION_EKSTRAKTOR=kampus

Pengujian dan perbandingan:

- `python manage.py llm_check --provider kampus --daftar-model` (Coolify terminal): uji koneksi ke `.237`, daftar model, waktu respons.
- `python manage.py llm_check --provider semua --daftar-model`: uji Gemini + kampus bersamaan.
- UI: Extraction Pipeline -> **Bandingkan Model** (khusus RE). Menjalankan Gemini dan kampus pada <= 8 ulasan acak
  yang sama (seed dapat diulang), hasil berdampingan, **tidak disimpan** ke basis data/cluster/validasi.
- Evaluasi resmi (P/R/F1): `evaluasi_ekstraksi --anotasi ... --ekstraktor gemini --ekstraktor kampus`, dijalankan
  dari dalam server karena endpoint LAN `.237` tidak terjangkau dari luar. Berkas anotasi harus ada di container.

## 8. Nama cluster oleh LLM (`namai_cluster`)

Nama heuristik lama (`bentuk_label_topik`) hanya memotong tiga kata pertama dari WHAT wakil, sehingga sering berupa
potongan kalimat ("Kendala Giliran Mau Ngurus"). `namai_cluster` meminta LLM membaca sampai 6 WHAT anggota per
cluster (12 cluster per permintaan, PII disamarkan) lalu menulis nama topik 3-8 kata (prompt `n1`).

- Hanya cluster **Menunggu Validasi** yang namanya **bukan hasil edit manual** (`nama_topik_manual=False`).
- Bawaan idempoten: hanya cluster yang masih bernama heuristik. `--ulangi` menamai ulang semua yang memenuhi syarat.
- Nama tak layak (kosong, satu kata) ditolak dan nama lama dipertahankan; kuota habis menghentikan dengan aman.
- Dijalankan otomatis setelah clustering oleh tombol "Jalankan Ekstraksi" (kegagalan hanya memunculkan peringatan).
- Setelah `cluster_reviews --bangun-ulang`: `python manage.py namai_cluster` (sekitar 22 panggilan untuk 262 cluster).
  Opsi: `--dry-run`, `--limit`, `--batch`, `--provider kampus`.

## 9. Orkestrasi pipeline, penjadwalan (cron/Coolify), dan notifikasi RE (Issue #23 & #55)

- **Orkestrasi utuh:** `python manage.py run_pipeline` menjalankan berurutan `scrape (per-app atomic) -> filter -> ekstrak -> klasifikasi jenis -> cluster -> namai cluster`.
  - Opsi: `--skip-scrape`, `--app <package>`, `--count N`, `--extractor aturan|gemini|kampus`, `--metode embedding|tfidf`, `--checkpoint-parsial`, `--sumber cron|manual`, `--dry-run`.
  - Keputusan mekanisme background (§3):
    - Jadwal harian memakai **management command + Coolify Scheduled Task / cron** (tanpa perlu Redis/Celery terpisah).
    - Tombol web manual **Jalankan Ekstraksi** (`POST /ekstraksi/jalankan/`) membuat baris **`JobPipeline`** di PostgreSQL (lock lintas-worker Gunicorn, heartbeat + stale-lock 90 menit), meluncurkan `python manage.py jalankan_job_pipeline <id>` di subprocess terpisah, dan langsung redirect `<1 detik` (bebas timeout Cloudflare 100 dtk / Gunicorn 120 dtk). Opsi form mencakup target aplikasi, jumlah ulasan terbaru per aplikasi (`100 / 250 / 500 / 1000`, default `250`, `Sort.NEWEST`), filter bintang (`1–5` / `1–3`), serta centang scraping Play Store (aktif default, dengan isolasi kegagalan per aplikasi dan `cluster_reviews --bangun-ulang`). Halaman `/ekstraksi/` otomatis polling ke `GET /ekstraksi/status/` tiap 3 detik lalu refresh saat selesai.
- **Reset bersih data ulasan (CLI admin):** `python manage.py reset_data_ulasan --dry-run` lalu `--konfirmasi` menghapus seluruh data pipeline (`Ulasan` s.d. `BacklogItem`, riwayat & notifikasi) sambil mempertahankan seluruh akun `User` dan daftar `Aplikasi`.
- **Konfigurasi Coolify Scheduled Task (FR-EKS-01):**
  - Schedule default (`PIPELINE_SCHEDULE_CRON`): `0 2 * * *` (setiap hari pukul 02:00 WIB).
  - Command: `python manage.py run_pipeline --sumber cron`
- **Kebijakan scraping (Issue #55 / KW-09):** Default **atomic per aplikasi** (gagal di batch ke-N tidak menyimpan batch 1..N-1; aplikasi lain tetap lanjut). Untuk penarikan besar ribuan ulasan, tersedia `--checkpoint-parsial` yang menyimpan per batch idempoten dan mencatat `last_success_checkpoint` di tabel `RiwayatScraping`.
- **Notifikasi RE (FR-EKS-12):** Setiap kegagalan tahap menulis log ke `logs/pipeline.log` sekaligus membuat entri `NotifikasiPipeline` yang tampil sebagai banner peringatan di `/ekstraksi/` khusus Requirements Engineer dengan tombol **Tandai dibaca**.
