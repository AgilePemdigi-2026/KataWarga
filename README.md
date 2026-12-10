<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="static/images/logo-katawarga.png">
  <source media="(prefers-color-scheme: light)" srcset="static/images/logo-katawarga-light.png">
  <img alt="KataWarga" src="static/images/logo-katawarga-light.png" height="72">
</picture>

<br>

**Dari suara warga menjadi *user story* yang dapat ditindaklanjuti.**

Aplikasi web berbasis Django & AI/NLP untuk mengekstraksi, mengelompokkan, memvalidasi, dan memprioritaskan *user story* secara otomatis dari ulasan pengguna aplikasi layanan publik Indonesia di Google Play Store.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Django 4.2](https://img.shields.io/badge/Django-4.2-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Gemini AI](https://img.shields.io/badge/AI-Gemini%20%2F%20Ollama-8E75B2?logo=googlegemini&logoColor=white)](https://aistudio.google.com/)
[![Docker](https://img.shields.io/badge/Deploy-Docker%20%2F%20Coolify-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

**[Live App](https://katawarga.caiis.ai.id) · [Tentang](#-tentang-proyek) · [Aplikasi Target](#-aplikasi-yang-dianalisis) · [Fitur & Peran](#-fitur-utama--peran-pengguna) · [Panduan Instalasi](#-panduan-instalasi) · [Deploy Produksi](#-deployment-produksi-docker--coolify) · [Troubleshooting](#-troubleshooting)**

</div>

---

## 📖 Tentang Proyek

**KataWarga** membantu tim pengembang layanan *e-government* mengubah ratusan hingga ribuan ulasan masyarakat di Google Play Store menjadi kandidat *user story* yang terstruktur, tervalidasi, dan siap masuk ke *Sprint Backlog*.

Ulasan publik umumnya penuh bahasa informal, keluhan emosional, duplikasi, dan spam. KataWarga mengotomatisasi alur mulai dari penarikan ulasan terbaru, penyaringan relevansi, ekstraksi elemen **WHO–WHAT–WHY** berbasis LLM dengan verifikasi anti-halusinasi, pengelompokan semantik (*semantic clustering*) yang **terpisah per aplikasi**, hingga alur tinjauan berlapis oleh 4 peran tim Agile.

### 🎯 Aplikasi yang Dianalisis

<table>
  <thead>
    <tr>
      <th align="center" width="84">Ikon</th>
      <th>Aplikasi</th>
      <th>Package Name (Play Store)</th>
      <th>Domain Layanan</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td align="center">
        <img src="static/images/logosatusehat.svg" alt="Ikon SATUSEHAT Mobile" width="38" height="38">
      </td>
      <td><strong>SATUSEHAT Mobile</strong></td>
      <td><code>com.telkom.tracencare</code></td>
      <td>Layanan kesehatan digital (Kemenkes RI)</td>
    </tr>
    <tr>
      <td align="center">
        <img src="static/images/logoikd.svg" alt="Ikon Identitas Kependudukan Digital" width="38" height="38">
      </td>
      <td><strong>Identitas Kependudukan Digital (IKD)</strong></td>
      <td><code>gov.dukcapil.mobile_id</code></td>
      <td>Layanan identitas kependudukan (Dukcapil Kemendagri)</td>
    </tr>
    <tr>
      <td align="center">
        <img src="static/images/logopajak.svg" alt="Ikon M-Pajak" height="28">
      </td>
      <td><strong>M-Pajak</strong></td>
      <td><code>id.go.pajak.djp</code></td>
      <td>Layanan perpajakan digital (DJP Kemenkeu)</td>
    </tr>
  </tbody>
</table>

> **Catatan:** KataWarga adalah alat bantu analisis ulasan publik untuk keperluan rekayasa kebutuhan perangkat lunak (*requirements engineering*) dan akademik, bukan aplikasi resmi dari instansi pengelola aplikasi di atas.

---

## ✨ Fitur Utama & Peran Pengguna

### Fitur Utama

| Modul | Ringkasan Kemampuan |
| --- | --- |
| **Scraping Play Store & Impor CSV** | Penarikan ulasan terbaru (`Sort.NEWEST`) secara *atomic* per aplikasi via `google-play-scraper` (aman terhadap duplikat & isolasi kegagalan per aplikasi) atau impor batch CSV. |
| **Filtering & Deduplikasi Otomatis** | Menyaring ulasan generik, terlalu pendek, spam, dan duplikat teks; menyamarkan *username* dengan HMAC-SHA256. |
| **Ekstraksi AI (Who–What–Why)** | Mendukung **Gemini API** (`gemini-3.1-flash-lite`) dan **LLM Kampus / Ollama** (`qwen3:14b`) dengan penyamaran PII, ekstraksi batch, dan verifikasi kutipan *evidence* agar tidak mengarang `WHY`. |
| **Klasifikasi & Clustering Semantik** | Mengklasifikasikan kebutuhan ke `BUG`, `FITUR`, atau `LAINNYA`, lalu mengelompokkan kebutuhan spesifik secara **terpisah per aplikasi** (`1 Cluster = 1 Aplikasi`) memakai `gemini-embedding-001` + *Agglomerative Clustering* serta penamaan topik oleh LLM. |
| **Pipeline Background Anti-Timeout** | Tombol web **Jalankan Ekstraksi** berjalan di *subprocess* terpisah dengan lock PostgreSQL (`JobPipeline`), polling HTMX 3 detik, dan kontrol target aplikasi, jumlah ulasan (`100/250/500/1000`), serta filter bintang. |
| **Validasi, Susun & Edit User Story** | Analyst memvalidasi cluster; RE/PO menyusun & mengedit *User Story* dengan label `Edited`, **Riwayat Edit**, serta fitur kembalikan versi; prioritas dihitung dari frekuensi & sentimen. |
| **Persetujuan PO & Sprint Backlog** | Product Owner menyetujui/menolak *User Story* (otomatis mengunci edit & memindahkan ke Sprint Backlog); Tim Developer memantau & memperbarui progres implementasi. |
| **Dashboard Analitik & API JSON** | Ringkasan metrik per aplikasi, rata-rata rating, komposisi bug/fitur, serta endpoint REST JSON di `/api/v1/`. |

### Matriks Peran (RBAC)

| Peran | Area Akses Utama |
| --- | --- |
| **Requirements Engineer (`REQUIREMENTS_ENGINEER`)** | Dashboard, Extraction Pipeline (jalankan scraping/ekstraksi/impor CSV/bandingkan model), Clustering (read-only), Susun & Edit User Story. |
| **Analyst (`ANALYST`)** | Dashboard, Extraction Pipeline (read-only), Validasi Ekstraksi & Cluster (setujui/tolak/perbaiki). |
| **Product Owner (`PRODUCT_OWNER`)** | Dashboard, Board User Story (edit, setujui ke Sprint Backlog, tolak), Kelola Akses Role. |
| **Tim Developer (`TIM_DEVELOPER`)** | Dashboard, Sprint Backlog (lihat bukti ulasan & perbarui status pengerjaan). |

---

## 🔄 Alur Kerja Pipeline

```mermaid
flowchart LR
    A["Google Play Store / CSV"] --> B["Filtering & Deduplikasi"]
    B --> C["Ekstraksi AI Who-What-Why"]
    C --> D["Klasifikasi BUG / FITUR / LAINNYA"]
    D --> E["Clustering Embedding per Aplikasi"]
    E --> F["Penamaan Topik LLM"]
    F --> G["Validasi Analyst"]
    G --> H["Susun & Edit User Story"]
    H --> I["Persetujuan PO"]
    I --> J["Sprint Backlog Developer"]
```

Setiap *User Story* disusun mengikuti format baku:

> **Sebagai** `[WHO — peran]`, **saya ingin** `[WHAT — kebutuhan]`, **supaya** `[WHY — alasan, opsional jika tersurat di ulasan]`.

---

## 🛠️ Teknologi

| Lapisan | Teknologi |
| --- | --- |
| **Backend** | Python 3.12, Django 4.2 (`config/settings/base.py`, `dev.py`, `prod.py`) |
| **Basis Data** | PostgreSQL 16 (`psycopg2-binary`), SQLite in-memory untuk pengujian cepat |
| **Frontend** | Django Templates, HTMX, Vanilla JavaScript, CSS kustom (`static/css/app.css`) |
| **Scraping & Data** | `google-play-scraper`, `pandas`, `numpy`, `scikit-learn` |
| **AI & NLP** | `google-genai` (`gemini-3.1-flash-lite`, `gemini-embedding-001`), OpenAI-compatible HTTP client (Ollama `qwen3:14b`) |
| **Produksi & CI** | Gunicorn, WhiteNoise, Docker, Coolify, GitHub Actions (`pytest`, `pytest-django`, `pytest-bdd`) |

---

## 🚀 Panduan Instalasi

Panduan ini mencakup instalasi **pengembangan lokal (Windows / macOS / Linux)** dan **deployment produksi (Docker / Coolify)**.

### Prasyarat

Pastikan perangkat Anda sudah memasang:

- **Git** (`git --version`)
- **Python 3.12+** (`python --version`)
- **Docker & Docker Compose** (disarankan untuk PostgreSQL 16 lokal) — *atau* PostgreSQL 16 terpasang langsung
- **Gemini API Key** (gratis di [Google AI Studio](https://aistudio.google.com/apikey)) untuk ekstraksi LLM & embedding clustering

---

### Langkah 1 — Clone Repositori

```bash
git clone https://github.com/AgilePemdigi-2026/KataWarga.git
cd KataWarga
```

---

### Langkah 2 — Buat Virtual Environment & Pasang Dependensi

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

**macOS / Linux (Bash/Zsh):**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Pilih profil instalasi sesuai kebutuhan:

- **Opsi A — Lengkap untuk Development (direkomendasikan, hemat ~2,3 GB dengan PyTorch CPU-only):**

  ```bash
  pip install "torch>=2.0.0" --index-url https://download.pytorch.org/whl/cpu
  pip install -r requirements/dev.txt
  ```

- **Opsi B — Ringan (tanpa `torch`/`transformers`, cukup untuk menjalankan aplikasi web, scraping, Gemini LLM, clustering embedding, dan test):**

  ```bash
  pip install -r requirements/test.txt
  pip install pandas numpy
  ```

---

### Langkah 3 — Konfigurasi Environment Variable (`.env`)

Salin templat konfigurasi menjadi `.env`:

```bash
# macOS / Linux
cp .env.example .env

# Windows (PowerShell)
Copy-Item .env.example .env
```

Buka `.env` dan sesuaikan nilainya. Berikut ringkasan variabel utamanya:

| Variabel | Default / Contoh | Keterangan |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` | Gunakan `config.settings.prod` di server produksi. |
| `DJANGO_SECRET_KEY` | *(string acak panjang)* | **Wajib** diisi nilai acak kuat pada mode produksi. |
| `DEBUG` | `True` | Otomatis `False` saat `config.settings.prod`. |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Pisahkan dengan koma; isi domain produksi saat deploy. |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | `katawarga`, `postgres`, `postgres` | Kredensial PostgreSQL (harus selaras dengan `docker-compose.yml`). |
| `DB_HOST`, `DB_PORT` | `localhost`, `5433` | Port `5433` di host laptop dipetakan ke `5432` di container Docker. |
| `GEMINI_API_KEY` | *(isi dari AI Studio)* | Kunci API untuk `gemini-3.1-flash-lite` dan `gemini-embedding-001`. |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Model LLM Gemini yang dipakai untuk ekstraksi, klasifikasi, dan penamaan cluster. |
| `EXTRACTION_EKSTRAKTOR` | *(kosong = auto)* / `gemini` | Urutan auto-deteksi: nilai eksplisit → `kampus` (bila `LLM_BASE_URL` terisi) → `gemini` (bila `GEMINI_API_KEY` terisi) → `aturan`. **Disarankan isi `gemini`** jika kedua env terisi. |
| `LLM_BASE_URL` / `OLLAMA_BASE_URL` | *(opsional)* | Endpoint server Ollama kampus (`http://192.168.88.237:11434/v1`) bila di-deploy di jaringan kampus. |
| `LLM_MODEL` | `qwen3:14b` | Model default Ollama pada server kampus `prox0`. |
| `CLUSTER_AMBANG` / `CLUSTER_PUSATKAN` | `0.6` / `1` | Ambang jarak cosine & pemusatan embedding yang sudah dikalibrasi. |
| `CLUSTER_BATCH_EMBED` / `CLUSTER_EMBED_JEDA` | `50` / `35` | Batch 50 teks + jeda 35 dtk (ramah kuota free-tier ~100 RPM; di Tier 1 dapat diset `100` & `0`). |
| `SCRAPING_JUMLAH_DEFAULT` | `250` | Jumlah ulasan terbaru default per aplikasi saat scraping. |

> ⚠️ **Keamanan:** Jangan pernah melakukan `git commit` pada berkas `.env`, API key, atau kata sandi. Berkas `.env` sudah masuk ke `.gitignore`.

---

### Langkah 4 — Jalankan Database PostgreSQL 16 & Migrasi

Jalankan container PostgreSQL 16 yang sudah disiapkan di `docker-compose.yml`:

```bash
docker compose up -d
docker compose ps
```

Container `katawarga_db` akan aktif pada `localhost:5433`. Setelah statusnya `Up`, jalankan migrasi skema:

```bash
python manage.py check
python manage.py migrate
```

<details>
<summary><strong>Alternatif tanpa Docker (mode cepat SQLite lokal)</strong></summary>

Jika hanya ingin mencoba cepat tanpa PostgreSQL, atur variabel berikut di `.env` atau sesi shell sebelum menjalankan `migrate` dan `runserver`:

```powershell
# PowerShell
$env:DB_ENGINE = "django.db.backends.sqlite3"
$env:DB_NAME = "db.sqlite3"
python manage.py migrate
```

```bash
# Bash / Zsh
export DB_ENGINE=django.db.backends.sqlite3
export DB_NAME=db.sqlite3
python manage.py migrate
```

</details>

---

### Langkah 5 — Inisialisasi Akun Admin & 4 Peran RBAC

Gunakan perintah `init_roles_admin` (idempoten, aman dijalankan ulang). Wajib mengatur kata sandi melalui environment variable:

**Windows (PowerShell):**

```powershell
$env:DJANGO_SUPERUSER_PASSWORD = "GantiPasswordAdminKuat123!"
$env:DEMO_USERS_PASSWORD = "GantiPasswordDemoKuat123!"
python manage.py init_roles_admin
```

**macOS / Linux (Bash/Zsh):**

```bash
DJANGO_SUPERUSER_PASSWORD="GantiPasswordAdminKuat123!" \
DEMO_USERS_PASSWORD="GantiPasswordDemoKuat123!" \
python manage.py init_roles_admin
```

Perintah ini membuat 5 akun siap pakai (jika belum ada):

| Username | Peran | Halaman Awal Setelah Login |
| --- | --- | --- |
| `admin` | Superuser + Requirements Engineer | `/ekstraksi/` (dan `/admin/`) |
| `re_user` | Requirements Engineer | `/ekstraksi/` |
| `analyst_user` | Analyst | `/validasi-ekstraksi/` |
| `po_user` | Product Owner | `/user-stories/` |
| `dev_user` | Tim Developer | `/backlog/` |

---

### Langkah 6 — Seed Aplikasi Target & Uji Koneksi LLM

1. Daftarkan 3 aplikasi target (`SATU SEHAT`, `IKD`, `M-Pajak`) ke database sekaligus uji koneksi Play Store (`--dry-run` tidak menyimpan ulasan):

   ```bash
   python manage.py scrape_reviews --seed --count 10 --dry-run
   ```

2. Uji kunci Gemini API (dan/atau LLM kampus):

   ```bash
   python manage.py llm_check --provider gemini
   # atau uji semua provider:
   python manage.py llm_check --provider semua --daftar-model
   ```

---

### Langkah 7 — Jalankan Aplikasi Web

```bash
python manage.py runserver
```

Buka **`http://127.0.0.1:8000/`** di browser dan login menggunakan salah satu akun dari Langkah 5.

---

### Langkah 8 — Menjalankan Pipeline Scraping, Ekstraksi & Clustering

#### A. Melalui Antarmuka Web (`/ekstraksi/`)

1. Login sebagai **Requirements Engineer** (`re_user` / `admin`) lalu buka **`/ekstraksi/`**.
2. Pilih opsi pada panel **Jalankan Ekstraksi**:
   - **Target aplikasi:** Semua aplikasi aktif atau pilih 1 aplikasi tertentu.
   - **Ulasan terbaru / app:** `100`, `250` *(default, ±750 ulasan total, ~5–8 menit di Gemini)*, `500`, atau `1000`.
   - **Filter bintang:** Semua bintang (1–5) atau Fokus keluhan (1–3).
   - **Centang `Tarik ulasan baru Play Store`:** biarkan aktif untuk menarik ulasan baru, atau hilangkan centang bila hanya ingin mengekstrak ulasan hasil **Impor CSV**.
3. Klik **Jalankan Ekstraksi**. Proses berjalan di *background subprocess* dan progres 5 tahap diperbarui otomatis tiap 3 detik sampai halaman me-refresh sendiri.

#### B. Melalui Command Line (CLI)

```bash
# 1. Pipeline penuh end-to-end (scrape 250/app -> filter -> ekstrak -> klasifikasi -> cluster -> namai)
python manage.py run_pipeline --sumber manual

# 2. Hanya proses ulasan yang sudah tersimpan (tanpa scrape Play Store)
python manage.py run_pipeline --skip-scrape --sumber manual

# 3. Ganti hasil lama dari mode 'aturan' (skor 0,60) menjadi hasil LLM (aman bagi Sprint Backlog DISETUJUI)
python manage.py run_pipeline --skip-scrape --extractor gemini --ganti-aturan --sumber manual

# 4. Jalankan tahap secara terpisah (bila diperlukan)
python manage.py scrape_reviews --seed --count 250
python manage.py extract_reviews --extractor gemini
python manage.py klasifikasi_jenis
python manage.py cluster_reviews --bangun-ulang
python manage.py namai_cluster

# 5. Reset bersih seluruh data ulasan s.d. backlog (mempertahankan akun User & 3 Aplikasi)
python manage.py reset_data_ulasan --dry-run
python manage.py reset_data_ulasan --konfirmasi
```

---

## 🐳 Deployment Produksi (Docker & Coolify)

Repositori menyertakan [`Dockerfile`](Dockerfile) siap produksi (Python 3.12 slim, CPU-only PyTorch, WhiteNoise, Gunicorn 3 *worker*, dan auto `migrate` + `collectstatic` saat container menyala).

### 1. Environment Variables Wajib di Coolify / Server

`config/settings/prod.py` menerapkan prinsip **fail-closed** (`DEBUG=False`). Pastikan variabel berikut diatur di panel Environment Variables:

```env
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=<isi-string-acak-minimal-50-karakter>
ALLOWED_HOSTS=katawarga.caiis.ai.id,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://katawarga.caiis.ai.id

DB_NAME=katawarga
DB_USER=postgres
DB_PASSWORD=<password-postgres-produksi>
DB_HOST=<host-postgres-internal>
DB_PORT=5432

EXTRACTION_EKSTRAKTOR=gemini
GEMINI_API_KEY=<kunci-gemini-api-anda>
GEMINI_MODEL=gemini-3.1-flash-lite
EMBED_PROVIDER=gemini

# Opsional: LLM Kampus (server prox0 Ollama, hanya dari jaringan internal server kampus)
LLM_BASE_URL=http://192.168.88.237:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3:14b
```

### 2. Bootstrap Awal Pasca-Deploy Pertama

Buka terminal container aplikasi di Coolify dan jalankan sekali saja:

```bash
DJANGO_SUPERUSER_PASSWORD="<password-admin>" \
DEMO_USERS_PASSWORD="<password-demo>" \
python manage.py init_roles_admin

python manage.py scrape_reviews --seed --count 10 --dry-run
python manage.py llm_check --provider gemini
```

### 3. Penjadwalan Harian (Coolify Scheduled Task)

Tambahkan *Scheduled Task* pada Coolify untuk pembaruan otomatis tiap hari pukul 02:00 WIB:

- **Cron expression:** `0 2 * * *`
- **Command:** `python manage.py run_pipeline --sumber cron`

---

## 🧪 Pengujian (Testing)

CI GitHub Actions (`.github/workflows/tests.yml`) menjalankan `makemigrations --check --dry-run` dan `pytest` terhadap PostgreSQL 16 pada setiap *pull request* dan *push* ke `main`.

**Menjalankan tes lokal cepat (SQLite in-memory, tanpa perlu PostgreSQL aktif):**

```powershell
# Windows (PowerShell)
$env:DB_ENGINE = "django.db.backends.sqlite3"
$env:DB_NAME = ":memory:"
python manage.py check
python manage.py makemigrations --check --dry-run
pytest -q
```

```bash
# macOS / Linux
DB_ENGINE=django.db.backends.sqlite3 DB_NAME=:memory: python manage.py check
DB_ENGINE=django.db.backends.sqlite3 DB_NAME=:memory: python manage.py makemigrations --check --dry-run
DB_ENGINE=django.db.backends.sqlite3 DB_NAME=:memory: pytest -q
```

**Menjalankan tes terhadap PostgreSQL Docker (sama persis dengan CI):**

```bash
docker compose up -d
pytest -q
```

---

## 🔧 Troubleshooting

| Gejala | Penyebab | Solusi |
| --- | --- | --- |
| `Connection refused` ke PostgreSQL port `5433` | Container Docker PostgreSQL belum menyala. | Jalankan `docker compose up -d`, atau pakai mode SQLite sementara untuk testing. |
| User Story mentah dengan `Keyakinan 0,60` | Ekstraktor berjalan di mode baseline regex (`aturan`) karena env LLM belum aktif. | Pastikan `GEMINI_API_KEY` dan `EXTRACTION_EKSTRAKTOR=gemini` terisi, lalu jalankan `python manage.py run_pipeline --skip-scrape --extractor gemini --ganti-aturan --sumber manual`. |
| `LLMRateLimitError (429)` saat embedding/ekstraksi | Melewati batas RPM/RPD free tier Google AI Studio. | Pertahankan `CLUSTER_BATCH_EMBED=50` & `CLUSTER_EMBED_JEDA=35` (progres embedding di-cache per 50 batch, aman dilanjutkan ulang tanpa mengulang dari awal). |
| `LLMTimeoutError` saat memakai provider `kampus` | Antrean GPU bersama / cold-load VRAM `qwen3:14b` di server `prox0`. | Set `EXTRACTION_EKSTRAKTOR=gemini` untuk produksi harian (`~1 dtk/request`) dan gunakan `kampus` hanya untuk perbandingan/evaluasi. |
| Nama aplikasi muncul ganda setelah impor CSV manual | Dua baris `Aplikasi` dibuat dengan nama sama tetapi `package_name` berbeda. | Jalankan `python manage.py gabung_aplikasi --dry-run` lalu `python manage.py gabung_aplikasi`. |

---

## 📁 Struktur Direktori

```text
KataWarga/
├── accounts/          # Autentikasi, RBAC 4 peran, kelola akses role, init_roles_admin
├── reviews/           # Model Aplikasi/Ulasan/RiwayatScraping, scraper Play Store, impor CSV, reset_data_ulasan
├── extraction/        # Ekstraktor AI (Gemini & Kampus), klasifikasi jenis, clustering embedding, JobPipeline, REST API v1
├── stories/           # Penyusunan User Story, inline edit + riwayat versi, persetujuan PO
├── backlog/           # Sprint Backlog & progres Tim Developer
├── dashboard/         # Metrik analitik, rata-rata rating per aplikasi, UX contract tests
├── templates/         # Template Django + HTMX partials
├── static/            # CSS, JS, dan aset ikon (KataWarga, SATUSEHAT, IKD, M-Pajak)
├── config/            # Pengaturan Django (base.py, dev.py, prod.py), URLs, WSGI
├── docs/              # Catatan teknis Sprint 3 AI/NLP & panduan arsip rilis
├── features/          # Skenario BDD (Gherkin + pytest-bdd)
├── requirements/      # base.txt, dev.txt, prod.txt, test.txt
├── docker-compose.yml # PostgreSQL 16 lokal (port 5433)
└── Dockerfile         # Image produksi Gunicorn + WhiteNoise untuk Coolify
```

---

## 📚 Dokumentasi Terkait

- [Catatan Teknis AI, NLP & Backend (`docs/sprint3-ai-backend.md`)](docs/sprint3-ai-backend.md)
- [Panduan Arsip Rilis (`docs/release-archive.md`)](docs/release-archive.md)
- [Glosarium Domain (`GLOSSARY.md`)](GLOSSARY.md)
- [Konteks Proyek (`Reference/Project_Context.md`)](Reference/Project_Context.md)
- [Pedoman UI/UX (`Reference/UI_UX_Guideline.md`)](Reference/UI_UX_Guideline.md)

---

## 👥 Tim Pengembang

- **Baari Muhammad**
- **Sakha' Imtinan**
- **Fauzan Ega Rasendriya**

**Dosen Pengampu:** Dr. Indra Kharisma Raharjana, S.Kom., M.T.

## 🤝 Kontribusi

Laporan bug dan usulan fitur dapat disampaikan melalui [GitHub Issues](https://github.com/AgilePemdigi-2026/KataWarga/issues). Untuk perubahan kode, buat branch terpisah dari `main`, lengkapi pengujian `pytest`, lalu ajukan *pull request*.

## 📄 Lisensi

Proyek ini dikembangkan untuk keperluan akademik di Universitas Airlangga. Silakan menghubungi tim pengembang untuk ketentuan penggunaan atau distribusi lebih lanjut.

---

<div align="center">

<img src="static/images/apple-touch-icon.png" alt="KataWarga" width="28" height="28">

**KataWarga — Mengubah ulasan masyarakat menjadi masukan pengembangan layanan digital yang lebih baik.**

Dikembangkan oleh Kelompok 3 · Universitas Airlangga · 2026

</div>
